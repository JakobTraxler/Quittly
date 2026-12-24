"""Dialoge: Buchung, Kontakt, Rechnung/Angebot, CSV-Import, Wiederherstellen."""
import csv
import hashlib
import html
import io
import re
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QScrollArea, QRadioButton, QApplication, QTabWidget, QCheckBox, QComboBox, QDateEdit, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QToolButton, QVBoxLayout, QWidget, QMenu)

from .tablekit import SORT as _SORT, SortItem  # Zahlen/Datum richtig sortieren
from .core import PREISARTEN, amp, eur, iso_to_de, summe, zeile
from .icons import check, icon, img, push, rich, search_icon
from .hilfe import InfoKnopf, mit_i
from .kalkulation import grund_positionen, grund_text
from .imaging import load_pdf_copy
from . import theme as T


# ------------------------------------------------------------------ Helfer
def date_edit(iso=None):
    """Datumsfeld (eigenes Feld: frei tippen, Kürzel, Kalender-Knopf)."""
    from .datefield import DateField
    return DateField(QDate.fromString(iso[:10], "yyyy-MM-dd") if iso else QDate.currentDate())


def money_spin(maxv=10_000_000):
    s = QDoubleSpinBox()
    s.setRange(0, maxv)
    s.setDecimals(2)
    s.setSuffix(" €")
    s.setGroupSeparatorShown(True)
    return s


def open_file(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def parse_amount(s):
    s = (s or "").replace("EUR", "").replace("€", "").replace(" ", "").replace(" ", "").strip()
    if not s:
        raise ValueError("leer")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def parse_date(s):
    s = (s or "").strip()[:10]
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y", "%d/%m/%Y", "%Y.%m.%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(s)


def fill_combo(combo, rows, label, current=None, empty=None):
    combo.clear()
    if empty is not None:
        combo.addItem(empty, None)
    for r in rows:
        combo.addItem(label(r), r["id"])
    if current is not None:
        i = combo.findData(current)
        if i >= 0:
            combo.setCurrentIndex(i)


# ------------------------------------------------------------------ Buchung
class BookingDialog(QDialog):
    def __init__(self, db, art, booking_id=None, parent=None, defaults=None):
        super().__init__(parent)
        self.db, self.art, self.bid = db, art, booking_id
        self.pending = []          # neue Dateien
        self.removed = []          # entfernte Anhang-IDs
        b = db.one("SELECT * FROM bookings WHERE id=?", (booking_id,)) if booking_id else None
        d = dict(b) if b else (defaults or {})
        self.setWindowTitle(("Eingang (Einnahme)" if art == "E" else "Ausgang (Ausgabe)") + (" bearbeiten" if b else " erfassen"))
        self.resize(580, 660)

        f = QFormLayout()
        self.datum = date_edit(d.get("datum"))
        self.beschreibung = QLineEdit(d.get("beschreibung") or "")
        self.betrag = money_spin()
        self.betrag.setValue(d.get("betrag") or 0)
        self.kategorie = QComboBox()
        fill_combo(self.kategorie, db.categories(art),
                   lambda r: f"{r['name']}  (KZ {r['kz']})" if r["kz"] else r["name"], d.get("kategorie_id"))
        self.kontakt = QComboBox()
        typ = "Kunde" if art == "E" else "Lieferant"
        rows = db.contacts(typ) + [r for r in db.contacts() if r["typ"] not in (typ, "Eigene")]
        fill_combo(self.kontakt, rows, db.contact_label, d.get("contact_id"), empty="— kein Kontakt —")
        self.zahlungsart = QComboBox()
        self.zahlungsart.setToolTip("Bank = über das Konto, Bar = Kassa (Bargeld). Eigene Arten: „Anpassen …“")
        fill_zahlungsart(self.zahlungsart, db, d.get("zahlungsart_name") or d.get("zahlungsart") or "Bank")
        self.privat = QSpinBox()
        self.privat.setRange(0, 100)
        self.privat.setSuffix(" %")
        self.privat.setValue(int(d.get("privatanteil") or 0))
        self.notiz = QPlainTextEdit(d.get("notiz") or "")
        self.notiz.setPlaceholderText("Verwendungszweck, Auftrag, Bemerkungen …")
        self.notiz.setMaximumHeight(90)
        f.addRow("Datum", self.datum)
        self.hint_jahr = QLabel()
        self.hint_jahr.setWordWrap(True)
        self.hint_jahr.setObjectName("hint")
        self.hint_jahr.setVisible(False)
        f.addRow("", self.hint_jahr)
        f.addRow("Beschreibung", self.beschreibung)
        f.addRow("Betrag (brutto)", self.betrag)
        f.addRow("Kontakt", self.kontakt)
        f.addRow("Kategorie", self.kategorie)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setTextFormat(Qt.RichText)
        self.warn.hide()
        f.addRow("", self.warn)
        self.sugg = SuggestRow()
        f.addRow("", self.sugg)
        self.form = f
        self.gut = QComboBox()
        self.gut.setToolTip("Rückgabe oder Preisnachlass: die ursprüngliche Ausgabe wählen. Bei Equipment sinkt dadurch der "
                            "Anschaffungspreis, sonst die passende Kategorie.")
        self._gut0 = (d.get("gutschrift_zu"), d.get("gutschrift_kat"))
        if art == "E":
            f.addRow(mit_i("Gehört zu", "gutschrift"), self.gut)
            self.kategorie.currentIndexChanged.connect(self._gut_fuellen)
            self.kontakt.currentIndexChanged.connect(self._gut_fuellen)
        f.addRow("Zahlungsart", self.zahlungsart)
        if art == "A":
            f.addRow(mit_i("Privatanteil", "privatanteil"), self.privat)
        self.job = job_combo(db, (b["job_id"] if b else None) or d.get("job_id"))
        f.addRow("Auftrag", self.job)
        self.fixk = QCheckBox("Fixkosten – fallen unabhängig von Aufträgen an")
        self.fixk.setChecked(bool(d.get("fixkosten")))
        if art == "A":
            f.addRow("", mit_i(self.fixk, "fixhaken"))
        f.addRow("Notiz", self.notiz)

        # --- Mehr: Leistungsdatum, Steuerjahr, privat
        from PySide6.QtWidgets import QToolButton
        self.more_btn = QToolButton()
        self.more_btn.setText("▸ Mehr (Leistungsdatum, Steuerjahr, privat)")
        self.more_btn.setObjectName("linkBtn")
        self.more_btn.setCursor(Qt.PointingHandCursor)
        self.more_btn.setStyleSheet("QToolButton { border:none; background:transparent; color:#6b7280; }")
        f.addRow("", self.more_btn)
        self.more = QWidget()
        mf = QFormLayout(self.more)
        mf.setContentsMargins(0, 0, 0, 0)
        lrow = QHBoxLayout()
        self.ld_on = QCheckBox("abweichend:")
        self.ld = date_edit(d.get("leistungsdatum") or d.get("datum"))
        self.ld_on.setChecked(bool(d.get("leistungsdatum")))
        self.ld.setEnabled(self.ld_on.isChecked())
        self.ld_on.toggled.connect(self.ld.setEnabled)
        lrow.addWidget(self.ld_on)
        lrow.addWidget(self.ld)
        lrow.addStretch()
        mf.addRow("Leistungsdatum", lrow)
        mf.addRow("", self._hint("Wann die Leistung war (z. B. Weihnachtsfeier im Dezember, bezahlt im Jänner). Nur für "
                                 "deine Auswertung – steuerlich zählt das Zahlungsdatum."))
        self.sj = QComboBox()
        self.sj.addItem("wie Zahlungsdatum (Standard)", None)
        mf.addRow("Steuerjahr", self.sj)
        mf.addRow("", self._hint("Abweichend vom Zahlungsdatum – bitte nur, wenn du sicher bist (z. B. regelmäßige "
                                 "Zahlung innerhalb von 15 Tagen um den Jahreswechsel). Im Zweifel Steuerberater fragen."))
        self.priv = check("brille", "Privat – nur im Privatmodus sichtbar, nie in Steuer-Exporten")
        self.priv.setChecked(bool(d.get("privat")) if b else bool(d.get("privat", db.include_private)))
        mf.addRow("", self.priv)
        self.more.setVisible(bool(d.get("leistungsdatum") or d.get("steuerjahr") or self.priv.isChecked()))
        self.more_btn.setText(("▾" if self.more.isVisible() else "▸") + " Mehr (Leistungsdatum, Steuerjahr, privat)")
        self.more_btn.clicked.connect(self._toggle_more)
        f.addRow(self.more)
        self._steuerjahr0 = d.get("steuerjahr")
        self.datum.dateChanged.connect(self._year_changed)
        self._year_changed()

        # --- Vorschläge (Kategorie, Auftrag, Beschreibung)
        from PySide6.QtWidgets import QCompleter
        descs = [r["beschreibung"] for r in db.q(
            "SELECT beschreibung, COUNT(*) n FROM bookings WHERE art=? AND beschreibung<>'' GROUP BY beschreibung "
            "ORDER BY n DESC LIMIT 800", (art,))]
        comp = QCompleter(descs, self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.beschreibung.setCompleter(comp)
        comp.activated.connect(lambda *_: self.update_suggestions())
        self.kontakt.currentIndexChanged.connect(self.update_suggestions)
        self.beschreibung.editingFinished.connect(self.update_suggestions)
        self.kategorie.currentIndexChanged.connect(self.update_suggestions)
        self.job.currentIndexChanged.connect(self.update_suggestions)
        QTimer.singleShot(0, self.update_suggestions)
        self.setAcceptDrops(True)

        box = QGroupBox("Belege (Rechnung, Kassabon, Handyfoto …)")
        bl = QVBoxLayout(box)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self.open_selected)
        bl.addWidget(self.list)
        row = QHBoxLayout()
        for text, fn in (("Hinzufügen …", self.add_file), ("Öffnen", self.open_selected),
                         ("Entfernen", self.remove_selected)):
            btn = QPushButton(text)
            btn.clicked.connect(fn)
            row.addWidget(btn)
        row.addStretch()
        bl.addLayout(row)
        from .ki import KiZeile
        self.ki = KiZeile(db, self)
        self.ki.fertig.connect(self._ki_fertig)
        self._ki_items = []
        bl.addWidget(self.ki)
        if b:
            for a in db.attachments(b["id"]):
                it = QListWidgetItem(icon("clip", T.accent(), 16), Path(a['pfad']).name)
                it.setData(Qt.UserRole, ("db", a["id"], a["pfad"]))
                self.list.addItem(it)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        col = "#16a34a" if art == "E" else "#dc2626"
        sub = (f"{iso_to_de(b['datum'])} · {eur(b['betrag'])} · {self.db.zahlungsart_text(b)}" if b
               else "Bank oder Bar – Beleg gleich unten anhängen")
        lay.addWidget(DialogHeader("buchungen", col, ("Einnahme" if art == "E" else "Ausgabe")
                                   + (f": {b['beschreibung']}" if b and b["beschreibung"] else
                                      (" bearbeiten" if b else " erfassen")), sub))
        innen = QWidget()
        il = QVBoxLayout(innen)
        il.setContentsMargins(0, 0, 4, 0)
        il.addLayout(f)
        il.addWidget(box)
        il.addStretch(1)
        lay.addWidget(Rollflaeche(innen), 1)
        lay.addWidget(dialog_footer([], "Speichern", self.save, "Abbrechen", self.reject))
        self.extra = d
        self._bid_existing = bool(b)
        self._gut_fuellen()

    @staticmethod
    def _hint(text):
        h = QLabel(text)
        h.setWordWrap(True)
        h.setObjectName("hint")
        return h

    def _ist_gutschrift(self):
        return self.art == "E" and self.kategorie.currentText().startswith("Storno")

    def _gut_fuellen(self, *_):
        """Zu welcher Ausgabe gehört die Gutschrift? Passende zuerst, darunter ganze Kategorien."""
        if self.art != "E":
            return
        an = self._ist_gutschrift()
        self.form.setRowVisible(self.gut, an)
        if not an:
            return
        db = self.db
        alt = self.gut.currentData() if self.gut.count() else None
        if alt is None:
            zu, kat = self._gut0
            alt = ("b", zu) if zu else ("k", kat) if kat else None
        cid = self.kontakt.currentData()
        txt = {w for w in re.findall(r"[a-zäöüß0-9]{4,}", self.beschreibung.text().lower())}
        rows = db.q("SELECT b.*, c.name kn FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id WHERE b.art='A' AND "
                    "b.datum<=? AND COALESCE(c.name,'') NOT LIKE 'Privat%' AND COALESCE(c.name,'') NOT LIKE 'Storno%' "
                    "ORDER BY b.datum DESC LIMIT 400", (self.datum.date().toString("yyyy-MM-dd"),))

        def punkte(b):
            t = (b["beschreibung"] or "").lower() + " " + (b["notiz"] or "").lower()
            return (3 if cid and b["contact_id"] == cid else 0) + (2 if any(w in t for w in txt) else 0) + \
                (1 if self.betrag.value() and abs(b["betrag"] - self.betrag.value()) < 0.01 else 0)
        rows = sorted(rows, key=lambda b: -punkte(b))[:60]
        if alt and alt[0] == "b" and alt[1] not in {b["id"] for b in rows}:
            rows += db.q("SELECT b.*, c.name kn FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id WHERE b.id=?",
                         (alt[1],))
        self.gut.clear()
        self.gut.addItem("— bitte wählen (sonst: Übrige Ausgaben) —", None)
        for b in rows:
            self.gut.addItem(f"{iso_to_de(b['datum'])} · {(b['beschreibung'] or b['kn'] or '')[:40]} · {eur(b['betrag'])}",
                             ("b", b["id"]))
        self.gut.insertSeparator(self.gut.count())
        for c in db.categories("A"):
            if not c["name"].startswith(("Privat", "Storno", "Nicht zugeordnet", "Abschreibung")):
                self.gut.addItem("Kategorie: " + c["name"], ("k", c["id"]))
        for i in range(self.gut.count()):
            v = self.gut.itemData(i)
            if alt and v and tuple(v) == tuple(alt):
                self.gut.setCurrentIndex(i)
                break

    def _gutschrift(self):
        v = self.gut.currentData() if self._ist_gutschrift() else None
        return dict(gutschrift_zu=v[1] if v and v[0] == "b" else None, gutschrift_kat=v[1] if v and v[0] == "k" else None)

    def _toggle_more(self):
        self.more.setVisible(not self.more.isVisible())
        self.more_btn.setText(("▾" if self.more.isVisible() else "▸") + " Mehr (Leistungsdatum, Steuerjahr, privat)")

    def _year_changed(self, *_):
        dt = self.datum.date()
        y = dt.year()
        cur = self.sj.currentData() if self.sj.count() > 1 else self._steuerjahr0
        self.sj.blockSignals(True)
        while self.sj.count() > 1:
            self.sj.removeItem(1)
        for yy in (y - 1, y + 1):
            self.sj.addItem(f"{yy} (abweichend)", yy)
        if cur:
            i = self.sj.findData(int(cur))
            self.sj.setCurrentIndex(i if i >= 0 else 0)
        self.sj.blockSignals(False)
        # 15-Tage-Regel: Hinweis nahe am Jahreswechsel
        near_new = dt.month() == 1 and dt.day() <= 15
        near_old = dt.month() == 12 and dt.day() >= 17
        if (near_new or near_old) and not self.sj.currentData():
            other = y - 1 if near_new else y + 1
            self.hint_jahr.setText(img("idee", "#2563eb") + f"&nbsp; Knapp am Jahreswechsel. Regelmäßig wiederkehrende Zahlungen (z. B. Miete, Abo) "
                                   f"innerhalb von 15 Tagen zählen steuerlich zum Jahr, zu dem sie gehören. "
                                   f"<a href='sj'>Steuerjahr auf {other} setzen</a>")
            self.hint_jahr.setTextFormat(Qt.RichText)
            self._sj_other = other
            if not getattr(self, "_sj_linked", False):
                self._sj_linked = True
                self.hint_jahr.linkActivated.connect(lambda *_: (self.more.setVisible(True),
                                                                 self.sj.setCurrentIndex(
                                                                     self.sj.findData(self._sj_other)),
                                                                 self.hint_jahr.setVisible(False)))
            self.hint_jahr.setVisible(True)
        else:
            self.hint_jahr.setVisible(False)

    def update_suggestions(self, *_):
        db, art = self.db, self.art
        items = list(getattr(self, "_ki_items", []))
        cid = self.kontakt.currentData()
        kat = self.kategorie.currentData()
        if True:
            row = None
            txt = self.beschreibung.text().strip()
            if cid:
                row = db.one("SELECT b.kategorie_id k, c.name n, COUNT(*) z FROM bookings b JOIN categories c "
                             "ON c.id=b.kategorie_id WHERE b.contact_id=? AND b.art=? AND c.name<>'Nicht zugeordnet' "
                             "GROUP BY b.kategorie_id ORDER BY z DESC LIMIT 1", (cid, art))
            if not row and txt:
                row = db.one("SELECT b.kategorie_id k, c.name n, COUNT(*) z FROM bookings b JOIN categories c "
                             "ON c.id=b.kategorie_id WHERE b.beschreibung=? AND b.art=? AND c.name<>'Nicht zugeordnet' "
                             "GROUP BY b.kategorie_id ORDER BY z DESC LIMIT 1", (txt, art))
            if row and row["k"] != kat:
                items.append((f"Kategorie: {row['n']}",
                              lambda _=False, k=row["k"]: self.kategorie.setCurrentIndex(self.kategorie.findData(k))))
        if cid and not self.job.currentData():
            d0 = self.datum.date().toString("yyyy-MM-dd")
            jrow = db.one("SELECT id, titel FROM jobs WHERE contact_id=? ORDER BY ABS(julianday(COALESCE(datum, "
                          "erstellt)) - julianday(?)) LIMIT 1", (cid, d0))
            if jrow:
                items.append((f"Auftrag: {jrow['titel'] or 'ohne Titel'}",
                              lambda _=False, j=jrow["id"]: self.job.setCurrentIndex(self.job.findData(j))))
        if not cid and self.beschreibung.text().strip():
            crow = db.one("SELECT contact_id c FROM bookings WHERE beschreibung=? AND contact_id IS NOT NULL "
                          "ORDER BY datum DESC LIMIT 1", (self.beschreibung.text().strip(),))
            if crow and self.kontakt.findData(crow["c"]) >= 0:
                name = self.kontakt.itemText(self.kontakt.findData(crow["c"]))
                items.append((f"Kontakt: {name}",
                              lambda _=False, c=crow["c"]: self.kontakt.setCurrentIndex(self.kontakt.findData(c))))
        n = len(getattr(self, "_ki_items", []))
        if n > 1:
            items.insert(0, ("Alles vom Beleg übernehmen", self._alle_vorschlaege))
        self.sugg.set_items(items)

    def _alle_vorschlaege(self, *_):
        for _t, fn in list(self._ki_items):
            fn()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add_new_files([u.toLocalFile() for u in e.mimeData().urls()
                            if u.isLocalFile() and Path(u.toLocalFile()).is_file()])

    def add_new_files(self, files, erkennen=True):
        for fn in files:
            it = QListWidgetItem(icon("clip", "#16a34a", 16), f"{Path(fn).name}  (neu)")
            it.setData(Qt.UserRole, ("new", None, fn))
            self.list.addItem(it)
        self._schon_da()
        if files and erkennen:
            self.recognize(files[0])

    def add_file(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Beleg auswählen", "",
                                                "Belege (*.pdf *.jpg *.jpeg *.png *.heic *.webp);;Alle Dateien (*)")
        self.add_new_files(files)

    def _schon_da(self, r=None):
        """Warnen, wenn der Beleg schon an einer anderen Buchung hängt oder dieselbe Ausgabe schon gebucht ist."""
        from . import erkennung as E
        db, texte = self.db, []
        try:
            da = E.vorhandene_belege(db)
            for i in range(self.list.count()):
                kind, _, p = self.list.item(i).data(Qt.UserRole)
                if kind != "new" or not Path(p).is_file():
                    continue
                for bid, q in da.get(Path(p).stat().st_size, []):
                    if bid != self.bid and E.pruefsumme(p) == E.pruefsumme(q):
                        b = db.one("SELECT * FROM bookings WHERE id=?", (bid,))
                        if b:
                            texte.append(f"{html.escape(Path(p).name)} hängt schon an „{html.escape(b['beschreibung'] or 'ohne Text')}“ vom "
                                         f"{iso_to_de(b['datum'])}, {eur(b['betrag'])}.")
                            break
            if r and not texte and not self.bid and r["betrag"]:
                a = E.abgleich(db, r, da)
                b = db.one("SELECT * FROM bookings WHERE id=?", (a["treffer"][0],)) if a["treffer"] else None
                if b:
                    texte.append(f"Vielleicht schon gebucht: „{html.escape(b['beschreibung'] or 'ohne Text')}“ vom {iso_to_de(b['datum'])}, "
                                 f"{eur(b['betrag'])}.")
        except OSError:
            pass
        self.warn.setText(img("warnung", "#c2410c") + "&nbsp; " + "<br>".join(texte) if texte else "")
        self.warn.setVisible(bool(texte))

    def recognize(self, fn):
        """Belegerkennung: Betrag, Datum und Händler aus PDF oder Foto als Vorschläge zum Anklicken."""
        if self.betrag.value() and self.beschreibung.text().strip():
            return
        from . import erkennung
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            r, g = erkennung.erkenne(fn, self.db)
        finally:
            QApplication.restoreOverrideCursor()
        self.ki.lesen(g, r)
        self._schon_da(r)
        self._beleg_vorschlaege(r, "Beleg")

    def _ki_fertig(self, r):
        self._beleg_vorschlaege(r, "KI")

    def _beleg_vorschlaege(self, r, wer):
        """Was gelesen wurde, erscheint als Knöpfe. Eingetragen wird es erst beim Anklicken."""
        items = []

        def dazu(text, fn):
            def klick(*_):
                fn()
                self._ki_items = [x for x in self._ki_items if x[0] != text]
                QTimer.singleShot(0, self.update_suggestions)
            items.append((text, klick))
        if r["betrag"] is not None and r["waehrung"] == "EUR" and abs(abs(r["betrag"]) - self.betrag.value()) > 0.004:
            dazu(f"{wer}: Betrag {eur(abs(r['betrag']))}", lambda: self.betrag.setValue(abs(r["betrag"])))
        if r["datum"] and not self._bid_existing and r["datum"] != self.datum.date().toString("yyyy-MM-dd"):   # gebucht: Zahltag bleibt
            dazu(f"{wer}: Datum {iso_to_de(r['datum'])}", lambda: self.datum.setDate(QDate.fromString(r["datum"], "yyyy-MM-dd")))
        text = r["name"] + (f" – {r['text']}" if r["name"] and r["text"] else r["text"])
        if text and text != self.beschreibung.text().strip():
            dazu(f"{wer}: {text[:46]}", lambda: self.beschreibung.setText(text))
        k = self.db.one("SELECT id FROM categories WHERE art=? AND name=?", (self.art, r["kategorie"])) if r["kategorie"] else None
        i = self.kategorie.findData(k["id"]) if k else -1
        if i >= 0 and i != self.kategorie.currentIndex():
            dazu(f"{wer}: Kategorie {r['kategorie'][:36]}", lambda: self.kategorie.setCurrentIndex(i))
        self._ki_items = items
        self.update_suggestions()
        if items or self.warn.isVisible():
            QTimer.singleShot(60, self._zeig_vorschlaege)

    def _zeig_vorschlaege(self):
        """Der Beleg wird unten angehängt, Warnung und Vorschläge stehen oben – dorthin scrollen."""
        for r in self.findChildren(Rollflaeche):
            r.ensureWidgetVisible(self.warn if self.warn.isVisible() else self.sugg, 0, 90)

    def done(self, r):
        self.ki.schluss()
        super().done(r)

    def open_selected(self, *_):
        it = self.list.currentItem()
        if not it:
            return
        kind, _, p = it.data(Qt.UserRole)
        open_file(self.db.data_dir / p if kind == "db" else p)

    def remove_selected(self):
        it = self.list.currentItem()
        if not it:
            return
        kind, aid, _ = it.data(Qt.UserRole)
        if kind == "db":
            self.removed.append(aid)
        self.list.takeItem(self.list.row(it))
        self._schon_da()

    def save(self):
        if self.betrag.value() <= 0 and not self.beschreibung.text().strip():
            QMessageBox.warning(self, "Angaben fehlen", "Bitte einen Betrag oder zumindest eine Beschreibung eingeben.")
            return
        data = dict(art=self.art, datum=self.datum.date().toString("yyyy-MM-dd"),
                    betrag=self.betrag.value(), beschreibung=self.beschreibung.text().strip(),
                    kategorie_id=self.kategorie.currentData(), contact_id=self.kontakt.currentData(),
                    zahlungsart=list_combo_text(self.zahlungsart) or "Bank",
                    privatanteil=self.privat.value() if self.art == "A" else 0,
                    notiz=self.notiz.toPlainText().strip(),
                    invoice_id=self.extra.get("invoice_id"), bank_ref=self.extra.get("bank_ref"),
                    steuerjahr=self.sj.currentData(),
                    leistungsdatum=self.ld.date().toString("yyyy-MM-dd") if self.ld_on.isChecked() else None,
                    privat=int(self.priv.isChecked()), fixkosten=int(self.fixk.isChecked()), **self._gutschrift())
        self.bid = self.db.save_booking(data, self.bid)
        self.db.set_job("bookings", self.bid, self.job.currentData())
        for aid in self.removed:
            self.db.remove_attachment(aid)
        for i in range(self.list.count()):
            kind, _, p = self.list.item(i).data(Qt.UserRole)
            if kind == "new":
                self.db.add_attachment_file(self.bid, p)
        self.accept()


def dominant_color(img):
    """Kräftigste Hauptfarbe eines Bildes (graue/weiße/transparente Pixel werden ignoriert)."""
    img = img.scaled(80, 80, Qt.KeepAspectRatio)
    buckets = {}
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() < 128 or c.hsvSaturationF() < 0.25 or c.valueF() < 0.15 or c.valueF() > 0.98 \
                    and c.hsvSaturationF() < 0.4:
                continue
            h = int(c.hsvHueF() * 24) if c.hsvHueF() >= 0 else 0
            b = buckets.setdefault(h, [0, 0, 0, 0])
            b[0] += c.red()
            b[1] += c.green()
            b[2] += c.blue()
            b[3] += 1
    if not buckets:
        return None
    r, g, b, n = max(buckets.values(), key=lambda v: v[3])
    if n < 15:
        return None
    col = QColor(r // n, g // n, b // n)
    if col.valueF() > 0.85:                      # zu hell für Text/Balken → etwas abdunkeln
        col = col.darker(125)
    return col.name().upper()


class Rollflaeche(QScrollArea):
    """Inhalt eines Fensters, der auf kleinen Bildschirmen scrollt. Knöpfe darunter bleiben so immer sichtbar."""

    def __init__(self, inhalt, mindesthoehe=240):
        super().__init__()
        self.mind = mindesthoehe
        self.setObjectName("rollflaeche")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidget(inhalt)
        self._texte = [x for x in inhalt.findChildren(QLabel) if x.wordWrap()]
        for x in self._texte:
            x.installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() in (QEvent.Resize, QEvent.Show) and o in self._texte:
            self._hoehe(o)
        if e.type() == QEvent.LayoutRequest and o is self.widget():       # nie schmaler als der Inhalt – sonst wird rechts etwas abgeschnitten
            if self.minimumWidth() != self.maximumWidth():
                self.setMinimumWidth(o.minimumSizeHint().width() + 14)
            for x in self._texte:
                self._hoehe(x)
        return super().eventFilter(o, e)

    @staticmethod
    def _hoehe(x):
        """Umbrochene Texte nur so hoch wie nötig – sonst entstehen darüber und darunter leere Streifen."""
        h = x.heightForWidth(x.width())
        if h > 0 and x.maximumHeight() != h:
            x.setMaximumHeight(h)

    def sizeHint(self):
        s = self.widget().sizeHint()
        return QSize(s.width() + 14, s.height() + 4)

    def minimumSizeHint(self):
        return QSize(self.widget().minimumSizeHint().width() + 14, self.mind)

    @staticmethod
    def anpassen(dlg):
        """Beim Öffnen so hoch wie nötig, aber nie höher als der Bildschirm."""
        if dlg.isMaximized() or not dlg.findChildren(Rollflaeche):
            return
        frei = dlg.screen().availableGeometry() if dlg.screen() else None
        dlg.layout().activate()
        h = max(dlg.height(), dlg.sizeHint().height())
        dlg.resize(max(dlg.width(), dlg.minimumSizeHint().width()), min(h, frei.height() - 60) if frei else h)


class SuggestRow(QWidget):
    """Eine Zeile mit Vorschlägen als kleine Knöpfe. Nichts wird automatisch übernommen – ein Klick genügt."""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.zeilen = [QHBoxLayout(), QHBoxLayout(), QHBoxLayout()]
        for h in self.zeilen:
            h.setSpacing(6)
            v.addLayout(h)
        self.setVisible(False)

    def set_items(self, items):
        for h in self.zeilen:
            while h.count():
                it = h.takeAt(0)
                if it.widget():
                    it.widget().hide()
                    it.widget().deleteLater()
        breit = 0
        for text, fn in items:
            b = push("idee", text, "#2563eb", 14)
            b.setObjectName("suggestChip")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            breit += len(text) + 6
            self.zeilen[min(breit // 72, 2)].addWidget(b)
        for h in self.zeilen:
            h.addStretch()
        self.setVisible(bool(items))


def job_combo(db, current=None):
    cb = QComboBox()
    cb.addItem("— kein Auftrag —", None)
    for j in db.jobs():
        cb.addItem(db.job_label(j), j["id"])
    if current:
        cb.setCurrentIndex(max(cb.findData(current), 0))
    return cb


# ------------------------------------------------------------------ E-Mail
class MailDialog(QDialog):
    """E-Mail vor dem Senden in Quittly anpassen (z. B. bei Angeboten)."""

    def __init__(self, db, d, attachment=None, reminder=False, parent=None):
        super().__init__(parent)
        from . import docops
        self.db, self.d, self.reminder = db, d, reminder
        self.kind = docops.mail_kind(d, reminder)
        self.attachment = attachment
        name = {"rechnung": "Rechnung", "angebot": "Angebot", "mahnung": "Zahlungserinnerung"}[self.kind]
        self.setWindowTitle(f"E-Mail – {name} {d['nummer'] or ''}")
        self.resize(720, 560)
        f = QFormLayout(self)
        self.to = QLineEdit(docops.customer_email(db, d))
        self.to.setPlaceholderText("E-Mail-Adresse des Kunden")
        betreff, text = docops.mail_texts(db, d, reminder)
        self.betreff = QLineEdit(betreff)
        self.text = QPlainTextEdit(text)
        f.addRow("An", self.to)
        f.addRow("Betreff", self.betreff)
        f.addRow("Text", self.text)
        att = Path(attachment) if attachment else docops.pdf_target(db, d)
        f.addRow("Anhang", QLabel(rich("clip", att.name)))
        self.save_c = QCheckBox("Diesen Text als neue Vorlage für " + {"rechnung": "Rechnungen", "angebot": "Angebote",
                                                                       "mahnung": "Zahlungserinnerungen"}[self.kind]
                                + " speichern")
        self.save_c.setToolTip("Namen, Nummer und Betrag werden dabei wieder zu Platzhaltern.")
        f.addRow("", self.save_c)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        # zwei Wege – der zuletzt benutzte ist hervorgehoben
        for weg, name, ic in (("programm", "Im Mailprogramm öffnen", "mail"), ("browser", "Im Browser rechts öffnen", "system")):
            haupt = weg == docops.mail_weg()
            b = bb.addButton(name, QDialogButtonBox.ActionRole)
            b.setIcon(icon(ic, "#ffffff" if haupt else "#374151", 16))
            b.setToolTip("Outlook, Apple Mail oder dein Standard-Mailprogramm" if weg == "programm" else
                         "Dein Webmail in Quittly – kein Mailprogramm nötig")
            if haupt:
                b.setObjectName("primary")
                b.setDefault(True)
            b.clicked.connect(lambda _=0, w=weg: self.go(w))
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def go(self, weg):
        from . import docops
        docops.set_mail_weg(weg)
        if self.save_c.isChecked():
            vals = docops.mail_values(self.db, self.d, self.reminder)
            tpl, betr = self.text.toPlainText(), self.betreff.text()
            for k in ("{anrede}", "{betrag}", "{nummer}", "{faellig}", "{datum}", "{kunde}", "{firma}", "{name}"):
                v = vals.get(k, "")
                if v:
                    tpl, betr = tpl.replace(v, k), betr.replace(v, k)
            self.db.set_setting(f"mail_text_{self.kind}", tpl)
            self.db.set_setting(f"mail_betreff_{self.kind}", betr)
        docops.send_mail(self.db, self.d, attachment=self.attachment, reminder=self.reminder,
                         to=self.to.text().strip(), betreff=self.betreff.text(), text=self.text.toPlainText(), weg=weg)
        self.accept()


def send_document_mail(db, d, parent, attachment=None, reminder=False):
    """Zentrale Stelle für „Per E-Mail senden“: je nach Einstellung erst das E-Mail-Fenster, sonst direkt."""
    from . import docops
    if docops.mail_edit_first(db, d, reminder):
        return MailDialog(db, d, attachment, reminder, parent).exec()
    if not docops.customer_email(db, d):
        QMessageBox.information(parent, "Keine E-Mail-Adresse",
                                "Beim Kunden ist keine E-Mail-Adresse hinterlegt – du kannst sie in der E-Mail "
                                "eintragen (oder beim Kontakt ergänzen).")
    docops.send_mail(db, d, attachment=attachment, reminder=reminder)
    return True


# ------------------------------------------------------------------ Kontakt
class ContactDialog(QDialog):
    """Kontakt anlegen/bearbeiten – umschaltbar zwischen Person und Organisation."""
    COMMON = [("strasse", "Straße"), ("plz", "PLZ"), ("ort", "Ort"), ("land", "Land"), ("email", "E-Mail"),
              ("telefon", "Telefon"), ("uid", "UID-Nummer"), ("kundennummer", "Kundennummer")]
    OWN = [("steuernummer", "Steuernummer"), ("gisa", "GISA-Zahl (optional)"), ("bank", "Bank"),
           ("iban", "IBAN"), ("bic", "BIC")]

    def show_map(self):
        g = self.edits
        addr = ", ".join(x for x in (g["strasse"].text().strip(),
                                     f"{g['plz'].text().strip()} {g['ort'].text().strip()}".strip(),
                                     g["land"].text().strip() if "land" in g else "") if x)
        if not addr:
            QMessageBox.information(self, "Karte", "Bitte zuerst eine Adresse eintragen.")
            return
        MapDialog(self.db, addr, self.windowTitle(), self, contact_id=self.cid).exec()

    def __init__(self, db, contact_id=None, typ="Kunde", parent=None):
        super().__init__(parent)
        from .core import RECHTSFORMEN
        self.db, self.cid = db, contact_id
        c = db.one("SELECT * FROM contacts WHERE id=?", (contact_id,)) if contact_id else None
        self.c = c
        self.typ_value = c["typ"] if c else typ
        own = self.typ_value == "Eigene"
        self.own = own
        self.setWindowTitle("Meine Firmendaten" if own else ("Kontakt bearbeiten" if c else "Neuer Kontakt"))
        self.resize(520, 620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.addWidget(DialogHeader("kontakte", "#f97316", "Meine Firmendaten" if own else
                                   (db.contact_label(c) if c else "Neuer Kontakt"),
                                   "Erscheint im Kopf und in der Fußzeile deiner Rechnungen" if own else
                                   (f"{self.typ_value}{' · ' + c['ort'] if c['ort'] else ''}" if c else
                                    "Kunde oder Lieferant")))
        art = (c["kontaktart"] if c and c["kontaktart"] else
               ("organisation" if c and c["firma"] else "person")) if not own else "organisation"
        # Umschalter Person / Organisation
        seg = QFrame()
        seg.setObjectName("segBox")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(3, 3, 3, 3)
        sl.setSpacing(2)
        self.b_person = QPushButton("Person")
        self.b_org = QPushButton("Organisation")
        for b in (self.b_person, self.b_org):
            b.setObjectName("segBtn")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            sl.addWidget(b)
        self.b_person.clicked.connect(lambda: self.set_art("person"))
        self.b_org.clicked.connect(lambda: self.set_art("organisation"))
        top = QHBoxLayout()
        if not own:
            top.addWidget(seg)
        top.addStretch()
        self.typ = QComboBox()
        self.typ.addItems(["Kunde", "Lieferant"])
        self.typ.setCurrentText(self.typ_value if not own else "Kunde")
        if not own:
            top.addWidget(QLabel("Typ"))
            top.addWidget(self.typ)
        self.akte = None
        if c and not own:                   # Kundenakte: Reiter „Übersicht“ | „Stammdaten“
            from .kundenakte import ContactOverview
            self.ctabs = QTabWidget()
            area_tabs(self.ctabs, "#f97316")
            self.akte = ContactOverview(db, contact_id, self)
            self.ctabs.addTab(self.akte, "Übersicht")
            pg = QWidget()
            self.ctabs.addTab(Rollflaeche(pg), "Stammdaten")
            lay.addWidget(self.ctabs, 1)
            outer, lay = lay, QVBoxLayout(pg)
            lay.setContentsMargins(0, 12, 0, 0)
            self.resize(860, 700)
        else:
            pg = QWidget()
            lay.addWidget(Rollflaeche(pg), 1)
            outer, lay = lay, QVBoxLayout(pg)
            lay.setContentsMargins(0, 0, 4, 0)
        lay.addLayout(top)
        f = QFormLayout()
        self.form = f
        # Person
        self.anrede = QComboBox()
        fill_list_combo(self.anrede, db, "anreden", c["anrede"] if c and c["anrede"] else "", leer=True)
        name = (c["name"] if c else "") or ""
        vor, _, nach = name.partition(" ")
        self.vorname = QLineEdit(vor)
        self.nachname = QLineEdit(nach)
        # Organisation
        self.firma = QLineEdit(c["firma"] if c else "")
        self.rechtsform = QComboBox()
        self.rechtsform.setEditable(True)
        fill_list_combo(self.rechtsform, db, "rechtsformen", c["rechtsform"] if c and c["rechtsform"] else "", leer=True)
        self.ansprech = QLineEdit(name)
        self.rows_person = [("Anrede", self.anrede), ("Vorname", self.vorname), ("Nachname", self.nachname)]
        self.rows_org = [("Firmenname" if not own else "Firmen-/Markenname", self.firma),
                         ("Rechtsform", self.rechtsform),
                         ("Ansprechperson" if not own else "Dein Name", self.ansprech)]
        for lbl, w in self.rows_person + self.rows_org:
            f.addRow(lbl, w)
        self.edits = {}
        fields = [x for x in self.COMMON if not (own and x[0] == "kundennummer")] + (self.OWN if own else [])
        for key, label in fields:
            e = QLineEdit(c[key] if c else ("Österreich" if key == "land" else ""))
            if key == "kundennummer":
                e.setPlaceholderText("wird automatisch vergeben")
                e.textChanged.connect(self.check_number)
            self.edits[key] = e
            if key == "ort" and not own:
                orow = QHBoxLayout()
                orow.setSpacing(6)
                orow.addWidget(e, 1)
                mb = push("karte", "Karte")
                mb.setToolTip("Adresse auf der Karte zeigen – mit Entfernung von deiner Startadresse")
                mb.clicked.connect(self.show_map)
                orow.addWidget(mb)
                f.addRow(label, orow)
                continue
            f.addRow(label, e)
        self.nr_hint = QLabel()
        self.nr_hint.setStyleSheet(f"color:{T.d('#b91c1c')}")
        self.nr_hint.setVisible(False)
        if "kundennummer" in self.edits:
            f.addRow("", self.nr_hint)
        self.zz = QSpinBox()
        self.zz.setRange(0, 365)
        self.zz.setSuffix(" Tage")
        self.zz.setSpecialValueText("Standard (aus der Vorlage)")
        self.zz.setValue(int(c["zahlungsziel"] or 0) if c and "zahlungsziel" in c.keys() else 0)
        if not own:
            f.addRow("Zahlungsziel", self.zz)
        self.dup_hint = QLabel()
        self.dup_hint.setWordWrap(True)
        self.dup_hint.setStyleSheet(f"color:{T.d('#b45309')}")
        self.dup_hint.setVisible(False)
        f.addRow("", self.dup_hint)
        if "plz" in self.edits and "ort" in self.edits:
            self.edits["plz"].editingFinished.connect(self.fill_ort)
        for w in (self.vorname, self.nachname, self.firma, self.ansprech):
            w.editingFinished.connect(self.check_dup)
        if "email" in self.edits:
            self.edits["email"].editingFinished.connect(self.check_dup)
        self.notiz = QPlainTextEdit(c["notiz"] if c else "")
        self.notiz.setMaximumHeight(80)
        f.addRow("Notiz", self.notiz)
        lay.addLayout(f)
        lay.addStretch()
        outer.addWidget(dialog_footer([], "Speichern", self.save, "Abbrechen", self.reject))
        self.set_art(art)

    def set_art(self, art):
        self.art = art
        self.b_person.setChecked(art == "person")
        self.b_org.setChecked(art == "organisation")
        for lbl, w in self.rows_person:
            self.form.setRowVisible(w, art == "person")
        for lbl, w in self.rows_org:
            self.form.setRowVisible(w, art == "organisation")
        if art == "person" and not (self.vorname.text() or self.nachname.text()) and self.ansprech.text():
            v, _, n = self.ansprech.text().partition(" ")
            self.vorname.setText(v)
            self.nachname.setText(n)
        if art == "organisation" and not self.ansprech.text():
            self.ansprech.setText(f"{self.vorname.text()} {self.nachname.text()}".strip())

    def fill_ort(self):
        if self.edits["ort"].text().strip():
            return
        o = self.db.plz_ort(self.edits["plz"].text())
        if o:
            self.edits["ort"].setText(o)

    def check_dup(self):
        if self.own:
            return
        name = (f"{self.vorname.text().strip()} {self.nachname.text().strip()}".strip() if self.art == "person"
                else self.ansprech.text().strip())
        firma = self.firma.text().strip() if self.art == "organisation" else ""
        sim = self.db.similar_contacts(name, firma, self.edits.get("email").text() if "email" in self.edits else "",
                                       exclude=self.cid)
        self.dup_hint.setText(rich("warnung", "Gibt es schon: " + ", ".join(f"„{self.db.contact_label(x)}“ ({x['typ']})"
                                                            for x in sim[:3])
                               + " – vielleicht doppelt?", "#b45309") if sim else "")
        self.dup_hint.setVisible(bool(sim))

    def check_number(self, *_):
        t = self.db.customer_number_taken(self.edits["kundennummer"].text(), self.cid)
        self.nr_hint.setText(rich("warnung", f"Diese Kundennummer hat schon „{self.db.contact_label(t)}“.", "#b91c1c") if t else "")
        self.nr_hint.setVisible(bool(t))
        return not t

    def save(self):
        data = {k: e.text().strip() for k, e in self.edits.items()}
        if self.art == "person":
            data["firma"] = ""
            data["name"] = f"{self.vorname.text().strip()} {self.nachname.text().strip()}".strip()
            data["rechtsform"] = ""
            data["anrede"] = list_combo_text(self.anrede)
        else:
            data["firma"] = self.firma.text().strip()
            data["name"] = self.ansprech.text().strip()
            data["rechtsform"] = list_combo_text(self.rechtsform)
            data["anrede"] = ""
        data["kontaktart"] = self.art
        if not (data.get("firma") or data.get("name")):
            QMessageBox.warning(self, "Name fehlt", "Bitte einen Namen eingeben.")
            return
        if "kundennummer" in self.edits and not self.check_number():
            QMessageBox.warning(self, "Kundennummer vergeben",
                                "Diese Kundennummer ist schon vergeben. Bitte eine andere wählen oder das Feld leer "
                                "lassen – dann vergibt Quittly die nächste freie Nummer.")
            return
        data["typ"] = "Eigene" if self.own else self.typ.currentText()
        if data["typ"] == "Lieferant" and not data.get("kundennummer"):
            data["kundennummer"] = self.db.next_customer_number("Lieferant")
        data["notiz"] = self.notiz.toPlainText().strip()
        if not self.own:
            data["zahlungsziel"] = self.zz.value() or None
        if self.cid:
            old = self.db.one("SELECT * FROM contacts WHERE id=?", (self.cid,))
            for k in old.keys():
                data.setdefault(k, old[k] or "")
        self.cid = self.db.save_contact(data, self.cid)
        self.accept()


# ------------------------------------------------------------------ Rechnung / Angebot
class DocumentDialog(QDialog):
    COLS = ["Beschreibung", "Details (2. Zeile)", "Menge", "Preisart", "Preis €", "Gesamt"]

    def __init__(self, db, typ, doc_id=None, parent=None, preview_cb=None, on_action=None, job_id=None, preset=None,
                 force_edit=False):
        super().__init__(parent)
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QSplitter, QToolButton, QMenu
        self.db, self.typ, self.did, self.on_action = db, typ, doc_id, on_action
        d = db.one("SELECT * FROM documents WHERE id=?", (doc_id,)) if doc_id else None
        self.doc_row = d
        # Angebote bleiben immer bearbeitbar; fertige Rechnungen nur über „Trotzdem bearbeiten“
        final = bool(d and d["status"] != "Entwurf" and d["nummer"])
        # (die gibt es nur noch bei importierten Rechnungen – in Quittly geschriebene bleiben gesperrt)
        imported = bool(d and d["importiert"])
        self.readonly = bool(final and typ == "Rechnung" and not (force_edit and imported) and d["status"] != "Storniert"
                             or (final and d["status"] == "Storniert"))
        self.final_edit = bool(final and not self.readonly)
        re_ = typ == "Rechnung"
        self.draft = not (d and d["nummer"])
        title = ("Rechnung" if re_ else "Angebot") + (f" {d['nummer']}" if not self.draft else " (Entwurf)")
        self.setWindowTitle(title + (" – festgeschrieben, nur ansehen" if self.readonly else
                                     " – bearbeiten" if self.final_edit else ""))
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.resize(1500, 900)
        self._preview_files = []
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.update_preview)

        form = QWidget()
        fl = QVBoxLayout(form)
        fl.setContentsMargins(0, 0, 6, 0)
        tr = QHBoxLayout()
        tr.addWidget(QLabel("Vorlage"))
        self.vorlage = QComboBox()
        for t in db.templates(typ):
            self.vorlage.addItem(t["name"] + ("  (Standard)" if t["standard"] else ""), t["id"])
        if d and d["vorlage_id"]:
            i = self.vorlage.findData(d["vorlage_id"])
            if i >= 0:
                self.vorlage.setCurrentIndex(i)
        self.vorlage.currentIndexChanged.connect(self.apply_template)
        tr.addWidget(self.vorlage, 1)
        tr.addStretch(2)
        fl.addLayout(tr)
        top = QGridLayout()
        self.kunde = QComboBox()
        fill_combo(self.kunde, db.contacts("Kunde"), db.contact_label, d["contact_id"] if d else None,
                   empty="— Kunde wählen —")
        self.kunde.currentIndexChanged.connect(self.on_customer)
        btn_new = QPushButton("+ Neuer Kunde")
        btn_new.clicked.connect(self.new_customer)
        self.empf = QPlainTextEdit(d["empfaenger"] if d else "")
        self.empf.setPlaceholderText("Empfängeradresse")
        self.empf.setMaximumHeight(100)
        self.kdnr = QLineEdit(d["kundennummer"] if d else "")
        today = datetime.now().date().isoformat()
        self.datum = date_edit(d["datum"] if d and d["datum"] else today)
        self.liefer = date_edit(d["lieferdatum"] if d and d["lieferdatum"] else today)
        tpl = db.template(self.vorlage.currentData(), typ)
        self.tage = db.template_days(tpl)
        self.faellig = date_edit(d["faellig"] if d and d["faellig"]
                                 else (datetime.now().date() + timedelta(days=self.tage)).isoformat())
        self.datum.dateChanged.connect(lambda q: self.faellig.setDate(q.addDays(self.tage)))
        self.faellig_on = QCheckBox()
        self.faellig_on.setToolTip("Ausgeschaltet: kein Fälligkeitsdatum, auf der Rechnung steht „sofort fällig“.\n"
                                   "Die Rechnung wird dann nicht von selbst „Überfällig“.")
        self.faellig_on.setChecked(bool(d["faellig"]) if d else not db.no_due(tpl))
        self.faellig_lbl = QLabel("sofort fällig")
        self.faellig_lbl.setObjectName("hint")
        self.nr_btn = QPushButton()
        self.nr_btn.setObjectName("nrLink")
        self.nr_btn.setCursor(Qt.PointingHandCursor)
        self.nr_btn.setStyleSheet("QPushButton#nrLink { border:none; background:transparent; text-align:left; "
                                  "padding:2px 0; font-weight:700; }")
        self.nr_btn.clicked.connect(self.edit_number_format)
        self.betreff = QLineEdit(d["betreff"] if d else "")
        self.betreff.setPlaceholderText("optional, erscheint nach der Nummer im Titel")
        self.anrede = QLineEdit(d["anrede"] if d else tpl.get("anrede", ""))
        top.addWidget(QLabel("Kunde"), 0, 0)
        kr = QHBoxLayout()
        kr.addWidget(self.kunde, 1)
        kr.addWidget(btn_new)
        top.addLayout(kr, 0, 1)
        top.addWidget(QLabel("Empfänger"), 1, 0, Qt.AlignTop)
        top.addWidget(self.empf, 1, 1, 3, 1, Qt.AlignTop)
        g2 = QFormLayout()
        name_nr = "Rechnungsnummer" if re_ else "Angebotsnummer"
        if self.draft:
            nv = QVBoxLayout()
            nv.setSpacing(0)
            nv.addWidget(self.nr_btn)
            nh = QLabel("voraussichtlich – fix beim Fertigstellen")
            nh.setObjectName("hint")
            nv.addWidget(nh)
            g2.addRow(name_nr, nv)
        else:
            nl = QLabel(f"<b>{d['nummer']}</b>")
            nl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            g2.addRow(name_nr, nl)
        g2.addRow("Kundennummer", self.kdnr)
        g2.addRow("Rechnungsdatum" if re_ else "Angebotsdatum", self.datum)
        if re_:
            g2.addRow("Lieferdatum", self.liefer)
        if re_:
            fr = QHBoxLayout()
            fr.setSpacing(6)
            fr.addWidget(self.faellig_on)
            fr.addWidget(self.faellig, 1)
            fr.addWidget(self.faellig_lbl, 1)
            g2.addRow("Fällig am", fr)
        else:
            g2.addRow("Gültig bis", self.faellig)
        top.addLayout(g2, 0, 2, 4, 1)
        top.setColumnStretch(1, 1)
        fl.addLayout(top)

        f2 = QFormLayout()
        f2.addRow("Betreff", self.betreff)
        jr = QHBoxLayout()
        self.job_cb = QComboBox()
        self.job_cb.addItem("— kein Auftrag —", None)
        for j in db.jobs():
            self.job_cb.addItem(db.job_label(j), j["id"])
        cur_job = (d["job_id"] if d else None) or job_id
        if cur_job:
            self.job_cb.setCurrentIndex(max(self.job_cb.findData(cur_job), 0))
        self.job_cb.currentIndexChanged.connect(self.job_changed)
        jr.addWidget(self.job_cb, 1)
        self.btn_folders = QToolButton()
        self.btn_folders.setPopupMode(QToolButton.InstantPopup)
        self.btn_folders.setIcon(icon("ordner", "#0f766e", 16))
        self.btn_folders.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.folder_menu = QMenu(self)
        self.folder_menu.aboutToShow.connect(self.fill_folder_menu)
        self.btn_folders.setMenu(self.folder_menu)
        jr.addWidget(self.btn_folders)
        f2.addRow("Auftrag", jr)
        self.doc_sugg = SuggestRow()
        f2.addRow("", self.doc_sugg)
        self.job_cb.currentIndexChanged.connect(self.doc_suggestions)
        f2.addRow("Anrede", self.anrede)
        self.einl = QPlainTextEdit(d["einleitung"] if d else tpl.get("einleitung", ""))
        self.einl.setMaximumHeight(55)
        f2.addRow("Einleitung", self.einl)
        fl.addLayout(f2)

        fl.addWidget(QLabel("<b>Positionen</b>"))
        self.sum_label = QLabel()
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        for i, w in ((2, 65), (3, 132), (4, 95), (5, 100)):
            self.table.setColumnWidth(i, w)
        self.table.itemChanged.connect(self.recalc)
        items = db.document_items(doc_id) if d else []
        for it in items:
            self.add_row(it["beschreibung"], it["details"], it["menge"], it["einheit"], it["preis"], rabatt=it["rabatt"])
        if not items:
            self.add_row("", "", 1, "Pauschal", 0)
        # Positionen per Ziehen umsortieren
        if not self.readonly:
            self.table.setDragEnabled(True)
            self.table.setAcceptDrops(True)
            self.table.viewport().setAcceptDrops(True)
            self.table.setDragDropMode(QAbstractItemView.DragDrop)
            self.table.setDropIndicatorShown(True)
            self.table.viewport().installEventFilter(self)
            self.table.setToolTip("Positionen lassen sich mit der Maus an eine andere Stelle ziehen")
        fl.addWidget(self.table, 1)
        pr = QHBoxLayout()
        self.btn_add = QPushButton("+ Position")
        self.btn_add.clicked.connect(lambda: self.add_row("", "", 1, "Pauschal", 0, at=self._vor_rabatt()))
        self.btn_prod = QToolButton()
        self.btn_prod.setText("+ Aus Produkten ▾")
        self.btn_prod.setPopupMode(QToolButton.InstantPopup)
        self.prod_menu = QMenu(self)
        self.prod_menu.aboutToShow.connect(self.fill_products)
        self.btn_prod.setMenu(self.prod_menu)
        self.btn_trip = QPushButton("+ Aus Fahrtenbuch")
        self.btn_trip.setToolTip("Fahrten als Position übernehmen (km × km-Satz für Kunden, Kalkulation & Produkte → "
                                 "Grunddaten)")
        self.btn_trip.clicked.connect(self.add_trips)
        self._pending_trips = []
        self.btn_rab = QPushButton("Rabatt …")
        self.btn_rab.setToolTip("Rabatt in % oder € als eigene Zeile – der Kunde sieht ihn auf der Rechnung")
        self.btn_rab.clicked.connect(lambda *_: self.rabatt())
        self.btn_del = QPushButton("− Entfernen")
        self.btn_del.clicked.connect(self.del_row)
        self.btn_up = QPushButton("↑")
        self.btn_up.clicked.connect(lambda: self.move_row(-1))
        self.btn_down = QPushButton("↓")
        self.btn_down.clicked.connect(lambda: self.move_row(1))
        self.sum_label.setStyleSheet("font-size:15px; font-weight:bold")
        for w in (self.btn_add, self.btn_prod, self.btn_trip, self.btn_rab, self.btn_del, self.btn_up, self.btn_down):
            pr.addWidget(w)
        pr.addStretch()
        pr.addWidget(QLabel("Gesamtbetrag:"))
        pr.addWidget(self.sum_label)
        fl.addLayout(pr)

        self.schluss = QPlainTextEdit(d["schluss"] if d else tpl.get("schluss", ""))
        self.schluss.setMaximumHeight(50)
        self.schluss.setPlaceholderText("optionaler Schlusstext ({gueltig} = Gültig-bis-Datum)")
        fl.addWidget(QLabel("Schlusstext"))
        fl.addWidget(self.schluss)
        if re_:
            zr = QHBoxLayout()
            zr.addWidget(QLabel("Zahlungstext"))
            self.zahl_reset = QToolButton()
            self.zahl_reset.setText("wieder aus der Vorlage")
            self.zahl_reset.setObjectName("linkBtn")
            self.zahl_reset.setStyleSheet("QToolButton { border:none; background:transparent; color:#6b7280; }")
            self.zahl_reset.setCursor(Qt.PointingHandCursor)
            self.zahl_reset.clicked.connect(lambda: self.set_payment_text(None))
            zr.addWidget(self.zahl_reset)
            zr.addStretch()
            fl.addLayout(zr)
            self.zahltext = QPlainTextEdit()
            self.zahltext.setMaximumHeight(78)
            self.zahltext.setToolTip("Gilt nur für diese Rechnung. Den Standardtext änderst du unter Angebote & "
                                     "Rechnungen → Vorlagen.")
            fl.addWidget(self.zahltext)
            self._zahl_eigen = d["zahlungstext"] if d else None
            note = QLabel("Kleinunternehmer-Hinweis und Grußformel kommen aus der gewählten Vorlage.")
            note.setStyleSheet("color:#8b93a1")
            fl.addWidget(note)

        # Vorschau rechts
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
        prev = QWidget()
        pl = QVBoxLayout(prev)
        pl.setContentsMargins(6, 0, 0, 0)
        self.prev_label = QLabel("<b>Vorschau</b>")
        self.pdfdoc = QPdfDocument(self)
        self.pdfview = QPdfView()
        self.pdfview.setDocument(self.pdfdoc)
        self.pdfview.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # sonst blendet Qt den Balken endlos ein und aus
        self.pdfview.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdfview.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.pdfview.setStyleSheet("background:#8a8a8a")
        from .preview import PdfZoom
        self._zoom = PdfZoom(self.pdfview, "rechnung", host=prev)
        ph = QHBoxLayout()
        ph.addWidget(self.prev_label)
        ph.addWidget(self._zoom.bar, 1)
        pl.addLayout(ph)
        pl.addWidget(self.pdfview, 1)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(Rollflaeche(form, 360))
        split.addWidget(prev)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([880, 620])

        # Hinweis oben: Entwurf (änderbar) oder festgeschrieben
        name = "Rechnung" if re_ else "Angebot"
        banner = QLabel()
        banner.setWordWrap(True)
        if self.readonly:
            banner.setObjectName("bannerLocked")
            banner.setText(img("schloss", "#1e40af") + f"&nbsp; <b>Festgeschrieben</b> ({d['nummer']}) – nur ansehen. Fehler drin? In der "
                           f"Liste Rechtsklick → „Korrigieren“ (Storno + neue {name})."
                           + (" Importierte Rechnungen kannst du unten auch direkt berichtigen." if imported and re_ else ""))
        elif self.final_edit and re_:
            banner.setObjectName("bannerLocked")
            banner.setText(img("warnung", "#b45309") + f"&nbsp; Du bearbeitest die <b>schon fertige Rechnung {d['nummer']}</b>. Beim Speichern wird das "
                           "PDF neu erstellt – die bisherige Fassung bleibt als „…_v1.pdf“ im Rechnungsordner. "
                           "Rechtlich sauberer ist bei verschickten Rechnungen „Korrigieren“.")
        elif self.final_edit:
            banner.setObjectName("bannerDraft")
            banner.setText(img("stift", "#92400e") + f"&nbsp; Angebot <b>{d['nummer']}</b> – jederzeit änderbar. Beim Speichern wird das PDF neu "
                           "erstellt, die bisherige Fassung bleibt als „…_v1.pdf“ erhalten.")
        else:
            banner.setObjectName("bannerDraft")
            banner.setText(img("stift", "#92400e") + f"&nbsp; <b>Entwurf</b> – jederzeit änderbar. Erst „Fertigstellen“ vergibt die "
                           f"{name}snummer fix" + (" und sperrt die Rechnung." if re_ else "."))
        fl.insertWidget(0, banner)

        bb = QHBoxLayout()
        if self.readonly or self.final_edit:
            self.btn_open = QPushButton("PDF öffnen")
            self.btn_open.setToolTip("Im PDF-Programm öffnen – dort kannst du auch drucken")
            self.btn_open.clicked.connect(lambda *_: self.pdf_oeffnen())
            bb.addWidget(self.btn_open)
            self.btn_export = QPushButton("PDF exportieren …")
            self.btn_export.clicked.connect(lambda: self.action("export"))
            self.btn_mail = push("mail", "Per E-Mail senden …")
            self.btn_mail.clicked.connect(lambda: self.action("mail"))
            bb.addWidget(self.btn_export)
            bb.addWidget(self.btn_mail)
        if self.readonly and re_ and d["status"] != "Storniert" and imported:
            ub = push("stift", "Import berichtigen …")
            ub.setToolTip("Beim Import falsch erkannte Angaben ändern (alte PDF-Fassung wird aufgehoben)")
            ub.clicked.connect(self.unlock)
            bb.addWidget(ub)
        bb.addStretch()
        cl = QPushButton("Schließen" if self.readonly else "Abbrechen")
        cl.clicked.connect(self.reject)
        bb.addWidget(cl)
        if self.final_edit:
            sv = QPushButton("Speichern")
            sv.setObjectName("primary")
            sv.clicked.connect(lambda *_: self.save())
            bb.addWidget(sv)
        elif not self.readonly:
            sv = QPushButton("Als Entwurf speichern")
            sv.setToolTip("Speichert ohne Nummer – du kannst später weiter daran arbeiten.")
            sv.clicked.connect(lambda *_: self.save())
            bb.addWidget(sv)
            fin = QToolButton()
            fin.setObjectName("primaryTool")
            fin.setText("Fertigstellen && senden  ▾")
            fin.setPopupMode(QToolButton.InstantPopup)
            fin.setCursor(Qt.PointingHandCursor)
            fm = QMenu(fin)
            fm.addAction(icon("mail", "#6b7280", 16), "Fertigstellen und per E-Mail senden …", lambda: self.action("mail"))
            fm.addAction(icon("export", "#6b7280", 16), "Fertigstellen und PDF speichern …", lambda: self.action("export"))
            fm.addSeparator()
            fm.addAction(icon("haken", "#6b7280", 16), f"Nur fertigstellen (Status „{'Offen' if re_ else 'Gesendet'}“)",
                         lambda: self.action("final"))
            fin.setMenu(fm)
            bb.addWidget(fin)

        self.update_folder_btn()
        if preset:
            self.apply_preset(preset)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        kname = ""
        if d and d["contact_id"]:
            c = db.one("SELECT * FROM contacts WHERE id=?", (d["contact_id"],))
            kname = db.contact_label(c) if c else ""
        sub = " · ".join(x for x in (kname, iso_to_de(d["datum"]) if d else "") if x) or \
            f"{'Neues' if name == 'Angebot' else 'Neue'} {name} – Kunde wählen und Positionen eintragen"
        self.head = DialogHeader("rechnung", "#E74011", title, sub)
        if d:
            st = db.effective_status(d)
            bgs = {"Entwurf": ("#f3f4f6", "#4b5563"), "Bezahlt": ("#d1fae5", "#047857"), "Offen": ("#fef3c7", "#92400e"),
                   "Überfällig": ("#fee2e2", "#b91c1c"), "Angenommen": ("#d1fae5", "#047857")}
            bg, fg = bgs.get(st, ("#e0e7ff", "#3730a3"))
            self.head.set_badge(st, bg, fg)
        else:
            self.head.set_badge("Entwurf", "#f3f4f6", "#4b5563")
        lay.addWidget(self.head)
        lay.addWidget(split, 1)
        foot = QFrame()
        foot.setObjectName("dlgFoot")
        foot.setLayout(bb)
        bb.setContentsMargins(0, 12, 0, 0)
        lay.addWidget(foot)
        self.recalc()
        if self.readonly:
            for w in (self.kunde, self.empf, self.kdnr, self.datum, self.liefer, self.faellig, self.faellig_on, self.betreff,
                      self.anrede, self.einl, self.schluss, self.btn_add, self.btn_prod, self.btn_rab, self.btn_del, self.btn_up,
                      self.btn_down, btn_new, self.vorlage):
                w.setEnabled(False)
            self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            for r in range(self.table.rowCount()):
                self.table.cellWidget(r, 3).setEnabled(False)
        else:
            for w in (self.empf, self.einl, self.schluss):
                w.textChanged.connect(self.timer.start)
            for w in (self.kdnr, self.betreff, self.anrede):
                w.textChanged.connect(self.timer.start)
            for w in (self.datum, self.liefer, self.faellig):
                w.dateChanged.connect(self.timer.start)
        self.head_title = title
        self.faellig_on.toggled.connect(self.due_changed)
        for w in (self.datum, self.faellig):
            w.dateChanged.connect(lambda *_: self.payment_changed())
        self.datum.dateChanged.connect(lambda *_: self.show_number())
        if re_:
            self.set_payment_text(self._zahl_eigen)
            self.zahltext.textChanged.connect(self.payment_edited)
            if self.readonly:
                self.zahltext.setEnabled(False)
                self.zahl_reset.setVisible(False)
        self.due_changed()
        self.show_number()
        self.update_preview()

    # -- Nummer (voraussichtlich) und Fälligkeit
    def expected_number(self):
        return self.db.next_number(self.typ, self.datum.date().year())

    def show_number(self):
        if not self.draft:
            return
        nr = self.expected_number()
        self.nr_btn.setText(nr)
        self.nr_btn.setToolTip("Diese Nummer bekommt das Dokument, wenn du es jetzt fertigstellst.\n"
                               "Klick: Nummernformat einstellen")
        name = "Rechnung" if self.typ == "Rechnung" else "Angebot"
        self.head.title.setText(f"{name} {nr} <span style='font-weight:400; color:#9ca3af'>(voraussichtlich)</span>")
        self.setWindowTitle(f"{name} {nr} (Entwurf)")

    def edit_number_format(self):
        from .nummernformat import NumberFormatDialog
        if NumberFormatDialog(self.db, self.typ, self).exec():
            self.show_number()
            self.update_preview()

    def due_iso(self):
        if self.typ == "Rechnung" and not self.faellig_on.isChecked():
            return None
        return self.faellig.date().toString("yyyy-MM-dd")

    def due_changed(self, *_):
        on = self.typ != "Rechnung" or self.faellig_on.isChecked()
        self.faellig.setVisible(on)
        self.faellig_lbl.setVisible(not on)
        self.payment_changed()
        if not self.readonly:
            self.timer.start()

    def payment_changed(self):
        """Zahlungstext aus der Vorlage nachziehen – außer er wurde für diese Rechnung selbst geschrieben."""
        if self.typ == "Rechnung" and self._zahl_eigen is None:
            self.set_payment_text(None)

    def set_payment_text(self, eigen):
        from .pdf_rechnung import payment_text
        self._zahl_eigen = eigen
        text = eigen if eigen is not None else payment_text(
            self.db.template(self.vorlage.currentData(), self.typ), self.datum.date().toString("yyyy-MM-dd"),
            self.due_iso())
        if self.zahltext.toPlainText() != text:
            self.zahltext.blockSignals(True)
            self.zahltext.setPlainText(text)
            self.zahltext.blockSignals(False)
        self.zahl_reset.setVisible(eigen is not None and not self.readonly)
        if not self.readonly:
            self.timer.start()

    def payment_edited(self):
        self._zahl_eigen = self.zahltext.toPlainText().strip()
        self.zahl_reset.setVisible(True)
        self.timer.start()

    # -- Kunde
    def on_customer(self):
        cid = self.kunde.currentData()
        if not cid:
            return
        c = self.db.one("SELECT * FROM contacts WHERE id=?", (cid,))
        block = self.db.address_block(c)
        if c["land"] == "Österreich":
            block += "\nÖsterreich"
        self.empf.setPlainText(block)
        self.kdnr.setText(c["kundennummer"] or "")
        days = self.db.payment_days(cid)
        if days and not self.readonly:
            self.tage = int(days)
            self.faellig_on.setChecked(True)
            self.faellig.setDate(self.datum.date().addDays(self.tage))
        self.doc_suggestions()

    def doc_suggestions(self, *_):
        """Vorschläge: passenden Auftrag wählen, Positionen aus dem Auftrag übernehmen."""
        if self.readonly or not hasattr(self, "doc_sugg"):
            return
        db = self.db
        items = []
        jid = self.job_cb.currentData()
        cid = self.kunde.currentData()
        if not jid and cid:
            for j in db.q("SELECT id, titel FROM jobs WHERE contact_id=? ORDER BY COALESCE(datum, erstellt) DESC "
                          "LIMIT 2", (cid,)):
                items.append((f"Auftrag: {j['titel'] or 'ohne Titel'}",
                              lambda _=False, i=j["id"]: self.job_cb.setCurrentIndex(self.job_cb.findData(i))))
        if jid and self.typ == "Rechnung":
            empty = self.table.rowCount() == 0 or all(not (self.table.item(r, 0) and self.table.item(r, 0).text())
                                                      for r in range(self.table.rowCount()))
            items.append(("Positionen aus dem Auftrag übernehmen" if empty else "Positionen aus dem Auftrag ergänzen",
                          lambda _=False: self.fill_from_job(jid)))
        self.doc_sugg.set_items(items)

    def fill_from_job(self, jid):
        from .jobs import _anzahlung_items, _dedupe, _offer_items
        _o, items = _offer_items(self.db, jid)
        items += self.db.job_prefill_items(jid)
        items, skipped = _dedupe(self.db, jid, items)
        items += _anzahlung_items(self.db, jid, exclude_doc=self.did)
        have = {(self.table.item(r, 0).text() if self.table.item(r, 0) else "").strip().lower()
                for r in range(self.table.rowCount())}
        items = [i for i in items if i["beschreibung"].strip().lower() not in have]
        if self.table.rowCount() == 1 and not (self.table.item(0, 0) and self.table.item(0, 0).text()):
            self.table.setRowCount(0)
        for it in items:
            self.add_row(it["beschreibung"], it.get("details", ""), it["menge"], it["einheit"], it["preis"], rabatt=it.get("rabatt"))
            if it.get("_trip"):
                self._pending_trips.append(it["_trip"])
        self.recalc()
        if not self.kunde.currentData():
            j = self.db.job(jid)
            if j and j["contact_id"]:
                self.kunde.setCurrentIndex(max(self.kunde.findData(j["contact_id"]), 0))
        msg = f"{len(items)} Position(en) übernommen." if items else "Nichts Neues zum Übernehmen."
        if skipped:
            msg += "\nSchon auf einer anderen Rechnung: " + ", ".join(skipped)
        self.doc_sugg.set_items([])
        QMessageBox.information(self, "Aus dem Auftrag", msg)

    def new_customer(self):
        dlg = ContactDialog(self.db, typ="Kunde", parent=self)
        if dlg.exec():
            fill_combo(self.kunde, self.db.contacts("Kunde"), self.db.contact_label, dlg.cid, empty="— Kunde wählen —")
            self.on_customer()

    # -- Positionen
    RABATT = Qt.UserRole + 21               # Zeile ist ein Rabatt in % auf alles darüber

    def _vor_rabatt(self):
        """Neue Positionen kommen vor eine Rabatt-Zeile am Ende."""
        n = self.table.rowCount()
        while n and self.table.item(n - 1, 0) and self.table.item(n - 1, 0).data(self.RABATT):
            n -= 1
        return n

    def rabatt(self):
        dlg = RabattDialog(self)
        if dlg.exec():
            text, p, betrag = dlg.werte()
            self.add_row(text, "", 1, "Pauschal", -betrag, rabatt=p)

    def add_row(self, beschr, details, menge, einheit, preis, at=None, rabatt=None):
        self.table.blockSignals(True)
        r = self.table.rowCount() if at is None else at
        self.table.insertRow(r)
        # beim Verschieben kommen Menge und Preis als Text aus der Tabelle – unverändert übernehmen
        vals = [beschr, details, menge if isinstance(menge, str) else eur(menge, False), None,
                preis if isinstance(preis, str) else eur(preis, False), ""]
        for c, v in enumerate(vals):
            if c == 3:
                cb = QComboBox()
                fill_list_combo(cb, self.db, "einheiten", einheit or "Pauschal")
                cb.setToolTip("Preisart: Pauschal = Festpreis, sonst Preis pro Einheit × Menge")
                cb.currentTextChanged.connect(self.recalc)
                self.table.setCellWidget(r, 3, cb)
                continue
            it = SortItem(str(v))
            if c in (2, 4, 5):
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if c == 5:
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, c, it)
        if rabatt:
            self.table.item(r, 0).setData(self.RABATT, float(rabatt))
        self.table.blockSignals(False)
        self.recalc()

    def fill_products(self):
        self.prod_menu.clear()
        prods = self.db.products()
        if not prods:
            a = self.prod_menu.addAction("Noch keine Produkte – im Reiter „Produkte“ anlegen")
            a.setEnabled(False)
        for p in prods:
            a = self.prod_menu.addAction(f"{amp(p['name'])}  –  " + (grund_text(p["grund"], p["inkl"], p["preis"], p["einheit"])
                                                                if p["grund"] else f"{eur(p['preis'])} ({p['einheit']})"))
            a.triggered.connect(lambda _=False, p=p: self.add_product(p))

    def add_product(self, p):
        pos = [dict(beschreibung=p["name"], details=p["details"], menge=1, einheit=p["einheit"], preis=p["preis"])]
        if p["grund"]:
            m, ok = QInputDialog.getDouble(self, p["name"], f"Wie viele {p['einheit']} insgesamt?\n"
                                           f"({grund_text(p['grund'], p['inkl'], p['preis'], p['einheit'])})", p["inkl"] or 1, 0.01, 100000, 2)
            if not ok:
                return
            pos = grund_positionen(p["name"], p["details"], m, p["einheit"], p["preis"], p["grund"], p["inkl"])
        # leere Startzeile ersetzen
        if self.table.rowCount() == 1 and not self.table.item(0, 0).text().strip():
            self.table.removeRow(0)
        for x in pos:
            self.add_row(x["beschreibung"], x["details"], x["menge"], x["einheit"], x["preis"], at=self._vor_rabatt())

    def del_row(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            self.recalc()

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if hasattr(self, "table") and obj is self.table.viewport() and ev.type() in (
                QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            if ev.source() is not self.table:
                return False
            if ev.type() != QEvent.Drop:
                ev.setDropAction(Qt.MoveAction)
                ev.accept()
                return True
            src = self.table.currentRow()
            idx = self.table.indexAt(ev.position().toPoint())
            dst = idx.row() if idx.isValid() else self.table.rowCount() - 1
            if idx.isValid():
                rect = self.table.visualRect(idx)
                if ev.position().y() > rect.center().y() and dst < src:
                    dst += 1
                elif ev.position().y() < rect.center().y() and dst > src:
                    dst -= 1
            ev.setDropAction(Qt.IgnoreAction)
            ev.accept()
            if src >= 0 and dst != src and 0 <= dst < self.table.rowCount():
                it = self.items_raw()[src]
                self.table.removeRow(src)
                self.add_row(it["beschreibung"], it["details"], it["menge_txt"], it["einheit"], it["preis_txt"],
                             at=dst, rabatt=it["rabatt"])
                self.table.selectRow(dst)
                self.recalc()
            return True
        return super().eventFilter(obj, ev)

    def pdf_oeffnen(self):
        from . import docops
        d = self.db.one("SELECT * FROM documents WHERE id=?", (self.did,))
        if d:
            open_file(docops.pdf_file(self.db, d))

    def move_row(self, delta):
        r = self.table.currentRow()
        t = r + delta
        if r < 0 or t < 0 or t >= self.table.rowCount():
            return
        it = self.items_raw()[r]
        self.table.removeRow(r)
        self.add_row(it["beschreibung"], it["details"], it["menge_txt"], it["einheit"], it["preis_txt"], at=t, rabatt=it["rabatt"])
        self.table.selectRow(t)

    def items_raw(self):
        out = []
        for r in range(self.table.rowCount()):
            get = lambda c: (self.table.item(r, c).text() if self.table.item(r, c) else "").strip()
            cb = self.table.cellWidget(r, 3)
            out.append(dict(beschreibung=get(0), details=get(1), menge_txt=get(2) or "0", preis_txt=get(4) or "0",
                            einheit=list_combo_text(cb) if cb else "",
                            rabatt=self.table.item(r, 0).data(self.RABATT) if self.table.item(r, 0) else None))
        return out

    def items(self):
        out = []
        for i, raw in enumerate(self.items_raw()):
            try:
                menge = parse_amount(raw["menge_txt"])
                preis = parse_amount(raw["preis_txt"])
            except ValueError:
                raise ValueError(f"Position {i + 1}: Menge oder Preis ist keine gültige Zahl.")
            if not raw["beschreibung"] and preis == 0:
                continue
            out.append(dict(beschreibung=raw["beschreibung"], details=raw["details"], menge=menge,
                            einheit=raw["einheit"], preis=preis, rabatt=raw["rabatt"]))
        return out

    def recalc(self, *_):
        total = 0.0
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            try:
                m = parse_amount(self.table.item(r, 2).text() or "0")
                p = parse_amount(self.table.item(r, 4).text() or "0")
                pct = self.table.item(r, 0).data(self.RABATT)
                if pct and not self.readonly:                 # Rabatt rechnet mit, wenn sich etwas darüber ändert
                    m, p = 1, -zeile(total, pct / 100)
                    self.table.item(r, 2).setText(eur(1, False))
                    self.table.item(r, 4).setText(eur(p, False))
                self.table.item(r, 5).setText(eur(zeile(m, p)))
                total += zeile(m, p)
            except (ValueError, AttributeError):
                if self.table.item(r, 5):
                    self.table.item(r, 5).setText("?")
        self.table.blockSignals(False)
        self.sum_label.setText(eur(total))
        if hasattr(self, "timer") and not self.readonly:
            self.timer.start()

    # -- Daten
    def data(self):
        return dict(typ=self.typ, datum=self.datum.date().toString("yyyy-MM-dd"),
                    faellig=self.due_iso(), contact_id=self.kunde.currentData(),
                    zahlungstext=self._zahl_eigen if self.typ == "Rechnung" else None,
                    empfaenger=self.empf.toPlainText().strip(), betreff=self.betreff.text().strip(),
                    einleitung=self.einl.toPlainText().strip(), schluss=self.schluss.toPlainText().strip(),
                    lieferdatum=self.liefer.date().toString("yyyy-MM-dd") if self.typ == "Rechnung" else None,
                    anrede=self.anrede.text().strip(), kundennummer=self.kdnr.text().strip(),
                    vorlage_id=self.vorlage.currentData())

    def apply_template(self):
        tpl = self.db.template(self.vorlage.currentData(), self.typ)
        self.tage = self.db.payment_days(self.kunde.currentData()) or self.db.template_days(tpl)
        self.faellig_on.setChecked(not self.db.no_due(tpl) or bool(self.db.payment_days(self.kunde.currentData())))
        self.anrede.setText(tpl.get("anrede", ""))
        self.einl.setPlainText(tpl.get("einleitung", ""))
        self.schluss.setPlainText(tpl.get("schluss", ""))
        self.faellig.setDate(self.datum.date().addDays(self.tage))
        if self.typ == "Rechnung":
            self.set_payment_text(self._zahl_eigen)
        self.timer.start()

    def save(self, close=True):
        try:
            items = self.items()
        except ValueError as e:
            QMessageBox.warning(self, "Eingabefehler", str(e))
            return False
        if not self.empf.toPlainText().strip():
            QMessageBox.warning(self, "Empfänger fehlt", "Bitte einen Kunden wählen oder eine Adresse eingeben.")
            return False
        if not items:
            QMessageBox.warning(self, "Keine Positionen", "Bitte mindestens eine Position eintragen.")
            return False
        self.did = self.db.save_document(self.data(), items, self.did)
        self.db.set_job("documents", self.did, self.job_cb.currentData())
        if self.final_edit:
            from . import docops
            docops.rerender_final(self.db, self.did)
            if self.typ == "Rechnung":
                self.db.refresh_payment_status(self.did)
        if self.typ == "Rechnung":                 # übernommene Fahrten als verrechnet markieren
            for tid in self._pending_trips:
                self.db.run("UPDATE trips SET rechnung_id=? WHERE id=? AND rechnung_id IS NULL", (self.did, tid))
        self._pending_trips = []
        for fid in getattr(self, "_pending_folders", []):        # vor dem ersten Speichern verknüpfte Ordner
            self.db.run("UPDATE folders SET document_id=? WHERE id=?", (self.did, fid))
        self._pending_folders = []
        if close:
            self.accept()
        return True

    # -- Auftrag & Foto-Ordner
    def job_changed(self, *_):
        if self.did and self.readonly:          # bei festgeschriebenen Rechnungen sofort speichern
            self.db.set_job("documents", self.did, self.job_cb.currentData())
        self.update_folder_btn()

    def _folders(self):
        out = list(self.db.folders(document_id=self.did)) if self.did else []
        out += [self.db.one("SELECT * FROM folders WHERE id=?", (f,)) for f in getattr(self, "_pending_folders", [])]
        jid = self.job_cb.currentData()
        if jid:
            out += list(self.db.folders(job_id=jid))
        return out

    def update_folder_btn(self):
        n = len(self._folders())
        self.btn_folders.setText(f"Verknüpfte Ordner ({n})" if n else "Ordner verknüpfen")
        self.btn_folders.setToolTip("Mit der Rechnung oder dem Auftrag verknüpfte Ordner öffnen bzw. verknüpfen")

    def fill_folder_menu(self):
        m = self.folder_menu
        m.clear()
        for f in self._folders():
            ok = Path(f["pfad"]).exists()
            label = (f["name"] or Path(f["pfad"]).name) + ("" if ok else "  (Laufwerk nicht verbunden)")
            a = m.addAction(icon("ordner", "#0f766e" if ok else "#9ca3af", 16), label,
                            lambda p=f["pfad"]: open_file(p))
            a.setEnabled(ok)
            a.setToolTip(f["pfad"])
        if m.actions():
            m.addSeparator()
        m.addAction("+ Ordner direkt mit dieser Rechnung verknüpfen …", self.link_folder)

    def link_folder(self):
        d, name = pick_folder(self)
        if not d:
            return
        if self.did:
            self.db.add_folder(d, name.strip(), document_id=self.did)
        else:
            self._pending_folders = getattr(self, "_pending_folders", []) + [self.db.add_folder(d, name.strip())]
        self.update_folder_btn()

    def apply_preset(self, p):
        if p.get("contact_id"):
            i = self.kunde.findData(p["contact_id"])
            if i >= 0:
                self.kunde.setCurrentIndex(i)
        if p.get("betreff"):
            self.betreff.setText(p["betreff"])
        if p.get("items"):
            self.table.setRowCount(0)
            for it in p["items"]:
                self.add_row(it["beschreibung"], it.get("details", ""), it["menge"], it["einheit"], it["preis"], rabatt=it.get("rabatt"))
                if it.get("_trip"):
                    self._pending_trips.append(it["_trip"])
            self.recalc()
        if p.get("liefer"):
            self.liefer.setDate(QDate.fromString(p["liefer"], "yyyy-MM-dd"))
        if p.get("info"):
            self.preset_info = p["info"]
            QTimer.singleShot(300, lambda: self.window().isVisible() and QMessageBox.information(
                self, "Aus dem Auftrag übernommen", p["info"]))

    def add_trips(self):
        """Fahrten aus dem Fahrtenbuch als Positionen einfügen."""
        db = self.db
        cid, jid = self.kunde.currentData(), self.job_cb.currentData()
        trips = [t for t in db.trips() if not t["rechnung_id"] and t["id"] not in self._pending_trips]
        if not trips:
            QMessageBox.information(self, "Fahrtenbuch", "Keine offenen (noch nicht verrechneten) Fahrten vorhanden.")
            return
        names = {c["id"]: db.contact_label(c) for c in db.contacts()}
        trips.sort(key=lambda t: (not ((jid and t["job_id"] == jid) or (cid and t["contact_id"] == cid)),
                                  t["datum"]), reverse=False)
        rows = [dict(_id=t["id"], datum=iso_to_de(t["datum"]), strecke=f"{t['start']} → {t['ziel']}",
                     km=f"{db.trip_km(t):.1f}".replace(".", ","), kunde=names.get(t["contact_id"], ""),
                     zweck=t["zweck"] or "",
                     _checked=bool((jid and t["job_id"] == jid) or (cid and t["contact_id"] == cid)))
                for t in trips]
        satz = float(db.setting("km_satz_kunde", "0.50") or 0.5)
        dlg = ReviewDialog("Aus dem Fahrtenbuch",
                           f"Angehakte Fahrten werden als Position übernommen ({eur(satz)} pro km – einstellbar unter "
                           "Kalkulation & Produkte → Grunddaten) und danach als „verrechnet“ markiert. "
                           "Fahrten zu diesem Kunden/Auftrag sind vorausgewählt.",
                           [("datum", "Datum", "ro"), ("strecke", "Strecke", "ro"), ("km", "km", "ro"),
                            ("kunde", "Kunde", "ro"), ("zweck", "Zweck", "ro")], rows, self, checked=False,
                           ok_text="Übernehmen")
        if not dlg.exec():
            return
        for r in dlg.result:
            t = db.one("SELECT * FROM trips WHERE id=?", (r["_id"],))
            it = db.trip_item(t)
            if self.table.rowCount() == 1 and not self.table.item(0, 0).text().strip():
                self.table.setRowCount(0)
            self.add_row(it["beschreibung"], it["details"], it["menge"], it["einheit"], it["preis"])
            self._pending_trips.append(t["id"])
        self.recalc()

    # -- Vorschau
    def update_preview(self):
        import tempfile
        from .pdf_rechnung import render_pdf
        try:
            if self.readonly:
                from . import docops
                path = docops.pdf_file(self.db, self.doc_row)
                self.prev_label.setText("<b>Vorschau</b> (gespeichertes PDF)")
            else:
                doc = dict(self.data(), nummer=self.doc_row["nummer"] if self.doc_row else "")
                if self.draft:
                    doc["nummer"] = doc["nummer_vorschau"] = self.expected_number()
                try:
                    items = self.items()
                except ValueError:
                    return
                path = Path(tempfile.gettempdir()) / f"fb_vorschau_{id(self)}_{len(self._preview_files) % 2}.pdf"
                self.pdfdoc.close()
                render_pdf(self.db, doc, items, path)
                self._preview_files.append(path)
                self.prev_label.setText("<b>Vorschau</b>" if self.final_edit else
                                        "<b>Vorschau</b> – graue Nummer = voraussichtlich")
            self.pdfdoc.close()
            load_pdf_copy(self.pdfdoc, path, self)
        except Exception as e:
            self.prev_label.setText(f"Vorschau nicht möglich: {e}")

    # -- Exportieren / Mail
    def unlock(self):
        if QMessageBox.question(self, "Import berichtigen?",
                                f"Die Rechnung {self.doc_row['nummer']} wurde importiert. Du kannst falsch erkannte Angaben "
                                "direkt ändern, die bisherige PDF-Fassung wird als „…_v1.pdf“ aufgehoben.\n\n"
                                "Beim Kunden liegt weiterhin die ursprüngliche Rechnung – ändere hier also nur, was der "
                                "Import falsch gelesen hat.\n\nBearbeiten?") != QMessageBox.Yes:
            return
        self.hide()
        dlg = DocumentDialog(self.db, self.typ, self.did, self.parent(), force_edit=True)
        dlg.exec()
        self.accept()

    def action(self, kind):
        from . import docops
        if self.final_edit:
            if not self.save(close=False):
                return
        elif not self.readonly:
            if not self.save(close=False):
                return
            name = "Rechnung" if self.typ == "Rechnung" else "Angebot"
            if QMessageBox.question(self, "Festschreiben?",
                                    ("Die Rechnung" if self.typ == "Rechnung" else "Das Angebot") +
                                    f" bekommt jetzt fix die Nummer {self.expected_number()}"
                                    + (" und kann danach nicht mehr bearbeitet oder gelöscht werden (nur storniert). "
                                       if self.typ == "Rechnung" else ". ") + "Fortfahren?"
                                    ) != QMessageBox.Yes:
                return
            docops.finalize(self.db, self.did)
        d = self.db.one("SELECT * FROM documents WHERE id=?", (self.did,))
        if kind == "final":
            QMessageBox.information(self, "Fertiggestellt", f"{d['nummer']} ist fertiggestellt.\n\nPDF öffnen "
                                    "und per E-Mail senden: Rechtsklick in der Liste.")
            self.accept()
            return
        if kind == "export":
            fn, _ = QFileDialog.getSaveFileName(self, "PDF exportieren", str(Path.home() / "Downloads" / f"{docops.datei_name(d['nummer'])}.pdf"),
                                                "PDF (*.pdf)")
            if not fn:
                self.accept()
                return
            docops.export_copy(self.db, d, fn)
            open_file(Path(fn).parent)
        else:
            send_document_mail(self.db, d, self)
        self.accept()


# ------------------------------------------------------------------ Datum abfragen
# ------------------------------------------------------------------ Bank-Import (CSV / JSON)
class CsvImportDialog(QDialog):
    """Kontoumsätze einlesen → Vorschau mit Häkchen → nur Ausgewähltes übernehmen."""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.raw = []          # CSV-Rohzeilen
        self.rows = []         # einheitliche Umsätze: dict(datum, betrag, text, zusatz, ref)
        self.imported = self.verknuepft = 0
        self.als_neu = set()   # Umsätze, die trotz passender Buchung neu gebucht werden sollen
        self.setWindowTitle("Kontoumsätze importieren")
        self.resize(1100, 680)
        lay = QVBoxLayout(self)
        info = QLabel("Exportiere die Umsätze in George (Umsätze → Export → <b>JSON</b> oder CSV) und wähle die Datei aus. "
                      "Du kannst jedes Mal die komplette Datei importieren: Umsätze, die schon im Programm sind, "
                      "erkennt es und hakt sie nicht an. Übernommen wird nur, was angehakt ist.")
        info.setWordWrap(True)
        lay.addWidget(info)
        r = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText("Keine Datei gewählt")
        b = QPushButton("Datei wählen …")
        b.clicked.connect(self.choose)
        r.addWidget(self.path, 1)
        r.addWidget(b)
        lay.addLayout(r)
        self.map_box = QWidget()
        g = QHBoxLayout(self.map_box)
        g.setContentsMargins(0, 0, 0, 0)
        self.c_date, self.c_amount, self.c_text, self.c_text2 = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        for lbl, cb in (("Datum:", self.c_date), ("Betrag:", self.c_amount), ("Text:", self.c_text),
                        ("Zusatztext:", self.c_text2)):
            g.addWidget(QLabel(lbl))
            g.addWidget(cb, 1)
            cb.currentIndexChanged.connect(self.csv_to_rows)
        self.header = QCheckBox("1. Zeile = Überschrift")
        self.header.setChecked(True)
        self.header.toggled.connect(self.csv_to_rows)
        g.addWidget(self.header)
        self.map_box.setVisible(False)
        lay.addWidget(self.map_box)
        sel = QHBoxLayout()
        self.summary = QLabel()
        sel.addWidget(self.summary, 1)
        for text, mode in (("Alle neuen", "neu"), ("Keine", "none")):
            bt = QPushButton(text)
            bt.clicked.connect(lambda _=False, m=mode: self.check_all(m))
            sel.addWidget(bt)
        lay.addLayout(sel)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["", "Datum", "Betrag", "Text", "Zusatz / Verwendungszweck", "Status"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.itemChanged.connect(self.update_summary)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menue)
        lay.addWidget(self.table, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        self.btn_import = bb.addButton("Importieren", QDialogButtonBox.AcceptRole)
        self.btn_import.setEnabled(False)
        bb.accepted.connect(self.do_import)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    # -- Datei laden
    def choose(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Kontoumsätze wählen", str(Path.home() / "Downloads"),
                                            "Kontoumsätze (*.json *.csv *.txt);;Alle Dateien (*)")
        if fn:
            self.load(fn)

    def load(self, fn):
        self.path.setText(fn)
        if fn.lower().endswith(".json"):
            from .importer import parse_bank_json
            try:
                self.rows = parse_bank_json(fn)
            except Exception as e:
                QMessageBox.warning(self, "JSON konnte nicht gelesen werden",
                                    f"{e}\n\nSchick mir gern einen Ausschnitt der Datei, dann passe ich den Import an.")
                return
            self.map_box.setVisible(False)
            self.show_rows()
        else:
            self.load_csv(fn)

    def load_csv(self, fn):
        raw = Path(fn).read_bytes()
        text = None
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                pass
        try:
            dialect = csv.Sniffer().sniff(text[:4000], delimiters=";,\t")
        except csv.Error:
            dialect = csv.excel
            dialect.delimiter = ";"
        self.raw = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
        n = max(len(r) for r in self.raw) if self.raw else 0
        head = self.raw[0] if self.raw else []
        for cb in (self.c_date, self.c_amount, self.c_text, self.c_text2):
            cb.blockSignals(True)
            cb.clear()
        self.c_text2.addItem("—", -1)
        for i in range(n):
            name = f"Spalte {i + 1}: {head[i][:25]}" if i < len(head) else f"Spalte {i + 1}"
            for cb in (self.c_date, self.c_amount, self.c_text, self.c_text2):
                cb.addItem(name, i)

        def guess(cb, words, offset=0):
            for i, h in enumerate(head):
                if any(w in h.lower() for w in words):
                    cb.setCurrentIndex(i + offset)
                    return

        guess(self.c_date, ["buchungsdatum", "datum", "date"])
        guess(self.c_amount, ["betrag", "amount"])
        guess(self.c_text, ["partner", "empfänger", "auftraggeber", "name", "buchungstext"])
        guess(self.c_text2, ["verwendungszweck", "zahlungsreferenz", "referenz", "text", "zweck"], offset=1)
        for cb in (self.c_date, self.c_amount, self.c_text, self.c_text2):
            cb.blockSignals(False)
        self.map_box.setVisible(True)
        self.csv_to_rows()

    def csv_to_rows(self, *_):
        if not self.raw:
            return
        ci, ai, ti, t2 = (self.c_date.currentData(), self.c_amount.currentData(),
                          self.c_text.currentData(), self.c_text2.currentData())
        from . import importer as _imp
        gesehen = {}
        self.rows = []
        for row in (self.raw[1:] if self.header.isChecked() else self.raw):
            try:
                datum = parse_date(row[ci])
                betrag = parse_amount(row[ai])
            except (ValueError, IndexError, TypeError):
                continue
            text = row[ti].strip() if ti is not None and ti < len(row) else ""
            zusatz = row[t2].strip() if t2 is not None and 0 <= t2 < len(row) else ""
            ref = _imp.eindeutig(hashlib.sha1(f"{datum}|{betrag:.2f}|{text}|{zusatz}".encode()).hexdigest(), gesehen)
            self.rows.append(dict(datum=datum, betrag=betrag, text=text or zusatz, zusatz=zusatz if text else "",
                                  ref=ref))
        self.show_rows()

    # -- Vorschau
    def show_rows(self):
        t = self.table
        t.blockSignals(True)
        t.setRowCount(0)
        von_hand = self._von_hand()
        for row in sorted(self.rows, key=lambda r: r["datum"], reverse=True):
            r = t.rowCount()
            t.insertRow(r)
            row["buchung"] = None
            dup = bool(self.db.one("SELECT 1 FROM bookings WHERE bank_ref=?", (row["ref"],)))
            zero = abs(row["betrag"]) < 0.005
            status = "schon im Programm" if dup else ("0 € – nur Info der Bank" if zero else "neu")
            b = von_hand.get(row["ref"]) if status == "neu" else None
            if b:
                row["buchung"] = b["id"]
                status = f"gehört zu „{(b['beschreibung'] or 'Buchung')[:32]}“ vom {iso_to_de(b['datum'])}"
            chk = SortItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled if not dup else Qt.ItemIsUserCheckable)
            chk.setCheckState(Qt.Checked if status == "neu" or b else Qt.Unchecked)
            chk.setData(Qt.UserRole, row)
            chk.setData(Qt.UserRole + 1, "gebucht" if b else status)
            t.setItem(r, 0, chk)
            for c, v in enumerate([iso_to_de(row["datum"]), eur(row["betrag"]), row["text"], row["zusatz"], status], 1):
                it = SortItem(v)
                if c == 2:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    it.setForeground(QColor("#15803d") if row["betrag"] > 0 else QColor(T.c("#c2410c")))
                if b:
                    if c == 5:
                        it.setForeground(QColor(T.c("#2563eb")))
                        it.setToolTip("Diese Buchung hast du schon selbst erfasst. Der Umsatz wird damit verknüpft, nicht doppelt gebucht. "
                                      "Rechtsklick: doch als eigene Buchung importieren.")
                elif status != "neu":
                    it.setForeground(QColor("#9ca3af"))
                if c == 5 and status == "neu":
                    it.setForeground(QColor("#15803d"))
                t.setItem(r, c, it)
        t.blockSignals(False)
        self.update_summary()

    def _von_hand(self):
        """{ref: Buchung}: Umsätze, die schon von Hand erfasst wurden (gleicher Betrag, wenige Tage Abstand, noch ohne Bankbezug)."""
        frei = [dict(b) for b in self.db.q("SELECT id, art, datum, betrag, beschreibung, contact_id FROM bookings WHERE COALESCE(bank_ref,'')='' "
                                           "AND zahlungsart='Bank'")]
        paare = []
        for r in self.rows:
            if r["ref"] in self.als_neu or abs(r["betrag"]) < 0.005:
                continue
            for b in frei:
                if (b["art"] == "E") != (r["betrag"] > 0) or abs(b["betrag"] - abs(r["betrag"])) > 0.005:
                    continue
                try:
                    tage = abs((datetime.fromisoformat(b["datum"][:10]) - datetime.fromisoformat(r["datum"])).days)
                except (ValueError, TypeError):
                    continue
                if tage <= 7:
                    worte = set(re.findall(r"[a-zäöüß0-9]{4,}", (b["beschreibung"] or "").lower()))
                    gleich = any(w in f"{r['text']} {r['zusatz']}".lower() for w in worte)
                    if gleich or tage <= 3:
                        paare.append((not gleich, tage, r["ref"], b))
        out, weg = {}, set()
        for _g, _t, ref, b in sorted(paare, key=lambda x: x[:3]):
            if ref not in out and b["id"] not in weg and not self.db.one("SELECT 1 FROM bookings WHERE bank_ref=?", (ref,)):
                out[ref] = b
                weg.add(b["id"])
        return out

    def menue(self, pos):
        it = self.table.itemAt(pos)
        if not it:
            return
        chk = self.table.item(it.row(), 0)
        row = chk.data(Qt.UserRole)
        m = QMenu(self)
        if chk.data(Qt.UserRole + 1) == "gebucht":
            m.addAction("Doch als eigene Buchung importieren", lambda: (self.als_neu.add(row["ref"]), self.show_rows()))
        elif row["ref"] in self.als_neu:
            m.addAction("Mit der vorhandenen Buchung verknüpfen", lambda: (self.als_neu.discard(row["ref"]), self.show_rows()))
        else:
            return
        m.exec(self.table.viewport().mapToGlobal(pos))

    def check_all(self, mode):
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it.flags() & Qt.ItemIsEnabled:
                it.setCheckState(Qt.Checked if mode == "neu" and it.data(Qt.UserRole + 1) in ("neu", "gebucht") else Qt.Unchecked)
        self.table.blockSignals(False)
        self.update_summary()

    def chosen(self):
        return [self.table.item(r, 0).data(Qt.UserRole) for r in range(self.table.rowCount())
                if self.table.item(r, 0).checkState() == Qt.Checked]

    def update_summary(self, *_):
        stats = {}
        for r in range(self.table.rowCount()):
            st = self.table.item(r, 0).data(Qt.UserRole + 1)
            stats[st] = stats.get(st, 0) + 1
        n = len(self.chosen())
        self.summary.setText(f"{len(self.rows)} Umsätze in der Datei · {stats.get('neu', 0)} neu · "
                             f"{stats.get('schon im Programm', 0)} schon im Programm · "
                             + (f"{stats['gebucht']} von dir schon erfasst · " if stats.get("gebucht") else "") +
                             f"{stats.get('0 € – nur Info der Bank', 0)} Infozeilen   →   <b>{n} angehakt</b>")
        self.btn_import.setEnabled(n > 0)
        self.btn_import.setText(f"{n} Umsätze importieren")

    def do_import(self):
        from .importer import import_bank_rows
        ids = []
        rows = self.chosen()
        for r in rows:
            if r.get("buchung"):
                self.db.run("UPDATE bookings SET bank_ref=? WHERE id=? AND COALESCE(bank_ref,'')=''", (r["ref"], r["buchung"]))
                self.verknuepft += 1
        new, dup = import_bank_rows(self.db, [r for r in rows if not r.get("buchung")], ids)
        self.imported = new
        self.accept()
        if ids:
            bank_followup_dialogs(self.db, ids, self.parent())


# ------------------------------------------------------------------ Zahlung erfassen
def pick_folder(parent, title="Foto-Ordner wählen"):
    """Gemeinsamer Ordner-Dialog (Rechnung, Auftrag …): merkt sich den zuletzt gewählten Ort.
    Gibt (Pfad, Bezeichnung) zurück oder (None, None)."""
    from PySide6.QtCore import QSettings
    st = QSettings("Quittly", "Quittly")
    start = st.value("ordner/zuletzt", "") or str(Path.home() / "Pictures")
    if not Path(start).exists():
        start = str(Path.home())
    d = QFileDialog.getExistingDirectory(parent, title, start)
    if not d:
        return None, None
    st.setValue("ordner/zuletzt", str(Path(d).parent))
    name, ok = QInputDialog.getText(parent, "Bezeichnung", "Bezeichnung (z. B. RAW, Bearbeitet, Geliefert):",
                                    text=Path(d).name)
    if not ok:
        return None, None
    return d, (name.strip() or Path(d).name)


class PaymentDialog(QDialog):
    """Rechnung als bezahlt markieren – am besten mit dem passenden Bankumsatz."""

    def __init__(self, db, doc, parent=None):
        super().__init__(parent)
        from . import abgleich
        self.db, self.doc = db, doc
        self.choice = None
        self.setWindowTitle(f"Zahlung zu {doc['nummer']} erfassen")
        self.resize(820, 460)
        lay = QVBoxLayout(self)
        total = db.document_total(doc["id"])
        lay.addWidget(QLabel(f"<b>{doc['nummer']}</b> – {(doc['empfaenger'] or '').split(chr(10))[0]} – "
                             f"<b>{eur(total)}</b>"))
        lbl = QLabel("Wähle den Zahlungseingang aus dem Bankkonto. Das Bezahlt-Datum wird dann aus der Bank "
                     "übernommen und die Einnahme nicht doppelt gezählt.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.list = QListWidget()
        for sc, b in abgleich.candidates(db, doc):
            it = QListWidgetItem(icon("stern", "#d97706" if sc >= 5 else "#d1d5db", 16), f"{iso_to_de(b['datum'])}   {eur(b['betrag'])}   "
                                 f"{b['beschreibung']}   {b['notiz'] or ''}")
            it.setData(Qt.UserRole, b["id"])
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.list.addItem("Kein passender Bankumsatz mit genau diesem Betrag gefunden.")
            self.list.item(0).setFlags(Qt.NoItemFlags)
        lay.addWidget(self.list, 1)
        has_bank = bool(self.list.currentItem() and self.list.currentItem().data(Qt.UserRole))
        self.r_bank = QRadioButton("Mit dem markierten Bankumsatz (oben)")
        self.bar = QRadioButton("Bar bezahlt – Einnahme (Bar) anlegen")
        self.r_none = QRadioButton("Überwiesen – der Bankumsatz kommt noch oder ist schon gebucht (keine neue Einnahme)")
        self.r_none.setToolTip("Die Rechnung gilt ab jetzt als bezahlt. Als Einnahme zählt sie, sobald du den Kontoauszug importierst – "
                               "Quittly schlägt dir dann den passenden Umsatz vor.")
        (self.r_bank if has_bank else self.r_none).setChecked(True)
        self.r_bank.setEnabled(has_bank)
        self.list.itemClicked.connect(lambda *_: self.r_bank.setChecked(True) if self.r_bank.isEnabled() else None)
        lay.addWidget(self.r_bank)
        lay.addWidget(self.r_none)
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        row.addWidget(QLabel("Bezahlt am (ohne Bankumsatz):"))
        self.date = date_edit()
        row.addWidget(self.date)
        row.addStretch()
        lay.addLayout(row)
        multi = QPushButton("Sammelzahlung / Teilzahlung …")
        multi.setToolTip("Ein Zahlungseingang hat mehrere Rechnungen (oder nur einen Teil) bezahlt")
        multi.clicked.connect(self.pick_other)
        lay.addWidget(multi, 0, Qt.AlignLeft)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Als bezahlt markieren")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def pick_other(self):
        """Beliebigen (noch nicht ganz zugeordneten) Zahlungseingang wählen und auf Rechnungen verteilen."""
        db = self.db
        rows = []
        for b in db.q("SELECT * FROM bookings WHERE art='E' ORDER BY datum DESC LIMIT 400"):
            used = sum(r["betrag"] for r in db.allocations(b["id"]))
            if used < abs(b["betrag"]) - 0.005:
                rows.append(b)
        if not rows:
            QMessageBox.information(self, "Keine Eingänge", "Es gibt keine Zahlungseingänge mit freiem Betrag.")
            return
        labels = [f"{iso_to_de(b['datum'])}   {eur(b['betrag'])}   {(b['beschreibung'] or '')[:70]}" for b in rows]
        txt, ok = QInputDialog.getItem(self, "Zahlungseingang wählen",
                                       "Mit welchem Eingang wurde (auch) diese Rechnung bezahlt?", labels, 0, False)
        if not ok:
            return
        b = rows[labels.index(txt)]
        if AllocationDialog(db, b["id"], self, preselect={self.doc["id"]}).exec():
            self.accept()

    def ok(self):
        from . import abgleich, docops
        datum = self.date.date().toString("yyyy-MM-dd")
        if self.r_none.isChecked():
            self.db.run("UPDATE documents SET status='Bezahlt', bezahlt_am=?, bezahlt_ohne_buchung=1 WHERE id=?",
                        (datum, self.doc["id"]))
        elif self.bar.isChecked():
            docops.mark_paid(self.db, self.doc, datum, zahlungsart="Bar")
        else:
            it = self.list.currentItem()
            if not it or not it.data(Qt.UserRole):
                QMessageBox.information(self, "Auswahl fehlt", "Bitte einen Bankumsatz wählen oder „Überwiesen“ bzw. „Bar bezahlt“ wählen.")
                return
            abgleich.link_payment(self.db, self.doc, self.db.one("SELECT * FROM bookings WHERE id=?", (it.data(Qt.UserRole),)))
        self.accept()


# ------------------------------------------------------------------ Kontakt löschen / zusammenführen
class ContactDeleteDialog(QDialog):
    """Verwendeten Kontakt löschen: Verknüpfungen auf einen anderen Kontakt übertragen oder ohne Kontakt lassen."""

    def __init__(self, db, cid, parent=None):
        super().__init__(parent)
        self.db, self.cid = db, cid
        c = db.one("SELECT * FROM contacts WHERE id=?", (cid,))
        label = db.contact_label(c)
        self.setWindowTitle("Kontakt löschen")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.addWidget(DialogHeader("kontakte", "#E74011", f"„{label}“ löschen",
                                 "Der Kontakt wird noch verwendet"))
        use = db.contact_usage(cid)
        parts = [f"{use[t]} {name}" for t, name in db.CONTACT_TABLES if use[t]]
        info = QLabel("Verknüpft mit: <b>" + ", ".join(parts) + "</b>.<br>Was soll damit passieren?")
        info.setWordWrap(True)
        v.addWidget(info)
        self.r_move = QRadioButton("Auf einen anderen Kontakt übertragen (z. B. doppelten Kontakt zusammenführen)")
        self.r_none = QRadioButton("Ohne Kontakt lassen – die Buchungen werden markiert, damit du sie neu zuordnest")
        v.addWidget(self.r_move)
        row = QHBoxLayout()
        row.addSpacing(26)
        self.target = QComboBox()
        others = [x for x in db.contacts() if x["id"] != cid and x["typ"] != "Eigene"]
        name = (label or "").strip().lower()
        others.sort(key=lambda x: (db.contact_label(x).strip().lower() != name,
                                   x["typ"] != c["typ"], db.contact_label(x).lower()))
        for x in others:
            self.target.addItem(f"{db.contact_label(x)}  ·  {x['typ']}" + (f"  ·  Nr. {x['kundennummer']}"
                                                                         if x["kundennummer"] else ""), x["id"])
        self.target.setEditable(True)
        self.target.setInsertPolicy(QComboBox.NoInsert)
        row.addWidget(self.target, 1)
        v.addLayout(row)
        row2 = QHBoxLayout()
        row2.addSpacing(26)
        self.fill = QCheckBox("Fehlende Angaben (Adresse, E-Mail, Telefon …) vom gelöschten Kontakt übernehmen")
        self.fill.setChecked(True)
        row2.addWidget(self.fill)
        v.addLayout(row2)
        v.addWidget(self.r_none)
        same = bool(others) and db.contact_label(others[0]).strip().lower() == name
        (self.r_move if others else self.r_none).setChecked(True)
        if not others:
            self.r_move.setEnabled(False)
        self.dup = QLabel(rich("idee", "Es gibt einen Kontakt mit gleichem Namen – er ist schon ausgewählt.", "#2563eb") if same else "")
        self.dup.setObjectName("hint")
        v.addWidget(self.dup)
        for w in (self.target, self.fill):
            self.r_move.toggled.connect(w.setEnabled)
        v.addWidget(dialog_footer([], "Kontakt löschen", self.ok, "Abbrechen", self.reject))

    def ok(self):
        if self.r_move.isChecked():
            tid = self.target.currentData()
            if not tid:
                QMessageBox.information(self, "Kontakt wählen", "Bitte den Kontakt wählen, auf den übertragen wird.")
                return
            self.db.merge_contact(self.cid, tid, self.fill.isChecked())
        else:
            self.db.detach_contact(self.cid)
        self.accept()


# ------------------------------------------------------------------ Zahlung auf mehrere Rechnungen
class AllocationDialog(QDialog):
    """Einen Zahlungseingang (Buchung) einer oder mehreren Rechnungen zuordnen – auch Teilbeträge."""

    def __init__(self, db, bid, parent=None, preselect=None):
        super().__init__(parent)
        self.db, self.bid = db, bid
        b = db.one("SELECT * FROM bookings WHERE id=?", (bid,))
        self.b = b
        self.amount = abs(b["betrag"])
        self.setWindowTitle("Rechnungen zuordnen")
        self.resize(980, 560)
        v = QVBoxLayout(self)
        v.addWidget(DialogHeader("rechnung", "#2563eb", "Zahlung Rechnungen zuordnen",
                                 f"{iso_to_de(b['datum'])} · {eur(b['betrag'])} · {b['beschreibung'] or ''}"))
        v.addWidget(QLabel("Hake die Rechnungen an, die mit dieser Zahlung bezahlt wurden. Quittly verteilt den "
                           "Betrag automatisch – du kannst ihn je Rechnung ändern (Teilzahlung). Die Buchung bleibt "
                           "eine Buchung wie am Kontoauszug und wird nur einmal gezählt."))
        v.itemAt(v.count() - 1).widget().setWordWrap(True)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filtern (Nummer, Kunde, Betrag) …")
        search_icon(self.search)
        self.search.textChanged.connect(self.filter)
        v.addWidget(self.search)
        current = {r["document_id"]: r["betrag"] for r in db.allocations(bid)}
        docs = {d["id"]: d for d in db.open_invoices()}
        for did in current:
            if did not in docs:
                d = db.one("SELECT * FROM documents WHERE id=?", (did,))
                if d:
                    docs[did] = d
        names = {c["id"]: db.contact_label(c) for c in db.contacts()}
        text = ((b["beschreibung"] or "") + " " + (b["notiz"] or "")).lower()

        def rank(d):
            nr_hit = bool(d["nummer"]) and d["nummer"].lower() in text
            same = bool(b["contact_id"]) and d["contact_id"] == b["contact_id"]
            name = (names.get(d["contact_id"]) or "").lower()
            name_hit = any(tok in text for tok in name.replace(",", " ").split() if len(tok) >= 4)
            return (d["id"] not in current, not nr_hit, not (same or name_hit), -(int((d["datum"] or "0").replace("-", "") or 0)))
        self.rows = sorted(docs.values(), key=rank)
        self.table = QTableWidget(len(self.rows), 7)
        self.table.setHorizontalHeaderLabels(["", "Nummer", "Datum", "Kunde", "Betrag", "Noch offen", "Zugeordnet"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        for c, w in ((0, 40), (1, 130), (2, 100), (4, 110), (5, 110), (6, 130)):
            self.table.setColumnWidth(c, w)
        self.spins = []
        self.table.blockSignals(True)
        for r, d in enumerate(self.rows):
            total = abs(db.document_total(d["id"]))
            open_ = db.doc_open_amount(d["id"]) + current.get(d["id"], 0)
            chk = SortItem("")
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            pre = bool(d["id"] in current or (preselect and d["id"] in preselect))
            chk.setCheckState(Qt.Checked if pre else Qt.Unchecked)
            chk.setData(Qt.UserRole, d["id"])
            self.table.setItem(r, 0, chk)
            for c, val in ((1, d["nummer"]), (2, iso_to_de(d["datum"])),
                           (3, names.get(d["contact_id"]) or (d["empfaenger"] or "").split("\n")[0]),
                           (4, eur(total)), (5, eur(open_))):
                it = SortItem(val)
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                if c in (4, 5):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(r, c, it)
            sp = QDoubleSpinBox()
            sp.setRange(0, max(open_, 0) + 0.001)
            sp.setDecimals(2)
            sp.setSuffix(" €")
            sp.setValue(current.get(d["id"], 0))
            sp.setEnabled(pre)
            sp.valueChanged.connect(self.update_sum)
            sp.setProperty("open", open_)
            self.spins.append(sp)
            self.table.setCellWidget(r, 6, sp)
        self.table.blockSignals(False)
        self.table.itemChanged.connect(self.toggled)
        v.addWidget(self.table, 1)
        self.sum = QLabel()
        self.sum.setStyleSheet("font-weight:600; font-size:14px")
        v.addWidget(self.sum)
        v.addWidget(dialog_footer([button_plain("Automatisch verteilen", self.distribute),
                                   button_plain("Alle Zuordnungen lösen", self.clear_all)],
                                  "Übernehmen", self.ok, "Abbrechen", self.reject, "#2563eb"))
        if preselect and not current:
            self.distribute()
        self.update_sum()

    def filter(self, txt):
        txt = txt.lower().strip()
        for r in range(self.table.rowCount()):
            line = " ".join(self.table.item(r, c).text() for c in range(1, 6)).lower()
            self.table.setRowHidden(r, bool(txt) and txt not in line)

    def toggled(self, it):
        if it.column() != 0:
            return
        r = it.row()
        on = it.checkState() == Qt.Checked
        sp = self.spins[r]
        sp.setEnabled(on)
        if on and sp.value() == 0:
            rest = self.amount - self.allocated()
            sp.setValue(max(0.0, min(sp.property("open"), round(rest, 2))))
        elif not on:
            sp.setValue(0)
        self.update_sum()

    def allocated(self):
        return round(sum(sp.value() for sp in self.spins), 2)

    def distribute(self):
        """Angehakte Rechnungen der Reihe nach mit dem Zahlungsbetrag füllen (älteste zuerst)."""
        checked = [r for r in range(len(self.rows)) if self.table.item(r, 0).checkState() == Qt.Checked]
        checked.sort(key=lambda r: self.rows[r]["datum"] or "")
        rest = self.amount
        for r in checked:
            sp = self.spins[r]
            val = max(0.0, min(sp.property("open"), round(rest, 2)))
            sp.setValue(val)
            rest -= val
        self.update_sum()

    def clear_all(self):
        self.table.blockSignals(True)
        for r in range(len(self.rows)):
            self.table.item(r, 0).setCheckState(Qt.Unchecked)
            self.spins[r].setValue(0)
            self.spins[r].setEnabled(False)
        self.table.blockSignals(False)
        self.update_sum()

    def update_sum(self, *_):
        a = self.allocated()
        diff = round(self.amount - a, 2)
        if abs(diff) < 0.005:
            col, note = "#15803d", "vollständig zugeordnet"
        elif diff > 0:
            col, note = "#b45309", f"{eur(diff)} nicht zugeordnet (z. B. Trinkgeld, Überzahlung oder andere Einnahme)"
        else:
            col, note = "#dc2626", f"{eur(-diff)} zu viel zugeordnet"
        self.sum.setText(f"Zugeordnet <b>{eur(a)}</b> von {eur(self.amount)} &nbsp;·&nbsp; "
                         f"<span style='color:{T.d(col)}'>{note}</span>")

    def ok(self):
        diff = round(self.amount - self.allocated(), 2)
        if diff < -0.005:
            QMessageBox.warning(self, "Zu viel zugeordnet", "Es ist mehr zugeordnet als die Zahlung beträgt. "
                                "Bitte die Beträge anpassen.")
            return
        allocs = [(self.rows[r]["id"], self.spins[r].value()) for r in range(len(self.rows))
                  if self.table.item(r, 0).checkState() == Qt.Checked and self.spins[r].value() > 0.004]
        self.db.set_allocations(self.bid, allocs)
        if allocs and self.b["art"] == "E":       # als Einnahme aus Rechnungen kategorisieren
            k = self.db.one("SELECT id FROM categories WHERE art='E' ORDER BY sort, id LIMIT 1")
            cat = self.db.one("SELECT name FROM categories WHERE id=?", (self.b["kategorie_id"],)) \
                if self.b["kategorie_id"] else None
            if k and (not cat or (cat["name"] or "").startswith("Nicht")):
                self.db.set_category(self.bid, k["id"])
        self.accept()


def button_plain(text, fn):
    b = QPushButton(text)
    b.clicked.connect(fn)
    return b


# ------------------------------------------------------------------ Zahlungsabgleich
class AbgleichDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        from . import abgleich
        self.db = db
        self.setWindowTitle("Zahlungen abgleichen & aufräumen")
        self.resize(1100, 560)
        lay = QVBoxLayout(self)
        lbl = QLabel("Das Programm hat Rechnungen und Bankumsätze verglichen. Angehakte Vorschläge werden übernommen: "
                     "Die Rechnung wird mit dem Bankumsatz verknüpft (Bezahlt-Datum aus der Bank), eine doppelt "
                     "angelegte Buchung wird entfernt. Stern = Rechnungsnummer im Verwendungszweck gefunden.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.props = abgleich.proposals(db)
        self.table = QTableWidget(len(self.props), 4)
        self.table.setHorizontalHeaderLabels(["", "Aktion", "Was", "Ergebnis"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        for r, p in enumerate(self.props):
            chk = SortItem("")
            if p["sicher"] and p["art"] in abgleich.ART_ZAHLUNG:
                chk.setIcon(icon("stern", "#d97706", 16))
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            # „doppelt“ nur anhaken, wenn auch der Name passt – sonst entscheidet der Mensch
            chk.setCheckState(Qt.Checked if p["sicher"] or p["art"] != abgleich.ART_DOPPELT else Qt.Unchecked)
            self.table.setItem(r, 0, chk)
            for c, v in enumerate([p["art"], p["text"], p["detail"]], 1):
                self.table.setItem(r, c, SortItem(v))
        lay.addWidget(self.table, 1)
        if not self.props:
            lay.addWidget(QLabel(rich("haken", "Alles abgeglichen – nichts zu tun.", "#16a34a")))
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Schließen")
        b = bb.addButton("Angehakte übernehmen", QDialogButtonBox.AcceptRole)
        b.setEnabled(bool(self.props))
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.done_n = 0

    def go(self):
        for r, p in enumerate(self.props):
            if self.table.item(r, 0).checkState() == Qt.Checked:
                p["apply"]()
                self.done_n += 1
        self.accept()


# ------------------------------------------------------------------ Equipment
class EquipmentDialog(QDialog):
    def __init__(self, db, eid=None, parent=None):
        super().__init__(parent)
        self.db, self.eid = db, eid
        e = db.one("SELECT * FROM equipment WHERE id=?", (eid,)) if eid else None
        linked = bool(e and e["booking_id"])
        self.setWindowTitle("Equipment bearbeiten" if e else "Equipment hinzufügen (nur Inventar)")
        self.resize(600, 500)
        f = QFormLayout(self)
        self.name = QLineEdit(e["name"] if e else "")
        self.kauf = date_edit(e["kaufdatum"] if e else None)
        self.preis = money_spin()
        self.preis.setValue(e["preis"] if e else 0)
        self.nd = QSpinBox()
        self.nd.setRange(1, 20)
        self.nd.setSuffix(" Jahre")
        self.nd.setValue(int(e["nutzungsdauer"] or 5) if e else 5)
        self.sn = QLineEdit(e["seriennummer"] if e else "")
        self.notiz = QPlainTextEdit(e["notiz"] if e else "")
        self.notiz.setMaximumHeight(70)
        self.weg = QCheckBox("Verkauft / ausgeschieden am")
        self.weg_d = date_edit(e["ausgeschieden_am"] if e and e["ausgeschieden_am"] else None)
        self.weg.setChecked(bool(e and e["ausgeschieden_am"]))
        self.vk = money_spin()
        self.vk.setValue((e["verkaufspreis"] or 0) if e else 0)
        f.addRow("Bezeichnung", self.name)
        f.addRow("Kaufdatum", self.kauf)
        f.addRow(mit_i("Anschaffungspreis", "gwg"), self.preis)
        f.addRow(mit_i("Nutzungsdauer (AfA)", "afa"), self.nd)
        f.addRow("Seriennummer", self.sn)
        self.gar_on = QCheckBox("bis")
        self.gar = date_edit(e["garantie_bis"] if e and e["garantie_bis"] else None)
        self.gar_on.setChecked(bool(e and e["garantie_bis"]))
        self.gar.setEnabled(self.gar_on.isChecked())
        self.gar_on.toggled.connect(self.gar.setEnabled)
        gr = QHBoxLayout()
        gr.addWidget(self.gar_on)
        gr.addWidget(self.gar)
        gr.addSpacing(8)
        gr.addWidget(QLabel("ab Kauf:"))
        for j in (1, 2, 3, 5):
            gb = QPushButton(f"{j} J.")
            gb.setObjectName("chip")
            gb.setCursor(Qt.PointingHandCursor)
            gb.setToolTip(f"{j} Jahr{'e' if j > 1 else ''} ab dem Kaufdatum")
            gb.clicked.connect(lambda _=False, j=j: (self.gar_on.setChecked(True),
                                                     self.gar.setDate(self.kauf.date().addYears(j))))
            gr.addWidget(gb)
        gr.addStretch()
        f.addRow("Garantie", gr)
        self.gar_n = QLineEdit(e["garantie_notiz"] or "" if e else "")
        self.gar_n.setPlaceholderText("z. B. beim Hersteller registriert, Garantienummer")
        f.addRow("", self.gar_n)
        f.addRow("Notiz", self.notiz)
        wr = QHBoxLayout()
        wr.addWidget(self.weg_d)
        wr.addWidget(QLabel("Verkaufspreis"))
        wr.addWidget(self.vk)
        wr.addSpacing(6)
        self.vb = QPushButton()
        self.vb.clicked.connect(self.sale)
        wr.addWidget(self.vb)
        self._vb_label()
        f.addRow(self.weg, wr)
        if linked:
            self.kauf.setEnabled(False)
            self.preis.setEnabled(False)
            hint = QLabel("Kaufdatum und Preis kommen aus der Buchung.")
        else:
            hint = QLabel("Manuell erfasstes Equipment ist nur Inventar (z. B. privat gekauft) und wirkt sich nicht "
                          "auf den Gewinn aus. Für Absetzbares die Ausgabe mit Kategorie „Equipment“ buchen.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#6b7280")
        f.addRow("", hint)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Speichern")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _sale_id(self):
        """Buchung zum Verkauf, falls schon angelegt."""
        e = self.db.one("SELECT verkauf_buchung v FROM equipment WHERE id=?", (self.eid,)) if self.eid else None
        if e and e["v"] and self.db.one("SELECT 1 FROM bookings WHERE id=?", (e["v"],)):
            return e["v"]
        return None

    def _vb_label(self):
        self.vb.setText("Einnahme öffnen …" if self._sale_id() else "Einnahme anlegen …")
        self.vb.setToolTip("Den Verkaufspreis als Einnahme buchen – sonst zählt der Verkauf nicht zum Gewinn.")

    def sale(self):
        sid = self._sale_id()
        if sid:
            if BookingDialog(self.db, "E", sid, parent=self).exec():
                b = self.db.one("SELECT betrag FROM bookings WHERE id=?", (sid,))
                self.vk.setValue(b["betrag"] if b else self.vk.value())
            return
        if self.vk.value() <= 0:
            QMessageBox.information(self, "Verkaufspreis fehlt", "Bitte zuerst den Verkaufspreis eintragen.")
            return
        e = self.db.one("SELECT * FROM equipment WHERE id=?", (self.eid,)) if self.eid else None
        if not (e and e["booking_id"]) and QMessageBox.question(
                self, "Nur Inventar", "Dieses Gerät wurde nie als Ausgabe abgesetzt (nur Inventar, z. B. privat gekauft). "
                "Der Verkauf ist dann meist auch keine Betriebseinnahme.\n\nTrotzdem eine Einnahme anlegen?") \
                != QMessageBox.Yes:
            return
        self.weg.setChecked(True)
        if not self.store():
            return
        db = self.db
        k = db.one("SELECT id FROM categories WHERE art='E' AND name LIKE 'Anlagenverkauf%' LIMIT 1")
        kat = k["id"] if k else db.run("INSERT INTO categories(art, name, kz, sort) VALUES('E', "
                                       "'Anlagenverkauf (verkauftes Equipment)', '9060', 50)")
        dlg = BookingDialog(db, "E", parent=self, defaults=dict(
            datum=self.weg_d.date().toString("yyyy-MM-dd"), betrag=self.vk.value(), kategorie_id=kat, zahlungsart="Bank",
            beschreibung=f"Verkauf {self.name.text().strip()}"))
        if dlg.exec() and dlg.bid:
            db.run("UPDATE bookings SET bank_ref=? WHERE id=? AND bank_ref IS NULL", (f"verkauf:{self.eid}", dlg.bid))
            db.run("UPDATE equipment SET verkauf_buchung=? WHERE id=?", (dlg.bid, self.eid))
        self._vb_label()
        self.changed_any = True

    def reject(self):
        if getattr(self, "changed_any", False):     # Einnahme wurde schon gebucht → Listen aktualisieren
            return super().accept()
        super().reject()

    def save(self):
        if self.store():
            self.accept()

    def store(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, "Name fehlt", "Bitte eine Bezeichnung eingeben.")
            return False
        vals = dict(name=self.name.text().strip(), kaufdatum=self.kauf.date().toString("yyyy-MM-dd"),
                    preis=self.preis.value(), nutzungsdauer=self.nd.value(), seriennummer=self.sn.text().strip(),
                    notiz=self.notiz.toPlainText().strip(),
                    garantie_bis=self.gar.date().toString("yyyy-MM-dd") if self.gar_on.isChecked() else None,
                    garantie_notiz=self.gar_n.text().strip(),
                    ausgeschieden_am=self.weg_d.date().toString("yyyy-MM-dd") if self.weg.isChecked() else None,
                    verkaufspreis=self.vk.value() if self.weg.isChecked() else None)
        cols = list(vals)
        if self.eid:
            self.db.run(f"UPDATE equipment SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                        [vals[c] for c in cols] + [self.eid])
        else:
            self.eid = self.db.run(f"INSERT INTO equipment({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                                   [vals[c] for c in cols])
        return True


# ------------------------------------------------------------------ Wiederherstellen
class RestoreDialog(QDialog):
    def __init__(self, backup, parent=None):
        super().__init__(parent)
        self.backup = backup
        self.setWindowTitle("Aus Sicherung wiederherstellen")
        self.resize(520, 480)
        lay = QVBoxLayout(self)
        lbl = QLabel("Wähle den Stand, zu dem du zurück willst. Der aktuelle Stand wird vorher noch "
                     "einmal extra gesichert (Ordner „vor-wiederherstellung“) – du kannst also nichts verlieren.\n"
                     "Neuer PC? Mit „Andere ZIP-Datei …“ kannst du eine Sicherung z. B. vom USB-Stick wählen.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.list = QListWidget()
        arten = {"Tag": "", "Monat": "   · Monatsstand", "alt": "   · alte Sicherung (nur Datenbank)"}
        for t, f, art in backup.list_backups():
            size = f.stat().st_size
            gr = f"{size / 1024 / 1024:.1f} MB" if size > 1024 * 1024 else f"{size // 1024} KB"
            when = t.strftime("%d.%m.%Y") if art != "alt" else t.strftime("%d.%m.%Y  %H:%M")
            it = QListWidgetItem(f"{when}   ({gr}){arten[art]}")
            it.setData(Qt.UserRole, str(f))
            self.list.addItem(it)
        self.list.itemDoubleClicked.connect(lambda _: self.go())
        lay.addWidget(self.list, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        other = bb.addButton("Andere ZIP-Datei …", QDialogButtonBox.ActionRole)
        other.clicked.connect(self.pick_file)
        bb.addButton("Wiederherstellen", QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.chosen = None

    def pick_file(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Quittly-Sicherung wählen", str(self.backup.dir), "Sicherung (*.zip)")
        if not fn:
            return
        if not self.backup.is_backup_zip(fn):
            QMessageBox.warning(self, "Keine Sicherung", "Diese ZIP-Datei ist keine Quittly-Sicherung.")
            return
        self._confirm(fn, Path(fn).name)

    def go(self):
        it = self.list.currentItem()
        if it:
            self._confirm(it.data(Qt.UserRole), "vom " + it.text().split("(")[0].strip())

    def _confirm(self, path, label):
        if QMessageBox.question(self, "Wirklich wiederherstellen?",
                                f"Alle Daten werden auf den Stand {label} zurückgesetzt.") == QMessageBox.Yes:
            self.chosen = path
            self.accept()


# ------------------------------------------------------------------ Produkt
class RabattDialog(QDialog):
    """Rabatt in Prozent oder Euro – kommt als eigene Zeile auf die Rechnung."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Rabatt")
        self.resize(420, 230)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        f = QFormLayout()
        self.wert = QDoubleSpinBox()
        self.wert.setRange(0.01, 1_000_000)
        self.wert.setValue(10)
        self.art = QComboBox()
        self.art.addItems(["%", "€"])
        r = QHBoxLayout()
        r.addWidget(self.wert)
        r.addWidget(self.art)
        r.addStretch()
        f.addRow("Rabatt", r)
        self.text = QLineEdit()
        f.addRow("Text auf der Rechnung", self.text)
        lay.addLayout(f)
        h = QLabel("Ein Rabatt in % gilt für alle Positionen darüber und rechnet sich mit, wenn du sie änderst.")
        h.setWordWrap(True)
        h.setObjectName("hint")
        lay.addWidget(h)
        lay.addStretch()
        lay.addWidget(dialog_footer([], "Einfügen", self.ok, "Abbrechen", self.reject))
        self.wert.valueChanged.connect(self._zeigen)
        self.art.currentIndexChanged.connect(self._zeigen)
        self._zeigen()

    def _standard(self):
        v = f"{self.wert.value():.2f}".rstrip("0").rstrip(".").replace(".", ",")
        return f"Rabatt {v} %" if self.art.currentIndex() == 0 else "Rabatt"

    def _zeigen(self, *_):
        self.text.setPlaceholderText(self._standard())

    def ok(self):
        if self.art.currentIndex() == 0 and self.wert.value() > 100:
            QMessageBox.information(self, "Rabatt", "Mehr als 100 % Rabatt geht nicht.")
            return
        self.accept()

    def werte(self):
        """(Text, Prozent oder None, Betrag)"""
        p = self.wert.value() if self.art.currentIndex() == 0 else None
        return self.text.text().strip() or self._standard(), p, 0 if p else self.wert.value()


class ProductDialog(QDialog):
    def __init__(self, db, pid=None, parent=None):
        super().__init__(parent)
        self.db, self.pid = db, pid
        p = db.one("SELECT * FROM products WHERE id=?", (pid,)) if pid else None
        self.setWindowTitle("Produkt bearbeiten" if p else "Neues Produkt")
        self.resize(480, 280)
        f = QFormLayout(self)
        self.name = QLineEdit(p["name"] if p else "")
        self.name.setPlaceholderText("z. B. Leistungspaket Basic")
        self.details = QLineEdit(p["details"] if p else "")
        self.details.setPlaceholderText("z. B. Dienstleistung gemäß Vereinbarung")
        self.einheit = QComboBox()
        self.einheit.setEditable(True)
        fill_list_combo(self.einheit, db, "einheiten", p["einheit"] if p else "Pauschal")
        self.preis = money_spin()
        self.preis.setValue(p["preis"] if p else 0)
        f.addRow("Name", self.name)
        f.addRow("Details", self.details)
        f.addRow("Preisart", self.einheit)
        f.addRow("Preis", self.preis)
        self.g_an = QCheckBox("Grundpreis:")
        self.grund = money_spin()
        self.grund.setValue((p["grund"] or 100) if p else 100)
        self.inkl = QDoubleSpinBox()
        self.inkl.setRange(0.25, 10000)
        self.inkl.setValue((p["inkl"] or 1) if p else 1)
        self.g_an.setChecked(bool(p and p["grund"]))
        gr = QHBoxLayout()
        self.g_txt = QLabel()
        for w in (self.g_an, self.grund, QLabel("für die ersten"), self.inkl, self.g_txt):
            gr.addWidget(w)
        gr.addStretch()
        f.addRow("", gr)
        self.g_an.toggled.connect(self._grund_an)
        self.einheit.currentTextChanged.connect(self._grund_an)
        self._grund_an()
        hint = QLabel("Pauschal = Festpreis. Stk/Std/Tag/km = Preis pro Einheit, die Menge gibst du in der Rechnung an.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8b93a1")
        f.addRow("", hint)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Speichern")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _grund_an(self, *_):
        e = list_combo_text(self.einheit)
        self.g_an.setEnabled(e != "Pauschal")
        an = self.g_an.isChecked() and e != "Pauschal"
        self.grund.setEnabled(an)
        self.inkl.setEnabled(an)
        self.g_txt.setText(f"{e}, danach der Preis pro {e}" if e != "Pauschal" else "")

    def save(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, "Name fehlt", "Bitte einen Namen eingeben.")
            return
        g = self.grund.value() if self.grund.isEnabled() else None
        self.pid = self.db.save_product(dict(grund=g, inkl=self.inkl.value() if g else None, name=self.name.text().strip(), details=self.details.text().strip(),
                                             einheit=list_combo_text(self.einheit), preis=self.preis.value()),
                                        self.pid)
        self.accept()


# ------------------------------------------------------------------ Rechnungs-PDFs importieren
class InvoiceImportDialog(QDialog):
    COLS = ["Datei", "Typ", "Nummer", "Datum", "Kunde (Rechnung)", "Kontakt in Quittly", "Betrag", "Positionen",
            "Status", "Bezahlt am", "Hinweis"]

    def __init__(self, db, files, parent=None, vor=None):
        """vor: {Pfad: (Ergebnis, Gelesen)} aus dem Importfenster – dann wird nicht doppelt gelesen."""
        super().__init__(parent)
        from .importer import parse_invoice_pdf
        self.db, self.importierte = db, []
        self.setWindowTitle("Bestehende Rechnungen importieren")
        self.resize(1250, 560)
        lay = QVBoxLayout(self)
        info = QLabel("Das Programm hat die PDFs ausgelesen. Bitte kurz prüfen: Nummer, Datum, Kunde und Betrag kannst "
                      "du direkt in der Tabelle korrigieren (Doppelklick), den Status pro Rechnung wählen. Das "
                      "Original-PDF wird unverändert übernommen. Tipp: Status „Offen“ lassen und danach "
                      "„Zahlungen abgleichen“ – dann kommt das Bezahlt-Datum aus dem Bankkonto.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(10, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)
        self.results = []
        for f in files:
            try:
                r = parse_invoice_pdf(f, db, *((vor or {}).get(str(f)) or ()))
            except Exception as e:
                r = dict(datei=f, fehler=str(e))
            self.results.append(r)
            self.add(r)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        self.btn = bb.addButton("Importieren", QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.do_import)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def add(self, r):
        t = self.table
        row = t.rowCount()
        t.insertRow(row)
        ro = lambda v: self._ro(SortItem(v))
        t.setItem(row, 0, ro(Path(r["datei"]).name))
        if r.get("fehler"):
            t.setItem(row, 10, ro("Konnte nicht gelesen werden: " + r["fehler"]))
            return
        if r["typ"] == "Mahnung":
            t.setItem(row, 1, ro("Mahnung"))
            t.setItem(row, 2, ro(r["nummer"]))
            t.setItem(row, 10, ro("Mahnung/Zahlungserinnerung – wird nicht importiert"))
            for c in range(t.columnCount()):
                if t.item(row, c):
                    t.item(row, c).setForeground(Qt.gray)
            return
        dup = self.db.one("SELECT 1 FROM documents WHERE typ=? AND nummer=?", (r["typ"], r["nummer"]))
        t.setItem(row, 1, ro(r["typ"]))
        t.setItem(row, 2, SortItem(r["nummer"]))
        t.setItem(row, 3, SortItem(iso_to_de(r["datum"])))
        t.setItem(row, 4, SortItem((r["empfaenger"] or "").split("\n")[0]))
        t.setCellWidget(row, 5, self.contact_combo(r))
        total = summe(r["items"])
        t.setItem(row, 6, SortItem(eur(total, False)))
        t.setItem(row, 7, ro(" | ".join(i["beschreibung"] for i in r["items"])[:70]))
        st = QComboBox()
        st.addItems(["Offen", "Bezahlt", "Storniert"] if r["typ"] == "Rechnung" else ["Gesendet", "Angenommen", "Abgelehnt"])
        st.setCurrentText("Offen" if r.get("storno_zu") or total < 0 else ("Bezahlt" if r["typ"] == "Rechnung" else "Gesendet"))
        t.setCellWidget(row, 8, st)
        de = date_edit(r["faellig"] or r["datum"])
        t.setCellWidget(row, 9, de)
        st.currentTextChanged.connect(lambda v, de=de: de.setEnabled(v == "Bezahlt"))
        de.setEnabled(st.currentText() == "Bezahlt")
        notes = list(r["warnungen"])
        if dup:
            notes.insert(0, "Schon vorhanden – wird übersprungen")
        t.setItem(row, 10, ro("; ".join(notes) or "OK"))
        if dup:
            for c in range(t.columnCount()):
                if t.item(row, c):
                    t.item(row, c).setForeground(Qt.gray)

    def contact_combo(self, r):
        from .importer import contact_from_address, match_contact
        cb = QComboBox()
        c = match_contact(self.db, r["empfaenger"])
        neu = contact_from_address(r["empfaenger"], r.get("kundennummer", ""))
        if c:
            cb.addItem(icon("haken", "#16a34a", 16), self.db.contact_label(c), ("link", c["id"]))
        if neu:
            label = neu["firma"] or neu["name"]
            cb.addItem(f"＋ Neu anlegen: {label}", ("new", neu))
        cb.addItem("— ohne Kontakt —", ("skip",))
        others = [k for k in self.db.contacts("Kunde") if not c or k["id"] != c["id"]]
        if others:
            cb.insertSeparator(cb.count())
            for k in others:
                cb.addItem(self.db.contact_label(k), ("link", k["id"]))
        if not c and neu:
            cb.setStyleSheet(f"QComboBox {{ background:{T.d('#fff7ed')}; border-color:{T.d('#fdba74')}; }}")
            cb.setToolTip("Dieser Kunde ist noch nicht in Quittly – wird beim Import angelegt (Daten prüfst du "
                          "im nächsten Schritt).")
        return cb

    @staticmethod
    def _ro(it):
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        return it

    def review_new_contacts(self):
        """Neue Kontakte vor dem Import gesammelt anzeigen und bearbeiten lassen."""
        news = {}
        for row, r in enumerate(self.results):
            w = self.table.cellWidget(row, 5)
            if w is None or r.get("fehler") or r.get("typ") == "Mahnung":
                continue
            choice = w.currentData()
            if choice and choice[0] == "new":
                key = (choice[1]["firma"] + "|" + choice[1]["name"]).lower()
                news.setdefault(key, dict(choice[1], _rows=[]))["_rows"].append(row)
        if not news:
            return {}
        rows = list(news.values())
        dlg = ReviewDialog("Neue Kontakte anlegen",
                           f"{len(rows)} Kunde(n) aus den Rechnungen sind noch nicht in Quittly. Bitte kurz prüfen "
                           "und ergänzen – angehakte werden angelegt, die anderen werden ohne Kontakt importiert.",
                           [("firma", "Firma", "text"), ("name", "Name", "text"), ("strasse", "Straße", "text"),
                            ("plz", "PLZ", "text"), ("ort", "Ort", "text"), ("email", "E-Mail", "text"),
                            ("telefon", "Telefon", "text")], rows, self, checked=True, ok_text="Anlegen && weiter")
        mapping = {}
        if dlg.exec():
            for r in dlg.result:
                data = {k: v for k, v in r.items() if not k.startswith("_")}
                data["kontaktart"] = "organisation" if data.get("firma") else "person"
                cid = self.db.save_contact(data)
                for row in r["_rows"]:
                    mapping[row] = ("link", cid)
        for c in rows:
            for row in c["_rows"]:
                mapping.setdefault(row, ("skip",))
        return mapping

    def do_import(self):
        from .importer import import_invoice
        contact_map = self.review_new_contacts()
        imported_items = []
        n = 0
        errors = []
        for row, r in enumerate(self.results):
            if r.get("fehler"):
                errors.append(f"{Path(r['datei']).name}: konnte nicht gelesen werden ({r['fehler']})")
                continue
            if r.get("typ") == "Mahnung":
                errors.append(f"{Path(r['datei']).name}: Mahnung – nicht importiert")
                continue
            r = dict(r)
            r["nummer"] = self.table.item(row, 2).text().strip()
            try:
                betrag = parse_amount(self.table.item(row, 6).text())
                if abs(betrag - summe(r["items"])) > 0.01:
                    r["items"] = [dict(beschreibung=f"Rechnung {r['nummer']} (importiert)", details="", menge=1.0,
                                       einheit="Pauschal", preis=betrag)]
            except ValueError:
                errors.append(f"{Path(r['datei']).name}: Betrag ungültig")
                continue
            try:
                r["datum"] = parse_date(self.table.item(row, 3).text())
            except ValueError:
                errors.append(f"{r['nummer']}: Datum ungültig")
                continue
            kunde = self.table.item(row, 4).text().strip()
            lines = (r["empfaenger"] or "").split("\n")
            r["empfaenger"] = "\n".join([kunde] + lines[1:]) if lines else kunde
            status = self.table.cellWidget(row, 8).currentText()
            bezahlt = self.table.cellWidget(row, 9).date().toString("yyyy-MM-dd")
            choice = contact_map.get(row) or self.table.cellWidget(row, 5).currentData()
            try:
                import_invoice(self.db, r, status, bezahlt, contact=choice)
                imported_items += r["items"]
                self.importierte.append(str(r["datei"]))
                n += 1
            except Exception as e:
                errors.append(f"{r['nummer'] or Path(r['datei']).name}: {e}")
        msg = f"{n} Dokument(e) importiert."
        if errors:
            msg += "\n\nNicht importiert:\n• " + "\n• ".join(errors)
        (QMessageBox.information if n else QMessageBox.warning)(self, "Import", msg)
        self.imported = n
        if imported_items:
            suggest_products(self.db, imported_items, self)
        self.accept()


# ------------------------------------------------------------------ Vorschläge prüfen (Kontakte, Produkte, Regeln)
class ReviewDialog(QDialog):
    """Tabelle mit Häkchen + bearbeitbaren Feldern. cols: [(schlüssel, titel, art)], art = 'text' oder Liste
    [(label, wert)] für ein Dropdown. rows: Liste von Dicts. Ergebnis: self.result = angehakte, bearbeitete Dicts."""

    def __init__(self, title, info, cols, rows, parent=None, checked=True, ok_text="Übernehmen"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(980, 460)
        self.cols, self.rows = cols, rows
        lay = QVBoxLayout(self)
        lb = QLabel(info)
        lb.setWordWrap(True)
        lay.addWidget(lb)
        self.table = QTableWidget(len(rows), len(cols) + 1)
        self.table.setHorizontalHeaderLabels([""] + [c[1] for c in cols])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 34)
        for r, row in enumerate(rows):
            chk = SortItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            chk.setCheckState(Qt.Checked if row.get("_checked", checked) else Qt.Unchecked)
            self.table.setItem(r, 0, chk)
            for c, (key, _t, kind) in enumerate(cols, start=1):
                if isinstance(kind, list):
                    cb = QComboBox()
                    for label, val in kind:
                        cb.addItem(label, val)
                    i = cb.findData(row.get(key))
                    cb.setCurrentIndex(max(i, 0))
                    self.table.setCellWidget(r, c, cb)
                else:
                    it = SortItem(str(row.get(key) if row.get(key) is not None else ""))
                    if kind == "ro":
                        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                        it.setForeground(QColor("#6b7280"))
                    self.table.setItem(r, c, it)
        for c in range(1, len(cols)):
            self.table.setColumnWidth(c, 150)
        lay.addWidget(self.table, 1)
        tip = QLabel("Felder per Doppelklick ändern. Nur angehakte Zeilen werden übernommen.")
        tip.setObjectName("hint")
        lay.addWidget(tip)
        bb = QHBoxLayout()
        b_all = QPushButton("Alle")
        b_all.clicked.connect(lambda: self._all(True))
        b_none = QPushButton("Keine")
        b_none.clicked.connect(lambda: self._all(False))
        bb.addWidget(b_all)
        bb.addWidget(b_none)
        bb.addStretch()
        ok = QPushButton(ok_text)
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        skip = QPushButton("Überspringen")
        skip.clicked.connect(self.reject)
        bb.addWidget(ok)
        bb.addWidget(skip)
        lay.addLayout(bb)
        self.result = []

    def _all(self, on):
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def accept(self):
        self.result = []
        for r, row in enumerate(self.rows):
            if self.table.item(r, 0).checkState() != Qt.Checked:
                continue
            out = dict(row)
            for c, (key, _t, kind) in enumerate(self.cols, start=1):
                if isinstance(kind, list):
                    out[key] = self.table.cellWidget(r, c).currentData()
                elif kind != "ro":
                    out[key] = self.table.item(r, c).text().strip()
            self.result.append(out)
        super().accept()


def suggest_products(db, items, parent):
    """Nach dem Rechnungsimport: Positionen, die es noch nicht als Produkt gibt, zum Übernehmen anbieten."""
    have = {p["name"].strip().lower() for p in db.products()}
    seen, rows = set(), []
    for it in items:
        name = (it["beschreibung"] or "").strip()
        if (not name or name.lower() in have or name.lower() in seen or "(importiert)" in name
                or name.lower().startswith(("rechnung", "storno"))):
            continue
        seen.add(name.lower())
        rows.append(dict(name=name, details=it.get("details") or "", einheit=it.get("einheit") or "Pauschal",
                         preis=f"{it['preis']:.2f}".replace(".", ",")))
    if not rows:
        return 0
    dlg = ReviewDialog("Neue Produkte gefunden",
                       f"In den importierten Rechnungen stehen {len(rows)} Position(en), die es noch nicht als Produkt "
                       "gibt. Als Produkt angelegt, kannst du sie in neuen Rechnungen mit einem Klick einfügen.",
                       [("name", "Produkt", "text"), ("details", "Details", "text"),
                        ("einheit", "Preisart", [(p, p) for p in PREISARTEN]), ("preis", "Preis €", "text")],
                       rows, parent, checked=True, ok_text="Angehakte als Produkte anlegen")
    n = 0
    if dlg.exec():
        for r in dlg.result:
            try:
                preis = parse_amount(r["preis"])
            except ValueError:
                preis = 0.0
            db.save_product(dict(name=r["name"], details=r["details"], einheit=r["einheit"], preis=preis))
            n += 1
    return n


def bank_followup_dialogs(db, booking_ids, parent):
    """Nach dem Bankimport: unbekannte Zahler als Kontakt anlegen, Regeln für wiederkehrende Ausgaben."""
    from .importer import bank_followups
    contacts, rules = bank_followups(db, booking_ids)
    if contacts:
        dlg = ReviewDialog("Unbekannte Zahler",
                           f"{len(contacts)} Zahler sind noch nicht in deinen Kontakten. Angehakte werden als Kunde "
                           "angelegt und den Zahlungen zugeordnet. (Privatpersonen, Paypal & Co. einfach weglassen.)",
                           [("name", "Name (aus der Bank)", "text"), ("firma", "Firma", "text"),
                            ("ort", "Ort", "text"), ("email", "E-Mail", "text"), ("n", "Zahlungen", "ro")],
                           [dict(c, firma="", ort="", email="", n=str(len(c["ids"]))) for c in contacts],
                           parent, checked=False, ok_text="Kontakte anlegen")
        if dlg.exec():
            for r in dlg.result:
                cid = db.save_contact(dict(r["felder"], name=r["name"], firma=r["firma"], ort=r["ort"],
                                           email=r["email"]))
                for bid in r["ids"]:
                    db.run("UPDATE bookings SET contact_id=? WHERE id=?", (cid, bid))
    if rules:
        kats = [(k["name"], k["id"]) for k in db.categories("A") if k["name"] != "Nicht zugeordnet"]
        dlg = ReviewDialog("Regeln vorschlagen",
                           "Diese Ausgaben kommen mehrmals vor und haben noch keine Kategorie. Wähle eine Kategorie – "
                           "Quittly ordnet sie (und alle künftigen) dann automatisch zu.",
                           [("muster", "Text enthält", "text"), ("kategorie_id", "Kategorie", kats),
                            ("anzahl", "Anzahl", "ro")],
                           [dict(r, kategorie_id=None, anzahl=str(r["anzahl"])) for r in rules],
                           parent, checked=False, ok_text="Regeln anlegen")
        if dlg.exec():
            for r in dlg.result:
                if r["muster"] and r["kategorie_id"]:
                    db.run("INSERT INTO rules(muster, art, kategorie_id) VALUES(?,?,?)",
                           (r["muster"], "A", r["kategorie_id"]))
            db.apply_rules()


# ------------------------------------------------------------------ Excel importieren
class ExcelImportDialog(QDialog):
    def __init__(self, db, path, parent=None):
        super().__init__(parent)
        from .importer import read_excel
        self.db = db
        self.setWindowTitle("Einnahmen/Ausgaben aus Excel importieren")
        self.resize(1150, 560)
        lay = QVBoxLayout(self)
        try:
            self.rows = read_excel(db, path)
        except Exception as e:
            self.rows = []
            QMessageBox.warning(self, "Datei nicht lesbar", str(e))
        ok = [r for r in self.rows if not r["fehler"] and "schon importiert – wird übersprungen" not in r["hinweis"]]
        info = QLabel(f"{len(self.rows)} Zeilen gefunden – {len(ok)} werden importiert. Rote Zeilen haben Fehler "
                      "und werden übersprungen (in Excel korrigieren und erneut importieren).")
        info.setWordWrap(True)
        lay.addWidget(info)
        cols = ["Zeile", "Art", "Datum", "Beschreibung", "Betrag", "Kategorie", "Kontakt", "Zahlung", "Beleg",
                "Hinweis"]
        t = QTableWidget(len(self.rows), len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(9, QHeaderView.Stretch)
        cats = {c["id"]: c["name"] for c in db.q("SELECT id, name FROM categories")}
        for i, r in enumerate(self.rows):
            d = r["daten"]
            vals = [str(r["zeile"]), {"E": "Einnahme", "A": "Ausgabe"}.get(d["art"], "?"), iso_to_de(d["datum"]),
                    d["beschreibung"], eur(d["betrag"]) if d["betrag"] is not None else "?",
                    cats.get(d["kategorie_id"], ""), r["kontakt"], d["zahlungsart"],
                    Path(r["beleg"]).name if r["beleg"] else "", "; ".join(r["fehler"] + r["hinweis"]) or "OK"]
            for c, v in enumerate(vals):
                it = SortItem(v)
                if r["fehler"]:
                    it.setBackground(QColor(T.d("#fee2e2")))
                    it.setForeground(Qt.darkRed)
                t.setItem(i, c, it)
        lay.addWidget(t, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        b = bb.addButton(f"{len(ok)} Buchungen importieren", QDialogButtonBox.AcceptRole)
        b.setEnabled(bool(ok))
        bb.accepted.connect(self.do_import)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def do_import(self):
        from .importer import import_excel_rows
        n = import_excel_rows(self.db, self.rows)
        QMessageBox.information(self, "Import fertig", f"{n} Buchungen importiert.")
        self.accept()


# ------------------------------------------------------------------ Vorlagen-Editor
class TemplateEditor(QDialog):
    """Vorlagen für Rechnungen/Angebote mit Live-Vorschau."""
    SAMPLE = [dict(beschreibung="Leistung vor Ort", details="Dienstleistung gemäß Vereinbarung",
                   menge=3, einheit="Std", preis=80.0),
              dict(beschreibung="Vor- und Nachbereitung", details="Planung, Abstimmung, Nachbearbeitung", menge=1,
                   einheit="Pauschal", preis=150.0)]

    def __init__(self, db, typ="Rechnung", parent=None, embedded=False):
        super().__init__(parent)
        if embedded:
            self.setWindowFlags(Qt.Widget)
        self.embedded, self.zum_editor = embedded, None
        from PySide6.QtCore import QTimer
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
        from PySide6.QtWidgets import QSplitter, QScrollArea
        self.db, self.typ = db, typ
        self.cur = None
        self.setWindowTitle("Vorlagen für Rechnungen & Angebote")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.resize(1500, 920)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self.preview)
        self._n = 0

        # links: Liste
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.typ_cb = QComboBox()
        self.typ_cb.addItems(["Rechnung", "Angebot"])
        self.typ_cb.setCurrentText(typ)
        self.typ_cb.currentTextChanged.connect(self.fill_list)
        ll.addWidget(self.typ_cb)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.load_current)
        ll.addWidget(self.list, 1)
        for text, fn in (("+ Neue Vorlage", self.new), ("Aus Rechnung …", self.aus_rechnung), ("Duplizieren", self.duplicate),
                         ("Als Standard", self.make_default), ("Löschen", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            ll.addWidget(b)

        # Mitte: Felder
        form_w = QWidget()
        fl = QVBoxLayout(form_w)

        def group(title):
            g = QGroupBox(title)
            f = QFormLayout(g)
            fl.addWidget(g)
            return f

        self.f = {}
        g1 = group("Allgemein")
        self.f["name"] = QLineEdit()
        self.f["titel"] = QLineEdit()
        g1.addRow("Name der Vorlage", self.f["name"])
        g1.addRow("Titel im Dokument", self.f["titel"])
        from .pdf_rechnung import STILE
        self.stil_cb = QComboBox()
        for key, label in STILE:
            self.stil_cb.addItem(label, key)
        self.stil_cb.currentIndexChanged.connect(lambda _: self.timer.start())
        self.b_layout = QPushButton("Layout bearbeiten …")
        self.b_layout.setToolTip("Elemente verschieben, hinzufügen, Schriften und Farben ändern")
        self.b_layout.clicked.connect(self.layout_bearbeiten)
        gr = QHBoxLayout()
        gr.addWidget(self.stil_cb, 1)
        g1.addRow(mit_i("Gestaltung", "layout"), gr)
        lz = QHBoxLayout()                       # eigene Zeile: sonst auf kleinen Bildschirmen abgeschnitten
        lz.addWidget(self.b_layout)
        lz.addStretch()
        g1.addRow("", lz)
        self.frei = ""
        cv = QVBoxLayout()
        cv.setSpacing(6)
        sw = QHBoxLayout()
        sw.setSpacing(4)
        from .tabs import _dot_icon
        self.tpl_swatches = []
        for nm, col in T.SCHEMES:
            b = QToolButton()
            b.setObjectName("tplSwatch")
            b.setCheckable(True)
            b.setIcon(_dot_icon(col))
            b.setIconSize(QSize(22, 22))
            b.setToolTip(nm)
            b.setProperty("farbe", col)
            b.clicked.connect(lambda _=False, c=col: self.set_tpl_color(c))
            sw.addWidget(b)
            self.tpl_swatches.append(b)
        sw.addStretch()
        cv.addLayout(sw)
        cr = QHBoxLayout()
        self.f["akzent"] = QLineEdit()
        self.f["akzent"].setMaximumWidth(110)
        self.f["akzent"].textChanged.connect(self.sync_swatches)
        b_prog = QPushButton("Wie Programm")
        b_prog.setToolTip("Rechnung folgt immer dem Farbschema von Quittly (Einstellungen → Darstellung & Anpassen)")
        b_prog.clicked.connect(lambda: self.set_tpl_color("programm"))
        b_logo = QPushButton("Aus Logo")
        b_logo.setToolTip("Hauptfarbe aus dem Logo übernehmen")
        b_logo.clicked.connect(self.color_from_logo)
        self.color_btn = QPushButton("Eigene …")
        self.color_btn.clicked.connect(self.pick_color)
        for w in (self.f["akzent"], b_prog, b_logo, self.color_btn):
            cr.addWidget(w)
        cr.addStretch()
        cv.addLayout(cr)
        g1.addRow("Farbschema", cv)
        lr = QHBoxLayout()
        self.f["logo_pfad"] = QLineEdit()
        self.f["logo_pfad"].setPlaceholderText("Logo aus Einstellungen → Firma")
        lb = QPushButton("Logo …")
        lb.clicked.connect(self.pick_logo)
        lr.addWidget(self.f["logo_pfad"], 1)
        lr.addWidget(lb)
        g1.addRow("Logo", lr)
        self.f["logo_breite"] = QDoubleSpinBox()
        self.f["logo_breite"].setRange(8, 60)
        self.f["logo_breite"].setSuffix(" mm")
        g1.addRow("Logo-Breite", self.f["logo_breite"])
        g2 = group("Kopf && Einleitung")
        self.f["anrede"] = QLineEdit()
        self.f["einleitung"] = QPlainTextEdit()
        g2.addRow("Anrede", self.f["anrede"])
        g2.addRow("Einleitung", self.f["einleitung"])
        g3 = group("Summen && Zahlung")
        self.f["kleinunternehmer_text"] = QPlainTextEdit()
        self.f["tage"] = QSpinBox()
        self.f["tage"].setRange(0, 365)
        self.f["tage"].setSuffix(" Tage")
        self.f["zahlungsbedingungen"] = QPlainTextEdit()
        self.f["zahlungshinweis"] = QPlainTextEdit()
        g3.addRow("Steuerhinweis", self.f["kleinunternehmer_text"])
        g3.addRow("Zahlungsziel / gültig", self.f["tage"])
        self.f["ohne_faellig"] = QCheckBox("Neue Rechnungen ohne Fälligkeitsdatum („sofort fällig“)")
        self.f["ohne_faellig"].setToolTip("Lässt sich in jeder Rechnung umstellen (Häkchen bei „Fällig am“).")
        self.f["ohne_faellig"].toggled.connect(lambda *_: self.timer.start())
        g3.addRow("", self.f["ohne_faellig"])
        g3.addRow("Zahlungsbedingungen\n{tage}", self.f["zahlungsbedingungen"])
        g3.addRow("Zahlungshinweis\n{faellig}", self.f["zahlungshinweis"])
        self.f["qr_code"] = QCheckBox("QR-Code zum Bezahlen auf Rechnungen drucken")
        self.f["qr_code"].setToolTip("Banking-Apps lesen den Code: Empfänger, IBAN, Betrag und Rechnungsnummer sind "
                                     "ausgefüllt. Braucht deine IBAN in den Firmendaten.")
        self.f["qr_code"].toggled.connect(lambda *_: self.timer.start())
        g3.addRow("", self.f["qr_code"])
        g4 = group("Schluss")
        self.f["schluss"] = QPlainTextEdit()
        self.f["gruss"] = QLineEdit()
        g4.addRow("Schlusstext\n{gueltig}", self.f["schluss"])
        g4.addRow("Grußformel", self.f["gruss"])
        fl.addStretch()
        for k, w in self.f.items():
            if isinstance(w, QPlainTextEdit):
                w.setMaximumHeight(62)
                w.textChanged.connect(self.timer.start)
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                w.valueChanged.connect(self.timer.start)
            elif isinstance(w, QCheckBox):
                pass
            else:
                w.textChanged.connect(self.timer.start)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(form_w)

        # rechts: Vorschau
        prev = QWidget()
        pl = QVBoxLayout(prev)
        pl.setContentsMargins(0, 0, 0, 0)
        self.pdfdoc = QPdfDocument(self)
        self.view = QPdfView()
        self.view.setDocument(self.pdfdoc)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # sonst blendet Qt den Balken endlos ein und aus
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        from .preview import PdfZoom
        self._zoom = PdfZoom(self.view, "vorlage", host=prev)
        ph = QHBoxLayout()
        ph.addWidget(QLabel("<b>Live-Vorschau</b> (Beispieldaten)"))
        ph.addWidget(self._zoom.bar, 1)
        pl.addLayout(ph)
        pl.addWidget(self.view, 1)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(scroll)
        split.addWidget(prev)
        split.setSizes([220, 560, 680])
        bb = QHBoxLayout()
        bb.addStretch()
        sv = QPushButton("Vorlage speichern")
        sv.setObjectName("primary")
        sv.clicked.connect(self.save)
        cl = QPushButton("Schließen")
        cl.clicked.connect(self.close_check)
        cl.setVisible(not embedded)
        bb.addWidget(sv)
        bb.addWidget(cl)
        lay = QVBoxLayout(self)
        lay.addWidget(split, 1)
        lay.addLayout(bb)
        self.fill_list()

    def fill_list(self, *_):
        self.list.blockSignals(True)
        self.list.clear()
        for t in self.db.templates(self.typ_cb.currentText()):
            it = QListWidgetItem(t["name"])
            if t["standard"]:
                it.setIcon(icon("stern", "#d97706", 16))
            it.setData(Qt.UserRole, t["id"])
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.list.setCurrentRow(0)

    def load_current(self, row):
        it = self.list.item(row)
        if not it:
            return
        self.cur = it.data(Qt.UserRole)
        t = self.db.template(self.cur, self.typ_cb.currentText())
        for k, w in self.f.items():
            w.blockSignals(True)
            v = t.get(k, "")
            if isinstance(w, QPlainTextEdit):
                w.setPlainText(str(v or "").replace("\\n", "\n"))
            elif isinstance(w, QSpinBox):
                w.setValue(int(v or 0))
            elif isinstance(w, QDoubleSpinBox):
                w.setValue(float(v or 17.6))
            elif isinstance(w, QCheckBox):
                w.setChecked(str(v) in ("1", "True", "true"))
            else:
                w.setText(str(v or ""))
            w.blockSignals(False)
        self.stil_cb.blockSignals(True)
        self.frei = t.get("layout") or ""
        i = self.stil_cb.findData("frei")
        if self.frei and i < 0:
            self.stil_cb.addItem("Eigenes Layout", "frei")
        elif not self.frei and i >= 0:
            self.stil_cb.removeItem(i)
        i = self.stil_cb.findData(t.get("stil") or "klassisch")
        self.stil_cb.setCurrentIndex(max(i, 0))
        self.stil_cb.blockSignals(False)
        self.sync_swatches()
        self.preview()

    def values(self):
        out = {}
        for k, w in self.f.items():
            if isinstance(w, QPlainTextEdit):
                out[k] = w.toPlainText().strip()
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                out[k] = w.value()
            elif isinstance(w, QCheckBox):
                out[k] = "1" if w.isChecked() else "0"
            else:
                out[k] = w.text().strip()
        out["stil"] = self.stil_cb.currentData() or "klassisch"
        out["layout"] = self.frei
        return out

    def layout_bearbeiten(self):
        """Freier Editor. Eine mitgelieferte Gestaltung wird dafür kopiert – die ursprüngliche Vorlage bleibt, wie sie ist."""
        from . import freilayout as F
        from .vorlageneditor import LayoutEditor
        v, typ = self.values(), self.typ_cb.currentText()
        if self.zum_editor:
            self.zum_editor(typ, self.cur, v)
            return
        tpl = dict(self.db.default_template(typ), **v)
        eigen = v["stil"] == "frei" and F.lesen(tpl)
        el = F.lesen(tpl) if eigen else F.aus_stil(tpl)
        name = v["name"] if eigen else f"{v['name']} (eigenes Layout)"
        dlg = LayoutEditor(self.db, typ, tpl, el, name, self)
        if not dlg.exec():
            return
        import json
        v.update(stil="frei", layout=json.dumps(dlg.layout_, ensure_ascii=False), akzent=dlg.tpl["akzent"])
        v.pop("name")
        self._zeige(self.db.save_template(typ, name, v, self.cur if eigen else None))

    def aus_rechnung(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Rechnung als Vorbild wählen", str(Path.home() / "Downloads"),
                                            "Rechnungen (*.pdf *.jpg *.jpeg *.png *.heic *.webp)")
        if not fn:
            return
        from .vorlagenimport import VorlageAusRechnung
        typ = self.typ_cb.currentText()
        try:
            dlg = VorlageAusRechnung(self.db, typ, self.db.template(None, typ), fn, self)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Vorlage nicht erstellt", f"Aus dieser Datei konnte Quittly keine Vorlage machen.\n{e}")
            return
        if dlg.exec():
            self._zeige(dlg.tid)

    def _zeige(self, tid):
        self.fill_list()
        for r in range(self.list.count()):
            if self.list.item(r).data(Qt.UserRole) == tid:
                self.list.setCurrentRow(r)

    def preview(self):
        import tempfile
        from .pdf_rechnung import render_pdf
        v = self.values()
        typ = self.typ_cb.currentText()
        from datetime import date
        today = date.today().isoformat()
        from datetime import timedelta as _td
        faellig = (date.today() + _td(days=int(v["tage"] or 0))).isoformat()
        if typ == "Rechnung" and v["ohne_faellig"] == "1":
            faellig = None
        doc = dict(typ=typ, nummer="", datum=today, faellig=faellig, lieferdatum=today,
                   empfaenger="Musterfirma GmbH\nMaria Muster\nHauptstraße 1\n4020 Linz\nÖsterreich",
                   betreff="", anrede=v["anrede"], einleitung=v["einleitung"], schluss=v["schluss"],
                   kundennummer="1001", _tpl=dict(self.db.default_template(typ), **v))
        self._n += 1
        path = Path(tempfile.gettempdir()) / f"fb_tpl_{id(self)}_{self._n % 2}.pdf"
        try:
            self.pdfdoc.close()
            render_pdf(self.db, doc, self.SAMPLE, path)
            load_pdf_copy(self.pdfdoc, path, self)
        except Exception as e:
            QMessageBox.warning(self, "Vorschau", str(e))

    def set_tpl_color(self, col):
        self.f["akzent"].setText(col)

    def sync_swatches(self, txt=""):
        cur = (self.f["akzent"].text() or "").strip().upper()
        for b in self.tpl_swatches:
            b.setChecked(b.property("farbe").upper() == cur)

    def color_from_logo(self):
        from PySide6.QtGui import QImage
        path = self.db.resolve(self.f["logo_pfad"].text().strip()) or self.db.resolve(self.db.setting("logo_pfad"))
        img = QImage(str(path)) if path else QImage()
        if img.isNull():
            QMessageBox.information(self, "Kein Logo", "Es ist noch kein Logo hinterlegt (Einstellungen → Firma).")
            return
        col = dominant_color(img)
        if not col:
            QMessageBox.information(self, "Keine Farbe gefunden", "Das Logo ist schwarz-weiß bzw. grau – wähle eine "
                                    "Farbe aus den Farbfeldern oder „Graphit“.")
            return
        self.set_tpl_color(col)

    def pick_color(self):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self.f["akzent"].text() or "#E74011"), self, "Akzentfarbe")
        if c.isValid():
            self.f["akzent"].setText(c.name())

    def pick_logo(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Logo wählen", "", "Bilder (*.png *.jpg *.jpeg)")
        if fn:
            from .imaging import ImageError, import_image
            try:
                self.f["logo_pfad"].setText(import_image(fn, self.db.data_dir / ("logo_" + Path(fn).stem)).name)
            except ImageError as e:
                QMessageBox.warning(self, "Bild nicht lesbar", str(e))

    def save(self):
        v = self.values()
        name = v.pop("name") or "Vorlage"
        self.cur = self.db.save_template(self.typ_cb.currentText(), name, v, self.cur)
        row = self.list.currentRow()
        self.fill_list()
        self.list.setCurrentRow(max(row, 0))

    def new(self):
        typ = self.typ_cb.currentText()
        self.cur = self.db.save_template(typ, f"Neue {typ}s-Vorlage", self.db.default_template(typ))
        self.fill_list()
        self.list.setCurrentRow(self.list.count() - 1)

    def duplicate(self):
        if not self.cur:
            return
        v = self.values()
        name = v.pop("name") + " (Kopie)"
        self.cur = self.db.save_template(self.typ_cb.currentText(), name, v)
        self.fill_list()
        self.list.setCurrentRow(self.list.count() - 1)

    def make_default(self):
        if self.cur:
            self.db.run("UPDATE templates SET standard=(id=?) WHERE typ=?", (self.cur, self.typ_cb.currentText()))
            self.fill_list()

    def delete(self):
        if not self.cur:
            return
        if self.list.count() <= 1:
            QMessageBox.information(self, "Nicht möglich", "Die letzte Vorlage kann nicht gelöscht werden.")
            return
        if QMessageBox.question(self, "Löschen?", "Diese Vorlage löschen? Bestehende Dokumente behalten ihr PDF.") \
                == QMessageBox.Yes:
            self.db.run("UPDATE documents SET vorlage_id=NULL WHERE vorlage_id=?", (self.cur,))
            self.db.run("DELETE FROM templates WHERE id=?", (self.cur,))
            if not self.db.one("SELECT 1 FROM templates WHERE typ=? AND standard=1", (self.typ_cb.currentText(),)):
                self.db.run("UPDATE templates SET standard=1 WHERE id=(SELECT MIN(id) FROM templates WHERE typ=?)",
                            (self.typ_cb.currentText(),))
            self.cur = None
            self.fill_list()

    def close_check(self):
        self.accept()


# ------------------------------------------------------------------ Fahrt
class MapDialog(QDialog):
    """Kartenfenster für eine Adresse (Kunde/Auftrag): Pin, Entfernung von der Startadresse, Fahrt anlegen."""

    def __init__(self, db, address, title, parent=None, contact_id=None, job_id=None):
        super().__init__(parent)
        from . import routemap
        self.db, self.address, self.contact_id, self.job_id = db, address, contact_id, job_id
        self.km = None
        self.setWindowTitle("Karte")
        self.resize(860, 620)
        v = QVBoxLayout(self)
        v.addWidget(DialogHeader("fahrten", "#0891B2", "Karte", address))
        card = QFrame()
        card.setObjectName("mapCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(0, 0, 0, 0)
        self.map = routemap.RouteMap(card)
        self.map.setMinimumHeight(420)
        cl.addWidget(self.map)
        v.addWidget(card, 1)
        self.info = QLabel("Adresse wird gesucht …")
        self.info.setObjectName("hint")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        self.btn_trip = QPushButton("+ Fahrt anlegen")
        self.btn_trip.clicked.connect(self.new_trip)
        gm = QPushButton("In Google Maps öffnen")
        gm.clicked.connect(self.open_gmaps)
        v.addWidget(dialog_footer([self.btn_trip, gm], None, None, "Schließen", self.reject))
        self.start = (db.setting("fahrt_start") or "").strip()
        addrs = [self.start, address] if self.start else [address]
        routemap.calculate(addrs, self._done, self._failed)

    def _done(self, res):
        try:
            names = [p[2] for p in res["points"]]
            if res.get("km") is None:
                p = res["points"][0]
                self.map.show_pin(p[0], p[1], p[2])
                self.info.setText(img("ort", T.accent()) + f"&nbsp; {names[0]}<br>Tipp: Unter Fahrtenbuch → Neue Fahrt die eigene Startadresse "
                                  "eintragen, dann zeigt die Karte hier auch Entfernung und Fahrzeit.")
                return
            self.km = round(res["km"], 1)
            self.map.show_route(res)
            m = int(round(res["minutes"]))
            dauer = f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"
            warn = (" · <span style='color:#b45309'>nur der Ort gefunden – Straße prüfen</span>"
                    if res.get("ungenau") else "")
            self.info.setText(f"<b>{self.km:.1f} km</b> (einfach) · ca. {dauer} von „{self.start}“".replace(".", ",", 1)
                              + "<br>" + img("ort", T.accent()) + f"&nbsp; {names[-1]}{warn}")
        except RuntimeError:
            pass

    def _failed(self, msg):
        try:
            self.info.setText(f"<span style='color:#dc2626'>{msg}</span>")
            self.map.set_empty_text("Adresse nicht gefunden")
        except RuntimeError:
            pass

    def open_gmaps(self):
        from urllib.parse import urlencode
        q = {"api": 1, "destination": self.address, "travelmode": "driving"}
        if self.start:
            q["origin"] = self.start
        QDesktopServices.openUrl(QUrl("https://www.google.com/maps/dir/?" + urlencode(q)))

    def new_trip(self):
        dlg = TripDialog(self.db, None, self, job_id=self.job_id, ziel=self.address, contact_id=self.contact_id,
                         km=self.km)
        if dlg.exec():
            self.info.setText(self.info.text() + "<br>" + img("haken", "#16a34a") + "&nbsp; Fahrt im Fahrtenbuch angelegt.")
            w = self.window().parent()
            if hasattr(w, "changed"):
                w.changed()


class TripDialog(QDialog):
    def __init__(self, db, tid=None, parent=None, job_id=None, ziel=None, contact_id=None, km=None):
        super().__init__(parent)
        from . import routemap
        self.rm = routemap
        self.db, self.tid = db, tid
        t = db.one("SELECT * FROM trips WHERE id=?", (tid,)) if tid else None
        self.job = job_combo(db, (t["job_id"] if t else None) or job_id)
        self.setWindowTitle("Fahrt bearbeiten" if t else "Neue Fahrt")
        self.resize(1180, 680)
        outer = QVBoxLayout(self)
        outer.addWidget(DialogHeader("fahrten", "#0891B2", "Fahrt bearbeiten" if t else "Neue Fahrt",
                                     "Adressen eingeben → „Route berechnen“ übernimmt die km. "
                                     "km können immer auch von Hand eingetragen werden."))
        body = QHBoxLayout()
        body.setSpacing(18)
        outer.addLayout(body, 1)
        left = QWidget()
        left.setFixedWidth(460)
        f = QFormLayout(left)
        f.setContentsMargins(0, 0, 0, 0)
        self.datum = date_edit(t["datum"] if t else None)
        self.start = QLineEdit(t["start"] if t else db.setting("fahrt_start"))
        self.start.setPlaceholderText("Straße Nr., PLZ Ort (z. B. Wohnadresse)")
        self.ziel = QLineEdit(t["ziel"] if t else (ziel or ""))
        self.ziel.setPlaceholderText("Straße Nr., PLZ Ort oder Location")
        self.ziel.returnPressed.connect(lambda: self.calc_route())
        self.zweck = QLineEdit(t["zweck"] if t else "")
        self.zweck.setPlaceholderText("z. B. Hochzeitsshooting Familie Huber")
        self.kontakt = QComboBox()
        fill_combo(self.kontakt, db.contacts("Kunde"), db.contact_label, t["contact_id"] if t else contact_id,
                   empty="— kein Kunde —")
        self.km = QDoubleSpinBox()
        self.km.setRange(0, 5000)
        self.km.setDecimals(1)
        self.km.setSuffix(" km")
        self.km.setValue(t["km"] if t else (km or 0))
        self.hz = QCheckBox("Hin- und Rückfahrt (km × 2)")
        self.hz.setChecked(bool(t["hin_zurueck"]) if t else True)
        self.satz = QDoubleSpinBox()
        self.satz.setRange(0, 5)
        self.satz.setDecimals(2)
        self.satz.setSuffix(" €/km")
        self.satz.setValue(t["satz"] if t else float(db.setting("km_satz", "0.50") or 0.5))
        self.notiz = QLineEdit(t["notiz"] if t else "")
        self.result = QLabel()
        self.result.setStyleSheet("font-weight:600; font-size:14px")
        self.satz_warn = QLabel("Mehr als das amtliche Kilometergeld (0,50 € pro km). Steuerlich zählt höchstens das amtliche.")
        self.satz_warn.setWordWrap(True)
        self.satz_warn.setStyleSheet(f"color:{T.d('#b45309')}")
        self.satz_warn.setVisible(self.satz.value() > 0.501)
        for w in (self.km, self.satz):
            w.valueChanged.connect(self.calc)
        self.hz.toggled.connect(self.calc)
        self.btn_route = QPushButton("  Route berechnen")
        self.btn_route.setIcon(icon("fahrten", "#ffffff", 16))
        self.btn_route.setObjectName("primary")
        self.btn_route.clicked.connect(lambda: self.calc_route())
        self.route_info = QLabel("")
        self.route_info.setObjectName("hint")
        self.route_info.setWordWrap(True)
        rr = QHBoxLayout()
        rr.addWidget(self.btn_route)
        gm = QPushButton("In Google Maps öffnen")
        gm.setToolTip("Route im Browser mit Google Maps vergleichen")
        gm.clicked.connect(self.open_gmaps)
        rr.addWidget(gm)
        rr.addStretch()
        self.trip_sugg = SuggestRow()
        self.form = f
        f.addRow("Datum", self.datum)
        f.addRow("", self.trip_sugg)
        f.addRow("Von", self.start)
        nr = QHBoxLayout()
        nr.setSpacing(6)
        nr.addWidget(self.ziel, 1)
        kb = QPushButton("Kundenadresse")
        kb.setToolTip("Adresse des gewählten Kunden als Ziel eintragen")
        kb.clicked.connect(self.use_customer_address)
        nr.addWidget(kb)
        f.addRow("Nach", nr)
        f.addRow("", rr)
        f.addRow("", self.route_info)
        f.addRow("Strecke (einfach)", self.km)
        hr = QHBoxLayout()
        hr.addWidget(self.hz)
        hr.addStretch()
        f.addRow("", hr)
        self.mehr = QCheckBox("Mehrere Fahrten")
        self.mehr.setToolTip("Gleiche Strecke öfter gefahren? Jede Fahrt bekommt ihr eigenes Datum und ihre eigene Notiz.")
        self.anzahl = QSpinBox()
        self.anzahl.setRange(2, 50)
        self.anzahl.setEnabled(False)
        self.ft = QTableWidget(0, 4)
        self.ft.setHorizontalHeaderLabels(["Datum", "km einfach", "×2", "Notiz"])
        self.ft.verticalHeader().setVisible(False)
        self.ft.verticalHeader().setDefaultSectionSize(36)
        self.ft.setSelectionMode(QAbstractItemView.NoSelection)
        self.ft.setFixedHeight(150)
        for c, w in ((0, 156), (1, 82), (2, 34)):
            self.ft.setColumnWidth(c, w)
        self.ft.horizontalHeader().setStretchLastSection(True)
        self.ft.horizontalHeaderItem(2).setToolTip("Hin- und Rückfahrt")
        self.ft.setVisible(False)
        self._vor = None
        if not t:                                   # nur beim Anlegen – jede Fahrt wird ein eigener Eintrag
            mr = QHBoxLayout()
            mr.addWidget(self.mehr)
            mr.addWidget(self.anzahl)
            mr.addStretch()
            f.addRow("", mr)
            f.addRow(self.ft)
            self.mehr.toggled.connect(self._mehr)
            self.anzahl.valueChanged.connect(self._zeilen)
            self.datum.dateChanged.connect(self._vorgabe)
            self.km.valueChanged.connect(self._vorgabe)
            self.hz.toggled.connect(self._vorgabe)
        f.addRow("Zweck", self.zweck)
        f.addRow("Kunde", self.kontakt)
        f.addRow("Kilometergeld", self.satz)
        f.addRow("Auftrag", self.job)
        f.addRow("Notiz", self.notiz)
        self.priv = check("brille", "Privat – zählt nicht als Betriebsausgabe")
        self.priv.setChecked(bool(t["privat"]) if t else db.include_private)
        if db.include_private or (t and t["privat"]):
            f.addRow("", self.priv)
        else:
            self.priv.setVisible(False)
        f.addRow("Absetzbar", self.result)
        f.addRow("", self.satz_warn)
        rolle = Rollflaeche(left)
        rolle.setFixedWidth(478)
        body.addWidget(rolle)
        card = QFrame()
        card.setObjectName("mapCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(0, 0, 0, 0)
        self.map = routemap.RouteMap(card)
        self.map.setMinimumSize(520, 440)
        cl.addWidget(self.map)
        body.addWidget(card, 1)
        outer.addWidget(dialog_footer([], "Speichern", self.save, "Abbrechen", self.reject, "#0891B2"))
        # Ziel-Vervollständigung aus früheren Fahrten
        from PySide6.QtWidgets import QCompleter
        prev = [r["ziel"] for r in db.q("SELECT ziel, COUNT(*) n FROM trips WHERE ziel<>'' GROUP BY ziel "
                                        "ORDER BY n DESC LIMIT 300")]
        for w in (self.ziel, self.start):
            c = QCompleter(prev, self)
            c.setCaseSensitivity(Qt.CaseInsensitive)
            c.setFilterMode(Qt.MatchContains)
            w.setCompleter(c)
        zc = QCompleter([r["zweck"] for r in db.q("SELECT DISTINCT zweck FROM trips WHERE zweck<>'' LIMIT 300")], self)
        zc.setCaseSensitivity(Qt.CaseInsensitive)
        zc.setFilterMode(Qt.MatchContains)
        self.zweck.setCompleter(zc)
        self._is_new = not t
        self.job.currentIndexChanged.connect(self.trip_suggestions)
        self.trip_suggestions()
        self.calc()
        if t and (t["start"] or "").strip() and (t["ziel"] or "").strip():
            QTimer.singleShot(150, lambda: self.calc_route(take_km=False))
        elif not t and ziel and self.start.text().strip():
            QTimer.singleShot(150, lambda: self.calc_route(take_km=not km))

    def trip_suggestions(self, *_):
        db = self.db
        items = []
        jid = self.job.currentData()
        if jid:
            j = db.job(jid)
            if j:
                items.append(("Aus Auftrag übernehmen", lambda _=False, j=j: self.take_job(j)))
        if self._is_new and not jid:
            for r in db.q("SELECT * FROM trips ORDER BY datum DESC, id DESC LIMIT 30"):
                if len(items) >= 3:
                    break
                if r["ziel"] and all(r["ziel"] not in x[0] for x in items):
                    items.append((f"Wie {iso_to_de(r['datum'])}: {r['ziel'][:28]}",
                                  lambda _=False, r=r: self.take_trip(r)))
        if self.tid and not self.hz.isChecked():       # bei „Hin- und Rückfahrt“ ist sie schon dabei
            items.append(("Rückfahrt anlegen", self.return_trip))
        self.trip_sugg.set_items(items)

    def take_job(self, j):
        if j["datum"]:
            y, m, d = map(int, j["datum"][:10].split("-"))
            self.datum.setDate(QDate(y, m, d))
        if not self.zweck.text().strip():
            self.zweck.setText(j["titel"] or "")
        if j["contact_id"]:
            i = self.kontakt.findData(j["contact_id"])
            if i >= 0:
                self.kontakt.setCurrentIndex(i)
        ort = (j["ort"] or "").strip()
        if not ort and j["contact_id"]:
            c = self.db.one("SELECT * FROM contacts WHERE id=?", (j["contact_id"],))
            if c:
                ort = ", ".join(x for x in ((c["strasse"] or "").strip(), f"{c['plz'] or ''} {c['ort'] or ''}".strip())
                                if x)
        if ort:
            self.ziel.setText(ort)
            if self.start.text().strip():
                self.calc_route()

    def take_trip(self, r):
        self.start.setText(r["start"] or self.start.text())
        self.ziel.setText(r["ziel"] or "")
        self.km.setValue(r["km"] or 0)
        self.hz.setChecked(bool(r["hin_zurueck"]))
        if not self.zweck.text().strip():
            self.zweck.setText(r["zweck"] or "")
        if r["contact_id"]:
            i = self.kontakt.findData(r["contact_id"])
            if i >= 0:
                self.kontakt.setCurrentIndex(i)

    def return_trip(self):
        """Rückfahrt als eigene Fahrt (z. B. wenn Hin- und Rückfahrt an verschiedenen Tagen waren)."""
        t = self.db.one("SELECT * FROM trips WHERE id=?", (self.tid,))
        if not t:
            return
        new = self.db.run("INSERT INTO trips(datum,start,ziel,zweck,contact_id,km,hin_zurueck,satz,notiz,job_id) "
                          "VALUES(?,?,?,?,?,?,0,?,?,?)",
                          (t["datum"], t["ziel"], t["start"], t["zweck"], t["contact_id"], t["km"], t["satz"],
                           "Rückfahrt", t["job_id"]))
        if t["hin_zurueck"]:
            self.hz.setChecked(False)
        self.save()
        TripDialog(self.db, new, self.parent()).exec()

    def open_gmaps(self):
        from urllib.parse import urlencode
        a, b = self.start.text().strip(), self.ziel.text().strip()
        QDesktopServices.openUrl(QUrl("https://www.google.com/maps/dir/?" + urlencode(
            {"api": 1, "origin": a, "destination": b, "travelmode": "driving"})))

    def use_customer_address(self):
        cid = self.kontakt.currentData()
        c = self.db.one("SELECT * FROM contacts WHERE id=?", (cid,)) if cid else None
        if not c or not ((c["strasse"] or "").strip() or (c["ort"] or "").strip()):
            QMessageBox.information(self, "Kundenadresse", "Bitte zuerst unten einen Kunden mit Adresse wählen.")
            return
        self.ziel.setText(", ".join(x for x in ((c["strasse"] or "").strip(),
                                                 f"{c['plz'] or ''} {c['ort'] or ''}".strip()) if x))
        self.calc_route()

    def calc_route(self, take_km=True):
        a, b = self.start.text().strip(), self.ziel.text().strip()
        if not a or not b:
            self.route_info.setText("Bitte „Von“ und „Nach“ ausfüllen.")
            return
        self.btn_route.setEnabled(False)
        self.btn_route.setText("  Berechne …")
        self.route_info.setText("Adressen werden gesucht …")

        def done(res):
            try:
                self._route_done(res, take_km)
            except RuntimeError:            # Fenster inzwischen geschlossen
                pass

        def failed(msg):
            try:
                self.btn_route.setEnabled(True)
                self.btn_route.setText("  Route berechnen")
                self.route_info.setText(f"<span style='color:#dc2626'>{msg}</span>")
                self.map.clear()
            except RuntimeError:
                pass
        self.rm.calculate([a, b], done, failed)

    def _route_done(self, res, take_km):
        if True:
            self.btn_route.setEnabled(True)
            self.btn_route.setText("  Route berechnen")
            km = round(res["km"], 1)
            names = [self.rm.short_name(p[2]) for p in res["points"]]
            if take_km is not False:
                self.km.setValue(km)
                note = img("haken", "#16a34a") + f"&nbsp; {km:.1f} km übernommen".replace(".", ",")
            else:
                note = f"Route: {km:.1f} km (gespeichert: {self.km.value():.1f} km)".replace(".", ",")
            warn = ("<br><span style='color:#b45309'>Achtung: Straße nicht gefunden, nur der Ort: "
                    + ", ".join(res.get("ungenau", [])) + " – km bitte prüfen.</span>") if res.get("ungenau") else ""
            if km > 250:
                warn += ("<br><span style='color:#b45309'>Achtung: Ungewöhnlich weit – stimmen die Adressen? Namen wie "
                         "„Arbeit“ oder „Kinderarzt“ findet die Karte oft woanders. Am besten Straße, PLZ und Ort "
                         "eingeben.</span>")
            self.route_info.setText(f"{note}<br>A: {names[0]}<br>B: {names[-1]}{warn}")
            self.map.show_route(res)

    # ------------------------------------------------ Mehrere Fahrten auf einmal
    def _mehr(self, an):
        self.anzahl.setEnabled(an)
        if an:
            self._vor = None
            self.ft.setRowCount(0)
            self._zeilen()
            self.ft.cellWidget(0, 3).setText(self.notiz.text())
        elif self.ft.rowCount():
            self.notiz.setText(self.ft.cellWidget(0, 3).text())
            self.datum.setDate(self.ft.cellWidget(0, 0).date())
        self.ft.setVisible(an)
        self.form.setRowVisible(self.datum, not an)
        self.form.setRowVisible(self.notiz, not an)
        self.calc()

    def _zeilen(self, *_):
        if not self.mehr.isChecked():
            return
        n = self.anzahl.value()
        while self.ft.rowCount() > n:
            self.ft.removeRow(self.ft.rowCount() - 1)
        while self.ft.rowCount() < n:
            r = self.ft.rowCount()
            self.ft.insertRow(r)
            d = date_edit()
            d.setDate(self.datum.date())
            km = QDoubleSpinBox()
            km.setRange(0, 5000)
            km.setDecimals(1)
            km.setButtonSymbols(QDoubleSpinBox.NoButtons)
            km.setValue(self.km.value())
            km.valueChanged.connect(self.calc)
            hz = QCheckBox()
            hz.setToolTip("Hin- und Rückfahrt")
            hz.setChecked(self.hz.isChecked())
            hz.toggled.connect(self.calc)
            no = QLineEdit()
            no.setPlaceholderText("Notiz")
            for c, w in enumerate((d, km, hz, no)):
                self.ft.setCellWidget(r, c, w)
        self._vor = (self.datum.date(), self.km.value(), self.hz.isChecked())
        self.calc()

    def _vorgabe(self, *_):
        """Datum, Strecke oder Hin/Zurück oben geändert: in alle Zeilen, die noch den alten Vorschlag haben."""
        neu = (self.datum.date(), self.km.value(), self.hz.isChecked())
        alt, self._vor = self._vor, neu
        if not self.mehr.isChecked() or alt is None:
            return
        for r in range(self.ft.rowCount()):
            d, km, hz = (self.ft.cellWidget(r, c) for c in range(3))
            if neu[0] != alt[0] and d.date() == alt[0]:
                d.setDate(neu[0])
            if neu[1] != alt[1] and km.value() == alt[1]:
                km.setValue(neu[1])
            if neu[2] != alt[2] and hz.isChecked() == alt[2]:
                hz.setChecked(neu[2])
        self.calc()

    def fahrten(self):
        """[(Datum, km einfach, hin/zurück, Notiz)] – eine oder mehrere."""
        if not self.mehr.isChecked():
            return [(self.datum.date().toString("yyyy-MM-dd"), self.km.value(), self.hz.isChecked(),
                     self.notiz.text().strip())]
        out = []
        for r in range(self.ft.rowCount()):
            d, km, hz, no = (self.ft.cellWidget(r, c) for c in range(4))
            out.append((d.date().toString("yyyy-MM-dd"), km.value(), hz.isChecked(), no.text().strip()))
        return out

    def calc(self, *_):
        if self.mehr.isChecked():
            fa = self.fahrten()
            km = sum(k * (2 if h else 1) for _d, k, h, _n in fa)
            self.result.setText(f"{len(fa)} Fahrten, {km:.1f} km × {eur(self.satz.value())} = "
                                f"{eur(km * self.satz.value())}".replace(".", ",", 1))
            return
        km = self.km.value() * (2 if self.hz.isChecked() else 1)
        self.result.setText(f"{f'{km:.1f}'.replace('.', ',')} km × {eur(self.satz.value())} = {eur(km * self.satz.value())}")
        self.satz_warn.setVisible(self.satz.value() > 0.501)

    def save(self):
        fahrten = self.fahrten()
        if any(k <= 0 for _d, k, _h, _n in fahrten):
            QMessageBox.warning(self, "Kilometer fehlen", "Bitte bei jeder Fahrt die Kilometer eintragen."
                                if len(fahrten) > 1 else "Bitte die Kilometer eintragen.")
            return
        if not self.zweck.text().strip() and not getattr(self, "_zweck_ok", False):
            if QMessageBox.question(self, "Zweck fehlt", "Ohne Zweck speichern?\n\nFürs Finanzamt sollte im "
                                    "Fahrtenbuch stehen, warum du gefahren bist – du kannst ihn auch später "
                                    "ergänzen.") != QMessageBox.Yes:
                return
            self._zweck_ok = True
        zeilen = [[d, self.start.text().strip(), self.ziel.text().strip(), self.zweck.text().strip(),
                   self.kontakt.currentData(), km, int(hz), self.satz.value(), notiz, int(self.priv.isChecked())]
                  for d, km, hz, notiz in fahrten]
        cols = "datum,start,ziel,zweck,contact_id,km,hin_zurueck,satz,notiz,privat"
        if self.tid:
            self.db.run(f"UPDATE trips SET {', '.join(c + '=?' for c in cols.split(','))} WHERE id=?", zeilen[0] + [self.tid])
            self.tids = [self.tid]
        else:
            self.tids = [self.db.run(f"INSERT INTO trips({cols}) VALUES({','.join('?' * 10)})", z) for z in zeilen]
            self.tid = self.tids[0]
        for i in self.tids:
            self.db.set_job("trips", i, self.job.currentData())
        if self.start.text().strip():
            self.db.set_setting("fahrt_start", self.start.text().strip())
        self.accept()


# ------------------------------------------------------------------ Mahnung
class ReminderDialog(QDialog):
    def __init__(self, db, doc, parent=None):
        super().__init__(parent)
        self.db, self.doc = db, doc
        self.path = None
        prev = db.q("SELECT * FROM reminders WHERE document_id=? ORDER BY stufe", (doc["id"],))
        stufe = min(len(prev) + 1, 3)
        titel = db.setting(f"mahnung_titel_{stufe}")
        self.setWindowTitle(f"{titel} zu {doc['nummer']}")
        self.resize(520, 300)
        f = QFormLayout(self)
        info = QLabel(f"<b>{doc['nummer']}</b> vom {iso_to_de(doc['datum'])} – {eur(db.document_total(doc['id']))}<br>"
                      + (f"Bisher: {', '.join(db.setting('mahnung_titel_' + str(r['stufe'])) + ' am ' + iso_to_de(r['datum']) for r in prev)}"
                         if prev else "Noch keine Erinnerung verschickt."))
        info.setWordWrap(True)
        f.addRow(info)
        self.frist = QSpinBox()
        self.frist.setRange(1, 60)
        self.frist.setValue(7 if stufe == 1 else 5)
        self.frist.setSuffix(" Tage")
        self.gebuehr = money_spin(1000)
        f.addRow("Stufe", QLabel(f"<b>{titel}</b>"))
        f.addRow("Neue Zahlungsfrist", self.frist)
        f.addRow("Mahnspesen (optional)", self.gebuehr)
        f.addRow(QLabel("Die Texte der Stufen änderst du unter Einstellungen → Buchhaltung & Texte → Rechnungen, den E-Mail-Text unter „Mail“."))
        bb = QDialogButtonBox()
        b1 = bb.addButton("Erstellen && PDF öffnen", QDialogButtonBox.AcceptRole)
        b2 = bb.addButton("Erstellen && per E-Mail senden", QDialogButtonBox.ActionRole)
        bb.addButton("Abbrechen", QDialogButtonBox.RejectRole)
        b1.clicked.connect(lambda: self.go(False))
        b2.clicked.connect(lambda: self.go(True))
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def go(self, mail):
        from . import docops
        _, self.path = docops.create_reminder(self.db, self.doc, self.frist.value(), self.gebuehr.value())
        if mail:
            send_document_mail(self.db, self.doc, self, attachment=self.path, reminder=True)
        else:
            open_file(self.path)
        self.accept()


# ------------------------------------------------------------------ Jahresabschluss
class YearEndDialog(QDialog):
    def __init__(self, db, backup, year, parent=None):
        super().__init__(parent)
        self.db, self.backup = db, backup
        self.setWindowTitle("Jahresabschluss")
        self.resize(760, 560)
        lay = QVBoxLayout(self)
        r = QHBoxLayout()
        r.addWidget(QLabel("Jahr:"))
        self.year = QComboBox()
        for y in db.years():
            self.year.addItem(str(y), y)
        i = self.year.findData(year or datetime.now().year - 1)
        self.year.setCurrentIndex(max(i, 0))
        self.year.currentIndexChanged.connect(self.check)
        r.addWidget(self.year)
        r.addStretch()
        lay.addLayout(r)
        lay.addWidget(QLabel("<b>Checkliste</b> – grün ist erledigt. Orange solltest du dir vorher ansehen, ein Klick führt dich hin:"))
        self.ziel = None
        self.list = QListWidget()
        self.list.itemClicked.connect(self._hin)
        lay.addWidget(self.list, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        lbl = QLabel("„Abschluss erstellen“ legt im Datenordner unter Jahresabschluss/<Jahr> ab: "
                     "E1a-Übersicht (PDF), Anlagenverzeichnis und Fahrtenbuch, alle Buchungen als Excel, das ZIP für die "
                     "Steuerberatung (mit allen Belegen und Rechnungen) und eine Kopie der Datenbank. Das ist dein Paket für die "
                     "Steuererklärung bzw. die 7-jährige Aufbewahrung.")
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color:#6b7280")
        lay.addWidget(lbl)
        bb = QDialogButtonBox()
        self.btn = bb.addButton("Abschluss erstellen", QDialogButtonBox.AcceptRole)
        bb.addButton("Schließen", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.check()

    def check(self):
        from . import abgleich
        db, y = self.db, self.year.currentData()
        self.list.clear()

        def item(ok, text, ziel=None):
            it = QListWidgetItem(icon("haken" if ok else "warnung", "#15803d" if ok else "#b45309", 18),
                                 text + ("   →" if ziel and not ok else ""))
            it.setData(Qt.UserRole, ziel if not ok else None)
            it.setForeground(QColor("#15803d") if ok else QColor("#b45309"))
            self.list.addItem(it)

        with db.only_business():
            rows = db.bookings(year=y)
        una = [b for b in rows if (b["kat_name"] or "Nicht zugeordnet") == "Nicht zugeordnet"]
        item(not una, f"{len(una)} Buchung(en) ohne Kategorie" if una else "Alle Buchungen haben eine Kategorie",
             ("buchungen", "offen"))
        nobel = [b for b in rows if b["art"] == "A" and not b["n_belege"] and not (b["kat_name"] or "").startswith(("Privat", "Storno"))]
        item(not nobel, f"{len(nobel)} Ausgabe(n) ohne Beleg" if nobel else "Alle Ausgaben haben einen Beleg",
             ("buchungen", "ohne_beleg"))
        offen = [d for d in db.documents("Rechnung") if (d["datum"] or "").startswith(str(y))
                 and db.effective_status(d) in ("Offen", "Überfällig", "Entwurf")]
        st = [db.effective_status(d) for d in offen]
        item(not offen, f"{len(offen)} Rechnung(en) aus {y} offen oder Entwurf" if offen else "Keine offenen Rechnungen",
             ("rechnung", max(st, key=st.count) if st else None))
        props = [p for p in abgleich.proposals(db) if p["art"] in abgleich.ART_ZAHLUNG]
        item(not props, f"{len(props)} Zahlung(en) noch nicht abgeglichen" if props else "Zahlungen abgeglichen", ("abgleich", None))
        dopp = [p for p in abgleich.proposals(db) if p["art"] == abgleich.ART_DOPPELT]
        if dopp:
            item(False, f"{len(dopp)} Buchung(en) vermutlich doppelt (Abo + Bankumsatz)", ("abgleich", None))
        from . import nummern as N
        nf = N.laden(db, "Rechnung")
        nums = sorted(N.vergeben(db, "Rechnung", nf, y)) if nf["neu"] else []
        gaps = [n for n in range(nums[0], nums[-1]) if n not in nums] if nums else []
        item(not gaps, "Lücken in der Rechnungsnummerierung: " + ", ".join(N.bauen(nf, y, n) for n in gaps[:12]) if gaps
             else "Rechnungsnummern lückenlos", ("rechnung", None))
        with db.only_business():
            s = db.summary(y)
        done = db.setting(f"abschluss_{y}")
        self.summary.setText(f"<b>{y}:</b> Einnahmen {eur(s['einnahmen'])} · Ausgaben {eur(s['ausgaben'])} · "
                             f"<b>Gewinn {eur(s['gewinn'])}</b>"
                             + (f"<br>Abschluss bereits erstellt am {iso_to_de(done)} – erneut erstellen überschreibt ihn."
                                if done else ""))

    def _hin(self, it):
        if it.data(Qt.UserRole):
            self.ziel = tuple(it.data(Qt.UserRole))
            self.reject()

    def go(self):
        from . import export
        db, y = self.db, self.year.currentData()
        folder = db.data_dir / "Jahresabschluss" / str(y)
        folder.mkdir(parents=True, exist_ok=True)
        export.export_pdf(db, y, folder / f"Jahresuebersicht_{y}.pdf")
        export.export_excel(db, y, folder / f"Buchungen_{y}.xlsx")
        export.export_steuerberater_zip(db, f"{y}-01-01", f"{y}-12-31", folder / f"Steuerberatung_{y}.zip")
        self.backup.run(force=True)
        import sqlite3
        dst = sqlite3.connect(folder / f"Datenbank_Stand_{datetime.now():%Y-%m-%d}.db")
        db.con.backup(dst)
        dst.close()
        db.set_setting(f"abschluss_{y}", datetime.now().date().isoformat())
        open_file(folder)
        self.accept()


# ------------------------------------------------------------------ Umstieg von sevdesk
class SevdeskImportDialog(QDialog):
    """sevdesk-Export „Buchungsstapel und Belegbilder“ (DATEV-ZIP) einlesen – mit Vorschau."""

    def __init__(self, db, parent=None, fn=None):
        super().__init__(parent)

        def button(text, fn):
            b = QPushButton(text)
            b.clicked.connect(fn)
            return b

        def hint(text):
            l = QLabel(text)
            l.setWordWrap(True)
            l.setObjectName("hint")
            return l
        self.db = db
        self.exp = None
        self.setWindowTitle("Von sevdesk umsteigen")
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        t = QLabel("<h3>Daten aus sevdesk übernehmen</h3>"
                   "So bekommst du die Datei: in sevdesk <b>Buchhaltung → Export → DATEV</b>, Zeitraum "
                   "<b>ganzes Jahr</b>, Art <b>„Buchungsstapel und Belegbilder“</b>. Heraus kommt eine ZIP-Datei "
                   "(„BITTE-ENTPACKEN_Buchungsstapel…zip“) – die einfach hier auswählen, <b>nicht</b> entpacken.")
        t.setWordWrap(True)
        lay.addWidget(t)
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText("sevdesk-ZIP wählen …")
        row.addWidget(self.path, 1)
        row.addWidget(button("Datei wählen …", self.pick))
        lay.addLayout(row)
        self.info = QLabel()
        self.info.setObjectName("infoCard")
        self.info.setWordWrap(True)
        self.info.setMargin(10)
        lay.addWidget(self.info)
        self.box = QGroupBox("Was soll übernommen werden?")
        bl = QVBoxLayout(self.box)
        self.c_kont = QCheckBox("Kontakte (Kunden und Lieferanten)")
        self.c_re = QCheckBox("Rechnungen – mit Original-PDF, bezahlte werden als bezahlt markiert")
        self.c_bu = QCheckBox("Einnahmen und Ausgaben (aus den Zahlungen)")
        self.c_bel = QCheckBox("Belege an die Ausgaben hängen")
        self.c_ohne = QCheckBox("Auch Zahlungen ohne Beleg (z. B. SVS, Kartenzahlungen)")
        for c in (self.c_kont, self.c_re, self.c_bu, self.c_bel, self.c_ohne):
            c.setChecked(True)
            bl.addWidget(c)
        self.c_bu.toggled.connect(lambda on: (self.c_bel.setEnabled(on), self.c_ohne.setEnabled(on)))
        bl.addWidget(hint("Abschreibungen aus sevdesk werden nicht übernommen – Quittly rechnet sie selbst "
                          "(Reiter Equipment). Schon vorhandene Einträge werden erkannt und nicht doppelt angelegt."))
        lay.addWidget(self.box)
        lay.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok)
        self.ok.setText("Übernehmen")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.run)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.box.setEnabled(False)
        self.ok.setEnabled(False)
        self.info.setVisible(False)
        if fn:
            self.load(fn)

    def pick(self):
        fn, _ = QFileDialog.getOpenFileName(self, "sevdesk-Export wählen", str(Path.home() / "Downloads"),
                                            "ZIP-Datei (*.zip)")
        if fn:
            self.load(fn)

    def load(self, fn):
        from .sevdesk import SevdeskExport
        if self.exp:
            self.exp.cleanup()
            self.exp = None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.exp = SevdeskExport(fn)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Konnte nicht gelesen werden",
                                f"{e}\n\nBitte den DATEV-Export „Buchungsstapel und Belegbilder“ aus sevdesk wählen.")
            return
        QApplication.restoreOverrideCursor()
        self.path.setText(fn)
        s = self.exp.summary()
        self.info.setText(
            f"<b>Gefunden ({self.exp.year}):</b><br>"
            f"• {s['kunden']} Kunden und {s['lieferanten']} Lieferanten<br>"
            f"• {s['rechnungen']} Rechnungen ({s['rechnungen_pdf']} mit PDF)<br>"
            f"• {s['zahlungen']} Zahlungen (Einnahmen und Ausgaben)<br>"
            f"• {s['belege']} Belege ({s['belege_datei']} mit Datei)"
            + (f"<br><span style='color:#6b7280'>{s['uebersprungen']} Buchung(en) werden übersprungen "
               f"(z. B. Abschreibungen)</span>" if s["uebersprungen"] else ""))
        self.info.setVisible(True)
        self.box.setEnabled(True)
        self.ok.setEnabled(True)

    def run(self):
        if not self.exp:
            return
        try:
            self.db.backup_db("vor-sevdesk-import") if hasattr(self.db, "backup_db") else None
        except Exception:
            pass
        merge = {}
        if self.c_bu.isChecked():
            found = self.exp.find_existing(self.db)
            if found:
                rows = []
                for i, b in found:
                    pmt = self.exp.payments[i]
                    rows.append(dict(_i=i, _bid=b["id"],
                                     sev=f"{iso_to_de(pmt['datum'])} · {'+' if pmt['art'] == 'E' else '−'}"
                                         f"{eur(pmt['betrag'])} · {(pmt['name'] or pmt['text'])[:45]}",
                                     qu=f"{iso_to_de(b['datum'])} · {(b['beschreibung'] or '')[:45]} · "
                                        f"{b['kat_name'] or 'ohne Kategorie'}"))
                dlg = ReviewDialog(
                    "Schon vorhandene Buchungen",
                    f"{len(rows)} Zahlung(en) aus sevdesk gibt es offenbar schon in Quittly (z. B. aus dem "
                    "Bankimport) – gleicher Betrag, Datum ±2 Tage.\n\nAngehakt = „Ist dieselbe“: Quittly legt "
                    "keine neue Buchung an, sondern hängt den Beleg an die vorhandene und ergänzt Kategorie, "
                    "Kontakt und Rechnung. Nicht angehakt = wird zusätzlich neu angelegt.",
                    [("sev", "Aus sevdesk", "ro"), ("qu", "Schon in Quittly", "ro")], rows, self,
                    ok_text="Weiter")
                dlg.table.setColumnWidth(1, 400)
                if dlg.exec():
                    merge = {r["_i"]: r["_bid"] for r in dlg.result}
                elif QMessageBox.question(self, "Alle neu anlegen?",
                                          "Ohne Zuordnung werden alle diese Zahlungen zusätzlich neu angelegt und "
                                          "sind dann doppelt. Trotzdem fortfahren?") != QMessageBox.Yes:
                    return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            stat, notes = self.exp.run(self.db, kontakte=self.c_kont.isChecked(), rechnungen=self.c_re.isChecked(),
                                       buchungen=self.c_bu.isChecked(), belege=self.c_bel.isChecked(),
                                       ohne_beleg=self.c_ohne.isChecked(), merge=merge)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Import fehlgeschlagen", str(e))
            return
        QApplication.restoreOverrideCursor()
        self.year = self.exp.year
        msg = (f"Übernommen: {stat['kontakte']} Kontakte, {stat['rechnungen']} Rechnungen, "
               f"{stat['buchungen']} Einnahmen/Ausgaben, {stat['belege']} Belege.\n"
               + (f"{stat['zusammengefuehrt']} vorhandene Buchung(en) ergänzt (Beleg, Kategorie …).\n"
                  if stat.get("zusammengefuehrt") else "") +
               f"{stat['verknuepft']} Rechnung(en) mit ihrer Zahlung verknüpft.")
        if stat["doppelt"]:
            msg += f"\n{stat['doppelt']} Eintrag/Einträge waren schon vorhanden und wurden übersprungen."
        msg += ("\n\nTipp: Unter „Buchungen“ auf „Noch zuordnen“ klicken und die restlichen "
                "Kategorien vergeben. Geräte aus sevdesk unter „Equipment“ anlegen, damit die Abschreibung stimmt.")
        if notes:
            msg += "\n\nHinweise:\n" + "\n".join(notes[:10])
        QMessageBox.information(self, "Fertig", msg)
        if getattr(self.exp, "imported_items", None):
            suggest_products(self.db, self.exp.imported_items, self)
        self.exp.cleanup()
        self.exp = None
        self.accept()

    def reject(self):
        if self.exp:
            self.exp.cleanup()
        super().reject()


# ------------------------------------------------------------------ Ersteinrichtung
class SetupDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Willkommen bei Quittly")
        self.resize(560, 520)
        f = QFormLayout(self)
        t = QLabel("<h2>Willkommen!</h2>Kurz einrichten – alles lässt sich später unter "
                   "<b>Einstellungen</b> ändern.")
        t.setWordWrap(True)
        f.addRow(t)
        self.firma = QLineEdit()
        self.firma.setPlaceholderText("z. B. DJ Max Mustermann")
        self.name = QLineEdit()
        self.strasse, self.plz, self.ort = QLineEdit(), QLineEdit(), QLineEdit()
        self.email, self.tel, self.iban, self.bic, self.bank = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.stnr = QLineEdit()
        from .core import BRANCHEN
        self.branche = QComboBox()
        self.branche.addItems(BRANCHEN)
        self.branche.setToolTip("Bestimmt die Vorschläge für Auftragsarten, Packlisten und Fragebogen")
        f.addRow("Ich arbeite als", self.branche)
        f.addRow("Firmen-/Markenname", self.firma)
        f.addRow("Dein Name *", self.name)
        f.addRow("Straße", self.strasse)
        pr = QHBoxLayout()
        self.plz.setMaximumWidth(80)
        pr.addWidget(self.plz)
        pr.addWidget(self.ort)
        f.addRow("PLZ / Ort", pr)
        f.addRow("E-Mail", self.email)
        f.addRow("Telefon", self.tel)
        f.addRow("Steuernummer", self.stnr)
        f.addRow("Bank", self.bank)
        f.addRow("IBAN", self.iban)
        f.addRow("BIC", self.bic)
        lr = QHBoxLayout()
        self.logo = QLineEdit()
        self.logo.setPlaceholderText("optional – erscheint auf Rechnungen")
        b = QPushButton("Logo wählen …")
        b.clicked.connect(self.pick)
        lr.addWidget(self.logo, 1)
        lr.addWidget(b)
        f.addRow("Logo", lr)
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.button(QDialogButtonBox.Ok).setText("Los geht's")
        bb.accepted.connect(self.save)
        rb = push("wiederholen", "Ich habe eine Sicherung – wiederherstellen …")
        rb.setToolTip("Neuer PC oder Neuinstallation: Sicherungs-ZIP (Quittly_JJJJ-MM-TT.zip) wählen "
                      "und alles auf diesen Stand bringen")
        rb.clicked.connect(self.restore)
        sb = QPushButton("Von sevdesk umsteigen …")
        sb.setToolTip("Kontakte, Rechnungen, Einnahmen, Ausgaben und Belege aus dem sevdesk-Export "
                      "(DATEV „Buchungsstapel und Belegbilder“) übernehmen")
        sb.clicked.connect(self.sevdesk)
        row = QHBoxLayout()
        row.addWidget(rb)
        row.addWidget(sb)
        row.addStretch()
        row.addWidget(bb)
        f.addRow(row)
        self.restore_zip = None
        self.sevdesk_zip = None

    def sevdesk(self):
        fn, _ = QFileDialog.getOpenFileName(self, "sevdesk-Export wählen", str(Path.home() / "Downloads"),
                                            "ZIP-Datei (*.zip)")
        if not fn:
            return
        self.sevdesk_zip = fn
        if self.name.text().strip():              # schon eingetragene Firmendaten mitspeichern
            self.save()
        else:                                     # Firmendaten stehen nicht im Export – später in den Einstellungen
            self.accept()

    def restore(self):
        from .backup import BackupManager
        start = str(Path(self.backup_dir)) if getattr(self, "backup_dir", None) else ""
        fn, _ = QFileDialog.getOpenFileName(self, "Sicherung wählen (Quittly_JJJJ-MM-TT.zip)", start,
                                            "Quittly-Sicherung (*.zip)")
        if not fn:
            return
        if not BackupManager.is_backup_zip(fn):
            QMessageBox.warning(self, "Keine Sicherung",
                                "Diese ZIP-Datei ist keine Quittly-Sicherung. Gesucht wird eine Datei wie "
                                "„Quittly_2026-12-15.zip“ aus deinem Backup-Ordner.")
            return
        if QMessageBox.question(self, "Wiederherstellen?",
                                f"Alle Daten auf den Stand dieser Sicherung bringen?\n\n{Path(fn).name}") != QMessageBox.Yes:
            return
        self.restore_zip = fn
        self.accept()

    def pick(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Logo wählen", "", "Bilder (*.png *.jpg *.jpeg)")
        if fn:
            self.logo.setText(fn)

    def accept(self):
        try:
            self.db.apply_branche(self.branche.currentText(), replace=True)
        except Exception:
            pass
        super().accept()

    def save(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, "Name fehlt", "Bitte zumindest deinen Namen eintragen.")
            return
        own = self.db.own_contact()
        data = {k: own[k] or "" for k in own.keys()}
        data.update(typ="Eigene", firma=self.firma.text().strip(), name=self.name.text().strip(),
                    strasse=self.strasse.text().strip(), plz=self.plz.text().strip(), ort=self.ort.text().strip(),
                    email=self.email.text().strip(), telefon=self.tel.text().strip(), iban=self.iban.text().strip(),
                    bic=self.bic.text().strip(), bank=self.bank.text().strip(), steuernummer=self.stnr.text().strip())
        self.db.save_contact(data, own["id"])
        self.db.set_setting("firmenname", data["firma"] or data["name"])
        if self.logo.text().strip() and Path(self.logo.text().strip()).exists():
            from .imaging import ImageError, import_image
            try:
                self.db.set_setting("logo_pfad", import_image(self.logo.text().strip(), self.db.data_dir / "logo").name)
            except ImageError as e:
                QMessageBox.warning(self, "Logo nicht lesbar", str(e) + "\nDu kannst es später in den Einstellungen setzen.")
        self.accept()


# ------------------------------------------------------------------ Importieren (ein Fenster für alles)
class _DropZone(QFrame):
    def __init__(self, on_files, on_click):
        super().__init__()
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(150)
        self.on_files, self.on_click = on_files, on_click
        v = QVBoxLayout(self)
        v.setAlignment(Qt.AlignCenter)
        ic = QLabel()
        ic.setPixmap(icon("import", "#64748b", 34).pixmap(34, 34))
        ic.setAlignment(Qt.AlignCenter)
        t = QLabel("<b>Datei hierher ziehen</b>")
        t.setAlignment(Qt.AlignCenter)
        s = QLabel(f"oder <span style='color:{T.d('#2563eb')};font-weight:600'>Datei auswählen …</span>")
        s.setAlignment(Qt.AlignCenter)
        for w in (ic, t, s):
            v.addWidget(w)

    def _hover(self, on):
        self.setProperty("hover", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hover(True)

    def dragLeaveEvent(self, e):
        self._hover(False)

    def dropEvent(self, e):
        self._hover(False)
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files:
            self.on_files(files)

    def mousePressEvent(self, e):
        self.on_click()


# ------------------------------------------------------------------ Einheitlicher Aufbau der Detailfenster
class DialogHeader(QWidget):
    """Kopf eines Detailfensters: Icon in Bereichsfarbe · Titel · Untertitel · Status rechts."""

    def __init__(self, icon_key, color, title, sub="", parent=None, hilfe=None):
        super().__init__(parent)
        self.setObjectName("dlgHead")
        col = T.c(color)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 8)
        h.setSpacing(14)
        ic = QLabel()
        ic.setObjectName("dlgIcon")
        ic.setFixedSize(44, 44)
        ic.setAlignment(Qt.AlignCenter)
        c = QColor(col)
        tint = QColor(c)
        tint.setAlpha(40 if T.dark() else 30)
        ic.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},{0.22 if T.dark() else 0.12}); "
                         "border-radius: 11px;")
        ic.setPixmap(icon(icon_key, col, 24).pixmap(24, 24))
        h.addWidget(ic)
        v = QVBoxLayout()
        v.setSpacing(1)
        self.title = QLabel(title)
        self.title.setObjectName("dlgTitle")
        self.sub = QLabel(sub)
        self.sub.setObjectName("dlgSub")
        if hilfe:
            tr = QHBoxLayout()
            tr.setSpacing(6)
            tr.addWidget(self.title)
            tr.addWidget(InfoKnopf(hilfe))
            tr.addStretch()
            v.addLayout(tr)
        else:
            v.addWidget(self.title)
        v.addWidget(self.sub)
        h.addLayout(v, 1)
        self.badge = QLabel()
        self.badge.setVisible(False)
        h.addWidget(self.badge, 0, Qt.AlignTop)

    def set_text(self, title=None, sub=None):
        if title is not None:
            self.title.setText(title)
        if sub is not None:
            self.sub.setText(sub)

    def set_badge(self, text, bg=None, fg=None):
        if not text:
            self.badge.setVisible(False)
            return
        bg = T.d(bg or "#f3f4f6")
        fg = T.d(fg or "#374151")
        self.badge.setText(f"●  {text}")
        self.badge.setStyleSheet(f"background:{bg}; color:{fg}; border-radius: 12px; padding: 4px 12px; "
                                 "font-weight: 600;")
        self.badge.setVisible(True)


def area_tabs(tabwidget, color):
    """Moderne Reiter in Bereichsfarbe (aktiver Reiter unterstrichen)."""
    col = T.c(color)
    tabwidget.setDocumentMode(True)
    tabwidget.setStyleSheet(f"QTabBar::tab:selected {{ color: {col}; border-bottom: 3px solid {col}; }}")
    tabwidget.tabBar().setDrawBase(False)
    tabwidget.tabBar().setExpanding(False)


def dialog_footer(left=(), save_text="Speichern", on_save=None, cancel_text="Abbrechen", on_cancel=None, color=None):
    """Fußzeile: Zusatzknöpfe links, Abbrechen + Speichern immer rechts unten."""
    w = QFrame()
    w.setObjectName("dlgFoot")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 12, 0, 0)
    for b in left:
        h.addWidget(b)
    h.addStretch()
    if on_cancel:
        c = QPushButton(cancel_text)
        c.clicked.connect(on_cancel)
        h.addWidget(c)
    if on_save:
        s = QPushButton(save_text)
        s.setObjectName("primary")
        if color:
            col = T.c(color)
            s.setStyleSheet(f"QPushButton {{ background: {col}; border-color: {col}; color: white; }}")
        s.clicked.connect(on_save)
        s.setDefault(True)
        h.addWidget(s)
        w.save_btn = s
    return w


# ------------------------------------------------------------------ Anpassbare Listen („Anpassen …“)
class Einbettbar:
    """Fenster, das auch als Teil einer Seite laufen kann (Einstellungen → Auswahllisten)."""
    eingebettet = False
    gespeichert = False
    nur_fenster = ()            # Titel und Knöpfe, die es nur im eigenen Fenster gibt

    def einbetten(self):
        self.eingebettet = True
        self.setWindowFlags(Qt.Widget)
        self.setObjectName("eingebettet")
        self.setStyleSheet("#eingebettet { background: transparent; }")
        for w in self.nur_fenster:
            w.hide()
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.basis = self.stand()
        return self

    def geaendert(self):
        return self.stand() != self.basis

    def sichern(self):
        """Speichern; False, wenn etwas nicht passt (Hinweis wurde angezeigt)."""
        self.gespeichert = False
        self.save()
        return self.gespeichert

    def accept(self):
        self.gespeichert = True
        if not self.eingebettet:
            super().accept()

    def reject(self):
        if not self.eingebettet:
            super().reject()


class ListEditDialog(Einbettbar, QDialog):
    """Kleine Liste zum Hinzufügen, Umbenennen, Sortieren und Entfernen (z. B. Auftragsart, Einheiten)."""

    def __init__(self, db, key, parent=None):
        super().__init__(parent)
        from .core import LISTEN
        self.db, self.key = db, key
        self.renames = {}
        self.setWindowTitle(f"{LISTEN.get(key, key)} anpassen")
        self.resize(420, 480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        t = QLabel(LISTEN.get(key, key))
        t.setObjectName("dlgTitle")
        lay.addWidget(t)
        self.nur_fenster = [t]
        h = QLabel("Doppelklick zum Umbenennen. Schon verwendete Einträge werden beim Umbenennen überall mitgeändert.")
        h.setObjectName("dlgSub")
        h.setWordWrap(True)
        lay.addWidget(h)
        row = QHBoxLayout()
        self.lst = QListWidget()
        self.lst.setObjectName("packList")
        for v in db.liste(key):
            self._add(v)
        self.lst.itemChanged.connect(self._changed)
        row.addWidget(self.lst, 1)
        col = QVBoxLayout()
        for text, fn in (("+ Neu", self.new), ("Umbenennen", self.rename), ("▲ Nach oben", lambda: self.move(-1)),
                         ("▼ Nach unten", lambda: self.move(1)), ("Entfernen", self.remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            if text == "Entfernen":
                b.setObjectName("danger")
            col.addWidget(b)
        col.addStretch()
        from .core import BRANCHEN, LISTEN_STANDARD
        if key in LISTEN_STANDARD:
            b = QPushButton("Standard ergänzen")
            b.setToolTip("Fehlende Standard-Einträge wieder zur Liste hinzufügen")
            b.clicked.connect(lambda *_: self.preset())
        else:
            b = QToolButton()
            b.setText("Vorschläge ▾")
            b.setPopupMode(QToolButton.InstantPopup)
            b.setToolTip("Fehlende Vorschläge einer Branche zur Liste hinzufügen")
            pm = QMenu(b)
            for br in BRANCHEN:
                pm.addAction(f"Vorschläge für {amp(br)}" + ("  (deine Branche)" if br == db.branche() else ""),
                             lambda br=br: self.preset(br))
            b.setMenu(pm)
        col.addWidget(b)
        row.addLayout(col)
        lay.addLayout(row, 1)
        ft = dialog_footer([], "Speichern", self.save, "Abbrechen", self.reject)
        lay.addWidget(ft)
        self.nur_fenster.append(ft)

    def stand(self):
        return [self.lst.item(i).text().strip() for i in range(self.lst.count())]

    def _add(self, text):
        it = QListWidgetItem(text)
        it.setFlags(it.flags() | Qt.ItemIsEditable)
        it.setData(Qt.UserRole, text)
        self.lst.addItem(it)
        return it

    def _changed(self, it):
        old, new = it.data(Qt.UserRole), it.text().strip()
        if old and new and old != new:
            first = next((k for k, v in self.renames.items() if v == old), old)
            self.renames[first] = new
            self.lst.blockSignals(True)
            it.setData(Qt.UserRole, new)
            self.lst.blockSignals(False)

    def new(self):
        it = self._add("Neuer Eintrag")
        it.setData(Qt.UserRole, "")
        self.lst.setCurrentItem(it)
        self.lst.editItem(it)

    def rename(self):
        it = self.lst.currentItem()
        if it:
            self.lst.editItem(it)

    def move(self, d):
        r = self.lst.currentRow()
        if r < 0 or not 0 <= r + d < self.lst.count():
            return
        it = self.lst.takeItem(r)
        self.lst.insertItem(r + d, it)
        self.lst.setCurrentRow(r + d)

    def remove(self):
        r = self.lst.currentRow()
        if r >= 0:
            self.lst.takeItem(r)

    def preset(self, branche=None):
        from .core import BRANCHEN_LISTEN, LISTEN_STANDARD
        std = LISTEN_STANDARD.get(self.key)
        branche = branche or self.db.branche()
        have = {self.lst.item(i).text() for i in range(self.lst.count())}
        neu = [v for v in (std or BRANCHEN_LISTEN[branche].get(self.key, [])) if v not in have]
        for v in neu:
            self._add(v)
        if neu:
            self.lst.scrollToBottom()
            QMessageBox.information(self, "Vorschläge", f"{len(neu)} Eintrag/Einträge hinzugefügt: "
                                    + ", ".join(neu) + ".")
        else:
            QMessageBox.information(self, "Vorschläge", ("Alle Standard-Einträge" if std else f"Alle Vorschläge für {branche}")
                                    + " stehen schon in der Liste. "
                                    "Eigene Einträge legst du mit „+ Neu“ an.")

    def save(self):
        vals, seen = [], set()
        for i in range(self.lst.count()):
            v = self.lst.item(i).text().strip()
            if v and v not in seen:
                vals.append(v)
                seen.add(v)
        if not vals:
            QMessageBox.information(self, "Leer", "Mindestens ein Eintrag wird gebraucht.")
            return
        self.db.save_liste(self.key, vals, {o: n for o, n in self.renames.items() if o and o != n})
        self.accept()


ANPASSEN = "Anpassen …"


def fill_zahlungsart(cb, db, current):
    """Zahlungsarten (Bank, Bar und eigene); unten steht „Anpassen …“."""
    from .auswahllisten import ZahlungsartenDialog
    _fill_combo_anpassen(cb, [x["name"] for x in db.zahlungsarten()], current,
                         lambda: ZahlungsartenDialog(db, cb.window()).exec(),
                         lambda last: fill_zahlungsart(cb, db, last))


def fill_list_combo(cb, db, key, current=None, leer=False):
    """Combo mit einer anpassbaren Liste füllen; unten steht „Anpassen …“."""
    _fill_combo_anpassen(cb, ([""] if leer else []) + list(db.liste(key)), current,
                         lambda: ListEditDialog(db, key, cb.window()).exec(),
                         lambda last: fill_list_combo(cb, db, key, last, leer))


def _fill_combo_anpassen(cb, vals, current, bearbeiten, neu_fuellen):
    cb.blockSignals(True)
    cb.clear()
    if current and current not in vals:
        vals.append(current)
    cb.addItems(vals)
    cb.insertSeparator(cb.count())
    cb.addItem(icon("einstellungen", "#6b7280", 14), ANPASSEN)
    if current:
        if cb.isEditable():
            cb.setEditText(current)
        cb.setCurrentText(current)
    cb.blockSignals(False)
    if not getattr(cb, "_anpassen", False):
        cb._anpassen = True
        cb._last = cb.currentText()

        def chosen(i):
            if cb.itemText(i) == ANPASSEN:
                last = cb._last
                if bearbeiten():
                    neu_fuellen(last)
                else:
                    cb.blockSignals(True)
                    cb.setCurrentText(last)
                    cb.blockSignals(False)
            else:
                cb._last = cb.itemText(i)
        cb.activated.connect(chosen)


def list_combo_text(cb):
    t = cb.currentText().strip()
    return "" if t == ANPASSEN else t


class PackVorlagenDialog(Einbettbar, QDialog):
    """Packlisten-Vorlagen: links die Vorlagen, rechts die Gegenstände (eine Zeile = ein Gegenstand)."""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.data = {k: list(v) for k, v in db.liste("packvorlagen").items()}
        self.setWindowTitle("Packlisten-Vorlagen")
        self.resize(640, 500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        t = QLabel("Packlisten-Vorlagen")
        t.setObjectName("dlgTitle")
        lay.addWidget(t)
        self.nur_fenster = [t]
        row = QHBoxLayout()
        left = QVBoxLayout()
        self.lst = QListWidget()
        self.lst.addItems(list(self.data))
        self.lst.currentTextChanged.connect(self.show_tpl)
        left.addWidget(self.lst, 1)
        br = QHBoxLayout()
        for text, fn in (("+ Neu", self.new), ("Umbenennen", self.rename), ("Entfernen", self.remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            br.addWidget(b)
        left.addLayout(br)
        row.addLayout(left, 2)
        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Gegenstände</b> (eine Zeile = ein Gegenstand)"))
        self.items = QPlainTextEdit()
        self.items.textChanged.connect(self.store)
        right.addWidget(self.items, 1)
        row.addLayout(right, 3)
        lay.addLayout(row, 1)
        ft = dialog_footer([], "Speichern", self.save, "Abbrechen", self.reject)
        lay.addWidget(ft)
        self.nur_fenster.append(ft)
        self._cur = None
        if self.lst.count():
            self.lst.setCurrentRow(0)

    def stand(self):
        return [(k, list(v)) for k, v in self.data.items()]

    def show_tpl(self, name):
        self._cur = None
        self.items.setPlainText("\n".join(self.data.get(name, [])))
        self._cur = name or None

    def store(self):
        if self._cur:
            self.data[self._cur] = [l.strip() for l in self.items.toPlainText().splitlines() if l.strip()]

    def new(self):
        name, ok = QInputDialog.getText(self, "Neue Vorlage", "Name der Vorlage:")
        name = (name or "").strip()
        if ok and name and name not in self.data:
            self.data[name] = []
            self.lst.addItem(name)
            self.lst.setCurrentRow(self.lst.count() - 1)

    def rename(self):
        it = self.lst.currentItem()
        if not it:
            return
        name, ok = QInputDialog.getText(self, "Umbenennen", "Neuer Name:", text=it.text())
        name = (name or "").strip()
        if ok and name and name not in self.data:
            self.data = {(name if k == it.text() else k): v for k, v in self.data.items()}
            self._cur = name
            it.setText(name)

    def remove(self):
        it = self.lst.currentItem()
        if it:
            self.data.pop(it.text(), None)
            self._cur = None
            self.lst.takeItem(self.lst.row(it))

    def save(self):
        self.store()
        self.db.save_liste("packvorlagen", self.data)
        self.accept()


# ------------------------------------------------------------------ Export mit frei wählbarem Zeitraum
class ExportDialog(QDialog):
    """Ein Fenster für alles: links auswählen was, rechts Zeitraum und Format."""
    KINDS = [("eur", "rechnung", "Einnahmen-Ausgaben-Rechnung",
              "Übersicht nach Kategorien und alle Buchungen. In der Excel-Datei zusätzlich Equipment (Abschreibung) und "
              "Fahrtenbuch."),
             ("e1a", "haken", "Steuererklärung (E1a)", "Beträge je Kennzahl zum Abtippen in FinanzOnline."),
             ("belege", "clip", "Nur Belege", "ZIP mit allen Belegen und Rechnungs-PDFs im Zeitraum."),
             ("abschluss", "abschluss", "Abschluss & Steuerberatung",
              "Alles in einem Paket: Excel (inkl. Equipment und Fahrtenbuch), PDF, E1a-Hilfe, alle Belege und Rechnungen. "
              "Bei „Ganzes Jahr“ prüft Quittly vorher mit einer Checkliste, ob noch etwas fehlt, und legt den Abschluss im "
              "Datenordner ab (7 Jahre aufbewahren). Bei einem anderen Zeitraum bekommst du gleich das ZIP.")]

    def __init__(self, main, kind="eur"):
        super().__init__(main)
        from datetime import date as _d
        self.main, self.db = main, main.db
        self.setWindowTitle("Exportieren & Abschluss")
        self.resize(860, 500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.addWidget(DialogHeader("export", "#2563eb", "Exportieren & Abschluss",
                                   "Links auswählen, rechts den Zeitraum festlegen"))
        body = QHBoxLayout()
        body.setSpacing(18)
        self.kind = QListWidget()
        self.kind.setFixedWidth(285)
        self.kind.setIconSize(QSize(20, 20))
        self.kind.setSpacing(2)
        for k, ic, t, _s in self.KINDS:
            it = QListWidgetItem(icon(ic, "#2563eb", 20), t)
            it.setData(Qt.UserRole, k)
            it.setSizeHint(QSize(0, 42))
            self.kind.addItem(it)
        self.kind.itemDoubleClicked.connect(lambda *_: self.run())
        body.addWidget(self.kind)
        right = QVBoxLayout()
        self.kind_hint = QLabel()
        self.kind_hint.setWordWrap(True)
        self.kind_hint.setMinimumHeight(40)
        self.kind_hint.setAlignment(Qt.AlignTop)
        right.addWidget(self.kind_hint)
        self.form_w = QWidget()
        f = QFormLayout(self.form_w)
        f.setContentsMargins(0, 0, 0, 0)
        years = sorted(set(self.db.years()) | {_d.today().year}, reverse=True)
        self.jahr = QComboBox()
        for y in years:
            self.jahr.addItem(str(y), y)
        self.jahr.setCurrentIndex(max(self.jahr.findData(main.year() or _d.today().year), 0))
        self.preset = QComboBox()
        self.preset.addItem("Ganzes Jahr", ("jahr", 0))
        for q in range(1, 5):
            self.preset.addItem(f"{q}. Quartal", ("q", q))
        self.preset.addItem("1. Halbjahr", ("h", 1))
        self.preset.addItem("2. Halbjahr", ("h", 2))
        for m, mn in enumerate(["Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
                                "Oktober", "November", "Dezember"], start=1):
            self.preset.addItem(mn, ("m", m))
        self.preset.addItem("Alle Jahre", ("alle", 0))
        self.preset.addItem("Eigener Zeitraum …", ("frei", 0))
        zr = QHBoxLayout()
        zr.setSpacing(8)
        zr.addWidget(self.jahr)
        zr.addWidget(self.preset, 1)
        f.addRow("Zeitraum", zr)
        dr = QHBoxLayout()
        dr.setSpacing(8)
        self.von = date_edit()
        self.bis = date_edit()
        dr.addWidget(QLabel("von"))
        dr.addWidget(self.von)
        dr.addWidget(QLabel("bis"))
        dr.addWidget(self.bis)
        dr.addStretch()
        f.addRow("", dr)
        self.fmt = QComboBox()
        self.fmt.addItems(["PDF", "Excel"])
        f.addRow("Format", self.fmt)
        self.fmt_lbl = f.labelForField(self.fmt)
        right.addWidget(self.form_w)
        self.preview = QLabel()
        self.preview.setObjectName("infoCard")
        self.preview.setMargin(10)
        self.preview.setWordWrap(True)
        right.addWidget(self.preview)
        right.addStretch()
        body.addLayout(right, 1)
        lay.addLayout(body, 1)
        folder = QPushButton(" Datenordner öffnen")
        folder.setIcon(icon("ordner", "#374151", 16))
        folder.clicked.connect(lambda: open_file(self.db.data_dir))
        foot = dialog_footer([folder], "Exportieren …", self.run, "Schließen", self.reject)
        self.go_btn = foot.save_btn
        lay.addWidget(foot)
        self.apply_preset()
        self.preset.currentIndexChanged.connect(self.apply_preset)
        self.jahr.currentIndexChanged.connect(self.apply_preset)
        self.von.dateChanged.connect(self.update_preview)
        self.bis.dateChanged.connect(self.update_preview)
        self.kind.currentRowChanged.connect(self.update_hint)
        self.kind.setCurrentRow(max([k[0] for k in self.KINDS].index(kind) if kind in [k[0] for k in self.KINDS] else 0, 0))
        self.update_preview()

    def current(self):
        it = self.kind.currentItem()
        return it.data(Qt.UserRole) if it else "eur"

    def apply_preset(self, *_):
        from datetime import date as _d, timedelta
        art, v = self.preset.currentData()
        y = self.jahr.currentData()
        self.jahr.setEnabled(art not in ("alle", "frei"))
        if art == "jahr":
            a, b = _d(y, 1, 1), _d(y, 12, 31)
        elif art == "q":
            a = _d(y, 3 * v - 2, 1)
            b = (_d(y + 1, 1, 1) if v == 4 else _d(y, 3 * v + 1, 1)) - timedelta(days=1)
        elif art == "h":
            a, b = (_d(y, 1, 1), _d(y, 6, 30)) if v == 1 else (_d(y, 7, 1), _d(y, 12, 31))
        elif art == "m":
            a = _d(y, v, 1)
            b = (_d(y + 1, 1, 1) if v == 12 else _d(y, v + 1, 1)) - timedelta(days=1)
        elif art == "alle":
            ys = [int(x) for x in self.db.years()] or [y]
            a, b = _d(min(ys), 1, 1), _d(max(ys), 12, 31)
        else:
            return
        self.von.setDate(QDate(a.year, a.month, a.day))
        self.bis.setDate(QDate(b.year, b.month, b.day))

    def update_hint(self, *_):
        k = self.current()
        self.kind_hint.setText(next(x[3] for x in self.KINDS if x[0] == k))
        self.fmt.setVisible(k == "eur")
        self.fmt_lbl.setVisible(k == "eur")
        self.go_btn.setText("Checkliste öffnen …" if self.jahresabschluss() else "Exportieren …")

    def jahresabschluss(self):
        return self.current() == "abschluss" and self.preset.currentData()[0] == "jahr"

    def period(self):
        return self.von.date().toString("yyyy-MM-dd"), self.bis.date().toString("yyyy-MM-dd")

    def update_preview(self, *_):
        self.go_btn.setText("Checkliste öffnen …" if self.jahresabschluss() else "Exportieren …")
        von, bis = self.period()
        if von > bis:
            self.preview.setText("Das Von-Datum liegt nach dem Bis-Datum.")
            return
        with self.db.only_business():
            s = self.db.period_summary(von, bis)
        self.preview.setText(f"<b>{iso_to_de(von)} – {iso_to_de(bis)}</b><br>Einnahmen {eur(s['einnahmen'])} · "
                             f"Ausgaben {eur(s['ausgaben'])} · <b>Gewinn {eur(s['gewinn'])}</b><br>"
                             f"{len(s['rows'])} Buchungen")

    def run(self):
        from . import export
        k = self.current()
        if self.jahresabschluss():
            dlg = YearEndDialog(self.db, self.main.backup, self.jahr.currentData(), self)
            dlg.exec()
            if dlg.ziel:                         # Punkt der Checkliste angeklickt: gleich dorthin
                self.reject()
                self.main.fill_years(select=dlg.year.currentData())
                self.main.go(*dlg.ziel)
            return
        von, bis = self.period()
        if von > bis:
            return
        tag = f"{von}_bis_{bis}"
        if k == "eur":
            ext = "pdf" if self.fmt.currentText() == "PDF" else "xlsx"
            name, filt = f"Einnahmen-Ausgaben_{tag}.{ext}", "PDF (*.pdf)" if ext == "pdf" else "Excel (*.xlsx)"
        elif k == "e1a":
            name, filt = f"E1a-Ausfuellhilfe_{tag}.pdf", "PDF (*.pdf)"
        elif k == "belege":
            name, filt = f"Belege_{tag}.zip", "ZIP (*.zip)"
        else:
            name, filt = f"Steuerberatung_{tag}.zip", "ZIP (*.zip)"
        fn, _ = QFileDialog.getSaveFileName(self, "Speichern unter", str(Path.home() / "Downloads" / name), filt)
        if not fn:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if k == "eur":
                (export.export_eur_pdf if fn.lower().endswith(".pdf") else export.export_eur_excel)(self.db, von, bis, fn)
                open_file(fn)
            elif k == "e1a":
                export.export_e1a_pdf(self.db, von, bis, fn)
                open_file(fn)
            else:
                n = (export.export_belege_zip(self.db, None, fn, von, bis) if k == "belege" else
                     export.export_steuerberater_zip(self.db, von, bis, fn))
                open_file(Path(fn).parent)
                self.main.statusBar().showMessage(f"ZIP erstellt – {n} Belege/Rechnungen", 8000)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Export fehlgeschlagen", str(e))
            return
        QApplication.restoreOverrideCursor()


# ------------------------------------------------------------------ Wiederkehrende Buchungen & Rechnungen
class RecurringEditDialog(QDialog):
    def __init__(self, db, rec=None, art="buchung", parent=None, prefill=None):
        super().__init__(parent)
        import json as _j
        self.db, self.rid = db, rec["id"] if rec else None
        data = _j.loads(rec["daten"] or "{}") if rec else dict(prefill or {})
        self.art = rec["art"] if rec else art
        self.setWindowTitle("Wiederkehrend")
        self.resize(520, 440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.addWidget(DialogHeader("rechnung" if self.art == "rechnung" else "buchungen", "#2563eb",
                                   "Wiederkehrende Rechnung" if self.art == "rechnung" else "Wiederkehrende Buchung",
                                   "Quittly legt sie zum Termin automatisch an"))
        f = QFormLayout()
        self.bez = QLineEdit(rec["bezeichnung"] if rec else data.get("bezeichnung", ""))
        self.bez.setPlaceholderText("z. B. Adobe Creative Cloud" if self.art == "buchung" else "z. B. Monatspauschale Kunde X")
        f.addRow("Bezeichnung", self.bez)
        self.intervall = QComboBox()
        self.intervall.addItems(list(db.INTERVALLE))
        self.intervall.setCurrentText(rec["intervall"] if rec else "monatlich")
        f.addRow("Wiederholung", self.intervall)
        self.next = date_edit(rec["naechstes"] if rec else None)
        if not rec and data.get("datum"):
            self.next.setDate(QDate.fromString(data["datum"][:10], "yyyy-MM-dd").addMonths(1))
        if not rec and data.get("vorlage_doc"):
            pass
        f.addRow("Nächster Termin", self.next)
        self.aktiv = QCheckBox("Aktiv")
        self.aktiv.setChecked(bool(rec["aktiv"]) if rec else True)
        f.addRow("", self.aktiv)
        if self.art == "rechnung":
            self.src = QComboBox()
            for d in db.q("SELECT * FROM documents WHERE typ='Rechnung' ORDER BY datum DESC, id DESC LIMIT 300"):
                c = db.one("SELECT * FROM contacts WHERE id=?", (d["contact_id"],)) if d["contact_id"] else None
                self.src.addItem(f"{d['nummer'] or 'Entwurf'} · {db.contact_label(c) if c else ''} · "
                                 f"{eur(db.document_total(d['id']))}", d["id"])
            i = self.src.findData(data.get("vorlage_doc"))
            self.src.setCurrentIndex(max(i, 0))
            f.addRow("Als Vorlage", self.src)
            f.addRow("", QLabel("Zum Termin entsteht eine Kopie als <b>Entwurf</b> – du prüfst sie und schickst sie "
                                "mit „Fertigstellen & senden“."))
        else:
            self.b_art = QComboBox()
            self.b_art.addItem("Ausgabe", "A")
            self.b_art.addItem("Einnahme", "E")
            self.b_art.setCurrentIndex(max(self.b_art.findData(data.get("art", "A")), 0))
            f.addRow("Art", self.b_art)
            self.betrag = money_spin()
            self.betrag.setValue(float(data.get("betrag") or 0))
            f.addRow("Betrag", self.betrag)
            self.kat = QComboBox()
            self.b_art.currentIndexChanged.connect(lambda *_: self.fill_kat(None))
            f.addRow("Kategorie", self.kat)
            self.fill_kat(data.get("kategorie_id"))
            self.za = QComboBox()
            fill_zahlungsart(self.za, db, data.get("zahlungsart") or "Bar")
            f.addRow("Zahlungsart", self.za)
            w = QLabel("Tipp: Kommt die Zahlung über die Bank, legt sie dein Bankimport ohnehin an – dann lieber "
                       "eine Kategorie-Regel nutzen. Kommt sie trotzdem über den Bankimport, schlägt Quittly vor, beide zusammenzuführen.")
            w.setWordWrap(True)
            w.setObjectName("hint")
            f.addRow("", w)
        lay.addLayout(f)
        lay.addStretch()
        lay.addWidget(dialog_footer([], "Speichern", self.save, "Abbrechen", self.reject))

    def fill_kat(self, current):
        self.kat.clear()
        for c in self.db.categories(self.b_art.currentData()):
            self.kat.addItem(c["name"], c["id"])
        i = self.kat.findData(current)
        self.kat.setCurrentIndex(max(i, 0))

    def save(self):
        import json as _j
        if not self.bez.text().strip():
            QMessageBox.warning(self, "Bezeichnung", "Bitte eine Bezeichnung eingeben.")
            return
        if self.art == "rechnung":
            if self.src.currentData() is None:
                QMessageBox.warning(self, "Vorlage", "Es gibt noch keine Rechnung als Vorlage.")
                return
            data = dict(vorlage_doc=self.src.currentData(), tag=self.next.date().day())
        else:
            data = dict(tag=self.next.date().day(), art=self.b_art.currentData(), betrag=self.betrag.value(), kategorie_id=self.kat.currentData(),
                        zahlungsart=list_combo_text(self.za) or "Bar", beschreibung=self.bez.text().strip())
        self.rid = self.db.save_recurring(dict(art=self.art, bezeichnung=self.bez.text().strip(),
                                               intervall=self.intervall.currentText(),
                                               naechstes=self.next.date().toString("yyyy-MM-dd"),
                                               aktiv=1 if self.aktiv.isChecked() else 0,
                                               daten=_j.dumps(data)), self.rid)
        self.accept()


class RecurringDialog(QDialog):
    def __init__(self, db, parent=None, art=None):
        super().__init__(parent)
        self.db, self.filter_art = db, art
        self.setWindowTitle("Wiederkehrende Buchungen & Rechnungen")
        self.resize(760, 460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.addWidget(DialogHeader("kalender", "#2563eb", "Wiederkehrend",
                                   "Abos, Mieten, Monatspauschalen – Quittly legt sie zum Termin selbst an"))
        bar = QHBoxLayout()
        for text, a in (("+ Buchung", "buchung"), ("+ Rechnung", "rechnung")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, a=a: self.edit(None, a))
            bar.addWidget(b)
        for text, fn in (("Bearbeiten", lambda: self.current() and self.edit(self.current())),
                         ("Löschen", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        lay.addLayout(bar)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Bezeichnung", "Art", "Wiederholung", "Nächster Termin", "Aktiv"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.doubleClicked.connect(lambda *_: self.current() and self.edit(self.current()))
        lay.addWidget(self.table, 1)
        lay.addWidget(dialog_footer([], "Fertig", self.accept))
        self.fill()

    def fill(self):
        self.table.setRowCount(0)
        for r in self.db.recurring():
            row = self.table.rowCount()
            self.table.insertRow(row)
            it = SortItem(r["bezeichnung"])
            it.setData(Qt.UserRole, r["id"])
            self.table.setItem(row, 0, it)
            for c, v in ((1, "Rechnung (Entwurf)" if r["art"] == "rechnung" else "Buchung"), (2, r["intervall"]),
                         (3, iso_to_de(r["naechstes"])), (4, "aktiv" if r["aktiv"] else "pausiert")):
                self.table.setItem(row, c, SortItem(v))

    def current(self):
        r = self.table.currentRow()
        if r < 0:
            return None
        return self.db.one("SELECT * FROM recurring WHERE id=?", (self.table.item(r, 0).data(Qt.UserRole),))

    def edit(self, rec, art="buchung"):
        if rec is None and art is None:
            return
        if RecurringEditDialog(self.db, rec, art, self).exec():
            self.db.process_recurring()
            self.fill()

    def delete(self):
        rec = self.current()
        if rec and QMessageBox.question(self, "Löschen?", f"„{rec['bezeichnung']}“ löschen? Schon angelegte "
                                        "Buchungen/Rechnungen bleiben erhalten.") == QMessageBox.Yes:
            self.db.run("DELETE FROM recurring WHERE id=?", (rec["id"],))
            self.fill()


# ------------------------------------------------------------------ Überall suchen (Strg+K)
class GlobalSearchDialog(QDialog):
    """Sucht gleichzeitig in Kontakten, Aufträgen, Rechnungen/Angeboten und Buchungen."""

    def __init__(self, main):
        super().__init__(main)
        self.main, self.db = main, main.db
        self.setWindowTitle("Überall suchen")
        self.resize(760, 520)
        v = QVBoxLayout(self)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Kunde, Auftrag, Rechnungsnummer, Betrag, Buchungstext …")
        search_icon(self.edit)
        self.edit.setStyleSheet("font-size:15px; padding:10px 12px")
        self.edit.textChanged.connect(self.search)
        self.edit.returnPressed.connect(self.open_current)
        v.addWidget(self.edit)
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda _it: self.open_current())
        v.addWidget(self.list, 1)
        self.info = QLabel("Tippen zum Suchen · ↑↓ auswählen · Enter öffnet")
        self.info.setObjectName("hint")
        v.addWidget(self.info)
        self.edit.installEventFilter(self)
        self.search("")

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.edit and ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Down, Qt.Key_Up):
            r = self.list.currentRow() + (1 if ev.key() == Qt.Key_Down else -1)
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
            return True
        return super().eventFilter(obj, ev)

    def search(self, txt):
        db = self.db
        q = txt.strip()
        self.list.clear()
        if len(q) < 2:
            self.info.setText("Mindestens 2 Zeichen eingeben · ↑↓ auswählen · Enter öffnet")
            return
        like = f"%{q}%"
        num = q.replace(".", "").replace(",", ".").replace("€", "").strip()
        res = []
        for c in db.q("SELECT * FROM contacts WHERE typ<>'Eigene' AND (name LIKE ? OR firma LIKE ? OR email LIKE ? "
                      "OR ort LIKE ? OR kundennummer LIKE ? OR telefon LIKE ?) LIMIT 15", (like,) * 6):
            res.append(("person", f"{db.contact_label(c)}", f"{c['typ']} · {c['ort'] or ''} {c['email'] or ''}",
                        ("contact", c["id"])))
        for j in db.q("SELECT j.* FROM jobs j LEFT JOIN contacts c ON c.id=j.contact_id WHERE (j.titel LIKE ? "
                      "OR j.ort LIKE ? OR j.notiz LIKE ? OR c.name LIKE ? OR c.firma LIKE ?)" + db._priv("j.") +
                      " ORDER BY j.datum DESC LIMIT 15", (like,) * 5):
            res.append(("auftraege", j["titel"] or "(Auftrag)", f"Auftrag · {iso_to_de(j['datum']) if j['datum'] else ''} · "
                                                         f"{j['status'] or ''}", ("job", j["id"])))
        for d in db.q("SELECT * FROM documents WHERE nummer LIKE ? OR betreff LIKE ? OR empfaenger LIKE ? "
                      "ORDER BY datum DESC LIMIT 20", (like,) * 3):
            res.append(("rechnung", f"{d['typ']} {d['nummer'] or '(Entwurf)'} – {d['betreff'] or ''}",
                        f"{iso_to_de(d['datum'])} · {eur(db.document_total(d['id']))} · {db.effective_status(d)}",
                        ("doc", d["id"])))
        args = (like, like)
        extra = ""
        try:
            val = float(num)
            extra = " OR ABS(betrag-?)<0.005"
            args = (like, like, val)
        except ValueError:
            pass
        for b in db.q(f"SELECT * FROM bookings WHERE (beschreibung LIKE ? OR notiz LIKE ?{extra})" + db._priv() +
                      " ORDER BY datum DESC LIMIT 25", args):
            res.append(("buchungen", f"{'+' if b['art'] == 'E' else '−'}{eur(b['betrag'])}  {b['beschreibung'] or ''}",
                        f"Buchung · {iso_to_de(b['datum'])}", ("book", b["id"])))
        for icon_, title, sub, key in res:
            it = QListWidgetItem(icon(icon_, "#6b7280", 20), f"{title}\n{sub}")
            it.setData(Qt.UserRole, key)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.info.setText(f"{self.list.count()} Treffer · ↑↓ auswählen · Enter öffnet" if res else "Nichts gefunden.")

    def open_current(self):
        it = self.list.currentItem()
        if not it:
            return
        kind, rid = it.data(Qt.UserRole)
        db, main = self.db, self.main
        self.hide()
        if kind == "contact":
            ok = ContactDialog(db, rid, parent=main).exec()
        elif kind == "job":
            from .jobs import JobDialog
            ok = JobDialog(main, rid, main).exec()
        elif kind == "doc":                 # wie in der Rechnungsliste öffnen (Entwurf bearbeiten / fertige ansehen)
            main.go("rechnung")
            tab = main.tabs.currentWidget()
            t = getattr(tab, "table", None)
            if hasattr(tab, "filter"):
                try:
                    tab.filter.setCurrentIndex(0)
                except Exception:  # noqa: BLE001
                    pass
            for r in range(t.rowCount() if t else 0):
                if t.item(r, 0) and t.item(r, 0).data(Qt.UserRole) == rid:
                    t.selectRow(r)
                    t.scrollToItem(t.item(r, 0))
                    tab.edit()
                    break
        else:
            main.go("buchungen")
            tab = main.tabs.currentWidget()
            if hasattr(tab, "edit"):
                tab.edit(rid)
        main.changed()
        self.accept()
