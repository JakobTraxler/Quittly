"""Rechtschreibprüfung ohne Internet und ohne KI, mit dem österreichischen Wörterbuch igerman98 (GPL, siehe assets/woerterbuch).

Unbekannte Wörter werden rot unterringelt, Rechtsklick zeigt Vorschläge. Das Wörterbuch wird erst geladen, wenn ein Textfeld es braucht."""
import os
import re
import threading
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat, QTextCursor

ORDNER = Path(__file__).resolve().parent / "assets" / "woerterbuch"
WORT = re.compile(r"[^\W\d_]+(?:[’'\-][^\W\d_]+)*")
# Adressen, Platzhalter und alles mit Ziffern (RE-20261001) sind keine Wörter
AUS = re.compile(r"https?://\S+|www\.\S+|\S+@\S+|\{[^}\s]*\}|\S*\d\S*|\b[\w-]+\.(?:at|de|com|net|org|eu|pdf|jpg)\b", re.I)
EXTRA = set("""quittly fotoshooting fotoshootings shooting shootings portrait portraits portraitfoto portraitfotos onlinegalerie online download downloads
link links instagram facebook whatsapp wetransfer dropbox onedrive google paypal iban bic uid bilddateien fotobox fotobuch fotobücher making of
getting ready save the date afterwedding aftershow dj event events catering lg mfg bzgl inkl exkl zzgl usw bzw ca nr tel ok okay
servus baba pfiat griaß eur ust kleinunternehmer kleinunternehmerregelung""".split())


def browser_vorbereiten():
    """Vor dem ersten Browserfenster aufrufen: sagt dem Browser, wo sein Wörterbuch liegt."""
    os.environ.setdefault("QTWEBENGINE_DICTIONARIES_PATH", str(ORDNER))


class _Woerterbuch:
    def __init__(self):
        self.d, self.fehler, self.merk, self.vor = None, False, {}, {}
        self.schloss = threading.Lock()

    def laden(self):
        with self.schloss:
            if self.d is None and not self.fehler:
                try:
                    from spylls.hunspell import Dictionary
                    d = Dictionary.from_files(str(ORDNER / "de-AT"))
                    d.aff.MAXNGRAMSUGS = 0              # die Ähnlichkeitssuche dauert zu lange und rät wild
                    self.d = d
                except Exception:  # noqa: BLE001 – ohne Wörterbuch bleibt das Textfeld einfach ohne Prüfung
                    self.fehler = True
        return self.d is not None

    def kennt(self, w):
        w = w.replace("’", "'")
        if w not in self.merk:
            if len(self.merk) > 20000:
                self.merk.clear()
            self.merk[w] = self._kennt(w)
        return self.merk[w]

    def _kennt(self, w):
        if len(w) < 2 or w.lower() in EXTRA or (w.isupper() and len(w) <= 5):
            return True
        if self.d.lookup(w):
            return True
        return "-" in w and all(len(t) < 2 or t.lower() in EXTRA or self.d.lookup(t) or self.d.lookup(t.capitalize()) for t in w.split("-") if t)

    def vorschlaege(self, w, warte=1.5):
        """Bis zu fünf Vorschläge. Gesucht wird im Hintergrund, nach „warte“ Sekunden gilt, was bis dahin gefunden ist."""
        w = w.replace("’", "'")
        if w not in self.vor:
            liste, fertig = [], threading.Event()
            self.vor[w] = (liste, fertig)

            def lauf():
                try:
                    for s in self.d.suggest(w):
                        if s not in liste and not s.startswith("-") and not s.endswith("-") and "-" not in s.replace(w, ""):
                            liste.append(s)
                        if len(liste) >= 5:
                            break
                except Exception:  # noqa: BLE001
                    pass
                fertig.set()
            threading.Thread(target=lauf, daemon=True).start()
        liste, fertig = self.vor[w]
        fertig.wait(warte)
        return list(liste)[:5]


    def vorarbeiten(self, worte):
        """Vorschläge für unterringelte Wörter schon einmal suchen, damit der Rechtsklick sofort antwortet."""
        neu = [w for w in dict.fromkeys(worte) if w.replace("’", "'") not in self.vor][:8]
        if neu:
            threading.Thread(target=lambda: [self.vorschlaege(w, 20) for w in neu], daemon=True).start()


buch = _Woerterbuch()


def an(db):
    return db.setting("rechtschreibung", "1") == "1"


def eigene(db):
    return {x for x in (db.setting("rechtschreibung_woerter", "") or "").split("\n") if x}


def namen(db):
    """Namen aus den eigenen Daten gelten als richtig geschrieben: Kunden, Firmen, Orte und Aufträge."""
    out = set()
    for r in db.q("SELECT firma, name, strasse, ort FROM contacts"):
        out.update(WORT.findall(" ".join(str(x or "") for x in r)))
    for r in db.q("SELECT titel, ort FROM jobs"):
        out.update(WORT.findall(" ".join(str(x or "") for x in r)))
    return out


class _Marker(QSyntaxHighlighter):
    def __init__(self, p):
        super().__init__(p.feld.document())
        self.p = p
        self.f = QTextCharFormat()
        self.f.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)
        self.f.setUnderlineColor(QColor("#dc2626"))

    def highlightBlock(self, text):
        if not self.p.aktiv():
            return
        c = self.p.feld.textCursor()
        hier = c.positionInBlock() if self.p.tippt and c.blockNumber() == self.currentBlock().blockNumber() else -1
        for a, e, _w in self.p.falsche(text):
            if hier != e:                            # das Wort, das gerade getippt wird, noch nicht anmeckern
                self.setFormat(a, e - a, self.f)


class Pruefer(QObject):
    """Hängt sich an ein mehrzeiliges Textfeld: Pruefer(feld, db)."""
    bereit = Signal()
    neu = Signal()                                   # Wörterbuch geladen, Wort gelernt oder Prüfung umgeschaltet

    def __init__(self, feld, db):
        super().__init__(feld)
        self.feld, self.db, self.tippt, self.da = feld, db, False, False
        self.ok = eigene(db) | namen(db)
        self.marker = _Marker(self)
        self.bereit.connect(self._bereit)
        self.pause = QTimer(self, singleShot=True, interval=900)
        self.pause.timeout.connect(self._fertig_getippt)
        feld.textChanged.connect(self._getippt)
        feld.installEventFilter(self)
        feld.setContextMenuPolicy(Qt.CustomContextMenu)
        feld.customContextMenuRequested.connect(self.menue)
        if an(db):
            self._laden()

    def _laden(self):
        def lauf():
            if buch.laden():
                try:
                    self.bereit.emit()
                except RuntimeError:                 # Fenster ist schon zu
                    pass
        threading.Thread(target=lauf, daemon=True).start()

    def _bereit(self):
        self.da = True
        self.auffrischen()

    def auffrischen(self):
        self.marker.rehighlight()
        self._vorarbeiten()
        self.neu.emit()

    def _vorarbeiten(self):
        if self.aktiv() and not self.feld.isReadOnly():
            buch.vorarbeiten([w for z in self.feld.toPlainText().split("\n") for _a, _e, w in self.falsche(z)])

    def aktiv(self):
        return self.da and an(self.db)

    def falsche(self, text):
        """[(Anfang, Ende, Wort)] aller unbekannten Wörter."""
        if not self.aktiv():
            return []
        aus = [m.span() for m in AUS.finditer(text)]
        return [(m.start(), m.end(), m.group()) for m in WORT.finditer(text)
                if not any(a < m.end() and m.start() < e for a, e in aus) and m.group() not in self.ok and not buch.kennt(m.group())]

    def eventFilter(self, o, e):
        if e.type() == QEvent.FocusOut:
            self._fertig_getippt()
        return False

    def _getippt(self):
        if self.feld.hasFocus():
            self.tippt = True
            self.pause.start()

    def _fertig_getippt(self):
        if self.tippt:
            self.tippt = False
            self.marker.rehighlightBlock(self.feld.textCursor().block())
            self._vorarbeiten()

    def menue(self, pos):
        m = self.feld.createStandardContextMenu()
        m.setAttribute(Qt.WA_DeleteOnClose)
        self.ergaenzen(m, pos)
        m.popup(self.feld.viewport().mapToGlobal(pos))
        self.m = m

    def ergaenzen(self, m, pos):
        erste = m.actions()[0] if m.actions() else None
        c = self.feld.cursorForPosition(pos)
        block, spalte = c.block(), c.positionInBlock()
        treffer = next(((a, e, w) for a, e, w in self.falsche(block.text()) if a <= spalte <= e), None)
        if treffer and not self.feld.isReadOnly():
            a, e, w = treffer
            vor = buch.vorschlaege(w)
            for s in vor:
                x = m.addAction(s, lambda s=s, p=block.position(): self.ersetzen(p + a, p + e, w, s))
                f = x.font()
                f.setBold(True)
                x.setFont(f)
                m.insertAction(erste, x)
            if not vor:
                x = m.addAction("Kein Vorschlag")
                x.setEnabled(False)
                m.insertAction(erste, x)
            m.insertAction(erste, m.addAction(f"„{w}“ ins Wörterbuch aufnehmen", lambda: self.lernen(w)))
            m.insertSeparator(erste)
        m.addSeparator()
        x = m.addAction("Rechtschreibung prüfen", self.umschalten)
        x.setCheckable(True)
        x.setChecked(an(self.db))

    def ersetzen(self, a, e, alt, neu):
        c = QTextCursor(self.feld.document())
        c.setPosition(a)
        c.setPosition(e, QTextCursor.KeepAnchor)
        if c.selectedText() == alt:                  # sonst hat sich der Text inzwischen verschoben
            c.insertText(neu)

    def lernen(self, w):
        self.db.set_setting("rechtschreibung_woerter", "\n".join(sorted(eigene(self.db) | {w})))
        self.ok.add(w)
        self.auffrischen()

    def umschalten(self):
        self.db.set_setting("rechtschreibung", "0" if an(self.db) else "1")
        if an(self.db) and not self.da:
            self._laden()
        self.auffrischen()
