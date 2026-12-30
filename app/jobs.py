"""Aufträge: das Herzstück eines Shootings/Gigs – Kunde, Termin, Ort, Status, Foto-Ordner,
verknüpfte Angebote/Rechnungen, Einnahmen/Ausgaben, Fahrten, Packliste und Auswertung."""
import json
import re
from html import escape as html_escape
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QDate, QSettings, QTimer, QUrl, Qt
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QScrollArea, QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget, QAbstractItemView)

from .tablekit import SORT as _SORT, SortItem  # Zahlen/Datum richtig sortieren
from . import dialogs as D
from .core import JOB_ARTEN, JOB_PHASEN, amp, eur, iso_to_de, summe, uhrzeit
from .icons import check, icon, push, rich, search_icon
from . import theme as T
from .tabs import (GREEN, RED, Filling, leer_menue, new_button, such_feld, add_row, button, cell, header, hint, make_table, selected_id,
                   selected_ids)


def _size(b):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if b < 1024 or unit == "TB":
            return f"{b:.0f} {unit}" if unit in ("B", "KB") else f"{b:.1f} {unit}".replace(".", ",")
        b /= 1024


def status_combo(db, current, on_change):
    cb = QComboBox()
    cb.setObjectName("cellCombo")
    names = [x["name"] for x in db.job_statuses()]
    if current and current not in names:
        names.append(current)
    cb.addItems(names)
    cb.setCurrentText(current or names[0])

    def paint(t):
        cb.setStyleSheet(f"QComboBox#cellCombo {{ background:{T.d(db.job_status_info(t)['farbe'])}; "
                         "border-color:transparent; font-weight:600; }")
    paint(cb.currentText())
    cb.currentTextChanged.connect(lambda t: (paint(t), on_change(t)))
    return cb


# ====================================================================== Reiter
class JobsTab(QWidget):
    COLS = ["Datum", "Auftrag", "Kunde", "Ort", "Status", "Liefertermin", "Angebote & Rechnungen", "Gewinn"]

    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.addWidget(header("Aufträge", "Ein Auftrag = ein Shooting bzw. Gig. Hier hängen Angebote, Rechnungen, "
                             "Einnahmen/Ausgaben, Fahrten und die Foto-Ordner zusammen."))
        self.inner = QTabWidget()
        lay.addWidget(self.inner, 1)
        pg = QWidget()
        lay = QVBoxLayout(pg)
        lay.setContentsMargins(0, 8, 0, 0)
        self.inner.addTab(pg, "Liste")
        from .jobcal import JobCalendar
        self.cal = JobCalendar(main, self)
        self.inner.addTab(self.cal, "Kalender")
        self.inner.setCurrentIndex(int(QSettings("Quittly", "Quittly").value("auftraege/ansicht", 0) or 0))
        self.inner.currentChanged.connect(self._view_changed)
        bar = QHBoxLayout()
        bar.addWidget(new_button([("Neuer Auftrag", self.new)]))
        self.filter = QComboBox()
        self.fill_filter()
        self.filter.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.filter)
        bar.addStretch()
        self.search = such_feld("Suchen (Titel, Kunde, Ort) …", self.refresh)
        bar.addWidget(self.search)
        lay.addLayout(bar)
        from .listfilter import ListFilter
        self.lf = ListFilter("auftraege", main.db, kunde_typ="Kunde")
        self.lf.changed.connect(self.refresh)
        lay.addWidget(self.lf)
        self.table = make_table(self.COLS)
        from . import spalten
        spalten.einrichten(self.table, "auftraege", main, self.refresh, bar, self.search, ende=[7])
        self.table._defaults.update({0: 92, 1: 180, 2: 150, 3: 120, 4: 168, 5: 96, 6: 245})
        self.table.doubleClicked.connect(self.double)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._row_menu)
        self.table.viewport().installEventFilter(self)
        self.table.viewport().setMouseTracking(True)
        from .dnd import enable_row_drag
        enable_row_drag(self.table, "job")
        self.table.setDragDropMode(QAbstractItemView.DragDrop)
        self.table.setAcceptDrops(True)
        self.table.viewport().setAcceptDrops(True)
        lay.addWidget(self.table, 1)
        self.sum = QLabel()
        self.sum.setObjectName("sumLabel")
        self.sum.setAlignment(Qt.AlignRight)
        lay.addWidget(self.sum)

    CHIP = {"Entwurf": ("#f3f4f6", "#4b5563", "Entwurf"), "Offen": ("#fef3c7", "#92400e", "Offen"),
            "Überfällig": ("#fee2e2", "#b91c1c", "Überfällig"), "Bezahlt": ("#d1fae5", "#047857", "Bezahlt"),
            "Storniert": ("#f3f4f6", "#9ca3af", "Storniert"), "Gesendet": ("#dbeafe", "#1d4ed8", "Angebot"),
            "Angenommen": ("#d1fae5", "#047857", "Angebot angenommen"), "Abgelehnt": ("#fee2e2", "#b91c1c", "Angebot abgelehnt")}

    def doc_chips(self, docs):
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(4, 2, 4, 2)
        hl.setSpacing(4)
        db = self.main.db
        for d in docs[:3]:
            st = db.effective_status(d)
            bg, fg, label = self.CHIP.get(st, ("#f3f4f6", "#374151", st))
            if st == "Entwurf" and d["typ"] == "Angebot":
                label = "Angebots-Entwurf"
            b = QPushButton(f"{label} {eur(db.document_total(d['id']))}")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"{d['typ']} {d['nummer'] or '(Entwurf)'} – Klick öffnet")
            b.setStyleSheet(f"QPushButton {{ background:{bg}; color:{fg}; border:none; border-radius:9px; "
                            f"padding:2px 8px; font-size:11px; font-weight:600; }} QPushButton:hover {{ "
                            f"border:1px solid {fg}; }}")
            b.clicked.connect(lambda _=False, did=d["id"], typ=d["typ"]: self.open_doc(did, typ))
            hl.addWidget(b)
        if len(docs) > 3:
            more = QLabel(f"+{len(docs) - 3}")
            more.setStyleSheet(f"color:{T.d('#6b7280')}; font-size:11px")
            hl.addWidget(more)
        hl.addStretch()
        return w

    def open_doc(self, did, typ):
        D.DocumentDialog(self.main.db, typ, did, self).exec()
        self.main.changed()

    def fill_filter(self):
        cur = self.filter.currentText()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItems(["Aktive Aufträge", "Alle (Jahr)"] + [x["name"] for x in self.main.db.job_statuses()])
        i = self.filter.findText(cur)
        self.filter.setCurrentIndex(max(i, 0))
        self.filter.blockSignals(False)

    def edit_statuses(self):
        if JobStatusDialog(self.main.db, self).exec():
            self.fill_filter()
            self.main.changed()

    def _view_changed(self, i):
        QSettings("Quittly", "Quittly").setValue("auftraege/ansicht", i)
        self.refresh()

    def refresh(self):
        if self.inner.currentIndex() == 1:
            self.cal.refresh()
            return
        db = self.main.db
        f = self.filter.currentText()
        order = [x["name"] for x in db.job_statuses()]
        self.lf.fill_contacts()
        year = self.main.year()
        if f == "Aktive Aufträge":
            rows = [j for j in db.jobs(search=self.search.text()) if db.job_open(j)]
            rows.sort(key=lambda j: j["datum"] or "9999")
        elif f == "Alle (Jahr)":
            rows = db.jobs(year, search=self.search.text())
        else:
            rows = db.jobs(year, status=f, search=self.search.text())
        rows = [j for j in rows if self.lf.match(j["datum"] or j["erstellt"], j["contact_id"])]
        names = {r["id"]: db.contact_label(r) for r in db.contacts()}
        today = datetime.now().date().isoformat()
        tot_gew = 0.0
        self.table._grouped = self.lf.grouped()
        if self.table._grouped:
            rows = sorted(rows, key=lambda j: j["datum"] or j["erstellt"] or "", reverse=True)
        last = [None]
        from .listfilter import add_group_row, month_label
        with Filling(self.table) as t:
            for j in rows:
                dkey = (j["datum"] or j["erstellt"] or "")[:7]
                if t._grouped and dkey != last[0]:
                    last[0] = dkey
                    n = sum(1 for x in rows if (x["datum"] or x["erstellt"] or "")[:7] == dkey)
                    add_group_row(t, f"{month_label(dkey + '-01') if dkey else 'Ohne Datum'}  ·  {n} "
                                     f"{'Auftrag' if n == 1 else 'Aufträge'}",
                                  add_row)
                s = db.job_summary(j["id"])
                tot_gew += s["gewinn"]
                n_dirs = len(db.folders(job_id=j["id"]))
                late = db.job_late(j, today)
                docs = db.job_documents(j["id"])
                r = add_row(t, [
                    cell(iso_to_de(j["datum"]) if j["datum"] else "—", data=j["id"], sort=j["datum"] or "9999"),
                    cell(j["titel"] or "(ohne Titel)", bold=True, ic=("brille", "#7c3aed") if j["privat"] else None),
                    cell(names.get(j["contact_id"], ""), data=j["contact_id"]),
                    cell(j["ort"]), cell("", sort=order.index(j["status"])
                                                         if j["status"] in order else 99),
                    cell(iso_to_de(j["liefertermin"]) if j["liefertermin"] else "", sort=j["liefertermin"] or "",
                         color=RED if late else None, bold=bool(late)),
                    cell("", sort=sum(db.document_total(d["id"]) for d in docs)),
                    cell(eur(s["gewinn"]) if (s["einnahmen"] or s["ausgaben"] or s["fahrten"]) else "", True,
                         sort=s["gewinn"], color=GREEN if s["gewinn"] >= 0 else RED)])
                t.item(r, 1).setToolTip((j["art"] or "") + (f" · Klick aufs Ordnersymbol öffnet "
                                                            f"{'den Ordner' if n_dirs == 1 else 'die Ordner'}"
                                                            if n_dirs else ""))
                t.item(r, 1).setData(Qt.UserRole + 5, n_dirs)
                if n_dirs:
                    t.item(r, 1).setIcon(icon("ordner", "#db2777", 18))
                if docs:
                    t.setCellWidget(r, 6, self.doc_chips(docs))
                t.setCellWidget(r, 4, status_combo(db, j["status"],
                                                   lambda st, jid=j["id"]: self.set_status(jid, st)))
        umsatz = sum(db.job_summary(j["id"])["verrechnet"] for j in rows)
        self.sum.setText(f"{len(rows)} {'Auftrag' if len(rows) == 1 else 'Aufträge'}  ·  verrechnet {eur(umsatz)}  ·  Gewinn: <b>{eur(tot_gew)}</b>"
                         + ("  ·  aktive Aufträge aus allen Jahren" if f == "Aktive Aufträge" and year else ""))

    # Klick aufs Ordnersymbol in der Spalte „Auftrag“ öffnet den verknüpften Ordner direkt
    def _on_folder_icon(self, pos):
        idx = self.table.indexAt(pos)
        if not idx.isValid() or idx.column() != 1:
            return None
        it = self.table.item(idx.row(), 1)
        if not it or not it.data(Qt.UserRole + 5):
            return None
        rect = self.table.visualRect(idx)
        return idx.row() if pos.x() - rect.left() < 28 else None

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.table.viewport() and ev.type() in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            return self._drop(ev)
        if obj is self.table.viewport():
            if ev.type() == QEvent.MouseMove:
                obj.setCursor(Qt.PointingHandCursor if self._on_folder_icon(ev.position().toPoint()) is not None
                              else Qt.ArrowCursor)
            elif ev.type() == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
                row = self._on_folder_icon(ev.position().toPoint())
                if row is not None:
                    self.open_job_folders(self.table.item(row, 0).data(Qt.UserRole))
                    return True
        return super().eventFilter(obj, ev)

    def _drop(self, ev):
        """Buchung/Fahrt/Rechnung auf einen Auftrag ziehen = verknüpfen; Dateien = in den Auftragsordner kopieren."""
        from PySide6.QtCore import QEvent
        from . import dnd
        pl = dnd.payload(ev)
        files = dnd.local_files(ev) if pl is None and ev.source() is not self.table else []
        if (pl is None or pl["kind"] == "job") and not files:
            ev.ignore()
            return True
        row = self.table.rowAt(ev.position().toPoint().y())
        it = self.table.item(row, 0) if row >= 0 else None
        jid = it.data(Qt.UserRole) if it else None
        if not jid:
            ev.ignore()
            return True
        if ev.type() != QEvent.Drop:
            self.table.selectRow(row)
            ev.setDropAction(Qt.LinkAction if pl else Qt.CopyAction)
            ev.accept()
            return True
        ev.setDropAction(Qt.LinkAction if pl else Qt.CopyAction)
        ev.accept()
        db = self.main.db
        j = db.job(jid)
        if pl:
            n = dnd.link_to_job(db, pl["kind"], pl["ids"], jid)
            self.main.statusBar().showMessage(f"{n} Eintrag/Einträge mit „{j['titel'] or 'Auftrag'}“ verknüpft", 6000)
        else:
            target, internal = dnd.job_target_folder(db, jid)
            try:
                out = dnd.copy_into(files, target)
            except OSError as e:
                QMessageBox.warning(self, "Kopieren nicht möglich", str(e))
                return True
            if internal and not any(Path(f["pfad"]) == target for f in db.folders(job_id=jid)):
                db.add_folder(str(target), "Dateien", job_id=jid)
            self.main.statusBar().showMessage(f"{len(out)} Datei(en) nach „{target}“ kopiert", 8000)
        self.main.changed()
        return True

    def open_job_folders(self, jid):
        fs = self.main.db.folders(job_id=jid)
        if not fs:
            return
        if len(fs) == 1:
            return self._open_dir(fs[0]["pfad"])
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QCursor
        m = QMenu(self)
        for f in fs:
            m.addAction(icon("ordner", "#db2777", 16), f["name"] or Path(f["pfad"]).name,
                        lambda p=f["pfad"]: self._open_dir(p))
        m.exec(QCursor.pos())

    def _open_dir(self, p):
        if not Path(p).exists():
            QMessageBox.information(self, "Nicht gefunden", f"Der Ordner ist nicht erreichbar:\n{p}\n\n"
                                    "Ist die externe Festplatte angesteckt?")
            return
        D.open_file(p)

    def create_doc(self, typ):
        jid = selected_id(self.table)
        if not jid:
            QMessageBox.information(self, "Auftrag wählen", f"Bitte zuerst den Auftrag anklicken, für den das {typ} "
                                    "erstellt werden soll.")
            return
        create_doc_for_job(self.main.db, jid, typ, self)
        self.main.changed()

    def set_status(self, jid, st, hinweis=True):
        from .kalkulation import abschluss_hinweis, wurde_fertig
        db = self.main.db
        j = db.job(jid)
        db.run("UPDATE jobs SET status=? WHERE id=?", (st, jid))
        if hinweis and j and wurde_fertig(db, j["status"], st):     # erst, wenn Liste und Menü fertig sind
            QTimer.singleShot(0, self, lambda: abschluss_hinweis(self.main, jid))

    def new(self):
        dlg = JobDialog(self.main, None, self)
        ok = dlg.exec()
        if ok:
            self.main.changed()
        else:
            self.refresh()
        if dlg.jid:
            self.ensure_visible(dlg.jid)

    def double(self, idx):
        it = self.table.item(idx.row(), idx.column())
        if idx.column() == 2 and it and it.data(Qt.UserRole):
            return self.main.open_item("contact", it.data(Qt.UserRole), self)
        self.edit()

    def edit(self, *_):
        jid = selected_id(self.table)
        if jid:
            JobDialog(self.main, jid, self).exec()
            self.main.changed()
            self.ensure_visible(jid)

    def _row_menu(self, pos):
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            leer_menue(self.table, pos, [("+ Auftrag", self.new)])
            return
        if not idx.isValid() or not self.table.item(idx.row(), 0) or \
                self.table.item(idx.row(), 0).data(Qt.UserRole) is None:
            return
        if idx.row() not in {i.row() for i in self.table.selectedIndexes()}:
            self.table.selectRow(idx.row())
        ids = [i for i in selected_ids(self.table) if i]
        db = self.main.db
        m = QMenu(self)
        if len(ids) == 1:
            jid = ids[0]
            j = db.job(jid)
            m.addAction("Öffnen", self.edit)
            m.addAction("Umbenennen …", self.rename)
            m.addSeparator()
            m.addAction("+ Angebot", lambda: self.create_doc("Angebot"))
            rm = invoice_menu(self, db, lambda: jid, self.main.changed)
            rm.setTitle("+ Rechnung")
            m.addMenu(rm)
            m.addAction(icon("ordner", "#6b7280", 16), "Ordner öffnen", lambda: self.open_job_folders(jid))
            if j and j["contact_id"]:
                m.addAction("Kunde öffnen", lambda: self.main.open_item("contact", j["contact_id"], self))
            from . import docops
            c = db.one("SELECT * FROM contacts WHERE id=?", (j["contact_id"],)) if j and j["contact_id"] else None
            m.addAction(icon("mail", "#6b7280", 16), "E-Mail an den Kunden …",
                        lambda: docops.contact_mail(db, c, self, j, "termin" if not docops.anlass_fehlt("termin", j) else "frei"))
            m.addSeparator()
        sm = m.addMenu("Status setzen")
        for st in db.job_statuses():
            sm.addAction(st["name"], lambda n=st["name"]: ([self.set_status(i, n, len(ids) == 1) for i in ids], self.main.changed()))
        sm.addSeparator()
        sm.addAction("Status anpassen …", self.edit_statuses)
        m.addSeparator()
        m.addAction(f"Löschen ({len(ids)}) …" if len(ids) > 1 else "Löschen …", self.delete)
        m.exec(self.table.viewport().mapToGlobal(pos))

    def rename(self):
        jid = selected_id(self.table)
        j = self.main.db.job(jid) if jid else None
        if not j:
            return
        name, ok = QInputDialog.getText(self, "Auftrag umbenennen", "Neuer Titel:", text=j["titel"] or "")
        if ok and name.strip():
            self.main.db.run("UPDATE jobs SET titel=? WHERE id=?", (name.strip(), jid))
            self.main.changed()

    def _visible_ids(self):
        return {self.table.item(r, 0).data(Qt.UserRole) for r in range(self.table.rowCount())
                if self.table.item(r, 0)}

    def ensure_visible(self, jid):
        """Ein gespeicherter Auftrag, der wegen Filter/Jahr/Suche nicht in der Liste steht: Hinweis + hinspringen."""
        db = self.main.db
        j = db.job(jid)
        if not j or jid in self._visible_ids():
            return
        f = self.filter.currentText()
        why = []
        if self.search.text().strip():
            why.append(f"er passt nicht zur Suche „{self.search.text().strip()}“")
        if f == "Aktive Aufträge" and not db.job_open(j):
            why.append(f"er hat den Status „{j['status']}“ und gilt damit als erledigt")
        elif f == "Alle (Jahr)":
            why.append(f"er liegt nicht im Jahr {self.main.year()}")
        elif f not in ("Aktive Aufträge", "Alle (Jahr)") and j["status"] != f:
            why.append(f"er hat den Status „{j['status']}“")
        mb = QMessageBox(self)
        mb.setWindowTitle("Auftrag gespeichert")
        mb.setText(f"„{j['titel']}“ ist gespeichert, wird aber in der aktuellen Ansicht nicht angezeigt"
                   + (" – " + " und ".join(why) if why else "") + ".")
        show = mb.addButton("Anzeigen", QMessageBox.AcceptRole)
        mb.addButton("OK", QMessageBox.RejectRole)
        mb.exec()
        if mb.clickedButton() is not show:
            return
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        i = self.filter.findText(j["status"] or "")
        self.filter.setCurrentIndex(i if i >= 0 else self.filter.findText("Alle (Jahr)"))
        self.refresh()
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0) and self.table.item(r, 0).data(Qt.UserRole) == jid:
                self.table.selectRow(r)
                self.table.scrollToItem(self.table.item(r, 0))
                break

    def delete(self):
        ids = selected_ids(self.table)
        if not ids:
            return
        if QMessageBox.question(self, "Auftrag löschen?",
                                f"{len(ids)} Auftrag/Aufträge löschen?\n\nRechnungen, Buchungen, Fahrten und die Foto-"
                                "Ordner selbst bleiben erhalten – nur die Verknüpfung wird entfernt.") != QMessageBox.Yes:
            return
        for jid in ids:
            self.main.db.delete_job(jid)
        self.main.changed()


def _anzahlung_items(db, jid, exclude_doc=None):
    """Abzugszeilen für fertige Anzahlungsrechnungen des Auftrags."""
    out = []
    for d in db.job_documents(jid):
        if d["typ"] == "Rechnung" and (d["rechnungsart"] or "") == "anzahlung" and \
                d["status"] not in ("Entwurf", "Storniert") and d["id"] != exclude_doc:
            out.append(dict(beschreibung=f"abzüglich Anzahlung {d['nummer'] or ''}".strip(),
                            details=f"Rechnung vom {iso_to_de(d['datum'])}" if d["datum"] else "", menge=1,
                            einheit="Pauschal", preis=-round(db.document_total(d["id"]), 2)))
    return out


def _dedupe(db, jid, items):
    """Positionen, die schon auf einer anderen Rechnung des Auftrags stehen, weglassen (→ Hinweis)."""
    billed = db.job_billed_texts(jid)
    keep, skipped = [], []
    for i in items:
        txt = (i["beschreibung"] or "").strip().lower()
        if txt and txt in billed and not i.get("_trip") and i["preis"] >= 0:
            skipped.append(i["beschreibung"])
        else:
            keep.append(i)
    return keep, skipped


def kontakt_vor_ort(j, ex):
    """(Name, Telefon) – bis 1.0.1 gab es dafür zwei Stellen („Ansprechpartner“ und „Kontakt Location“). Was dort
    steht, wird hier zusammengeführt; es geht nichts verloren."""
    ap, tel = (j.get("ansprechpartner") or "").strip(), (j.get("telefon") or "").strip()
    alt = (ex.get("loc_kontakt") or "").strip()
    if not alt or alt.lower() in f"{ap} {tel}".lower():
        return ap, tel
    if not ap:
        m = None if tel else re.search(r"[+0]\d[\d /()\-]{4,}$", alt)
        return (alt[:m.start()].rstrip(" ,;:–-"), m[0].strip()) if m else (alt, tel)
    return f"{ap} · {alt}", tel


def create_doc_for_job(db, jid, typ, parent, empty=False):
    """Angebot/Rechnung für einen Auftrag anlegen – Kunde und Titel vorausgefüllt, eine Rechnung übernimmt die
    Positionen aus dem (angenommenen) Angebot, offene Fahrten/Miete/Verlängerung und zieht fertige Anzahlungen ab.
    Schon verrechnete Positionen werden nicht doppelt übernommen. Gibt True zurück, wenn gespeichert wurde."""
    j = db.job(jid)
    preset = {"contact_id": j["contact_id"], "betreff": j["titel"] or ""}
    art = ""
    if typ == "Rechnung" and not empty:
        _offer, items = _offer_items(db, jid)
        items += db.job_prefill_items(jid)
        items, skipped = _dedupe(db, jid, items)
        anz = _anzahlung_items(db, jid)
        if anz:
            art = "schluss"
            items += anz
        if items:
            preset["items"] = items
        info = _prefill_info(items) if db.job_prefill_items(jid) else ""
        if anz:
            info = (info + "\n" if info else "") + f"Anzahlung(en) abgezogen: {len(anz)}."
        if skipped:
            info = (info + "\n" if info else "") + ("Schon auf einer anderen Rechnung dieses Auftrags und daher "
                                                   "weggelassen: " + ", ".join(skipped) + ".")
        if info:
            preset["info"] = info
    if typ == "Rechnung":        # Leistung war am Auftragstag, nicht heute
        preset["liefer"] = db.leistungstag(jid)
    dlg = D.DocumentDialog(db, typ, None, parent, job_id=jid, preset=preset)
    ok = dlg.exec()
    if getattr(dlg, "did", None) and art:
        db.run("UPDATE documents SET rechnungsart=? WHERE id=?", (art, dlg.did))
    return bool(ok)


def _prefill_info(items):
    n_t = sum(1 for i in items if i.get("_trip"))
    n_m = sum(1 for i in items if i["beschreibung"].startswith("Miete "))
    n_v = sum(1 for i in items if i["beschreibung"] == "Verlängerung")
    if not (n_t or n_m or n_v):
        return ""
    parts = ([f"{n_t} Fahrt(en)"] if n_t else []) + ([f"{n_m} Mietgegenstand/-gegenstände"] if n_m else []) + \
        (["Verlängerung"] if n_v else [])
    return ("Aus dem Auftrag übernommen: " + ", ".join(parts) + ".\nBitte prüfen – was nicht passt, einfach "
            "löschen. (Abschalten: Einstellungen → Buchhaltung & Texte → Rechnungen)")


def _offer_items(db, jid):
    offers = [d for d in db.job_documents(jid) if d["typ"] == "Angebot" and d["status"] != "Abgelehnt"]
    offers.sort(key=lambda d: (d["status"] != "Angenommen", d["datum"] or ""))
    if not offers:
        return None, []
    o = offers[0]
    return o, [dict(beschreibung=i["beschreibung"], details=i["details"], menge=i["menge"], einheit=i["einheit"],
                    preis=i["preis"], rabatt=i["rabatt"]) for i in db.document_items(o["id"])]


def _verl_item(db, jid):
    ex = db.job_extra(db.job(jid))
    std, satz = float(ex.get("verl_std") or 0), float(ex.get("verl_satz") or 0)
    if not std or not satz:
        return None
    return dict(beschreibung="Verlängerung", details=f"{eur(std, False).rstrip('0').rstrip(',')} Std. über die "
                                                      f"vereinbarte Zeit hinaus", menge=std, einheit="Std", preis=satz)


def _new_job_invoice(db, jid, parent, items, betreff, art=""):
    j = db.job(jid)
    preset = {"contact_id": j["contact_id"], "betreff": betreff, "items": items}
    if any(i.get("_trip") or i["beschreibung"].startswith("Miete ") for i in items):
        preset["info"] = _prefill_info(items)
    dlg = D.DocumentDialog(db, "Rechnung", None, parent, job_id=jid, preset=preset)
    ok = dlg.exec()
    if dlg.did and art:
        db.run("UPDATE documents SET rechnungsart=? WHERE id=?", (art, dlg.did))
    return bool(ok or dlg.did)


def add_verlaengerung(db, jid, parent):
    """Verlängerungsstunden auf den Rechnungsentwurf des Auftrags setzen (oder neue Rechnung anlegen)."""
    it = _verl_item(db, jid)
    if not it:
        return False
    done = [d for d in db.job_documents(jid) if d["typ"] == "Rechnung" and d["status"] not in ("Entwurf", "Storniert")
            and any(i["beschreibung"] == "Verlängerung" for i in db.document_items(d["id"]))]
    if done and QMessageBox.question(parent, "Verlängerung schon verrechnet",
                                     f"Die Verlängerung steht schon auf {done[0]['nummer'] or 'einer Rechnung'}. "
                                     "Trotzdem nochmal verrechnen?") != QMessageBox.Yes:
        return False
    drafts = [d for d in db.job_documents(jid) if d["typ"] == "Rechnung" and d["status"] == "Entwurf"]
    if drafts:
        d = drafts[0]
        items = [dict(beschreibung=i["beschreibung"], details=i["details"], menge=i["menge"], einheit=i["einheit"],
                      preis=i["preis"], rabatt=i["rabatt"]) for i in db.document_items(d["id"]) if i["beschreibung"] != "Verlängerung"]
        db.save_document(dict(d), items + [it], d["id"])
        QMessageBox.information(parent, "Verlängerung", f"Die Verlängerung ({eur(it['menge'] * it['preis'])}) steht "
                                "jetzt auf dem Rechnungsentwurf.")
        dlg = D.DocumentDialog(db, "Rechnung", d["id"], parent)
        dlg.exec()
        return True
    j = db.job(jid)
    return _new_job_invoice(db, jid, parent, [it], f"Verlängerung – {j['titel'] or ''}".strip(" –"))


def create_anzahlung(db, jid, parent):
    j = db.job(jid)
    offer, items = _offer_items(db, jid)
    base = summe(items)
    if base > 0:
        pct, ok = QInputDialog.getDouble(parent, "Anzahlungsrechnung",
                                         f"Wie viel Prozent vom Angebot {offer['nummer'] or ''} ({eur(base)})?",
                                         30.0, 1.0, 100.0, 0)
        if not ok:
            return False
        betrag = round(base * pct / 100, 2)
        details = f"{pct:.0f} % von Angebot {offer['nummer'] or ''} über {eur(base)}".replace("  ", " ")
    else:
        betrag, ok = QInputDialog.getDouble(parent, "Anzahlungsrechnung", "Betrag der Anzahlung (€):", 200.0, 1.0,
                                            1e7, 2)
        if not ok:
            return False
        details = "Wird mit der Schlussrechnung verrechnet."
    datum = f" am {iso_to_de(j['datum'])}" if j["datum"] else ""
    it = dict(beschreibung=f"Anzahlung für „{j['titel'] or 'Auftrag'}“{datum}", details=details, menge=1,
              einheit="Pauschal", preis=betrag)
    return _new_job_invoice(db, jid, parent, [it], f"Anzahlung – {j['titel'] or ''}".strip(" –"), "anzahlung")


def create_schluss(db, jid, parent):
    j = db.job(jid)
    _offer, items = _offer_items(db, jid)
    items += db.job_prefill_items(jid)
    items, skipped = _dedupe(db, jid, items)
    anz = _anzahlung_items(db, jid)
    items += anz
    if not anz and QMessageBox.question(parent, "Schlussrechnung",
                                        "Für diesen Auftrag gibt es noch keine fertige Anzahlungsrechnung. "
                                        "Trotzdem eine Schlussrechnung anlegen?") != QMessageBox.Yes:
        return False
    if not items:
        items = [dict(beschreibung=j["titel"] or "Leistung", details="", menge=1, einheit="Pauschal", preis=0)]
    if skipped:
        QMessageBox.information(parent, "Schon verrechnet", "Diese Positionen stehen schon auf einer anderen Rechnung "
                                "des Auftrags und werden nicht nochmal übernommen:\n\n• " + "\n• ".join(skipped))
    return _new_job_invoice(db, jid, parent, items, f"Schlussrechnung – {j['titel'] or ''}".strip(" –"), "schluss")


def offer_to_invoice(db, offer_id, parent):
    """Angebot → Rechnung: Positionen übernehmen, Auftrag bleibt verknüpft, fertige Anzahlungen werden abgezogen.
    Gibt die neue Rechnungs-ID zurück."""
    from datetime import date, timedelta
    from . import docops
    d = db.one("SELECT * FROM documents WHERE id=?", (offer_id,))
    tpl = db.template(None, "Rechnung")
    jid = d["job_id"] if "job_id" in d.keys() else None
    items = [dict(beschreibung=i["beschreibung"], details=i["details"], menge=i["menge"], einheit=i["einheit"],
                  preis=i["preis"], rabatt=i["rabatt"]) for i in db.document_items(offer_id)]
    art = ""
    if jid:
        extra, _sk = _dedupe(db, jid, db.job_prefill_items(jid))
        items += extra
        anz = _anzahlung_items(db, jid)
        if anz:
            items += anz
            art = "schluss"
    today = date.today()
    nd = dict(typ="Rechnung", datum=today.isoformat(),
              faellig=db.default_due("Rechnung", today.isoformat(), d["contact_id"], tpl.get("id")),
              contact_id=d["contact_id"], empfaenger=d["empfaenger"], betreff=d["betreff"],
              einleitung=tpl.get("einleitung", ""), schluss=tpl.get("schluss", ""), lieferdatum=db.leistungstag(jid),
              anrede=d["anrede"], kundennummer=d["kundennummer"], vorlage_id=tpl.get("id"), job_id=jid,
              rechnungsart=art)
    nd.update(db.kundendaten(d))
    new_id = db.save_document(nd, items)
    db.run("UPDATE documents SET aus_angebot=? WHERE id=?", (offer_id, new_id))
    if not d["nummer"]:
        docops.finalize(db, offer_id)
    db.run("UPDATE documents SET status='Angenommen' WHERE id=?", (offer_id,))
    return new_id


def invoice_menu(owner, db, get_jid, after=None):
    """Ein gemeinsames „+ Rechnung ▾“-Menü (Auftragsliste und Auftrag)."""
    m = QMenu(owner)

    def run(fn):
        jid = get_jid()
        if not jid:
            return
        if fn(db, jid, owner) and after:
            after()

    def has_verl():
        jid = get_jid()
        return bool(jid and _verl_item(db, jid))
    m.addAction("Rechnung (alles aus dem Auftrag)", lambda: run(lambda d, j, p: create_doc_for_job(d, j, "Rechnung", p)))
    m.addAction("Anzahlungsrechnung …", lambda: run(create_anzahlung))
    m.addAction("Schlussrechnung (abzüglich Anzahlung)", lambda: run(create_schluss))
    verl = m.addAction("Nur Verlängerung", lambda: run(add_verlaengerung))
    m.addSeparator()
    m.addAction("Leere Rechnung (nur Kunde)", lambda: run(lambda d, j, p: create_doc_for_job(d, j, "Rechnung", p,
                                                                                            empty=True)))
    m.aboutToShow.connect(lambda: verl.setEnabled(has_verl()))
    return m


# ====================================================================== Auswahl zum Verknüpfen
class LinkPicker(QDialog):
    """Liste noch nicht verknüpfter Einträge mit Häkchen."""

    def __init__(self, title, cols, rows, parent=None, ok_text="Verknüpfen"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 520)
        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filtern …")
        search_icon(self.search)
        self.search.textChanged.connect(self.filter)
        lay.addWidget(self.search)
        self.table = make_table([""] + cols, multi=True)
        self.rows = rows
        with Filling(self.table) as t:
            for rid, vals in rows:
                chk = cell("", data=rid)
                chk.setFlags(chk.flags() | Qt.ItemIsUserCheckable)
                chk.setCheckState(Qt.Unchecked)
                add_row(t, [chk] + [cell(v) if not isinstance(v, tuple)
                                    else cell(v[0], v[1], sort=v[2] if len(v) > 2 else None) for v in vals])
        self.table.itemDoubleClicked.connect(self.toggle)
        lay.addWidget(self.table, 1)
        lay.addWidget(hint(f"Häkchen setzen (oder Doppelklick) und „{ok_text}“ drücken."))
        bb = QHBoxLayout()
        self.b_alle = QPushButton("Alles auswählen")
        self.b_alle.setToolTip("Hakt alle angezeigten Einträge an – bei einem Filter nur die gefundenen")
        self.b_alle.clicked.connect(lambda *_: self.alle())
        bb.addWidget(self.b_alle)
        self.table.itemChanged.connect(lambda *_: self._alle_text())
        bb.addStretch()
        ok = QPushButton(ok_text)
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        bb.addWidget(ok)
        c = QPushButton("Abbrechen")
        c.clicked.connect(self.reject)
        bb.addWidget(c)
        lay.addLayout(bb)

    def _sichtbar(self):
        return [self.table.item(r, 0) for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)]

    def alle(self):
        its = self._sichtbar()
        an = any(i.checkState() != Qt.Checked for i in its)
        self.table.blockSignals(True)
        for i in its:
            i.setCheckState(Qt.Checked if an else Qt.Unchecked)
        self.table.blockSignals(False)
        self.table.viewport().update()
        self._alle_text()

    def _alle_text(self):
        its = self._sichtbar()
        self.b_alle.setText("Alle abwählen" if its and all(i.checkState() == Qt.Checked for i in its) else "Alles auswählen")

    def toggle(self, it):
        c = self.table.item(it.row(), 0)
        c.setCheckState(Qt.Unchecked if c.checkState() == Qt.Checked else Qt.Checked)

    def filter(self, txt):
        txt = txt.lower()
        for r in range(self.table.rowCount()):
            line = " ".join(self.table.item(r, c).text() for c in range(1, self.table.columnCount())
                            if self.table.item(r, c)).lower()
            self.table.setRowHidden(r, bool(txt) and txt not in line)
        self._alle_text()

    def chosen(self):
        return [self.table.item(r, 0).data(Qt.UserRole) for r in range(self.table.rowCount())
                if self.table.item(r, 0).checkState() == Qt.Checked]


# ====================================================================== Auftrags-Fenster
class JobDialog(QDialog):
    def __init__(self, main, jid=None, parent=None, preset=None):
        super().__init__(parent)
        self.main, self.db, self.jid = main, main.db, jid
        db = self.db
        j = db.job(jid) if jid else None
        j = dict(j) if j else dict(preset or {})
        self.setWindowTitle(f"Auftrag – {j.get('titel') or 'neu'}")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.resize(1200, 900)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        kunde = db.contact_label(db.one("SELECT * FROM contacts WHERE id=?", (j.get("contact_id"),))) \
            if j.get("contact_id") else ""
        sub = " · ".join(x for x in (kunde, iso_to_de(j["datum"]) if j.get("datum") else "", j.get("ort") or "") if x)
        self.head = D.DialogHeader("auftraege", "#db2777", j.get("titel") or "Neuer Auftrag",
                                   sub or "Kunde, Termin und Ort unter „Allgemein“ eintragen")
        if jid:
            info = db.job_status_info(j.get("status"))
            self.head.set_badge(j.get("status") or "", info.get("farbe") if info else None)
        lay.addWidget(self.head)
        # Vorschläge (Status) – nie automatisch, nur ein Klick
        self.sugg = QFrame()
        self.sugg.setObjectName("suggestBar")
        self.sugg_lay = QVBoxLayout(self.sugg)
        self.sugg_lay.setContentsMargins(10, 6, 10, 6)
        self.sugg_lay.setSpacing(4)
        self.sugg.setVisible(False)
        lay.addWidget(self.sugg)
        self.tabs = QTabWidget()
        D.area_tabs(self.tabs, "#db2777")
        lay.addWidget(self.tabs, 1)

        # ---------------- Allgemein
        pg = QWidget()
        g = QGridLayout(pg)
        g.setHorizontalSpacing(18)
        left, right = QFormLayout(), QFormLayout()
        self.titel = QLineEdit(j.get("titel") or "")
        self.titel.setPlaceholderText("z. B. Hochzeit Huber, Firmenfotos Reiter GmbH")
        left.addRow("Titel *", self.titel)
        self.kunde = QComboBox()
        D.fill_combo(self.kunde, db.contacts("Kunde"), db.contact_label, j.get("contact_id"), empty="— Kunde wählen —")
        kr = QHBoxLayout()
        kr.addWidget(self.kunde, 1)
        kr.addWidget(button("+ Neu", self.new_customer))
        left.addRow("Kunde", kr)
        self.art = QComboBox()
        self.art.setEditable(True)
        D.fill_list_combo(self.art, db, "auftragsart", j.get("art") or "")
        if not j.get("art"):
            self.art.setCurrentIndex(0)
        left.addRow("Art", self.art)
        self.ex = db.job_extra(j if jid else None)
        ex = self.ex
        dr = QHBoxLayout()
        self.has_date = QCheckBox("Termin fix")
        from .datefield import DateField
        self.datum = DateField()
        self.datum.setCalendarPopup(True)
        self.datum.setDisplayFormat("dd.MM.yyyy")
        self.datum.setDate(QDate.fromString(j["datum"], "yyyy-MM-dd") if j.get("datum") else QDate.currentDate())
        self.has_date.setChecked(bool(j.get("datum")) or not jid)
        self.has_date.toggled.connect(self.datum.setEnabled)
        self.datum.setEnabled(self.has_date.isChecked())
        self.zeit = QLineEdit(j.get("zeit") or "")
        self.zeit.setPlaceholderText("z. B. 14:00")
        self.zeit.setMaximumWidth(110)
        self.zeit.editingFinished.connect(lambda: self.zeit.setText(uhrzeit(self.zeit.text())))
        dr.addWidget(self.has_date)
        dr.addWidget(self.datum, 1)
        dr.addWidget(QLabel("Beginn"))
        dr.addWidget(self.zeit)
        left.addRow("Datum", dr)
        self.conflict = QLabel()
        self.conflict.setObjectName("hint")
        self.conflict.setWordWrap(True)
        self.conflict.setVisible(False)
        left.addRow("", self.conflict)
        self.datum.dateChanged.connect(self.check_conflict)
        self.has_date.toggled.connect(self.check_conflict)
        self.ort = QLineEdit(j.get("ort") or "")
        self.ort.setPlaceholderText("Adresse oder Location")
        from PySide6.QtWidgets import QCompleter
        _oc = QCompleter([r["ort"] for r in db.q("SELECT ort, COUNT(*) n FROM jobs WHERE ort<>'' GROUP BY ort "
                                                 "ORDER BY n DESC LIMIT 300")], self)
        _oc.setCaseSensitivity(Qt.CaseInsensitive)
        _oc.setFilterMode(Qt.MatchContains)
        self.ort.setCompleter(_oc)
        orow = QHBoxLayout()
        orow.setSpacing(6)
        orow.addWidget(self.ort, 1)
        self.ort_kunde = QCheckBox("= Kundenadresse")
        self.ort_kunde.setToolTip("Ort automatisch aus der Adresse des Kunden übernehmen")
        self.ort_kunde.setChecked(bool(ex.get("ort_kunde")))
        self.ort_kunde.toggled.connect(self.sync_ort)
        self.kunde.currentIndexChanged.connect(lambda *_: self.ort_kunde.isChecked() and self.sync_ort(True))
        orow.addWidget(self.ort_kunde)
        mb = push("karte", "Karte")
        mb.setToolTip("Ort auf der Karte zeigen – mit Entfernung von deiner Startadresse")
        mb.clicked.connect(self.show_map)
        orow.addWidget(mb)
        left.addRow("Ort", orow)
        self.ort.setEnabled(not self.ort_kunde.isChecked())
        ap, tel = kontakt_vor_ort(j, ex)
        self.ap = QLineEdit(ap)
        self.tel = QLineEdit(tel)
        left.addRow("Kontakt vor Ort", self.ap)
        self.ap.setPlaceholderText("z. B. Trauzeuge, Wirt, Haustechnik")
        left.addRow("Telefon", self.tel)
        self.job_sugg = D.SuggestRow()
        left.addRow("", self.job_sugg)
        self.priv = check("brille", "Privat – nur im Privatmodus sichtbar")
        self.priv.setChecked(bool(j.get("privat")) or (not jid and db.include_private))
        if db.include_private or j.get("privat"):
            left.addRow("", self.priv)
        else:
            self.priv.setVisible(False)
        self.kunde.currentIndexChanged.connect(self.job_suggestions)
        self.ort.editingFinished.connect(self.job_suggestions)
        # Zeiten: Aufbau – (Beginn) – Ende – Abbau
        zr = QHBoxLayout()
        self.t_aufbau, self.t_ende, self.t_abbau = (QLineEdit(ex.get(k) or "") for k in ("aufbau", "ende", "abbau"))
        for lbl, w in (("Aufbau ab", self.t_aufbau), ("Ende", self.t_ende), ("Abbau bis", self.t_abbau)):
            w.setPlaceholderText("hh:mm")
            w.setMaximumWidth(80)
            w.editingFinished.connect(lambda w=w: w.setText(uhrzeit(w.text())))
            zr.addWidget(QLabel(lbl))
            zr.addWidget(w)
        zr.addStretch()
        left.addRow("Zeiten", zr)
        # Verlängerung (z. B. DJ spielt länger) – mit einem Klick auf die Rechnung
        vr = QHBoxLayout()
        self.verl_std = QDoubleSpinBox()
        self.verl_std.setRange(0, 48)
        self.verl_std.setSingleStep(0.5)
        self.verl_std.setDecimals(1)
        self.verl_std.setSuffix(" Std")
        self.verl_std.setValue(float(ex.get("verl_std") or 0))
        self.verl_satz = QDoubleSpinBox()
        self.verl_satz.setRange(0, 100000)
        self.verl_satz.setDecimals(2)
        self.verl_satz.setSuffix(" €/Std")
        self.verl_satz.setValue(float(ex.get("verl_satz") or 0))
        self.verl_sum = QLabel()
        self.verl_sum.setObjectName("hint")
        for w in (self.verl_std, self.verl_satz):
            w.valueChanged.connect(self.verl_update)
        vr.addWidget(self.verl_std)
        vr.addWidget(QLabel("×"))
        vr.addWidget(self.verl_satz)
        vr.addWidget(self.verl_sum)
        vr.addStretch()
        vr.addWidget(button("→ Auf Rechnung", self.verl_to_invoice))
        left.addRow("Verlängerung", vr)
        self.verl_update()
        self.status = QComboBox()
        names = [x["name"] for x in db.job_statuses()]
        if j.get("status") and j["status"] not in names:
            names.append(j["status"])
        self.status.addItems(names)
        self.status.setCurrentText(j.get("status") or names[0])
        self._status_alt = j.get("status") if jid else None
        right.addRow("Status", self.status)
        lr = QHBoxLayout()
        self.has_lief = QCheckBox("festgelegt")
        self.lief = DateField()
        self.lief.setCalendarPopup(True)
        self.lief.setDisplayFormat("dd.MM.yyyy")
        self.lief.setDate(QDate.fromString(j["liefertermin"], "yyyy-MM-dd") if j.get("liefertermin")
                          else QDate.currentDate().addDays(21))
        self.has_lief.setChecked(bool(j.get("liefertermin")))
        self.has_lief.toggled.connect(self.lief.setEnabled)
        self.lief.setEnabled(self.has_lief.isChecked())
        lr.addWidget(self.has_lief)
        lr.addWidget(self.lief, 1)
        right.addRow("Liefertermin", lr)
        self.anz = QCheckBox("Anzahlung erhalten")
        self.anz.setChecked(bool(j.get("anzahlung")))
        right.addRow("", self.anz)
        self.bilder = QSpinBox()
        self.bilder.setRange(0, 100000)
        self.bilder.setValue(int(j.get("bilder") or 0))
        right.addRow("Gelieferte Bilder", self.bilder)
        gr = QHBoxLayout()
        self.galerie = QLineEdit(j.get("galerie") or "")
        self.galerie.setPlaceholderText("https://… (Online-Galerie, WeTransfer …)")
        gr.addWidget(self.galerie, 1)
        gr.addWidget(button("Öffnen", lambda: self.galerie.text().strip() and
                            QDesktopServices.openUrl(QUrl(self.galerie.text().strip()))))
        right.addRow("Galerie-Link", gr)
        pwr = QHBoxLayout()
        self.galerie_pw = QLineEdit(ex.get("galerie_pw") or "")
        self.galerie_pw.setPlaceholderText("Passwort der Galerie (optional)")
        pwr.addWidget(self.galerie_pw, 1)
        pwr.addWidget(button("Kopieren", lambda: QApplication.clipboard().setText(self.galerie_pw.text())))
        pwr.addWidget(button("mail|An Kunden …", self.mail_gallery))
        right.addRow("Passwort", pwr)
        g.addLayout(left, 0, 0)
        g.addLayout(right, 0, 1)
        g.addWidget(QLabel("<b>Notizen</b>"), 1, 0)
        g.addWidget(QLabel("<b>Auswertung</b>"), 1, 1)
        self.notiz = QPlainTextEdit(j.get("notiz") or "")
        self.notiz.setPlaceholderText("Besonderheiten, Absprachen, Shotlist …")
        g.addWidget(self.notiz, 2, 0)
        ev = QFrame()
        ev.setObjectName("infoCard")
        eg = QGridLayout(ev)
        eg.setContentsMargins(14, 10, 14, 10)
        eg.setHorizontalSpacing(18)
        eg.setVerticalSpacing(6)
        self.kpis = {}
        for i, (key, label, col) in enumerate([("angebot", "Angeboten", "#2563eb"), ("einnahmen", "Einnahmen", GREEN),
                                               ("ausgaben", "Ausgaben", RED), ("fahrten", "Fahrtkosten", RED),
                                               ("offen", "Noch offen", "#b45309"), ("gewinn", "Gewinn", "#111827")]):
            lb = QLabel(label)
            lb.setObjectName("kpiTitle")
            v = QLabel("–")
            v.setStyleSheet(f"font-size:{17 if key == 'gewinn' else 15}px; font-weight:700; color:{T.d(col)}")
            v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            eg.addWidget(lb, i, 0)
            eg.addWidget(v, i, 1)
            self.kpis[key] = v
        tip = QLabel("Einnahmen = verknüpfte Zahlungen (auch zu verknüpften Rechnungen), Ausgaben ohne Privatanteil, "
                     "Fahrtkosten = Kilometergeld der verknüpften Fahrten.")
        tip.setObjectName("hint")
        tip.setWordWrap(True)
        eg.addWidget(tip, 6, 0, 1, 2)
        eg.setRowStretch(7, 1)
        g.addWidget(ev, 2, 1)
        g.setRowStretch(2, 1)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        g.setContentsMargins(4, 14, 10, 4)
        self.notiz.setMinimumHeight(130)
        rolle = QScrollArea()                    # auf kleinen Bildschirmen scrollen statt quetschen
        rolle.setWidgetResizable(True)
        rolle.setFrameShape(QFrame.NoFrame)
        rolle.setWidget(pg)
        self.tabs.addTab(rolle, "Allgemein")
        self.build_ablauf_tab()
        self.build_location_tab()

        # ---------------- Verknüpft (Ordner, Angebote & Rechnungen, Buchungen, Fahrten – mit Vorschau)
        pg = QWidget()
        fl = QVBoxLayout(pg)
        fl.setContentsMargins(0, 12, 0, 0)
        fb = QHBoxLayout()
        fb.addWidget(button("+ Ordner verknüpfen …", self.add_folder, "primary"))
        lk = QToolButton()
        lk.setText("+ Verknüpfen ▾")
        lk.setPopupMode(QToolButton.InstantPopup)
        lk.setObjectName("moreBtn")
        m = QMenu(lk)
        m.addAction("Angebot / Rechnung …", lambda: self.link("docs"))
        m.addAction("Einnahme / Ausgabe …", lambda: self.link("books"))
        m.addAction("Fahrt …", lambda: self.link("trips"))
        lk.setMenu(m)
        fb.addWidget(lk)
        nw = QToolButton()
        nw.setText("+ Neu ▾")
        nw.setPopupMode(QToolButton.InstantPopup)
        nw.setObjectName("moreBtn")
        m2 = QMenu(nw)
        m2.addAction("Angebot erstellen", lambda: self.create_doc("Angebot"))
        rm = invoice_menu(self, self.db, self._saved_jid, lambda: self._after_invoice())
        rm.setTitle("Rechnung erstellen")
        m2.addMenu(rm)
        m2.addAction("Fahrt erfassen", self.new_trip)
        m2.addSeparator()
        m2.addAction("Unterordner im gewählten Ordner …", self.new_subfolder)
        nw.setMenu(m2)
        fb.addWidget(nw)
        fb.addWidget(button("Im Explorer öffnen", self.open_folder))
        fb.addWidget(button("Verknüpfung lösen", self.unlink_selected, "danger"))
        fb.addStretch()
        fl.addLayout(fb)
        from .folder_browser import FolderBrowser
        self.fbrowser = FolderBrowser()
        self.fbrowser.on_item = self.preview_linked
        self.fbrowser.actions_for = self.linked_actions
        self.fbrowser.on_double = lambda kind, rid: self.open_linked(kind)
        from PySide6.QtGui import QKeySequence, QShortcut
        for w in (self.fbrowser.tree, self.fbrowser.files):
            w.setContextMenuPolicy(Qt.CustomContextMenu)
        self.fbrowser.tree.customContextMenuRequested.connect(lambda pos: self._tree_menu(self.fbrowser.tree, pos))
        self.fbrowser.files.customContextMenuRequested.connect(lambda pos: self._tree_menu(self.fbrowser.files, pos))
        QShortcut(QKeySequence(Qt.Key_F2), self.fbrowser.tree, self.rename_linked, context=Qt.WidgetShortcut)
        QShortcut(QKeySequence(Qt.Key_F2), self.fbrowser.files, self.rename_file, context=Qt.WidgetShortcut)
        fl.addWidget(self.fbrowser, 1)
        self.folder_info = hint("Quittly merkt sich nur, wo die Ordner liegen – die Fotos selbst bleiben, wo sie sind "
                                "(und sind deshalb nicht Teil der Quittly-Sicherung).")
        fl.addWidget(self.folder_info)
        self.tabs.addTab(pg, "Verknüpft")
        self.pg_folders = self.pg_links = pg
        self.pg_eval = None

        # ---------------- Packliste
        pg = QWidget()
        pl = QVBoxLayout(pg)
        pr = QHBoxLayout()
        self.pack_in = QLineEdit()
        self.pack_in.setPlaceholderText("Gegenstand hinzufügen und Enter drücken …")
        self.pack_in.returnPressed.connect(self.pack_add)
        pr.addWidget(self.pack_in, 1)
        pr.addWidget(button("Aus Equipment übernehmen …", self.pack_from_equipment))
        tb = QToolButton()
        tb.setText("Vorlage ▾")
        tb.setPopupMode(QToolButton.InstantPopup)
        tb.setObjectName("moreBtn")
        self.tpl_menu = QMenu(tb)
        self.tpl_menu.aboutToShow.connect(self.fill_tpl_menu)
        tb.setMenu(self.tpl_menu)
        pr.addWidget(tb)
        pr.addWidget(button("Entfernen", self.pack_remove))
        pr.addWidget(button("Alle Haken entfernen", self.pack_reset))
        pl.addLayout(pr)
        self.pack = QListWidget()
        self.pack.setObjectName("packList")
        try:
            items = json.loads(j.get("packliste") or "[]")
        except ValueError:
            items = []
        for it in items:
            self._pack_item(it.get("text", ""), it.get("done", False))
        pl.addWidget(self.pack, 1)
        self.pack_info = hint("")
        self.pack.itemChanged.connect(self.pack_count)
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.pack, pr)
        pl.addWidget(self.pack_info)
        self.tabs.addTab(pg, "Packliste")
        self.pack_count()

        # ---------------- Kalkulation & Zeiten
        from .timer import JobTimerTab
        self.timer_tab = JobTimerTab(self)
        self.tabs.addTab(self.timer_tab, icon("uhr", "#6b7280", 16), "Zeiten")

        # ---------------- Knöpfe (einheitlich: Zusatz links, Abbrechen + Speichern rechts)
        lay.addWidget(D.dialog_footer(
            [button("rechnung|Auftragsmappe …", self.export_mappe),
             button("kalender|In Kalender", self.export_ics), button("+ Angebot", lambda: self.create_doc("Angebot")),
             self._invoice_button()],
            "Speichern", self.save_close, "Abbrechen", self.reject, "#db2777"))
        self.tabs.currentChanged.connect(self.tab_changed)
        self.refresh_links()
        self.check_conflict()
        self.job_suggestions()

    # ------------------------------------------------ Speichern
    def data(self):
        packs = [{"text": self.pack.item(i).text(), "done": self.pack.item(i).checkState() == Qt.Checked}
                 for i in range(self.pack.count())]
        return dict(titel=self.titel.text().strip(), contact_id=self.kunde.currentData(),
                    art=D.list_combo_text(self.art),
                    datum=self.datum.date().toString("yyyy-MM-dd") if self.has_date.isChecked() else None,
                    zeit=uhrzeit(self.zeit.text()), ort=self.ort.text().strip(), ansprechpartner=self.ap.text().strip(),
                    telefon=self.tel.text().strip(), status=self.status.currentText(),
                    liefertermin=self.lief.date().toString("yyyy-MM-dd") if self.has_lief.isChecked() else None,
                    anzahlung=int(self.anz.isChecked()), bilder=self.bilder.value(),
                    galerie=self.galerie.text().strip(), notiz=self.notiz.toPlainText().strip(),
                    packliste=json.dumps(packs, ensure_ascii=False),
                    extra=json.dumps(self.extra_data(), ensure_ascii=False), privat=int(self.priv.isChecked()))

    def save(self, quiet=False):
        if not self.titel.text().strip():
            if quiet:
                self.titel.setText(self.art.currentText() or "Neuer Auftrag")
            else:
                QMessageBox.warning(self, "Titel fehlt", "Bitte einen Titel für den Auftrag eingeben.")
                self.tabs.setCurrentIndex(0)
                return False
        self.jid = self.db.save_job(self.data(), self.jid)
        self.setWindowTitle(f"Auftrag – {self.titel.text().strip()}")
        self.head.set_text(self.titel.text().strip())
        return True

    def ensure_saved(self):
        """Vor dem Verknüpfen muss der Auftrag eine Nummer haben – dafür still speichern."""
        return bool(self.jid) or self.save(quiet=True)

    def save_close(self):
        if self.save():
            self._fertig_hinweis()
            self.accept()

    def _fertig_hinweis(self):
        from .kalkulation import abschluss_hinweis, wurde_fertig
        alt, neu = self._status_alt, self.status.currentText()
        self._status_alt = neu
        if wurde_fertig(self.db, alt, neu):
            abschluss_hinweis(self.main, self.jid, self)

    def export_mappe(self):
        """Auftragsmappe: alle Infos zum Auftrag als ein PDF (Auswahl per Häkchen, wird gemerkt)."""
        if not self.save():
            return
        dlg = MappeDialog(self)
        if not dlg.exec():
            return
        from . import docops
        try:
            path = docops.render_job_folder(self.db, self.jid, dlg.teile)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Auftragsmappe", f"PDF konnte nicht erstellt werden:\n{e}")
            return
        if dlg.aktion == "mail":
            own = self.db.own_contact()
            docops.open_mail(own["email"] or "", f"Auftragsmappe – {self.titel.text().strip()}",
                             "Auftragsmappe im Anhang.", path, "Auftragsmappe")
        elif dlg.aktion == "share":
            if not docops.share_file(path, self):
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def tab_changed(self, i):
        if self.tabs.widget(i) in (self.pg_folders, self.pg_links, self.pg_eval):
            self.refresh_links()

    # ------------------------------------------------ Allgemein
    def new_customer(self):
        dlg = D.ContactDialog(self.db, None, "Kunde", self)
        if dlg.exec():
            D.fill_combo(self.kunde, self.db.contacts("Kunde"), self.db.contact_label, dlg.cid,
                         empty="— Kunde wählen —")

    # ------------------------------------------------ Ordner
    def add_folder(self):
        if not self.ensure_saved():
            return
        d, name = D.pick_folder(self)
        if d:
            self.db.add_folder(d, name, job_id=self.jid)
            self.refresh_links()

    def _folder(self):
        fid = self.fbrowser.current_root_id()
        return self.db.one("SELECT * FROM folders WHERE id=?", (fid,)) if fid else None

    def open_folder(self, *_):
        p = self.fbrowser.current_path()
        if not p:
            return
        if not Path(p).exists():
            QMessageBox.information(self, "Nicht gefunden", f"Der Ordner ist nicht erreichbar:\n{p}\n\n"
                                    "Ist die externe Festplatte angesteckt?")
            return
        D.open_file(p)

    def new_subfolder(self):
        p = self.fbrowser.current_path()
        if not p or not Path(p).exists():
            QMessageBox.information(self, "Ordner wählen", "Zuerst links einen (erreichbaren) Ordner anklicken.")
            return
        name, ok = QInputDialog.getText(self, "Neuer Unterordner", f"Unterordner in „{Path(p).name}“:",
                                        text="Bearbeitet")
        name = (name or "").strip().strip("/\\")
        if not ok or not name:
            return
        new = Path(p) / name
        try:
            new.mkdir(exist_ok=False)
        except FileExistsError:
            QMessageBox.information(self, "Gibt es schon", f"„{name}“ gibt es hier schon.")
            return
        except OSError as e:
            QMessageBox.warning(self, "Nicht möglich", str(e))
            return
        self.refresh_folders(select=str(new))

    def rename_folder(self):
        f = self._folder()
        if f:
            name, ok = QInputDialog.getText(self, "Umbenennen", "Bezeichnung:", text=f["name"])
            if ok:
                self.db.rename_folder(f["id"], name.strip())
                self.refresh_links()

    def remove_folder(self):
        f = self._folder()
        if f and QMessageBox.question(self, "Verknüpfung entfernen?",
                                      f"Verknüpfung zu „{f['name'] or f['pfad']}“ entfernen?\n"
                                      "Der Ordner und die Fotos bleiben unverändert.") == QMessageBox.Yes:
            self.db.delete_folder(f["id"])
            self.refresh_links()

    def refresh_folders(self, select=None):
        jid = self.jid or -1
        fs = self.db.folders(job_id=jid)
        self.fbrowser.set_roots([(f["id"], f["name"], f["pfad"]) for f in fs])
        if select:
            self.fbrowser.select_path(select)
        parts = []
        for f in fs:
            ok, n, size = self.db.folder_stats(f["pfad"])
            parts.append(f"{f['name'] or Path(f['pfad']).name}: " +
                         (f"{n} Fotos/Videos · {_size(size)}" if ok else "nicht verbunden"))
        self.folder_info.setText(("  ·  ".join(parts) + "  —  " if parts else "") +
                                 "Quittly merkt sich nur, wo die Ordner liegen – die Fotos bleiben, wo sie sind.")

    # ------------------------------------------------ Verknüpfungen
    def refresh_links(self):
        db = self.db
        jid = self.jid or -1
        fs = db.folders(job_id=jid)
        docs, books, trips = db.job_documents(jid), db.job_bookings(jid), db.job_trips(jid)
        sec_docs = []
        for d in docs:
            st = db.effective_status(d)
            col = {"Entwurf": "#6b7280", "Bezahlt": "#15803d", "Überfällig": "#b91c1c", "Offen": "#b45309",
                   "Angenommen": "#15803d", "Abgelehnt": "#9ca3af", "Storniert": "#9ca3af"}.get(st)
            sec_docs.append(("doc", d["id"], f"{d['typ']} {d['nummer'] or '(Entwurf)'}  ·  "
                                             f"{eur(db.document_total(d['id']))}  ·  {st}", d["betreff"] or "",
                             T.d(col) if col else None))
        sec_books = [("book", b["id"], f"{iso_to_de(b['datum'])}  {'+' if b['art'] == 'E' else '−'}"
                                       f"{eur(b['betrag'])}  ·  {b['beschreibung'][:40]}"
                                       , b["kat_name"] or "",
                      T.d(GREEN if b["art"] == "E" else RED)) for b in books]
        sec_trips = [("trip", t["id"], f"{iso_to_de(t['datum'])}  ·  {t['start']} → {t['ziel']}  ·  "
                                       f"{db.trip_km(t):.0f} km", t["zweck"] or "", None) for t in trips]
        s_docs = sum(db.document_total(d["id"]) for d in docs if d["typ"] == "Rechnung" and d["status"] not in ("Storniert", "Entwurf"))
        self.fbrowser.set_roots([(f["id"], f["name"], f["pfad"]) for f in fs], [
            ("docs", f"Angebote & Rechnungen" + (f" · {eur(s_docs)} verrechnet" if s_docs else ""), "rechnung",
             "#E74011", sec_docs),
            ("books", "Einnahmen & Ausgaben", "buchungen", "#2563eb", sec_books),
            ("trips", "Fahrten", "fahrten", "#0891b2", sec_trips)], folder_title="Ordner")
        parts = []
        for f in fs:
            ok, n, size = db.folder_stats(f["pfad"])
            parts.append(f"{f['name'] or Path(f['pfad']).name}: " +
                         (f"{n} Fotos/Videos · {_size(size)}" if ok else "nicht verbunden"))
        self.folder_info.setText(("  ·  ".join(parts) + "  —  " if parts else "") +
                                 "Quittly merkt sich nur, wo die Ordner liegen – die Fotos bleiben, wo sie sind.")
        s = db.job_summary(jid)
        for k, v in self.kpis.items():
            v.setText(eur(s[k]))
        if s.get("entwurf"):
            self.kpis["offen"].setToolTip(f"Dazu {eur(s['entwurf'])} in Rechnungsentwürfen (noch nicht verschickt).")
        self.refresh_suggestions()
        n = len(fs) + len(docs) + len(books) + len(trips)
        self.tabs.setTabText(self.tabs.indexOf(self.pg_links), f"Verknüpft ({n})" if n else "Verknüpft")

    def check_conflict(self, *_):
        if not self.has_date.isChecked():
            self.conflict.setVisible(False)
            return
        d = self.datum.date().toString("yyyy-MM-dd")
        others = [x for x in self.db.q("SELECT id, titel, status FROM jobs WHERE datum=? AND id<>?",
                                       (d, self.jid or 0))
                  if (self.db.job_status_info(x["status"]) or {}).get("phase") != "fertig" or x["status"] != "Abgesagt"]
        others = [x for x in others if x["status"] != "Abgesagt"]
        if others:
            self.conflict.setText("Achtung, an diesem Tag gibt es schon: " + ", ".join(f"„{x['titel'] or 'Auftrag'}“"
                                                                              for x in others[:3]))
            self.conflict.setStyleSheet("color:#b45309")
        self.conflict.setVisible(bool(others))

    def job_suggestions(self, *_):
        items = []
        cid = self.kunde.currentData()
        if cid:
            c = self.db.one("SELECT * FROM contacts WHERE id=?", (cid,))
            if c and not self.ap.text().strip():
                person = (c["name"] or "").strip() if (c["firma"] or "").strip() else ""
                if person:
                    items.append((f"Ansprechpartner: {person}", lambda _=False, p=person, t=c["telefon"]:
                                  (self.ap.setText(p), (not self.tel.text().strip() and t) and self.tel.setText(t))))
                elif c["telefon"] and not self.tel.text().strip():
                    items.append((f"Telefon: {c['telefon']}", lambda _=False, t=c["telefon"]: self.tel.setText(t)))
            last = self.db.one("SELECT ort FROM jobs WHERE contact_id=? AND ort<>'' AND id<>? ORDER BY datum DESC "
                               "LIMIT 1", (cid, self.jid or 0))
            if last and not self.ort.text().strip() and not self.ort_kunde.isChecked():
                items.append((f"Ort wie letztes Mal: {last['ort'][:30]}", lambda _=False, o=last["ort"]:
                              self.ort.setText(o)))
        self.job_sugg.set_items(items)

    def refresh_suggestions(self):
        while self.sugg_lay.count():
            it = self.sugg_lay.takeAt(0)
            w = it.widget() or (it.layout() and None)
            if it.widget():
                it.widget().deleteLater()
            elif it.layout():
                lo = it.layout()
                while lo.count():
                    x = lo.takeAt(0)
                    if x.widget():
                        x.widget().deleteLater()
        if not self.jid:
            self.sugg.setVisible(False)
            return
        dismissed = set(json.loads(QSettings("Quittly", "Quittly").value(f"vorschlaege/aus/{self.jid}", "[]")))
        rows = [x for x in self.db.status_suggestions(self.jid) if x[0] not in dismissed]
        for text, kind, rid, new in rows:
            h = QHBoxLayout()
            lb = QLabel(rich("idee", text, "#2563eb"))
            lb.setWordWrap(True)
            h.addWidget(lb, 1)
            ok = QPushButton("Übernehmen")
            ok.setObjectName("primary")
            ok.clicked.connect(lambda _=False, k=kind, r=rid, n=new: self.apply_suggestion(k, r, n))
            no = QPushButton("Nein danke")
            no.clicked.connect(lambda _=False, t=text: self.dismiss_suggestion(t))
            h.addWidget(ok)
            h.addWidget(no)
            w = QWidget()
            w.setLayout(h)
            h.setContentsMargins(0, 0, 0, 0)
            self.sugg_lay.addWidget(w)
        self.sugg.setVisible(bool(rows))

    def apply_suggestion(self, kind, rid, new):
        if kind == "doc":
            self.db.run("UPDATE documents SET status=? WHERE id=?", (new, rid))
        else:
            self.db.run("UPDATE jobs SET status=? WHERE id=?", (new, rid))
            self.status.setCurrentText(new)
            self._fertig_hinweis()
        self.refresh_links()

    def dismiss_suggestion(self, text):
        st = QSettings("Quittly", "Quittly")
        key = f"vorschlaege/aus/{self.jid}"
        cur = json.loads(st.value(key, "[]"))
        st.setValue(key, json.dumps(cur + [text]))
        self.refresh_suggestions()

    def refresh_folders(self, select=None):
        self.refresh_links()
        if select:
            self.fbrowser.select_path(select)

    # Vorschau rechts im Reiter „Verknüpft“
    def preview_linked(self, kind, rid):
        db = self.db
        if kind == "doc":
            d = db.one("SELECT * FROM documents WHERE id=?", (rid,))
            if not d:
                return None
            cap = f"{d['typ']} {d['nummer'] or ''} · {iso_to_de(d['datum'])} · {eur(db.document_total(rid))}"
            pdf = db.resolve(d["pdf_pfad"]) if d["pdf_pfad"] else None
            if pdf and Path(pdf).exists():
                return ("pdf", str(pdf), cap)
            import tempfile
            from .pdf_rechnung import render_document_pdf
            tmp = Path(tempfile.gettempdir()) / f"quittly_vorschau_{rid}.pdf"
            try:
                render_document_pdf(db, rid, tmp)
            except Exception as e:
                return ("html", f"Vorschau nicht möglich: {e}", cap)
            return ("pdf", str(tmp), cap, "Entwurf – noch nicht verschickt. So würde es aussehen."
                    if d["status"] == "Entwurf" else "")
        if kind == "book":
            b = db.one("SELECT b.*, c.name kat FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id "
                       "WHERE b.id=?", (rid,))
            if not b:
                return None
            cap = f"{'Einnahme' if b['art'] == 'E' else 'Ausgabe'} · {iso_to_de(b['datum'])} · {eur(b['betrag'])}"
            att = db.attachments(rid)
            for a in att:
                f = db.data_dir / a["pfad"]
                if f.exists():
                    return ("file", str(f), cap + (f" · Beleg 1 von {len(att)}" if len(att) > 1 else ""))
            return ("html", f"<b>{html_escape(b['beschreibung'])}</b><br>{cap}<br>Kategorie: {b['kat'] or '–'}"
                            "<br><br><span style='color:#b45309'>Noch kein Beleg angehängt.</span>", cap)
        if kind == "trip":
            t = db.one("SELECT * FROM trips WHERE id=?", (rid,))
            if not t:
                return None
            km = db.trip_km(t)
            return ("html", f"<h3 style='margin:0'>Fahrt {iso_to_de(t['datum'])}</h3>"
                            f"<p>{html_escape(t['start'])} → {html_escape(t['ziel'])}"
                            f"{' (hin & retour)' if t['hin_zurueck'] else ''}</p>"
                            f"<p>Zweck: {html_escape(t['zweck'] or '–')}</p>"
                            f"<p><b>{km:.1f} km</b> × {eur(t['satz'] or 0)} = <b>{eur(km * (t['satz'] or 0))}</b>"
                            .replace(".", ",", 1) + "</p>", "")
        return None

    def linked_actions(self, kind, rid):
        acts = [("Öffnen / Bearbeiten", lambda: self.open_linked(kind))]
        if kind == "doc":
            d = self.db.one("SELECT * FROM documents WHERE id=?", (rid,))
            if d and d["pdf_pfad"] and self.db.resolve(d["pdf_pfad"]):
                acts.append(("PDF öffnen", lambda: D.open_file(self.db.resolve(d["pdf_pfad"]))))
        if kind == "book" and self.db.attachments(rid):
            acts.append(("Beleg öffnen", lambda: D.open_file(self.db.data_dir / self.db.attachments(rid)[0]["pfad"])))
        acts.append(("Verknüpfung lösen", self.unlink_selected))
        return acts

    def _tree_menu(self, w, pos):
        m = QMenu(self)
        if w is self.fbrowser.files:
            if not self.fbrowser.files.selectedItems():
                return
            m.addAction("Umbenennen …  (F2)", self.rename_file)
        else:
            k = self.fbrowser.current_kind()
            if k is None or k[0] == "section":
                m.addAction("+ Angebot", lambda: self.create_doc("Angebot"))
                m.addAction("+ Rechnung", lambda: self.create_doc("Rechnung"))
                m.exec(w.viewport().mapToGlobal(pos))
                return
            m.addAction("Umbenennen …  (F2)", self.rename_linked)
            m.addAction("Verknüpfung lösen", self.unlink_selected)
        m.exec(w.viewport().mapToGlobal(pos))

    def rename_linked(self):
        """Verknüpften Eintrag umbenennen: Ordner (Anzeigename bzw. Unterordner am PC), Rechnung (Betreff),
        Buchung (Beschreibung), Fahrt (Zweck)."""
        import os
        tree = self.fbrowser.tree
        it = tree.currentItem()
        if it is None:
            return
        k = self.fbrowser.current_kind()
        db = self.db
        if k is None:
            fid = it.data(0, Qt.UserRole + 1)
            path = Path(it.data(0, Qt.UserRole))
            if fid is not None:            # verknüpfter Ordner → nur Anzeigename in Quittly
                f = db.one("SELECT * FROM folders WHERE id=?", (fid,))
                name, ok = QInputDialog.getText(self, "Ordner umbenennen",
                                                "Name in Quittly (der Ordner am PC bleibt unverändert):",
                                                text=(f["name"] or path.name) if f else path.name)
                if ok and name.strip():
                    db.run("UPDATE folders SET name=? WHERE id=?", (name.strip(), fid))
                    self.refresh_links()
                return
            name, ok = QInputDialog.getText(self, "Unterordner umbenennen",
                                            "Neuer Name (der Ordner wird auch am PC umbenannt):", text=path.name)
            if not ok or not name.strip() or name.strip() == path.name:
                return
            target = path.with_name(name.strip())
            if target.exists():
                QMessageBox.warning(self, "Umbenennen", "Es gibt dort schon einen Ordner mit diesem Namen.")
                return
            try:
                os.rename(path, target)
            except OSError as e:
                QMessageBox.warning(self, "Umbenennen", f"Konnte nicht umbenannt werden:\n{e}")
                return
            self.refresh_links()
            self.fbrowser.select_path(str(target))
            return
        kind, rid = k
        spec = {"doc": ("documents", "betreff", "Betreff der Rechnung / des Angebots (die Nummer bleibt gleich):"),
                "book": ("bookings", "beschreibung", "Beschreibung der Buchung:"),
                "trip": ("trips", "zweck", "Zweck der Fahrt:")}.get(kind)
        if not spec:
            return
        table, col, label = spec
        r = db.one(f"SELECT {col} FROM {table} WHERE id=?", (rid,))
        name, ok = QInputDialog.getText(self, "Umbenennen", label, text=(r[col] if r else "") or "")
        if ok and name.strip():
            if kind == "doc":
                d = db.one("SELECT * FROM documents WHERE id=?", (rid,))
                if d and d["status"] not in ("Entwurf", "", None) and QMessageBox.question(
                        self, "Umbenennen", "Diese Rechnung wurde schon erstellt/verschickt. Der neue Betreff gilt "
                        "nur in Quittly – das bestehende PDF bleibt unverändert. Trotzdem ändern?") != QMessageBox.Yes:
                    return
            db.run(f"UPDATE {table} SET {col}=? WHERE id=?", (name.strip(), rid))
            self.refresh_links()

    def rename_file(self):
        import os
        t = self.fbrowser.files
        r = t.currentRow()
        if r < 0 or not t.item(r, 0):
            return
        path = Path(t.item(r, 0).data(Qt.UserRole))
        name, ok = QInputDialog.getText(self, "Datei umbenennen", "Neuer Dateiname (auch am PC):", text=path.name)
        if not ok or not name.strip() or name.strip() == path.name:
            return
        new = name.strip()
        if not Path(new).suffix and path.suffix:
            new += path.suffix
        target = path.with_name(new)
        if target.exists():
            QMessageBox.warning(self, "Umbenennen", "Es gibt dort schon eine Datei mit diesem Namen.")
            return
        try:
            os.rename(path, target)
        except OSError as e:
            QMessageBox.warning(self, "Umbenennen", f"Konnte nicht umbenannt werden:\n{e}")
            return
        self.fbrowser.fill_files()

    def unlink_selected(self):
        k = self.fbrowser.current_kind()
        if k is None:                   # Ordner gewählt
            return self.remove_folder()
        if k[0] == "section":
            return
        table = {"doc": "documents", "book": "bookings", "trip": "trips"}[k[0]]
        self.db.set_job(table, k[1], None)
        self.refresh_links()

    def link(self, key):
        if not self.ensure_saved():
            return
        db = self.db
        if key == "docs":
            rows = [(d["id"], [d["typ"], d["nummer"] or "Entwurf", (iso_to_de(d["datum"]), False, d["datum"]),
                               db.contact_label(db.one("SELECT * FROM contacts WHERE id=?", (d["contact_id"],))),
                               d["betreff"] or "", (eur(db.document_total(d["id"])), True)])
                    for d in db.q("SELECT * FROM documents WHERE job_id IS NULL ORDER BY datum DESC")]
            cols, table = ["Typ", "Nummer", "Datum", "Kunde", "Betreff", "Betrag"], "documents"
        elif key == "books":
            rows = [(b["id"], [(iso_to_de(b["datum"]), False, b["datum"]),
                               "Einnahme" if b["art"] == "E" else "Ausgabe", b["beschreibung"], b["kat_name"] or "",
                               (eur(b["betrag"]), True)])
                    for b in db.bookings() if not b["job_id"]]
            cols, table = ["Datum", "Art", "Beschreibung", "Kategorie", "Betrag"], "bookings"
        else:
            rows = [(t["id"], [(iso_to_de(t["datum"]), False, t["datum"]), f"{t['start']} → {t['ziel']}", t["zweck"],
                               (f"{db.trip_km(t):.1f}".replace(".", ","), True)])
                    for t in db.trips() if not t["job_id"]]
            cols, table = ["Datum", "Strecke", "Zweck", "km"], "trips"
        dlg = LinkPicker({"docs": "Angebote/Rechnungen verknüpfen", "books": "Einnahmen/Ausgaben verknüpfen",
                          "trips": "Fahrten verknüpfen"}[key], cols, rows, self)
        if dlg.exec():
            for rid in dlg.chosen():
                db.set_job(table, rid, self.jid)
            self.refresh_links()

    def open_linked(self, kind=None):
        k = self.fbrowser.current_kind()
        if not k or k[0] == "section":
            return
        kind, rid = k
        db = self.db
        if kind == "doc":
            d = db.one("SELECT * FROM documents WHERE id=?", (rid,))
            D.DocumentDialog(db, d["typ"], rid, self).exec()
        elif kind == "book":
            b = db.one("SELECT * FROM bookings WHERE id=?", (rid,))
            D.BookingDialog(db, b["art"], rid, parent=self).exec()
        else:
            D.TripDialog(db, rid, self).exec()
        self.refresh_links()

    def create_doc(self, typ):
        if not self.save(quiet=True):       # aktuelle Eingaben (Kunde, Titel) zuerst speichern
            return
        if create_doc_for_job(self.db, self.jid, typ, self):
            j = self.db.job(self.jid)
            self.status.setCurrentText(j["status"])
        self.refresh_links()

    def new_trip(self):
        if not self.ensure_saved():
            return
        dlg = D.TripDialog(self.db, None, self, job_id=self.jid)
        if self.ort.text().strip():
            dlg.ziel.setText(self.ort.text().strip())
        if self.titel.text().strip():
            dlg.zweck.setText(self.titel.text().strip())
        if self.has_date.isChecked():
            dlg.datum.setDate(self.datum.date())
        i = dlg.kontakt.findData(self.kunde.currentData())
        if i >= 0:
            dlg.kontakt.setCurrentIndex(i)
        dlg.exec()
        self.refresh_links()

    # ------------------------------------------------ Ablauf & Wünsche
    def build_ablauf_tab(self):
        ex, db = self.ex, self.db
        dj = db.branche() == "DJ"
        pg = QWidget()
        g = QHBoxLayout(pg)
        g.setContentsMargins(0, 12, 0, 0)
        g.setSpacing(18)
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>Ablaufplan</b>"))
        self.ablauf = QTableWidget(0, 3)
        self.ablauf.setHorizontalHeaderLabels(["Uhrzeit", "Programmpunkt", "Notiz"])
        self.ablauf.verticalHeader().setVisible(False)
        self.ablauf.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.ablauf.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.ablauf.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.ablauf.setColumnWidth(0, 80)
        for a in ex.get("ablauf") or []:
            self._ablauf_row(a.get("zeit", ""), a.get("punkt", ""), a.get("notiz", ""))
        self.ablauf.itemChanged.connect(lambda it: it.column() == 0 and it.text() != uhrzeit(it.text()) and
                                        it.setText(uhrzeit(it.text())))
        left.addWidget(self.ablauf, 1)
        ar = QHBoxLayout()
        ar.addWidget(button("+ Programmpunkt", lambda: self._ablauf_row("", "", "", edit=True)))
        ar.addWidget(button("Entfernen", self.ablauf_remove))
        ar.addWidget(button("Vorschlag", self.ablauf_preset))
        ar.addWidget(button("Nach Uhrzeit sortieren", self.ablauf_sort))
        ar.addStretch()
        ar.addWidget(button("rechnung|Als PDF …", self.ablauf_pdf, "primary"))
        left.addLayout(ar)
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.ablauf, ar)
        g.addLayout(left, 3)
        right = QFormLayout()
        right.setLabelAlignment(Qt.AlignLeft)
        lab = (("Eröffnungstanz / Einzug", "Must-play (unbedingt spielen)", "Do-not-play (bitte nicht)")
               if dj else ("Besonderer Moment", "Unbedingt festhalten", "Bitte nicht / Tabu"))
        self.w_eroeffnung = QLineEdit(ex.get("eroeffnung") or "")
        self.w_must = QPlainTextEdit(ex.get("must") or "")
        self.w_dont = QPlainTextEdit(ex.get("dont") or "")
        self.w_wuensche = QPlainTextEdit(ex.get("wuensche") or "")
        for w in (self.w_must, self.w_dont, self.w_wuensche):
            w.setMinimumHeight(70)
        right.addRow(QLabel("<b>Wünsche des Kunden</b>"))
        right.addRow(lab[0], self.w_eroeffnung)
        right.addRow(lab[1], self.w_must)
        right.addRow(lab[2], self.w_dont)
        right.addRow("Weitere Wünsche", self.w_wuensche)
        # Felder der Branche (z. B. DJ: Gästeanzahl, Moderation; Fotograf: Shotliste, Bildstil)
        self.bf = {}
        felder = db.branche_felder()
        if felder:
            right.addRow(QLabel(f"<b>Details ({db.branche()})</b>"))
            vals = ex.get("felder") or {}
            for key, label, art in felder:
                if art == "lang":
                    w = QPlainTextEdit(str(vals.get(key, "")))
                    w.setMinimumHeight(60)
                    w.setMaximumHeight(90)
                elif art == "zahl":
                    w = QDoubleSpinBox()
                    w.setRange(0, 100000)
                    w.setDecimals(0)
                    w.setMaximumWidth(140)
                    try:
                        w.setValue(float(vals.get(key) or 0))
                    except (TypeError, ValueError):
                        pass
                else:
                    w = QLineEdit(str(vals.get(key, "")))
                right.addRow(label, w)
                self.bf[key] = w
        fb = button("mail|Fragebogen per E-Mail …", self.send_fragebogen)
        fb.setToolTip("Schickt dem Kunden die Fragen (Einstellungen → Buchhaltung & Texte → Aufträge) als E-Mail-Entwurf. "
                      "Die Antworten trägst du dann hier ein.")
        right.addRow("", fb)
        rw = QWidget()
        rw.setLayout(right)
        g.addWidget(rw, 2)
        self.tabs.addTab(pg, "Ablauf && Wünsche")

    def _ablauf_row(self, zeit, punkt, notiz, edit=False):
        r = self.ablauf.rowCount()
        self.ablauf.insertRow(r)
        for c, v in enumerate((uhrzeit(zeit), punkt, notiz)):
            self.ablauf.setItem(r, c, SortItem(v))
        if edit:
            self.ablauf.setCurrentCell(r, 0)
            self.ablauf.editItem(self.ablauf.item(r, 0))

    def ablauf_rows(self):
        out = []
        for r in range(self.ablauf.rowCount()):
            vals = [(self.ablauf.item(r, c).text().strip() if self.ablauf.item(r, c) else "") for c in range(3)]
            if any(vals):
                out.append(dict(zeit=uhrzeit(vals[0]), punkt=vals[1], notiz=vals[2]))
        return out

    def ablauf_remove(self):
        for r in sorted({i.row() for i in self.ablauf.selectedIndexes()}, reverse=True):
            self.ablauf.removeRow(r)

    def ablauf_sort(self):
        rows = sorted(self.ablauf_rows(), key=lambda a: (a["zeit"] == "", a["zeit"].zfill(5)))
        self.ablauf.setRowCount(0)
        for a in rows:
            self._ablauf_row(a["zeit"], a["punkt"], a["notiz"])

    def ablauf_preset(self):
        art = D.list_combo_text(self.art).lower()
        if "hochzeit" in art:
            pts = [("", "Aufbau"), ("", "Trauung"), ("", "Agape / Sektempfang"), ("", "Einzug Brautpaar"),
                   ("", "Abendessen"), ("", "Reden"), ("", "Eröffnungstanz"), ("", "Torte"), ("", "Party"),
                   ("", "Mitternachtssnack"), ("", "Ende / Abbau")]
        else:
            pts = [("", "Aufbau"), ("", "Einlass"), ("", "Begrüßung"), ("", "Essen"), ("", "Programm"),
                   ("", "Party / Hauptteil"), ("", "Ende / Abbau")]
        if self.ablauf.rowCount() and QMessageBox.question(
                self, "Vorschlag", "Vorschlag unten an den bestehenden Ablauf anhängen?") != QMessageBox.Yes:
            return
        for z, p in pts:
            self._ablauf_row(z, p, "")

    def ablauf_pdf(self):
        if not self.ensure_saved():
            return
        from .docops import render_ablauf_pdf
        out = render_ablauf_pdf(self.db, self.jid)
        D.open_file(out)

    def send_fragebogen(self):
        if not self.ensure_saved():
            return
        from .docops import fragebogen_text
        j = self.db.job(self.jid)
        c = self.db.one("SELECT * FROM contacts WHERE id=?", (j["contact_id"],)) if j["contact_id"] else None
        betreff, text = fragebogen_text(self.db, j, c)
        from .mailfenster import MailFenster
        f = MailFenster(self.db, self, contact=c, betreff=betreff, text=text, titel="Fragebogen")
        if not f.exec():
            return
        how = f.weg
        self.window().statusBar().showMessage(f"Fragebogen als Entwurf geöffnet ({how})", 6000) \
            if hasattr(self.window(), "statusBar") else None

    # ------------------------------------------------ Location & Technik
    def build_location_tab(self):
        ex = self.ex
        pg = QWidget()
        v = QVBoxLayout(pg)
        v.setContentsMargins(0, 12, 0, 0)
        g = QGridLayout()
        g.setHorizontalSpacing(18)
        f1, f2 = QFormLayout(), QFormLayout()
        self.loc = {}
        for form, key, label, ph in ((f1, "loc_strom", "Stromanschluss", "z. B. 2× Schuko neben der Bühne, 16 A"),
                                     (f1, "loc_ladezone", "Zufahrt / Ladezone", "z. B. Hintereingang, Lift vorhanden"),
                                     (f2, "loc_laerm", "Lautstärke-Begrenzung", "z. B. max. 95 dB, Limiter"),
                                     (f2, "loc_sperrstunde", "Sperrstunde", "z. B. 02:00, Musik leiser ab 22:00"),
                                     (f2, "loc_notiz", "Sonstiges", "Parken, WLAN, Garderobe …")):
            w = QLineEdit(ex.get(key) or "")
            w.setPlaceholderText(ph)
            form.addRow(label, w)
            self.loc[key] = w
        # Lautstärke & Sperrstunde nur für Musik-Branchen (oder wenn schon etwas drinsteht)
        musik = {"DJ", "Musiker / Band"} & ({self.db.branche()} |
                                            set((self.db.setting("branche_extra") or "").split("|")))
        for key in ("loc_laerm", "loc_sperrstunde"):
            if not musik and not self.loc[key].text().strip():
                f2.setRowVisible(self.loc[key], False)
        g.addLayout(f1, 0, 0)
        g.addLayout(f2, 0, 1)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        v.addSpacing(10)
        v.addWidget(QLabel("<b>Verleih / zugemietete Technik</b>"))
        self.verleih = QTableWidget(0, 6)
        self.verleih.setHorizontalHeaderLabels(["Erledigt", "Gegenstand", "Verleiher", "Kosten €", "Abholung",
                                                "Rückgabe"])
        self.verleih.verticalHeader().setVisible(False)
        hh = self.verleih.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        for c, w in ((0, 70), (2, 170), (3, 90), (4, 120), (5, 120)):
            self.verleih.setColumnWidth(c, w)
        for it in ex.get("verleih") or []:
            self._verleih_row(it)
        self.verleih.itemChanged.connect(lambda *_: self.verleih_sum())
        v.addWidget(self.verleih, 1)
        vr = QHBoxLayout()
        vr.addWidget(button("+ Gegenstand", lambda: self._verleih_row({}, edit=True)))
        vr.addWidget(button("Entfernen", self.verleih_remove))
        vr.addStretch()
        self.verleih_info = hint("")
        vr.addWidget(self.verleih_info)
        v.addLayout(vr)
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.verleih, vr)
        # Fotos der Location (Steckdosen, Zufahrt, Bühne …)
        v.addWidget(QLabel("<b>Fotos der Location</b>"))
        self.photos = _PhotoList(self)
        self.photos.setFixedHeight(150)
        self.photos.itemDoubleClicked.connect(lambda it: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.db.data_dir / it.data(Qt.UserRole)))))
        for rel in ex.get("loc_fotos") or []:
            self._photo_item(rel)
        v.addWidget(self.photos)
        fr = QHBoxLayout()
        fr.addWidget(button("+ Bilder …", self.add_photos))
        fr.addWidget(button("Entfernen", self.remove_photos))
        fr.addWidget(hint("Bilder auch einfach hineinziehen · Doppelklick öffnet groß · "
                          "kommen optional in die Auftragsmappe"), 1)
        v.addLayout(fr)
        aus_knoepfen(self.photos, fr, oeffnen=("Groß öffnen", lambda: self.photos.currentItem() and self.photos.itemDoubleClicked.emit(
            self.photos.currentItem())))
        self.tabs.addTab(pg, "Location && Technik")
        self.verleih_sum()

    # ------------------------------------------------ Location-Fotos
    def _photo_item(self, rel):
        from PySide6.QtGui import QIcon, QPixmap
        from PySide6.QtWidgets import QListWidgetItem
        f = self.db.data_dir / rel
        pm = QPixmap(str(f))
        if pm.isNull():
            return
        it = QListWidgetItem(QIcon(pm.scaled(220, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation)), "")
        it.setData(Qt.UserRole, rel)
        it.setToolTip(f.name)
        self.photos.addItem(it)

    def loc_photo_paths(self):
        return [self.photos.item(i).data(Qt.UserRole) for i in range(self.photos.count())]

    def add_photos(self, paths=None):
        if not paths:
            paths, _ = QFileDialog.getOpenFileNames(self, "Fotos der Location", str(Path.home()),
                                                    "Bilder (*.jpg *.jpeg *.png *.webp *.heic *.bmp)")
        if not paths or not self.ensure_saved():
            return
        import shutil
        dest = self.db.data_dir / "Aufträge" / f"Auftrag {self.jid}" / "Location"
        dest.mkdir(parents=True, exist_ok=True)
        for p in paths:
            src = Path(p)
            if src.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp"):
                continue
            target = dest / src.name
            n = 1
            while target.exists():
                target = dest / f"{src.stem} ({n}){src.suffix}"
                n += 1
            shutil.copy2(src, target)
            self._photo_item(target.relative_to(self.db.data_dir).as_posix())

    def remove_photos(self):
        sel = self.photos.selectedItems()
        if not sel:
            return
        if QMessageBox.question(self, "Fotos entfernen", f"{len(sel)} Foto(s) aus dem Auftrag entfernen? "
                                "(Die Kopie im Quittly-Ordner wird gelöscht, deine Originale bleiben.)") \
                != QMessageBox.Yes:
            return
        for it in sel:
            try:
                (self.db.data_dir / it.data(Qt.UserRole)).unlink()
            except OSError:
                pass
            self.photos.takeItem(self.photos.row(it))

    def _verleih_row(self, it, edit=False):
        t = self.verleih
        t.blockSignals(True)
        r = t.rowCount()
        t.insertRow(r)
        chk = SortItem("")
        chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        chk.setCheckState(Qt.Checked if it.get("done") else Qt.Unchecked)
        t.setItem(r, 0, chk)
        kosten = it.get("kosten")
        for c, val in ((1, it.get("gegenstand", "")), (2, it.get("verleiher", "")),
                       (3, eur(kosten, False) if kosten else ""), (4, it.get("abholung", "")),
                       (5, it.get("rueckgabe", ""))):
            t.setItem(r, c, SortItem(val))
        t.blockSignals(False)
        if edit:
            t.setCurrentCell(r, 1)
            t.editItem(t.item(r, 1))
        self.verleih_sum()

    def verleih_rows(self):
        out = []
        for r in range(self.verleih.rowCount()):
            def tx(c):
                it = self.verleih.item(r, c)
                return it.text().strip() if it else ""
            try:
                kosten = float(tx(3).replace(".", "").replace(",", ".")) if tx(3) else 0.0
            except ValueError:
                kosten = 0.0
            if tx(1):
                out.append(dict(done=self.verleih.item(r, 0).checkState() == Qt.Checked, gegenstand=tx(1),
                                verleiher=tx(2), kosten=kosten, abholung=tx(4), rueckgabe=tx(5)))
        return out

    def verleih_remove(self):
        for r in sorted({i.row() for i in self.verleih.selectedIndexes()}, reverse=True):
            self.verleih.removeRow(r)
        self.verleih_sum()

    def verleih_sum(self):
        if not hasattr(self, "verleih_info"):
            return
        rows = self.verleih_rows()
        s = sum(r["kosten"] for r in rows)
        offen = sum(1 for r in rows if not r["done"])
        self.verleih_info.setText((f"Mietkosten gesamt {eur(s)}" if rows else "Noch nichts zugemietet.")
                                  + (f" · {offen} offen" if offen else "")
                                  + " · Die Zahlung an den Verleiher als Ausgabe buchen und mit dem Auftrag verknüpfen.")

    # ------------------------------------------------ Zusatzdaten / Verlängerung / Rechnungen
    def extra_data(self):
        d = dict(self.ex)
        d.update(aufbau=self.t_aufbau.text().strip(), ende=self.t_ende.text().strip(),
                 abbau=self.t_abbau.text().strip(), verl_std=self.verl_std.value(), verl_satz=self.verl_satz.value(),
                 ablauf=self.ablauf_rows(), eroeffnung=self.w_eroeffnung.text().strip(),
                 must=self.w_must.toPlainText().strip(), dont=self.w_dont.toPlainText().strip(),
                 wuensche=self.w_wuensche.toPlainText().strip(), verleih=self.verleih_rows())
        for k, w in self.loc.items():
            d[k] = w.text().strip()
        d["ort_kunde"] = self.ort_kunde.isChecked()
        d["galerie_pw"] = self.galerie_pw.text().strip()
        d["loc_fotos"] = self.loc_photo_paths()
        if getattr(self, "bf", None):
            fv = dict(d.get("felder") or {})
            for k, w in self.bf.items():
                fv[k] = (w.toPlainText().strip() if isinstance(w, QPlainTextEdit) else
                         w.value() if isinstance(w, QDoubleSpinBox) else w.text().strip())
            d["felder"] = fv
        return d

    # ------------------------------------------------ Ort / Karte / Galerie
    def customer_address(self):
        cid = self.kunde.currentData()
        c = self.db.one("SELECT * FROM contacts WHERE id=?", (cid,)) if cid else None
        if not c:
            return ""
        return ", ".join(x for x in ((c["strasse"] or "").strip(),
                                     f"{c['plz'] or ''} {c['ort'] or ''}".strip()) if x)

    def sync_ort(self, on):
        self.ort.setEnabled(not on)
        if on:
            a = self.customer_address()
            if a:
                self.ort.setText(a)
            elif not self.kunde.currentData():
                self.ort.setPlaceholderText("Bitte zuerst einen Kunden wählen")

    def show_map(self):
        addr = self.ort.text().strip() or self.customer_address()
        if not addr:
            QMessageBox.information(self, "Karte", "Bitte einen Ort eintragen oder einen Kunden mit Adresse wählen.")
            return
        self.ensure_saved()
        D.MapDialog(self.db, addr, self.titel.text().strip(), self, contact_id=self.kunde.currentData(),
                    job_id=self.jid).exec()
        self.refresh_links()

    def mail_gallery(self):
        link, pw = self.galerie.text().strip(), self.galerie_pw.text().strip()
        if not link:
            QMessageBox.information(self, "Galerie", "Bitte zuerst den Galerie-Link eintragen.")
            return
        if not self.ensure_saved():
            return
        cid = self.kunde.currentData()
        c = self.db.one("SELECT * FROM contacts WHERE id=?", (cid,)) if cid else None
        from .docops import contact_mail
        contact_mail(self.db, c, self, self.db.job(self.jid), "galerie")

    def verl_update(self, *_):
        s = self.verl_std.value() * self.verl_satz.value()
        self.verl_sum.setText(f"= {eur(s)}" if s else "")

    def verl_to_invoice(self):
        if not self.verl_std.value() or not self.verl_satz.value():
            QMessageBox.information(self, "Verlängerung", "Bitte Stunden und Stundensatz eintragen.")
            return
        if not self.ensure_saved():
            return
        if add_verlaengerung(self.db, self.jid, self):
            self.refresh_links()

    def _invoice_button(self):
        tb = QToolButton()
        tb.setText("+ Rechnung ▾")
        tb.setPopupMode(QToolButton.InstantPopup)
        tb.setMenu(invoice_menu(self, self.db, self._saved_jid, self._after_invoice))
        return tb

    def _saved_jid(self):
        return self.jid if self.save(quiet=True) else None

    def _after_invoice(self):
        j = self.db.job(self.jid)
        self.status.setCurrentText(j["status"])
        self.refresh_links()

    # ------------------------------------------------ Packlisten-Vorlagen
    def fill_tpl_menu(self):
        m = self.tpl_menu
        m.clear()
        tpls = self.db.liste("packvorlagen")
        for name, items in tpls.items():
            m.addAction(f"„{amp(name)}“ laden ({len(items)})", lambda n=name: self.pack_load(n))
        if tpls:
            m.addSeparator()
        m.addAction("Aktuelle Liste als Vorlage speichern …", self.pack_save_tpl)
        m.addAction("Vorlagen bearbeiten …", lambda: D.PackVorlagenDialog(self.db, self).exec())

    def pack_load(self, name):
        have = {self.pack.item(i).text() for i in range(self.pack.count())}
        for t in self.db.liste("packvorlagen").get(name, []):
            if t not in have:
                self._pack_item(t)
        self.pack_count()

    def pack_save_tpl(self):
        items = [self.pack.item(i).text() for i in range(self.pack.count())]
        if not items:
            QMessageBox.information(self, "Leer", "Die Packliste ist noch leer.")
            return
        name, ok = QInputDialog.getText(self, "Als Vorlage speichern", "Name der Vorlage:",
                                        text=D.list_combo_text(self.art) or "Meine Vorlage")
        name = (name or "").strip()
        if ok and name:
            tpls = dict(self.db.liste("packvorlagen"))
            tpls[name] = items
            self.db.save_liste("packvorlagen", tpls)

    # ------------------------------------------------ Packliste
    def _pack_item(self, text, done=False):
        it = QListWidgetItem(text)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
        it.setCheckState(Qt.Checked if done else Qt.Unchecked)
        self.pack.addItem(it)

    def pack_add(self):
        t = self.pack_in.text().strip()
        if t:
            self._pack_item(t)
            self.pack_in.clear()
            self.pack_count()

    def pack_from_equipment(self):
        order = {g: i for i, g in enumerate(self.db.liste("equipmentgruppen"))}
        eq = sorted(self.db.q("SELECT * FROM equipment WHERE ausgeschieden_am IS NULL"),
                    key=lambda e: (order.get(e["gruppe"] or "", 999), e["gruppe"] or "", (e["name"] or "").lower()))
        rows = [(e["id"], [e["name"], e["gruppe"] or "–"]) for e in eq]
        have = {self.pack.item(i).text() for i in range(self.pack.count())}
        rows = [r for r in rows if r[1][0] not in have]
        if not rows:
            QMessageBox.information(self, "Equipment", "Kein (weiteres) Equipment vorhanden.")
            return
        dlg = LinkPicker("Equipment zur Packliste", ["Gerät", "Gruppe"], rows, self, "Übernehmen")
        if dlg.exec():
            names = dict((rid, v[0]) for rid, v in rows)
            for rid in dlg.chosen():
                self._pack_item(names[rid])
            self.pack_count()

    def pack_remove(self):
        for it in self.pack.selectedItems():
            self.pack.takeItem(self.pack.row(it))
        self.pack_count()

    def pack_reset(self):
        for i in range(self.pack.count()):
            self.pack.item(i).setCheckState(Qt.Unchecked)

    def pack_count(self, *_):
        n = self.pack.count()
        done = sum(1 for i in range(n) if self.pack.item(i).checkState() == Qt.Checked)
        self.pack_info.setText(f"{done} von {n} eingepackt" if n else
                               "Noch leer – Gegenstände eintippen oder aus dem Equipment übernehmen. "
                               "Doppelklick auf einen Eintrag zum Ändern.")

    # ------------------------------------------------ Kalender
    def export_ics(self):
        if not self.has_date.isChecked():
            QMessageBox.information(self, "Kein Termin", "Bitte zuerst ein Datum für den Auftrag eintragen.")
            return
        if not self.ensure_saved():
            return
        d = self.datum.date().toString("yyyyMMdd")
        zeit = uhrzeit(self.zeit.text())
        try:
            h, m = (int(x) for x in zeit.split(":")[:2]) if zeit else (None, None)
        except ValueError:
            h = m = None

        def esc(x):
            return (x or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
        if h is not None:
            start = f"DTSTART;TZID=Europe/Vienna:{d}T{h:02d}{m:02d}00"
            ende = re.fullmatch(r"(\d{2}):(\d{2})", uhrzeit(self.t_ende.text()))
            if ende:                             # „Ende“ aus dem Auftrag; vor dem Beginn = nach Mitternacht
                tag = self.datum.date().addDays(1 if (int(ende[1]), int(ende[2])) <= (h, m) else 0)
                if int(ende[1]) == 24:
                    ende_t = "000000"
                else:
                    ende_t = f"{ende[1]}{ende[2]}00"
                end = f"DTEND;TZID=Europe/Vienna:{tag.addDays(1 if int(ende[1]) == 24 else 0).toString('yyyyMMdd')}T{ende_t}"
            else:
                end = f"DTEND;TZID=Europe/Vienna:{d}T{min(h + 2, 23):02d}{m:02d}00"
        else:
            nxt = self.datum.date().addDays(1).toString("yyyyMMdd")
            start, end = f"DTSTART;VALUE=DATE:{d}", f"DTEND;VALUE=DATE:{nxt}"
        kunde = self.kunde.currentText() if self.kunde.currentData() else ""
        desc = "\n".join(x for x in (f"Kunde: {kunde}" if kunde else "",
                                     f"Kontakt vor Ort: {self.ap.text()} {self.tel.text()}".strip()
                                     if self.ap.text() or self.tel.text() else "",
                                     self.notiz.toPlainText().strip()) if x)
        ics = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Quittly//Auftrag//DE", "BEGIN:VEVENT",
                           f"UID:quittly-auftrag-{self.jid}@quittly", f"DTSTAMP:{datetime.utcnow():%Y%m%dT%H%M%SZ}",
                           start, end, f"SUMMARY:{esc(self.titel.text().strip())}",
                           f"LOCATION:{esc(self.ort.text().strip())}", f"DESCRIPTION:{esc(desc)}",
                           "END:VEVENT", "END:VCALENDAR", ""])
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in self.titel.text().strip()) or "Auftrag"
        import tempfile
        fn = Path(tempfile.mkdtemp(prefix="quittly_kalender_")) / f"{safe}.ics"      # nur zum Übergeben an den Kalender
        fn.write_text(ics, encoding="utf-8", newline="")
        D.open_file(fn)


# ====================================================================== Status anpassen
class JobStatusDialog(D.Einbettbar, QDialog):
    """Eigene Status für Aufträge: Name, Farbe, Bedeutung, Reihenfolge."""
    FARBEN = ["#e0e7ff", "#dbeafe", "#cffafe", "#fef3c7", "#fde68a", "#fed7aa", "#fecaca", "#fbcfe8", "#e9d5ff",
              "#d1fae5", "#a7f3d0", "#f3f4f6"]

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Auftrags-Status anpassen")
        self.resize(720, 480)
        lay = QVBoxLayout(self)
        lay.addWidget(hint("Reihenfolge = Ablauf eines Auftrags. „Bedeutung“ steuert, ob ein Auftrag noch aktiv ist und ob "
                           "der Liefertermin überwacht wird. Umbenennen ändert auch bestehende Aufträge mit."))
        from PySide6.QtWidgets import QTableWidget, QAbstractItemView, QHeaderView
        self.t = QTableWidget(0, 3)
        self.t.setHorizontalHeaderLabels(["Status", "Farbe", "Bedeutung"])
        self.t.verticalHeader().setVisible(False)
        self.t.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.t.setColumnWidth(1, 120)
        self.t.setColumnWidth(2, 290)
        lay.addWidget(self.t, 1)
        for st in db.job_statuses():
            self._add(st["name"], st["farbe"], st.get("phase", "offen"), st["name"])
        br = QHBoxLayout()
        br.addWidget(button("+ Status", lambda: self._add("Neuer Status", "#e0e7ff", "offen", None, select=True)))
        br.addWidget(button("↑", lambda: self._move(-1)))
        br.addWidget(button("↓", lambda: self._move(1)))
        br.addWidget(button("Entfernen", self._remove, "danger"))
        br.addWidget(button("Standard wiederherstellen", self._defaults))
        br.addStretch()
        lay.addLayout(br)
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.t, br)
        bb = QHBoxLayout()
        bb.addStretch()
        ok = QPushButton("Speichern")
        ok.setObjectName("primary")
        ok.clicked.connect(self.save)
        c = QPushButton("Abbrechen")
        c.clicked.connect(self.reject)
        bb.addWidget(ok)
        bb.addWidget(c)
        lay.addLayout(bb)
        self.nur_fenster = [ok, c]
        self.ersatz = {}            # entfernter Status → neuer Status für bestehende Aufträge (erst beim Speichern)

    def stand(self):
        return [(x["name"], x["farbe"], x["phase"]) for x in self._rows()]

    def _color_btn(self, farbe):
        from PySide6.QtWidgets import QToolButton, QMenu
        b = QToolButton()
        b.setProperty("farbe", farbe)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setMinimumWidth(100)

        def set_col(c):
            b.setProperty("farbe", c)
            b.setText("  " + c)
            b.setStyleSheet(f"QToolButton {{ background:{c}; color:#111827; border:1px solid #d1d5db; border-radius:6px; "
                            "padding:3px 8px; }")
        m = QMenu(b)
        for c in self.FARBEN:
            from .tabs import _dot_icon
            pm_btn = m.addAction(_dot_icon(c), c)
            pm_btn.triggered.connect(lambda _=False, c=c: set_col(c))
        m.addSeparator()

        def custom():
            from PySide6.QtWidgets import QColorDialog
            col = QColorDialog.getColor(QColor(b.property("farbe")), self, "Farbe")
            if col.isValid():
                set_col(col.name())
        m.addAction("Eigene Farbe …", custom)
        b.setMenu(m)
        set_col(farbe)
        return b

    def _add(self, name, farbe, phase, orig, select=False):
        r = self.t.rowCount()
        self.t.insertRow(r)
        from PySide6.QtWidgets import QTableWidgetItem
        it = SortItem(name)
        it.setData(Qt.UserRole, orig)
        self.t.setItem(r, 0, it)
        self.t.setCellWidget(r, 1, self._color_btn(farbe))
        cb = QComboBox()
        for key, label in JOB_PHASEN:
            cb.addItem(label, key)
        cb.setCurrentIndex(max(cb.findData(phase), 0))
        self.t.setCellWidget(r, 2, cb)
        if select:
            self.t.selectRow(r)
            self.t.editItem(it)

    def _rows(self):
        return [dict(name=self.t.item(r, 0).text().strip(), farbe=self.t.cellWidget(r, 1).property("farbe"),
                     phase=self.t.cellWidget(r, 2).currentData(), orig=self.t.item(r, 0).data(Qt.UserRole))
                for r in range(self.t.rowCount())]

    def _load(self, rows):
        self.t.setRowCount(0)
        for x in rows:
            self._add(x["name"], x["farbe"], x["phase"], x.get("orig"))

    def _move(self, d):
        r = self.t.currentRow()
        rows = self._rows()
        if r < 0 or not 0 <= r + d < len(rows):
            return
        rows[r], rows[r + d] = rows[r + d], rows[r]
        self._load(rows)
        self.t.selectRow(r + d)

    def _remove(self):
        r = self.t.currentRow()
        if r < 0:
            return
        rows = self._rows()
        if len(rows) <= 1:
            return
        orig = rows[r]["orig"]
        n = self.db.one("SELECT COUNT(*) n FROM jobs WHERE status=?", (orig,))["n"] if orig else 0
        if n:
            others = [x["name"] for i, x in enumerate(rows) if i != r]
            ziel, ok = QInputDialog.getItem(self, "Status wird verwendet",
                                            f"{n} Auftrag/Aufträge haben den Status „{orig}“.\nWelchen Status sollen "
                                            "sie stattdessen bekommen?", others, 0, False)
            if not ok:
                return
            self.ersatz[orig] = ziel
        del rows[r]
        self._load(rows)

    def _defaults(self):
        from .core import DEFAULT_JOB_STATUS
        cur = {x["orig"] for x in self._rows() if x["orig"]}
        self._load([dict(x, orig=x["name"] if x["name"] in cur else None) for x in DEFAULT_JOB_STATUS])

    def save(self):
        rows = self._rows()
        names = [x["name"] for x in rows]
        if any(not n for n in names) or len(set(names)) != len(names):
            QMessageBox.warning(self, "Status prüfen", "Jeder Status braucht einen eigenen, nicht leeren Namen.")
            return
        used = [r["status"] for r in self.db.q("SELECT DISTINCT status FROM jobs")]
        renames = {x["orig"]: x["name"] for x in rows if x["orig"]}
        missing = [u for u in used if u and u not in renames and u not in names]
        for u in missing:
            if self.ersatz.get(u) in names:
                renames[u] = self.ersatz[u]
                continue
            ziel, ok = QInputDialog.getItem(self, "Status fehlt", f"Einige Aufträge haben den Status „{u}“, den es "
                                            "nicht mehr gibt. Welchen sollen sie bekommen?", names, 0, False)
            if not ok:
                return
            renames[u] = ziel
        self.db.save_job_statuses([{"name": x["name"], "farbe": x["farbe"], "phase": x["phase"]} for x in rows],
                                  renames)
        self.accept()


class MappeDialog(QDialog):
    """Auswahl, was in die Auftragsmappe kommt (wird gemerkt)."""

    def __init__(self, parent):
        super().__init__(parent)
        import sys
        from .docops import MAPPE_TEILE
        self.setWindowTitle("Auftragsmappe")
        self.setMinimumWidth(460)
        st = QSettings("Quittly", "Quittly")
        saved = st.value("auftragsmappe/teile")
        saved = saved.split(",") if isinstance(saved, str) and saved else None
        v = QVBoxLayout(self)
        v.addWidget(D.DialogHeader("auftraege", "#db2777", "Auftragsmappe als PDF",
                                   "Alles zum Auftrag in einem PDF – zum Ausdrucken oder fürs Handy."))
        self.checks = {}
        for key, label, default in MAPPE_TEILE:
            cb = QCheckBox(label)
            cb.setChecked(key in saved if saved is not None else default)
            if key == "auswertung":
                cb.setToolTip("Enthält Gewinn und Kosten – nicht mitschicken, wenn die Mappe an Helfer geht.")
            self.checks[key] = cb
            v.addWidget(cb)
        v.addWidget(hint("Die Mappe wird im Quittly-Datenordner unter „Auftragsmappen“ gespeichert – liegt der "
                         "in OneDrive, ist sie automatisch auch am Handy (OneDrive-App)."))
        v.addSpacing(6)
        row = QHBoxLayout()
        row.addWidget(QLabel("Danach:"))
        self.aktion_cb = QComboBox()
        self.aktion_cb.addItem("PDF öffnen", "open")
        self.aktion_cb.addItem("Per E-Mail senden (an mich)", "mail")
        if sys.platform == "win32":
            self.aktion_cb.addItem("Teilen … (WhatsApp, Smartphone-Link …)", "share")
        i = self.aktion_cb.findData(st.value("auftragsmappe/aktion", "open"))
        self.aktion_cb.setCurrentIndex(max(i, 0))
        row.addWidget(self.aktion_cb, 1)
        v.addLayout(row)
        v.addWidget(D.dialog_footer([], "PDF erstellen", self.ok, "Abbrechen", self.reject, "#db2777"))

    def ok(self):
        self.teile = [k for k, cb in self.checks.items() if cb.isChecked()]
        self.aktion = self.aktion_cb.currentData()
        st = QSettings("Quittly", "Quittly")
        st.setValue("auftragsmappe/teile", ",".join(self.teile))
        st.setValue("auftragsmappe/aktion", self.aktion)
        self.accept()


class _PhotoList(QListWidget):
    """Vorschaubilder mit Drag & Drop von Dateien."""

    def __init__(self, dlg):
        super().__init__()
        self.dlg = dlg
        from PySide6.QtCore import QSize
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(170, 120))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setSpacing(6)
        self.setSelectionMode(QListWidget.ExtendedSelection)
        self.setAcceptDrops(True)
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(False)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            self.dlg.add_photos([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()
        else:
            super().dropEvent(e)
