"""Browser-Ansicht am Mac: WebKit, also die Technik von Safari."""
import weakref
from pathlib import Path

import objc
from AppKit import NSApp, NSColor, NSEventModifierFlagCommand, NSEventModifierFlagDeviceIndependentFlagsMask, NSViewHeightSizable, NSViewWidthSizable
from Foundation import NSURL, NSDate, NSMakeRect, NSObject, NSURLRequest, NSUserDefaults
from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QColor
from WebKit import (WKContentWorld, WKUserScript, WKWebsiteDataStore, WKWebView, WKWebViewConfiguration)

from .webansicht import Basis

ERLAUBEN, LADEN = 1, 2                          # WKNavigation…Policy: Allow, Download
_RAHMEN_JS = "window.webkit.messageHandlers.quittly.postMessage('da')"


def _rueckruf(selektor, *typen):
    """PyObjC sagen, womit der Rückruf (letztes Argument) aufgerufen wird; ohne das bricht der Mac ab."""
    arg = {0: {"type": b"^v"}, **{i + 1: {"type": t} for i, t in enumerate(typen)}}
    objc.registerMetaDataForSelector(b"NSObject", selektor, {"arguments": {selektor.count(b":") + 1: {
        "type": b"@?", "callable": {"retval": {"type": b"v"}, "arguments": arg}}}})


_rueckruf(b"webView:decidePolicyForNavigationAction:decisionHandler:", b"q")
_rueckruf(b"webView:decidePolicyForNavigationResponse:decisionHandler:", b"q")
_rueckruf(b"download:decideDestinationUsingResponse:suggestedFilename:completionHandler:", b"@")
_rueckruf(b"webView:runJavaScriptAlertPanelWithMessage:initiatedByFrame:completionHandler:")
_rueckruf(b"webView:runJavaScriptConfirmPanelWithMessage:initiatedByFrame:completionHandler:", b"Z")
_rueckruf(b"webView:runJavaScriptTextInputPanelWithPrompt:defaultText:initiatedByFrame:completionHandler:", b"@")
_rueckruf(b"webView:runOpenPanelWithParameters:initiatedByFrame:completionHandler:", b"@")
objc.registerMetaDataForSelector(b"WKWebView", b"evaluateJavaScript:inFrame:inContentWorld:completionHandler:", {"arguments": {5: {
    "type": b"@?", "callable": {"retval": {"type": b"v"}, "arguments": {0: {"type": b"^v"}, 1: {"type": b"@"}, 2: {"type": b"@"}}}}}})
objc.registerMetaDataForSelector(b"WKWebsiteDataStore", b"removeDataOfTypes:modifiedSince:completionHandler:", {"arguments": {4: {
    "type": b"@?", "callable": {"retval": {"type": b"v"}, "arguments": {0: {"type": b"^v"}}}}}})


class QuittlyWebView(WKWebView):
    """Cmd+C/V/X/A/Z gehen sonst nur über ein Bearbeiten-Menü, das Quittly nicht hat."""

    def performKeyEquivalent_(self, ev):
        if ev.modifierFlags() & NSEventModifierFlagDeviceIndependentFlagsMask & NSEventModifierFlagCommand:
            t = str(ev.charactersIgnoringModifiers() or "")
            sel = {"c": "copy:", "v": "paste:", "x": "cut:", "a": "selectAll:", "z": "undo:", "Z": "redo:"}.get(t)
            erster = self.window().firstResponder() if self.window() else None
            hier = erster is not None and erster.respondsToSelector_("isDescendantOf:") and erster.isDescendantOf_(self)
            if hier and sel:
                return bool(NSApp().sendAction_to_from_(sel, None, self))
            q = getattr(self, "quittly", None)
            q = q() if q else None
            if hier and q is not None and t in ("t", "w", "l", "m"):
                QTimer.singleShot(0, q, lambda: q.taste.emit(t.upper()))
                return True
        return objc.super(QuittlyWebView, self).performKeyEquivalent_(ev)


class QuittlyWebDelegate(NSObject, protocols=[objc.protocolNamed(n) for n in ("WKNavigationDelegate", "WKUIDelegate", "WKDownloadDelegate",
                                                                             "WKScriptMessageHandler")]):
    @objc.python_method
    def ich(self):
        q = self.q()
        return q if q is not None and _lebt(q) else None

    # ---- Laden
    def webView_didStartProvisionalNavigation_(self, w, nav):
        q = self.ich()
        if q:
            q._rahmen = []

    def webView_didFinishNavigation_(self, w, nav):
        q = self.ich()
        if q:
            q._stand()
            q.loadFinished.emit(True)

    def webView_didFailNavigation_withError_(self, w, nav, err):
        q = self.ich()
        if q:
            q.loadFinished.emit(False)

    def webView_didFailProvisionalNavigation_withError_(self, w, nav, err):
        q = self.ich()
        if q and err.code() not in (-999, 102):          # abgebrochen bzw. wurde ein Download
            q._fehler(str(err.localizedDescription()))
            q.loadFinished.emit(False)

    def webViewWebContentProcessDidTerminate_(self, w):
        w.reload()

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, w, a, fertig):
        fertig(LADEN if a.shouldPerformDownload() else ERLAUBEN)

    def webView_decidePolicyForNavigationResponse_decisionHandler_(self, w, a, fertig):
        r, anhang = a.response(), False
        if hasattr(r, "valueForHTTPHeaderField_"):
            anhang = str(r.valueForHTTPHeaderField_("Content-Disposition") or "").lower().startswith("attachment")
        fertig(LADEN if anhang or not a.canShowMIMEType() else ERLAUBEN)

    # ---- Downloads
    def webView_navigationAction_didBecomeDownload_(self, w, a, d):
        d.setDelegate_(self)

    def webView_navigationResponse_didBecomeDownload_(self, w, a, d):
        d.setDelegate_(self)

    def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(self, d, r, name, fertig):
        q = self.ich()
        ziel = q.helfer.download_ziel(Path(str(name)).name) if q else None
        if ziel is None:
            fertig(None)
            return
        q._laedt.append((d, Path(ziel)))
        fertig(NSURL.fileURLWithPath_(str(ziel)))

    def downloadDidFinish_(self, d):
        q = self.ich()
        for paar in list(q._laedt) if q else []:
            if paar[0] == d:
                q._laedt.remove(paar)
                q.helfer.download_fertig(paar[1])

    def download_didFailWithError_resumeData_(self, d, err, rest):
        q = self.ich()
        if q:
            q._laedt = [p for p in q._laedt if p[0] != d]

    # ---- Rückfragen der Seite
    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, w, conf, a, f):
        q = self.ich()
        neu = q.helfer.neues_fenster(f.width() is not None or f.height() is not None, True) if q else None
        if neu is None:
            return None
        neu._bauen(conf)                                 # WebKit verlangt genau diese Einstellungen
        return neu.web

    def webViewDidClose_(self, w):
        q = self.ich()
        if q:
            QTimer.singleShot(0, q, q.windowCloseRequested.emit)

    def webView_runJavaScriptAlertPanelWithMessage_initiatedByFrame_completionHandler_(self, w, text, frame, fertig):
        q = self.ich()
        if q:
            q.helfer.meldung(q, str(text))
        fertig()

    def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(self, w, text, frame, fertig):
        q = self.ich()
        fertig(bool(q and q.helfer.frage(q, str(text))))

    def webView_runJavaScriptTextInputPanelWithPrompt_defaultText_initiatedByFrame_completionHandler_(self, w, text, vor, frame, fertig):
        q = self.ich()
        fertig(q.helfer.eingabe(q, str(text), str(vor or "")) if q else None)

    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(self, w, par, frame, fertig):
        from PySide6.QtWidgets import QFileDialog
        q = self.ich()
        if q is None:
            fertig(None)
            return
        f = q.helfer.datei_wahl(q, False)
        dateien = [f] if f else (QFileDialog.getOpenFileNames(q.window(), "Dateien auswählen")[0] if par.allowsMultipleSelection()
                                 else [x for x in QFileDialog.getOpenFileName(q.window(), "Datei auswählen")[:1] if x])
        fertig([NSURL.fileURLWithPath_(str(x)) for x in dateien] or None)

    # ---- Unterrahmen melden sich
    def userContentController_didReceiveScriptMessage_(self, c, m):
        q = self.ich()
        if q and not m.frameInfo().isMainFrame():
            q._rahmen.append(m.frameInfo())


class Ansicht(Basis):
    def __init__(self, parent=None, **k):
        super().__init__(parent, **k)
        self.setAttribute(Qt.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WA_NativeWindow)
        self.web, self._rahmen, self._laedt, self._merk = None, [], [], (None, None, None, None)
        self.deleg = QuittlyWebDelegate.alloc().init()
        self.deleg.q = weakref.ref(self)
        self.uhr = QTimer(self)                          # Adresse und Titel ändern sich auch ohne neues Laden
        self.uhr.setInterval(400)
        self.uhr.timeout.connect(self._stand)

    def _bauen(self, conf=None):
        if self.web is not None:
            return
        NSUserDefaults.standardUserDefaults().setBool_forKey_(bool(self.rechtschreibung), "WebContinuousSpellCheckingEnabled")
        if conf is None:
            conf = WKWebViewConfiguration.alloc().init()
            conf.setWebsiteDataStore_(WKWebsiteDataStore.defaultDataStore())
            conf.setApplicationNameForUserAgent_("Version/18.0 Safari/605.1.15")      # wie ein normales Safari auftreten
            conf.preferences().setJavaScriptCanOpenWindowsAutomatically_(True)
        inhalt = type(conf.userContentController()).alloc().init()       # eigene Meldestelle je Ansicht
        inhalt.addScriptMessageHandler_name_(_Schwach.neu(self.deleg), "quittly")
        inhalt.addUserScript_(WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(_RAHMEN_JS, 0, False))
        conf.setUserContentController_(inhalt)
        self.web = w = QuittlyWebView.alloc().initWithFrame_configuration_(NSMakeRect(0, 0, self.width(), self.height()), conf)
        w.quittly = weakref.ref(self)
        w.setNavigationDelegate_(self.deleg)
        w.setUIDelegate_(self.deleg)
        w.setAllowsBackForwardNavigationGestures_(True)
        w.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        if self.hintergrund and w.respondsToSelector_("setUnderPageBackgroundColor:"):
            c = QColor(self.hintergrund)
            w.setUnderPageBackgroundColor_(NSColor.colorWithSRGBRed_green_blue_alpha_(c.redF(), c.greenF(), c.blueF(), 1.0))
        self._einhaengen()
        self.uhr.start()
        deleg = self.deleg

        def weg(*_):
            w.stopLoading()
            w.setNavigationDelegate_(None)
            w.setUIDelegate_(None)
            inhalt.removeScriptMessageHandlerForName_("quittly")
            w.removeFromSuperview()
            deleg.q = lambda: None
        self.destroyed.connect(weg)

    def _einhaengen(self):
        eltern = objc.objc_object(c_void_p=int(self.winId()))
        self.web.setFrame_(NSMakeRect(0, 0, self.width(), self.height()))
        eltern.addSubview_(self.web)

    def event(self, e):
        if e.type() == e.Type.WinIdChange and getattr(self, "web", None) is not None and self.internalWinId():
            self._einhaengen()
        return super().event(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.web is not None:
            self.web.setFrame_(NSMakeRect(0, 0, self.width(), self.height()))

    def focusInEvent(self, e):
        super().focusInEvent(e)
        if self.web is not None and self.web.window():
            self.web.window().makeFirstResponder_(self.web)

    def _stand(self):
        if self.web is None:
            return
        neu = (str(self.web.URL().absoluteString()) if self.web.URL() else "", str(self.web.title() or ""),
               self.web.canGoBack(), self.web.canGoForward())
        alt, self._merk = self._merk, neu
        if (neu[0], *neu[2:]) != (alt[0], *alt[2:]):
            self.urlChanged.emit(QUrl(neu[0]))
        if neu[1] != alt[1]:
            self.titleChanged.emit(neu[1])

    def _fehler(self, text):
        import html
        self.web.loadHTMLString_baseURL_("<meta charset=utf-8><body style='font:15px system-ui;color:#6b7280;padding:40px;text-align:center'>"
                                         f"Die Seite lässt sich nicht öffnen.<br><br>{html.escape(text)}", None)

    def setUrl(self, url):
        self._bauen()
        u = NSURL.URLWithString_(QUrl(url).toString(QUrl.FullyEncoded))
        if u is not None:
            self.web.loadRequest_(NSURLRequest.requestWithURL_(u))

    def url(self):
        return QUrl(str(self.web.URL().absoluteString())) if self.web is not None and self.web.URL() else QUrl()

    def back(self):
        self.web and self.web.goBack()

    def forward(self):
        self.web and self.web.goForward()

    def reload(self):
        self.web and self.web.reload()

    def kann_zurueck(self):
        return bool(self.web and self.web.canGoBack())

    def kann_vor(self):
        return bool(self.web and self.web.canGoForward())

    def rahmen(self):
        return [None] + list(self._rahmen)

    def js_in(self, rahmen, code, fertig=None):
        if self.web is None:
            if fertig:
                fertig(None)
            return

        def zu(erg, fehler):
            if fertig:
                fertig(None if fehler is not None or erg is None else str(erg) if isinstance(erg, str) else erg)
        self.web.evaluateJavaScript_inFrame_inContentWorld_completionHandler_(code, rahmen, WKContentWorld.pageWorld(), zu)

    @staticmethod
    def anmeldungen_loeschen(fertig):
        s = WKWebsiteDataStore.defaultDataStore()
        s.removeDataOfTypes_modifiedSince_completionHandler_(WKWebsiteDataStore.allWebsiteDataTypes(), NSDate.distantPast(), lambda: fertig())


class _Schwach(NSObject, protocols=[objc.protocolNamed("WKScriptMessageHandler")]):
    """WebKit hält seinen Empfänger fest; über diesen Umweg bleibt die Ansicht trotzdem löschbar."""

    @classmethod
    @objc.python_method
    def neu(cls, ziel):
        s = cls.alloc().init()
        s.ziel = ziel
        return s

    def userContentController_didReceiveScriptMessage_(self, c, m):
        self.ziel.userContentController_didReceiveScriptMessage_(c, m)


def _lebt(w):
    from shiboken6 import isValid
    return isValid(w)
