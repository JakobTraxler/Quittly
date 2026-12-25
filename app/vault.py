"""Kleiner Passwort-Tresor (Einstellungen → Passwörter): Name, Link, Benutzer, Passwort, Notiz.
Verschlüsselt mit einem Master-Passwort (scrypt + Fernet/AES). Ohne Master-Passwort ist der Inhalt – auch in
Sicherungen und im OneDrive – nicht lesbar. Vergessenes Master-Passwort = Einträge verloren."""
import base64
import json
import os
import secrets
import string

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .icons import push, search_icon

AUTO_LOCK_MIN = 5
CLIPBOARD_SEC = 30


class VaultError(Exception):
    pass


def _kdf(password, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    k = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode("utf-8"))
    return base64.urlsafe_b64encode(k)


def _fernet(key):
    from cryptography.fernet import Fernet
    return Fernet(key)


def exists(db):
    return bool(db.setting("tresor"))


def create(db, password):
    salt = os.urandom(16)
    key = _kdf(password, salt)
    blob = {"v": 1, "salt": base64.b64encode(salt).decode(), "data": _fernet(key).encrypt(b"[]").decode()}
    db.set_setting("tresor", json.dumps(blob))
    return key


def unlock(db, password):
    from cryptography.fernet import InvalidToken
    blob = json.loads(db.setting("tresor") or "{}")
    key = _kdf(password, base64.b64decode(blob["salt"]))
    try:
        entries = json.loads(_fernet(key).decrypt(blob["data"].encode()).decode())
    except InvalidToken:
        raise VaultError("Falsches Master-Passwort.")
    return key, entries


def store(db, key, entries):
    blob = json.loads(db.setting("tresor") or "{}")
    blob["data"] = _fernet(key).encrypt(json.dumps(entries, ensure_ascii=False).encode()).decode()
    db.set_setting("tresor", json.dumps(blob))


def change_password(db, key, entries, new_password):
    salt = os.urandom(16)
    nkey = _kdf(new_password, salt)
    blob = {"v": 1, "salt": base64.b64encode(salt).decode(),
            "data": _fernet(nkey).encrypt(json.dumps(entries, ensure_ascii=False).encode()).decode()}
    db.set_setting("tresor", json.dumps(blob))
    return nkey


def generate(n=18):
    alpha = string.ascii_letters + string.digits + "!#%+-_=?"
    while True:
        p = "".join(secrets.choice(alpha) for _ in range(n))
        if any(c.isdigit() for c in p) and any(c.isupper() for c in p) and any(c in "!#%+-_=?" for c in p):
            return p


# ---------------------------------------------------------------- Oberfläche
class EntryDialog(QDialog):
    def __init__(self, entry=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Eintrag bearbeiten" if entry else "Neuer Eintrag")
        self.resize(520, 340)
        e = entry or {}
        f = QFormLayout(self)
        self.name = QLineEdit(e.get("name", ""))
        self.name.setPlaceholderText("z. B. Instagram, Outlook, Galerie-Anbieter")
        self.link = QLineEdit(e.get("link", ""))
        self.link.setPlaceholderText("https://…")
        self.user = QLineEdit(e.get("user", ""))
        self.pw = QLineEdit(e.get("pw", ""))
        self.pw.setEchoMode(QLineEdit.Password)
        pr = QHBoxLayout()
        pr.addWidget(self.pw, 1)
        show = push("anzeigen")
        show.setCheckable(True)
        show.setFixedWidth(36)
        show.toggled.connect(lambda on: self.pw.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        gen = QPushButton("Erzeugen")
        gen.setToolTip("Sicheres Zufallspasswort erzeugen")
        gen.clicked.connect(lambda: (self.pw.setText(generate()), show.setChecked(True)))
        pr.addWidget(show)
        pr.addWidget(gen)
        self.notiz = QPlainTextEdit(e.get("notiz", ""))
        self.notiz.setMaximumHeight(80)
        f.addRow("Name *", self.name)
        f.addRow("Link", self.link)
        f.addRow("Benutzer / E-Mail", self.user)
        f.addRow("Passwort", pr)
        f.addRow("Notiz", self.notiz)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Speichern")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.ok)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def ok(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, "Name fehlt", "Bitte einen Namen eingeben.")
            return
        self.accept()

    def value(self):
        return {"name": self.name.text().strip(), "link": self.link.text().strip(), "user": self.user.text().strip(),
                "pw": self.pw.text(), "notiz": self.notiz.toPlainText().strip()}


class VaultPage(QWidget):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.key = None
        self.entries = []
        lay = QVBoxLayout(self)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        # 1) einrichten
        setup = QWidget()
        sl = QFormLayout(setup)
        intro = QLabel("<h3>Passwort-Tresor einrichten</h3>Für deine Geschäfts-Zugänge (Instagram, E-Mail, "
                         "Galerie, Shop …). Alles wird mit einem <b>Master-Passwort</b> verschlüsselt – auch in "
                         "Sicherungen und im OneDrive ist es ohne dieses Passwort nicht lesbar.")
        intro.setWordWrap(True)
        sl.addRow(intro)
        warn = QLabel("<b>Wichtig:</b> Vergisst du das Master-Passwort, sind die Einträge weg – niemand kann sie "
                      "wiederherstellen. Für sehr viele Passwörter ist ein eigener Passwort-Manager (z. B. Bitwarden) "
                      "die bessere Wahl.")
        warn.setWordWrap(True)
        warn.setObjectName("bannerDraft")
        sl.addRow(warn)
        self.new1 = QLineEdit()
        self.new2 = QLineEdit()
        for w in (self.new1, self.new2):
            w.setEchoMode(QLineEdit.Password)
            w.setMaximumWidth(320)
        sl.addRow("Master-Passwort", self.new1)
        sl.addRow("Wiederholen", self.new2)
        b = QPushButton("Tresor anlegen")
        b.setObjectName("primary")
        b.clicked.connect(self.do_create)
        sl.addRow("", b)
        self.stack.addWidget(setup)

        # 2) gesperrt
        locked = QWidget()
        ll = QVBoxLayout(locked)
        ll.addStretch()
        t = QLabel("<h3>Tresor gesperrt</h3>Master-Passwort eingeben:")
        t.setAlignment(Qt.AlignCenter)
        ll.addWidget(t)
        row = QHBoxLayout()
        row.addStretch()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setMinimumWidth(280)
        self.pw.returnPressed.connect(self.do_unlock)
        row.addWidget(self.pw)
        ub = QPushButton("Entsperren")
        ub.setObjectName("primary")
        ub.clicked.connect(self.do_unlock)
        row.addWidget(ub)
        row.addStretch()
        ll.addLayout(row)
        self.err = QLabel("")
        self.err.setAlignment(Qt.AlignCenter)
        self.err.setStyleSheet("color:#b91c1c")
        ll.addWidget(self.err)
        ll.addStretch()
        self.stack.addWidget(locked)

        # 3) offen
        opened = QWidget()
        ol = QVBoxLayout(opened)
        bar = QHBoxLayout()
        for text, fn, kind in (("+ Neu", self.add, "primary"), ("Bearbeiten", self.edit, ""),
                               ("Löschen", self.delete, "danger"), ("Link öffnen", self.open_link, ""),
                               ("Benutzer kopieren", lambda: self.copy("user"), ""),
                               ("Passwort kopieren", lambda: self.copy("pw"), "")):
            b = QPushButton(text)
            if kind:
                b.setObjectName(kind)
            b.clicked.connect(fn)
            bar.addWidget(b)
        self._knoepfe = [bar.itemAt(i).widget() for i in range(bar.count())]
        bar.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Suchen …")
        search_icon(self.search)
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(220)
        self.search.textChanged.connect(self.fill)
        bar.addWidget(self.search)
        cpw = QPushButton("Master-Passwort ändern …")
        cpw.clicked.connect(self.change_master)
        bar.addWidget(cpw)
        lk = push("schloss", "Sperren")
        lk.clicked.connect(self.lock)
        bar.addWidget(lk)
        ol.addLayout(bar)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Name", "Link", "Benutzer", "Passwort", "Notiz"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        for c, w in ((0, 180), (1, 230), (2, 200), (3, 120)):
            self.table.setColumnWidth(c, w)
        self.table.doubleClicked.connect(self.edit)
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.table, *self._knoepfe)
        ol.addWidget(self.table, 1)
        self.info = QLabel(f"Sperrt sich nach {AUTO_LOCK_MIN} Minuten ohne Nutzung. Kopierte Passwörter werden nach "
                           f"{CLIPBOARD_SEC} Sekunden aus der Zwischenablage gelöscht.")
        self.info.setObjectName("hint")
        ol.addWidget(self.info)
        self.stack.addWidget(opened)

        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.setInterval(AUTO_LOCK_MIN * 60 * 1000)
        self.idle.timeout.connect(self.lock)
        self.show_state()

    # ------------------------------------------------------------ Zustand
    def show_state(self):
        if not exists(self.db):
            self.stack.setCurrentIndex(0)
        elif self.key is None:
            self.stack.setCurrentIndex(1)
            self.pw.setFocus()
        else:
            self.stack.setCurrentIndex(2)
            self.fill()

    def touch(self):
        if self.key is not None:
            self.idle.start()

    def do_create(self):
        a, b = self.new1.text(), self.new2.text()
        if len(a) < 8:
            QMessageBox.warning(self, "Zu kurz", "Bitte mindestens 8 Zeichen – ein Satz ist leichter zu merken und "
                                "trotzdem sicher (z. B. „Mein Hund heißt Bello 2019“).")
            return
        if a != b:
            QMessageBox.warning(self, "Stimmt nicht überein", "Die beiden Eingaben sind verschieden.")
            return
        self.key = create(self.db, a)
        self.entries = []
        self.new1.clear()
        self.new2.clear()
        self.touch()
        self.show_state()

    def do_unlock(self):
        try:
            self.key, self.entries = unlock(self.db, self.pw.text())
        except VaultError as e:
            self.err.setText(str(e))
            self.pw.selectAll()
            return
        except Exception as e:  # noqa: BLE001
            self.err.setText(f"Tresor konnte nicht geöffnet werden ({type(e).__name__}).")
            return
        self.pw.clear()
        self.err.setText("")
        self.touch()
        self.show_state()

    def lock(self):
        self.key = None
        self.entries = []
        self.table.setRowCount(0)
        self.idle.stop()
        self.show_state()

    # ------------------------------------------------------------ Liste
    def fill(self):
        q = self.search.text().strip().lower()
        self.table.setRowCount(0)
        for i, e in enumerate(sorted(range(len(self.entries)), key=lambda k: self.entries[k]["name"].lower())):
            x = self.entries[e]
            if q and q not in f"{x['name']} {x.get('link', '')} {x.get('user', '')} {x.get('notiz', '')}".lower():
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)
            vals = [x["name"], x.get("link", ""), x.get("user", ""), "••••••••" if x.get("pw") else "",
                    x.get("notiz", "").replace("\n", " ")]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setData(Qt.UserRole, e)
                self.table.setItem(r, c, it)

    def _sel(self):
        r = self.table.currentRow()
        if r < 0 or not self.table.item(r, 0):
            return None
        return self.table.item(r, 0).data(Qt.UserRole)

    def _save(self):
        store(self.db, self.key, self.entries)
        self.fill()
        self.touch()

    def add(self):
        self.touch()
        d = EntryDialog(None, self)
        if d.exec():
            self.entries.append(d.value())
            self._save()

    def edit(self, *_):
        i = self._sel()
        if i is None:
            return
        self.touch()
        d = EntryDialog(self.entries[i], self)
        if d.exec():
            self.entries[i] = d.value()
            self._save()

    def delete(self):
        i = self._sel()
        if i is None:
            return
        if QMessageBox.question(self, "Löschen?", f"„{self.entries[i]['name']}“ löschen?") == QMessageBox.Yes:
            del self.entries[i]
            self._save()

    def open_link(self):
        i = self._sel()
        if i is None or not self.entries[i].get("link"):
            return
        url = self.entries[i]["link"]
        if "://" not in url:
            url = "https://" + url
        QDesktopServices.openUrl(QUrl(url))
        self.touch()

    def copy(self, field):
        i = self._sel()
        if i is None:
            return
        val = self.entries[i].get(field, "")
        cb = QGuiApplication.clipboard()
        cb.setText(val)
        self.touch()
        if field == "pw":
            self.info.setText(f"Passwort kopiert – wird in {CLIPBOARD_SEC} Sekunden aus der Zwischenablage gelöscht.")
            QTimer.singleShot(CLIPBOARD_SEC * 1000, lambda v=val: cb.text() == v and cb.clear())

    def change_master(self):
        from PySide6.QtWidgets import QInputDialog
        a, ok = QInputDialog.getText(self, "Master-Passwort ändern", "Neues Master-Passwort (mind. 8 Zeichen):",
                                     QLineEdit.Password)
        if not ok:
            return
        b, ok = QInputDialog.getText(self, "Master-Passwort ändern", "Bitte wiederholen:", QLineEdit.Password)
        if not ok:
            return
        if len(a) < 8 or a != b:
            QMessageBox.warning(self, "Nicht geändert", "Zu kurz oder die Eingaben sind verschieden.")
            return
        self.key = change_password(self.db, self.key, self.entries, a)
        QMessageBox.information(self, "Geändert", "Das Master-Passwort wurde geändert.")
        self.touch()
