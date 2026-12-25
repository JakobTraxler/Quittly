"""Freier Vorlagen-Editor: Elemente auf der Rechnung anklicken, verschieben, in der Größe ändern, hinzufügen. Die Vorschau ist immer das
echte PDF."""
import copy
import json
import re
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QKeySequence, QPainter, QPen, QPixmap, QShortcut, QSyntaxHighlighter,
                           QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSlider, QSplitter, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from . import freilayout as F
from . import theme as T
from .icons import icon
from .menueband import Band, Groessenwahl, Schriftwahl, knopf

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
    menue = Signal(object)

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

    def contextMenuEvent(self, e):
        self.drag = None
        self.menue.emit(e.globalPos())

    def mousePressEvent(self, e):
        pos = e.position()
        for k, g in self.griffe().items():
            if e.button() == Qt.LeftButton and (g - pos).manhattanLength() < 13:
                self.drag = dict(art=k, von=pos, d=[0, 0, 0, 0], los=False)
                return
        i = self.treffer(pos)
        if e.button() == Qt.RightButton and self.akt is not None and self.akt in self.boxen and self.r(self.boxen[self.akt]).contains(pos):
            return                                      # Auswahl behalten, auch wenn etwas Kleineres darüber liegt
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


def lesbar(t):
    """{nummer} → ‹Nummer›: so stehen die Angaben beim Schreiben im Text."""
    for p, n in F.PLATZHALTER:
        t = t.replace(p, f"‹{n}›")
    return t


def roh(t):
    for p, n in F.PLATZHALTER:
        t = t.replace(f"‹{n}›", p)
    return t


class _Angaben(QSyntaxHighlighter):
    def highlightBlock(self, text):
        f = QTextCharFormat()
        f.setBackground(QColor(37, 99, 235, 45))
        for m in re.finditer(r"‹[^›]*›", text):
            self.setFormat(m.start(), m.end() - m.start(), f)


class Schreibfeld(QPlainTextEdit):
    """Liegt beim Schreiben genau über dem Text auf dem Blatt."""
    geschrieben = Signal(str)
    fertig = Signal()

    def __init__(self, blatt):
        super().__init__(blatt)
        self.hide()
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(2)
        self._hl = _Angaben(self.document())
        self.textChanged.connect(self._text)
        self._los, self.band = False, None

    def auf(self, e, blatt, box, akzent, alles=False):
        self._los = False
        self.e, self.z, self.akzent = e, blatt.zoom, akzent
        b = box or (e["x"], e["y"], e["w"], 8)
        breit = max(e["w"], 45) if e.get("dreh") else e["w"]
        self.setPlainText(lesbar(e["text"]))
        self.stil()
        self.setGeometry(int(b[0] * self.z) - 3, int(b[1] * self.z) - 3, int(breit * self.z) + 10, 30)
        self._hoehe()
        self.show()
        self.raise_()
        self.setFocus()
        self.selectAll() if alles else self.moveCursor(QTextCursor.End)
        self._los = True

    def stil(self):
        """Schrift und Farbe wie auf dem Blatt – auch wenn sie sich beim Schreiben ändern."""
        from .pdf_rechnung import FAMILY
        e = self.e
        f = QFont(e.get("schrift") or FAMILY)
        f.setPixelSize(max(int(round(float(e["size"]) * 25.4 / 72 * self.z)), 6))
        f.setBold(bool(e.get("fett")))
        f.setItalic(bool(e.get("kursiv")))
        f.setUnderline(bool(e.get("unter")))
        c = QColor(self.akzent if e["farbe"] == "akzent" else e["farbe"] or "#000000")
        dunkel = c.lightness() > 170                        # helle Schrift braucht einen dunklen Grund
        # Das Design von Quittly legt Schrift und Größe fest, deshalb hier ausdrücklich dagegen setzen
        self.setStyleSheet(f"QPlainTextEdit {{ background: {'#4b5563' if dunkel else '#ffffff'}; color: {c.name()}; border: 1px dashed #2563eb; "
                           f"border-radius: 0px; padding: 0px; font-family: '{f.family()}'; font-size: {f.pixelSize()}px; "
                           f"font-weight: {700 if f.bold() else 400}; font-style: {'italic' if f.italic() else 'normal'}; "
                           f"text-decoration: {'underline' if f.underline() else 'none'}; }}")
        self.setFont(f)
        o = self.document().defaultTextOption()
        o.setAlignment({"rechts": Qt.AlignRight, "mitte": Qt.AlignHCenter}.get(e.get("ausr"), Qt.AlignLeft))
        self.document().setDefaultTextOption(o)
        self._hoehe()

    def _hoehe(self):
        n = sum(max(b.layout().lineCount(), 1) for b in self._bloecke())
        self.setFixedHeight(int(max(n, 1) * QFontMetricsF(self.font()).lineSpacing() + 12))

    def _bloecke(self):
        b = self.document().firstBlock()
        while b.isValid():
            yield b
            b = b.next()

    def _text(self):
        if self._los:
            self._hoehe()
            self.geschrieben.emit(self.toPlainText())

    def schliessen(self):
        if self._los:
            self._los = False
            self.hide()
            self.fertig.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.schliessen()
            return
        super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() not in (Qt.PopupFocusReason, Qt.ActiveWindowFocusReason):
            QTimer.singleShot(0, self._pruefen)

    def _pruefen(self):
        """Wer oben im Band Schrift oder Größe wählt, schreibt danach weiter."""
        w = QApplication.focusWidget()
        if self._los and w is not self and not (w is not None and self.band.isAncestorOf(w)):
            self.schliessen()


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
                                       "Wie in Word: oben einstellen und einfügen, direkt auf dem Blatt schreiben", hilfe="layout"))
        self._band_bauen()
        lay.addWidget(self.band)
        sp = QSplitter(Qt.Horizontal)
        # Elementliste (wie der „Auswahlbereich“ in Word, normalerweise ausgeblendet)
        self.links = QWidget()
        ll = QVBoxLayout(self.links)
        ll.setContentsMargins(0, 0, 0, 0)
        self.liste = QListWidget()
        self.liste.setDragDropMode(QListWidget.InternalMove)
        self.liste.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self.umordnen))
        self.liste.currentRowChanged.connect(self._listenwahl)
        ll.addWidget(self.liste, 1)
        h = QLabel("Unten in der Liste = vorne auf dem Blatt")
        h.setObjectName("hint")
        ll.addWidget(h)
        self.links.setVisible(False)
        sp.addWidget(self.links)
        # Blatt
        self.blatt = Blatt()
        self.blatt.gewaehlt.connect(self.waehlen)
        self.blatt.bewegt.connect(self.bewegt)
        self.blatt.doppel.connect(self._doppel)
        self.blatt.menue.connect(self.rechtsklick)
        self.liste.setContextMenuPolicy(Qt.CustomContextMenu)
        self.liste.customContextMenuRequested.connect(lambda p: (self.waehlen(self.liste.row(self.liste.itemAt(p)) if self.liste.itemAt(p) else None),
                                                                 self.rechtsklick(self.liste.viewport().mapToGlobal(p))))
        self.schreiber = Schreibfeld(self.blatt)
        self.schreiber.geschrieben.connect(self._geschrieben)
        self.schreiber.fertig.connect(self._schreiben_ende)
        self.schreiber.band = self.band
        self.sc = QScrollArea()
        self.sc.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.sc.setStyleSheet(f"QScrollArea {{ background: {T.d('#e5e7eb')}; }}")
        self.sc.setWidget(self.blatt)
        self.sc.viewport().installEventFilter(self)
        sp.addWidget(self.sc)
        sp.setSizes([230, 1100])
        sp.setStretchFactor(1, 1)
        lay.addWidget(sp, 1)
        # Fußzeile: was man tun kann, rechts der Zoom (wie in Word)
        r = QHBoxLayout()
        self.tipp = QLabel()
        self.tipp.setObjectName("hint")
        r.addWidget(self.tipp, 1)
        r.addWidget(knopf("−", tip="Verkleinern", fn=lambda: self.zoomen(self.blatt.zoom * 0.87)))
        self.regler = QSlider(Qt.Horizontal)
        self.regler.setRange(150, 900)
        self.regler.setFixedWidth(130)
        self.regler.setFocusPolicy(Qt.NoFocus)
        self.regler.valueChanged.connect(lambda v: self.zoomen(v / 100))
        r.addWidget(self.regler)
        r.addWidget(knopf("+", tip="Vergrößern", fn=lambda: self.zoomen(self.blatt.zoom * 1.15)))
        self.z_lbl = QLabel()
        self.z_lbl.setObjectName("hint")
        self.z_lbl.setMinimumWidth(42)
        r.addWidget(self.z_lbl)
        lay.addLayout(r)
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
        self.zoomen(self.blatt.zoom)

    # ------------------------------------------------------------ Zustand
    def merken(self):
        if self.schreiber.isVisible():                 # das ganze Schreiben ist ein Schritt
            return
        s = json.dumps(self.el)
        if not self.zurueck_ or self.zurueck_[-1] != s:
            self.zurueck_.append(s)
            del self.zurueck_[:-100]
        self.vor_.clear()

    def _springen(self, von, nach):
        self.schreiber.schliessen()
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
            t = e["text"].replace("\n", " ").strip()
            for p, n in F.PLATZHALTER:               # „Bank, IBAN“ statt „{bank} {iban}“
                t = t.replace(p, n)
            return (t if len(t) < 35 else t[:33] + " …") or "Text"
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
        t = self.el[i]["t"]
        if t == "text":
            self.schreiben()
        elif t == "bild":
            self.bild_waehlen()
        elif t not in ("hinweis", "schluss", "logo"):
            self.band.setCurrentIndex(2)

    def waehlen(self, i):
        if self.schreiber.isVisible():
            self.schreiber.schliessen()
            if i is not None and i >= len(self.el):
                i = None
        neu = i != getattr(self, "_zuletzt", None)
        self._zuletzt = i
        self.akt = i
        self.blatt.akt = i
        self.blatt.update()
        self.sperre = True
        self.liste.setCurrentRow(i if i is not None else -1)
        self.sperre = False
        self.eigenschaften()
        if neu and i is not None:                      # wie in Word: bei Bildern und Formen gleich die passenden Einstellungen
            self.band.setCurrentIndex(2 if self.el[i]["t"] in ("flaeche", "linie", "bild", "logo", "qr") else
                                      0 if self.band.currentIndex() != 2 or self.el[i]["t"] == "text" else 2)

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

    def rechtsklick(self, wo):
        self.menue_bauen().exec(wo)

    def menue_bauen(self):
        m = QMenu(self)
        if self.akt is not None:
            t = self.el[self.akt]["t"]
            if t == "text":
                m.addAction("Text schreiben", lambda: self._doppel(self.akt))
            if t == "bild":
                m.addAction("Anderes Bild …", self.bild_waehlen)
            if t not in F.FLUSS + ("daten",):
                m.addAction("Duplizieren", self.verdoppeln)
            m.addSeparator()
            n = len(self.el)
            for text, ziel in (("Ganz nach vorne", n - 1), ("Eins nach vorne", self.akt + 1), ("Eins nach hinten", self.akt - 1), ("Ganz nach hinten", 0)):
                a = m.addAction(text, lambda z=ziel: self.ebene(z))
                a.setEnabled(0 <= ziel < n and ziel != self.akt)
            m.addSeparator()
            m.addAction("Löschen", self.loeschen)
            m.addSeparator()
        m.addMenu(self.m_neu)
        a = m.addAction("Rückgängig", self.zurueck)
        a.setEnabled(bool(self.zurueck_))
        return m

    def ebene(self, ziel):
        """Gewähltes Element vor bzw. hinter andere legen."""
        self.schreiber.schliessen()
        if self.akt is None or not 0 <= ziel < len(self.el):
            return
        self.merken()
        self.el.insert(ziel, self.el.pop(self.akt))
        self.akt = ziel
        self.neu_liste()
        self.waehlen(ziel)
        self.malen()

    def loeschen(self):
        self.schreiber.schliessen()
        if self.akt is None:
            return
        self.merken()
        del self.el[self.akt]
        self.akt = None
        self.neu_liste()
        self.waehlen(None)
        self.malen()

    def verdoppeln(self):
        self.schreiber.schliessen()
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
        if self.schreiber.isVisible():
            self.schreiber.stil()
            self.schreiber.setFocus()
        if k == "text" and e["t"] == "text":
            it = self.liste.item(self.akt)
            if it:
                it.setText(self.titel(e))
        self.timer.start()

    def eventFilter(self, o, e):
        if o is self.sc.viewport() and e.type() == QEvent.Resize and not getattr(self, "_gross", False):
            self._gross = True
            QTimer.singleShot(0, lambda: self.zoomen(min((self.sc.viewport().width() - 24) / SEITE_B, 4.2)))
        if o is self.blatt and e.type() == QEvent.KeyPress and self.akt is not None:
            s = 5 if e.modifiers() & Qt.ShiftModifier else 0.5
            d = {Qt.Key_Left: (-s, 0), Qt.Key_Right: (s, 0), Qt.Key_Up: (0, -s), Qt.Key_Down: (0, s)}.get(e.key())
            if d:
                self.bewegt(self.akt, d[0], d[1], 0, 0)
                return True
            if e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
                self.loeschen()
                return True
            if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_F2) and self.el[self.akt]["t"] == "text":
                self.schreiben()
                return True
            if e.key() == Qt.Key_D and e.modifiers() & Qt.ControlModifier:
                self.verdoppeln()
                return True
        return super().eventFilter(o, e)

    # ------------------------------------------------------------ Menüband
    def _band_bauen(self):
        self.band = Band()
        g_ = self.band.gruppe
        # Start
        h = self.band.seite("Start")
        g = g_(h, "Bearbeiten")
        self.b_z = knopf(ic="zurueck", tip="Rückgängig (Strg+Z)", fn=self.zurueck)
        self.b_v = knopf(ic="vor", tip="Wiederholen (Strg+Y)", fn=self.vor)
        self.b_dup = knopf(ic="kopieren", tip="Duplizieren (Strg+D)", fn=self.verdoppeln)
        self.b_del = knopf(ic="papierkorb", tip="Löschen (Entf)", fn=self.loeschen)
        for i, b in enumerate((self.b_z, self.b_v, self.b_dup, self.b_del)):
            g.addWidget(b, i // 2, i % 2)
        g = g_(h, "Schrift")
        self.s_art, self.s_gr = Schriftwahl(), Groessenwahl()
        self.s_art.gewaehlt.connect(lambda n: self.setze("schrift", n))
        self.s_gr.gewaehlt.connect(lambda v: self.setze("size", v))
        self.s_auf = knopf("A+", tip="Schrift größer", fn=lambda: self.s_gr.schritt(True))
        self.s_ab = knopf("A−", tip="Schrift kleiner", fn=lambda: self.s_gr.schritt(False))
        self.s_f, self.s_k, self.s_u = (knopf(t, tip=n, merk=True) for t, n in (("F", "Fett (Strg+B)"), ("K", "Kursiv (Strg+I)"), ("U", "Unterstrichen (Strg+U)")))
        for b, was in ((self.s_f, "fett"), (self.s_k, "kursiv"), (self.s_u, "unter")):
            f = b.font()
            f.setPointSizeF(f.pointSizeF() + 1)
            f.setBold(was == "fett")
            f.setItalic(was == "kursiv")
            f.setUnderline(was == "unter")
            b.setFont(f)
            b.toggled.connect(lambda an, w=was: self.setze(self._schluessel(w), an))
        self.s_farbe = Farbknopf("#000000", self.akzent())
        self.s_farbe.setToolTip("Schriftfarbe")
        self.s_farbe.setFocusPolicy(Qt.NoFocus)
        self.s_farbe.setFixedWidth(150)
        self.s_farbe.gewaehlt.connect(lambda c: self.setze("farbe", c))
        oben, unten = QHBoxLayout(), QHBoxLayout()
        for x in (oben, unten):
            x.setSpacing(3)
        for w in (self.s_art, self.s_gr, self.s_auf, self.s_ab):
            oben.addWidget(w)
        for w in (self.s_f, self.s_k, self.s_u, self.s_farbe):
            unten.addWidget(w)
        oben.addStretch()
        unten.addStretch()
        g.addLayout(oben, 0, 0)
        g.addLayout(unten, 1, 0)
        g = g_(h, "Absatz")
        self.s_aus = {}
        for i, (k, n) in enumerate((("links", "Linksbündig"), ("mitte", "Zentriert"), ("rechts", "Rechtsbündig"))):
            b = self.s_aus[k] = knopf(ic=k, tip=n, merk=True)
            b.clicked.connect(lambda *_, k=k: (self.setze(self._schluessel("ausr"), k), self._band_zeigen()))
            g.addWidget(b, 0, i)
        self.s_zeile = QComboBox()
        self.s_zeile.setToolTip("Zeilenabstand")
        for v in (1.0, 1.15, 1.35, 1.5, 2.0):
            self.s_zeile.addItem(icon("abstand", "#6b7280", 14), f"{v:g}".replace(".", ","), v)
        self.s_zeile.activated.connect(lambda *_: self.setze("zeile", self.s_zeile.currentData()))
        g.addWidget(self.s_zeile, 1, 0, 1, 3)
        g = g_(h, "Anordnen")
        self.b_vo = knopf("Nach vorne", "vorne", "Vor die anderen Elemente legen", lambda: self.ebene(len(self.el) - 1))
        self.b_hi = knopf("Nach hinten", "hinten", "Hinter die anderen Elemente legen", lambda: self.ebene(0))
        g.addWidget(self.b_vo, 0, 0, Qt.AlignLeft)
        g.addWidget(self.b_hi, 1, 0, Qt.AlignLeft)
        # Einfügen
        h = self.band.seite("Einfügen")
        self.m_neu = QMenu("Einfügen", self)
        g = g_(h, "Elemente")
        self.b_neu = {}
        for i, (t, n, ic) in enumerate((("text", "Textfeld", "textfeld"), ("bild", "Bild", "bild"), ("logo", "Logo", "stern"),
                                        ("flaeche", "Farbfläche", "flaeche"), ("linie", "Linie", "linie"), ("qr", "QR-Code", "qr"))):
            self.b_neu[t] = knopf(n, ic, {"qr": "QR-Code zum Bezahlen", "bild": "Foto oder Grafik vom Computer (PNG ohne Hintergrund bleibt durchsichtig)"}
                                  .get(t, ""), lambda t=t: self.einfuegen(t), gross=True)
            g.addWidget(self.b_neu[t], 0, i, 2, 1)
            self.m_neu.addAction(icon(ic, "#374151", 16), n, lambda t=t: self.einfuegen(t))
        g = g_(h, "Wird auf jeder Rechnung ausgefüllt")
        ang = self.m_ang = QMenu("Angabe", self)
        for titel, ps in (("Rechnung", ("{titel}", "{nummer}", "{datum}", "{lieferdatum}", "{faellig}", "{betreff}", "{anrede}", "{einleitung}", "{seite}", "{seiten}")),
                          ("Kunde", ("{empfaenger}", "{kundennr}")), ("Deine Firma", None)):
            u = ang.addMenu(titel)
            for p, n in F.PLATZHALTER:
                if ps and p in ps or ps is None and not any(p in x for x in ("{titel}{nummer}{datum}{lieferdatum}{faellig}{betreff}{anrede}{einleitung}{seite}{seiten}{empfaenger}{kundennr}",)):
                    u.addAction(n, lambda p=p: self.angabe(p))
        g.addWidget(knopf("Angabe ▾", "feld", "Zum Beispiel Rechnungsnummer, Datum, Kunde oder IBAN. Kommt an die Schreibstelle, sonst in ein neues Textfeld",
                          gross=True, menue=ang), 0, 0, 2, 1)
        teile = QMenu("Rechnungsteil", self)
        self.m_fest = {t: teile.addAction(F.ARTEN[t], lambda t=t: self.einfuegen(t)) for t in ("daten",) + F.FLUSS}
        teile.aboutToShow.connect(lambda: [a.setEnabled(not any(e["t"] == t for e in self.el)) for t, a in self.m_fest.items()])
        g.addWidget(knopf("Rechnungsteil ▾", "tabelle", "Positionen, Gesamtbetrag, Rechnungsdaten … – jedes gibt es einmal", gross=True, menue=teile), 0, 1, 2, 1)
        self.m_neu.addSeparator()
        self.m_neu.addMenu(ang)
        self.m_neu.addMenu(teile)
        # Element (wechselt mit der Auswahl) und Ansicht
        self.h_el = self.band.seite("Element")
        h = self.band.seite("Ansicht")
        g = g_(h, "Vorlage")
        self.v_farbe = Farbknopf(self.akzent(), self.akzent())
        self.v_farbe.menu().actions()[0].setVisible(False)
        self.v_farbe.gewaehlt.connect(self.vorlagenfarbe)
        g.addWidget(QLabel("Farbe der Vorlage"), 0, 0)
        g.addWidget(self.v_farbe, 1, 0)
        g = g_(h, "Zeigen")
        self.lang = QCheckBox("Mit vielen Positionen")
        self.lang.setToolTip("Zeigt, wie die erste Seite aussieht, wenn die Rechnung über mehrere Seiten geht")
        self.lang.toggled.connect(lambda *_: self.malen())
        self.c_liste = QCheckBox("Liste aller Elemente")
        self.c_liste.setToolTip("Hilft, wenn Elemente übereinander liegen")
        self.c_liste.toggled.connect(lambda an: self.links.setVisible(an))
        g.addWidget(self.lang, 0, 0)
        g.addWidget(self.c_liste, 1, 0)
        g = g_(h, "Zoom")
        g.addWidget(knopf("Ganze Breite", fn=lambda: self.zoomen((self.sc.viewport().width() - 24) / SEITE_B)), 0, 0)
        g.addWidget(knopf("Ganze Seite", fn=lambda: self.zoomen((self.sc.viewport().height() - 12) / SEITE_H)), 1, 0)
        for k, was in (("Ctrl+B", self.s_f), ("Ctrl+I", self.s_k), ("Ctrl+U", self.s_u)):
            QShortcut(QKeySequence(k), self, lambda b=was: b.isEnabled() and b.toggle(), context=Qt.WidgetWithChildrenShortcut)

    def _schluessel(self, was):
        """F und Ausrichtung heißen bei den Rechnungsdaten und der Tabelle anders."""
        t = self.el[self.akt]["t"] if self.akt is not None else ""
        return {("fett", "daten"): "wert_fett", ("ausr", "daten"): "wert_ausr", ("fett", "tabelle"): "kopf_fett"}.get((was, t), was)

    IM_START = {"text", "schrift", "size", "fett", "kursiv", "unter", "farbe", "ausr", "zeile", "wert_fett", "wert_ausr", "kopf_fett"}

    def eigenschaften(self):
        """Band auf das gewählte Element einstellen."""
        self._band_zeigen()
        self._element_seite()

    def _band_zeigen(self):
        from .pdf_rechnung import FAMILY
        alt, self.sperre = self.sperre, True
        e = self.el[self.akt] if self.akt is not None else {}
        kann = {k for k, *_ in EIG[e["t"]]} | {"zeile"} & set(e) if e else set()
        for w in (self.s_art, self.s_gr, self.s_auf, self.s_ab):
            w.setEnabled("size" in kann)
        self.s_art.zeig(e.get("schrift") or FAMILY)
        self.s_gr.zeig(e.get("size") or 10)
        for b, was in ((self.s_f, "fett"), (self.s_k, "kursiv"), (self.s_u, "unter")):
            k = self._schluessel(was)
            b.setEnabled(k in kann)
            b.setChecked(bool(e.get(k)) if k in kann else False)
        self.s_farbe.akzent = self.akzent()
        self.s_farbe.setEnabled("farbe" in kann)
        self.s_farbe.zeig(e.get("farbe") or "#000000")
        for x, b in self.s_aus.items():
            k = self._schluessel("ausr")
            b.setEnabled(k in kann)
            b.setChecked(k in kann and e.get(k) == x)
        self.s_zeile.setEnabled(e.get("t") == "text")
        if e.get("t") == "text":
            i = min(range(self.s_zeile.count()), key=lambda i: abs(self.s_zeile.itemData(i) - float(e.get("zeile") or 1.35)))
            self.s_zeile.setCurrentIndex(i)
        self.b_dup.setEnabled(bool(e) and e["t"] not in F.FLUSS + ("daten",))
        self.b_del.setEnabled(bool(e))
        for b, z in ((self.b_vo, len(self.el) - 1), (self.b_hi, 0)):
            b.setEnabled(bool(e) and self.akt != z)
        self.v_farbe.akzent = self.akzent()
        self.v_farbe.zeig(self.akzent())
        self.tipp.setText({"": "Klick wählt ein Element aus. Doppelklick in einen Text: schreiben. Ziehen verschiebt.",
                           "text": "Doppelklick zum Schreiben. Ziehen verschiebt, der Griff rechts ändert die Breite. Pfeiltasten schieben fein.",
                           "hinweis": "Den Text selbst änderst du in der Vorlage unter „Texte“.",
                           "schluss": "Die Texte selbst änderst du in der Vorlage unter „Zahlung“ und „Texte“."}.get(
            e.get("t", ""), "Ziehen verschiebt, die Griffe ändern die Größe. Mehr unter „" + F.ARTEN.get(e.get("t"), "") + "“ im Menü oben."))
        self.sperre = alt

    def _element_seite(self):
        """Dritter Reiter: alles, was es nur bei diesem Element gibt, dazu Platz und Größe."""
        h = self.h_el
        i = 2
        self.band.leeren(h)
        if self.akt is None:
            self.band.setTabText(i, "Element")
            if self.band.currentIndex() == i:
                self.band.setCurrentIndex(0)
            self.band.setTabEnabled(i, False)
            return
        e = self.el[self.akt]
        self.band.setTabEnabled(i, True)
        self.band.setTabText(i, F.ARTEN[e["t"]].replace("&", "&&"))
        self.sperre = True
        rest = [x for x in EIG[e["t"]] if x[0] not in self.IM_START or (x[0] == "farbe" and e["t"] in ("flaeche", "linie"))]
        if rest:
            g = self.band.gruppe(h, F.ARTEN[e["t"]])
            for n, (k, bes, art, zus) in enumerate(rest):
                w = self.feld(e, k, art, zus)
                if art in ("felder", "spalten"):
                    m = QMenu(self)
                    a = QWidgetAction(m)
                    w.setMinimumWidth(260)
                    a.setDefaultWidget(w)
                    m.addAction(a)
                    w = knopf(bes + " ▾", tip="Haken = anzeigen, Doppelklick = umbenennen, Ziehen = Reihenfolge", menue=m)
                    bes = ""
                w.setMaximumWidth(170)
                lb = QLabel(bes)
                if bes:
                    g.addWidget(lb, n % 2, n // 2 * 2)
                    g.addWidget(w, n % 2, n // 2 * 2 + 1)
                else:
                    g.addWidget(w, n % 2, n // 2 * 2, 1, 2, Qt.AlignLeft)
        g = self.band.gruppe(h, "Platz und Größe")
        masse = [("x", "Links", -10, 205), ("w", "Breite", 2, 230)]
        if e["t"] not in F.FLUSS or e["t"] == "tabelle":
            masse.append(("y", "Oben", -10, 293))
        if e["t"] in ("flaeche", "logo", "bild"):
            masse.append(("h", "Höhe", 0.2, 310))
        for k, bes, a, b in masse:
            z, sp = {"x": (0, 0), "y": (1, 0), "w": (0, 2), "h": (1, 2)}[k]
            w = self.feld(e, k, "zahl", (a, b, " mm"))
            w.setMaximumWidth(110)
            g.addWidget(QLabel(bes), z, sp)
            g.addWidget(w, z, sp + 1)
        self.sperre = False

    # ------------------------------------------------------------ Einfügen und direkt schreiben
    def _mitte(self, b, h):
        """Freier Platz etwa in der Mitte dessen, was man gerade sieht (mm)."""
        r, z = self.sc.viewport().rect(), self.blatt.zoom
        p = self.blatt.mapFrom(self.sc.viewport(), r.center())
        return round(max(5, min(p.x() / z - b / 2, 205 - b)), 1), round(max(5, min(p.y() / z - h / 2, 285 - h)), 1)

    def einfuegen(self, t):
        self.schreiber.schliessen()
        if t in F.FLUSS + ("daten",):
            if any(e["t"] == t for e in self.el):
                return
            self.dazu(F.neu(t, **({"y": 145} if t == "tabelle" else {"y": 60})))
            return
        s = F.STD[t]
        x, y = self._mitte(s.get("w", 60), s.get("h", 8))
        self.dazu(F.neu(t, x=x, y=y))
        if t == "bild" and self.akt is not None and not self.el[self.akt].get("pfad"):       # Auswahl abgebrochen: kein leerer Rahmen
            self.zurueck()
            self.vor_.clear()
            self.waehlen(None)
        elif t == "text":
            self.schreiben(alles=True)

    def angabe(self, p):
        """Platzhalter an die Schreibstelle, sonst als neues Textfeld."""
        if self.schreiber.isVisible():
            self.schreiber.insertPlainText(lesbar(p))
            self.schreiber.setFocus()
            return
        x, y = self._mitte(80, 8)
        self.dazu(F.neu("text", x=x, y=y, w=80, text=p))

    def schreiben(self, alles=False):
        if self.akt is None or self.el[self.akt]["t"] != "text":
            return
        self.merken()
        self.timer.stop()
        self.malen()                                      # Platz des neuen Textes muss bekannt sein
        self._schreib_i = self.akt
        self.schreiber.auf(self.el[self.akt], self.blatt, self.blatt.boxen.get(self.akt), self.akzent(), alles)

    def _geschrieben(self, text):
        i = getattr(self, "_schreib_i", None)
        if i is None or i >= len(self.el) or self.el[i]["t"] != "text":
            return
        self.el[i]["text"] = roh(text)
        it = self.liste.item(i)
        if it:
            it.setText(self.titel(self.el[i]))
        self.timer.start()

    def _schreiben_ende(self):
        i, self._schreib_i = getattr(self, "_schreib_i", None), None
        if i is not None and self.zurueck_ and self.zurueck_[-1] == json.dumps(self.el):
            self.zurueck_.pop()                           # nichts geändert
        if i is not None and i < len(self.el) and self.el[i]["t"] == "text" and not self.el[i]["text"].strip():
            del self.el[i]                                # leeres Textfeld verschwindet wie in Word
            self.akt = None
            self.neu_liste()
            self.waehlen(None)
        self.malen()
        self.blatt.setFocus()

    def zoomen(self, z):
        self.schreiber.schliessen()
        self.blatt.groesse(z)
        self.regler.blockSignals(True)
        self.regler.setValue(int(self.blatt.zoom * 100))
        self.regler.blockSignals(False)
        self.z_lbl.setText(f"{self.blatt.zoom / (96 / 25.4) * 100:.0f} %")

    def feld(self, e, k, art, zus):
        s = lambda x: self.setze(k, x)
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
        self.c_typ.hide()                       # welche Vorlage, entscheidet man in der Liste „Vorlagen“
        self.c_tpl.hide()
        self.b_zur = QPushButton("← Zurück zu den Vorlagen")
        self.b_zur.clicked.connect(lambda *_: self.darf_weg() and self.zurueck.emit())
        r.addWidget(self.b_zur)
        r.addWidget(self.c_typ)
        r.addWidget(self.c_tpl)
        self.name = QLabel()
        self.name.setStyleSheet("font-size:16px; font-weight:600; margin-left:6px")
        r.addWidget(self.name)
        self.hin = QLabel()
        self.hin.setObjectName("hint")
        r.addWidget(self.hin)
        r.addWidget(InfoKnopf("layout"))
        r.addStretch()
        lay.addLayout(r)
        self.platz = QVBoxLayout()
        lay.addLayout(self.platz, 1)
        self.st = QLabel()
        r.addWidget(self.st)
        self.b_weg, self.b_sav = QPushButton("Verwerfen"), QPushButton("Speichern")
        self.b_sav.setObjectName("primary")
        self.b_weg.clicked.connect(lambda *_: self.verwerfen())
        self.b_sav.clicked.connect(lambda *_: self.speichern())
        r.addWidget(self.b_weg)
        r.addWidget(self.b_sav)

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
        self.name.setText((werte or {}).get("name") or tpl.get("name") or "")
        self.hin.setText("" if self.eigen else "Fertiger Stil – beim Speichern entsteht eine Kopie mit eigenem Layout")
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
