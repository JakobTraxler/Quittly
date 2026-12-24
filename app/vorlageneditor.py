"""Freier Vorlagen-Editor: Elemente auf der Rechnung anklicken, verschieben, in der Größe ändern, hinzufügen. Die Vorschau ist immer das
echte PDF."""
import copy
import json
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSplitter, QToolButton, QVBoxLayout, QWidget)

from . import freilayout as F
from . import theme as T
from .icons import icon

SEITE_B, SEITE_H = 210.0, 297.0
MUSTER = [dict(beschreibung="Leistung vor Ort", details="Dienstleistung gemäß Vereinbarung", menge=3, einheit="Std", preis=80.0),
          dict(beschreibung="Vor- und Nachbereitung", details="Planung, Abstimmung, Nachbearbeitung", menge=1, einheit="Pauschal", preis=150.0)]
# Eigenschaften je Art: (Schlüssel, Beschriftung, Feldart, Zusatz)
AUSR = [("links", "Links"), ("mitte", "Mitte"), ("rechts", "Rechts")]
DREH = [(0, "Waagrecht"), (90, "Nach oben gedreht"), (270, "Nach unten gedreht")]
SEITE = [("erste", "Nur erste Seite"), ("alle", "Auf jeder Seite")]
EIG = {
    "text": [("text", "Text", "mehr", None), ("schrift", "Schriftart", "schrift", None), ("size", "Größe", "zahl", (4, 72, " pt")),
             ("fett", "Fett", "haken", None), ("kursiv", "Kursiv", "haken", None), ("unter", "Unterstrichen", "haken", None),
             ("farbe", "Farbe", "farbe", None),
             ("ausr", "Ausrichtung", "wahl", AUSR), ("dreh", "Richtung", "wahl", DREH), ("sperr", "Buchstabenabstand", "zahl", (0, 60, " %")),
             ("zeile", "Zeilenabstand", "zahl", (0.9, 3, "")), ("seite", "Seiten", "wahl", SEITE)],
    "flaeche": [("farbe", "Farbe", "farbe", None), ("farbe2", "Verlauf nach", "farbe0", None), ("rund", "Runde Ecken", "zahl", (0, 40, " mm")), ("seite", "Seiten", "wahl", SEITE)],
    "linie": [("farbe", "Farbe", "farbe", None), ("dicke", "Dicke", "zahl", (0.05, 5, " mm")), ("strich", "Gestrichelt", "haken", None), ("seite", "Seiten", "wahl", SEITE)],
    "logo": [("seite", "Seiten", "wahl", SEITE)],
    "bild": [("pfad", "Bild", "datei", None), ("seite", "Seiten", "wahl", SEITE)],
    "qr": [("text", "Text darunter", "zeile", None)],
    "daten": [("felder", "Angaben", "felder", None), ("schrift", "Schriftart", "schrift", None), ("size", "Größe", "zahl", (4, 30, " pt")),
              ("farbe", "Farbe Beschriftung", "farbe", None), ("wert_farbe", "Farbe Werte", "farbe", None), ("wert_fett", "Werte fett", "haken", None),
              ("wert_ausr", "Werte", "wahl", AUSR), ("spalte", "Werte beginnen bei", "zahl", (5, 150, " mm")),
              ("abstand", "Zeilenabstand", "zahl", (2, 20, " mm"))],
    "tabelle": [("spalten", "Spalten", "spalten", None), ("schrift", "Schriftart", "schrift", None), ("size", "Größe", "zahl", (5, 20, " pt")),
                ("farbe", "Schriftfarbe", "farbe", None),
                ("kopf_size", "Größe Kopfzeile", "zahl", (5, 20, " pt")), ("kopf_fett", "Kopfzeile fett", "haken", None),
                ("kopf_text", "Schrift Kopfzeile", "farbe", None), ("kopf_farbe", "Hintergrund Kopfzeile", "farbe0", None),
                ("linie", "Linien oben und unten", "farbe0", None), ("dicke", "Dicke dieser Linien", "zahl", (0.05, 3, " mm")), ("trenner", "Linien zwischen Zeilen", "farbe0", None),
                ("zebra", "Jede zweite Zeile", "farbe0", None)],
    "summe": [("titel", "Beschriftung", "zeile", None), ("schrift", "Schriftart", "schrift", None), ("size", "Größe", "zahl", (6, 40, " pt")),
              ("farbe", "Schriftfarbe", "farbe", None), ("balken", "Hintergrund", "farbe0", None), ("netto", "Zeile „netto“ zeigen", "haken", None),
              ("abstand", "Abstand nach oben", "zahl", (0, 80, " mm"))],
    "hinweis": [("schrift", "Schriftart", "schrift", None), ("size", "Größe", "zahl", (6, 20, " pt")), ("farbe", "Farbe", "farbe", None),
                ("abstand", "Abstand nach oben", "zahl", (0, 80, " mm"))],
    "schluss": [("schrift", "Schriftart", "schrift", None), ("size", "Größe", "zahl", (6, 20, " pt")), ("farbe", "Farbe", "farbe", None),
                ("abstand", "Abstand nach oben", "zahl", (0, 80, " mm"))]}


def muster_doc(db, typ, tpl):
    heute = date.today()
    return dict(typ=typ, nummer="", datum=heute.isoformat(), faellig=(heute + timedelta(days=int(tpl.get("tage") or 14))).isoformat(),
                lieferdatum=heute.isoformat(), empfaenger="Musterfirma GmbH\nMaria Muster\nHauptstraße 1\n4020 Linz\nÖsterreich",
                betreff="Beispiel", anrede=tpl.get("anrede") or "", einleitung=tpl.get("einleitung") or "", schluss=tpl.get("schluss") or "",
                kundennummer="1001", _tpl=tpl)


def seitenbild(db, typ, tpl, ordner, breite=1300, boxen=None, items=None):
    """Vorlage mit Beispieldaten als Bild (erste Seite)."""
    from .erkennung import pdf_bilder
    from .pdf_rechnung import render_pdf
    p = Path(ordner) / "vorschau.pdf"
    render_pdf(db, muster_doc(db, typ, tpl), items or MUSTER, p, boxen=boxen)
    b = pdf_bilder(p, ordner, 1, breite)
    return QPixmap(str(b[0])) if b else QPixmap()


class Blatt(QWidget):
    """Die Rechnungsseite mit Rahmen und Griffen."""
    gewaehlt = Signal(object)
    bewegt = Signal(int, float, float, float, float, bool)      # Index, dx, dy, dw, dh, fertig
    doppel = Signal(int)

    def __init__(self):
        super().__init__()
        self.pix, self.boxen, self.arten, self.akt, self.gedreht = QPixmap(), {}, {}, None, set()
        self.zoom, self.drag, self.linien, self.ueber = 3.2, None, [], None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.groesse(3.2)

    def groesse(self, z):
        self.zoom = max(1.5, min(z, 9))
        self.setFixedSize(int(SEITE_B * self.zoom), int(SEITE_H * self.zoom))
        self.update()

    def r(self, b):
        z = self.zoom
        return QRectF(b[0] * z, b[1] * z, max(b[2] * z, 4), max(b[3] * z, 4))

    def aktuell(self):
        b = self.boxen.get(self.akt)
        if b and self.drag:
            d = self.drag["d"]
            return (b[0] + d[0], b[1] + d[1], max(b[2] + d[2], 1), max(b[3] + d[3], 0 if self.arten.get(self.akt) == "linie" else 1))
        return b

    def griffe(self):
        b = self.aktuell()
        if not b:
            return {}
        r = self.r(b)
        t = self.arten.get(self.akt)
        if self.akt in self.gedreht:                    # gedrehter Text: die Länge läuft senkrecht
            return {"u": QPointF(r.center().x(), r.bottom())}
        g = {"o": QPointF(r.right(), r.center().y())}
        if t in ("flaeche", "logo", "bild"):
            g["u"], g["ou"] = QPointF(r.center().x(), r.bottom()), r.bottomRight()
        return g

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.SmoothPixmapTransform | QPainter.Antialiasing)
        p.fillRect(self.rect(), Qt.white)
        if not self.pix.isNull():
            p.drawPixmap(self.rect(), self.pix)
        blau = QColor("#2563eb")
        if self.ueber is not None and self.ueber != self.akt and self.ueber in self.boxen:
            p.setPen(QPen(blau, 1, Qt.DotLine))
            p.drawRect(self.r(self.boxen[self.ueber]))
        b = self.aktuell()
        if b:
            p.setPen(QPen(blau, 1.6))
            if self.drag:
                p.setBrush(QColor(37, 99, 235, 30))
            p.drawRect(self.r(b))
            p.setBrush(Qt.white)
            for g in self.griffe().values():
                p.drawRect(QRectF(g.x() - 4.5, g.y() - 4.5, 9, 9))
        p.setPen(QPen(QColor("#db2777"), 1))
        for art, v in self.linien:
            p.drawLine(QPointF(v * self.zoom, 0), QPointF(v * self.zoom, self.height())) if art == "x" else \
                p.drawLine(QPointF(0, v * self.zoom), QPointF(self.width(), v * self.zoom))
        p.end()

    def treffer(self, pos):
        """Oberstes, bei Überlappung kleinstes Element unter der Maus."""
        t = [(b[2] * b[3], -i, i) for i, b in self.boxen.items() if self.r(b).adjusted(-3, -3, 3, 3).contains(pos)]
        return min(t)[2] if t else None

    def mousePressEvent(self, e):
        pos = e.position()
        for k, g in self.griffe().items():
            if (g - pos).manhattanLength() < 13:
                self.drag = dict(art=k, von=pos, d=[0, 0, 0, 0], los=False)
                return
        i = self.treffer(pos)
        if i != self.akt:
            self.akt = i
            self.gewaehlt.emit(i)
        if i is not None and e.button() == Qt.LeftButton:
            self.drag = dict(art="m", von=pos, d=[0, 0, 0, 0], los=False)
        self.update()

    def mouseMoveEvent(self, e):
        if not self.drag:
            u = self.treffer(e.position())
            if u != self.ueber:
                self.ueber = u
                self.update()
            self.setCursor(Qt.SizeAllCursor if u is not None else Qt.ArrowCursor)
            return
        v = e.position() - self.drag["von"]
        if not self.drag["los"] and v.manhattanLength() < 4:
            return
        self.drag["los"] = True
        dx, dy = v.x() / self.zoom, v.y() / self.zoom
        b, a = self.boxen[self.akt], self.drag["art"]
        self.linien = []
        if a == "m":
            if self.arten.get(self.akt) in F.FLUSS and self.arten.get(self.akt) != "tabelle" and dy + b[1] < 0:
                dy = -b[1]
            if not e.modifiers() & Qt.AltModifier:
                dx, dy = self._einrasten(b, dx, dy)
            self.drag["d"] = [dx, dy, 0, 0]
        else:
            self.drag["d"] = [0, 0, dx if "o" in a else 0, dy if "u" in a else 0]
            if not e.modifiers() & Qt.AltModifier and "o" in a:
                for z in self._ziele("x"):
                    if abs(b[0] + b[2] + dx - z) < 1.2:
                        self.drag["d"][2] = z - b[0] - b[2]
                        self.linien = [("x", z)]
                        break
        self.update()

    def _ziele(self, achse):
        k = 0 if achse == "x" else 1
        out = [20, 105, 195, 0, 210] if achse == "x" else [0, 297]
        for i, b in self.boxen.items():
            if i != self.akt:
                out += [b[k], b[k] + b[k + 2]]
        return out

    def _einrasten(self, b, dx, dy):
        for achse, d, k in (("x", dx, 0), ("y", dy, 1)):
            best = None
            for z in self._ziele(achse):
                for kante in (b[k], b[k] + b[k + 2], b[k] + b[k + 2] / 2 if achse == "x" else b[k]):
                    ab = z - (kante + d)
                    if abs(ab) < 1.1 and (best is None or abs(ab) < abs(best[0])):
                        best = (ab, z)
            if best:
                self.linien.append((achse, best[1]))
                if achse == "x":
                    dx += best[0]
                else:
                    dy += best[0]
        return dx, dy

    def mouseReleaseEvent(self, _e):
        d, self.drag, self.linien = self.drag, None, []
        if d and d["los"]:
            self.bewegt.emit(self.akt, *d["d"], True)
        self.update()

    def mouseDoubleClickEvent(self, e):
        i = self.treffer(e.position())
        self.drag = None
        if i is not None:
            self.doppel.emit(i)

    def leaveEvent(self, _e):
        self.ueber = None
        self.update()


class Farbknopf(QToolButton):
    gewaehlt = Signal(str)

    def __init__(self, wert, akzent, ohne=False):
        super().__init__()
        self.akzent = akzent
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        m = QMenu(self)
        m.addAction("Farbe der Vorlage", lambda: self.nimm("akzent"))
        for n, c in (("Schwarz", "#000000"), ("Dunkelgrau", "#1f2937"), ("Grau", "#6b7280"), ("Hellgrau", "#f3f4f6"), ("Weiß", "#ffffff")):
            m.addAction(self._bild(c), n, lambda c=c: self.nimm(c))
        m.addAction("Andere Farbe …", self.dialog)
        if ohne:
            m.addSeparator()
            m.addAction("Keine", lambda: self.nimm(""))
        self.setMenu(m)
        self.zeig(wert)

    def _bild(self, c):
        from PySide6.QtGui import QIcon
        p = QPixmap(16, 16)
        p.fill(QColor(self.akzent if c == "akzent" else c or "#ffffff"))
        q = QPainter(p)
        q.setPen(QColor("#9ca3af"))
        q.drawRect(0, 0, 15, 15)
        if not c:
            q.drawLine(0, 15, 15, 0)
        q.end()
        return QIcon(p)

    def zeig(self, c):
        self.wert = c or ""
        self.setIcon(self._bild(self.wert))
        self.setText(" " + ("Farbe der Vorlage" if c == "akzent" else "Keine" if not c else c))

    def nimm(self, c):
        self.zeig(c)
        self.gewaehlt.emit(c)

    def dialog(self):
        c = QColorDialog.getColor(QColor(self.akzent if self.wert == "akzent" else self.wert or "#ffffff"), self, "Farbe wählen")
        if c.isValid():
            self.nimm(c.name())


class LayoutEditor(QDialog):
    """layout: Startliste. Nach „Übernehmen“ steht das Ergebnis in self.layout_ (Liste). fest=True: im Reiter statt als Fenster."""
    geaendert = Signal()

    def __init__(self, db, typ, tpl, layout, name="", parent=None, hinweise=(), fest=False):
        super().__init__(parent)
        self.fest = fest
        if fest:
            self.setWindowFlags(Qt.Widget)
        from .dialogs import DialogHeader, dialog_footer
        self.db, self.typ, self.tpl = db, typ, dict(tpl, stil="frei")
        self.el = copy.deepcopy(layout)
        self.start, self.akz0 = json.dumps(self.el, sort_keys=True), self.tpl.get("akzent")
        self.zurueck_, self.vor_, self.akt, self.sperre = [], [], None, False
        self.tmp = Path(tempfile.mkdtemp(prefix="quittly_layout_"))
        self.setWindowTitle("Layout bearbeiten")
        if not fest:
            self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
            self.resize(1380, 880)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*((0, 0, 0, 0) if fest else (18, 12, 18, 12)))
        if not fest:
            lay.addWidget(DialogHeader("pinsel", "#7c3aed", f"Layout: {name}" if name else "Layout bearbeiten",
                                       "Anklicken, ziehen, rechts einstellen – die Vorschau ist das echte PDF", hilfe="layout"))
        sp = QSplitter(Qt.Horizontal)
        # links
        li = QWidget()
        ll = QVBoxLayout(li)
        ll.setContentsMargins(0, 0, 0, 0)
        self.b_neu = QPushButton("+ Element")
        self.b_neu.setObjectName("primary")
        m = QMenu(self.b_neu)
        for t in ("text", "flaeche", "linie", "logo", "bild", "qr"):
            m.addAction(F.ARTEN[t], lambda t=t: self.dazu(F.neu(t, x=40, y=90)))
        ang = m.addMenu("Angabe einfügen")
        for p, n in F.PLATZHALTER:
            ang.addAction(n, lambda p=p: self.dazu(F.neu("text", x=40, y=90, w=80, text=p)))
        m.addSeparator()
        self.m_fest = {t: m.addAction(F.ARTEN[t], lambda t=t: self.dazu(F.neu(t, **({"y": 145} if t == "tabelle" else {"y": 60}))))
                       for t in ("daten",) + F.FLUSS}
        m.aboutToShow.connect(lambda: [a.setEnabled(not any(e["t"] == t for e in self.el)) for t, a in self.m_fest.items()])
        self.b_neu.setMenu(m)
        ll.addWidget(self.b_neu)
        self.liste = QListWidget()
        self.liste.setDragDropMode(QListWidget.InternalMove)
        self.liste.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self.umordnen))
        self.liste.currentRowChanged.connect(self._listenwahl)
        ll.addWidget(self.liste, 1)
        h = QLabel("Unten in der Liste = vorne auf dem Blatt")
        h.setObjectName("hint")
        ll.addWidget(h)
        sp.addWidget(li)
        # Mitte
        mi = QWidget()
        ml = QVBoxLayout(mi)
        ml.setContentsMargins(0, 0, 0, 0)
        r = QHBoxLayout()
        self.b_z, self.b_v = QPushButton("Rückgängig"), QPushButton("Wiederholen")
        self.b_z.clicked.connect(self.zurueck)
        self.b_v.clicked.connect(self.vor)
        r.addWidget(self.b_z)
        r.addWidget(self.b_v)
        r.addStretch()
        self.lang = QCheckBox("Mit vielen Positionen")
        self.lang.setToolTip("Zeigt, wie die erste Seite aussieht, wenn die Rechnung über mehrere Seiten geht")
        self.lang.toggled.connect(lambda *_: self.malen())
        r.addWidget(self.lang)
        for t, f in (("−", 0.85), ("+", 1.18)):
            b = QPushButton(t)
            b.setFixedWidth(36)
            b.clicked.connect(lambda _=False, f=f: self.blatt.groesse(self.blatt.zoom * f))
            r.addWidget(b)
        ml.addLayout(r)
        self.blatt = Blatt()
        self.blatt.gewaehlt.connect(self.waehlen)
        self.blatt.bewegt.connect(self.bewegt)
        self.blatt.doppel.connect(self._doppel)
        self.sc = QScrollArea()
        self.sc.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.sc.setStyleSheet(f"QScrollArea {{ background: {T.d('#e5e7eb')}; }}")
        self.sc.setWidget(self.blatt)
        self.sc.viewport().installEventFilter(self)
        ml.addWidget(self.sc, 1)
        sp.addWidget(mi)
        # rechts
        self.re = QScrollArea()
        self.re.setWidgetResizable(True)
        self.re.setFrameShape(QFrame.NoFrame)
        sp.addWidget(self.re)
        sp.setSizes([210, 780, 370])
        lay.addWidget(sp, 1)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet(f"color: {T.c('#c2410c')};")
        lay.addWidget(self.warn)
        if hinweise:
            lb = QLabel("Bitte ansehen: " + " · ".join(hinweise))
            lb.setWordWrap(True)
            lb.setObjectName("infoCard")
            lb.setMargin(8)
            lay.insertWidget(1, lb)
        foot = dialog_footer([], "Übernehmen", self.fertig, "Abbrechen", self.reject)
        foot.save_btn.setDefault(False)
        foot.save_btn.setAutoDefault(False)
        lay.addWidget(foot)
        foot.setVisible(not fest)
        for k, fn in ((QKeySequence.Undo, self.zurueck), (QKeySequence.Redo, self.vor)):
            QShortcut(k, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.blatt.installEventFilter(self)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(220)
        self.timer.timeout.connect(self.malen)
        self.neu_liste()
        self.waehlen(None)
        self.malen()

    # ------------------------------------------------------------ Zustand
    def merken(self):
        s = json.dumps(self.el)
        if not self.zurueck_ or self.zurueck_[-1] != s:
            self.zurueck_.append(s)
            del self.zurueck_[:-100]
        self.vor_.clear()

    def _springen(self, von, nach):
        if not von:
            return
        nach.append(json.dumps(self.el))
        self.el = json.loads(von.pop())
        self.neu_liste()
        self.waehlen(self.akt if self.akt is not None and self.akt < len(self.el) else None)
        self.malen()

    def zurueck(self):
        self._springen(self.zurueck_, self.vor_)

    def vor(self):
        self._springen(self.vor_, self.zurueck_)

    def akzent(self):
        a = (self.tpl.get("akzent") or "#E74011").strip()
        return T.accent() if a.lower() == "programm" else a

    def malen(self):
        self.timer.stop()
        bx = {}
        tpl = dict(self.tpl, layout=json.dumps(self.el))
        items = [dict(MUSTER[i % 2], beschreibung=f"Position {i + 1}") for i in range(30)] if self.lang.isChecked() else None
        try:
            self.blatt.pix = seitenbild(self.db, self.typ, tpl, self.tmp, 1500, bx, items)
        except Exception as e:  # noqa: BLE001
            self.warn.setText(f"Die Vorschau ließ sich nicht zeichnen: {e}")
            return
        self.blatt.boxen = bx
        self.blatt.arten = {i: e["t"] for i, e in enumerate(self.el)}
        self.blatt.gedreht = {i for i, e in enumerate(self.el) if e.get("dreh")}
        self.blatt.akt = self.akt
        self.blatt.update()
        f = F.pflicht(self.el) if self.typ == "Rechnung" else []
        self.warn.setText("Für eine gültige Rechnung fehlt noch: " + ", ".join(f) if f else "")
        self.b_z.setEnabled(bool(self.zurueck_))
        self.b_v.setEnabled(bool(self.vor_))
        self.geaendert.emit()

    def anders(self):
        return json.dumps(self.el, sort_keys=True) != self.start or self.tpl.get("akzent") != self.akz0

    # ------------------------------------------------------------ Liste
    def titel(self, e):
        if e["t"] == "text":
            return (e["text"].replace("\n", " ").strip() or "Text")[:34]
        return F.ARTEN[e["t"]]

    def neu_liste(self):
        self.sperre = True
        self.liste.clear()
        ic = {"text": "stift", "flaeche": "box", "linie": "link", "logo": "bild", "bild": "bild"}
        for i, e in enumerate(self.el):
            try:
                it = QListWidgetItem(icon(ic.get(e["t"], "rechnung"), "#64748b", 16), self.titel(e))
            except KeyError:
                it = QListWidgetItem(self.titel(e))
            it.setData(Qt.UserRole, i)
            self.liste.addItem(it)
        self.liste.setCurrentRow(self.akt if self.akt is not None else -1)
        self.sperre = False

    def umordnen(self):
        neu = [self.liste.item(r).data(Qt.UserRole) for r in range(self.liste.count())]
        if sorted(neu) != list(range(len(self.el))) or neu == sorted(neu):
            return
        self.merken()
        self.el = [self.el[i] for i in neu]
        self.akt = neu.index(self.akt) if self.akt is not None else None
        self.neu_liste()
        self.malen()

    def _listenwahl(self, r):
        if not self.sperre and r >= 0:
            self.waehlen(r)

    def _doppel(self, i):
        self.waehlen(i)
        w = self.re.widget().findChild(QPlainTextEdit) if self.re.widget() else None
        if w:
            w.setFocus()
            w.selectAll()

    def waehlen(self, i):
        self.akt = i
        self.blatt.akt = i
        self.blatt.update()
        self.sperre = True
        self.liste.setCurrentRow(i if i is not None else -1)
        self.sperre = False
        self.eigenschaften()

    # ------------------------------------------------------------ Ändern
    def dazu(self, e):
        self.merken()
        ziel = len(self.el)
        if e["t"] == "flaeche":                   # Flächen nach hinten, sonst verdecken sie alles
            ziel = 0
        self.el.insert(ziel, e)
        self.akt = ziel
        self.neu_liste()
        self.waehlen(ziel)
        self.malen()
        if e["t"] == "bild" and not e["pfad"]:
            self.bild_waehlen()

    def loeschen(self):
        if self.akt is None:
            return
        self.merken()
        del self.el[self.akt]
        self.akt = None
        self.neu_liste()
        self.waehlen(None)
        self.malen()

    def verdoppeln(self):
        if self.akt is None or self.el[self.akt]["t"] in F.FLUSS + ("daten",):
            return
        e = copy.deepcopy(self.el[self.akt])
        e["x"], e["y"] = min(e["x"] + 5, 200), min(e["y"] + 5, 290)
        self.merken()
        self.el.insert(self.akt + 1, e)
        self.akt += 1
        self.neu_liste()
        self.waehlen(self.akt)
        self.malen()

    def bewegt(self, i, dx, dy, dw, dh, _fertig=True):
        e = self.el[i]
        self.merken()
        if e.get("dreh"):
            dw, dh = dh, 0
        e["x"] = round(max(-10, min(e["x"] + dx, 205)), 2)
        e["w"] = round(max(2, min(e["w"] + dw, 230)), 2)
        if e["t"] in F.FLUSS and e["t"] != "tabelle":
            e["abstand"] = round(max(0, min(e["abstand"] + dy, 150)), 2)
        else:
            e["y"] = round(max(-10, min(e["y"] + dy, 293)), 2)
        if "h" in e:
            e["h"] = round(max(0 if e["t"] == "linie" else 0.2, min(e["h"] + dh, 310)), 2)
        if e["t"] == "qr" and dw:
            e["w"] = max(e["w"], 18)
        self.eigenschaften()
        self.malen()

    def setze(self, k, v):
        if self.sperre or self.akt is None:
            return
        e = self.el[self.akt]
        if e.get(k) == v:
            return
        self.merken()
        e[k] = v
        if k == "text" and e["t"] == "text":
            it = self.liste.item(self.akt)
            if it:
                it.setText(self.titel(e))
        self.timer.start()

    def eventFilter(self, o, e):
        if o is self.sc.viewport() and e.type() == QEvent.Resize and not getattr(self, "_gross", False):
            self._gross = True
            QTimer.singleShot(0, lambda: self.blatt.groesse((self.sc.viewport().width() - 24) / SEITE_B))
        if o is self.blatt and e.type() == QEvent.KeyPress and self.akt is not None:
            s = 5 if e.modifiers() & Qt.ShiftModifier else 0.5
            d = {Qt.Key_Left: (-s, 0), Qt.Key_Right: (s, 0), Qt.Key_Up: (0, -s), Qt.Key_Down: (0, s)}.get(e.key())
            if d:
                self.bewegt(self.akt, d[0], d[1], 0, 0)
                return True
            if e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
                self.loeschen()
                return True
            if e.key() == Qt.Key_D and e.modifiers() & Qt.ControlModifier:
                self.verdoppeln()
                return True
        return super().eventFilter(o, e)

    # ------------------------------------------------------------ Eigenschaften rechts
    def eigenschaften(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 0, 6, 0)
        if self.akt is None:
            lb = QLabel("Klick ein Element auf dem Blatt an.\n\nZiehen verschiebt es, die weißen Griffe ändern die Größe. Pfeiltasten "
                        "schieben fein (mit Umschalt grob), Entf löscht. Mit gedrückter Alt-Taste rastet nichts ein.")
            lb.setWordWrap(True)
            lb.setObjectName("hint")
            v.addWidget(lb)
            f = QFormLayout()
            a = Farbknopf(self.akzent(), self.akzent())
            a.menu().actions()[0].setVisible(False)
            a.gewaehlt.connect(self.vorlagenfarbe)
            f.addRow("Farbe der Vorlage", a)
            v.addSpacing(12)
            v.addLayout(f)
            v.addStretch()
            self.re.setWidget(w)
            return
        e = self.el[self.akt]
        t = QLabel(f"<b>{F.ARTEN[e['t']]}</b>")
        v.addWidget(t)
        f = QFormLayout()
        f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.sperre = True
        for k, bes, art, zus in EIG[e["t"]]:
            f.addRow(bes, self.feld(e, k, art, zus))
        masse = [("x", "Von links", -10, 205), ("w", "Breite", 2, 230)]
        if e["t"] not in F.FLUSS or e["t"] == "tabelle":
            masse.insert(1, ("y", "Von oben", -10, 293))
        if e["t"] in ("flaeche", "logo", "bild"):
            masse.append(("h", "Höhe", 0.2, 310))
        for k, bes, a, b in masse:
            f.addRow(bes, self.feld(e, k, "zahl", (a, b, " mm")))
        v.addLayout(f)
        r = QHBoxLayout()
        if e["t"] not in F.FLUSS + ("daten",):
            b = QPushButton("Verdoppeln")
            b.clicked.connect(self.verdoppeln)
            r.addWidget(b)
        b = QPushButton("Löschen")
        b.clicked.connect(self.loeschen)
        r.addWidget(b)
        r.addStretch()
        v.addLayout(r)
        if e["t"] in ("hinweis", "schluss"):
            lb = QLabel("Den Text selbst änderst du in der Vorlage unter „Summen & Zahlung“ und „Schluss“.")
            lb.setWordWrap(True)
            lb.setObjectName("hint")
            v.addWidget(lb)
        v.addStretch()
        self.sperre = False
        self.re.setWidget(w)

    def feld(self, e, k, art, zus):
        s = lambda x: self.setze(k, x)
        if art == "mehr":
            box = QWidget()
            l_ = QVBoxLayout(box)
            l_.setContentsMargins(0, 0, 0, 0)
            t = QPlainTextEdit(e[k])
            t.setMinimumHeight(110)
            t.textChanged.connect(lambda: s(t.toPlainText()))
            l_.addWidget(t)
            b = QToolButton()
            b.setText("Angabe einfügen")
            b.setPopupMode(QToolButton.InstantPopup)
            m = QMenu(b)
            for p, n in F.PLATZHALTER:
                m.addAction(n, lambda p=p: t.insertPlainText(p))
            b.setMenu(m)
            l_.addWidget(b)
            return box
        if art == "zeile":
            w = QLineEdit(str(e[k] or ""))
            w.textChanged.connect(s)
            return w
        if art == "zahl":
            w = QDoubleSpinBox()
            w.setRange(zus[0], zus[1])
            w.setSuffix(zus[2])
            w.setDecimals(2 if zus[1] <= 5 else 1)
            w.setSingleStep(0.05 if zus[1] <= 5 else 0.5)
            w.setValue(float(e[k] or 0))
            w.setKeyboardTracking(False)
            w.valueChanged.connect(lambda x: s(round(x, 2)))
            return w
        if art == "haken":
            w = QCheckBox()
            w.setChecked(bool(e[k]))
            w.toggled.connect(s)
            return w
        if art in ("farbe", "farbe0"):
            w = Farbknopf(e[k], self.akzent(), art == "farbe0")
            w.gewaehlt.connect(s)
            return w
        if art == "wahl":
            w = QComboBox()
            for d, n in zus:
                w.addItem(n, d)
            w.setCurrentIndex(max(w.findData(e[k]), 0))
            w.currentIndexChanged.connect(lambda *_: s(w.currentData()))
            return w
        if art == "schrift":
            from .pdf_rechnung import FAMILY
            w = QFontComboBox()
            w.setEditable(False)
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(8)
            w.setCurrentFont(QFont(e[k] or FAMILY))
            w.currentFontChanged.connect(lambda x: s(x.family()))
            return w
        if art == "datei":
            w = QPushButton(Path(e[k]).name if e[k] else "Bild wählen …")
            w.clicked.connect(self.bild_waehlen)
            return w
        # Angaben bzw. Spalten: Haken + eigene Beschriftung
        alle = [(x, F.FELD[x][0]) for x in F.FELD] if art == "felder" else F.SPALTEN
        w = QListWidget()
        w.setDragDropMode(QListWidget.InternalMove)
        w.setFixedHeight(30 * len(alle) + 14)
        for x, n in sorted(alle, key=lambda a: e[k].index(a[0]) if a[0] in e[k] else 99):
            it = QListWidgetItem((e.get("titel") or {}).get(x) or n)
            it.setData(Qt.UserRole, (x, n))
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable | Qt.ItemIsEditable | Qt.ItemIsDragEnabled)
            it.setCheckState(Qt.Checked if x in e[k] else Qt.Unchecked)
            w.addItem(it)
        w.setToolTip("Haken = anzeigen · Doppelklick = umbenennen · Ziehen = Reihenfolge")

        def lies(*_):
            if self.sperre or self.akt is None or self.el[self.akt] is not e:
                return
            da = [(w.item(i).data(Qt.UserRole), w.item(i).text().strip(), w.item(i).checkState() == Qt.Checked) for i in range(w.count())]
            neu = [d[0] for d, _t, an in da if an and d]
            tit = {d[0]: t for d, t, _a in da if d and t and t != d[1]}
            if art == "spalten" and ("beschreibung" not in neu or "gesamt" not in neu):
                self.warn.setText("Beschreibung und Gesamtpreis müssen in der Tabelle bleiben.")
                neu = [x for x in neu] + [x for x in ("beschreibung", "gesamt") if x not in neu]
            if neu != e[k] or tit != (e.get("titel") or {}):
                self.merken()
                e[k], e["titel"] = neu, tit
                self.timer.start()
        w.itemChanged.connect(lies)
        w.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, lies))
        return w

    def vorlagenfarbe(self, c):
        self.tpl["akzent"] = c
        self.malen()
        self.eigenschaften()

    def bild_waehlen(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Bild wählen", "", "Bilder (*.png *.jpg *.jpeg)")
        if not fn or self.akt is None:
            return
        from .imaging import ImageError, import_image
        try:
            from datetime import datetime               # eigener Name: gleichnamige Bilder überschreiben sich sonst gegenseitig
            p = import_image(fn, self.db.data_dir / f"vorlage_{Path(fn).stem}_{datetime.now():%Y%m%d%H%M%S}").name
        except ImageError as x:
            QMessageBox.warning(self, "Bild nicht lesbar", str(x))
            return
        self.setze("pfad", p)
        self.eigenschaften()

    # ------------------------------------------------------------ Ende
    def fertig(self):
        f = F.pflicht(self.el) if self.typ == "Rechnung" else []
        if f and QMessageBox.question(self, "Pflichtangaben fehlen", "Auf der Rechnung fehlt: " + ", ".join(f) + ".\n\nOhne diese Angaben ist "
                                      "sie nicht vollständig. Trotzdem übernehmen?") != QMessageBox.Yes:
            return
        self.layout_ = self.el
        self.accept()

    def reject(self):
        if self.fest:                       # Esc im Reiter schließt nichts
            return
        if self.anders() and QMessageBox.question(
                self, "Änderungen verwerfen?", "Deine Änderungen am Layout gehen verloren.") != QMessageBox.Yes:
            return
        super().reject()

    def done(self, r):
        self.timer.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().done(r)


class EditorSeite(QWidget):
    """Layout einer Vorlage bearbeiten – öffnet sich im Reiter „Vorlagen“ über „Layout bearbeiten …“."""
    zurueck = Signal()

    def __init__(self, main):
        super().__init__()
        from .hilfe import InfoKnopf
        self.main, self.db = main, main.db
        self.ed = self.tid = self.gespeichert = None
        self.typ, self.werte = "Rechnung", None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        r = QHBoxLayout()
        r.setSpacing(10)
        self.c_typ, self.c_tpl = QComboBox(), QComboBox()
        self.c_typ.addItems(["Rechnung", "Angebot"])
        self.c_tpl.setMinimumWidth(260)
        self.c_typ.activated.connect(lambda *_: self._wahl(True))
        self.c_tpl.activated.connect(lambda *_: self._wahl(False))
        self.b_zur = QPushButton("← Zurück zu den Vorlagen")
        self.b_zur.clicked.connect(lambda *_: self.darf_weg() and self.zurueck.emit())
        r.addWidget(self.b_zur)
        r.addWidget(self.c_typ)
        r.addWidget(self.c_tpl)
        self.hin = QLabel()
        self.hin.setObjectName("hint")
        r.addWidget(self.hin)
        r.addWidget(InfoKnopf("layout"))
        r.addStretch()
        lay.addLayout(r)
        self.platz = QVBoxLayout()
        lay.addLayout(self.platz, 1)
        foot = QFrame()
        foot.setObjectName("dlgFoot")
        f = QHBoxLayout(foot)
        f.setContentsMargins(4, 10, 4, 6)
        self.st = QLabel()
        f.addWidget(self.st, 1)
        self.b_weg, self.b_sav = QPushButton("Verwerfen"), QPushButton("Speichern")
        self.b_sav.setObjectName("primary")
        self.b_weg.clicked.connect(lambda *_: self.verwerfen())
        self.b_sav.clicked.connect(lambda *_: self.speichern())
        f.addWidget(self.b_weg)
        f.addWidget(self.b_sav)
        lay.addWidget(foot)

    def _liste(self):
        self.c_typ.setCurrentText(self.typ)
        self.c_tpl.clear()
        for t in self.db.templates(self.typ):
            self.c_tpl.addItem(t["name"], t["id"])
        self.c_tpl.setCurrentIndex(max(self.c_tpl.findData(self.tid), 0))

    def zeigen(self):
        """Reiter geöffnet."""
        ids = [t["id"] for t in self.db.templates(self.typ)]
        if self.ed is None or self.tid not in ids:
            self.laden(self.typ, self.tid if self.tid in ids else None)
        elif not self.offen():
            self.laden(self.typ, self.tid, self.werte)      # Texte können inzwischen in „Vorlagen“ geändert worden sein
        else:
            self._liste()

    def _wahl(self, typ):
        if not self.darf_weg():
            self._liste()
            return
        self.laden(self.c_typ.currentText(), None if typ else self.c_tpl.currentData())

    def laden(self, typ, tid=None, werte=None):
        """werte: noch nicht gespeicherte Eingaben aus dem Reiter „Vorlagen“ – werden beim Speichern mitgenommen."""
        self.typ, self.werte = typ, werte
        ids = [t["id"] for t in self.db.templates(typ)]
        self.tid = tid if tid in ids else (ids[0] if ids else None)
        tpl = dict(self.db.template(self.tid, typ))
        tpl.update({k: v for k, v in (werte or {}).items() if k != "name"})
        self.eigen = bool((tpl.get("stil") or "") == "frei" and F.lesen(tpl))
        self._ed_weg()
        self.ed = LayoutEditor(self.db, typ, tpl, F.lesen(tpl) if self.eigen else F.aus_stil(tpl), parent=self, fest=True)
        self.tpl = tpl
        self.platz.addWidget(self.ed)
        self.ed.geaendert.connect(self._status)
        self.ed.show()
        self._liste()
        self.hin.setText("" if self.eigen else "Mitgelieferte Gestaltung – beim Speichern entsteht eine Kopie")
        self._status()

    def _ed_weg(self):
        if self.ed is not None:
            self.ed.timer.stop()
            shutil.rmtree(self.ed.tmp, ignore_errors=True)
            self.platz.removeWidget(self.ed)
            self.ed.hide()
            self.ed.deleteLater()
            self.ed = None

    def offen(self):
        return self.ed is not None and self.ed.anders()

    def _status(self):
        o = self.offen()
        self.b_sav.setEnabled(o)
        self.b_weg.setEnabled(o)
        self.st.setText(f"<b style='color:{T.d('#b45309')}'>Nicht gespeichert</b>" if o else
                        f"<span style='color:{T.d('#15803d')}'>Gespeichert</span>" if self.eigen else "")

    def verwerfen(self):
        self.laden(self.typ, self.tid, self.werte)

    def speichern(self):
        """False = nicht gespeichert (Pflichtangaben fehlen und der Benutzer will das noch ändern)."""
        ed = self.ed
        if not self.offen():
            return True
        f = F.pflicht(ed.el) if self.typ == "Rechnung" else []
        if f and QMessageBox.question(self, "Pflichtangaben fehlen", "Auf der Rechnung fehlt: " + ", ".join(f) + ".\n\nOhne diese Angaben ist "
                                      "sie nicht vollständig. Trotzdem speichern?") != QMessageBox.Yes:
            return False
        name = (self.werte or {}).get("name") or self.c_tpl.itemText(max(self.c_tpl.findData(self.tid), 0)) or "Vorlage"
        d = {k: v for k, v in self.tpl.items() if k not in ("id", "name", "typ", "standard")}
        d.update(stil="frei", layout=json.dumps(ed.el, ensure_ascii=False), akzent=ed.tpl["akzent"])
        tid = self.db.save_template(self.typ, name if self.eigen else f"{name} (eigenes Layout)", d, self.tid if self.eigen else None)
        self.gespeichert = (self.typ, tid)
        self.laden(self.typ, tid)
        return True

    def darf_weg(self):
        """Ungespeicherte Änderungen? Nachfragen. False = hier bleiben."""
        if not self.offen():
            return True
        box = QMessageBox(QMessageBox.Question, "Layout bearbeiten", "Dein Layout wurde geändert, aber noch nicht gespeichert.", parent=self)
        sp = box.addButton("Speichern", QMessageBox.AcceptRole)
        vw = box.addButton("Verwerfen", QMessageBox.DestructiveRole)
        box.addButton("Hier bleiben", QMessageBox.RejectRole)
        box.setDefaultButton(sp)
        box.exec()
        if box.clickedButton() is sp:
            return self.speichern()
        if box.clickedButton() is vw:
            self.verwerfen()
            return True
        return False
