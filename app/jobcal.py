"""Kalenderansicht für Aufträge (ab 0.16.2): Monatsblatt mit Terminen und Lieferterminen.

Doppelklick auf einen Eintrag öffnet den Auftrag, Doppelklick auf einen freien Tag legt einen neuen an,
Rechtsklick zeigt die Aktionen."""
from datetime import date, timedelta

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import theme as T
from .core import iso_to_de

MONATE = ["Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November",
          "Dezember"]
TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


class _Chip(QLabel):
    """Ein Auftrag im Tagesfeld (Termin = gefüllt in Statusfarbe, Liefertermin = nur Rahmen)."""

    def __init__(self, cal, j, liefer):
        super().__init__()
        self.cal, self.jid = cal, j["id"]
        db = cal.main.db
        self.voll = (f"{j['zeit']} " if j["zeit"] and not liefer else "") + ("Lieferung: " if liefer else "") + \
            (j["titel"] or "(ohne Titel)")
        farbe = (db.job_status_info(j["status"]) or {}).get("farbe") or "#e5e7eb"
        if liefer:
            late = db.job_late(j, date.today().isoformat())
            col = T.d("#dc2626" if late else "#6b7280")
            css = f"border:1px dashed {col}; color:{col};"
        else:
            bg = T.d(farbe)
            css = f"background:{bg}; color:{'#f3f4f6' if QColor(bg).lightness() < 128 else '#1f2937'};"
        self.setStyleSheet(f"QLabel {{ {css} border-radius:5px; padding:2px 6px; font-size:12px; }}")
        kunde = db.one("SELECT * FROM contacts WHERE id=?", (j["contact_id"],)) if j["contact_id"] else None
        self.setToolTip("\n".join(x for x in (
            j["titel"] or "(ohne Titel)", db.contact_label(kunde) if kunde else "", j["ort"] or "",
            f"Status: {j['status']}", f"Liefertermin: {iso_to_de(j['liefertermin'])}" if j["liefertermin"] else "",
            "Doppelklick öffnet") if x))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(22)
        self.setMinimumWidth(10)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def resizeEvent(self, e):
        self.setText(self.fontMetrics().elidedText(self.voll, Qt.ElideRight, self.width() - 14))
        super().resizeEvent(e)

    def mouseDoubleClickEvent(self, e):
        e.accept()
        self.cal.open(self.jid)

    def contextMenuEvent(self, e):
        self.cal.menu(e.globalPos(), self.parent().tag, self.jid)


class _Day(QFrame):
    MAX = 3

    def __init__(self, cal):
        super().__init__()
        self.cal, self.tag = cal, None
        self.setObjectName("calDay")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(5, 4, 5, 4)
        self.lay.setSpacing(3)
        self.setMinimumHeight(66)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

    def fill(self, tag, items, monat):
        self.tag = tag
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        drin, heute = tag.month == monat, tag == date.today()
        bg = T.d("#ffffff" if drin else "#f6f7f9")
        self.setStyleSheet(f"QFrame#calDay {{ background:{bg}; border:{'2px' if heute else '1px'} solid "
                           f"{T.accent() if heute else T.d('#e5e7eb')}; border-radius:6px; }}")
        n = QLabel(str(tag.day))
        col = T.accent() if heute else T.d("#374151" if drin else "#9ca3af")
        n.setStyleSheet(f"color:{col}; font-weight:{700 if heute else 500}; font-size:12px")
        self.lay.addWidget(n)
        zeigen = items if len(items) <= self.MAX else items[:self.MAX - 1]
        for j, liefer in zeigen:
            self.lay.addWidget(_Chip(self.cal, j, liefer))
        if len(items) > len(zeigen):
            m = QPushButton(f"+ {len(items) - len(zeigen)} weitere")
            m.setCursor(Qt.PointingHandCursor)
            m.setStyleSheet(f"QPushButton {{ border:none; background:transparent; color:{T.d('#6b7280')}; "
                            "text-align:left; padding:0 6px; font-size:12px; }")
            m.clicked.connect(lambda: self.cal.more(m, items))
            self.lay.addWidget(m)
        self.lay.addStretch()

    def mouseDoubleClickEvent(self, e):
        self.cal.new(self.tag)

    def contextMenuEvent(self, e):
        self.cal.menu(e.globalPos(), self.tag, None)


class JobCalendar(QWidget):
    def __init__(self, main, owner):
        super().__init__()
        self.main, self.owner = main, owner
        self.monat = date.today().replace(day=1)
        self._year = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        neu = QPushButton("+ Neu")
        neu.setToolTip("Neuer Auftrag")
        neu.setObjectName("primary")
        neu.clicked.connect(lambda: self.new(None))
        bar.addWidget(neu)
        bar.addSpacing(12)
        for text, fn, tip in (("‹", lambda: self.step(-1), "Vorheriger Monat"), ("Heute", self.today, ""),
                              ("›", lambda: self.step(1), "Nächster Monat")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bar.addWidget(b)
        self.titel = QLabel()
        self.titel.setStyleSheet("font-size:17px; font-weight:600; margin-left:10px")
        bar.addWidget(self.titel)
        bar.addStretch()
        self.liefer = QCheckBox("Liefertermine anzeigen")
        self.liefer.setChecked(QSettings("Quittly", "Quittly").value("kalender/liefer", "1") == "1")
        self.liefer.toggled.connect(self._liefer)
        bar.addWidget(self.liefer)
        lay.addLayout(bar)
        g = QGridLayout()
        g.setSpacing(4)
        for c, t in enumerate(TAGE):
            lb = QLabel(t)
            lb.setAlignment(Qt.AlignCenter)
            lb.setObjectName("hint")
            g.addWidget(lb, 0, c)
            g.setColumnStretch(c, 1)
        self.days = []
        for i in range(42):
            d = _Day(self)
            self.days.append(d)
            g.addWidget(d, 1 + i // 7, i % 7)
        self.grid = g
        lay.addLayout(g, 1)
        self.sum = QLabel()
        self.sum.setObjectName("sumLabel")
        self.sum.setAlignment(Qt.AlignRight)
        lay.addWidget(self.sum)

    def _liefer(self, on):
        QSettings("Quittly", "Quittly").setValue("kalender/liefer", "1" if on else "0")
        self.refresh()

    def step(self, n):
        m = self.monat.month - 1 + n
        self.monat = date(self.monat.year + m // 12, m % 12 + 1, 1)
        self.refresh()

    def today(self):
        self.monat = date.today().replace(day=1)
        self.refresh()

    def wheelEvent(self, e):
        if e.angleDelta().y():
            self.step(-1 if e.angleDelta().y() > 0 else 1)

    def refresh(self):
        y = self.main.year()
        if y != self._year:                # Jahr links gewechselt → dorthin springen
            if y and self._year is not None and self.monat.year != y:
                self.monat = date(y, self.monat.month, 1)
            self._year = y
        self.titel.setText(f"{MONATE[self.monat.month - 1]} {self.monat.year}")
        start = self.monat - timedelta(days=self.monat.weekday())
        by, ohne, n_monat = {}, 0, 0
        for j in self.main.db.jobs():
            if j["datum"]:
                by.setdefault(j["datum"][:10], []).append((j, False))
                n_monat += j["datum"][:7] == f"{self.monat:%Y-%m}"
            elif self.main.db.job_open(j):
                ohne += 1
            if self.liefer.isChecked() and j["liefertermin"] and self.main.db.job_open(j):
                by.setdefault(j["liefertermin"][:10], []).append((j, True))
        letzte = 35 if (start + timedelta(days=35)).month != self.monat.month else 42
        for i, d in enumerate(self.days):
            tag = start + timedelta(days=i)
            d.setVisible(i < letzte)
            d.fill(tag, sorted(by.get(tag.isoformat(), []), key=lambda x: (x[1], x[0]["zeit"] or "")), self.monat.month)
        for r in range(6):
            self.grid.setRowStretch(r + 1, 1 if r * 7 < letzte else 0)
        self.sum.setText(f"{n_monat} {'Auftrag' if n_monat == 1 else 'Aufträge'} in diesem Monat"
                         + (f"  ·  {ohne} offene ohne Termin (siehe Liste)" if ohne else "")
                         + "  ·  Doppelklick auf einen Tag legt einen Auftrag an")

    def more(self, btn, items):
        m = QMenu(self)
        for j, liefer in items:
            m.addAction(("Lieferung: " if liefer else "") + (j["titel"] or "(ohne Titel)").replace("&", "&&"),
                        lambda jid=j["id"]: self.open(jid))
        m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def menu(self, pos, tag, jid):
        m = QMenu(self)
        db = self.main.db
        if jid:
            j = db.job(jid)
            m.addAction("Öffnen", lambda: self.open(jid))
            if j["contact_id"]:
                m.addAction("Kunde öffnen", lambda: self.main.open_item("contact", j["contact_id"], self))
            sm = m.addMenu("Status setzen")
            for st in db.job_statuses():
                sm.addAction(st["name"], lambda n=st["name"]: (self.owner.set_status(jid, n), self.main.changed()))
            m.addSeparator()
        m.addAction(f"+ Neuer Auftrag am {tag:%d.%m.%Y}", lambda: self.new(tag))
        m.exec(pos)

    def open(self, jid):
        self.main.open_item("job", jid, self)

    def new(self, tag):
        from .jobs import JobDialog
        JobDialog(self.main, None, self, preset={"datum": tag.isoformat()} if tag else None).exec()
        self.main.changed()
