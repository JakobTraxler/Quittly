"""Mail-Seitenleiste: dein Webmail (Outlook, GMX, web.de, Mail deiner Domain …) rechts neben Quittly –
mehrere Postfächer als Reiter, angemeldet bleiben, Anhänge landen in einer Liste, aus der man sie direkt auf
Buchungen oder Aufträge ziehen kann. Gmail lässt die Anmeldung in eingebauten Browsern meist nicht zu."""
import json
from pathlib import Path

from PySide6.QtCore import QMimeData, QSettings, QStandardPaths, Qt, QUrl
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QDockWidget, QFormLayout, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
                               QTabWidget, QToolButton, QVBoxLayout, QWidget, QComboBox)

from .icons import icon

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


def _page_class():
    """QWebEnginePage, die Popups (z. B. Microsoft-Anmeldung) im selben Profil öffnet – sonst gehen die Anmelde-
    Cookies verloren („contextID … did not have a matching cookie“)."""
    from PySide6.QtWebEngineCore import QWebEnginePage

    class MailPage(QWebEnginePage):
        popups = []

        def createWindow(self, _type):
            from PySide6.QtWebEngineWidgets import QWebEngineView
            view = QWebEngineView()
            page = MailPage(self.profile(), view)
            view.setPage(page)
            dlg = QDialog(self.view().window() if self.view() else None)
            dlg.setWindowTitle("Anmeldung")
            dlg.resize(560, 720)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(view)
            page.windowCloseRequested.connect(dlg.close)
            dlg.finished.connect(lambda *_: (MailPage.popups.remove(dlg) if dlg in MailPage.popups else None,
                                             self.triggerAction(QWebEnginePage.Reload)))
            MailPage.popups.append(dlg)
            dlg.show()
            return page
    return MailPage


class MailPanel(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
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
        self.profile.downloadRequested.connect(self.on_download)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        bar = QHBoxLayout()
        bar.setContentsMargins(4, 4, 4, 0)
        add = QPushButton("+ Postfach")
        add.clicked.connect(self.add_account)
        bar.addWidget(add)
        for text, tip, fn in (("⟲", "Neu laden", lambda: self.view() and self.view().reload()),
                              ("←", "Zurück", lambda: self.view() and self.view().back())):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        rs = QToolButton()
        rs.setText("⋯")
        rs.setPopupMode(QToolButton.InstantPopup)
        rm = QMenu(rs)
        rm.addAction("Anmeldung zurücksetzen (Cookies löschen)", self.reset_login)
        rm.addAction("Im normalen Browser öffnen", self.open_external)
        rs.setMenu(rm)
        bar.addWidget(rs)
        lay.addLayout(bar)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.remove_account)
        self.tabs.setDocumentMode(True)
        lay.addWidget(self.tabs, 1)
        lab = QLabel("Anhänge (hierher geladen – auf Buchung/Auftrag ziehen):")
        lab.setObjectName("hint")
        lay.addWidget(lab)
        self.files = _Files()
        self.files.setContextMenuPolicy(Qt.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self.file_menu)
        self.files.itemDoubleClicked.connect(lambda it: self.open_file(it.data(Qt.UserRole)))
        lay.addWidget(self.files)
        for f in sorted(download_dir().glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)[:15]:
            self._add_file(f, top=False)
        self.empty = QLabel("Noch kein Postfach – „+ Postfach“ (z. B. Outlook, GMX, Mail deiner Domain).")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("hint")
        self.load_accounts()

    # ------------------------------------------------------------ Postfächer
    def view(self):
        return self.tabs.currentWidget() if self.tabs.count() and hasattr(self.tabs.currentWidget(), "reload") else None

    def load_accounts(self):
        from PySide6.QtWebEngineWidgets import QWebEngineView
        Page = _page_class()
        self.tabs.clear()
        acc = accounts()
        for a in acc:
            v = QWebEngineView()
            v.setPage(Page(self.profile, v))
            v.setUrl(QUrl(a["url"]))
            self.tabs.addTab(v, a["name"])
        if not acc:
            self.tabs.addTab(self.empty, "Mail")
            self.tabs.tabBar().setTabButton(0, self.tabs.tabBar().ButtonPosition.RightSide, None)

    def add_account(self):
        d = AddDialog(self)
        if d.exec() and d.value()["url"]:
            save_accounts(accounts() + [d.value()])
            self.load_accounts()
            self.tabs.setCurrentIndex(self.tabs.count() - 1)

    def remove_account(self, i):
        acc = accounts()
        if i >= len(acc):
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
        if v:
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


def toggle(main):
    """Seitenleiste ein-/ausblenden (wird beim ersten Mal erzeugt – die Browser-Komponente lädt erst dann)."""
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
        dock.visibilityChanged.connect(lambda vis: vis or _st().setValue("mail/breite", dock.width()))
        main._mail_dock = dock
        dock.show()
        return
    dock.setVisible(not dock.isVisible())
