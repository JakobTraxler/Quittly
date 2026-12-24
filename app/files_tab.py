"""Reiter „Dokumente“: eigene Ordnerstruktur für PDFs & Co. (SVS, WKO, Verträge …)."""
import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMessageBox, QSplitter, QStackedWidget, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from . import dialogs as D
from .icons import icon, search_icon
from .tabs import Filling, add_row, button, cell, header, hint, make_table
from .imaging import load_pdf_copy

TRASH = "_Papierkorb"
DEFAULT_FOLDERS = ["SVS", "WKO", "Finanzamt", "Versicherungen", "Verträge"]


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024


class DropTable(QWidget):
    """Dateiliste, auf die man Dateien aus dem Explorer ziehen kann."""

    def __init__(self, on_drop):
        super().__init__()
        self.on_drop = on_drop
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = make_table(["Name", "Typ", "Größe", "Geändert"], stretch_col=0)
        self.table.setAcceptDrops(False)
        lay.addWidget(self.table)
        self.drop_hint = hint("Dateien einfach hierher ziehen oder „+ Neu“ klicken.")
        self.drop_hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.drop_hint)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files:
            self.on_drop(files)
            e.acceptProposedAction()


class FilesTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.addWidget(header("Dokumente", "Deine Ablage für alles, was nicht direkt eine Buchung ist: SVS-Bescheide, "
                                          "WKO-Vorschreibungen, Verträge, Versicherungen … Ordner und Unterordner frei "
                                          "anlegen, Dateien hineinziehen. Alles wird mitgesichert.", "#0f766e"))
        bar = QHBoxLayout()
        from .tabs import new_button
        bar.addWidget(new_button([("Dateien hochladen …", self.upload), ("Ordner", lambda: self.new_folder(top=True)),
                                  ("Unterordner", lambda: self.new_folder(top=False))]))
        bar.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("In allen Ordnern suchen …")
        search_icon(self.search)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill_files)
        self.search.setMaximumWidth(280)
        bar.addWidget(self.search)
        bar.addWidget(button("ordner|Im Explorer öffnen", self.open_explorer, "ghost"))
        lay.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setObjectName("folderTree")
        self.tree.setIconSize(QSize(18, 18))
        self.tree.currentItemChanged.connect(lambda *_: self.fill_files())
        split.addWidget(self.tree)
        self.files = DropTable(self.upload_files)
        self.table = self.files.table
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table._defaults[0] = 320
        self.table.doubleClicked.connect(self.open_selected)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._file_menu)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._folder_menu)
        self.table.itemSelectionChanged.connect(self.preview)
        split.addWidget(self.files)

        # Vorschau
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
        pv = QWidget()
        pl = QVBoxLayout(pv)
        pl.setContentsMargins(0, 0, 0, 0)
        self.prev_title = QLabel("<b>Vorschau</b>")
        pl.addWidget(self.prev_title)
        from .preview import FilePreview
        self.pv = FilePreview("dokumente", empty_text="Datei anklicken für eine Vorschau.\nDoppelklick öffnet sie.")
        self.pv.on_double = self.open_selected
        pl.addWidget(self.pv, 1)
        # Infokasten zu Belegen/Rechnungen (Buchung, Betrag …)
        self.info = QLabel()
        self.info.setObjectName("infoCard")
        self.info.setWordWrap(True)
        self.info.setMargin(10)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info_btns = QHBoxLayout()
        self.btn_goto = button("Zur Buchung", self.goto_linked)
        self.info_btns.addWidget(self.btn_goto)
        self.info_btns.addStretch()
        self.info_box = QWidget()
        ib = QVBoxLayout(self.info_box)
        ib.setContentsMargins(0, 6, 0, 0)
        ib.addWidget(self.info)
        ib.addLayout(self.info_btns)
        self.info_box.setVisible(False)
        pl.addWidget(self.info_box)
        self._linked = None
        split.addWidget(pv)
        split.setSizes([230, 520, 520])
        lay.addWidget(split, 1)

    # ------------------------------------------------------------ Pfade
    @property
    def root(self):
        r = self.main.db.data_dir / "Dokumente"
        if not r.exists():
            r.mkdir(parents=True)
            for f in DEFAULT_FOLDERS:
                (r / f).mkdir(exist_ok=True)
        return r

    def current_dir(self):
        it = self.tree.currentItem()
        return Path(it.data(0, Qt.UserRole)) if it else self.root

    def current_kind(self):
        """'doc' = eigene Ablage, 'belege' / 'rechnungen' = geschützte Bereiche von Quittly."""
        it = self.tree.currentItem()
        return (it.data(0, Qt.UserRole + 1) or "doc") if it else "doc"

    def protected(self):
        if self.current_kind() != "doc":
            QMessageBox.information(self, "Geschützter Bereich",
                                    "Belege und Rechnungen verwaltet Quittly selbst – hier kannst du sie ansehen, öffnen "
                                    "und umbenennen. Hinzufügen oder entfernen geht über die Buchung bzw. die Rechnung.")
            return True
        return False

    def _quittly_dirs(self):
        dd = self.main.db.data_dir
        return [("belege", "Belege", dd / "Belege"), ("rechnungen", "Rechnungen & Angebote", None)]

    # ------------------------------------------------------------ Anzeige
    def refresh(self):
        cur = str(self.current_dir()) if self.tree.currentItem() else str(self.root)
        self.tree.blockSignals(True)
        self.tree.clear()
        folder_icon = icon("ordner", "#0f766e", 18)

        def count(p):
            return sum(1 for f in p.rglob("*") if f.is_file())

        trash = self.root / TRASH
        n_alle = count(self.root) - (count(trash) if trash.exists() else 0)
        root_item = QTreeWidgetItem([f"Alle Dokumente  ({n_alle})"])
        root_item.setData(0, Qt.UserRole, str(self.root))
        root_item.setIcon(0, folder_icon)
        self.tree.addTopLevelItem(root_item)
        select = root_item

        def add(parent_item, path):
            nonlocal select
            for d in sorted([p for p in path.iterdir() if p.is_dir()], key=lambda p: (p.name == TRASH, p.name.lower())):
                n = count(d)
                it = QTreeWidgetItem([(f"{d.name}  ({n})" if n else d.name).replace(TRASH, "Papierkorb")])
                it.setData(0, Qt.UserRole, str(d))
                it.setIcon(0, icon("papierkorb", "#9ca3af", 18) if d.name == TRASH else folder_icon)
                parent_item.addChild(it)
                if str(d) == cur:
                    select = it
                add(it, d)

        add(root_item, self.root)

        # Geschützte Bereiche: Belege und Rechnungen/Angebote
        dd = self.main.db.data_dir

        def add_years(parent_item, path, kind, label_prefix=""):
            nonlocal select
            if not path.exists():
                return
            for d in sorted([p for p in path.iterdir() if p.is_dir()], key=lambda p: p.name, reverse=True):
                n = count(d)
                it = QTreeWidgetItem([f"{label_prefix}{d.name}  ({n})"])
                it.setData(0, Qt.UserRole, str(d))
                it.setData(0, Qt.UserRole + 1, kind)
                it.setIcon(0, icon("ordner", "#6b7280", 18))
                parent_item.addChild(it)
                if str(d) == cur:
                    select = it
        bel = QTreeWidgetItem([f"Belege  ({count(dd / 'Belege') if (dd / 'Belege').exists() else 0})"])
        bel.setData(0, Qt.UserRole, str(dd / "Belege"))
        bel.setData(0, Qt.UserRole + 1, "belege")
        bel.setIcon(0, icon("clip", "#E74011", 18))
        bel.setToolTip(0, "Alle Belege deiner Buchungen – geschützt, wird von Quittly verwaltet")
        self.tree.addTopLevelItem(bel)
        if str(dd / "Belege") == cur:
            select = bel
        add_years(bel, dd / "Belege", "belege")
        n_re = sum(count(dd / x) for x in ("Rechnungen", "Angebote") if (dd / x).exists())
        rea = QTreeWidgetItem([f"Rechnungen & Angebote  ({n_re})"])
        rea.setData(0, Qt.UserRole, str(dd / "Rechnungen"))
        rea.setData(0, Qt.UserRole + 1, "rechnungen")
        rea.setIcon(0, icon("rechnung", "#E74011", 18))
        rea.setToolTip(0, "Die fertigen PDFs deiner Rechnungen und Angebote – geschützt")
        self.tree.addTopLevelItem(rea)
        for sub in ("Rechnungen", "Angebote"):
            add_years(rea, dd / sub, "rechnungen", f"{sub} ")
        self.tree.expandAll()
        self.tree.setCurrentItem(select)
        self.tree.blockSignals(False)
        self.fill_files()

    def _links(self):
        """Pfad (relativ, klein) → ('buchung', id, text) bzw. ('dokument', id, text)."""
        db = self.main.db
        out = {}
        for a in db.q("SELECT a.pfad, b.id, b.datum, b.beschreibung, b.betrag FROM attachments a "
                      "JOIN bookings b ON b.id=a.booking_id"):
            out[str(a["pfad"]).replace("\\", "/").lower()] = ("buchung", a["id"],
                                                              f"{a['beschreibung']} · {a['betrag']:.2f} €".replace(".", ","))
        for d in db.q("SELECT id, typ, nummer, pdf_pfad FROM documents WHERE pdf_pfad IS NOT NULL AND pdf_pfad<>''"):
            out[str(d["pdf_pfad"]).replace("\\", "/").lower()] = ("dokument", d["id"], f"{d['typ']} {d['nummer'] or ''}")
        return out

    def fill_files(self, *_):
        q = self.search.text().strip().lower()
        kind = self.current_kind()
        dd = self.main.db.data_dir
        if q:                                      # Suche über Ablage, Belege und Rechnungen
            bases = [self.root] + [dd / x for x in ("Belege", "Rechnungen", "Angebote") if (dd / x).exists()]
            files = [f for b in bases for f in b.rglob("*")]
        else:
            base = self.current_dir()
            if kind == "rechnungen" and base == dd / "Rechnungen" and self.tree.currentItem() \
                    and self.tree.currentItem().parent() is None:
                files = [f for x in ("Rechnungen", "Angebote") if (dd / x).exists() for f in (dd / x).rglob("*")]
            elif kind != "doc":
                files = list(base.rglob("*")) if base.exists() else []
            elif base == self.root:                # „Alle Dokumente“ zeigt wirklich alle, mit dem Ordner davor
                files = [f for f in base.rglob("*") if TRASH not in f.parts]
            else:
                files = list(base.iterdir())
        rows = [f for f in files if f.is_file() and (not q or q in f.name.lower()) and not (q and TRASH in f.parts)]
        links = self._links() if (q or kind != "doc") else {}
        n_orphan = 0
        base_ist_wurzel = kind == "doc" and self.current_dir() == self.root
        with Filling(self.table) as t:
            for f in sorted(rows, key=lambda f: f.name.lower()):
                st = f.stat()
                try:
                    rel_root = f.relative_to(self.root)
                    in_docs = True
                except ValueError:
                    rel_root, in_docs = f.relative_to(dd), False
                name = str(rel_root).replace(TRASH, "Papierkorb") if q or base_ist_wurzel else f.name
                typ = f.suffix.upper().lstrip(".") or "–"
                color = None
                if not in_docs:
                    ln = links.get(f.relative_to(dd).as_posix().lower())
                    if ln:
                        typ = ln[2]
                    elif TRASH not in f.parts:
                        typ, color = "ohne Buchung", "#b45309"
                        n_orphan += 1
                add_row(t, [cell(name, data=str(f), bold=True), cell(typ, color=color),
                            cell(human_size(st.st_size), True, sort=st.st_size),
                            cell(datetime.fromtimestamp(st.st_mtime).strftime("%d.%m.%Y %H:%M"), sort=st.st_mtime)])
        if kind != "doc" and not q:
            txt = f"{len(rows)} Datei(en) · geschützter Bereich – ansehen, öffnen und umbenennen möglich"
            if n_orphan:
                txt += f" · {n_orphan} ohne Buchung"
            self.files.drop_hint.setText(txt)
        else:
            self.files.drop_hint.setText(f"{len(rows)} Datei(en) · Dateien hierher ziehen oder „+ Neu“ klicken.")
        self.preview()

    def selected_files(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [Path(self.table.item(r, 0).data(Qt.UserRole)) for r in rows]

    def update_info(self, f):
        """Infokasten: zu welcher Buchung / Rechnung gehört die Datei?"""
        db = self.main.db
        self._linked = None
        try:
            rel = f.relative_to(db.data_dir).as_posix()
        except ValueError:
            self.info_box.setVisible(False)
            return
        if rel.startswith("Dokumente/"):
            self.info_box.setVisible(False)
            return
        a = db.one("SELECT b.*, c.name kat FROM attachments a JOIN bookings b ON b.id=a.booking_id "
                   "LEFT JOIN categories c ON c.id=b.kategorie_id WHERE lower(replace(a.pfad,'\\','/'))=?",
                   (rel.lower(),))
        if a:
            job = db.job(a["job_id"]) if a["job_id"] else None
            from .core import eur, iso_to_de
            self.info.setText(f"<b>{'Einnahme' if a['art'] == 'E' else 'Ausgabe'}</b> vom {iso_to_de(a['datum'])}<br>"
                              f"{a['beschreibung']}<br><b>{eur(a['betrag'])}</b> · {a['kat'] or 'ohne Kategorie'}"
                              + (f"<br>Auftrag: {job['titel']}" if job else ""))
            self._linked = ("buchung", a["id"], a["art"])
            self.btn_goto.setText("Zur Buchung")
            self.btn_goto.setVisible(True)
        else:
            d = db.one("SELECT * FROM documents WHERE lower(replace(pdf_pfad,'\\','/'))=?", (rel.lower(),))
            if d:
                from .core import eur, iso_to_de
                self.info.setText(f"<b>{d['typ']} {d['nummer'] or ''}</b> vom {iso_to_de(d['datum'])}<br>"
                                  f"{(d['empfaenger'] or '').splitlines()[0] if d['empfaenger'] else ''}<br>"
                                  f"<b>{eur(db.document_total(d['id']))}</b> · {db.effective_status(d)}")
                self._linked = ("dokument", d["id"], d["typ"])
                self.btn_goto.setText(f"{d['typ']} öffnen")
                self.btn_goto.setVisible(True)
            else:
                self.info.setText("Diese Datei gehört zu keiner Buchung bzw. Rechnung (z. B. weil die Buchung "
                                  "gelöscht wurde). Du kannst sie bei einer Buchung über „Bearbeiten / Beleg anhängen“ "
                                  "wieder zuordnen.")
                self.btn_goto.setVisible(False)
        self.info_box.setVisible(True)

    def goto_linked(self):
        if not self._linked:
            return
        kind, rid, sub = self._linked
        db = self.main.db
        if kind == "buchung":
            ok = D.BookingDialog(db, sub, rid, parent=self).exec()
        else:
            ok = D.DocumentDialog(db, sub, rid, self).exec()
        if ok:
            self.main.changed()

    def preview(self):
        files = self.selected_files()
        if len(files) == 1:
            self.update_info(files[0])
        else:
            self.info_box.setVisible(False)
        if len(files) != 1:
            self.pv.clear("Datei anklicken für eine Vorschau.\nDoppelklick öffnet sie." if not files
                          else f"{len(files)} Dateien markiert.")
            self.prev_title.setText("<b>Vorschau</b>")
            return
        f = files[0]
        cap = self.pv.show_file(f)
        self.prev_title.setText(f"<b>{f.name}</b>" + (f"<span style='color:#8b93a1'> · {cap.split(' · ', 1)[1]}"
                                                       f"</span>" if " · " in cap else ""))

    # ------------------------------------------------------------ Dateizugriff
    def _release(self):
        """Vorschau schließen – sonst hält Quittly selbst die Datei offen und Windows sperrt sie."""
        self.pv.clear()
        QApplication.processEvents()

    def _safe(self, op, what):
        """Dateioperation mit Wiederholung, falls die Datei kurz gesperrt ist (z. B. OneDrive-Synchronisierung)."""
        import time
        self._release()
        last = None
        for _ in range(6):
            try:
                op()
                return True
            except PermissionError as e:
                last = e
                time.sleep(0.4)
                QApplication.processEvents()
            except FileExistsError:
                QMessageBox.warning(self, "Name schon vergeben", "Es gibt bereits eine Datei bzw. einen Ordner mit "
                                    "diesem Namen. Bitte einen anderen Namen wählen.")
                return False
            except OSError as e:
                QMessageBox.warning(self, f"{what} nicht möglich", str(e))
                return False
        QMessageBox.warning(self, f"{what} nicht möglich",
                            "Die Datei ist gerade in einem anderen Programm geöffnet oder wird von OneDrive "
                            "synchronisiert.\n\nBitte das PDF bzw. die Datei schließen (z. B. im PDF-Viewer oder "
                            "Browser), kurz warten und es dann noch einmal versuchen."
                            + (f"\n\n({last.filename})" if last and last.filename else ""))
        return False

    def _relink(self, old, new):
        """Nach dem Umbenennen eines Belegs/einer Rechnung die gespeicherten Verweise mitändern."""
        db = self.main.db
        try:
            o = old.relative_to(db.data_dir).as_posix()
            n = new.relative_to(db.data_dir).as_posix()
        except ValueError:
            return
        db.run("UPDATE attachments SET pfad=? WHERE lower(replace(pfad,'\\','/'))=?", (n, o.lower()))
        db.run("UPDATE documents SET pdf_pfad=? WHERE lower(replace(pdf_pfad,'\\','/'))=?", (n, o.lower()))

    @staticmethod
    def _clean_name(name):
        bad = set('\\/:*?"<>|')
        name = (name or "").strip().rstrip(".")
        return "".join("-" if c in bad else c for c in name)

    # ------------------------------------------------------------ Aktionen
    def upload(self):
        if self.protected():
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Dokumente hochladen", str(Path.home() / "Downloads"),
                                                "Dokumente (*.pdf *.png *.jpg *.jpeg *.docx *.xlsx *.txt);;Alle Dateien (*)")
        if files:
            self.upload_files(files)

    def upload_files(self, files):
        if self.current_kind() != "doc":
            self.protected()
            return
        target = self.current_dir()
        n = 0
        for f in files:
            src = Path(f)
            if src.is_dir():
                continue
            dst = target / src.name
            i = 2
            while dst.exists():
                dst = target / f"{src.stem} ({i}){src.suffix}"
                i += 1
            shutil.copy2(src, dst)
            n += 1
        self.refresh()
        self.main.statusBar().showMessage(f"{n} Datei(en) nach „{target.name}“ hochgeladen", 6000)

    def new_folder(self, top):
        if self.protected():
            return
        base = self.root if top else self.current_dir()
        name, ok = QInputDialog.getText(self, "Neuer Ordner", f"Name des {'Ordners' if top else 'Unterordners'} "
                                        f"in „{'Dokumente' if base == self.root else base.name}“:")
        name = (name or "").strip().replace("/", "-").replace("\\", "-")
        if ok and name:
            (base / name).mkdir(parents=True, exist_ok=True)
            self.refresh()

    def rename(self):
        files = self.selected_files()
        if files:                      # markierte Datei umbenennen
            return self._rename_file(files[0])
        if self.current_kind() != "doc":
            QMessageBox.information(self, "Umbenennen", "Ordner in diesem Bereich verwaltet Quittly selbst. Du kannst "
                                    "aber einzelne Dateien umbenennen.")
            return
        d = self.current_dir()
        if d == self.root:
            QMessageBox.information(self, "Umbenennen", "Bitte links einen Ordner oder rechts eine Datei auswählen.")
            return
        name, ok = QInputDialog.getText(self, "Ordner umbenennen", "Neuer Name:", text=d.name)
        name = self._clean_name(name)
        if ok and name and name != d.name:
            new = d.with_name(name)
            if new.exists():
                QMessageBox.warning(self, "Name schon vergeben", f"Es gibt bereits einen Ordner „{name}“.")
                return
            if self._safe(lambda: d.rename(new), "Umbenennen"):
                self.refresh()

    def _rename_file(self, f):
        name, ok = QInputDialog.getText(self, "Datei umbenennen", "Neuer Name:", text=f.stem)
        name = self._clean_name(name)
        if ok and name and name != f.stem:
            new = f.with_name(name + f.suffix)
            if new.exists():
                QMessageBox.warning(self, "Name schon vergeben", f"Es gibt bereits eine Datei „{new.name}“.")
                return
            if self._safe(lambda: f.rename(new), "Umbenennen"):
                self._relink(f, new)
                self.refresh()
            else:
                self.preview()

    def move(self):
        if self.protected():
            return
        files = self.selected_files()
        if not files:
            QMessageBox.information(self, "Verschieben", "Bitte zuerst Dateien in der Liste markieren.")
            return
        folders = [self.root] + sorted([p for p in self.root.rglob("*") if p.is_dir()], key=lambda p: str(p).lower())
        labels = ["Dokumente (oberste Ebene)"] + [str(p.relative_to(self.root)) for p in folders[1:]]
        choice, ok = QInputDialog.getItem(self, "Verschieben nach", f"{len(files)} Datei(en) verschieben nach:",
                                          labels, 0, False)
        if ok:
            target = folders[labels.index(choice)]
            for f in files:
                dst = target / f.name
                i = 2
                while dst.exists():
                    dst = target / f"{f.stem} ({i}){f.suffix}"
                    i += 1
                if not self._safe(lambda f=f, dst=dst: shutil.move(str(f), str(dst)), "Verschieben"):
                    break
            self.refresh()

    def delete(self):
        if self.protected():
            return
        files = self.selected_files()
        trash = self.root / TRASH
        if files:
            if QMessageBox.question(self, "Löschen?", f"{len(files)} Datei(en) in den Papierkorb verschieben?") \
                    != QMessageBox.Yes:
                return
            trash.mkdir(exist_ok=True)
            for f in files:
                if TRASH in f.parts:
                    ok = self._safe(f.unlink, "Löschen")
                else:
                    dst = trash / f.name
                    i = 2
                    while dst.exists():
                        dst = trash / f"{f.stem} ({i}){f.suffix}"
                        i += 1
                    ok = self._safe(lambda f=f, dst=dst: shutil.move(str(f), str(dst)), "Löschen")
                if not ok:
                    break
            self.refresh()
            return
        d = self.current_dir()
        if d == self.root:
            return
        if any(d.iterdir()):
            if QMessageBox.question(self, "Ordner löschen?", f"Ordner „{d.name}“ ist nicht leer. Mit Inhalt in den "
                                    "Papierkorb verschieben?") != QMessageBox.Yes:
                return
            trash.mkdir(exist_ok=True)
            if not self._safe(lambda: shutil.move(str(d), str(trash / f"{d.name}_{datetime.now():%Y%m%d%H%M%S}")),
                              "Löschen"):
                return
        else:
            if not self._safe(d.rmdir, "Löschen"):
                return
        self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.refresh()

    def open_selected(self, *_):
        for f in self.selected_files():
            D.open_file(f)

    def _file_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        idx = self.table.indexAt(pos)
        if idx.isValid() and idx.row() not in {i.row() for i in self.table.selectedIndexes()}:
            self.table.selectRow(idx.row())
        m = QMenu(self)
        n = len(self.selected_files())
        if n:
            m.addAction("Öffnen", self.open_selected)
            if n == 1:
                m.addAction("Umbenennen …", self.rename)
            m.addAction("Verschieben nach …", self.move)
            m.addSeparator()
            m.addAction(f"Löschen ({n})" if n > 1 else "Löschen", self.delete)
            m.addSeparator()
        m.addAction("Dateien hochladen …", self.upload)
        m.addAction(icon("ordner", "#6b7280", 16), "Im Explorer öffnen", self.open_explorer)
        m.exec(self.table.viewport().mapToGlobal(pos))

    def _folder_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        it = self.tree.itemAt(pos)
        if it:
            self.tree.setCurrentItem(it)
        self.table.clearSelection()
        m = QMenu(self)
        m.addAction("+ Ordner", lambda: self.new_folder(top=True))
        if it:
            m.addAction("+ Unterordner", lambda: self.new_folder(top=False))
            m.addAction("Umbenennen …", self.rename)
            m.addAction("Löschen …", self.delete)
        m.addSeparator()
        m.addAction(icon("ordner", "#6b7280", 16), "Im Explorer öffnen", self.open_explorer)
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def open_explorer(self):
        D.open_file(self.current_dir())
