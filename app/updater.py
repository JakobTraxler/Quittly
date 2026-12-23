"""Updates über GitHub-Releases (JakobTraxler/Quittly): prüfen, herunterladen, installieren, überspringen."""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSettings, QThreadPool, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressDialog, QPushButton,
                               QTextBrowser, QVBoxLayout)

from .core import VERSION

REPO = "JakobTraxler/Quittly"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases"
UA = f"Quittly/{VERSION} (Update-Pruefung)"


def _st():
    return QSettings("Quittly", "Quittly")


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


def is_newer(remote, local=VERSION):
    return vtuple(remote) > vtuple(local)


def auto_enabled():
    return _st().value("update/auto", "1") != "0"


def set_auto(on):
    _st().setValue("update/auto", "1" if on else "0")


def skipped():
    return _st().value("update/skip", "") or ""


def set_skipped(tag):
    _st().setValue("update/skip", tag or "")


def last_check():
    return _st().value("update/last", "") or ""


def fetch_latest(timeout=12):
    """Neuestes Release von GitHub: dict(tag, version, notes, url, assets{name: url}, published)."""
    req = urllib.request.Request(API, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read().decode("utf-8"))
    _st().setValue("update/last", datetime.now().isoformat(timespec="minutes"))
    tag = d.get("tag_name", "")
    return dict(tag=tag, version=tag.lstrip("vV"), notes=d.get("body") or "", url=d.get("html_url") or RELEASES,
                published=(d.get("published_at") or "")[:10],
                assets={a["name"]: a["browser_download_url"] for a in d.get("assets", [])})


def mac_ist_apple():
    """Hat dieser Mac einen Apple-Chip? Auch dann True, wenn gerade die Intel-Version läuft (Rosetta)."""
    import platform
    if platform.machine().lower() in ("arm64", "aarch64"):
        return True
    for name in ("hw.optional.arm64", "sysctl.proc_translated"):
        try:
            r = subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, timeout=3)
            if r.stdout.strip() == "1":
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    return False


def asset_for_platform(info):
    """(Name, Adresse) der passenden Datei oder None. Nie eine Datei für einen anderen Chip."""
    names = info["assets"]
    if sys.platform == "win32":
        return next(((n, u) for n, u in names.items() if n.lower().endswith("setup.exe")), None)
    if sys.platform == "darwin":
        want = "applesilicon" if mac_ist_apple() else "intel"
        return next(((n, u) for n, u in names.items() if n.lower().endswith(".dmg") and want in n.lower()), None)
    return None


class _Sig(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Check(QRunnable):
    def __init__(self, sig):
        super().__init__()
        self.sig = sig

    def run(self):
        try:
            self.sig.done.emit(fetch_latest())
        except Exception as e:  # noqa: BLE001
            self.sig.failed.emit(str(e))


def check_async(on_done, on_failed=None):
    sig = _Sig()
    sig.done.connect(on_done)
    if on_failed:
        sig.failed.connect(on_failed)
    check_async._keep = sig
    QThreadPool.globalInstance().start(_Check(sig))


def friendly_error(msg):
    """Technische Fehler in verständlichen Text übersetzen."""
    low = str(msg).lower()
    if any(k in low for k in ("getaddrinfo", "name or service", "nodename", "temporary failure in name",
                              "no address", "errno 11001", "errno -2", "errno -3")):
        return ("Keine Internetverbindung zu GitHub.\n\nBitte prüfe, ob du online bist – manchmal blockiert auch "
                "eine Firewall, ein Virenscanner, ein VPN oder ein Firmennetz den Zugriff. Später einfach nochmal "
                "versuchen.")
    if any(k in low for k in ("timed out", "timeout")):
        return "GitHub hat nicht rechtzeitig geantwortet. Bitte später nochmal versuchen."
    if "ssl" in low or "certificate" in low:
        return ("Die sichere Verbindung zu GitHub hat nicht geklappt (Zertifikat). Das passiert oft mit Virenscannern "
                "oder Firmen-Proxys, die Verbindungen prüfen. Später nochmal versuchen.")
    if "403" in low or "rate limit" in low:
        return "GitHub hat zu viele Anfragen gezählt. In einer Stunde klappt es wieder."
    if "404" in low:
        return "Auf GitHub ist noch keine Version veröffentlicht."
    return "Konnte nicht nach Updates suchen. Bitte später nochmal versuchen."


# ---------------------------------------------------------------- Oberfläche
def check_on_start(main):
    """Beim Start (höchstens einmal am Tag): still prüfen, nur bei neuer Version melden."""
    if not auto_enabled():
        return
    if last_check()[:10] == datetime.now().date().isoformat():
        return

    def done(info):
        if is_newer(info["version"]) and info["tag"] != skipped() and (sys.platform != "darwin"
                                                                       or asset_for_platform(info)):
            try:
                UpdateDialog(main, info).exec()
            except RuntimeError:
                pass
    check_async(done)


def check_manual(parent, on_finished=None):
    """Einstellungen → „Jetzt nach Updates suchen“: immer Rückmeldung, übersprungene Versionen werden angezeigt."""
    QApplication.setOverrideCursor(Qt.WaitCursor)

    def done(info):
        QApplication.restoreOverrideCursor()
        if is_newer(info["version"]) and sys.platform == "darwin" and not asset_for_platform(info):
            QMessageBox.information(parent, "Update noch nicht fertig",
                                    f"Quittly {info['version']} gibt es schon, aber die Datei für deinen Mac "
                                    f"({'Apple-Chip' if mac_ist_apple() else 'Intel'}) wird noch gebaut. Quittly meldet sich, "
                                    f"sobald sie da ist.\n\nDu hast Version {VERSION}.")
        elif is_newer(info["version"]):
            UpdateDialog(parent, info).exec()
        else:
            QMessageBox.information(parent, "Quittly ist aktuell",
                                    f"Du hast die neueste Version ({VERSION}).")
        if on_finished:
            on_finished()

    def failed(msg):
        QApplication.restoreOverrideCursor()
        box = QMessageBox(QMessageBox.Information, "Update-Prüfung", friendly_error(msg), QMessageBox.Ok, parent)
        box.setDetailedText(str(msg))
        box.exec()
        if on_finished:
            on_finished()
    check_async(done, failed)


class UpdateDialog(QDialog):
    def __init__(self, parent, info):
        super().__init__(parent)
        self.info = info
        self.setWindowTitle("Update verfügbar")
        self.resize(600, 480)
        v = QVBoxLayout(self)
        t = QLabel(f"<h2>Quittly {info['version']} ist verfügbar</h2>"
                   f"Du hast Version {VERSION}." + (f" Veröffentlicht am {info['published']}." if info["published"]
                                                    else ""))
        t.setWordWrap(True)
        v.addWidget(t)
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(info["notes"] or "Keine Beschreibung.")
        v.addWidget(notes, 1)
        hint = QLabel("Deine Daten (Rechnungen, Belege, Sicherungen) bleiben beim Update unverändert.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        v.addWidget(hint)
        row = QHBoxLayout()
        skip = QPushButton("Diese Version überspringen")
        skip.clicked.connect(self.skip)
        later = QPushButton("Später")
        later.clicked.connect(self.reject)
        go = QPushButton("Jetzt aktualisieren")
        go.setObjectName("primary")
        go.clicked.connect(self.install)
        row.addWidget(skip)
        row.addStretch()
        row.addWidget(later)
        row.addWidget(go)
        v.addLayout(row)

    def skip(self):
        set_skipped(self.info["tag"])
        self.reject()

    def install(self):
        frozen = getattr(sys, "frozen", False)
        asset = asset_for_platform(self.info)
        if not frozen or not asset:
            QMessageBox.information(self, "Update", "Diese Quittly-Version läuft nicht als installiertes Programm "
                                    "(z. B. über start.bat). Die Download-Seite wird geöffnet.")
            QDesktopServices.openUrl(QUrl(self.info["url"]))
            self.accept()
            return
        name, url = asset
        target = Path(tempfile.gettempdir()) / name
        if not self._download(url, target):
            return
        if sys.platform == "win32":
            # Installer still ausführen; er schließt Quittly, installiert und startet es wieder
            subprocess.Popen([str(target), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                             close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
            QApplication.quit()
        else:
            subprocess.Popen(["open", str(target)])
            QMessageBox.information(self, "Update", "Das Update wurde geöffnet. Quittly wird jetzt beendet – "
                                    "bitte die neue App in den Ordner „Programme“ ziehen (ersetzen).")
            QApplication.quit()
        self.accept()

    def _download(self, url, target):
        prog = QProgressDialog("Update wird heruntergeladen …", "Abbrechen", 0, 100, self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r, open(target, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        prog.setValue(int(got * 100 / total))
                    QApplication.processEvents()
                    if prog.wasCanceled():
                        f.close()
                        os.remove(target)
                        return False
            prog.setValue(100)
            return True
        except Exception as e:  # noqa: BLE001
            prog.close()
            box = QMessageBox(QMessageBox.Warning, "Update", f"Download fehlgeschlagen.\n\n{friendly_error(e)}"
                              f"\n\nDu kannst das Update auch manuell laden: {RELEASES}", QMessageBox.Ok, self)
            box.setDetailedText(str(e))
            box.exec()
            return False
