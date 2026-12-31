"""Webseiten in Quittly zeigen – mit dem Browser, den das Betriebssystem schon mitbringt (Karte und Webmail).

Windows: Microsoft Edge WebView2 · Mac: WebKit (Safari) · sonst (Entwicklung): Qt WebEngine, falls installiert.
Quittly liefert deshalb keinen eigenen Browser mehr mit. Alle Ansichten haben dieselben Methoden und Signale:

  setUrl, url, back, forward, reload, kann_zurueck, kann_vor, js, rahmen, js_in
  urlChanged, titleChanged, iconChanged, loadFinished, windowCloseRequested, taste

„helfer“ (optional) beantwortet Rückfragen der Seite, siehe Klasse Helfer."""
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QInputDialog, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

WEBVIEW2_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"


class Helfer:
    """Was die Seite von Quittly wissen will. Das Webmail überschreibt das meiste davon."""

    def neues_fenster(self, klein, vorne=True):
        """Neue Ansicht für „in neuem Tab/Fenster öffnen“ oder None (dann passiert nichts)."""
        return None

    def datei_wahl(self, ansicht, nur_bild):
        """Datei, die statt des Auswahlfensters genommen wird, oder None."""
        return None

    def download_ziel(self, name):
        return None

    def download_fertig(self, pfad):
        pass

    def frage(self, ansicht, text):
        """confirm() der Seite."""
        return QMessageBox.question(ansicht.window(), "Meldung der Seite", text, QMessageBox.Ok | QMessageBox.Cancel) == QMessageBox.Ok

    def meldung(self, ansicht, text):
        QMessageBox.information(ansicht.window(), "Meldung der Seite", text)

    def eingabe(self, ansicht, text, vorgabe):
        t, ok = QInputDialog.getText(ansicht.window(), "Meldung der Seite", text, text=vorgabe or "")
        return t if ok else None


class Basis(QWidget):
    """Gemeinsame Signale. Eine Ansicht, die (noch) nichts zeigen kann, erklärt warum."""
    urlChanged = Signal(QUrl)
    titleChanged = Signal(str)
    iconChanged = Signal(QIcon)
    loadFinished = Signal(bool)
    windowCloseRequested = Signal()
    taste = Signal(str)                    # Strg+T/W/L/M in der Seite gedrückt
    DATEIWAHL = True                       # kann Quittly die Dateiauswahl der Seite selbst beantworten?

    def __init__(self, parent=None, helfer=None, rechtschreibung=True, hintergrund=None):
        super().__init__(parent)
        self.helfer = helfer or Helfer()
        self.rechtschreibung = rechtschreibung
        self.hintergrund = hintergrund
        self.setFocusPolicy(Qt.StrongFocus)

    def setUrl(self, url):
        pass

    def url(self):
        return QUrl()

    def back(self):
        pass

    def forward(self):
        pass

    def reload(self):
        pass

    def kann_zurueck(self):
        return False

    def kann_vor(self):
        return False

    def rahmen(self):
        """Hauptseite und alle Unterrahmen (für js_in)."""
        return [None]

    def js_in(self, rahmen, code, fertig=None):
        if fertig:
            fertig(None)

    def js(self, code, fertig=None):
        self.js_in(None, code, fertig)

    def _hinweis(self, text, knopf=None, url=None):
        lay = self.layout() or QVBoxLayout(self)
        lay.addStretch()
        lab = QLabel(text)
        lab.setWordWrap(True)
        lab.setAlignment(Qt.AlignCenter)
        lab.setObjectName("hint")
        lay.addWidget(lab)
        if knopf:
            from PySide6.QtGui import QDesktopServices
            b = QPushButton(knopf)
            b.clicked.connect(lambda *_: QDesktopServices.openUrl(QUrl(url)))
            lay.addWidget(b, 0, Qt.AlignCenter)
        lay.addStretch()


class Fehlt(Basis):
    """Kein Browser vorhanden: Der Rest von Quittly läuft trotzdem."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        if sys.platform == "win32":
            self._hinweis("Für Karte und Webmail braucht Quittly die Browser-Komponente von Microsoft (WebView2). Auf deinem PC fehlt "
                          "sie. Bitte einmal installieren und Quittly neu starten.", "Von Microsoft laden", WEBVIEW2_URL)
        else:
            self._hinweis("Karte und Webmail sind hier nicht verfügbar. Der Rest von Quittly läuft normal.")


def profil_ordner(name):
    p = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or Path.home()) / name
    p.mkdir(parents=True, exist_ok=True)
    return p


_klasse = None


def klasse():
    """Passende Ansicht für diesen Rechner (wird beim ersten Mal geladen, damit der Start schnell bleibt)."""
    global _klasse
    if _klasse is None:
        try:
            if sys.platform == "win32":
                from .web_windows import Ansicht
            elif sys.platform == "darwin":
                from .web_mac import Ansicht
            else:
                from .web_qt import Ansicht
            _klasse = Ansicht
        except Exception:  # noqa: BLE001 – ohne Browser bleibt der Rest benutzbar
            import traceback
            traceback.print_exc()
            _klasse = Fehlt
    return _klasse


def ansicht(parent=None, **k):
    return klasse()(parent, **k)


def vorhanden():
    return klasse() is not Fehlt


def anmeldungen_loeschen(fertig):
    """Cookies und Zwischenspeicher leeren, danach fertig() aufrufen."""
    k = klasse()
    if k is Fehlt:
        fertig()
    else:
        k.anmeldungen_loeschen(fertig)


def altes_profil_entfernen():
    """Das Profil des früher mitgelieferten Browsers (bis 1.0.8) belegt nur noch Platz."""
    import shutil
    if sys.platform in ("win32", "darwin"):
        alt = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or Path.home()) / "mailprofil"
        if alt.is_dir():
            shutil.rmtree(alt, ignore_errors=True)
