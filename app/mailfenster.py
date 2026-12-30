"""Das eine E-Mail-Fenster für alles, was Quittly verschickt. Oben An und Kopie, dann Anlass, Betreff und Text.
Ist die KI eingerichtet, schreibt sie auf Knopfdruck einen Vorschlag, den man übernimmt oder nicht. Gesendet wird nie von selbst:
Quittly öffnet einen Entwurf im Mailprogramm oder im Browser."""
import html
import re
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QSplitter, QTextEdit, QVBoxLayout,
                               QWidget)

from . import docops, rechtschreibung
from .docops import ANLAESSE
from .icons import icon, rich


class _Sig(QObject):
    fertig = Signal(int, object)
    gelesen = Signal(int, object)


class MailFenster(QDialog):
    def __init__(self, db, parent=None, art="frei", doc=None, contact=None, job=None, attachment=None, reminder=False,
                 to=None, betreff=None, text=None, titel=None):
        """betreff/text: fertige Vorgabe (z. B. Fragebogen), titel: Name dafür in der Auswahl."""
        super().__init__(parent)
        self.db, self.d, self.job, self.attachment, self.reminder = db, doc, job, attachment, reminder
        self.c = contact or (docops._customer(db, doc) if doc else None)
        self.fest = (titel or "Vorbereitete Mail", betreff or "", text) if text is not None else None
        self.nr, self.faden, self.sig = 0, None, _Sig(self)
        self.sig.fertig.connect(self._vorschlag_da)
        self.sig.gelesen.connect(self._korrektur_da)
        self.kor = None                              # gerade gezeigte Korrektur: (Betreff, Text) vorher und neuer Betreff
        self.kind = docops.mail_kind(doc, reminder) if doc else "eigen" if self.fest else art
        self.gesendet = False
        name = {"rechnung": "Rechnung", "angebot": "Angebot", "mahnung": "Zahlungserinnerung"}.get(self.kind)
        self.setWindowTitle(f"E-Mail – {name} {doc['nummer'] or ''}".strip() if name else "E-Mail")
        self.resize(900, 640)
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.to = QLineEdit((docops.customer_email(db, doc) if doc else (self.c["email"] if self.c else "") or "") if to is None else to)
        self.to.setPlaceholderText("E-Mail-Adresse des Kunden")
        f.addRow("An", self.to)
        kr = QHBoxLayout()
        self.kopie = QCheckBox("Kopie an mich")
        self.kopie.setToolTip("Du bekommst dieselbe Mail als Blindkopie (BCC). Der Kunde sieht das nicht.")
        self.kopie_an = QLineEdit(docops.kopie_adresse(db))
        self.kopie_an.setPlaceholderText("deine E-Mail-Adresse")
        self.kopie.setChecked(db.setting("mail_kopie", "0") == "1")
        self.kopie_an.setEnabled(self.kopie.isChecked())
        self.kopie.toggled.connect(self.kopie_an.setEnabled)
        kr.addWidget(self.kopie)
        kr.addWidget(self.kopie_an, 1)
        f.addRow("", kr)
        self.anlass = QComboBox()
        for k, n in ANLAESSE:
            if k in ("rechnung", "angebot", "mahnung") and (not doc or k != self.kind):
                continue
            if doc and k in ("termin", "galerie"):
                continue
            self.anlass.addItem(n, k)
            grund = "" if k not in ("termin", "galerie") else docops.anlass_fehlt(k, job)
            if grund:
                it = self.anlass.model().item(self.anlass.count() - 1)
                it.setEnabled(False)
                it.setToolTip(grund)
                self.anlass.setItemText(self.anlass.count() - 1, f"{n} ({grund})")
        if self.fest:
            self.anlass.insertItem(0, self.fest[0], "eigen")
        self.anlass.setCurrentIndex(max(self.anlass.findData(self.kind), 0))
        self.anlass.currentIndexChanged.connect(self._anlass)
        f.addRow("Worum geht es?", self.anlass)
        self.betreff = QLineEdit()
        f.addRow("Betreff", self.betreff)
        self.b_hint = QLabel()                       # einzeilige Felder können nichts unterringeln, daher als Hinweis darunter
        self.b_hint.setObjectName("hint")
        self.b_hint.hide()
        f.addRow("", self.b_hint)
        lay.addLayout(f)
        # Text, rechts daneben (nur wenn gewünscht) der Vorschlag der KI
        self.teiler = QSplitter(Qt.Horizontal)
        self.text = QPlainTextEdit()
        self.text.setTabChangesFocus(True)
        self.pruefer = rechtschreibung.Pruefer(self.text, db)
        self.pruefer.neu.connect(self._betreff_pruefen)
        self.betreff.textChanged.connect(self._betreff_pruefen)
        self.teiler.addWidget(self.text)
        self.rechts = QFrame()
        self.rechts.setObjectName("infoCard")
        rl = QVBoxLayout(self.rechts)
        rl.setContentsMargins(12, 10, 12, 10)
        self.r_titel = QLabel()
        self.r_titel.setWordWrap(True)
        rl.addWidget(self.r_titel)
        self.vor = QPlainTextEdit()
        self.vor.setReadOnly(True)
        rl.addWidget(self.vor, 1)
        kn = QHBoxLayout()
        self.b_nimm = QPushButton("← Übernehmen")
        self.b_nimm.setObjectName("primary")
        self.b_nimm.setToolTip("Ersetzt deinen Text links. Mit Strg+Z holst du ihn zurück.")
        self.b_nimm.clicked.connect(self.uebernehmen)
        self.b_neu = QPushButton("Anderer Vorschlag")
        self.b_neu.clicked.connect(lambda: self.vorschlagen(anders=True))
        kn.addWidget(self.b_nimm)
        kn.addWidget(self.b_neu)
        kn.addStretch()
        rl.addLayout(kn)
        self.rechts.hide()
        self.teiler.addWidget(self.rechts)
        self.teiler.setChildrenCollapsible(False)
        lay.addWidget(self.teiler, 1)
        lay.addWidget(self._ki_zeile())
        lay.addWidget(self.ki_status)
        if doc:
            att = Path(attachment) if attachment else docops.pdf_target(db, doc)
            lay.addWidget(QLabel(rich("clip", "Anhang: " + att.name)))
        elif attachment:
            lay.addWidget(QLabel(rich("clip", "Anhang: " + Path(attachment).name)))
        self.save_c = QCheckBox("Diesen Text als neue Vorlage speichern")
        self.save_c.setToolTip("Namen, Nummer, Betrag und Datum werden dabei wieder zu Platzhaltern.")
        zeile = QHBoxLayout()
        zeile.addWidget(self.save_c)
        zeile.addStretch()
        self.b_kor = QPushButton("Mit KI korrekturlesen")
        self.b_kor.setIcon(icon("idee", "#7c3aed", 16))
        self.b_kor.setAutoDefault(False)
        self.b_kor.setToolTip("Prüft Rechtschreibung, Grammatik und Beistriche in Betreff und Text. Dein Text ändert sich erst mit „Übernehmen“.")
        self.b_kor.clicked.connect(lambda: self.korrekturlesen())
        zeile.addWidget(self.b_kor)
        lay.addLayout(zeile)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        # zwei Wege – der zuletzt benutzte ist hervorgehoben
        for weg, n, ic in (("programm", "Im Mailprogramm öffnen", "mail"), ("browser", "Im Browser rechts öffnen", "system")):
            haupt = weg == docops.mail_weg()
            b = bb.addButton(n, QDialogButtonBox.ActionRole)
            b.setIcon(icon(ic, "#ffffff" if haupt else "#374151", 16))
            b.setToolTip("Outlook, Apple Mail oder dein Standard-Mailprogramm" if weg == "programm" else
                         "Dein Webmail in Quittly – kein Mailprogramm nötig")
            if haupt:
                b.setObjectName("primary")
                b.setDefault(True)
            b.clicked.connect(lambda _=0, w=weg: self.go(w))
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fuellen()

    # ------------------------------------------------------------ Anlass und Vorlage
    def _werte(self):
        return docops.anlass_werte(self.db, self.d, self.c, self.job, self.reminder)

    def _vorlage(self, k):
        if k == "eigen":
            return self.fest[1], self.fest[2]
        return docops.anlass_text(self.db, k, self._werte(), self.d)

    def _fuellen(self):
        k = self.anlass.currentData()
        self.kind = k
        b, t = self._vorlage(k)
        self.betreff.setText(b)
        self.text.setPlainText(t)
        self._war = t
        self.save_c.setChecked(False)
        self.save_c.setVisible(k not in ("eigen", "frei"))
        self.rechts.hide()
        self._ki_zeigen()

    def _anlass(self, *_):
        if self.text.toPlainText().strip() not in ("", self._war.strip()) and QMessageBox.question(
                self, "Text ersetzen?", "Du hast den Text schon geändert. Soll er durch die neue Vorlage ersetzt werden?") != QMessageBox.Yes:
            self.anlass.blockSignals(True)
            self.anlass.setCurrentIndex(self.anlass.findData(self.kind))
            self.anlass.blockSignals(False)
            return
        self._abbrechen()
        self._fuellen()

    # ------------------------------------------------------------ KI
    def _ki_zeile(self):
        self.ki_box = QFrame()
        self.ki_box.setObjectName("infoCard")
        self.ki_box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        v = QVBoxLayout(self.ki_box)
        v.setContentsMargins(12, 10, 12, 10)
        z = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icon("idee", "#7c3aed", 18).pixmap(18, 18))
        z.addWidget(ic)
        self.wunsch = QLineEdit()
        self.wunsch.setPlaceholderText("Was soll noch rein? z. B. Anfahrt ist gratis, freue mich auf die Hochzeit")
        self.wunsch.returnPressed.connect(self.vorschlagen)
        z.addWidget(self.wunsch, 1)
        self.du = QComboBox()
        self.du.addItem("Sie", "sie")
        self.du.addItem("Du", "du")
        self.du.addItem("Ihr / Euch", "ihr")
        self.du.setToolTip("Anrede im Vorschlag. Quittly merkt sie sich pro Kunde.")
        self.art = QComboBox()
        for n, k in (("kürzer", "kurz"), ("normal", "normal"), ("herzlicher", "herzlich")):
            self.art.addItem(n, k)
        self.art.setToolTip("Ton im Vorschlag. Quittly merkt ihn sich pro Kunde.")
        ton = docops.mail_ton(self.db, self.c)
        self.du.setCurrentIndex(max(self.du.findData(ton[0]), 0))
        self.art.setCurrentIndex(max(self.art.findData(ton[1]), 0))
        self.b_ki = QPushButton("Vorschlag schreiben")
        self.b_ki.setAutoDefault(False)
        self.b_ki.clicked.connect(lambda: self.vorschlagen())
        for w in (self.du, self.art, self.b_ki):
            z.addWidget(w)
        v.addLayout(z)
        s = QHBoxLayout()
        self.ki_lbl = QLabel()
        self.ki_lbl.setObjectName("hint")
        self.ki_lbl.setWordWrap(True)
        self.ki_bar = QProgressBar()
        self.ki_bar.setRange(0, 0)
        self.ki_bar.setTextVisible(False)
        self.ki_bar.setFixedWidth(140)
        self.b_stop = QPushButton("Abbrechen")
        self.b_stop.setAutoDefault(False)
        self.b_stop.clicked.connect(self._abbrechen)
        s.addWidget(self.ki_lbl, 1)
        s.addWidget(self.ki_bar)
        s.addWidget(self.b_stop)
        self.ki_status = QWidget()
        s.setContentsMargins(0, 0, 0, 0)
        self.ki_status.setLayout(s)
        self.ki_status.hide()
        return self.ki_box

    def _ki_zeigen(self):
        from . import ki as KI
        self.ki_box.setVisible(KI.aktiv() and self.kind not in ("mahnung", "eigen"))        # Mahnungen: nur der feste Text
        self.b_kor.setVisible(KI.aktiv())
        self.ki_status.hide()

    def _sage(self, t, laeuft=False):
        self.ki_lbl.setText(t)
        self.ki_bar.setVisible(laeuft)
        self.b_stop.setVisible(laeuft)
        self.ki_status.setVisible(bool(t))
        for b in (self.b_ki, self.b_neu, self.b_kor):
            b.setEnabled(not laeuft)

    def vorschlagen(self, anders=False):
        from . import ki as KI
        if self.faden is not None or not self.ki_box.isVisibleTo(self):
            return
        self.nr += 1
        nr = self.nr
        docops.set_mail_ton(self.db, self.c, self.du.currentData(), self.art.currentData())
        w = self._werte()
        a = dict(art=self.kind, anlass=self.anlass.currentText(), du=self.du.currentData(), ton=self.art.currentData(), wunsch=self.wunsch.text().strip(),
                 muss=[p for p in docops.PFLICHT.get(self.kind, ()) if w.get(p)], was=docops.anlass_info(self.d, self.job),
                 beispiele=self.db.setting("mail_beispiele", ""), anders=anders or bool(self.vor.toPlainText()))

        def lauf():
            try:
                e = KI.mail_schreiben(a, lambda: nr == self.nr)
            except Exception as x:  # noqa: BLE001
                e = x
            try:
                self.sig.fertig.emit(nr, e)
            except RuntimeError:
                pass
        self.faden = threading.Thread(target=lauf, daemon=True)
        self._sage("Die KI schreibt … Dein Text links bleibt, wie er ist.", True)
        self.faden.start()

    def _vorschlag_da(self, nr, e):
        if nr != self.nr:
            return
        self.faden = None
        if isinstance(e, Exception):
            self._sage(f"{e} Dein Text ist unverändert.")
            return
        self._sage("")
        w = self._werte()
        self.kor = None
        self._rechts(docops.mail_rahmen(self.db, self.c, w, docops._replace(e, w), self.du.currentData(), self.art.currentData()),
                     "<b>Vorschlag der KI</b>")

    def _rechts(self, text, titel, stellen=()):
        self.vor.setPlainText(text)
        self.r_titel.setText(titel)
        self.b_neu.setVisible(self.kor is None)
        gelb, sel = QTextCharFormat(), []
        gelb.setBackground(QColor(253, 224, 71, 130))
        for a, e in stellen:
            s = QTextEdit.ExtraSelection()
            s.cursor = QTextCursor(self.vor.document())
            s.cursor.setPosition(min(a, len(text)))
            s.cursor.setPosition(min(e, len(text)), QTextCursor.KeepAnchor)
            s.format = gelb
            sel.append(s)
        self.vor.setExtraSelections(sel)
        neu = not self.rechts.isVisible()
        self.rechts.show()
        if neu:
            self.teiler.setSizes([500, 500])

    # ------------------------------------------------------------ Rechtschreibung
    def _betreff_pruefen(self, *_):
        w = list(dict.fromkeys(x[2] for x in self.pruefer.falsche(self.betreff.text())))
        self.b_hint.setText("Bitte prüfen: " + ", ".join(f"„{x}“" for x in w[:5]))
        self.b_hint.setVisible(bool(w))

    def korrekturlesen(self):
        from . import ki as KI
        if self.faden is not None or not self.text.toPlainText().strip():
            return
        self.nr += 1
        nr, b, t = self.nr, self.betreff.text(), self.text.toPlainText()
        namen = rechtschreibung.namen(self.db) | rechtschreibung.eigene(self.db)

        def lauf():
            try:
                # Betreff und Text in einem Zug: die erste Zeile ist der Betreff
                neu, stellen = KI.korrekturlesen((b.strip() or "–") + "\n\n" + t, namen, lambda: nr == self.nr)
                e = (b, t, neu, stellen)
            except Exception as x:  # noqa: BLE001
                e = x
            try:
                self.sig.gelesen.emit(nr, e)
            except RuntimeError:
                pass
        self.faden = threading.Thread(target=lauf, daemon=True)
        self._sage("Die KI liest Korrektur … Dein Text bleibt, wie er ist.", True)
        self.faden.start()

    def _korrektur_da(self, nr, e):
        if nr != self.nr:
            return
        self.faden = None
        if isinstance(e, Exception):
            self._sage(f"{e} Dein Text ist unverändert.")
            return
        b, t, neu, stellen = e
        kopf, _, text = neu.partition("\n\n")
        kopf = b.strip() if not b.strip() else kopf.strip()
        if text == t and kopf == b.strip():
            self.rechts.hide()
            self._sage("Die KI hat keine Fehler gefunden.")
            return
        self._sage("")
        ab = len(neu) - len(text)
        self.kor = (b, t, kopf)
        n = len(stellen)
        self._rechts(text, f"<b>Korrigiert von der KI</b> · {n} {'Stelle' if n == 1 else 'Stellen'}, gelb markiert"
                     + (f"<br>Betreff: <b>{html.escape(kopf)}</b>" if kopf != b.strip() else ""),
                     [(max(x - ab, 0), y - ab) for x, y in stellen if y > ab])

    def _abbrechen(self):
        if self.faden is None:
            return
        from . import ki as KI
        self.nr += 1
        self.faden = None
        KI.stoppen()
        self._sage("")

    def uebernehmen(self):
        if self.kor:
            b, t, kopf = self.kor
            self.kor = None
            if (self.betreff.text(), self.text.toPlainText()) != (b, t):
                self.rechts.hide()
                self._sage("Du hast den Text inzwischen geändert. Lass ihn bitte noch einmal korrekturlesen.")
                return
            if kopf != b.strip():
                self.betreff.setText(kopf)
        c = self.text.textCursor()                   # so bleibt Strg+Z möglich
        c.select(QTextCursor.Document)
        c.insertText(self.vor.toPlainText())
        self.rechts.hide()
        self.text.setFocus()

    # ------------------------------------------------------------ Fertig
    def _speichern_als_vorlage(self):
        w = self._werte()
        tpl, betr = self.text.toPlainText(), self.betreff.text()
        for k in ("{anrede}", "{galerie}", "{passwort}", "{termin}", "{ort}", "{auftrag}", "{betrag}", "{nummer}", "{faellig}", "{datum}", "{uhrzeit}",
                  "{kunde}", "{firma}", "{name}"):
            v = w.get(k, "")
            if v and len(v) > 1:
                rx = re.compile(r"(?<!\w)" + re.escape(v) + r"(?!\w)")
                tpl, betr = rx.sub(lambda _m: k, tpl), rx.sub(lambda _m: k, betr)
        self.db.set_setting(f"mail_text_{self.kind}", tpl)
        self.db.set_setting(f"mail_betreff_{self.kind}", betr)

    def go(self, weg):
        an = self.kopie_an.text().strip()
        if self.kopie.isChecked() and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", an):
            QMessageBox.information(self, "Kopie an mich", "Bitte trag deine E-Mail-Adresse für die Kopie ein oder nimm den Haken weg.")
            self.kopie_an.setFocus()
            return
        docops.set_mail_weg(weg)
        self.db.set_setting("mail_kopie", "1" if self.kopie.isChecked() else "0")
        if an and an != docops.kopie_adresse(self.db):
            self.db.set_setting("mail_kopie_an", an)
        if self.save_c.isChecked() and self.save_c.isVisibleTo(self):
            self._speichern_als_vorlage()
        bcc = an if self.kopie.isChecked() else ""
        to, b, t = self.to.text().strip(), self.betreff.text(), self.text.toPlainText()
        if self.d:
            self.weg = docops.send_mail(self.db, self.d, attachment=self.attachment, reminder=self.reminder, to=to, betreff=b, text=t,
                                        weg=weg, bcc=bcc)
        else:
            self.weg = docops.open_mail(to, b, t, self.attachment, "E-Mail", weg, bcc=bcc)
        self.accept()

    def done(self, r):
        self._abbrechen()
        super().done(r)
