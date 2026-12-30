"""Mail-Seitenleiste: dein Webmail (Outlook, GMX, web.de, Mail deiner Domain …) rechts neben Quittly –
mehrere Postfächer als feste Reiter, dazu freie Browser-Tabs, angemeldet bleiben, Anhänge landen in einer Liste, aus der man sie direkt auf
Buchungen oder Aufträge ziehen kann. Gmail lässt die Anmeldung in eingebauten Browsern meist nicht zu."""
import json
from pathlib import Path

from PySide6.QtCore import QMimeData, QSettings, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QDockWidget, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
                               QTabWidget, QToolButton, QVBoxLayout, QWidget, QComboBox, QSizePolicy)
from PySide6.QtGui import QKeySequence, QShortcut

from . import theme as T
from .core import amp
from .icons import icon

HANDLE = 16                      # Breite des Streifens zum Auf-/Zuklappen

VORLAGEN = [("Outlook.com / Hotmail", "https://outlook.live.com/mail/"),
            ("Outlook (Microsoft 365 / Firma)", "https://outlook.office.com/mail/"),
            ("GMX", "https://www.gmx.at/"), ("web.de", "https://web.de/"),
            ("A1 Webmail", "https://webmail.a1.net/"), ("Gmail (oft blockiert)", "https://mail.google.com/"),
            ("iCloud Mail", "https://www.icloud.com/mail/"), ("Eigene Adresse …", "")]


def _st():
    return QSettings("Quittly", "Quittly")


def accounts():
    try:
        return json.loads(_st().value("mail/konten", "[]")) or []
    except (ValueError, TypeError):
        return []


def save_accounts(acc):
    _st().setValue("mail/konten", json.dumps(acc, ensure_ascii=False))


def download_dir():
    d = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or Path.home()) / "Quittly-Mail"
    d.mkdir(parents=True, exist_ok=True)
    return d


class _Files(QListWidget):
    """Heruntergeladene Anhänge – ziehbar (z. B. auf eine Buchung oder einen Auftrag)."""

    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)
        self.setMaximumHeight(110)
        self.setToolTip("Anhang auf eine Buchung, einen Auftrag oder ins Equipment ziehen – oder Rechtsklick")

    def mimeData(self, items):
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(i.data(Qt.UserRole)) for i in items if i.data(Qt.UserRole)])
        return md

    def mimeTypes(self):
        return ["text/uri-list"]


class AddDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Postfach hinzufügen")
        f = QFormLayout(self)
        self.kind = QComboBox()
        for name, url in VORLAGEN:
            self.kind.addItem(name, url)
        self.name = QLineEdit()
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://webmail.deine-domain.at")
        self.kind.currentIndexChanged.connect(self.sync)
        f.addRow("Anbieter", self.kind)
        f.addRow("Name (Reiter)", self.name)
        f.addRow("Adresse", self.url)
        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setObjectName("hint")
        f.addRow(self.hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.sync()

    def sync(self, *_):
        url = self.kind.currentData()
        name = self.kind.currentText().split(" (")[0].split(" /")[0]
        self.url.setText(url)
        self.url.setEnabled(not url)
        self.name.setText("" if not url else name)
        self.hint.setText("Google blockiert die Anmeldung in eingebauten Browsern meistens („Browser nicht sicher“). "
                          "Dann bitte Gmail im normalen Browser verwenden." if "google" in (url or "") else
                          "Die Mailseite deines Anbieters (Webmail). Du bleibst angemeldet, bis du dich abmeldest.")

    def value(self):
        url = self.url.text().strip()
        if url and "://" not in url:
            url = "https://" + url
        return {"name": self.name.text().strip() or "Mail", "url": url}


def to_url(text):
    """Eingabe der Adresszeile → Adresse oder Google-Suche."""
    t = (text or "").strip()
    if not t:
        return QUrl()
    if "://" in t or t.startswith("about:"):
        return QUrl(t)
    host = t.split("/")[0]
    if " " not in t and ("." in host.strip(".") or host.split(":")[0] == "localhost"):
        return QUrl("https://" + t)
    from urllib.parse import quote_plus
    return QUrl("https://www.google.com/search?q=" + quote_plus(t))


_MENU = {"Back": "Zurück", "Forward": "Vor", "Reload": "Neu laden", "Stop": "Stopp", "Cut": "Ausschneiden", "Copy": "Kopieren",
         "Paste": "Einfügen", "Undo": "Rückgängig", "Redo": "Wiederholen", "Select all": "Alles markieren",
         "Paste and match style": "Ohne Formatierung einfügen", "Open link in new tab": "Link in neuem Tab öffnen",
         "Open link in new window": "Link in neuem Fenster öffnen", "Open link in this window": "Link hier öffnen",
         "Copy link address": "Link-Adresse kopieren", "Save link": "Link speichern", "Save image": "Bild speichern",
         "Copy image": "Bild kopieren", "Copy image address": "Bild-Adresse kopieren", "Save page": "Seite speichern",
         "View page source": "Seitenquelltext anzeigen"}


def compose_url(konto, to, betreff, text, bcc=""):
    """Adresse, mit der das Webmail eine fertig ausgefüllte neue Mail öffnet (None = Anbieter kann das nicht)."""
    from urllib.parse import quote, urlsplit
    host = (urlsplit(konto).hostname or "").lower()
    q = [quote(x or "", safe="") for x in (to, betreff, (text or "").replace("\r\n", "\n").replace("\n", "\r\n"))]
    if host.endswith("outlook.live.com") or host.endswith("hotmail.com"):
        u = "https://outlook.live.com/mail/0/deeplink/compose?to={}&subject={}&body={}"
    elif host.endswith(("outlook.office.com", "outlook.office365.com", "outlook.cloud.microsoft")):
        u = "https://outlook.office.com/mail/deeplink/compose?to={}&subject={}&body={}"
    elif host.endswith("mail.google.com"):
        u = "https://mail.google.com/mail/?view=cm&fs=1&to={}&su={}&body={}"
    else:
        return None
    if bcc and "mail.google.com" in u:
        return u.format(*q) + "&bcc=" + quote(bcc, safe="")
    return u.format(*q)


# Läuft in der Mailseite (auch in ihren Unterrahmen). Prüft, ob der Dateiname des PDFs in der Mail steht (nicht im
# geschriebenen Text), und warnt beim Klick auf „Senden“, solange es fehlt.
_JS_STAND = r"""
(function(name, warnen){
  const norm = t => (t||'').replace(/\s+/g,' ').toLowerCase(), ziel = norm(name);
  function da(root){
    for (const e of root.querySelectorAll('*')) {
      if (e.shadowRoot && da(e.shadowRoot)) return true;
      if (e.closest('[contenteditable=""],[contenteditable="true"],textarea,input,script,style')) continue;
      for (const a of ['title','aria-label','download','data-filename'])
        if (norm(e.getAttribute(a)).includes(ziel)) return true;
      let eigen = '';
      for (const c of e.childNodes) if (c.nodeType === 3) eigen += c.data;
      if (norm(eigen).includes(ziel)) return true;
      if (!e.children.length || e.children.length > 4) continue;
      const t = norm(e.textContent);
      if (t.length < ziel.length + 60 && t.includes(ziel)) return true;
    }
    return false;
  }
  const ok = da(document);
  window.__quittlyFehlt = warnen && !ok;
  if (!window.__quittlyWache) {
    window.__quittlyWache = true;
    document.addEventListener('click', ev => {
      if (!window.__quittlyFehlt || !ev.target.closest) return;
      const b = ev.target.closest('button,[role=button],input[type=submit],a');
      if (!b) return;
      const t = [b.getAttribute('aria-label'), b.title, b.value, b.textContent].map(x => (x||'').trim());
      if (!t.some(x => /^(jetzt )?(senden|send|absenden|abschicken)\b/i.test(x))) return;
      if (!confirm('Das PDF „' + name + '“ ist noch nicht angehängt.\n\nTrotzdem senden?')) {
        ev.preventDefault(); ev.stopImmediatePropagation();
      } else { window.__quittlyFehlt = false; }
    }, true);
  }
  const eingaben = [...document.querySelectorAll('input[type=file]')].filter(i => {
    const a = (i.accept||'').toLowerCase();
    return !i.disabled && (!a || a.includes('pdf') || a.includes('*/*') || a.includes('application/'));
  }).length;
  const felder = [...document.querySelectorAll('[contenteditable=""],[contenteditable="true"]')].filter(
    e => e.getBoundingClientRect().height > 40).length;
  return JSON.stringify({da: ok, eingaben: eingaben, felder: felder});
})(%s, %s)
"""

# PDF in die Mail legen: zuerst über das Datei-Feld der Seite, sonst wie „hineinziehen“ auf das Textfeld.
_JS_ANHAENGEN = r"""
(function(name, daten, weg){
  const roh = atob(daten), b = new Uint8Array(roh.length);
  for (let i = 0; i < roh.length; i++) b[i] = roh.charCodeAt(i);
  const dt = new DataTransfer();
  dt.items.add(new File([b], name, {type: 'application/pdf'}));
  if (weg === 'feld') {
    const f = [...document.querySelectorAll('input[type=file]')].filter(i => {
      const a = (i.accept||'').toLowerCase();
      return !i.disabled && (!a || a.includes('pdf') || a.includes('*/*') || a.includes('application/'));
    });
    if (!f.length) return false;
    const i = f[f.length - 1];
    i.files = dt.files;
    i.dispatchEvent(new Event('input', {bubbles: true}));
    i.dispatchEvent(new Event('change', {bubbles: true}));
    return true;
  }
  const z = [...document.querySelectorAll('[contenteditable=""],[contenteditable="true"]')].filter(
    e => e.getBoundingClientRect().height > 40).pop();
  if (!z) return false;
  const r = z.getBoundingClientRect(), o = {bubbles: true, cancelable: true, composed: true, dataTransfer: dt,
    clientX: r.x + r.width / 2, clientY: r.y + Math.min(r.height / 2, 60)};
  for (const n of ['dragenter', 'dragover', 'drop']) z.dispatchEvent(new DragEvent(n, o));
  return true;
})(%s, %s, %s)
"""


def _rahmen(page):
    """Hauptseite und alle Unterrahmen (manche Webmails zeigen die neue Mail in einem Rahmen)."""
    try:
        out, i = [page.mainFrame()], 0
        while i < len(out) and len(out) < 40:
            out += list(out[i].children())
            i += 1
        return out
    except AttributeError:                  # älteres Qt: nur die Hauptseite
        return [page]


class _ComposeBar(QFrame):
    """Streifen über der Seite, solange eine Mail aus Quittly vorbereitet ist: PDF zum Ziehen, Texte zum Kopieren."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setObjectName("infoCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        top = QHBoxLayout()
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        self.lbl.setTextFormat(Qt.RichText)
        top.addWidget(self.lbl, 1)
        x = QToolButton()
        x.setIcon(icon("schliessen", "#6b7280", 14))
        x.setToolTip("Hinweis schließen")
        x.clicked.connect(self.done)
        top.addWidget(x, 0, Qt.AlignTop)
        lay.addLayout(top)
        self.pdf = _Files()
        self.pdf.setMaximumHeight(38)
        self.pdf.setToolTip("In die Mail ziehen, um das PDF anzuhängen")
        self.pdf.itemDoubleClicked.connect(lambda it: panel.open_file(it.data(Qt.UserRole)))
        lay.addWidget(self.pdf)
        row = QHBoxLayout()
        kl = QLabel("Kopieren:")
        kl.setObjectName("hint")
        row.addWidget(kl)
        for name, key in (("Empfänger", "to"), ("Betreff", "betreff"), ("Text", "text")):
            b = QPushButton(amp(name))
            b.setToolTip(f"{name} kopieren")
            b.clicked.connect(lambda _=0, k=key, n=name: self.copy(k, n))
            row.addWidget(b)
            if key == "to":
                self.b_bcc = QPushButton("Kopie (BCC)")
                self.b_bcc.setToolTip("Deine Adresse für die Kopie. In der Mail ins Feld „Bcc“ einfügen.")
                self.b_bcc.clicked.connect(lambda _=0: self.copy("bcc", "Adresse für die Kopie"))
                row.addWidget(self.b_bcc)
        row.addStretch()
        lay.addLayout(row)
        self.b_an = QPushButton("PDF anhängen")
        self.b_an.setObjectName("primary")
        self.b_an.setToolTip("Quittly legt das PDF in die geöffnete Mail")
        self.b_an.clicked.connect(lambda *_: self.anhaengen())
        self.st = QLabel()
        self.st.setWordWrap(True)
        sr = QHBoxLayout()
        sr.addWidget(self.st, 1)
        sr.addWidget(self.b_an, 0, Qt.AlignTop)
        lay.insertLayout(1, sr)
        self.mail = None
        self.da = False
        self.uhr = QTimer(self)
        self.uhr.setInterval(1500)
        self.uhr.timeout.connect(self.pruefen)
        self.hide()

    # ------------------------------------------------------------ Ist das PDF in der Mail?
    def _seite(self):
        v = self.panel.compose_view
        try:
            return v.page() if v is not None else None
        except RuntimeError:
            return None

    def _js(self, js, fertig=None):
        """In allen Rahmen der Seite ausführen; fertig(Liste der Ergebnisse) kommt einmal zurück."""
        from PySide6.QtWebEngineCore import QWebEngineScript
        page = self._seite()
        if page is None:
            return
        fr = _rahmen(page)
        erg, rest = [], [len(fr)]

        def einer(x):
            erg.append(x)
            rest[0] -= 1
            if rest[0] == 0 and fertig:
                fertig(erg)
        for f in fr:
            f.runJavaScript(js, QWebEngineScript.ScriptWorldId.ApplicationWorld, einer)

    def pruefen(self):
        import json
        if not self.mail or not self.mail["pdf"]:
            return
        name, mail = Path(self.mail["pdf"]).name, self.mail

        def fertig(erg):
            if self.mail is not mail:
                return
            st = []
            for x in erg:
                try:
                    st.append(json.loads(x))
                except (TypeError, ValueError):
                    pass
            self._status(any(x["da"] for x in st))
            offen = any(x["felder"] for x in st)            # das Schreibfeld ist da → die Mail ist offen
            if offen and not self.da and self.mail["auto"] and not self.mail.get("versucht"):
                self.anhaengen()
        self._js(_JS_STAND % (json.dumps(name), "true"), fertig)

    def _status(self, da):
        self.da = da
        laeuft = not da and self.mail.get("laeuft")
        self.b_an.setVisible(not da)
        self.b_an.setEnabled(not laeuft)
        col, text = (("#16a34a", "PDF ist angehängt") if da else ("#6b7280", "PDF wird angehängt …") if laeuft else
                     ("#dc2626", "PDF ist noch nicht angehängt"))
        self.st.setText(f"<b style='color:{T.c(col)}'>{text}</b>" + (
            " – das hat nicht automatisch geklappt. Bitte in der Mail auf „Anfügen“ klicken (Quittly nimmt gleich das "
            "richtige PDF) oder das PDF von hier in die Mail ziehen." if not da and self.mail.get("fehlgeschlagen") else ""))

    def anhaengen(self):
        """PDF in die offene Mail legen: erst Datei-Feld, nach ein paar Sekunden ohne Erfolg „hineinziehen“."""
        import base64
        import json
        if not self.mail or not self.mail["pdf"] or self.mail.get("laeuft"):
            return
        pdf, mail = Path(self.mail["pdf"]), self.mail
        try:
            daten = base64.b64encode(pdf.read_bytes()).decode()
        except OSError as e:
            QMessageBox.warning(self, "PDF nicht lesbar", str(e))
            return
        mail.update(versucht=True, laeuft=True, fehlgeschlagen=False)
        self._status(False)

        def schritt(wege):
            if self.mail is not mail:
                return
            if self.da or not wege:
                mail["laeuft"] = False
                mail["fehlgeschlagen"] = not self.da
                self._status(self.da)
                return
            js = _JS_ANHAENGEN % (json.dumps(pdf.name), json.dumps(daten), json.dumps(wege[0]))
            self._einmal(js, lambda ok: QTimer.singleShot(5000 if ok else 0, self, lambda: schritt(wege[1:])))
        schritt(["feld", "ziehen"])

    def _einmal(self, js, fertig):
        """Nur im ersten Rahmen ausführen, in dem es klappt – sonst hinge das PDF doppelt an der Mail."""
        from PySide6.QtWebEngineCore import QWebEngineScript
        page = self._seite()
        fr = _rahmen(page) if page is not None else []

        def weiter(i):
            if i >= len(fr):
                fertig(False)
                return
            fr[i].runJavaScript(js, QWebEngineScript.ScriptWorldId.ApplicationWorld,
                                lambda ok: fertig(True) if ok else weiter(i + 1))
        weiter(0)

    def copy(self, key, name):
        QApplication.clipboard().setText(self.mail[key] or "")
        self.panel.main.statusBar().showMessage(f"{name} kopiert – mit Strg+V einfügen", 4000)

    def start(self, mail, fertig):
        import html
        self.mail = mail
        t = f"<b>E-Mail an {html.escape(mail['to'] or '…')}</b><br>"
        t += ("Empfänger, Betreff und Text sollten schon eingetragen sein. " if fertig else
              "Bitte eine neue Mail öffnen und Empfänger, Betreff und Text mit den Knöpfen kopieren. ")
        bcc = mail.get("bcc") or ""
        self.b_bcc.setVisible(bool(bcc))
        if bcc:
            t += ("Die Kopie an dich ist als Bcc eingetragen. " if mail.get("bcc_da") else
                  f"<b>Kopie an dich:</b> Bitte {html.escape(bcc)} ins Feld „Bcc“ einfügen (Knopf „Kopie (BCC)“). ")
        self.pdf.clear()
        self.pdf.setVisible(bool(mail["pdf"]))
        if mail["pdf"]:
            t += ("Quittly hängt das PDF selbst an." if fertig else "Danach „PDF anhängen“ drücken.")
            it = QListWidgetItem(icon("clip", "#6b7280", 16), Path(mail["pdf"]).name)
            it.setData(Qt.UserRole, str(mail["pdf"]))
            self.pdf.addItem(it)
        self.lbl.setText(t)
        mail["auto"] = fertig                   # nur wenn Quittly die neue Mail selbst geöffnet hat
        self.da = False
        self.st.setVisible(bool(mail["pdf"]))
        self.b_an.setVisible(bool(mail["pdf"]))
        if mail["pdf"]:
            self._status(False)
            self.uhr.start()
        self.show()

    def done(self):
        if self.mail and self.mail["pdf"]:      # Warnung beim Senden wieder ausschalten
            self._js("window.__quittlyFehlt = false")
        self.uhr.stop()
        self.mail = None
        self.hide()

    def take_pdf(self):
        """PDF für die Dateiauswahl der Mailseite – nur beim ersten Mal, danach kommt die normale Auswahl."""
        if not self.mail or not self.mail["pdf"] or self.mail.get("genommen") or not Path(self.mail["pdf"]).exists():
            return None
        self.mail["genommen"] = True
        self.panel.main.statusBar().showMessage(f"{Path(self.mail['pdf']).name} ausgewählt", 6000)
        return str(self.mail["pdf"])


def _web_classes():
    """Seite + Ansicht. Alles läuft im selben Profil – sonst gehen die Anmelde-Cookies verloren
    („contextID … did not have a matching cookie“)."""
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWebEngineWidgets import QWebEngineView

    class MailPage(QWebEnginePage):
        popups = []
        panel = None

        def chooseFiles(self, mode, alt, typen):
            """„Anfügen“ in der vorbereiteten Mail: gleich das PDF nehmen, statt es suchen zu lassen."""
            p = self.panel
            nur_bild = bool(typen) and all(t.startswith("image/") for t in typen)
            if p is not None and not nur_bild and p.compose_view is not None and p.compose_view.page() is self:
                pdf = p.cbar.take_pdf()
                if pdf:
                    return [pdf]
            return super().chooseFiles(mode, alt, typen)

        def javaScriptConfirm(self, origin, text):
            if self.panel is None or not text.startswith("Das PDF „"):
                return super().javaScriptConfirm(origin, text)
            box = QMessageBox(QMessageBox.Warning, "PDF fehlt", text.replace("\n\nTrotzdem senden?", ""), parent=self.panel.main)
            weiter = box.addButton("Trotzdem senden", QMessageBox.AcceptRole)
            box.setDefaultButton(box.addButton("Zurück zur Mail", QMessageBox.RejectRole))
            box.exec()
            return box.clickedButton() is weiter

        def createWindow(self, typ):
            T_ = QWebEnginePage.WebWindowType
            if self.panel is not None and typ in (T_.WebBrowserTab, T_.WebBrowserBackgroundTab):
                return self.panel.new_tab(vorne=typ == T_.WebBrowserTab).page()
            # kleine Fenster (z. B. Microsoft-Anmeldung) bleiben eigene Fenster
            view = WebView()
            page = MailPage(self.profile(), view)
            page.panel = self.panel
            view.setPage(page)
            opener = QWebEngineView.forPage(self)          # Page.view() gibt es in Qt 6 nicht
            dlg = QDialog(opener.window() if opener else None)
            dlg.setAttribute(Qt.WA_DeleteOnClose)
            dlg.setWindowTitle("Anmeldung")
            page.titleChanged.connect(lambda t: dlg.setWindowTitle(t or "Anmeldung"))
            dlg.resize(560, 720)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(view)
            page.windowCloseRequested.connect(dlg.close)
            dlg.finished.connect(lambda *_: MailPage.popups.remove(dlg) if dlg in MailPage.popups else None)
            MailPage.popups.append(dlg)
            dlg.show()
            return page

    class WebView(QWebEngineView):
        def contextMenuEvent(self, e):
            m = self.createStandardContextMenu()
            for a in m.actions():
                a.setText(_MENU.get(a.text().replace("&", ""), a.text()))
            r = self.lastContextMenuRequest()
            if r is not None and r.misspelledWord():             # Rechtschreibung: Vorschläge ganz oben
                erste = m.actions()[0] if m.actions() else None
                for s in list(r.spellCheckerSuggestions())[:5] or [""]:
                    a = m.addAction(s or "Kein Vorschlag", lambda s=s: self.page().replaceMisspelledWord(s))
                    a.setEnabled(bool(s))
                    m.insertAction(erste, a)
                m.insertSeparator(erste)
            m.setAttribute(Qt.WA_DeleteOnClose)
            m.popup(e.globalPos())
    return MailPage, WebView


class _Handle(QToolButton):
    """Schmaler Streifen am linken Rand: ein Klick klappt den Browser zu bzw. wieder auf."""

    def __init__(self, fn):
        super().__init__()
        self.setFixedWidth(HANDLE)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoRaise(True)
        self.setStyleSheet(f"QToolButton {{ border:none; border-radius:4px; background:{T.d('#eef0f3')}; "
                           f"color:{T.d('#6b7280')}; font-size:15px; font-weight:700; padding:0; }}"
                           f"QToolButton:hover {{ background:{T.accent()}; color:#ffffff; }}")
        self.clicked.connect(fn)

    def show_state(self, zu):
        self.setText("‹" if zu else "›")
        self.setToolTip("Browser aufklappen (Strg+M)" if zu else "Browser zuklappen (Strg+M)")


class MailPanel(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.dock, self.zu = None, False
        from PySide6.QtWebEngineCore import QWebEngineProfile
        base = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or Path.home()) / "mailprofil"
        base.mkdir(parents=True, exist_ok=True)
        self.profile = QWebEngineProfile("QuittlyMail", self)
        self.profile.setPersistentStoragePath(str(base))
        self.profile.setCachePath(str(base / "cache"))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
        # wie ein normaler Chrome auftreten (manche Anmeldeseiten misstrauen „QtWebEngine“)
        import re as _re
        self.profile.setHttpUserAgent(_re.sub(r"\s*QtWebEngine/\S+", "", self.profile.httpUserAgent()))
        from PySide6.QtWebEngineCore import QWebEngineSettings
        st = self.profile.settings()
        st.setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, True)
        st.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
        self.profile.setSpellCheckLanguages(["de-AT"])
        self.profile.setSpellCheckEnabled(self.main.db.setting("rechtschreibung", "1") == "1")
        self.profile.downloadRequested.connect(self.on_download)
        self.Page, self.View = _web_classes()
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        self.handle = _Handle(self.toggle_fold)
        self.handle.show_state(False)
        outer.addWidget(self.handle)
        self.body = QWidget()
        self.body.setMinimumWidth(340)
        outer.addWidget(self.body, 1)
        lay = QVBoxLayout(self.body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 4, 4, 0)
        bar.setSpacing(4)

        small = "QToolButton { padding: 0; font-size: 15px; } QToolButton::menu-indicator { image: none; }"

        def tool(text, tip, fn, ic=None):
            b = QToolButton()
            b.setText(text)
            if ic:
                b.setIcon(icon(ic, "#6b7280", 16))
            b.setToolTip(tip)
            b.setFixedSize(30, 32)
            b.setStyleSheet(small)
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b
        self.b_back = tool("←", "Zurück", lambda: self.view() and self.view().back())
        self.b_fwd = tool("→", "Vor", lambda: self.view() and self.view().forward())
        tool("⟲", "Neu laden", lambda: self.view() and self.view().reload())
        self.addr = QLineEdit()
        self.addr.setPlaceholderText("Adresse eingeben oder suchen")
        self.addr.returnPressed.connect(self.go)
        bar.addWidget(self.addr, 1)
        tool("+", "Neuer Tab (Strg+T)", lambda: self.new_tab(leer=True))
        rs = QToolButton()
        rs.setText("⋯")
        rs.setFixedSize(30, 32)
        rs.setStyleSheet(small)
        rs.setPopupMode(QToolButton.InstantPopup)
        rm = QMenu(rs)
        rm.addAction("+ Postfach hinzufügen …", self.add_account)
        self.a_rm = rm.addAction("Dieses Postfach entfernen …", lambda: self.remove_account(self.tabs.currentIndex()))
        rm.addSeparator()
        rm.addAction("Im normalen Browser öffnen", self.open_external)
        rm.addAction("Anmeldung zurücksetzen (Cookies löschen)", self.reset_login)
        rm.aboutToShow.connect(lambda: self.a_rm.setEnabled(self.tabs.currentIndex() < len(accounts())))
        rs.setMenu(rm)
        bar.addWidget(rs)
        lay.addLayout(bar)
        self.compose_view = None
        self.cbar = _ComposeBar(self)
        lay.addWidget(self.cbar)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._sync)
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)
        tb = self.tabs.tabBar()
        tb.setElideMode(Qt.ElideRight)
        tb.setExpanding(False)
        tb.setStyleSheet("QTabBar::tab { min-width: 70px; max-width: 170px; margin-right: 12px; }")
        lay.addWidget(self.tabs, 1)
        for key, fn in (("Ctrl+T", lambda: self.new_tab(leer=True)), ("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex())),
                        ("Ctrl+L", self._focus_addr)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self.files_lbl = lab = QLabel("Anhänge (hierher geladen – auf Buchung/Auftrag ziehen):")
        lab.setObjectName("hint")
        lay.addWidget(lab)
        self.files = _Files()
        self.files.setContextMenuPolicy(Qt.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self.file_menu)
        self.files.itemDoubleClicked.connect(lambda it: self.open_file(it.data(Qt.UserRole)))
        lay.addWidget(self.files)
        for f in sorted(download_dir().glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)[:15]:
            self._add_file(f, top=False)
        for x in (self.files, self.files_lbl):
            x.setVisible(self.files.count() > 0)      # ohne Anhänge mehr Platz für die Seite
        self.empty = QWidget()
        el = QVBoxLayout(self.empty)
        el.addStretch()
        t = QLabel("Noch kein Postfach. Füge deines hinzu (z. B. Outlook, GMX, Mail deiner Domain) oder öffne mit „+“ "
                   "einen Tab.")
        t.setWordWrap(True)
        t.setAlignment(Qt.AlignCenter)
        t.setObjectName("hint")
        el.addWidget(t)
        add = QPushButton("+ Postfach hinzufügen …")
        add.clicked.connect(self.add_account)
        el.addWidget(add, 0, Qt.AlignCenter)
        el.addStretch()
        self.n_fix = 0
        self.load_accounts()

    # ------------------------------------------------------------ Auf- und Zuklappen
    def toggle_fold(self):
        self.fold(not self.zu)

    def fold(self, zu):
        d = self.dock
        if d is None or zu == self.zu or (zu and d.isFloating()):
            return
        if zu:
            _st().setValue("mail/breite", d.width())
        self.zu = zu
        self.body.setVisible(not zu)
        self.handle.show_state(zu)
        if zu:
            self._title = QWidget()
            d.setTitleBarWidget(self._title)       # im Streifen ist kein Platz für die Titelleiste
            d.setMinimumWidth(HANDLE)
            d.setMaximumWidth(HANDLE)
        else:
            d.setTitleBarWidget(None)
            d.setMinimumWidth(0)
            d.setMaximumWidth(16777215)
            self.main.resizeDocks([d], [max(int(_st().value("mail/breite", 520)), 300)], Qt.Horizontal)
        _st().setValue("mail/zu", "1" if zu else "0")

    # ------------------------------------------------------------ Tabs
    def view(self):
        w = self.tabs.currentWidget()
        return w if w is not None and hasattr(w, "reload") else None

    def _make_view(self):
        v = self.View()
        p = self.Page(self.profile, v)
        p.panel = self
        v.setPage(p)
        v.urlChanged.connect(lambda *_: v is self.view() and self._sync())
        return v

    def new_tab(self, url=None, vorne=True, leer=False):
        v = self._make_view()
        i = self.tabs.addTab(v, "Neuer Tab")

        def title(t):
            k = self.tabs.indexOf(v)
            if k >= 0:
                self.tabs.setTabText(k, (t or "Neuer Tab").replace("&", "&&"))
                self.tabs.setTabToolTip(k, t)
        v.titleChanged.connect(title)
        v.iconChanged.connect(lambda ic: self.tabs.indexOf(v) >= 0 and self.tabs.setTabIcon(self.tabs.indexOf(v), ic))
        v.page().windowCloseRequested.connect(lambda: self.close_tab(self.tabs.indexOf(v)))
        if url:
            v.setUrl(QUrl(url))
        if vorne:
            self.tabs.setCurrentIndex(i)
        if leer:
            self._focus_addr()
        return v

    def close_tab(self, i):
        if i < self.n_fix or i >= self.tabs.count():       # Postfächer bleiben (entfernen über ⋯)
            return
        w = self.tabs.widget(i)
        if w is self.compose_view:
            self.compose_view = None
            self.cbar.done()
        self.tabs.removeTab(i)
        w.deleteLater()

    # ------------------------------------------------------------ Mail aus Quittly
    def compose(self, to, betreff, text, pdf=None, bcc=""):
        """Neue Mail im Webmail vorbereiten. False, wenn kein Postfach eingerichtet wurde."""
        if not accounts():
            self.add_account()
            if not accounts():
                return False
        acc = accounts()
        i = self.tabs.currentIndex()
        if i >= len(acc):
            i = int(_st().value("mail/letztes", 0) or 0)
        i = i if 0 <= i < len(acc) else 0
        _st().setValue("mail/letztes", i)
        url = compose_url(acc[i]["url"], to, betreff, text, bcc)
        if url:
            v = self.new_tab()
            v.setUrl(QUrl.fromEncoded(url.encode()))
        else:
            self.tabs.setCurrentIndex(i)
            v = self.tabs.widget(i)
        self.compose_view = v
        self.cbar.start(dict(to=to or "", betreff=betreff or "", text=text or "", pdf=pdf, bcc=bcc, bcc_da=bool(url and "&bcc=" in url)), bool(url))
        return True

    def _focus_addr(self):
        self.addr.setFocus()
        self.addr.selectAll()

    def go(self):
        url = to_url(self.addr.text())
        if url.isEmpty():
            return
        v = self.view() or self.new_tab()
        v.setUrl(url)
        v.setFocus()

    def _sync(self, *_):
        v = self.view()
        u = v.url().toString() if v else ""
        self.addr.setText("" if u == "about:blank" else u)
        self.addr.setCursorPosition(0)
        self.b_back.setEnabled(bool(v and v.history().canGoBack()))
        self.b_fwd.setEnabled(bool(v and v.history().canGoForward()))

    # ------------------------------------------------------------ Postfächer (feste Tabs links)
    def load_accounts(self):
        if self.compose_view is not None and self.tabs.indexOf(self.compose_view) < self.n_fix:
            self.compose_view = None
            self.cbar.done()
        for i in range(self.n_fix - 1, -1, -1):
            w = self.tabs.widget(i)
            self.tabs.removeTab(i)
            if w is not self.empty:
                w.deleteLater()
        acc = accounts()
        if acc:
            for i, a in enumerate(acc):
                v = self._make_view()
                v.setUrl(QUrl(a["url"]))
                self.tabs.insertTab(i, v, icon("mail", "#6b7280", 16), a["name"].replace("&", "&&"))
        else:
            self.tabs.insertTab(0, self.empty, icon("mail", "#6b7280", 16), "Mail")
        self.n_fix = max(len(acc), 1)
        tb = self.tabs.tabBar()
        for i in range(self.n_fix):
            for side in (tb.ButtonPosition.RightSide, tb.ButtonPosition.LeftSide):
                tb.setTabButton(i, side, None)
        self.tabs.setCurrentIndex(0)

    def add_account(self):
        d = AddDialog(self)
        if d.exec() and d.value()["url"]:
            save_accounts(accounts() + [d.value()])
            self.load_accounts()
            self.tabs.setCurrentIndex(self.n_fix - 1)

    def remove_account(self, i):
        acc = accounts()
        if not 0 <= i < len(acc):
            return
        if QMessageBox.question(self, "Postfach entfernen", f"„{acc[i]['name']}“ aus der Seitenleiste entfernen?"
                                ) == QMessageBox.Yes:
            del acc[i]
            save_accounts(acc)
            self.load_accounts()

    def reset_login(self):
        if QMessageBox.question(self, "Anmeldung zurücksetzen", "Alle gespeicherten Anmeldungen der Mail-Leiste "
                                "löschen? Danach musst du dich neu anmelden – hilft bei Anmeldefehlern.") != QMessageBox.Yes:
            return
        self.profile.cookieStore().deleteAllCookies()
        self.profile.clearHttpCache()
        self.load_accounts()

    def open_external(self):
        from PySide6.QtGui import QDesktopServices
        v = self.view()
        if v and v.url().toString() not in ("", "about:blank"):
            QDesktopServices.openUrl(v.url())

    # ------------------------------------------------------------ Anhänge
    def on_download(self, req):
        target = download_dir() / req.suggestedFileName()
        n = 2
        while target.exists():
            target = target.with_name(f"{Path(req.suggestedFileName()).stem} ({n}){target.suffix}")
            n += 1
        req.setDownloadDirectory(str(target.parent))
        req.setDownloadFileName(target.name)
        req.isFinishedChanged.connect(lambda r=req, t=target: r.isFinished() and self._add_file(t))
        req.accept()

    def _add_file(self, path, top=True):
        it = QListWidgetItem(icon("clip", "#6b7280", 16), Path(path).name)
        it.setData(Qt.UserRole, str(path))
        it.setToolTip(str(path))
        if top:
            self.files.insertItem(0, it)
            self.files.show()
            self.files_lbl.show()
            self.main.statusBar().showMessage(f"Anhang gespeichert: {Path(path).name} – in der Mail-Leiste unten "
                                              "auf eine Buchung oder einen Auftrag ziehen", 8000)
        else:
            self.files.addItem(it)

    def file_menu(self, pos):
        it = self.files.itemAt(pos)
        if not it:
            return
        p = it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("Öffnen", lambda: self.open_file(p))
        m.addAction("Importieren (Beleg / Kontoauszug) …", lambda: self.main.import_any([p]))
        m.addAction("Im Ordner zeigen", lambda: self.open_file(str(Path(p).parent)))
        m.exec(self.files.viewport().mapToGlobal(pos))

    @staticmethod
    def open_file(p):
        from .dialogs import open_file
        open_file(p)


def compose(main, to, betreff, text, pdf=None, bcc=""):
    """E-Mail im Browser rechts vorbereiten (öffnet bzw. klappt ihn bei Bedarf auf)."""
    dock = getattr(main, "_mail_dock", None)
    if dock is None or not dock.isVisible() or dock.widget().zu:
        toggle(main)
        dock = getattr(main, "_mail_dock", None)
    if dock is None or not dock.widget().compose(to, betreff, text, pdf, bcc):
        return False

    def offen():               # solange ein Fenster davor offen ist, ist der Browser gesperrt
        if QApplication.activeModalWidget() is not None:
            QMessageBox.information(QApplication.activeModalWidget(), "E-Mail vorbereitet", "Die E-Mail wartet rechts im "
                                    "Browser. Schließe dieses Fenster, um sie dort abzuschicken.")
    QTimer.singleShot(400, main, offen)
    return True


def toggle(main):
    """Seitenleiste öffnen, auf- oder zuklappen (wird beim ersten Mal erzeugt – die Browser-Komponente lädt erst dann)."""
    dock = getattr(main, "_mail_dock", None)
    if dock is None:
        try:
            panel = MailPanel(main)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(main, "Mail", f"Die Mail-Leiste konnte nicht gestartet werden:\n{e}")
            return
        dock = QDockWidget("Mail", main)
        dock.setObjectName("mailDock")
        dock.setWidget(panel)
        dock.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable |
                         QDockWidget.DockWidgetFloatable)
        main.addDockWidget(Qt.RightDockWidgetArea, dock)
        main.resizeDocks([dock], [int(_st().value("mail/breite", 520))], Qt.Horizontal)
        panel.dock = dock
        dock.visibilityChanged.connect(lambda vis: vis or panel.zu or _st().setValue("mail/breite", dock.width()))
        dock.topLevelChanged.connect(lambda frei: panel.handle.setVisible(not frei))
        main._mail_dock = dock
        dock.show()
        return
    panel = dock.widget()
    if not dock.isVisible():            # über das X geschlossen → wieder offen zeigen
        dock.show()
        panel.fold(False)
    elif dock.isFloating():
        dock.hide()
    else:
        panel.toggle_fold()
