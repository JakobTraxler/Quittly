"""Handy-Belege: ein Ordner in einer beliebigen Cloud. Am Handy hineinscannen, am PC in Quittly zuordnen."""
import ctypes
import hashlib
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QFile, QFileSystemWatcher, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QSplitter,
                               QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from . import theme as T
from .core import eur, iso_to_de
from .icons import icon, search_icon

ENDUNGEN = {".pdf", ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
HEIC = {".heic", ".heif"}
ERLEDIGT = "Erledigt"
UNTERORDNER = "Quittly Belege"
VIELE = 10                       # ab so vielen vorhandenen Dateien nachfragen


# ---------------------------------------------------------------- Ordner
def cloud_ordner():
    """Gefundene Cloud-Ordner auf diesem Computer: [(Name, Pfad)]."""
    home, out = Path.home(), []

    def add(name, p):
        p = Path(p)
        try:
            if p.is_dir() and all(p != q for _n, q in out):
                out.append((name, p))
        except OSError:
            pass
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.environ.get(var):
            add("OneDrive", os.environ[var])
    for p in sorted(home.glob("OneDrive*")):
        add(p.name, p)
    add("iCloud Drive", home / "iCloudDrive")
    add("iCloud Drive", home / "Library" / "Mobile Documents" / "com~apple~CloudDocs")
    cs = home / "Library" / "CloudStorage"
    if cs.is_dir():
        for p in sorted(cs.iterdir()):
            sub = next((p / n for n in ("Meine Ablage", "My Drive") if (p / n).is_dir()), p)
            add(p.name.split("-")[0], sub)
    add("Dropbox", home / "Dropbox")
    add("Google Drive", home / "Google Drive")
    if sys.platform == "win32":
        for lw in "GHIJKL":
            for n in ("Meine Ablage", "My Drive"):
                add("Google Drive", f"{lw}:\\{n}")
    add("Nextcloud", home / "Nextcloud")
    return out


def ordner(config):
    p = config.get("handy_ordner") or ""
    return Path(p) if p else None


def pruefen(db, backup_dir, pfad):
    """Fehlertext, falls der Ordner ungeeignet ist, sonst ''."""
    p = Path(pfad).resolve()
    for name, q in (("Datenordner", db.data_dir), ("Backup-Ordner", backup_dir)):
        q = Path(q).resolve()
        if p == q or q in p.parents:
            return (f"Das ist der {name} von Quittly (oder liegt darin). Quittly würde dort seine eigenen Dateien als neue "
                    "Belege einlesen. Bitte einen eigenen, leeren Ordner nehmen.")
    return ""


def neue_belege(config):
    """Dateien, die auf Zuordnung warten (nur direkt im Ordner, fertig synchronisiert), älteste zuerst."""
    p = ordner(config)
    if not p:
        return []
    ignoriert = set(config.get("handy_ignoriert") or [])
    out = []
    try:
        for f in p.iterdir():
            if f.name.startswith((".", "~")) or f.suffix.lower() not in ENDUNGEN or f.name in ignoriert:
                continue
            st = f.stat()
            if stat.S_ISREG(st.st_mode) and st.st_size > 0 and not 0 <= time.time() - st.st_mtime < 3:
                out.append((st.st_mtime, f))
    except OSError:
        return []
    return [f for _t, f in sorted(out, key=lambda x: (x[0], x[1].name))]


def einstellen(parent, main, pfad=None):
    """Ordner wählen und prüfen. Liefert True, wenn ein Ordner eingestellt wurde."""
    cfg = main.config
    if pfad is None:
        start = ordner(cfg) or (cloud_ordner()[0][1] if cloud_ordner() else Path.home())
        pfad = QFileDialog.getExistingDirectory(parent, "Ordner für Handy-Belege wählen", str(start))
        if not pfad:
            return False
    pfad = Path(pfad)
    err = pruefen(main.db, main.backup.dir, pfad)
    if err:
        QMessageBox.warning(parent, "Ordner nicht geeignet", err)
        return False
    alt, alt_ign = cfg.get("handy_ordner"), cfg.get("handy_ignoriert") or []
    cfg.set("handy_ordner", str(pfad))
    if str(pfad) != alt:
        cfg.set("handy_ignoriert", [])
        da = neue_belege(cfg)
        if len(da) > VIELE:
            box = QMessageBox(QMessageBox.Question, "Schon Dateien im Ordner",
                              f"In diesem Ordner liegen schon {len(da)} PDFs und Bilder.", parent=parent)
            box.setInformativeText("Sollen sie alle als neue Belege erscheinen, oder nur, was ab jetzt dazukommt?")
            nur = box.addButton("Nur ab jetzt", QMessageBox.AcceptRole)
            alle = box.addButton("Alle zeigen", QMessageBox.ActionRole)
            ab = box.addButton("Abbrechen", QMessageBox.RejectRole)
            box.setDefaultButton(nur)
            box.exec()
            if box.clickedButton() is nur:
                cfg.set("handy_ignoriert", [f.name for f in da])
            elif box.clickedButton() is not alle:
                cfg.set("handy_ordner", alt or "")
                cfg.set("handy_ignoriert", alt_ign)
                return False
    if hasattr(main, "handy"):
        main.handy.neu_starten()
    return True


def vorschlag_menu(parent, main, fertig):
    """Menü mit gefundenen Cloud-Ordnern: ein Klick legt darin „Quittly Belege“ an."""
    m = QMenu(parent)
    for name, p in cloud_ordner():
        ziel = p / UNTERORDNER

        def go(_=False, ziel=ziel):
            if not ziel.exists():
                try:
                    ziel.mkdir(parents=True)
                except OSError as e:
                    QMessageBox.warning(parent, "Ordner nicht angelegt", str(e))
                    return
            if einstellen(parent, main, ziel):
                fertig()
        m.addAction(icon("ordner", "#0f766e", 16), f"{name}: Ordner „{UNTERORDNER}“" + ("" if ziel.exists() else " anlegen"), go)
    if m.actions():
        m.addSeparator()
    m.addAction("Anderen Ordner wählen …", lambda: einstellen(parent, main) and fertig())
    return m


# ---------------------------------------------------------------- Dateien
def aufnahmedatum(f):
    """Datum eines Belegs: aus dem Dateinamen, sonst das Änderungsdatum."""
    m = re.search(r"(20\d{2})[-_. ]?([01]\d)[-_. ]?([0-3]\d)", f.stem)
    if m:
        try:
            d = date(*map(int, m.groups()))
            if d <= date.today():
                return d
        except ValueError:
            pass
    try:
        return min(date.fromtimestamp(f.stat().st_mtime), date.today())
    except OSError:
        return date.today()


def _pruefsumme(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.digest()


def heic_zu_jpg(src, ziel):
    """iPhone-Foto in JPG umwandeln (richtig gedreht, normale Farben). True bei Erfolg."""
    from PySide6.QtGui import QColorSpace, QImageReader
    r = QImageReader(str(src))
    r.setAutoTransform(True)
    img = r.read()
    if not img.isNull():
        if img.colorSpace().isValid():
            img = img.convertedToColorSpace(QColorSpace(QColorSpace.SRgb))
        return img.save(str(ziel), "JPG", 92)
    try:
        import io
        import pi_heif
        from PIL import Image, ImageCms, ImageOps
        pi_heif.register_heif_opener()
        im = ImageOps.exif_transpose(Image.open(src))
        icc = im.info.get("icc_profile")
        im = im.convert("RGB")
        if icc:
            try:
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                               ImageCms.createProfile("sRGB"), outputMode="RGB")
            except ImageCms.PyCMSError:
                pass
        im.save(ziel, "JPEG", quality=92)
        return True
    except Exception:  # noqa: BLE001
        return False


def _lesbar(f):
    """Ist die Datei vollständig da? (Cloud-Dateien können noch unterwegs sein)"""
    try:
        with open(f, "rb") as fh:
            kopf = fh.read(1024)
            if f.suffix.lower() == ".pdf":
                fh.seek(0, 2)
                fh.seek(max(fh.tell() - 4096, 0))
                return b"%PDF" in kopf and b"%%EOF" in fh.read()
            return bool(kopf)
    except OSError:
        return False


def _verstecken(p):
    """Unterordner „Erledigt“ am Computer ausblenden (am Handy bleibt er sichtbar)."""
    try:
        if sys.platform == "win32":
            ctypes.windll.kernel32.SetFileAttributesW(str(p), 0x02 | 0x10)
        elif sys.platform == "darwin":
            os.chflags(p, stat.UF_HIDDEN)
    except Exception:  # noqa: BLE001
        pass


def aufraeumen(config, f):
    """Original wegräumen: in „Erledigt“ verschieben oder in den Papierkorb. True bei Erfolg."""
    f = Path(f)
    if (config.get("handy_danach") or "verschieben") == "papierkorb":
        r = QFile.moveToTrash(str(f))
        if (r[0] if isinstance(r, tuple) else r) and not f.exists():
            return True
    ziel = f.parent / ERLEDIGT
    try:
        neu = not ziel.exists()
        ziel.mkdir(exist_ok=True)
        if neu:
            _verstecken(ziel)
        t, i = ziel / f.name, 2
        while t.exists():
            t = ziel / f"{f.stem}_{i}{f.suffix}"
            i += 1
        shutil.move(str(f), str(t))
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- Beobachter
class Waechter(QObject):
    """Beobachtet den Ordner und meldet, wenn sich die Zahl der neuen Belege ändert."""
    geaendert = Signal(int)

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.n = -1
        self.fs = QFileSystemWatcher(self)
        self.fs.directoryChanged.connect(lambda *_: self.kurz.start())
        self.kurz = QTimer(self)             # nach einer Änderung kurz warten, bis die Datei fertig ist
        self.kurz.setSingleShot(True)
        self.kurz.setInterval(4000)
        self.kurz.timeout.connect(self.pruefen)
        self.lang = QTimer(self)             # manche Cloud-Programme melden Änderungen nicht
        self.lang.setInterval(60_000)
        self.lang.timeout.connect(self.pruefen)
        self.neu_starten()

    def neu_starten(self):
        if self.fs.directories():
            self.fs.removePaths(self.fs.directories())
        p = ordner(self.main.config)
        if p and p.is_dir():
            self.fs.addPath(str(p))
        self.lang.start() if p else self.lang.stop()
        self.pruefen()

    def pruefen(self):
        n = len(neue_belege(self.main.config))
        if n != self.n:
            alt, self.n = self.n, n
            self.geaendert.emit(n)
            if n > max(alt, 0):
                self.main.statusBar().showMessage(f"{n} neue{'r' if n == 1 else ''} Handy-Beleg{'' if n == 1 else 'e'} – "
                                                  "Übersicht → „Was ist noch zu tun?“", 12000)


# ---------------------------------------------------------------- Fenster
class HandyDialog(QDialog):
    def __init__(self, main, parent=None):
        super().__init__(parent or main)
        from .dialogs import DialogHeader
        from .preview import FilePreview
        self.main, self.db = main, main.db
        self.changed_any = False
        self.tmp = Path(tempfile.mkdtemp(prefix="quittly_belege_"))
        self._fertig = {}                    # Original → Datei zum Übernehmen (HEIC → JPG)
        self.setWindowTitle("Handy-Belege")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.resize(1240, 760)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        self.head = DialogHeader("clip", "#0f766e", "Handy-Belege", "")
        lay.addWidget(self.head)
        sp = QSplitter(Qt.Horizontal)
        # links: Dateien
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setIconSize(QSize(18, 18))
        self.list.itemSelectionChanged.connect(self.selected)
        ll.addWidget(self.list, 1)
        h = QLabel("Mehrere Seiten? Mit Strg (Mac: ⌘) auswählen und gemeinsam zuordnen.")
        h.setObjectName("hint")
        h.setWordWrap(True)
        ll.addWidget(h)
        sp.addWidget(left)
        # Mitte: Vorschau
        self.view = FilePreview("handybelege", self, "Beleg links anklicken")
        sp.addWidget(self.view)
        # rechts: zuordnen
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        rl.setSpacing(8)
        nr = QHBoxLayout()
        self.b_neu = QPushButton("+ Neue Ausgabe")
        self.b_neu.setObjectName("primary")
        self.b_neu.clicked.connect(lambda: self.new_booking("A"))
        self.b_ein = QPushButton("+ Neue Einnahme")
        self.b_ein.clicked.connect(lambda: self.new_booking("E"))
        nr.addWidget(self.b_neu)
        nr.addWidget(self.b_ein)
        nr.addStretch()
        rl.addLayout(nr)
        rl.addWidget(QLabel("<b>Oder an eine Buchung hängen</b>"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Alle Buchungen durchsuchen …")
        search_icon(self.search)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill_bookings)
        rl.addWidget(self.search)
        self.cap = QLabel()
        self.cap.setObjectName("hint")
        self.cap.setWordWrap(True)
        rl.addWidget(self.cap)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Datum", "Beschreibung", "Betrag"])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 92)
        self.table.setColumnWidth(2, 100)
        self.table.itemSelectionChanged.connect(self.buttons)
        self.table.doubleClicked.connect(lambda *_: self.attach())
        rl.addWidget(self.table, 1)
        self.b_an = QPushButton("An diese Buchung hängen")
        self.b_an.setIcon(icon("clip", T.accent(), 16))
        self.b_an.clicked.connect(self.attach)
        rl.addWidget(self.b_an)
        sp.addWidget(right)
        sp.setSizes([230, 560, 430])
        lay.addWidget(sp, 1)
        foot = QFrame()
        foot.setObjectName("dlgFoot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(0, 12, 0, 0)
        self.b_kein = QPushButton("Kein Beleg (wegräumen)")
        self.b_kein.clicked.connect(self.not_a_receipt)
        self.b_ord = QToolButton()
        self.b_ord.setText("Ordner öffnen")
        self.b_ord.clicked.connect(self.open_folder)
        cl = QPushButton("Schließen")
        cl.clicked.connect(self.accept)
        fl.addWidget(self.b_kein)
        fl.addWidget(self.b_ord)
        fl.addStretch()
        fl.addWidget(cl)
        lay.addWidget(foot)
        self.fill()

    # -- Listen
    def fill(self, zeile=0):
        self.list.blockSignals(True)
        self.list.clear()
        for f in neue_belege(self.main.config):
            it = QListWidgetItem(icon("rechnung" if f.suffix.lower() == ".pdf" else "bild", "#0f766e", 18),
                                 f"{f.name}\n{aufnahmedatum(f):%d.%m.%Y}")
            it.setData(Qt.UserRole, str(f))
            it.setToolTip(str(f))
            self.list.addItem(it)
        self.list.blockSignals(False)
        n = self.list.count()
        self.head.sub.setText(f"{n} Beleg{'' if n == 1 else 'e'} warte{'t' if n == 1 else 'n'} auf Zuordnung" if n else
                              "Alles zugeordnet – neue Fotos und Scans erscheinen hier von selbst")
        if n:
            self.list.setCurrentRow(min(zeile, n - 1))
        else:
            self.view.clear("Keine neuen Belege.\n\nScanne am Handy in den eingestellten Ordner,\n"
                            "dann tauchen sie hier auf.")
        self.selected()

    def files(self):
        its = sorted(self.list.selectedItems(), key=self.list.row)
        return [Path(i.data(Qt.UserRole)) for i in its]

    def selected(self):
        fs = self.files()
        if fs:
            f = self.prepared(fs[0], still=True)
            self.view.show_file(f or fs[0])
        self.fill_bookings()

    def fill_bookings(self, *_):
        fs, q = self.files(), self.search.text().strip().lower()
        tag = aufnahmedatum(fs[0]) if fs else date.today()
        rows = []
        for b in self.db.bookings():
            name = (b["kat_name"] or "")
            if q:
                if q not in f"{b['beschreibung'] or ''} {b['notiz'] or ''} {iso_to_de(b['datum'])} {eur(b['betrag'])}".lower():
                    continue
            elif b["art"] != "A" or b["n_belege"] or name.startswith(("Privat", "Storno")):
                continue
            try:
                abst = abs((date.fromisoformat(b["datum"][:10]) - tag).days)
            except (ValueError, TypeError):
                abst = 9999
            rows.append((abst, b))
        rows.sort(key=lambda x: x[0])
        self.cap.setText("Suchergebnis" if q else f"Ausgaben ohne Beleg, am nächsten zum {tag:%d.%m.%Y} zuerst:")
        t = self.table
        t.setRowCount(0)
        for _a, b in rows[:80]:
            r = t.rowCount()
            t.insertRow(r)
            a = QTableWidgetItem(iso_to_de(b["datum"]))
            a.setData(Qt.UserRole, b["id"])
            c = QTableWidgetItem(("+" if b["art"] == "E" else "−") + eur(b["betrag"]))
            c.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            m = QTableWidgetItem((b["beschreibung"] or "") + (f"  ({b['n_belege']} Beleg{'e' if b['n_belege'] > 1 else ''})"
                                                              if b["n_belege"] else ""))
            for i, it in enumerate((a, m, c)):
                t.setItem(r, i, it)
        self.buttons()

    def buttons(self):
        on = bool(self.files())
        for b in (self.b_neu, self.b_ein, self.b_kein):
            b.setEnabled(on)
        self.b_an.setEnabled(on and self.table.currentRow() >= 0 and bool(self.table.selectedItems()))

    # -- Übernehmen
    def prepared(self, f, still=False):
        """Datei zum Übernehmen: iPhone-Fotos als JPG, sonst das Original. None = noch nicht fertig geladen."""
        if not _lesbar(f):
            if not still:
                QMessageBox.information(self, "Noch nicht fertig", f"„{f.name}“ wird gerade noch aus der Cloud geladen (oder "
                                        "ist beschädigt). Bitte in einer Minute noch einmal versuchen.")
            return None
        if f.suffix.lower() not in HEIC:
            return f
        if f not in self._fertig:
            ziel = self.tmp / f"{f.stem}.jpg"
            self._fertig[f] = ziel if heic_zu_jpg(f, ziel) else f
        return self._fertig[f]

    def _pairs(self):
        out = []
        for f in self.files():
            p = self.prepared(f)
            if p is None:
                return []
            out.append((f, p))
        return out

    def _finish(self, bid, pairs):
        """Nur wegräumen, was nachweislich unverändert in Quittly angekommen ist."""
        da = []
        for a in self.db.attachments(bid):
            p = self.db.data_dir / a["pfad"]
            if p.exists():
                da.append(_pruefsumme(p))
        self.view.release()
        zeile = min((self.list.row(i) for i in self.list.selectedItems()), default=0)
        offen = [f.name for f, p in pairs if _pruefsumme(p) in da and not aufraeumen(self.main.config, f)]
        if offen:
            QMessageBox.warning(self, "Nicht weggeräumt", "Der Beleg ist übernommen, aber das Original ließ sich nicht "
                                f"verschieben: {', '.join(offen)}\n\nIst die Datei noch in einem anderen Programm offen?")
        self.changed_any = True
        self.fill(zeile)

    def new_booking(self, art):
        from .dialogs import BookingDialog
        pairs = self._pairs()
        if not pairs:
            return
        dlg = BookingDialog(self.db, art, parent=self, defaults=dict(datum=aufnahmedatum(pairs[0][0]).isoformat(),
                                                                     zahlungsart="Bar"))
        dlg.add_new_files([str(p) for _f, p in pairs])
        if dlg.exec() and dlg.bid:
            self._finish(dlg.bid, pairs)

    def attach(self):
        r = self.table.currentRow()
        if r < 0 or not self.files():
            return
        pairs = self._pairs()
        if not pairs:
            return
        bid = self.table.item(r, 0).data(Qt.UserRole)
        try:
            for _f, p in pairs:
                self.db.add_attachment_file(bid, p)
        except OSError as e:
            QMessageBox.warning(self, "Beleg nicht übernommen", f"{e}\n\nDas Original bleibt im Ordner.")
        self._finish(bid, pairs)

    def not_a_receipt(self):
        fs = self.files()
        wohin = "in den Papierkorb" if self.main.config.get("handy_danach") == "papierkorb" else f"nach „{ERLEDIGT}“"
        if not fs or QMessageBox.question(self, "Kein Beleg?", f"{len(fs)} Datei{'en' if len(fs) > 1 else ''} ohne Buchung "
                                          f"{wohin} verschieben?") != QMessageBox.Yes:
            return
        self.view.release()
        zeile = min((self.list.row(i) for i in self.list.selectedItems()), default=0)
        for f in fs:
            aufraeumen(self.main.config, f)
        self.changed_any = True
        self.fill(zeile)

    def open_folder(self):
        from .dialogs import open_file
        p = ordner(self.main.config)
        if p and p.is_dir():
            open_file(p)

    def done(self, r):
        self.view.release()
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().done(r)


def oeffnen(main, parent=None):
    """Handy-Belege öffnen – beim ersten Mal zuerst den Ordner einstellen."""
    p = ordner(main.config)
    parent = parent or main
    if p and not p.is_dir():
        QMessageBox.information(parent, "Ordner nicht gefunden", f"Der eingestellte Ordner ist gerade nicht erreichbar:\n{p}\n\n"
                                "Läuft das Cloud-Programm? Ändern kannst du ihn unter Einstellungen → Buchhaltung & Texte.")
        return False
    if not p:
        box = QMessageBox(QMessageBox.Information, "Handy-Belege einrichten", "Belege am Handy scannen, am Computer zuordnen.",
                          parent=parent)
        box.setInformativeText("Wähle einmal einen Ordner, der in deiner Cloud liegt (OneDrive, iCloud, Google Drive, Dropbox …). "
                               "Am Handy scannst du mit der App dieser Cloud in denselben Ordner – als PDF oder Foto. Quittly "
                               "meldet sich dann von selbst.\n\nNimm am besten einen eigenen, leeren Ordner.")
        ok = box.addButton("Ordner wählen …", QMessageBox.AcceptRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not ok:
            return False
        from PySide6.QtGui import QCursor
        fertig = []
        if cloud_ordner():
            vorschlag_menu(parent, main, lambda: fertig.append(1)).exec(QCursor.pos())
        elif einstellen(parent, main):
            fertig.append(1)
        if not fertig:
            return False
    dlg = HandyDialog(main, parent)
    dlg.exec()
    if hasattr(main, "handy"):
        main.handy.pruefen()
    main.changed()
    return True


def selbsttest(ausgabe):
    """Für den automatischen Bau: klappt HEIC → JPG im fertigen Programm? Schreibt das Ergebnis in eine Datei."""
    try:
        import pi_heif
        from PIL import Image
        probe = (
            "AAAAHGZ0eXBoZWljAAAAAG1pZjFoZWljbWlhZgAAAX1tZXRhAAAAAAAAACFoZGxyAAAAAAAAAABwaWN0AAAAAAAAAAAAAAAAAAAA"
            "ACJpbG9jAAAAAERAAAEAAQAAAAABoQABAAAAAAAAABoAAAAjaWluZgAAAAAAAQAAABVpbmZlAgAAAAABAABodmMxAAAAAA5waXRt"
            "AAAAAAABAAAA/WlwcnAAAADdaXBjbwAAAHZodmNDAQNwAAAAkAAAAAAAHvAA/P34+AAADwNgAAEAGEABDAH//wNwAAADAJAAAAMA"
            "AAMAHroCQGEAAQAqQgEBA3AAAAMAkAAAAwAAAwAeoCCBBZbq5Ka5uAhoMCAAAAMDIAAAAwAhYgABAAZEAcFzwIkAAAATY29scm5j"
            "bHgAAQANAAaAAAAAFGlzcGUAAAAAAAAAQAAAAEAAAAAoY2xhcAAAAEAAAAABAAAAMAAAAAEAAAAAAAAAAv////AAAAACAAAAEHBp"
            "eGkAAAAAAwgICAAAABhpcG1hAAAAAAAAAAEAAQWBAgMFhAAAACJtZGF0AAAAFigBrxmA70mlv//f4x/19q/4prWmPm4="
        )
        import base64
        import io
        pi_heif.register_heif_opener()
        bild = Image.open(io.BytesIO(base64.b64decode(probe))).convert("RGB")
        assert bild.size == (64, 48) and bild.getpixel((9, 9))[0] > 150
        text = f"HEIC ok, pi_heif {pi_heif.__version__}, libheif {pi_heif.libheif_version()}"
    except Exception as e:  # noqa: BLE001
        text = f"pi_heif fehlt: {e!r}"
    Path(ausgabe).write_text(f"{datetime.now():%H:%M:%S} {text}\n", encoding="utf-8")
