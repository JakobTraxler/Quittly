"""Kundenakte (ab 0.16.2): alles zu einem Kontakt auf einen Blick – im Kontaktfenster als Reiter „Übersicht“.

Kunde: Umsatz gesamt / im Jahr, offener Betrag, Aufträge, Angebote & Rechnungen (und ggf. sonstige Buchungen).
Lieferant: Ausgaben gesamt / im Jahr und die Buchungen. Doppelklick öffnet den Eintrag."""
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QHeaderView, QLabel, QSizePolicy, QVBoxLayout, QWidget

from .core import eur, iso_to_de


def main_window():
    """Hauptfenster (für Aktionen aus Dialogen heraus)."""
    return next((w for w in QApplication.topLevelWidgets() if hasattr(w, "open_item") and hasattr(w, "db")), None)


class ContactOverview(QWidget):
    def __init__(self, db, cid, dialog):
        super().__init__(dialog)
        from . import tabs as TB
        self.db, self.cid, self.dialog = db, cid, dialog
        self.main = main_window()
        c = db.one("SELECT * FROM contacts WHERE id=?", (cid,))
        self.lieferant = c["typ"] == "Lieferant"
        self.year = (self.main.year() if self.main else None) or date.today().year
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(10)
        cards = QHBoxLayout()
        cards.setSpacing(10)
        if self.lieferant:
            self.c1 = TB.Card("Ausgaben gesamt", TB.RED)
            self.c2 = TB.Card(f"Ausgaben {self.year}", TB.RED)
            self.c3 = TB.Card("Buchungen", "#111827")
        else:
            self.c1 = TB.Card("Umsatz gesamt", TB.GREEN)
            self.c2 = TB.Card(f"Umsatz {self.year}", TB.GREEN)
            self.c3 = TB.Card("Noch offen", "#b45309")
        for x in (self.c1, self.c2, self.c3):
            x.trend.setVisible(False)
            cards.addWidget(x)
        lay.addLayout(cards)
        if self.main and not self.lieferant:
            bar = QHBoxLayout()
            bar.addWidget(TB.new_button([("Auftrag", lambda: self.new("job")), ("Angebot", lambda: self.new("Angebot")),
                                         ("Rechnung", lambda: self.new("Rechnung"))]))
            bar.addStretch()
            lay.addLayout(bar)
        self.l_jobs, self.t_jobs = self._section(lay, "Aufträge", ["Datum", "Auftrag", "Status", "Verrechnet"], "job")
        self.l_docs, self.t_docs = self._section(lay, "Angebote & Rechnungen",
                                                 ["Datum", "Nummer", "Betreff", "Status", "Betrag"], "doc", 2)
        self.l_book, self.t_book = self._section(lay, "Buchungen", ["Datum", "Beschreibung", "Kategorie", "Betrag"],
                                                 "booking")
        self.leer = QLabel("Noch keine Aufträge, Rechnungen oder Buchungen mit diesem Kontakt.")
        self.leer.setObjectName("hint")
        lay.addWidget(self.leer)
        lay.addStretch()
        self.refresh()

    def _section(self, lay, title, cols, kind, stretch=1):
        from . import tabs as TB
        lb = QLabel(title)
        lb.setStyleSheet("font-weight:600; margin-top:4px")
        t = TB.make_table(cols, stretch_col=stretch, multi=False)
        t.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        t.setMinimumHeight(96)
        t.doubleClicked.connect(lambda *_: self.open(kind, TB.selected_id(t)))
        t.setToolTip("Doppelklick öffnet")
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(t, oeffnen=("Öffnen", lambda: self.open(kind, TB.selected_id(t))))
        hh = t.horizontalHeader()
        hh.setStretchLastSection(False)
        for c in range(len(cols)):
            hh.setSectionResizeMode(c, QHeaderView.Stretch if c == stretch else QHeaderView.ResizeToContents)
        lb._titel = title
        lay.addWidget(lb)
        lay.addWidget(t, 1)
        return lb, t

    def open(self, kind, rid):
        if self.main and rid:
            self.main.open_item(kind, rid, self.dialog)
            self.refresh()

    def new(self, what):
        self.main.contacts.new_for(self.cid, what)
        self.refresh()

    def refresh(self):
        from .tabs import GREEN, RED, Filling, add_row, cell
        db = self.db
        r = db.contact_overview(self.cid, self.year)
        books = db.contact_bookings(self.cid)
        if self.lieferant:
            self.c1.value.setText(eur(r["aus"]))
            self.c2.value.setText(eur(r["aus_jahr"]))
            self.c3.value.setText(str(len(books)))
        else:
            self.c1.value.setText(eur(r["ein"]))
            self.c1.sub.setText("bezahlt eingegangen")
            self.c2.value.setText(eur(r["ein_jahr"]))
            self.c3.value.setText(eur(r["offen"]))
            n = sum(1 for d in r["docs"] if d["typ"] == "Rechnung" and db.effective_status(d) == "Überfällig")
            self.c3.sub.setText(f"{n} Rechnung{'en' if n != 1 else ''} überfällig" if n else
                                ("Teilzahlungen abgezogen" if r["offen"] else "alles bezahlt"))
            # eigene Rechnungseingänge stehen schon bei den Rechnungen – hier nur, was keine Rechnung hat
            books = [b for b in books if not b["invoice_id"]]
        with Filling(self.t_jobs) as t:
            for j in r["jobs"]:
                add_row(t, [cell(iso_to_de(j["datum"]) if j["datum"] else "—", data=j["id"], sort=j["datum"] or "9999"),
                            cell(j["titel"] or "(ohne Titel)", bold=True), cell(j["status"]),
                            cell(eur(db.job_summary(j["id"])["verrechnet"]), True)])
        with Filling(self.t_docs) as t:
            for d in r["docs"]:
                st = db.effective_status(d)
                rest = db.doc_open_amount(d["id"])
                tot = db.document_total(d["id"])
                if d["typ"] == "Rechnung" and st in ("Offen", "Überfällig") and 0.005 < rest < abs(tot) - 0.005:
                    st += f" – noch {eur(rest)}"
                add_row(t, [cell(iso_to_de(d["datum"]), data=d["id"], sort=d["datum"] or ""),
                            cell(d["nummer"] or f"{d['typ']}-Entwurf", bold=True), cell(d["betreff"]),
                            cell(st, color=RED if st.startswith("Überfällig") else GREEN if st == "Bezahlt" else None),
                            cell(eur(tot), True, sort=tot)])
        with Filling(self.t_book) as t:
            for b in books:
                v = b["betrag"] if b["art"] == "E" else -b["betrag"]
                add_row(t, [cell(iso_to_de(b["datum"]), data=b["id"], sort=b["datum"]), cell(b["beschreibung"], bold=True),
                            cell(b["kat_name"] or ""), cell(eur(v), True, sort=v, color=GREEN if v > 0 else RED)])
        for lb, t, n in ((self.l_jobs, self.t_jobs, len(r["jobs"])), (self.l_docs, self.t_docs, len(r["docs"])),
                         (self.l_book, self.t_book, len(books))):
            lb.setText(f"{lb._titel} ({n})")
            lb.setVisible(bool(n))
            t.setVisible(bool(n))
            t.sortItems(0, Qt.DescendingOrder)
        self.leer.setVisible(not (r["jobs"] or r["docs"] or books))
