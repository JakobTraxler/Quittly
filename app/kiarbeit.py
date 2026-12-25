"""KI-Arbeit im Hintergrund: Leiste oben im Hauptfenster und Vorlesen der Handy-Belege.
Hier wird nur gelesen. Eingetragen wird ausschließlich im Importfenster, wenn der Mensch bestätigt."""
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QToolButton, QVBoxLayout

from . import erkennung as E
from . import handybelege as HB
from . import ki as KI
from .icons import icon


class KiLeiste(QFrame):
    """Zeigt oben, was die KI gerade im Hintergrund tut. Je Aufgabe eine Zeile, ohne Aufgabe unsichtbar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(18, 10, 18, 0)
        self.lay.setSpacing(6)
        self.zeilen = {}
        self.hide()

    def setze(self, k, text, wert=None, knopf=None, fertig=False):
        """wert: 0–1 oder None (unbekannt). knopf: (Text, Funktion). fertig: Balken weg, mit × zum Schließen."""
        z = self.zeilen.get(k)
        if z is None:
            z = QFrame()
            z.setObjectName("infoCard")
            h = QHBoxLayout(z)
            h.setContentsMargins(14, 6, 10, 6)
            h.setSpacing(12)
            ic = QLabel()
            ic.setPixmap(icon("idee", "#7c3aed", 18).pixmap(18, 18))
            z.lbl = QLabel()
            z.lbl.setTextFormat(Qt.PlainText)
            z.lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            z.bar = QProgressBar()
            z.bar.setTextVisible(False)
            z.bar.setFixedWidth(200)
            z.b = QPushButton()
            z.fn = None
            z.b.clicked.connect(lambda *_, z=z: z.fn and z.fn())
            z.x = QToolButton()
            z.x.setObjectName("iconBtn")
            z.x.setText("×")
            z.x.setToolTip("Ausblenden")
            z.x.clicked.connect(lambda *_, k=k: self.weg(k))
            h.addWidget(ic)
            h.addWidget(z.lbl, 1)
            for w in (z.bar, z.b, z.x):
                h.addWidget(w)
            self.zeilen[k] = z
            self.lay.addWidget(z)
        z.lbl.setText(text)
        z.lbl.setToolTip(text)
        z.bar.setVisible(not fertig)
        z.bar.setRange(0, 0 if wert is None else 1000)
        if wert is not None:
            z.bar.setValue(int(wert * 1000))
        z.b.setVisible(bool(knopf))
        if knopf:
            z.b.setText(knopf[0])
            z.fn = knopf[1]
        z.x.setVisible(fertig)
        self.show()

    def weg(self, k):
        z = self.zeilen.pop(k, None)
        if z is not None:
            z.hide()
            z.deleteLater()
        self.setVisible(bool(self.zeilen))


class HandyLeser(QObject):
    """Liest neue Handy-Belege vor, damit beim Importieren der Vorschlag schon da ist."""
    _stand = Signal(int, object)
    _ende = Signal(int)

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.faden, self.nr, self.pause = None, 0, False
        self.versuche = {}                     # Datei → wie oft schon probiert
        self.n = self.ges = 0
        self._stand.connect(self._zeigen)
        self._ende.connect(self._fertig)

    @staticmethod
    def _id(f):
        st = f.stat()
        return str(f), st.st_size, st.st_mtime_ns

    def pruefen(self):
        """Gibt es Belege, die die KI noch nicht kennt? Dann im Hintergrund loslegen."""
        m = self.main
        if self.faden or self.pause or getattr(m.db, "closing", False) or not KI.aktiv() or not KI.handy_an():
            return
        ids = []
        for f in HB.neue_belege(m.config):
            try:
                i = self._id(f)
            except OSError:
                continue
            if self.versuche.get(i, 0) < 2:
                ids.append((f, i))
        if not ids:
            return
        self.nr += 1
        nr, ktx = self.nr, KI.kontext(m.db)
        self.n, self.ges, self.neu = 0, 0, 0
        self.faden = threading.Thread(target=self._lauf, args=(nr, ids, ktx), daemon=True)
        self.faden.start()

    def _lauf(self, nr, ids, ktx):
        gilt = lambda: nr == self.nr and not self.pause
        offen = []
        for f, i in ids:
            if KI.schon_gelesen(f, ktx) is not None:
                self.versuche[i] = 9
            elif HB._lesbar(f):
                offen.append((f, i))
        for n, (f, i) in enumerate(offen):
            if not gilt():
                break
            self._melde(self._stand, nr, (n, len(offen), f.name, 0))
            ok = 0
            self.versuche[i] = self.versuche.get(i, 0) + 1
            try:
                g = E.lesen(f)
                if g.fehler and (f.suffix.lower() == ".pdf" and not g.woerter or g.fehler.startswith(("Das PDF", "Das Bild"))):
                    self.versuche[i] = 9                 # dafür kann auch die KI nichts tun
                    continue
                KI.fragen(g, ktx, gilt, hinten=True)
                self.versuche[i], ok = 9, 1
            except KI.Abbruch:
                self.versuche[i] -= 1
                break
            except Exception:  # noqa: BLE001 – ein Beleg darf die anderen nicht aufhalten; Quittly liest ihn beim Import ohne KI
                pass
            self._melde(self._stand, nr, (n + 1, len(offen), f.name, ok))
        self._melde(self._ende, nr)

    @staticmethod
    def _melde(sig, *a):
        try:
            sig.emit(*a)
        except RuntimeError:                              # Quittly wird gerade beendet
            pass

    def _zeigen(self, nr, s):
        if nr != self.nr or self.pause:
            return
        self.n, self.ges, name, ok = s
        self.neu += ok
        self.main.ki_leiste.setze("handy", f"KI liest Handy-Beleg {min(self.n + 1, self.ges)} von {self.ges}: {name}", self.n / self.ges,
                                  ("Anhalten", self.anhalten))

    def _fertig(self, nr):
        if nr != self.nr:
            return
        self.faden = None
        if self.pause:
            return
        if self.neu:
            self.main.ki_leiste.setze("handy", "Handy-Belege sind gelesen, " + ("der Vorschlag liegt" if self.neu == 1 else
                                      f"{self.neu} Vorschläge liegen") + " bereit.", 1.0, ("Ansehen", self.ansehen), fertig=True)
            if self.main.tabs.currentWidget() is self.main.overview:
                self.main.overview.refresh()
        else:
            self.main.ki_leiste.weg("handy")

    def ansehen(self):
        self.main.ki_leiste.weg("handy")
        self.main.go("handy")

    def anhalten(self):
        """Bis zum nächsten Start von Quittly nicht mehr vorlesen (dauerhaft: Fenster „KI-Erkennung“)."""
        self.pause = True
        self.nr += 1
        self.faden = None
        self.main.ki_leiste.weg("handy")
        if not KI._vorne[0]:                          # nur stoppen, wenn sonst niemand auf eine Antwort wartet
            KI.stoppen()

    def schluss(self):
        self.pause = True
        self.nr += 1


def handy_vorschlaege(main):
    """Was die KI bei den wartenden Handy-Belegen schon gelesen hat: [(Datei, Rohantwort)]. Nur zum Anzeigen."""
    if not KI.aktiv() or not HB.ordner(main.config):
        return []
    l_ = main.handy_leser
    out = []
    ktx = None
    for f in HB.neue_belege(main.config):
        try:
            if l_.versuche.get(l_._id(f)) != 9:
                continue
        except OSError:
            continue
        ktx = ktx or KI.kontext(main.db)
        d = KI.schon_gelesen(f, ktx)
        if d:
            out.append((f, d))
    return out


