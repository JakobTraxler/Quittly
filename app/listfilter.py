"""Filterleiste für Listen: Zeitraum (innerhalb des oben gewählten Jahres), Kunde, Status, Kategorie,
Gruppierung nach Monaten und eine Summenzeile. Einstellungen werden pro Liste gemerkt."""
from datetime import date, timedelta

from PySide6.QtCore import QDate, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDateEdit, QHBoxLayout, QLabel, QPushButton,
                               QTableWidgetItem, QWidget)

MONATE = ["Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November",
          "Dezember"]


def _st():
    return QSettings("Quittly", "Quittly")


class ListFilter(QWidget):
    changed = Signal()

    def __init__(self, key, db, kunde=True, kunde_typ=None, status=None, kategorie=None, group=True,
                 kunde_label="Alle Kunden"):
        super().__init__()
        self.key, self.db = key, db
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.zeit = QComboBox()
        self.zeit.addItem("Ganzes Jahr", "jahr")
        for i, m in enumerate(MONATE, 1):
            self.zeit.addItem(m, f"m{i}")
        for q in range(1, 5):
            self.zeit.addItem(f"{q}. Quartal", f"q{q}")
        self.zeit.addItem("Letzte 30 Tage", "30")
        self.zeit.addItem("Eigener Zeitraum …", "frei")
        self.zeit.setToolTip("Zeitraum innerhalb des oben gewählten Jahres")
        h.addWidget(self.zeit)
        self.von = QDateEdit()
        self.bis = QDateEdit()
        for d in (self.von, self.bis):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd.MM.yyyy")
            d.setVisible(False)
        self.von.setDate(QDate.currentDate().addMonths(-1))
        self.bis.setDate(QDate.currentDate())
        self.bis_lbl = QLabel("–")
        self.bis_lbl.setVisible(False)
        h.addWidget(self.von)
        h.addWidget(self.bis_lbl)
        h.addWidget(self.bis)
        self.kunde = None
        if kunde:
            self.kunde = QComboBox()
            self.kunde.setEditable(True)
            self.kunde.setInsertPolicy(QComboBox.NoInsert)
            self.kunde.setMinimumWidth(190)
            self.kunde_typ, self.kunde_label = kunde_typ, kunde_label
            self.fill_contacts()
            h.addWidget(self.kunde)
        self.status = None
        if status:
            self.status = QComboBox()
            self.status.addItem("Alle Status", None)
            for s in status:
                self.status.addItem(s, s)
            h.addWidget(self.status)
        self.kat = None
        if kategorie is not None:
            self.kat = QComboBox()
            self.kat.setMinimumWidth(170)
            self.fill_categories()
            h.addWidget(self.kat)
        self.group = None
        if group:
            self.group = QCheckBox("nach Monaten")
            self.group.setToolTip("Liste nach Monaten gruppieren – mit Zwischensummen")
            h.addWidget(self.group)
        self.reset = QPushButton("✕ Filter zurücksetzen")
        self.reset.setObjectName("ghost")
        self.reset.setCursor(Qt.PointingHandCursor)
        self.reset.clicked.connect(self.clear)
        h.addWidget(self.reset)
        h.addStretch()
        self._load()
        self.zeit.currentIndexChanged.connect(self._zeit_changed)
        for w in (self.von, self.bis):
            w.dateChanged.connect(self._emit)
        for w in (self.kunde, self.status, self.kat):
            if w is not None:
                w.currentIndexChanged.connect(self._emit)
        if self.group:
            self.group.toggled.connect(self._emit)
        self._zeit_changed(emit=False)
        self.reset.setVisible(self.active())

    # ------------------------------------------------------------ Inhalt
    def fill_contacts(self):
        if not self.kunde:
            return
        cur = self.kunde.currentData()
        self.kunde.blockSignals(True)
        self.kunde.clear()
        self.kunde.addItem(self.kunde_label, None)
        rows = self.db.contacts(self.kunde_typ) if self.kunde_typ else self.db.contacts()
        for c in sorted(rows, key=lambda r: self.db.contact_label(r).lower()):
            if c["typ"] == "Eigene":
                continue
            self.kunde.addItem(self.db.contact_label(c), c["id"])
        comp = QCompleter([self.kunde.itemText(i) for i in range(self.kunde.count())], self.kunde)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.kunde.setCompleter(comp)
        i = self.kunde.findData(cur)
        self.kunde.setCurrentIndex(max(i, 0))
        self.kunde.blockSignals(False)

    def fill_categories(self):
        if self.kat is None:
            return
        cur = self.kat.currentData()
        self.kat.blockSignals(True)
        self.kat.clear()
        self.kat.addItem("Alle Kategorien", None)
        for art, title in (("E", "Einnahmen"), ("A", "Ausgaben")):
            for c in self.db.categories(art):
                self.kat.addItem(f"{'＋' if art == 'E' else '−'} {c['name']}", c["id"])
        i = self.kat.findData(cur)
        self.kat.setCurrentIndex(max(i, 0))
        self.kat.blockSignals(False)

    # ------------------------------------------------------------ Zustand
    def _load(self):
        st = _st()
        base = f"listfilter/{self.key}/"
        i = self.zeit.findData(st.value(base + "zeit", "jahr"))
        self.zeit.setCurrentIndex(max(i, 0))
        if self.group is not None:
            self.group.setChecked(st.value(base + "gruppe", "0") == "1")

    def _save(self):
        st = _st()
        base = f"listfilter/{self.key}/"
        st.setValue(base + "zeit", self.zeit.currentData())
        if self.group is not None:
            st.setValue(base + "gruppe", "1" if self.group.isChecked() else "0")

    def _zeit_changed(self, *_, emit=True):
        frei = self.zeit.currentData() == "frei"
        for w in (self.von, self.bis, self.bis_lbl):
            w.setVisible(frei)
        if emit:
            self._emit()

    def _emit(self, *_):
        self._save()
        self.reset.setVisible(self.active())
        self.changed.emit()

    def active(self):
        return bool(self.zeit.currentData() != "jahr" or (self.kunde is not None and self.kunde.currentData())
                or (self.status is not None and self.status.currentData())
                or (self.kat is not None and self.kat.currentData()))

    def clear(self):
        for w in (self.zeit, self.kunde, self.status, self.kat):
            if w is not None:
                w.blockSignals(True)
                w.setCurrentIndex(0)
                w.blockSignals(False)
        self._zeit_changed(emit=False)
        self._emit()

    def set_contact(self, cid):
        if self.kunde is not None:
            i = self.kunde.findData(cid)
            if i >= 0:
                self.kunde.setCurrentIndex(i)

    # ------------------------------------------------------------ Prüfen
    def range(self, year):
        """(von, bis) als ISO-Datum oder None (= ganzes Jahr / keine Einschränkung)."""
        z = self.zeit.currentData()
        if z == "jahr":
            return None
        if z == "frei":
            return (self.von.date().toString("yyyy-MM-dd"), self.bis.date().toString("yyyy-MM-dd"))
        if z == "30":
            t = date.today()
            return ((t - timedelta(days=30)).isoformat(), t.isoformat())
        return z         # Monat/Quartal – jahresunabhängig geprüft

    def match_date(self, iso, year=None):
        if not iso:
            return self.zeit.currentData() == "jahr"
        r = self.range(year)
        if r is None:
            return True
        if isinstance(r, tuple):
            return r[0] <= iso[:10] <= r[1]
        m = int(iso[5:7])
        if r.startswith("m"):
            return m == int(r[1:])
        q = int(r[1:])
        return (q - 1) * 3 < m <= q * 3

    def match(self, iso=None, contact_id=None, status=None, kat=None, year=None):
        if not self.match_date(iso, year):
            return False
        if self.kunde is not None and self.kunde.currentData() and contact_id != self.kunde.currentData():
            return False
        if self.status is not None and self.status.currentData() and status != self.status.currentData():
            return False
        if self.kat is not None and self.kat.currentData() and kat != self.kat.currentData():
            return False
        return True

    def grouped(self):
        return bool(self.group is not None and self.group.isChecked())


def month_label(iso):
    try:
        return f"{MONATE[int(iso[5:7]) - 1]} {iso[:4]}"
    except (ValueError, IndexError, TypeError):
        return "Ohne Datum"


def add_group_row(t, text, add_row):
    """Zwischenüberschrift (z. B. „Dezember 2026 · 12 Einträge · 1.234 €“) über die ganze Breite."""
    from . import theme as T
    it = QTableWidgetItem(text)
    it.setFlags(Qt.ItemIsEnabled)
    it.setData(Qt.UserRole, None)
    f = QFont()
    f.setBold(True)
    it.setFont(f)
    it.setBackground(QColor(T.d("#f1f5f9")))
    it.setForeground(QColor(T.d("#334155")))
    r = add_row(t, [it])
    t.setSpan(r, 0, 1, t.columnCount())
    return r


def fill_grouped(t, rows, date_of, build, add_row, summary=None):
    """Zeilen (bereits nach Datum sortiert) mit Monats-Überschriften einfügen.
    build(row) → Liste der Zellen; summary(rows_im_monat) → Zusatztext für die Überschrift."""
    groups = []
    for r in rows:
        key = (date_of(r) or "")[:7]
        if not groups or groups[-1][0] != key:
            groups.append((key, []))
        groups[-1][1].append(r)
    for key, items in groups:
        extra = summary(items) if summary else ""
        add_group_row(t, f"{month_label(key + '-01') if key else 'Ohne Datum'}  ·  {len(items)} "
                         f"{'Eintrag' if len(items) == 1 else 'Einträge'}" + (f"  ·  {extra}" if extra else ""),
                      add_row)
        for r in items:
            build(r)
