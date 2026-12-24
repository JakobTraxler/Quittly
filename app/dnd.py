"""Drag & Drop zwischen Listen: Zeilen ziehen (Buchung, Fahrt, Rechnung, Auftrag) und auf passende Ziele fallen
lassen. Beim Ziehen über einen Bereich im linken Menü springt Quittly nach kurzem Warten dorthin (wie im Explorer).

Ziele:
- Rechnung → Buchung: Zahlung zuordnen
- Buchung / Fahrt / Rechnung → Auftrag: verknüpfen
- Dateien → Auftrag (Liste): in den Ordner des Auftrags kopieren
- Dateien → Equipment: Beleg an die zugehörige Ausgabe hängen
- Kontoauszug (CSV/Excel/CAMT/MT940) irgendwohin ins Fenster: Import starten
"""
import json
import shutil
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer

IMPORT_ENDUNGEN = (".csv", ".json", ".xlsx", ".zip", ".pdf", ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff")


def payload(ev):
    """Gezogene Quittly-Zeilen: {"kind": …, "ids": […]} oder None."""
    src = ev.source()
    kind = src.property("quittly_kind") if src is not None else None
    if not kind:
        return None
    rows = sorted({i.row() for i in src.selectedIndexes()})
    ids = [src.item(r, 0).data(Qt.UserRole) for r in rows
           if src.item(r, 0) and src.item(r, 0).data(Qt.UserRole) is not None]
    return {"kind": kind, "ids": ids} if ids else None


def local_files(ev):
    md = ev.mimeData()
    if not md.hasUrls():
        return []
    return [u.toLocalFile() for u in md.urls() if u.isLocalFile() and Path(u.toLocalFile()).exists()]


def enable_row_drag(table, kind):
    """Zeilen einer Tabelle ziehbar machen (Qt-eigenes Ziehen; markierte Zeilen bleiben beim Ziehen markiert)."""
    from PySide6.QtWidgets import QAbstractItemView
    table.setProperty("quittly_kind", kind)
    table.setDragEnabled(True)
    if table.dragDropMode() == QAbstractItemView.NoDragDrop:
        table.setDragDropMode(QAbstractItemView.DragOnly)
    table.setDefaultDropAction(Qt.LinkAction)


class NavSpring(QObject):
    """Beim Ziehen über einen Menüeintrag (links) nach kurzer Zeit dorthin wechseln."""

    def __init__(self, navtabs):
        super().__init__(navtabs)
        self.nt = navtabs
        nav = navtabs.nav
        nav.setAcceptDrops(True)
        nav.viewport().setAcceptDrops(True)
        nav.viewport().installEventFilter(self)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(550)
        self.timer.timeout.connect(self._go)
        self._row = -1

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.DragEnter, QEvent.DragMove):
            if not (payload(ev) or ev.mimeData().hasUrls()):
                return False
            row = self.nt.nav.indexAt(ev.position().toPoint()).row()
            if row != self._row:
                self._row = row
                self.timer.start()
            ev.acceptProposedAction()
            return True
        if ev.type() == QEvent.DragLeave:
            self.timer.stop()
            self._row = -1
            return False
        if ev.type() == QEvent.Drop:
            self.timer.stop()
            self._go()
            ev.ignore()
            return True
        return False

    def _go(self):
        if 0 <= self._row < len(self.nt.rows) and self.nt.rows[self._row] is not None:
            self.nt.nav.setCurrentRow(self._row)


def copy_into(files, target_dir):
    """Dateien in einen Ordner kopieren (vorhandene Namen werden nicht überschrieben)."""
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for f in files:
        src = Path(f)
        dst = target_dir / src.name
        n = 2
        while dst.exists():
            dst = target_dir / f"{src.stem} ({n}){src.suffix}"
            n += 1
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
        out.append(dst)
    return out


def job_target_folder(db, jid):
    """Erster erreichbarer verknüpfter Ordner, sonst Quittly-Datenordner/Aufträge/Auftrag <id>/Dateien."""
    for f in db.folders(job_id=jid):
        if Path(f["pfad"]).exists():
            return Path(f["pfad"]), False
    return db.data_dir / "Aufträge" / f"Auftrag {jid}" / "Dateien", True


def link_to_job(db, kind, ids, jid):
    table = {"booking": "bookings", "trip": "trips", "doc": "documents"}.get(kind)
    if not table:
        return 0
    for i in ids:
        db.set_job(table, i, jid)
    return len(ids)
