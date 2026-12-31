"""Browser-Ansicht mit Qt WebEngine: nur zum Entwickeln unter Linux, im fertigen Programm nicht enthalten."""
import re

import PySide6.QtQml, PySide6.QtQuick, PySide6.QtQuickWidgets  # noqa: F401,E401 – ohne sie stürzt Qt WebEngine beim Laden ab
from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout

from .webansicht import Basis, profil_ordner

_profil = None


def _prof(ansicht):
    global _profil
    if _profil is None:
        from PySide6.QtWidgets import QApplication
        base = profil_ordner("browser")
        _profil = p = QWebEngineProfile("Quittly", QApplication.instance())
        p.setPersistentStoragePath(str(base))
        p.setCachePath(str(base / "cache"))
        p.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
        p.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", p.httpUserAgent()))
        p.settings().setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, True)
        p.downloadRequested.connect(_download)
    return _profil


def _download(req):
    v = QWebEngineView.forPage(req.page()) if req.page() else None
    h = v.parent().helfer if v else None
    ziel = h.download_ziel(req.suggestedFileName()) if h else None
    if ziel is None:
        return
    req.setDownloadDirectory(str(ziel.parent))
    req.setDownloadFileName(ziel.name)
    req.isFinishedChanged.connect(lambda: req.isFinished() and h.download_fertig(ziel))
    req.accept()


class _Seite(QWebEnginePage):
    def __init__(self, profil, a):
        super().__init__(profil, a)
        self.a = a

    def chooseFiles(self, mode, alt, typen):
        f = self.a.helfer.datei_wahl(self.a, bool(typen) and all(t.startswith("image/") for t in typen))
        return [str(f)] if f else super().chooseFiles(mode, alt, typen)

    def javaScriptConfirm(self, origin, text):
        return self.a.helfer.frage(self.a, text)

    def javaScriptAlert(self, origin, text):
        self.a.helfer.meldung(self.a, text)

    def javaScriptPrompt(self, origin, text, vorgabe):
        t = self.a.helfer.eingabe(self.a, text, vorgabe)
        return t is not None, t or ""

    def createWindow(self, typ):
        T = QWebEnginePage.WebWindowType
        neu = self.a.helfer.neues_fenster(typ == T.WebDialog or typ == T.WebBrowserWindow, typ != T.WebBrowserBackgroundTab)
        return neu.view.page() if neu else None


class Ansicht(Basis):
    def __init__(self, parent=None, **k):
        super().__init__(parent, **k)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = v = QWebEngineView(self)
        v.setPage(_Seite(_prof(self), v))
        v.page().a = self
        lay.addWidget(v)
        self.setFocusProxy(v)
        for n in ("urlChanged", "titleChanged", "iconChanged", "loadFinished"):
            getattr(v, n).connect(getattr(self, n))
        v.page().windowCloseRequested.connect(self.windowCloseRequested)

    def setUrl(self, url):
        self.view.setUrl(QUrl(url))

    def url(self):
        return self.view.url()

    def back(self):
        self.view.back()

    def forward(self):
        self.view.forward()

    def reload(self):
        self.view.reload()

    def kann_zurueck(self):
        return self.view.history().canGoBack()

    def kann_vor(self):
        return self.view.history().canGoForward()

    def rahmen(self):
        out, i = [self.view.page().mainFrame()], 0
        while i < len(out) and len(out) < 40:
            out += list(out[i].children())
            i += 1
        return out

    def js_in(self, rahmen, code, fertig=None):
        (rahmen or self.view.page()).runJavaScript(code, 0, fertig or (lambda _e: None))

    @staticmethod
    def anmeldungen_loeschen(fertig):
        if _profil:
            _profil.cookieStore().deleteAllCookies()
            _profil.clearHttpCache()
        fertig()
