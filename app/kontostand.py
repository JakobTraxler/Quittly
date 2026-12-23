"""Kontostand abgleichen: echten Kontostand eingeben, Quittly rechnet das Startkapital aus."""
import json
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QDialog, QDoubleSpinBox, QFormLayout, QFrame, QLabel, QVBoxLayout

from .core import eur, iso_to_de


def startkapital(db):
    try:
        return float(db.setting("bank_anfangssaldo", "0") or 0)
    except ValueError:
        return 0.0


def bewegungen(db, bis=None):
    """Summe aller betrieblichen Bank-Buchungen (private zählen nie mit), auf Wunsch nur bis zu einem Tag."""
    with db.only_business():
        rows = db.bookings(zahlungsart="Bank")
    return round(sum(b["betrag"] if b["art"] == "E" else -b["betrag"] for b in rows
                     if not bis or (b["datum"] or "")[:10] <= bis), 2)


def letzter(db):
    """Letzter Abgleich als dict(datum, betrag) oder None."""
    try:
        return json.loads(db.setting("bank_abgleich", "") or "null")
    except ValueError:
        return None


class KontostandDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        from .dialogs import DialogHeader, date_edit, dialog_footer
        self.db = db
        self.setWindowTitle("Kontostand abgleichen")
        self.resize(560, 430)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.setSpacing(12)
        lay.addWidget(DialogHeader("bank", "#2563eb", "Kontostand abgleichen",
                                   "Damit der Stand in Quittly mit deinem echten Konto übereinstimmt"))
        f = QFormLayout()
        self.datum = date_edit(date.today().isoformat())
        self.datum.setMaximumDate(QDate.currentDate()) if hasattr(self.datum, "setMaximumDate") else None
        self.betrag = QDoubleSpinBox()
        self.betrag.setRange(-1e8, 1e8)
        self.betrag.setDecimals(2)
        self.betrag.setGroupSeparatorShown(True)
        self.betrag.setSuffix(" €")
        self.betrag.setValue(self.laut_quittly())
        f.addRow("Am Ende von", self.datum)
        f.addRow("Kontostand laut Bank", self.betrag)
        lay.addLayout(f)
        box = QFrame()
        box.setObjectName("card")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(18, 14, 18, 14)
        self.info = QLabel()
        self.info.setTextFormat(Qt.RichText)
        self.info.setWordWrap(True)
        bl.addWidget(self.info)
        lay.addWidget(box)
        h = QLabel("Das Startkapital ist das Geld, das schon vor der ersten Buchung am Konto war. Es ist keine Einnahme und "
                   "zählt nie zu Gewinn oder Steuer. Private Buchungen zählen hier nicht mit.")
        h.setObjectName("hint")
        h.setWordWrap(True)
        lay.addWidget(h)
        lay.addStretch()
        self.foot = dialog_footer([], "Startkapital übernehmen", self.save, "Abbrechen", self.reject)
        lay.addWidget(self.foot)
        self.datum.dateChanged.connect(self.rechnen)
        self.betrag.valueChanged.connect(self.rechnen)
        self.rechnen()
        self.betrag.setFocus()
        self.betrag.selectAll()

    def tag(self):
        return self.datum.date().toString("yyyy-MM-dd")

    def laut_quittly(self):
        return round(startkapital(self.db) + bewegungen(self.db, self.tag() if hasattr(self, "datum") else None), 2)

    def rechnen(self, *_):
        q, b = self.laut_quittly(), round(self.betrag.value(), 2)
        self.neu = round(b - bewegungen(self.db, self.tag()), 2)
        diff = round(b - q, 2)
        zeilen = [f"Quittly rechnet am {iso_to_de(self.tag())}: <b>{eur(q)}</b>"]
        l = letzter(self.db)
        if abs(diff) < 0.005:
            zeilen.append("<span style='color:#16a34a; font-weight:600'>Stimmt genau überein.</span>")
        else:
            zeilen.append(f"Unterschied: <b>{'+' if diff > 0 else '−'}{eur(abs(diff))}</b>")
            zeilen.append(f"Startkapital: {eur(startkapital(self.db))} → <b>{eur(self.neu)}</b>")
            if l and l.get("datum"):
                zeilen.append(f"<br><span style='color:#b45309'>Am {iso_to_de(l['datum'])} hat es noch gestimmt. Wahrscheinlich "
                              "fehlt seither eine Buchung oder ein Betrag ist falsch. Schau zuerst dort nach, bevor du das "
                              "Startkapital änderst.</span>")
        self.info.setText("<br>".join(zeilen))

    def save(self):
        self.db.set_setting("bank_anfangssaldo", self.neu)
        self.db.set_setting("bank_abgleich", json.dumps(dict(datum=self.tag(), betrag=round(self.betrag.value(), 2))))
        self.accept()
