"""Einstellungen → Darstellung & Anpassen → Auswahllisten: alle Dropdown-Listen an einem Ort."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from . import dialogs as D
from .icons import icon

FIX = ("Bank", "Bar")


class ZahlungsartenDialog(D.Einbettbar, QDialog):
    """Eigene Zahlungsarten. Jede zählt entweder zum Bankkonto oder zur Kassa."""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Zahlungsarten anpassen")
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        t = QLabel("Zahlungsarten")
        t.setObjectName("dlgTitle")
        lay.addWidget(t)
        from .hilfe import mit_i
        h = QLabel("Bank und Bar gibt es immer. Umbenennen ändert auch bestehende Buchungen.")
        h.setObjectName("dlgSub")
        h.setWordWrap(True)
        lay.addWidget(h)
        lay.addWidget(mit_i("Was heißt „Zählt zu“?", "zaehltzu"))
        self.t = QTableWidget(0, 2)
        self.t.setHorizontalHeaderLabels(["Zahlungsart", "Zählt zu"])
        self.t.verticalHeader().setVisible(False)
        self.t.verticalHeader().setDefaultSectionSize(40)
        self.t.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.t.setColumnWidth(1, 200)
        lay.addWidget(self.t, 1)
        for x in db.zahlungsarten():
            self._add(x["name"], x["konto"], x["name"])
        row = QHBoxLayout()
        for text, fn in (("+ Neu", self.new), ("Entfernen", self.remove)):
            b = QPushButton(text)
            b.clicked.connect(lambda *_, f=fn: f())
            if text == "Entfernen":
                b.setObjectName("danger")
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.t, row)
        ft = D.dialog_footer([], "Speichern", self.save, "Abbrechen", self.reject)
        lay.addWidget(ft)
        self.nur_fenster = [t, ft]

    def _add(self, name, konto, orig):
        r = self.t.rowCount()
        self.t.insertRow(r)
        it = QTableWidgetItem(name)
        it.setData(Qt.UserRole, orig)
        cb = QComboBox()
        cb.addItem("Bankkonto", "Bank")
        cb.addItem("Kassa (Bargeld)", "Bar")
        cb.setCurrentIndex(cb.findData(konto))
        if orig in FIX:
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            cb.setEnabled(False)
        self.t.setItem(r, 0, it)
        self.t.setCellWidget(r, 1, cb)
        return it

    def _rows(self):
        return [dict(name=self.t.item(r, 0).text().strip(), konto=self.t.cellWidget(r, 1).currentData(),
                     orig=self.t.item(r, 0).data(Qt.UserRole)) for r in range(self.t.rowCount())]

    def stand(self):
        return [(x["name"], x["konto"]) for x in self._rows()]

    def new(self):
        it = self._add("Neue Zahlungsart", "Bank", "")
        self.t.setCurrentItem(it)
        self.t.editItem(it)

    def remove(self):
        r = self.t.currentRow()
        if r < 0:
            return
        if self.t.item(r, 0).data(Qt.UserRole) in FIX:
            QMessageBox.information(self, "Zahlungsarten", "Bank und Bar werden für Kontostand und Kassa gebraucht und bleiben.")
            return
        self.t.removeRow(r)          # bestehende Buchungen behalten ihre Bezeichnung

    def save(self):
        rows = self._rows()
        names = [x["name"].lower() for x in rows]
        if not all(names) or len(set(names)) != len(names) or D.ANPASSEN.lower() in names:
            QMessageBox.warning(self, "Zahlungsarten prüfen", "Jede Zahlungsart braucht einen eigenen, nicht leeren Namen.")
            return
        self.db.save_zahlungsarten(rows, {x["orig"]: x["name"] for x in rows if x["orig"] and x["orig"] != x["name"]})
        self.accept()


class Verweis(QWidget):
    """Liste, die woanders gepflegt wird, weil dort noch mehr dazugehört."""

    def __init__(self, text, knopf, fn):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        t = QLabel(text)
        t.setObjectName("dlgSub")
        t.setWordWrap(True)
        lay.addWidget(t)
        b = QPushButton(knopf)
        b.clicked.connect(lambda *_: fn())
        lay.addWidget(b, 0, Qt.AlignLeft)
        lay.addStretch()


class AuswahllistenSeite(QWidget):
    def __init__(self, main):
        super().__init__()
        from .jobs import JobStatusDialog
        self.main, self.db = main, main.db
        db = self.db
        # (Schlüssel, Name, Wo sie vorkommt, Editor)
        self.LISTEN = [
            ("status", "Auftrags-Status", "Aufträge → Status", lambda: JobStatusDialog(db)),
            ("auftragsart", "Auftragsarten", "Aufträge → Art", lambda: D.ListEditDialog(db, "auftragsart")),
            ("packvorlagen", "Packlisten-Vorlagen", "Aufträge → Packliste", lambda: D.PackVorlagenDialog(db)),
            ("einheiten", "Einheiten / Preisarten", "Rechnungen, Angebote und Produkte", lambda: D.ListEditDialog(db, "einheiten")),
            ("zahlungsarten", "Zahlungsarten", "Buchungen", lambda: ZahlungsartenDialog(db)),
            ("equipmentgruppen", "Equipment-Gruppen", "Equipment → Ordner. „Kamera/Objektive“ ergibt einen Unterordner.",
             lambda: D.ListEditDialog(db, "equipmentgruppen")),
            ("anreden", "Anreden", "Kontakte", lambda: D.ListEditDialog(db, "anreden")),
            ("rechtsformen", "Rechtsformen", "Kontakte und Firmendaten", lambda: D.ListEditDialog(db, "rechtsformen")),
        ]
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 14, 4, 4)
        lay.setSpacing(18)
        self.nav = QListWidget()
        self.nav.setFixedWidth(230)
        lay.addWidget(self.nav)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(22, 18, 22, 18)
        self.titel, self.wo = QLabel(), QLabel()
        self.titel.setObjectName("dlgTitle")
        self.wo.setObjectName("hint")
        self.wo.setWordWrap(True)
        cl.addWidget(self.titel)
        cl.addWidget(self.wo)
        cl.addSpacing(6)
        self.stack = QStackedWidget()
        cl.addWidget(self.stack, 1)
        lay.addWidget(card, 1)
        self.editor, self.quelle = {}, {}
        for _k, name, _wo, _fn in self.LISTEN:
            self.nav.addItem(QListWidgetItem(name))
            self.stack.addWidget(QWidget())
        self.verweise = [
            ("Tätigkeiten", "Timer, Zeiterfassung und Kalkulation",
             "Tätigkeiten stehen zusammen mit ihrem Stundensatz unter Kalkulation & Produkte → Grunddaten.",
             "Grunddaten öffnen", self._grunddaten),
            ("Kategorien", "Buchungen", "Kategorien stehen zusammen mit den Kennzahlen für die Steuererklärung unter "
             "Buchhaltung & Texte → Buchhaltung.", "Kategorien öffnen", lambda: main.settings.zeige("Buchhaltung"))]
        for name, _wo, text, knopf, fn in self.verweise:
            it = QListWidgetItem(icon("link", "#6b7280", 14), name)
            self.nav.addItem(it)
            self.stack.addWidget(Verweis(text, knopf, fn))
        self.nav.currentRowChanged.connect(self._wahl)
        self.laden()
        self.nav.setCurrentRow(0)

    def _grunddaten(self):
        self.main.go("produkte")
        if self.main.tabs.currentWidget() is self.main.products:
            self.main.products.inner.setCurrentIndex(0)

    def _wahl(self, i):
        if i < 0:
            return
        self.stack.setCurrentIndex(i)
        name, wo = (self.LISTEN[i][1], self.LISTEN[i][2]) if i < len(self.LISTEN) else self.verweise[i - len(self.LISTEN)][:2]
        self.titel.setText(name)
        self.wo.setText(f"Kommt vor bei: {wo}")

    def _stand_db(self, key):
        return repr(self.db.job_statuses() if key == "status" else self.db.zahlungsarten() if key == "zahlungsarten"
                    else self.db.liste(key))

    def laden(self, alle=False):
        """Editoren neu aufbauen, wenn sich die gespeicherte Liste geändert hat. Eigene Änderungen bleiben (außer alle=True)."""
        cur = self.stack.currentIndex()
        for i, (key, _n, _w, neu) in enumerate(self.LISTEN):
            q = self._stand_db(key)
            alt = self.editor.get(key)
            if alt is not None and not alle and (alt.geaendert() or q == self.quelle[key]):
                continue
            w = self.stack.widget(i)
            self.stack.removeWidget(w)
            w.deleteLater()
            e = neu()
            self.stack.insertWidget(i, e)
            self.editor[key] = e.einbetten()
            self.quelle[key] = q
        self.stack.setCurrentIndex(cur)

    def geaendert(self):
        return [k for k, e in self.editor.items() if e.geaendert()]

    def sichern(self):
        for i, (key, *_rest) in enumerate(self.LISTEN):
            e = self.editor[key]
            if not e.geaendert():
                continue
            if not e.sichern():
                self.nav.setCurrentRow(i)
                return False
            e.basis, self.quelle[key] = e.stand(), None      # beim nächsten Laden frisch aufbauen
        return True
