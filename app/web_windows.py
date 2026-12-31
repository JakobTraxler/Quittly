"""Browser-Ansicht unter Windows: Microsoft Edge WebView2 (bei Windows 10/11 dabei, wird von Microsoft aktuell gehalten)."""
import ctypes
import json
import weakref
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

import winrt.windows.foundation  # noqa: F401 – müssen geladen sein, damit WebView2 seine Werte übergeben kann
import winrt.windows.foundation.collections  # noqa: F401
import winrt.windows.storage.streams as streams
import winrt.windows.ui  # noqa: F401
import webview2.microsoft.web.webview2.core as wv

from .webansicht import Basis, profil_ordner

if not wv.CoreWebView2Environment.get_available_browser_version_string():
    raise RuntimeError("WebView2 fehlt")

_user32 = ctypes.windll.user32
_user32.GetFocus.restype = ctypes.c_void_p
_user32.SetFocus.argtypes = [ctypes.c_void_p]
_user32.GetKeyState.restype = ctypes.c_short


class _Post(QObject):
    """Rückmeldungen von Windows immer im Hauptthread bearbeiten."""
    da = Signal(object)

    def __init__(self):
        super().__init__(QCoreApplication.instance())
        self.da.connect(lambda fn: fn(), Qt.QueuedConnection)


_post = None


def _haupt(fn):
    if QThread.currentThread() is QCoreApplication.instance().thread():
        fn()
    else:
        _post.da.emit(fn)


_offen = []


def _dann(op, fertig):
    """Auf eine WinRT-Aufgabe warten: fertig(Ergebnis, Fehler)."""
    _offen.append(op)

    def zu(o, _status):
        def weiter():
            if op in _offen:
                _offen.remove(op)
            try:
                erg, fehler = o.get_results(), None
            except Exception as e:  # noqa: BLE001
                erg, fehler = None, e
            fertig(erg, fehler)
        _haupt(weiter)
    op.completed = zu


class _Umgebung:
    """Ein gemeinsames Browser-Profil für Webmail und Karte (angemeldet bleiben, ein Prozess)."""
    env, fehler, wartet = None, None, None

    @classmethod
    def holen(cls, fertig):
        global _post
        if cls.env or cls.fehler:
            fertig(cls.env, cls.fehler)
            return
        if cls.wartet is not None:
            cls.wartet.append(fertig)
            return
        if _post is None:
            _post = _Post()
        cls.wartet = [fertig]
        o = wv.CoreWebView2EnvironmentOptions()
        o.language = "de"

        def da(env, fehler):
            cls.env, cls.fehler = env, fehler
            liste, cls.wartet = cls.wartet, None
            for f in liste:
                f(env, fehler)
        _dann(wv.CoreWebView2Environment.create_with_options_async("", str(profil_ordner("browser")), o), da)


class _Fokus(QObject):
    """Klick in Quittly holt die Tastatur aus der Webseite zurück (Windows gibt sie sonst nicht her)."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.MouseButtonPress and isinstance(obj, QWidget) and not isinstance(obj, Ansicht):
            top = obj.window()
            if top.testAttribute(Qt.WA_WState_Created) and top.windowType() != Qt.Popup:
                h = int(top.winId())
                f = _user32.GetFocus()
                if f != h:
                    # GetFocus sieht nur Fenster des eigenen Prozesses; in der Webseite liegt die Tastatur bei Edge
                    _user32.SetFocus(h)
        return False


_fokus = None
_alle = weakref.WeakSet()


def _ende():
    for a in list(_alle):
        a.schliessen()


class Ansicht(Basis):
    DATEIWAHL = False

    def __init__(self, parent=None, **k):
        global _fokus
        super().__init__(parent, **k)
        self.setAttribute(Qt.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WA_NativeWindow)
        self.ctl = self.core = None
        self._ziel, self._warte, self._rahmen, self._zu, self._baut = None, [], [], False, False
        self._ops = []
        _alle.add(self)
        if _fokus is None:
            _fokus = _Fokus(QApplication.instance())
            QApplication.instance().installEventFilter(_fokus)
            QApplication.instance().aboutToQuit.connect(_ende)
        self._halter = halter = {}
        self.destroyed.connect(lambda *_: halter.get("ctl") and _still(halter.pop("ctl").close))
        self._bauen()

    # ------------------------------------------------------------ Aufbau
    def _bauen(self):
        self._baut = True
        ich = weakref.ref(self)

        def umgebung(env, fehler):
            s = ich()
            if s is None or s._zu or not _lebt(s):
                return
            if fehler:
                s._baut = False
                s._hinweis(f"Der Browser von Windows lässt sich nicht starten: {fehler}")
                return
            ref = wv.CoreWebView2ControllerWindowReference.create_from_window_handle(int(s.winId()))
            _dann(env.create_core_webview2_controller_async(ref), steuerung)

        def steuerung(ctl, fehler):
            s = ich()
            if s is None or s._zu or not _lebt(s):
                if ctl:
                    _still(ctl.close)
                return
            s._baut = False
            if fehler:
                s._hinweis(f"Der Browser von Windows lässt sich nicht starten: {fehler}")
                return
            s._fertig(ctl)
        _Umgebung.holen(umgebung)

    def _fertig(self, ctl):
        self.ctl, self.core = ctl, ctl.core_webview2
        self._halter["ctl"] = ctl
        core, st = self.core, self.core.settings
        st.are_default_script_dialogs_enabled = False         # Meldungen der Seite zeigt Quittly
        st.is_status_bar_enabled = False
        st.are_dev_tools_enabled = False
        if self.hintergrund:
            c = QColor(self.hintergrund)
            ctl.default_background_color = (255, c.red(), c.green(), c.blue())
        ich = weakref.ref(self)

        def bei(fn):
            """Ereignis weiterreichen, solange es die Ansicht noch gibt."""
            def f(sender, args):
                s = ich()
                if s is not None and not s._zu and _lebt(s):
                    fn(s, sender, args)
            return f
        core.add_source_changed(bei(lambda s, c, a: s.urlChanged.emit(s.url())))
        core.add_history_changed(bei(lambda s, c, a: s.urlChanged.emit(s.url())))
        core.add_document_title_changed(bei(lambda s, c, a: s.titleChanged.emit(c.document_title)))
        core.add_navigation_completed(bei(lambda s, c, a: s.loadFinished.emit(bool(a.is_success))))
        core.add_window_close_requested(bei(lambda s, c, a: s.windowCloseRequested.emit()))
        core.add_new_window_requested(bei(Ansicht._neues_fenster))
        core.add_download_starting(bei(Ansicht._download))
        core.add_script_dialog_opening(bei(Ansicht._dialog))
        core.add_frame_created(bei(lambda s, c, a: s._rahmen_neu(a.frame)))
        core.add_process_failed(bei(Ansicht._prozess_weg))
        try:
            core.add_favicon_changed(bei(Ansicht._symbol))
        except Exception:  # noqa: BLE001 – ältere WebView2-Version: Reiter ohne Symbol
            pass
        ctl.add_accelerator_key_pressed(bei(Ansicht._kuerzel))
        ctl.add_got_focus(bei(lambda s, c, a: s._fokus_da()))
        self._lage()
        ctl.is_visible = self.isVisible()

        def los():
            for fn in self._warte:
                fn()
            self._warte = []
            if self._ziel:
                core.navigate(self._ziel)
        if self.rechtschreibung:
            los()
        else:
            js = "document.addEventListener('DOMContentLoaded',()=>{document.documentElement.spellcheck=false})"
            _dann(core.add_script_to_execute_on_document_created_async(js), lambda *_: los() if _lebt(self) else None)

    def _prozess_weg(self, _c, a):
        K = wv.CoreWebView2ProcessFailedKind
        if a.process_failed_kind == K.BROWSER_PROCESS_EXITED:
            _Umgebung.env = None
            QTimer.singleShot(0, self, self._abgestuerzt)
        elif a.process_failed_kind == K.RENDER_PROCESS_EXITED:
            QTimer.singleShot(0, self, self.reload)

    def _abgestuerzt(self):
        """Browser-Prozess weg (z. B. Edge-Update): Ansicht neu aufbauen und Seite wieder laden."""
        if self._zu or self._baut or self.core is None:
            return
        u = self.url().toString()
        c, self.ctl, self.core, self._rahmen = self.ctl, None, None, []
        self._halter.pop("ctl", None)
        _still(c.close)
        self._ziel = u or self._ziel
        self._bauen()

    def schliessen(self):
        self._zu = True
        c, self.ctl, self.core, self._rahmen = self.ctl, None, None, []
        self._halter.pop("ctl", None)
        if c is not None:
            _still(c.close)

    # ------------------------------------------------------------ Größe, Sichtbarkeit, Tastatur
    def _lage(self):
        if self.ctl is not None:
            r = self.devicePixelRatioF()
            _still(lambda: setattr(self.ctl, "bounds", (0.0, 0.0, float(round(self.width() * r)), float(round(self.height() * r)))))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._lage()

    def showEvent(self, e):
        super().showEvent(e)
        if self.ctl is not None:
            self._lage()
            _still(lambda: setattr(self.ctl, "is_visible", True))

    def hideEvent(self, e):
        super().hideEvent(e)
        if self.ctl is not None:
            _still(lambda: setattr(self.ctl, "is_visible", False))

    def event(self, e):
        if e.type() == QEvent.WinIdChange and getattr(self, "ctl", None) is not None and self.internalWinId():
            h = int(self.internalWinId())               # Leiste abgedockt: Fenster ist neu, Seite zieht mit um

            def um():
                try:
                    self.ctl.parent_window = wv.CoreWebView2ControllerWindowReference.create_from_window_handle(h)
                    self._lage()
                except Exception:  # noqa: BLE001
                    self._abgestuerzt()
            um()
        elif e.type() == QEvent.DevicePixelRatioChange:
            QTimer.singleShot(0, self, self._lage)
        return super().event(e)

    def _fokus_da(self):
        if not self.hasFocus():
            self._vom_browser = True
            self.setFocus(Qt.MouseFocusReason)
            self._vom_browser = False

    def focusInEvent(self, e):
        super().focusInEvent(e)
        if self.ctl is not None and not getattr(self, "_vom_browser", False):
            _still(lambda: self.ctl.move_focus(wv.CoreWebView2MoveFocusReason.PROGRAMMATIC))

    def _kuerzel(self, _c, a):
        if a.key_event_kind not in (wv.CoreWebView2KeyEventKind.KEY_DOWN, wv.CoreWebView2KeyEventKind.SYSTEM_KEY_DOWN):
            return
        strg, alt, gross = (_user32.GetKeyState(x) < 0 for x in (0x11, 0x12, 0x10))
        t = chr(a.virtual_key) if a.virtual_key < 128 else ""
        if strg and not alt and not gross and t in "TWLM" and t:
            a.handled = True
            QTimer.singleShot(0, self, lambda: self.taste.emit(t))

    # ------------------------------------------------------------ Seite
    def _wenn_da(self, fn):
        if self.core is not None:
            fn()
        elif not self._zu:
            self._warte.append(fn)

    def setUrl(self, url):
        self._ziel = QUrl(url).toString(QUrl.FullyEncoded)
        if self.core is not None:
            _still(lambda: self.core.navigate(self._ziel))

    def url(self):
        if self.core is not None:
            try:
                return QUrl(self.core.source)
            except Exception:  # noqa: BLE001
                pass
        return QUrl(self._ziel or "")

    def back(self):
        self.core and _still(self.core.go_back)

    def forward(self):
        self.core and _still(self.core.go_forward)

    def reload(self):
        self.core and _still(self.core.reload)

    def kann_zurueck(self):
        return bool(self.core and self.core.can_go_back)

    def kann_vor(self):
        return bool(self.core and self.core.can_go_forward)

    def _rahmen_neu(self, f):
        self._rahmen.append(f)
        ich = weakref.ref(self)

        def neu(_f, a):
            s = ich()
            if s is not None and _lebt(s):
                s._rahmen_neu(a.frame)
        try:
            f.add_frame_created(neu)                    # Rahmen im Rahmen (neuere WebView2-Versionen)
        except Exception:  # noqa: BLE001
            pass

    def rahmen(self):
        def da(f):
            try:
                return not f.is_destroyed()
            except Exception:  # noqa: BLE001
                return False
        self._rahmen = [f for f in self._rahmen if da(f)]
        return [None] + self._rahmen

    def js_in(self, rahmen, code, fertig=None):
        def zu(erg, fehler):
            if fertig:
                try:
                    fertig(None if fehler or not erg else json.loads(erg))
                except ValueError:
                    fertig(None)

        def los():
            try:
                _dann((rahmen or self.core).execute_script_async(code), zu)
            except Exception as e:  # noqa: BLE001 – Rahmen ist inzwischen weg
                zu(None, e)
        self._wenn_da(los)

    # ------------------------------------------------------------ Rückfragen der Seite
    def _dialog(self, _c, a):
        """alert/confirm/prompt: erst nach dem Ereignis fragen, sonst blockiert sich der Browser selbst."""
        warten, art, text, vorgabe = a.get_deferral(), a.kind, a.message, a.default_text
        A = wv.CoreWebView2ScriptDialogKind

        def zeigen():
            try:
                if art == A.ALERT:
                    self.helfer.meldung(self, text)
                    a.accept()
                elif art == A.CONFIRM:
                    if self.helfer.frage(self, text):
                        a.accept()
                elif art == A.PROMPT:
                    t = self.helfer.eingabe(self, text, vorgabe)
                    if t is not None:
                        a.result_text = t
                        a.accept()
                elif self.helfer.frage(self, "Diese Seite verlassen? Nicht gespeicherte Eingaben gehen verloren."):
                    a.accept()
            finally:
                warten.complete()
        QTimer.singleShot(0, self, zeigen)

    def _neues_fenster(self, _c, a):
        f = a.window_features
        neu = self.helfer.neues_fenster(bool(f.has_size or f.has_position), True)
        a.handled = True
        if neu is None:
            return
        warten = a.get_deferral()

        def da():
            try:
                a.new_window = neu.core
            finally:
                warten.complete()
        neu._wenn_da(da)

    def _download(self, _c, a):
        name = Path(a.result_file_path).name
        ziel = self.helfer.download_ziel(name)
        if ziel is None:
            return                                       # normales Verhalten von Edge
        a.result_file_path = str(ziel)
        a.handled = True
        op = a.download_operation
        self._ops.append(op)

        def stand(o, _x):
            if o.state == wv.CoreWebView2DownloadState.IN_PROGRESS:
                return
            ok = o.state == wv.CoreWebView2DownloadState.COMPLETED

            def fertig():
                if op in self._ops:
                    self._ops.remove(op)
                    if ok:
                        self.helfer.download_fertig(Path(ziel))
            _haupt(fertig)
        op.add_state_changed(stand)

    def _symbol(self, c, _a):
        if not c.favicon_uri:
            return

        def da(strom, fehler):
            if fehler or strom is None or not strom.size:
                return
            n = int(strom.size)
            puffer = streams.Buffer(n)

            def gelesen(b, f2):
                pm = QPixmap()
                if not f2 and _lebt(self) and pm.loadFromData(bytes(memoryview(b))[:n]):
                    self.iconChanged.emit(QIcon(pm))
            _dann(strom.read_async(puffer, n, streams.InputStreamOptions.NONE), gelesen)
        try:
            _dann(c.get_favicon_async(wv.CoreWebView2FaviconImageFormat.PNG), da)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def anmeldungen_loeschen(fertig):
        core = next((a.core for a in _alle if a.core is not None), None)
        if core is None:
            fertig()
            return
        _dann(core.profile.clear_browsing_data_async2(), lambda *_: fertig())


def _still(fn):
    try:
        fn()
    except Exception:  # noqa: BLE001 – Browser ist gerade weg, die Ansicht baut sich dann neu auf
        pass


def _lebt(w):
    from shiboken6 import isValid
    return isValid(w)
