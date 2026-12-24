"""Fenster „Nummernformat“: Rechnungsnummer aus Bausteinen zusammenklicken – mit Vorschau und Erklärung je Feld."""
import html
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QRadioButton, QSpinBox, QVBoxLayout)

from . import nummern as N
from .dialogs import DialogHeader, dialog_footer


def _hint(text):
    h = QLabel(text)
    h.setWordWrap(True)
    h.setObjectName("hint")
    return h


class NumberFormatDialog(QDialog):
    def __init__(self, db, typ, parent=None):
        super().__init__(parent)
        self.db, self.typ = db, typ
        self.y = date.today().year
        self.f = N.laden(db, typ)
        wort = "Rechnung" if typ == "Rechnung" else "Angebot"
        self.setWindowTitle(f"{wort}snummern")
        self.resize(720, 620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.setSpacing(12)
        lay.addWidget(DialogHeader("rechnung", "#E74011", f"{wort}snummern",
                                   "Einfach zusammenstellen – unten siehst du sofort das Ergebnis",
                                   hilfe="nummernformat"))
        g = QGridLayout()
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(10)
        g.setColumnStretch(2, 1)
        self.text = QLineEdit(self.f["text"])
        self.text.setMaxLength(12)
        self.z1, self.jahr, self.z2 = QComboBox(), QComboBox(), QComboBox()
        for cb, opts, cur in ((self.z1, N.ZEICHEN, self.f["z1"]), (self.z2, N.ZEICHEN, self.f["z2"])):
            for v, label in opts:
                cb.addItem(label, v)
            cb.setCurrentIndex(max(cb.findData(cur), 0))
        for v, _l in N.JAHR:
            self.jahr.addItem({"4": f"{self.y}", "2": f"{self.y % 100:02d}", "0": "kein Jahr"}[v], v)
        self.jahr.setCurrentIndex(max(self.jahr.findData(self.f["jahr"]), 0))
        self.stellen = QComboBox()
        for i, bsp in ((1, "1"), (2, "01"), (3, "001"), (4, "0001"), (5, "00001"), (6, "000001")):
            self.stellen.addItem(f"{i}  (z. B. {bsp})", i)
        self.stellen.setCurrentIndex(max(self.stellen.findData(int(self.f["stellen"])), 0))
        self.naechste = QSpinBox()
        self.naechste.setRange(1, 9999999)
        self.start = QSpinBox()
        self.start.setRange(1, 9999999)
        self.start.setValue(int(self.f["start"]))
        self.r_neu, self.r_weiter = QRadioButton("neu beginnen mit"), QRadioButton("einfach weiterzählen")
        bg = QButtonGroup(self)
        bg.addButton(self.r_neu)
        bg.addButton(self.r_weiter)
        self.r_neu.setChecked(self.f["neu"])
        self.r_weiter.setChecked(not self.f["neu"])
        jr = QHBoxLayout()
        jr.setContentsMargins(0, 0, 0, 0)
        jr.addWidget(self.r_neu)
        jr.addWidget(self.start)
        jr.addSpacing(16)
        jr.addWidget(self.r_weiter)
        jr.addStretch()
        rows = [("1. Text am Anfang", self.text, "Beliebig, z. B. RE oder deine Initialen. Darf auch leer sein."),
                ("2. Zeichen danach", self.z1, "Trennt den Text vom Jahr, damit die Nummer gut lesbar ist."),
                ("3. Jahr", self.jahr, "Das Jahr kommt vom Datum des Dokuments."),
                ("4. Zeichen danach", self.z2, "Trennt das Jahr von der laufenden Nummer."),
                ("5. Stellen der Nummer", self.stellen, "Kürzere Nummern werden vorne mit Nullen aufgefüllt."),
                ("6. Nächste Nummer", self.naechste, "")]
        self.h_next = _hint("")
        for r, (label, w, text) in enumerate(rows):
            g.addWidget(QLabel(label), r, 0)
            w.setFixedWidth(190)
            g.addWidget(w, r, 1)
            g.addWidget(self.h_next if r == 5 else _hint(text), r, 2)
        g.addWidget(QLabel("7. Im neuen Jahr"), 6, 0)
        g.addLayout(jr, 6, 1, 1, 2)
        lay.addLayout(g)
        box = QFrame()
        box.setObjectName("card")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(18, 14, 18, 14)
        self.prev = QLabel()
        self.prev.setTextFormat(Qt.RichText)
        self.prev.setWordWrap(True)
        bl.addWidget(self.prev)
        lay.addWidget(box)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color:#b45309")
        lay.addWidget(self.warn)
        lay.addWidget(_hint("Bestehende Rechnungen und Angebote ändern sich dadurch nie. Das Format gilt nur für neue."))
        lay.addStretch()
        lay.addWidget(dialog_footer([], "Speichern", self.save, "Abbrechen", self.reject))
        self._next_touched = False
        self.text.textChanged.connect(self.format_changed)
        for cb in (self.z1, self.jahr, self.z2, self.stellen):
            cb.currentIndexChanged.connect(self.format_changed)
        self.r_neu.toggled.connect(self.format_changed)
        self.start.valueChanged.connect(self.format_changed)
        self.naechste.valueChanged.connect(self.next_changed)
        self.format_changed()

    def format(self):
        kein = self.jahr.currentData() == "0"
        return dict(text=self.text.text().strip(), z1=self.z1.currentData(), jahr=self.jahr.currentData(),
                    z2="" if kein else self.z2.currentData(), stellen=self.stellen.currentData(),
                    neu=self.r_neu.isChecked() and not kein, start=self.start.value())

    def format_changed(self, *_):
        kein = self.jahr.currentData() == "0"
        self.z2.setEnabled(not kein)
        self.z1.setEnabled(bool(self.text.text().strip()))
        self.r_neu.setEnabled(not kein)
        if kein and not self.r_weiter.isChecked():
            self.r_weiter.setChecked(True)          # löst format_changed noch einmal aus
            return
        self.start.setEnabled(self.r_neu.isChecked())
        f = self.format()
        self.min = N.kleinste(self.db, self.typ, f, self.y)
        self.naechste.blockSignals(True)
        self.naechste.setMinimum(max(self.min, 1))
        if not self._next_touched:
            self.naechste.setValue(N.naechste_zahl(self.db, self.typ, self.y, f))
        self.naechste.blockSignals(False)
        self.h_next.setText(f"Es gibt schon {html.escape(N.bauen(f, self.y, self.min - 1))}, kleiner als {self.min} geht "
                            "deshalb nicht." if self.min else "In diesem Format gibt es noch keine Nummer. Du kannst frei wählen.")
        self.show_preview()

    def next_changed(self, *_):
        self._next_touched = True
        self.show_preview()

    def show_preview(self):
        f, n = self.format(), self.naechste.value()
        nrs = [N.bauen(f, self.y, n + i) for i in range(3)]
        neu = N.bauen(f, self.y + 1, f["start"] if f["neu"] else n + 3)
        wort = "Rechnungen" if self.typ == "Rechnung" else "Angebote"
        self.prev.setText(f"So sehen deine nächsten {wort} aus:<br><span style='font-size:20px; font-weight:700'>"
                          + " &nbsp;→&nbsp; ".join(html.escape(x) for x in nrs) + "</span><br><br>"
                          f"Erste Nummer im Jahr {self.y + 1}: &nbsp;<b>{html.escape(neu)}</b>")
        w = N.fehler(f)
        if not w and len(str(f["start"] if f["neu"] else n)) > int(f["stellen"]):
            w = "Deine Nummer hat mehr Ziffern als eingestellt. Das macht nichts, sie wird trotzdem ganz gedruckt."
        self.warn.setText(w)
        self.warn.setVisible(bool(w))

    def save(self):
        f = self.format()
        if not f["text"] and f["jahr"] == "0" and QMessageBox.question(
                self, "Nur eine Zahl?", f"Die Nummer wäre dann nur „{N.bauen(f, self.y, self.naechste.value())}“. "
                "So speichern?") != QMessageBox.Yes:
            return
        import re
        if re.search(r'[\\:*?"<>|]', f["text"]):
            QMessageBox.warning(self, "Zeichen nicht möglich", N.fehler(f))
            return
        N.speichern(self.db, self.typ, f, self.naechste.value() if self._next_touched else None, self.y)
        self.accept()
