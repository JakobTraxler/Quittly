"""Ein Fenster für alles, was hereinkommt: Kontoauszüge, Rechnungen, Belege, Fotos, Handy-Belege, Excel, sevdesk.
Quittly erkennt die Dateien, vergleicht sie mit den vorhandenen Daten und schlägt etwas vor. Gespeichert wird erst per Klick."""
import html
import queue
import shutil
import tempfile
import threading
import time
import zipfile
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QProgressBar, QPushButton, QSplitter, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from . import erkennung as E
from . import handybelege as HB
from . import ki as KI
from . import theme as T
from .core import eur, iso_to_de
from .icons import icon, search_icon

DATEN = {"bank": "Kontoumsätze", "excel": "Excel-Tabelle", "sevdesk": "sevdesk-Export", "backup": "Quittly-Sicherung"}
WAS = {"beleg": "Beleg", "gutschrift": "Gutschrift", "eigene": "Deine Rechnung", "angebot": "Dein Angebot", "mahnung": "Mahnung",
       "anderes": "Unklar"}
A_TEXT = {"neu_a": "Neue Ausgabe", "neu_e": "Neue Einnahme", "anhaengen": "An Buchung hängen", "rechnung": "Als eigene Rechnung",
          "nichts": "Nichts tun", "weg": "Aus dem Handy-Ordner wegräumen"}


def art_der_datei(fn):
    f = str(fn).lower()
    if f.endswith((".csv", ".json", ".txt")):
        return "bank"
    if f.endswith((".xlsx", ".xlsm")):
        return "excel"
    if f.endswith(".zip"):
        try:
            with zipfile.ZipFile(fn) as z:
                n = z.namelist()
        except (OSError, zipfile.BadZipFile):
            return None
        if any("Buchungsstapel" in x for x in n):
            return "sevdesk"
        return "backup" if any(x == "daten.db" or x.endswith("/daten.db") for x in n) else None
    return "doc" if Path(f).suffix in E.BILDER | {".pdf"} else None


class Zeile:
    """Eine Datei (oder mehrere Fotos eines Belegs) im Importfenster."""

    def __init__(self, pfad, kind, handy=False):
        self.dateien, self.kind, self.handy = [Path(pfad)], kind, handy
        self.g = self.r = self.a = None
        self.stand = "liest" if kind == "doc" else "bereit"      # liest | ki | bereit
        self.haken = False
        self.hand = set()                                        # Felder, die der Mensch selbst geändert hat – die bleiben immer
        self.gs, self.nr = [], 0                                 # gelesene Seiten; nr: ältere KI-Antworten gelten nicht mehr
        self.dopp = None                                         # gleicher Beleg weiter oben in der Liste
        self.quelle = None                                       # aufgeteiltes PDF: das Original
        self.gut = None                                          # Gutschrift: Buchung, zu der sie gehört
        self.ki = ""                                             # "" | wartet | liest | gelesen | fehler
        self.aktion, self.buchung = "nichts", None
        self.text, self.datum, self.betrag, self.kategorie, self.zahlungsart = "", "", None, None, "Bank"

    @property
    def beruehrt(self):
        return bool(self.hand)

    def bereit(self):
        if self.kind != "doc":
            return self.kind != "backup"
        if self.stand == "liest" or self.aktion == "nichts":
            return False
        if self.aktion == "anhaengen":
            return bool(self.buchung)
        if self.aktion in ("rechnung", "weg"):
            return True
        return bool(self.betrag and self.datum)

    def hash(self):
        if not hasattr(self, "_hash"):
            try:
                self._hash = E.pruefsumme(self.dateien[0])
            except OSError:
                self._hash = ""
        return self._hash

    def vollstaendig(self):
        """Ohne offene Fragen – nur solche Zeilen werden von selbst oder mit „Alle vollständigen anhaken“ angehakt."""
        return self.bereit() and not self.fehler_text() and not self.dopp and not (
            self.kind == "doc" and self.aktion in ("neu_a", "neu_e") and self.a and self.a["treffer"])

    def fehler_text(self):
        """Was fehlt noch, bevor die Zeile übernommen werden kann?"""
        if self.aktion in ("neu_a", "neu_e"):
            if not self.betrag:
                return "Betrag fehlt"
            if not self.datum:
                return "Datum fehlt"
            if not self.kategorie:
                return "Kategorie fehlt noch"
        if self.aktion == "anhaengen" and not self.buchung:
            return "Buchung wählen"
        return ""


class _Sig(QObject):
    gelesen = Signal(object, object)
    ki_start = Signal(object)
    ki = Signal(object, object)


class ImportDialog(QDialog):
    def __init__(self, main, files=None, handy=False):
        super().__init__(main)
        from .dialogs import DialogHeader, _DropZone, date_edit, fill_zahlungsart, money_spin
        from .preview import FilePreview
        self.main, self.db = main, main.db
        self.zeilen, self.fertig_n, self.geaendert, self.zu = [], 0, False, False
        self.tmp = Path(tempfile.mkdtemp(prefix="quittly_import_"))
        self._jpg = {}
        self.teile = {}                                          # aufgeteiltes PDF: {Original: Seiten, die noch offen sind}
        self.setWindowTitle("Importieren")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.setAcceptDrops(True)
        self.resize(1240, 760)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        self.head = DialogHeader("import", "#0f766e", "Importieren", "", hilfe="import")
        lay.addWidget(self.head)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        # ---- Seite 1: Dateien wählen
        s1 = QWidget()
        v = QVBoxLayout(s1)
        v.setContentsMargins(40, 10, 40, 0)
        v.setSpacing(14)
        dz = _DropZone(self.dazu, self.waehlen)
        dz.setMinimumHeight(230)
        v.addWidget(dz)
        t = QLabel("Alles auf einmal geht: Kontoumsätze (CSV, JSON), Rechnungen und Belege (PDF, Fotos), die Excel-Vorlage, der "
                   "sevdesk-Export. Quittly erkennt selbst, was es ist, und macht Vorschläge. Gespeichert wird erst, wenn du bestätigst.")
        t.setWordWrap(True)
        t.setObjectName("hint")
        v.addWidget(t)
        g = QGridLayout()
        g.setSpacing(10)
        self.b_handy = self._karte("clip", "#0f766e", "Handy-Belege", "")
        self.b_handy.clicked.connect(self.handy_dazu)
        self.b_ki = self._karte("idee", "#7c3aed", "KI-Erkennung", "")
        self.b_ki.clicked.connect(self.ki_fenster)
        self.b_undo = self._karte("wiederholen", "#64748b", "Letzten Import rückgängig", "")
        self.b_undo.clicked.connect(self.rueckgaengig)
        for i, b in enumerate((self.b_handy, self.b_ki, self.b_undo)):
            g.addWidget(b, 0, i)
        v.addLayout(g)
        v.addStretch()
        self.stack.addWidget(s1)

        # ---- Seite 2: prüfen
        s2 = QWidget()
        v = QVBoxLayout(s2)
        v.setContentsMargins(0, 0, 0, 0)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setObjectName("infoCard")
        self.info.setMargin(10)
        self.info.hide()
        v.addWidget(self.info)
        sp = QSplitter(Qt.Horizontal)
        self.tab = QTableWidget(0, 6)
        self.tab.setHorizontalHeaderLabels(["", "Datei", "Erkannt", "Datum", "Betrag", "Vorschlag"])
        self.tab.verticalHeader().hide()
        self.tab.setShowGrid(False)
        self.tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tab.customContextMenuRequested.connect(self.menue)
        hh = self.tab.horizontalHeader()
        for c, b in enumerate((30, 130, 0, 104, 104, 182)):
            if b:
                self.tab.setColumnWidth(c, b)
            else:
                hh.setSectionResizeMode(c, QHeaderView.Stretch)
        hh.setMinimumSectionSize(24)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.tab.itemChanged.connect(self._haken)
        self.tab.itemSelectionChanged.connect(self.gewaehlt)
        sp.addWidget(self.tab)
        rechts = QSplitter(Qt.Vertical)
        self.view = FilePreview("import", self, "Links eine Zeile anklicken")
        rechts.addWidget(self.view)
        self.det = QFrame()
        dl = QVBoxLayout(self.det)
        dl.setContentsMargins(6, 6, 0, 0)
        dl.setSpacing(6)
        self.d_hin = QLabel()
        self.d_hin.setWordWrap(True)
        self.d_hin.setTextFormat(Qt.RichText)
        self.d_hin.linkActivated.connect(self._hinweis_klick)
        dl.addWidget(self.d_hin)
        f = QFormLayout()
        self.d_akt = QComboBox()
        self.d_akt.currentIndexChanged.connect(lambda *_: self._feld("aktion", self.d_akt.currentData()))
        f.addRow("Was tun?", self.d_akt)
        self.d_text = QLineEdit()
        self.d_text.textEdited.connect(lambda s: self._feld("text", s))
        self.d_dat = date_edit(None)
        self.d_dat.dateChanged.connect(lambda d: self._feld("datum", d.toString("yyyy-MM-dd")))
        self.d_dat.setToolTip("Für die Steuer zählt der Tag, an dem bezahlt wurde.")
        self.d_bet = money_spin()
        self.d_bet.valueChanged.connect(lambda x: self._feld("betrag", x))
        self.d_kat = QComboBox()
        self.d_kat.currentIndexChanged.connect(lambda *_: self._feld("kategorie", self.d_kat.currentData()))
        self.d_za = QComboBox()
        fill_zahlungsart(self.d_za, self.db, "Bank")
        self.d_za.currentTextChanged.connect(lambda s: self._feld("zahlungsart", s))
        self.d_bet.setMinimumWidth(86)
        self.d_za.setMinimumWidth(102)
        zeile = QHBoxLayout()
        zeile.addWidget(self.d_dat, 1)
        zeile.addWidget(self.d_bet, 1)
        zeile.addWidget(self.d_za, 1)
        self.w_zeile = QWidget()
        self.w_zeile.setLayout(zeile)
        zeile.setContentsMargins(0, 0, 0, 0)
        f.addRow("Beschreibung", self.d_text)
        f.addRow("Bezahlt am", self.w_zeile)
        f.addRow("Kategorie", self.d_kat)
        self.d_gut = QComboBox()
        self.d_gut.setToolTip("Dann sinken die Ausgaben beim richtigen Kauf und in der richtigen Kategorie")
        self.d_gut.currentIndexChanged.connect(lambda *_: self._feld("gut", self.d_gut.currentData()))
        f.addRow("Gehört zu", self.d_gut)
        self.d_mehr = QPushButton("Alle Felder …")
        self.d_mehr.setToolTip("Öffnet das normale Buchungsfenster mit den erkannten Werten (Kontakt, Auftrag, Privatanteil …)")
        self.d_mehr.clicked.connect(self.im_fenster)
        f.addRow("", self.d_mehr)
        self.form = f
        dl.addLayout(f)
        self.w_buch = QWidget()
        bl = QVBoxLayout(self.w_buch)
        bl.setContentsMargins(0, 0, 0, 0)
        self.such = QLineEdit()
        self.such.setPlaceholderText("Alle Buchungen durchsuchen …")
        search_icon(self.such)
        self.such.setClearButtonEnabled(True)
        self.such.textChanged.connect(self.buchungen)
        bl.addWidget(self.such)
        self.btab = QTableWidget(0, 3)
        self.btab.horizontalHeader().hide()
        self.btab.verticalHeader().hide()
        self.btab.setShowGrid(False)
        self.btab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.btab.setSelectionMode(QAbstractItemView.SingleSelection)
        self.btab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.btab.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.btab.setColumnWidth(0, 88)
        self.btab.setColumnWidth(2, 96)
        self.btab.itemSelectionChanged.connect(self._buchung)
        bl.addWidget(self.btab, 1)
        dl.addWidget(self.w_buch, 1)
        dl.addStretch()
        rechts.addWidget(self.det)
        rechts.setSizes([380, 300])
        sp.addWidget(rechts)
        sp.setStretchFactor(0, 1)
        sp.setChildrenCollapsible(False)
        self.tab.setMinimumWidth(680)
        rechts.setMaximumWidth(620)
        sp.setSizes([780, 420])
        v.addWidget(sp, 1)
        self.stack.addWidget(s2)

        # ---- KI-Fortschritt
        self.ki_box = QFrame()
        self.ki_box.setObjectName("infoCard")
        kl = QHBoxLayout(self.ki_box)
        kl.setContentsMargins(14, 8, 14, 8)
        kl.setSpacing(12)
        self.ki_lbl = QLabel()
        self.ki_lbl.setMinimumWidth(420)
        self.ki_bar = QProgressBar()
        self.ki_bar.setFormat("%p %")
        self.ki_aus = QPushButton("Ohne KI weiter")
        self.ki_aus.setToolTip("Die restlichen Belege bleiben so, wie Quittly sie ohne KI gelesen hat")
        self.ki_aus.clicked.connect(self.ohne_ki)
        self.ki_mini = QPushButton("Im Hintergrund weiter")
        self.ki_mini.setToolTip("Das Fenster geht zu, die KI liest weiter. Den Fortschritt siehst du oben in Quittly, dort kommst du auch zurück.")
        self.ki_mini.clicked.connect(self.minimieren)
        self.mini = False
        kl.addWidget(self.ki_lbl)
        kl.addWidget(self.ki_bar, 1)
        kl.addWidget(self.ki_mini)
        kl.addWidget(self.ki_aus)
        self.ki_box.hide()
        lay.addWidget(self.ki_box)
        self.ki_ges = self.ki_n = 0
        self.ki_z, self.ki_seit, self.ki_kalt = None, 0.0, False
        self.uhr = QTimer(self)
        self.uhr.setInterval(500)
        self.uhr.timeout.connect(self._ki_anzeige)

        # ---- Fuß
        foot = QFrame()
        foot.setObjectName("dlgFoot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(0, 12, 0, 0)
        self.b_plus = QPushButton("+ Dateien …")
        self.b_plus.clicked.connect(self.waehlen)
        self.b_alle = QToolButton()
        self.b_alle.setText("Alle vollständigen anhaken")
        self.b_alle.setToolTip("Hakt alles an, wo nichts mehr fehlt. Mögliche Doppelte und Zeilen ohne Kategorie bleiben frei.")
        self.b_alle.clicked.connect(self.alle)
        self.l_stand = QLabel()
        self.l_stand.setObjectName("hint")
        fl.addWidget(self.b_plus)
        fl.addWidget(self.b_alle)
        fl.addWidget(self.l_stand)
        fl.addStretch()
        cl = QPushButton("Schließen")
        cl.clicked.connect(self.reject)
        fl.addWidget(cl)
        self.b_ok = QPushButton("Übernehmen")
        self.b_ok.setObjectName("primary")
        self.b_ok.clicked.connect(self.uebernehmen)
        fl.addWidget(self.b_ok)
        lay.addWidget(foot)

        # ---- Hintergrund: lesen, dann (freiwillig) KI
        self.sig = _Sig(self)
        self.sig.gelesen.connect(self._gelesen)
        self.sig.ki.connect(self._ki)
        self.sig.ki_start.connect(self._ki_start)
        self.q1, self.q2 = queue.Queue(), queue.Queue()
        self.ktx = KI.kontext(self.db)
        for q, fn in ((self.q1, self._leser), (self.q2, self._frager)):
            threading.Thread(target=fn, args=(q,), daemon=True).start()
        self._voll = False
        self.start_seite()
        self.anzeigen()
        if handy:
            self.handy_dazu(still=True)
        if files:
            QTimer.singleShot(0, lambda: self.dazu(files))

    def _karte(self, ic, col, titel, sub):
        b = QPushButton(f"  {titel}\n  {sub}")
        b.setObjectName("importCard")
        b.setIcon(icon(ic, col, 26))
        b.setIconSize(QSize(26, 26))
        b.setCursor(Qt.PointingHandCursor)
        b.setMinimumHeight(64)
        return b

    def start_seite(self):
        cfg = self.main.config
        n = len(HB.neue_belege(cfg))
        self.b_handy.setText("  Handy-Belege\n  " + (f"{n} warte{'t' if n == 1 else 'n'}" if HB.ordner(cfg) else "Ordner einrichten …"))
        kd = getattr(self.main, "ki_dialog", None)
        self.b_ki.setText("  KI-Erkennung\n  " + ("wird gerade geladen …" if kd is not None and kd.faden else "eingeschaltet" if KI.aktiv() else "aus" if KI.eingerichtet() else "freiwillig einrichten …"))
        st = self.main.backup.import_staende()
        self.b_undo.setVisible(bool(st))
        if st:
            self.b_undo.setText(f"  Letzten Import rückgängig\n  vom {st[0][0]:%d.%m.%Y, %H:%M}")

    # ------------------------------------------------------------ Dateien dazu
    def waehlen(self):
        from PySide6.QtCore import QSettings
        st = QSettings("Quittly", "Quittly")
        start = st.value("ordner/import", "") or str(Path.home() / "Downloads")
        fs, _ = QFileDialog.getOpenFileNames(
            self, "Dateien zum Importieren wählen", start if Path(start).exists() else str(Path.home() / "Downloads"),
            "Unterstützte Dateien (*.csv *.json *.txt *.pdf *.jpg *.jpeg *.png *.heic *.webp *.tif *.tiff *.xlsx *.xlsm *.zip);;Alle Dateien (*)")
        if fs:
            st.setValue("ordner/import", str(Path(fs[0]).parent))
            self.dazu(fs)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        fs = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if fs:
            e.acceptProposedAction()
            self.dazu(fs)

    def dazu(self, files, handy=False):
        da = {str(p) for z in self.zeilen for p in z.dateien}
        fremd, alle = [], []
        for f in files:
            f = Path(f)
            alle += sorted(x for x in f.iterdir() if x.is_file() and not x.name.startswith((".", "~"))) if f.is_dir() else [f]
        for f in alle:
            if str(f) in da:
                continue
            k = art_der_datei(f)
            if not k:
                fremd.append(f.name)
                continue
            z = Zeile(f, k, handy)
            z.haken = k in ("bank", "excel", "sevdesk")
            da.add(str(f))
            self.zeilen.append(z)
            if k == "doc":
                self.q1.put(z)
        if fremd:
            QMessageBox.information(self, "Nicht alles erkannt", "Damit kann Quittly nichts anfangen:\n• " + "\n• ".join(fremd[:12]) +
                                    ("\n…" if len(fremd) > 12 else ""))
        self.anzeigen()
        if self.zeilen and self.tab.currentRow() < 0:
            self.tab.selectRow(0)

    def handy_dazu(self, still=False):
        if not HB.ordner(self.main.config) or not HB.ordner(self.main.config).is_dir():
            if not HB.bereit(self.main, self):
                return
        fs = HB.neue_belege(self.main.config)
        if fs:
            self.dazu(fs, True)
        elif still is not True:
            QMessageBox.information(self, "Handy-Belege", "Gerade warten keine neuen Belege im Ordner.")
        self.start_seite()

    def ki_fenster(self):
        KI.fenster(self.db, self)
        self.start_seite()

    # ------------------------------------------------------------ Hintergrund
    def _leser(self, q):
        while True:
            z = q.get()
            if z is None or self.zu:
                return
            try:
                g = E.lesen(z.dateien[0])
            except Exception as x:  # noqa: BLE001 – eine kaputte Datei darf die anderen nicht aufhalten
                g = E.Gelesen(z.dateien[0], [], "leer", f"Datei nicht lesbar ({x}).")
            try:
                self.sig.gelesen.emit(z, g)
            except RuntimeError:
                return

    def _frager(self, q):
        while True:
            z = q.get()
            if z is None or self.zu:
                return
            z, nr = z
            if z.stand != "ki" or z not in self.zeilen or nr != z.nr:   # „Ohne KI weiter“, aus der Liste genommen, Seiten geändert
                continue
            try:
                self.sig.ki_start.emit(z)
            except RuntimeError:
                return
            try:
                e = KI.fragen(z.g, self.ktx, lambda: not self.zu and z.stand == "ki" and nr == z.nr)
            except Exception as x:  # noqa: BLE001
                e = x
            try:
                self.sig.ki.emit(z, (nr, e))
            except RuntimeError:
                return

    def _gelesen(self, z, g):
        if z not in self.zeilen or self.zu:
            return
        z.gs = [g]
        self._deuten(z)

    def _deuten(self, z):
        """Gelesenen Text (alle Seiten zusammen) deuten, Vorschlag machen und bei Bedarf die KI fragen."""
        z.nr += 1
        g = z.g = z.gs[0] if len(z.gs) == 1 else E.zusammengelegt(z.gs)
        z.r = E.deuten(g, self.db)
        if z.handy and g.fehler and not HB._lesbar(z.dateien[0]):
            z.r["fehler"] = "Wird gerade noch aus der Cloud geladen (oder ist beschädigt). Bitte in einer Minute noch einmal öffnen."
        z.stand, z.ki = "bereit", ""
        self.vorschlagen(z)
        da = z.a["vorschlag"] == "vorhanden" or (z.dopp and z.dopp[1])          # schon da: die KI braucht es nicht zu lesen
        if KI.aktiv() and not da and (g.woerter or z.dateien[0].suffix.lower() != ".pdf") and not g.fehler.startswith(("Das PDF", "Das Bild")):
            z.stand, z.ki = "ki", "wartet"
            if not self.uhr.isActive():
                self.ki_ges = self.ki_n = 0
                self.ki_z = None
                self.uhr.start()
            self.ki_ges += 1
            self.q2.put((z, z.nr))
        self._neu(z)

    def _ki_start(self, z):
        self.ki_z, self.ki_seit, self.ki_kalt = z, time.time(), not KI.dienst.laeuft()
        z.ki = "liest"
        self._neu(z)
        self._ki_anzeige()

    def _ki_anzeige(self):
        warten = sum(1 for z in self.zeilen if z.stand == "ki")
        if not warten or self.zu:
            self.uhr.stop()
            self.ki_box.hide()
            if self.mini and not self.zu:
                n = sum(z.kind == "doc" for z in self.zeilen)
                self.main.ki_leiste.setze("import", f"Import: {n} Beleg{'e sind' if n > 1 else ' ist'} fertig gelesen. Übernommen ist noch nichts.",
                                          1.0, ("Vorschläge ansehen", self.zeig_wieder), fertig=True)
            return
        self.ki_ges = max(self.ki_ges, self.ki_n + warten)
        self.ki_bar.setRange(0, self.ki_ges)
        self.ki_bar.setValue(self.ki_n)
        t = f"KI liest Beleg {min(self.ki_n + 1, self.ki_ges)} von {self.ki_ges}"
        if self.ki_z is not None:
            t = ("KI wird gestartet, das dauert beim ersten Beleg länger" if self.ki_kalt else
                 f"{t}: {self.ki_z.dateien[0].name[:34]}") + f" · {int(time.time() - self.ki_seit)} s"
        self.ki_lbl.setText(t)
        self.ki_box.show()
        if self.mini:
            self.main.ki_leiste.setze("import", "Import: " + t, self.ki_n / self.ki_ges, ("Öffnen", self.zeig_wieder))

    def minimieren(self):
        """Fenster zu, die KI liest weiter. Der Stand steht oben im Hauptfenster."""
        self.mini, self.main.import_mini = True, self
        self.view.release()
        self._zeigt = None
        self.hide()                              # beendet nur das Anzeigen – Liste und Fäden bleiben
        self._ki_anzeige()

    def zeig_wieder(self, files=None, handy=False):
        if self.zu:
            return
        self.mini, self.main.import_mini = False, None
        self.main.ki_leiste.weg("import")
        self._vorh = None
        for z in self.zeilen:                    # inzwischen kann sich in Quittly etwas geändert haben
            if z.kind == "doc" and z.r and z.stand == "bereit":
                an = z.haken
                if z.buchung and not self.db.one("SELECT 1 FROM bookings WHERE id=?", (z.buchung,)):
                    z.hand -= {"buchung", "aktion"}
                self.vorschlagen(z)
                z.haken = z.haken and an
        self.ktx = KI.kontext(self.db)
        self.start_seite()
        self.anzeigen()
        self.gewaehlt()
        if handy:
            self.handy_dazu(still=True)
        if files:
            QTimer.singleShot(0, lambda: self.dazu(files))
        self.exec()

    def ohne_ki(self):
        """Nicht länger warten: Es bleibt bei dem, was Quittly ohne KI gelesen hat."""
        for z in self.zeilen:
            if z.stand == "ki":
                z.stand, z.ki = "bereit", ""
        self.uhr.stop()
        self.ki_box.hide()
        KI.stoppen()
        self.anzeigen()

    def _ki(self, z, e):
        nr, e = e
        self.ki_n += 1
        self.ki_z = None
        if z not in self.zeilen or self.zu or z.stand != "ki" or nr != z.nr:
            self._ki_anzeige()
            return
        z.stand = "bereit"
        if isinstance(e, Exception):
            z.r, z.ki = dict(z.r, ki_fehler=str(e)), "fehler"
        else:
            z.r, z.ki = KI.zusammen(z.r, e, z.g, self.ktx["ich"]), "gelesen"
        self._ki_anzeige()
        self.vorschlagen(z)                      # was der Mensch schon geändert hat, bleibt
        self._neu(z)

    def vorschlagen(self, z):
        hand = {f: getattr(z, f) for f in z.hand}
        r = z.r
        such = dict(r)
        if hand.get("betrag"):                   # selbst eingetragener Euro-Betrag zählt mehr als der gelesene
            such.update(betrag=hand["betrag"], waehrung="EUR")
        if hand.get("datum"):
            such["datum"] = hand["datum"]
        if hand.get("aktion") in ("neu_a", "neu_e", "anhaengen") and r["art"] in ("eigene", "angebot", "mahnung", "anderes"):
            such["art"] = "gutschrift" if hand["aktion"] == "neu_e" else "beleg"
        z.a = a = E.abgleich(self.db, such, self._belege())
        if a["buchung"] and a["vorschlag"] == "anhaengen":
            andere = {x.buchung for x in self.zeilen if x is not z and x.aktion == "anhaengen"}
            if a["buchung"] in andere:           # zwei gleiche Belege: nicht beide an dieselbe Buchung
                frei = [b for b in a["treffer"] if b not in andere and not self.db.attachments(b)]
                a["buchung"] = frei[0] if frei else None
                if not frei:
                    a["vorschlag"] = "neu"
                    a["hinweise"] = ["Ein anderer Beleg passt schon zur gleichen Buchung – ist das derselbe Beleg doppelt?"]
        z.buchung = a["buchung"]
        z.aktion = {"neu": "neu_e" if r["art"] == "gutschrift" else "neu_a", "anhaengen": "anhaengen", "rechnung": "rechnung"}.get(
            a["vorschlag"], "nichts")
        if z.handy and a["vorschlag"] == "vorhanden" and not a.get("anders"):
            z.aktion = "weg"
        z.text = r["name"] + (f" – {r['text']}" if r["text"] and r["name"] else r["text"])
        z.datum = r["datum"] or (HB.aufnahmedatum(z.dateien[0]).isoformat() if z.handy else "")
        z.betrag = abs(r["betrag"]) if r["betrag"] is not None and r["waehrung"] == "EUR" else None
        z.kategorie = a["kategorie_id"]
        z.gut = a["gut"][0] if a["gut"] and a["gut_sicher"] else None
        t = z.g.text.lower()
        z.zahlungsart = "Bar" if ("gegeben" in t or "rückgeld" in t or "retourgeld" in t or "barzahlung" in t) and "karte" not in t else "Bank"
        for f, v in hand.items():
            setattr(z, f, v)
        if "buchung" not in hand and z.aktion != "anhaengen":
            z.buchung = a["buchung"]
        self._doppelte()
        doppelt = any("Gleicher Betrag" in h or "derselbe" in h for h in a["hinweise"])
        z.haken = z.vollstaendig() and not doppelt and not a.get("anders") and (not r["unsicher"] or z.aktion == "weg") and (
            such["waehrung"] == "EUR") and (z.aktion != "weg" or bool(a.get("datei"))) and (r["art"] != "gutschrift" or bool(z.gut)
                                                                                         or z.aktion != "neu_e")

    # ------------------------------------------------------------ Derselbe Beleg zweimal in der Liste
    def _schluessel(self, z):
        return E._norm(z.r["name"])[:8], E._norm(z.r["nummer"])

    def _doppelte(self):
        """Merkt sich bei jeder Zeile, ob weiter oben schon derselbe Beleg steht: (Zeile, ist es dieselbe Datei?)."""
        docs = [z for z in self.zeilen if z.kind == "doc" and z.r]
        for i, z in enumerate(docs):
            alt, z.dopp = z.dopp, None
            for o in docs[:i]:
                if o.dopp:
                    continue
                gleich = z.hash() and z.hash() == o.hash()
                (n1, r1), (n2, r2) = self._schluessel(z), self._schluessel(o)
                if gleich or (z.betrag and o.betrag and abs(z.betrag - o.betrag) < 0.006 and z.datum == o.datum and not (
                        r1 and r2 and r1 != r2) and ((r1 and r1 == r2) or (n1 and n1 == n2))):
                    z.dopp = (o, bool(gleich))
                    break
            if z.dopp and not alt:
                z.haken = False
            if (z.dopp is None) != (alt is None) and self.zeilen.index(z) < self.tab.rowCount():
                self.tab.blockSignals(True)
                self._male(self.zeilen.index(z))
                self.tab.blockSignals(False)

    def _belege(self):
        if not hasattr(self, "_vorh") or self._vorh is None:
            self._vorh = E.vorhandene_belege(self.db)
        return self._vorh

    # ------------------------------------------------------------ Liste
    def anzeigen(self):
        self.stack.setCurrentIndex(1 if self.zeilen else 0)
        for w in (self.b_plus, self.b_alle, self.b_ok):
            w.setVisible(bool(self.zeilen))
        if not self.zeilen:
            self.view.release()
        alt = self.zeile()
        self.tab.blockSignals(True)
        self.tab.setRowCount(len(self.zeilen))
        for i in range(len(self.zeilen)):
            self._male(i)
        self.tab.blockSignals(False)
        if alt in self.zeilen:
            self.tab.selectRow(self.zeilen.index(alt))
        self._stand()

    def _neu(self, z):
        if z not in self.zeilen:
            return
        i = self.zeilen.index(z)
        self.tab.blockSignals(True)
        self._male(i)
        self.tab.blockSignals(False)
        if self.zeile() is z:
            self.gewaehlt()
        self._stand()

    def _male(self, i):
        z = self.zeilen[i]
        grau, orange = T.c("#9ca3af"), T.c("#c2410c")
        farbe = None
        dat, bet = iso_to_de(z.datum) if z.datum else "", eur(z.betrag) if z.betrag else ""
        if z.kind != "doc":
            was, vor = DATEN[z.kind], {"backup": "Einstellungen → Sicherung", "sevdesk": "Umstieg starten"}.get(z.kind, "Umsätze prüfen"
                                                                                                          if z.kind == "bank" else "Prüfen")
        elif z.stand == "liest":
            was, vor, farbe = "wird gelesen …", "", grau
        else:
            r = z.r
            was = WAS.get(r["art"], "") + (f" · {r['name']}" if r["name"] and r["art"] not in ("eigene", "angebot") else "") + \
                (f" · {r['nummer']}" if r["nummer"] and r["art"] in ("eigene", "angebot") else "")
            if r["waehrung"] != "EUR" and not z.betrag and r["betrag"]:
                bet = f"{r['betrag']:.2f} {r['waehrung']}".replace(".", ",")
            vor = A_TEXT[z.aktion]
            if z.a and z.a["vorschlag"] == "vorhanden" and z.aktion == "nichts":
                vor, farbe = "Schon vorhanden", grau
            elif z.dopp:
                vor, farbe = "Doppelt in der Liste?", orange
            elif z.fehler_text():
                vor, farbe = z.fehler_text(), orange
        name = z.dateien[0].name + (f"  + {len(z.dateien) - 1} Seite{'n' if len(z.dateien) > 2 else ''}" if len(z.dateien) > 1 else "")
        c0 = QTableWidgetItem()
        c0.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable if z.bereit() else Qt.ItemIsSelectable)
        c0.setCheckState(Qt.Checked if z.haken and z.bereit() else Qt.Unchecked)
        self.tab.setItem(i, 0, c0)
        for c, t in enumerate((name, was, dat, bet, vor), 1):
            it = QTableWidgetItem(t)
            it.setToolTip("\n".join(z.a["hinweise"]) if c == 5 and z.a else t)
            if c == 4:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if c == 2 and z.ki:
                f_, h_ = {"wartet": ("#9ca3af", "Wartet auf die KI"), "liest": ("#7c3aed", "Die KI liest gerade"),
                          "gelesen": ("#16a34a", "Mit KI gelesen"), "fehler": ("#dc2626", "KI hat nicht geklappt, ohne KI gelesen")}[z.ki]
                it.setIcon(icon("idee", f_, 16))
                it.setToolTip(f"{h_}\n{t}")
            if farbe and (c == 5 or farbe == grau):
                it.setForeground(QColor(farbe))
            if c == 4 and z.r and "betrag" in z.r["unsicher"] and not z.beruehrt or c == 3 and z.r and "datum" in z.r["unsicher"] \
                    and not z.beruehrt:
                it.setForeground(QColor(orange))
            self.tab.setItem(i, c, it)

    def _haken(self, it):
        if it.column() == 0 and it.row() < len(self.zeilen):
            self.zeilen[it.row()].haken = it.checkState() == Qt.Checked
            self._stand()

    def alle(self):
        for z in self.zeilen:
            z.haken = z.haken or z.vollstaendig()
        self.anzeigen()

    def gewaehlte(self):
        return [self.zeilen[i] for i in sorted({x.row() for x in self.tab.selectedIndexes()}) if i < len(self.zeilen)]

    def zeile(self):
        g = self.gewaehlte()
        return g[0] if g else None

    def _stand(self):
        n = sum(1 for z in self.zeilen if z.haken and z.bereit())
        l_ = sum(z.stand == "liest" for z in self.zeilen)
        self.b_ok.setText(f"{n} übernehmen" if n else "Übernehmen")
        self.b_ok.setEnabled(n > 0 and not l_)
        self.l_stand.setText(f"{l_} werden noch gelesen …" if l_ else "")
        m = len(self.zeilen)
        self.head.set_text(sub=f"{m} Datei{'' if m == 1 else 'en'} – nur Angehaktes wird übernommen, davor wird der Stand gesichert" if m else
                           "Dateien hineinziehen, Vorschläge prüfen, übernehmen")

    # ------------------------------------------------------------ Einzelheiten
    def vorschau(self, f):
        """Datei zum Anzeigen und Übernehmen: iPhone-Fotos als JPG, sonst das Original."""
        f = Path(f)
        if f.suffix.lower() not in HB.HEIC:
            return f
        if f not in self._jpg:
            ziel = self.tmp / f"{len(self._jpg)}_{f.stem}.jpg"
            self._jpg[f] = ziel if HB.heic_zu_jpg(f, ziel) else f
        return self._jpg[f]

    def gewaehlt(self):
        z = self.zeile()
        self.det.setVisible(bool(z))
        if not z:
            self.view.clear()
            return
        if getattr(self, "_zeigt", None) != z.dateien[0]:
            self._zeigt = z.dateien[0]
            self.view.show_file(self.vorschau(z.dateien[0]))
        self._voll = True
        doc = z.kind == "doc" and z.stand != "liest"
        self.d_akt.clear()
        if doc:
            for k in (("rechnung", "neu_a", "neu_e", "anhaengen", "nichts") if z.r["art"] in ("eigene", "angebot") else
                      ("neu_a", "neu_e", "anhaengen", "rechnung", "nichts")) + (("weg",) if z.handy else ()):
                self.d_akt.addItem(A_TEXT[k], k)
            if self.d_akt.findData(z.aktion) < 0:
                self.d_akt.addItem(A_TEXT[z.aktion], z.aktion)
            self.d_akt.setCurrentIndex(self.d_akt.findData(z.aktion))
            self.d_text.setText(z.text)
            self.d_dat.setDate(QDate.fromString(z.datum, "yyyy-MM-dd") if z.datum else QDate.currentDate())
            self.d_bet.setValue(z.betrag or 0)
            self.d_za.setCurrentText(z.zahlungsart)
            self._kategorien(z)
        self._voll = False
        self._felder(z, doc)
        self._hinweise(z)

    def _hinweis_klick(self, link):
        z = self.zeile()
        if not z:
            return
        if link == "heute":
            self._feld("datum", self.d_dat.date().toString("yyyy-MM-dd"))
        elif link == "teilen":
            self.aufteilen(z)

    def _hinweise(self, z):
        doc = z.kind == "doc" and z.stand != "liest"
        h = []
        if z.kind == "backup":
            h = ["Das ist eine Quittly-Sicherung. Zurückspielen kannst du sie unter Einstellungen → Sicherung."]
        elif z.kind != "doc":
            h = ["Beim Übernehmen öffnet sich eine Vorschau, in der du jede Zeile an- und abhaken kannst."]
        elif doc:
            h = [html.escape(x) for x in z.a["hinweise"]] if z.a else []
            if z.dopp:
                h.insert(0, ("Dieselbe Datei steht" if z.dopp[1] else "Derselbe Beleg steht vielleicht") +
                         f" schon weiter oben in der Liste: {html.escape(z.dopp[0].dateien[0].name)}.")
            if z.r.get("mehrere"):
                h.append(f"Auf {z.r['mehrere']} Seiten stehen eigene Beträge – sind das mehrere Belege? "
                         "<a href='teilen'>In einzelne Seiten aufteilen</a>")
            if not z.datum and z.aktion in ("neu_a", "neu_e"):
                h.append(f"Kein Datum erkannt. <a href='heute'>{self.d_dat.date().toString('dd.MM.yyyy')} nehmen</a> oder oben ändern.")
            if z.r["fehler"]:
                h.append(html.escape(z.r["fehler"]))
            if z.r.get("ki_fehler"):
                h.append("Ohne KI gelesen: " + html.escape(z.r["ki_fehler"]))
            if "datum" in z.r["unsicher"] or "nummer" in z.r["unsicher"]:
                h.append("Datum oder Nummer bitte prüfen.")
            if z.aktion in ("neu_a",) and z.zahlungsart == "Bank" and not z.a["treffer"]:
                h.append("Kommt die Zahlung noch mit dem Kontoauszug? Dann zuerst den Auszug importieren – der Beleg wird danach angehängt.")
        self.d_hin.setText("<br>".join(dict.fromkeys(x for x in h if x)))
        self.d_hin.setVisible(bool(h))

    def _kategorien(self, z):
        art = "E" if z.aktion == "neu_e" else "A"
        self.d_kat.clear()
        self.d_kat.addItem("— bitte wählen —", None)
        for c in self.db.categories(art):
            if c["name"] != "Nicht zugeordnet":
                self.d_kat.addItem(c["name"], c["id"])
        self.d_kat.setCurrentIndex(max(self.d_kat.findData(z.kategorie), 0))

    def _felder(self, z, doc):
        neu = doc and z.aktion in ("neu_a", "neu_e")
        self.form.setRowVisible(self.d_akt, doc)
        for w in (self.d_text, self.w_zeile, self.d_kat, self.d_mehr):
            self.form.setRowVisible(w, neu)
        gut = neu and z.aktion == "neu_e" and self.d_kat.currentText().startswith("Storno")
        self.form.setRowVisible(self.d_gut, gut)
        if gut:
            self._gut_liste(z)
        self.w_buch.setVisible(doc and z.aktion == "anhaengen")
        if doc and z.aktion == "anhaengen":
            self.buchungen()

    def _gut_liste(self, z):
        """Zu welchem Kauf gehört die Gutschrift? Passende zuerst."""
        self.d_gut.blockSignals(True)
        self.d_gut.clear()
        self.d_gut.addItem("— bitte wählen (sonst: Übrige Ausgaben) —", None)
        for bid in (z.a["gut"] if z.a else []) or E.gutschrift_kaeufe(self.db, z.r, z.datum)[0]:
            b = self.db.one("SELECT datum, beschreibung, betrag FROM bookings WHERE id=?", (bid,))
            if b:
                self.d_gut.addItem(f"{iso_to_de(b['datum'])} · {(b['beschreibung'] or '')[:40]} · {eur(b['betrag'])}", bid)
        self.d_gut.setCurrentIndex(max(self.d_gut.findData(z.gut), 0))
        self.d_gut.blockSignals(False)

    def _feld(self, name, wert):
        z = self.zeile()
        if self._voll or not z or z.kind != "doc" or z.stand == "liest" or getattr(z, name) == wert:
            return
        setattr(z, name, wert)
        z.hand.add(name)
        if name == "aktion":
            z.hand -= {"kategorie", "gut"}
            if wert != "anhaengen":
                z.hand.discard("buchung")
        if name in ("aktion", "betrag", "datum"):        # neu vergleichen: gibt es dazu schon eine Buchung?
            akt = z.aktion
            self.vorschlagen(z)
            z.aktion = akt                                # beim Tippen nicht umschalten, der Hinweis genügt
        if name == "aktion":
            self._voll = True
            if wert in ("neu_a", "neu_e"):
                self._kategorien(z)
                z.kategorie = self.d_kat.currentData()
            self._voll = False
            self._felder(z, True)
        elif name == "kategorie":
            self._felder(z, True)
        self._doppelte()
        z.haken = z.vollstaendig()
        self._hinweise(z)
        i = self.zeilen.index(z)
        self.tab.blockSignals(True)
        self._male(i)
        self.tab.blockSignals(False)
        self._stand()

    def buchungen(self, *_):
        z = self.zeile()
        if not z:
            return
        q = self.such.text().strip().lower()
        try:
            tag = date.fromisoformat(z.datum)
        except ValueError:
            tag = date.today()
        rows = []
        for b in self.db.bookings():
            if q:
                if q not in f"{b['beschreibung'] or ''} {b['notiz'] or ''} {iso_to_de(b['datum'])} {eur(b['betrag'])}".lower():
                    continue
            elif b["id"] != z.buchung and b["id"] not in (z.a["treffer"] if z.a else ()) and (
                    b["art"] != "A" or b["n_belege"] or (b["kat_name"] or "").startswith(("Privat", "Storno"))):
                continue
            try:
                abst = abs((date.fromisoformat(b["datum"][:10]) - tag).days)
            except (ValueError, TypeError):
                abst = 9999
            gleich = z.betrag is not None and abs(b["betrag"] - z.betrag) < 0.006
            rows.append(((b["id"] != z.buchung, not gleich, abst), b))
        rows.sort(key=lambda x: x[0])
        t = self.btab
        t.blockSignals(True)
        t.setRowCount(0)
        for _k, b in rows[:80]:
            r = t.rowCount()
            t.insertRow(r)
            for c, s in enumerate((iso_to_de(b["datum"]), (b["beschreibung"] or "") + (
                    f"  ({b['n_belege']} Beleg{'e' if b['n_belege'] > 1 else ''})" if b["n_belege"] else ""),
                    ("+" if b["art"] == "E" else "−") + eur(b["betrag"]))):
                it = QTableWidgetItem(s)
                it.setData(Qt.UserRole, b["id"])
                if c == 2:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                t.setItem(r, c, it)
            if b["id"] == z.buchung:
                t.selectRow(r)
        t.blockSignals(False)

    def _buchung(self):
        it = self.btab.currentItem()
        if it and self.btab.selectedItems():
            self._feld("buchung", it.data(Qt.UserRole))

    def menue(self, pos):
        zs = self.gewaehlte()
        if not zs:
            return
        m = QMenu(self)
        docs = [z for z in zs if z.kind == "doc"]
        if len(zs) == 1:
            from .dialogs import open_file
            m.addAction("Öffnen", lambda: open_file(zs[0].dateien[0]))
        if len(docs) > 1 and len(docs) == len(zs) and all(z.stand != "liest" for z in docs):
            m.addAction("Als Seiten eines Belegs zusammenfassen", lambda: self.zusammenfassen(docs))
        if len(zs) == 1 and len(zs[0].dateien) > 1:
            m.addAction("Seiten wieder trennen", lambda: self.trennen(zs[0]))
        if len(docs) == len(zs) == 1 and docs[0].stand != "liest" and len(docs[0].dateien) == 1 and E.pdf_seiten(docs[0].dateien[0]) > 1:
            m.addAction("In einzelne Seiten aufteilen", lambda: self.aufteilen(docs[0]))
        m.addAction("Aus der Liste nehmen", lambda: self.raus(zs))
        if any(z.handy for z in zs):
            m.addSeparator()
            m.addAction("Kein Beleg – aus dem Handy-Ordner wegräumen …", lambda: self.kein_beleg([z for z in zs if z.handy]))
        m.exec(self.tab.viewport().mapToGlobal(pos))

    def zusammenfassen(self, zs):
        erst = zs[0]
        for z in zs[1:]:
            erst.dateien += z.dateien
            erst.gs += z.gs
            z.nr += 1
            self.zeilen.remove(z)
        self._deuten(erst)                       # alle Seiten zusammen neu lesen: Die Summe steht oft auf der letzten Seite
        self.anzeigen()
        self.gewaehlt()

    def trennen(self, z):
        i = self.zeilen.index(z) + 1
        for f, g in zip(z.dateien[1:], z.gs[1:]):
            n = Zeile(f, "doc", z.handy)
            n.quelle, n.gs = z.quelle, [g]
            self.zeilen.insert(i, n)
            i += 1
        z.dateien, z.gs, z.hand = z.dateien[:1], z.gs[:1], set()
        for n in self.zeilen[self.zeilen.index(z):i]:
            self._deuten(n)
        self.anzeigen()
        self.gewaehlt()

    def aufteilen(self, z):
        """Mehrere Belege in einem PDF: jede Seite wird eine eigene Zeile."""
        f = z.dateien[0]
        try:
            seiten = E.pdf_teilen(f, Path(tempfile.mkdtemp(dir=self.tmp)))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Nicht aufgeteilt", f"Das PDF ließ sich nicht aufteilen: {e}")
            return
        i = self.zeilen.index(z)
        z.nr += 1
        self.zeilen.remove(z)
        self._zeigt = None
        self.teile[f] = set(map(str, seiten))
        for k, s in enumerate(seiten):
            n = Zeile(s, "doc", z.handy)
            n.quelle = f
            self.zeilen.insert(i + k, n)
            self.q1.put(n)
        self.tab.clearSelection()
        self.anzeigen()
        self.tab.selectRow(i)

    def raus(self, zs):
        self.zeilen = [z for z in self.zeilen if z not in zs]
        self._doppelte()
        self._zeigt = None
        self.tab.clearSelection()
        self.anzeigen()
        self.gewaehlt() if self.zeilen else self.start_seite()

    def kein_beleg(self, zs):
        n = sum(len(z.dateien) for z in zs)
        wohin = "in den Papierkorb" if self.main.config.get("handy_danach") == "papierkorb" else f"nach „{HB.ERLEDIGT}“"
        if QMessageBox.question(self, "Kein Beleg?", f"{n} Datei{'en' if n > 1 else ''} ohne Buchung {wohin} verschieben?") != QMessageBox.Yes:
            return
        self.view.release()
        for z in zs:
            for f in z.dateien:
                self._original_weg(z, f)
        self.raus(zs)

    def _original_weg(self, z, f):
        """Handy-Original wegräumen. Bei einem aufgeteilten PDF erst, wenn alle Seiten erledigt sind."""
        if z.quelle and str(f) in self.teile.get(z.quelle, ()):
            self.teile[z.quelle].discard(str(f))
            return bool(self.teile[z.quelle]) or HB.aufraeumen(self.main.config, z.quelle)
        return HB.aufraeumen(self.main.config, f)

    # ------------------------------------------------------------ Übernehmen
    def im_fenster(self):
        """Ein Beleg über das normale Buchungsfenster."""
        from .dialogs import BookingDialog
        z = self.zeile()
        if not z:
            return
        art = "E" if z.aktion == "neu_e" else "A"
        dlg = BookingDialog(self.db, art, parent=self, defaults=dict(
            datum=z.datum or None, betrag=z.betrag or 0, beschreibung=z.text, kategorie_id=z.kategorie, zahlungsart=z.zahlungsart,
            contact_id=z.a["contact_id"] if z.a else None, gutschrift_zu=z.gut if art == "E" else None))
        dlg.add_new_files([str(self.vorschau(f)) for f in z.dateien], erkennen=False)
        try:
            stand = self.main.backup.vor_import()
        except OSError:
            stand = None
        if not z.kategorie:                      # nicht still die erste Kategorie nehmen
            i = dlg.kategorie.findText("Nicht zugeordnet", Qt.MatchStartsWith)
            if i >= 0:
                dlg.kategorie.setCurrentIndex(i)
        ok = dlg.exec() and dlg.bid
        if stand:                                # auch dieser Weg gehört zu „Letzten Import rückgängig“
            (self.main.backup.import_fertig if ok else self.main.backup.verwerfen)(stand)
        if ok:
            self.geaendert = True
            self._wegraeumen(z, dlg.bid)
            self._vorh = None
            self.raus([z])

    def uebernehmen(self):
        zs = [z for z in self.zeilen if z.haken and z.bereit()]
        if not zs:
            return
        try:
            stand = self.main.backup.vor_import()
        except OSError as e:
            if QMessageBox.question(self, "Stand nicht gesichert", f"Der Stand vor dem Import ließ sich nicht sichern:\n{e}\n\nTrotzdem "
                                    "importieren? „Rückgängig“ gibt es dann nicht.") != QMessageBox.Yes:
                return
            stand = None
        vorher = self.main.backup.zaehler()
        self.info.hide()
        texte, erledigt, daten = [], [], [z for z in zs if z.kind != "doc"]
        for z in sorted(daten, key=lambda z: ("sevdesk", "excel", "bank").index(z.kind)):
            t = self._daten(z)
            if t:
                texte.append(t)
                erledigt.append(z)
        belege = [z for z in zs if z.kind == "doc" and z.aktion not in ("rechnung", "weg")]
        if erledigt and any(z.kind == "doc" for z in self.zeilen):          # nach neuen Umsätzen passen Belege vielleicht zu Buchungen
            self._vorh = None
            anders = 0
            for z in self.zeilen:
                if z.kind == "doc" and z.r and z.aktion != "rechnung":
                    alt = (z.aktion, z.buchung if z.aktion == "anhaengen" else None)
                    if z.aktion in ("neu_a", "neu_e"):        # auch wenn selbst bearbeitet: Vielleicht ist die Zahlung jetzt da
                        z.hand -= {"aktion"}
                    self.vorschlagen(z)
                    anders += (z.aktion, z.buchung if z.aktion == "anhaengen" else None) != alt
            if anders:
                belege = []
                texte.append(f"Bei {anders} Beleg{'en' if anders > 1 else ''} gibt es jetzt einen neuen Vorschlag – bitte kurz ansehen und noch "
                             "einmal „übernehmen“.")
        rech = [z for z in zs if z.kind == "doc" and z.aktion == "rechnung"]
        if rech and not (erledigt and not belege and any(z.kind == "doc" and z not in rech for z in zs)):
            from .dialogs import InvoiceImportDialog
            wege = {}
            for z in rech:
                try:
                    wege[z] = str(z.dateien[0] if len(z.dateien) == 1 else E.pdf_binden(z.dateien, Path(tempfile.mkdtemp(dir=self.tmp))))
                except Exception as e:  # noqa: BLE001
                    QMessageBox.warning(self, "Seiten nicht verbunden", f"{z.dateien[0].name}: {e}")
            dlg = InvoiceImportDialog(self.db, list(wege.values()), self,
                                      vor={p: (dict(z.r, datei=p), z.g) for z, p in wege.items()})
            if dlg.exec():
                da = {n for n in dlg.importierte}
                fertig = [z for z, p in wege.items() if p in da]
                erledigt += fertig
                for z in fertig:
                    if z.handy:
                        for f in z.dateien:
                            self._original_weg(z, f)
                if fertig:
                    texte.append(f"{len(fertig)} Rechnung{'en' if len(fertig) > 1 else ''} übernommen.")
        neu = dran = weg = 0
        fehl = []
        self.view.release()
        self._zeigt = None
        for z in [z for z in zs if z.kind == "doc" and z.aktion == "weg" and z not in erledigt]:
            nicht = [f.name for f in z.dateien if not self._original_weg(z, f)]
            if nicht:
                fehl.append(f"{', '.join(nicht)}: ließ sich nicht wegräumen")
            else:
                weg += 1
                erledigt.append(z)
        for z in belege:
            try:
                if z.aktion == "anhaengen":
                    if not self.db.one("SELECT 1 FROM bookings WHERE id=?", (z.buchung,)):
                        raise ValueError("die Buchung gibt es nicht mehr")
                    bid = z.buchung
                    dran += 1
                else:
                    art = "E" if z.aktion == "neu_e" else "A"
                    kat = self.db.one("SELECT id FROM categories WHERE id=? AND art=?", (z.kategorie, art))
                    r = z.r
                    gut = {"gutschrift_zu": z.gut} if art == "E" and z.gut and self.db.one(
                        "SELECT 1 FROM categories WHERE id=? AND name LIKE 'Storno%'", (z.kategorie,)) else {}
                    bid = self.db.save_booking(dict(
                        art=art, datum=z.datum, betrag=round(z.betrag, 2), beschreibung=z.text.strip(), zahlungsart=z.zahlungsart, privatanteil=0,
                        kategorie_id=kat["id"] if kat else self.db.unassigned_category(art), contact_id=z.a["contact_id"] if z.a else None,
                        notiz=" · ".join(x for x in (r["nummer"] and f"Rechnung {r['nummer']}",
                                                     r["waehrung"] != "EUR" and r["betrag"] and f"{r['betrag']:.2f} {r['waehrung']}".replace(".", ",")) if x),
                        **gut))
                    neu += 1
                for f in z.dateien:
                    self.db.add_attachment_file(bid, self.vorschau(f))
                self._wegraeumen(z, bid)
                erledigt.append(z)
            except (OSError, ValueError) as e:
                fehl.append(f"{z.dateien[0].name}: {e}")
        if neu:
            texte.append(f"{neu} Buchung{'en' if neu > 1 else ''} angelegt.")
        if dran:
            texte.append(f"{dran} Beleg{'e' if dran > 1 else ''} angehängt.")
        if weg:
            texte.append(f"{weg} Handy-Beleg{'e' if weg > 1 else ''} weggeräumt.")
        if stand and self.main.backup.zaehler() == vorher:
            self.main.backup.verwerfen(stand)                     # nichts passiert → kein „Rückgängig“ dafür
        elif stand:
            self.main.backup.import_fertig(stand)
        if fehl:
            QMessageBox.warning(self, "Nicht alles übernommen", "• " + "\n• ".join(fehl))
        self.zeilen = [z for z in self.zeilen if z not in erledigt]
        self._vorh = None
        if neu or dran:                          # was noch in der Liste steht, mit den neuen Buchungen vergleichen
            for z in self.zeilen:
                if z.kind == "doc" and z.r and z.stand == "bereit" and not z.hand:
                    an = z.haken
                    self.vorschlagen(z)
                    z.haken = z.haken and an
        self._doppelte()
        if erledigt:
            self.geaendert = True
            self.main.changed()
            from . import abgleich
            if any(z.kind == "bank" or z.aktion == "rechnung" for z in erledigt) and abgleich.open_proposals(self.db):
                from .dialogs import AbgleichDialog
                if AbgleichDialog(self.db, self).exec():
                    self.main.changed()
        if not self.zeilen and erledigt:
            self.main.statusBar().showMessage(" ".join(texte) + "  Rückgängig: Importieren → „Letzten Import rückgängig“", 12000)
            self.accept()
            return
        self.info.setText(" ".join(texte))
        self.info.setVisible(bool(texte))
        self.anzeigen()
        if self.zeilen and not self.zeile():
            self.tab.selectRow(0)
        self.gewaehlt()                          # die Zeilen sind nachgerückt: rechts muss dieselbe stehen wie links

    def _daten(self, z):
        from . import dialogs as D
        if z.kind == "bank":
            dlg = D.CsvImportDialog(self.db, self)
            dlg.load(str(z.dateien[0]))
            if dlg.exec() and (dlg.imported or dlg.verknuepft):
                self.db.apply_rules()
                return " ".join(x for x in (dlg.imported and f"{dlg.imported} Umsätze importiert.",
                                            dlg.verknuepft and f"{dlg.verknuepft} mit vorhandenen Buchungen verknüpft.") if x)
        elif z.kind == "excel":
            if D.ExcelImportDialog(self.db, str(z.dateien[0]), self).exec():
                return "Excel-Tabelle importiert."
        elif z.kind == "sevdesk":
            dlg = D.SevdeskImportDialog(self.db, self, str(z.dateien[0]))
            if dlg.exec():
                self.main.fill_years(select=getattr(dlg, "year", "aktuell"))
                return "sevdesk-Daten übernommen."
        return ""

    def _wegraeumen(self, z, bid):
        """Handy-Originale nur wegräumen, wenn sie nachweislich in Quittly angekommen sind."""
        if not z.handy:
            return
        da = set()
        for a in self.db.attachments(bid):
            p = self.db.data_dir / a["pfad"]
            if p.exists():
                da.add(E.pruefsumme(p))
        self.view.release()
        offen = [f.name for f in z.dateien if E.pruefsumme(self.vorschau(f)) in da and not self._original_weg(z, f)]
        if offen:
            QMessageBox.warning(self, "Nicht weggeräumt", "Der Beleg ist übernommen, aber das Original ließ sich nicht verschieben: "
                                f"{', '.join(offen)}\n\nIst die Datei noch in einem anderen Programm offen?")

    # ------------------------------------------------------------ Rückgängig
    def rueckgaengig(self):
        b = self.main.backup
        st = b.import_staende()
        if not st:
            return
        zeit, pfad = st[0]
        t = f"Quittly geht auf den Stand vor dem Import vom {zeit:%d.%m.%Y um %H:%M} zurück."
        if b.seither_geaendert(pfad):
            t += "\n\nAchtung: Seit diesem Import hast du noch etwas anderes eingegeben oder geändert. Das geht dabei auch verloren."
        if QMessageBox.question(self, "Letzten Import rückgängig machen?", t + "\n\nDer jetzige Stand wird vorher gesichert.") != QMessageBox.Yes:
            return
        self.view.release()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            b.import_zurueck(pfad)
        except (OSError, ValueError) as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Nicht rückgängig gemacht", str(e))
            return
        QApplication.restoreOverrideCursor()
        self._vorh = None
        self.main.fill_years(select="aktuell")
        self.main.changed()
        self.start_seite()
        QMessageBox.information(self, "Rückgängig gemacht", "Der Import ist zurückgenommen. Die Originaldateien liegen noch dort, wo sie waren"
                                " (Handy-Belege im Unterordner „Erledigt“).")

    def reject(self):
        n = sum(1 for z in self.zeilen if z.hand)
        if n:
            box = QMessageBox(QMessageBox.Question, "Importieren", f"Bei {n} Beleg{'en' if n > 1 else ''} hast du etwas geändert, aber noch "
                              "nicht übernommen.", parent=self)
            weg = box.addButton("Trotzdem schließen", QMessageBox.DestructiveRole)
            box.setDefaultButton(box.addButton("Zurück", QMessageBox.RejectRole))
            box.exec()
            if box.clickedButton() is not weg:
                return
        super().reject()

    def done(self, r):
        if self.zu:
            return
        self.zu = True
        self.uhr.stop()
        if self.main.import_mini is self:
            self.main.import_mini = None
            self.main.ki_leiste.weg("import")
        if any(z.stand == "ki" for z in self.zeilen):
            KI.stoppen()
        self.q1.put(None)
        self.q2.put(None)
        self.view.release()
        shutil.rmtree(self.tmp, ignore_errors=True)
        if hasattr(self.main, "handy"):
            self.main.handy.pruefen()
        super().done(r)
