"""Ordner-Browser für verknüpfte Foto-Ordner: Baum (ausklappbar) · Dateiliste · Vorschau.
Wird im Auftrag („Verknüpfte Ordner“) verwendet – Aufbau wie im Reiter Dokumente."""
import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImageReader, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QPushButton, QSplitter, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QAbstractItemView)

from .tablekit import SORT as _SORT, SortItem  # Zahlen/Datum richtig sortieren
from .core import BILD_ENDUNGEN
from .icons import icon

VORSCHAU = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp", ".gif"}
RAW = {".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2", ".dng"}
MAX_TIEFE = 4
MAX_DATEIEN = 3000


def human(b):
    for unit in ("B", "KB", "MB", "GB"):
        if b < 1024 or unit == "GB":
            return f"{b:.0f} {unit}" if unit in ("B", "KB") else f"{b:.1f} {unit}".replace(".", ",")
        b /= 1024


def count_media(path):
    """Anzahl Fotos/Videos direkt in diesem Ordner (ohne Unterordner) – schnell genug auch für große Ordner."""
    try:
        with os.scandir(path) as it:
            return sum(1 for e in it if e.is_file() and os.path.splitext(e.name)[1].lower() in BILD_ENDUNGEN)
    except OSError:
        return 0


class FolderBrowser(QWidget):
    """roots: Liste von (folder_id, Bezeichnung, Pfad)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setObjectName("folderTree")
        self.tree.itemExpanded.connect(self._expand)
        self.tree.currentItemChanged.connect(lambda *_: self.on_select())
        self.on_item = None              # Callback (art, id) -> ("pdf"|"image"|"html", Inhalt, Titel)
        self.actions_for = None          # Callback (art, id) -> [(Text, Funktion)]
        self.on_double = None            # Callback (art, id) bei Doppelklick
        self.tree.itemDoubleClicked.connect(self._double)
        split.addWidget(self.tree)
        self.files = QTableWidget(0, 2)
        self.files.setHorizontalHeaderLabels(["Name", "Größe"])
        self.files.verticalHeader().setVisible(False)
        self.files.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.files.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.files.setSelectionMode(QAbstractItemView.SingleSelection)
        self.files.setShowGrid(False)
        self.files.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.files.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.files.itemSelectionChanged.connect(self.preview)
        self.files.doubleClicked.connect(self.open_selected)
        split.addWidget(self.files)
        pv = QWidget()
        pl = QVBoxLayout(pv)
        pl.setContentsMargins(6, 0, 0, 0)
        self.stack = QStackedWidget()
        self.img = QLabel()
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setMinimumSize(200, 200)
        self.empty = QLabel("Datei anklicken für die Vorschau")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("hint")
        self.empty.setWordWrap(True)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.img)
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
        self.pdfdoc = QPdfDocument(self)
        self.pdfview = QPdfView()
        self.pdfview.setDocument(self.pdfdoc)
        self.pdfview.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdfview.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.stack.addWidget(self.pdfview)
        self.html = QLabel()
        self.html.setObjectName("infoCard")
        self.html.setWordWrap(True)
        self.html.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.html.setMargin(14)
        self.html.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.stack.addWidget(self.html)
        self.banner = QLabel()
        self.banner.setObjectName("bannerDraft")
        self.banner.setWordWrap(True)
        self.banner.setVisible(False)
        pl.addWidget(self.banner)
        pl.addWidget(self.stack, 1)
        self.cap = QLabel()
        self.cap.setObjectName("hint")
        self.cap.setWordWrap(True)
        pl.addWidget(self.cap)
        self.actbar = QHBoxLayout()
        self.actbar.setContentsMargins(0, 4, 0, 0)
        pl.addLayout(self.actbar)
        split.addWidget(pv)
        self.split = split
        split.setSizes([280, 270, 480])
        split.setStretchFactor(2, 1)
        lay.addWidget(split)
        self._pm = None

    # ------------------------------------------------------------ Baum
    def set_roots(self, roots, sections=None, folder_title=None):
        """roots: Ordner (id, Bezeichnung, Pfad). sections: [(schlüssel, Titel, Icon, Farbe,
        [(art, id, Text, Tooltip, Farbe)])] – weitere Bereiche (z. B. Rechnungen, Buchungen, Fahrten)."""
        cur = self.current_path()
        cur_kind = self.current_kind()
        open_state = {it.data(0, Qt.UserRole + 3): it.isExpanded()
                      for it in (self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount()))
                      if it.data(0, Qt.UserRole + 3)}
        self.tree.clear()
        select = None
        folder_parent = None
        if folder_title is not None:
            folder_parent = QTreeWidgetItem([f"{folder_title}  ({len(roots)})"])
            folder_parent.setData(0, Qt.UserRole + 3, ("section", "ordner"))
            folder_parent.setIcon(0, icon("ordner", "#db2777", 18))
            self._section_style(folder_parent)
            self.tree.addTopLevelItem(folder_parent)
            folder_parent.setExpanded(open_state.get(("section", "ordner"), True))
        for fid, name, pfad in roots:
            p = Path(pfad)
            ok = p.exists()
            it = QTreeWidgetItem([f"{name or p.name}" + ("" if ok else "  ⚠ nicht verbunden")])
            it.setData(0, Qt.UserRole, str(p))
            it.setData(0, Qt.UserRole + 1, fid)
            it.setIcon(0, icon("ordner", "#db2777" if ok else "#9ca3af", 18))
            it.setToolTip(0, str(p))
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
            (folder_parent.addChild(it) if folder_parent else self.tree.addTopLevelItem(it))
            if ok:
                self._add_children(it, p, 1)
                n = count_media(p)
                if n:
                    it.setText(0, f"{it.text(0)}  ({n})")
                it.setExpanded(True)
            if cur and str(p) == cur:
                select = it
        for key, title, ic, col, entries in (sections or []):
            sec = QTreeWidgetItem([f"{title}  ({len(entries)})"])
            sec.setData(0, Qt.UserRole + 3, ("section", key))
            sec.setIcon(0, icon(ic, col, 18))
            self._section_style(sec)
            self.tree.addTopLevelItem(sec)
            for kind, rid, text, tip, color in entries:
                ch = QTreeWidgetItem([text])
                ch.setData(0, Qt.UserRole + 3, (kind, rid))
                if tip:
                    ch.setToolTip(0, tip)
                if color:
                    ch.setForeground(0, QColor(color))
                sec.addChild(ch)
                if cur_kind == (kind, rid):
                    select = ch
            sec.setExpanded(open_state.get(("section", key), True))
        if select is None and self.tree.topLevelItemCount():
            first = self.tree.topLevelItem(0)
            select = first.child(0) if first.childCount() and first.data(0, Qt.UserRole + 3) else first
        if select:
            self.tree.setCurrentItem(select)
        else:
            self.on_select()
        if cur and cur_kind is None:
            self.select_path(cur)

    @staticmethod
    def _section_style(it):
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
        from . import theme as T
        it.setForeground(0, QColor("#e5e7eb" if T.dark() else "#374151"))

    def current_kind(self):
        """(art, id) des gewählten Eintrags bei Rechnung/Buchung/Fahrt, ('section', key) oder None bei Ordnern."""
        it = self.tree.currentItem()
        return it.data(0, Qt.UserRole + 3) if it else None

    def _double(self, it, _col):
        k = it.data(0, Qt.UserRole + 3)
        if k and k[0] != "section" and self.on_double:
            self.on_double(*k)

    def on_select(self):
        k = self.current_kind()
        self._clear_actions()
        self.banner.setVisible(False)
        if k is None:                       # Ordner
            self.files.setVisible(True)
            self.fill_files()
            return
        self.files.setVisible(False)
        sz = self.split.sizes()
        if sz[0] < 340 and sum(sz) > 700:       # ohne Dateiliste: Baum breiter, damit Texte lesbar sind
            self.split.setSizes([360, 0, sum(sz) - 360])
        self._pm = None
        self.pdfdoc.close()
        if k[0] == "section":
            self.empty.setText("Links einen Eintrag anklicken – rechts erscheint die Vorschau.")
            self.stack.setCurrentWidget(self.empty)
            self.cap.setText("")
            return
        spec = self.on_item(*k) if self.on_item else None
        if not spec:
            self.empty.setText("Keine Vorschau vorhanden.")
            self.stack.setCurrentWidget(self.empty)
            self.cap.setText("")
        else:
            kind, content, caption = spec[0], spec[1], spec[2] if len(spec) > 2 else ""
            banner = spec[3] if len(spec) > 3 else ""
            self.cap.setText(caption or "")
            if banner:
                self.banner.setText(banner)
                self.banner.setVisible(True)
            if kind == "pdf":
                from .imaging import load_pdf_copy
                try:
                    load_pdf_copy(self.pdfdoc, content, self)
                    self.stack.setCurrentWidget(self.pdfview)
                except Exception:
                    self.empty.setText("PDF konnte nicht geladen werden.")
                    self.stack.setCurrentWidget(self.empty)
            elif kind == "image":
                pm = QPixmap(str(content))
                if pm.isNull():
                    self.empty.setText("Bild konnte nicht geladen werden.")
                    self.stack.setCurrentWidget(self.empty)
                else:
                    self._pm = pm
                    box = self.stack.size()
                    self.img.setPixmap(pm.scaled(box, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                                       if pm.width() > box.width() or pm.height() > box.height() else pm)
                    self.stack.setCurrentWidget(self.img)
            else:
                self.html.setText(content)
                self.stack.setCurrentWidget(self.html)
        if self.actions_for:
            for text, fn in self.actions_for(*k):
                b = QPushButton(text)
                b.clicked.connect(fn)
                self.actbar.addWidget(b)
            self.actbar.addStretch()

    def _clear_actions(self):
        while self.actbar.count():
            it = self.actbar.takeAt(0)
            w = it.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _add_children(self, item, path, depth):
        if item.data(0, Qt.UserRole + 2):
            return
        item.setData(0, Qt.UserRole + 2, True)
        try:
            subs = sorted([d for d in Path(path).iterdir() if d.is_dir() and not d.name.startswith(".")],
                          key=lambda d: d.name.lower())
        except OSError:
            return
        for d in subs[:300]:
            n = count_media(d)
            ch = QTreeWidgetItem([d.name + (f"  ({n})" if n else "")])
            ch.setData(0, Qt.UserRole, str(d))
            ch.setIcon(0, icon("ordner", "#6b7280", 16))
            item.addChild(ch)
            if depth >= MAX_TIEFE:
                continue
            try:
                if any(x.is_dir() for x in d.iterdir()):
                    ch.addChild(QTreeWidgetItem(["…"]))      # Platzhalter → beim Aufklappen laden
            except OSError:
                pass

    def _expand(self, item):
        if item.childCount() == 1 and item.child(0).text(0) == "…" and item.child(0).data(0, Qt.UserRole) is None:
            item.takeChild(0)
            self._add_children(item, item.data(0, Qt.UserRole), 2)

    def current_path(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.UserRole) if it and it.data(0, Qt.UserRole + 3) is None else None

    def current_root_id(self):
        it = self.tree.currentItem()
        while it is not None and it.data(0, Qt.UserRole + 1) is None:
            it = it.parent()
        return it.data(0, Qt.UserRole + 1) if it else None

    def select_path(self, path):
        def walk(it):
            if it.data(0, Qt.UserRole) == path:
                return it
            for i in range(it.childCount()):
                r = walk(it.child(i))
                if r:
                    return r
        for i in range(self.tree.topLevelItemCount()):
            r = walk(self.tree.topLevelItem(i))
            if r:
                self.tree.setCurrentItem(r)
                return

    # ------------------------------------------------------------ Dateien
    def fill_files(self):
        self.files.setRowCount(0)
        p = self.current_path()
        if not p or not Path(p).exists():
            self.preview()
            return
        try:
            entries = sorted([e for e in os.scandir(p) if e.is_file() and not e.name.startswith(".")],
                             key=lambda e: e.name.lower())
        except OSError:
            entries = []
        self.files.setRowCount(min(len(entries), MAX_DATEIEN))
        for r, e in enumerate(entries[:MAX_DATEIEN]):
            ext = os.path.splitext(e.name)[1].lower()
            it = SortItem(e.name)
            it.setData(Qt.UserRole, e.path)
            it.setIcon(icon("bild" if ext in BILD_ENDUNGEN else "rechnung", "#6b7280", 16))
            self.files.setItem(r, 0, it)
            try:
                sz = SortItem(human(e.stat().st_size))
                sz.setData(_SORT, e.stat().st_size)
            except OSError:
                sz = SortItem("")
            sz.setForeground(Qt.gray)
            self.files.setItem(r, 1, sz)
        self.preview()

    def selected_file(self):
        rows = self.files.selectionModel().selectedRows()
        return self.files.item(rows[0].row(), 0).data(Qt.UserRole) if rows else None

    def preview(self):
        f = self.selected_file()
        self._pm = None
        if not f:
            p = self.current_path()
            self.empty.setText("Datei anklicken für die Vorschau" if p and Path(p).exists()
                               else "Ordner nicht erreichbar – ist die externe Festplatte angesteckt?" if p
                               else "Noch kein Ordner verknüpft – „+ Ordner verknüpfen …“")
            self.stack.setCurrentWidget(self.empty)
            self.cap.setText("")
            return
        ext = os.path.splitext(f)[1].lower()
        name = Path(f).name
        if ext in VORSCHAU:
            r = QImageReader(f)
            r.setAutoTransform(True)
            sz = r.size()
            box = QSize(max(self.stack.width(), 300), max(self.stack.height(), 300))
            if sz.isValid() and (sz.width() > box.width() or sz.height() > box.height()):
                r.setScaledSize(sz.scaled(box, Qt.KeepAspectRatio))
            img = r.read()
            if not img.isNull():
                self._pm = QPixmap.fromImage(img)
                self.img.setPixmap(self._pm)
                self.stack.setCurrentWidget(self.img)
                dims = f" · {sz.width()} × {sz.height()}" if sz.isValid() else ""
                self.cap.setText(f"{name}{dims} · Doppelklick öffnet im Bildprogramm")
                return
        if ext == ".pdf":
            from .imaging import load_pdf_copy
            try:
                load_pdf_copy(self.pdfdoc, f, self)
                self.stack.setCurrentWidget(self.pdfview)
                self.cap.setText(f"{name} · Doppelklick öffnet die Datei")
                return
            except Exception:
                pass
        self.empty.setText(("RAW-Datei – keine Vorschau.\n" if ext in RAW else "Keine Vorschau für diesen Dateityp.\n")
                           + "Doppelklick öffnet sie im Standardprogramm.")
        self.stack.setCurrentWidget(self.empty)
        self.cap.setText(name)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._pm is not None:
            box = self.img.size()
            pm = self._pm
            if pm.width() > box.width() or pm.height() > box.height():
                pm = pm.scaled(box, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.img.setPixmap(pm)

    def open_selected(self, *_):
        from .dialogs import open_file
        f = self.selected_file()
        if f:
            open_file(f)
