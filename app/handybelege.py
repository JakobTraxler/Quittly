"""Handy-Belege: ein Ordner in einer beliebigen Cloud. Am Handy hineinscannen, am PC in Quittly zuordnen."""
import ctypes
import hashlib
import os
import re
import shutil
import stat
import sys
import time
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QFile, QFileSystemWatcher, QObject, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox

from .icons import icon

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
        self.main.handy_leser.pruefen()
        if n != self.n:
            alt, self.n = self.n, n
            self.geaendert.emit(n)
            if n > max(alt, 0):
                self.main.statusBar().showMessage(f"{n} neue{'r' if n == 1 else ''} Handy-Beleg{'' if n == 1 else 'e'} – "
                                                  "Übersicht → „Was ist noch zu tun?“", 12000)


def bereit(main, parent=None):
    """Ist ein Ordner eingestellt und erreichbar? Beim ersten Mal wird er hier eingerichtet."""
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
    return True


def oeffnen(main, parent=None):
    """Handy-Belege im Importfenster öffnen."""
    if not bereit(main, parent):
        return False
    from .importfenster import ImportDialog
    main.ki_leiste.weg("handy") if not main.handy_leser.faden else None
    if main.import_mini:
        main.import_mini.zeig_wieder(handy=True)
        return True
    ImportDialog(main, handy=True).exec()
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
