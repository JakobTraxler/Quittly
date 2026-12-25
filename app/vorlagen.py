"""Reiter „Vorlagen“ (Angebote & Rechnungen): oben + Neu und Speichern, links die Vorlagen als kleine Bilder, in der Mitte
Aussehen · Texte · Zahlung, rechts die Vorschau."""
import json
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QSpinBox, QSplitter, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from . import theme as T
from .core import amp
from .hilfe import mit_i
from .icons import icon

BILD = QSize(62, 88)


class TemplateEditor(QDialog):
    """Vorlagen für Rechnungen und Angebote. embedded=True: Reiter, sonst eigenes Fenster."""
    SAMPLE = [dict(beschreibung="Leistung vor Ort", details="Dienstleistung gemäß Vereinbarung", menge=3, einheit="Std", preis=80.0),
              dict(beschreibung="Vor- und Nachbereitung", details="Planung, Abstimmung, Nachbearbeitung", menge=1, einheit="Pauschal",
                   preis=150.0)]
    # Feld → (Platzhalter, was dafür eingesetzt wird)
    PLATZ = {"zahlungsbedingungen": [("{tage}", "Zahlungsziel in Tagen"), ("{faellig}", "Fälligkeitsdatum")],
             "zahlungshinweis": [("{faellig}", "Fälligkeitsdatum"), ("{tage}", "Zahlungsziel in Tagen")],
             "schluss": [("{gueltig}", "Datum „fällig / gültig bis“")]}

    def __init__(self, db, typ="Rechnung", parent=None, embedded=False):
        super().__init__(parent)
        if embedded:
            self.setWindowFlags(Qt.Widget)
        else:
            self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
            self.resize(1500, 920)
        self.setWindowTitle("Vorlagen für Rechnungen & Angebote")
        self.db, self.typ, self.embedded, self.zum_editor = db, typ, embedded, None
        self.cur, self.frei, self._stand, self._n, self._laedt = None, "", None, 0, False
        self.tmp = Path(tempfile.mkdtemp(prefix="quittly_vorlagen_"))
        self.destroyed.connect(lambda *_, p=str(self.tmp): shutil.rmtree(p, ignore_errors=True))
        self.timer = self._timer(400, self.preview)
        self.bild_timer = self._timer(30, self._naechstes_bild)
        self._bilder, self._offen = {}, []

        lay = QVBoxLayout(self)
        if embedded:
            lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self._kopf())
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._links())
        split.addWidget(self._mitte())
        split.addWidget(self._rechts())
        split.setSizes([235, 560, 580])
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 2)
        for i in range(3):
            split.setCollapsible(i, False)
        lay.addWidget(split, 1)
        self._verbinden()
        self._typ_gewechselt()

    def _timer(self, ms, fn):
        t = QTimer(self)
        t.setSingleShot(True)
        t.setInterval(ms)
        t.timeout.connect(fn)
        return t

    # ================================================================ Aufbau
    def _kopf(self):
        r = QHBoxLayout()
        r.setSpacing(8)
        self.b_neu = QToolButton()
        self.b_neu.setText("+ Neu ▾")
        self.b_neu.setObjectName("primaryTool")
        self.b_neu.setPopupMode(QToolButton.InstantPopup)
        self.m_neu = QMenu(self.b_neu)
        self.m_neu.aboutToShow.connect(self._neu_menue)
        self.b_neu.setMenu(self.m_neu)
        self._neu_menue()
        r.addWidget(self.b_neu)
        self.typ_cb = QComboBox()
        self.typ_cb.addItem("Vorlagen für Rechnungen", "Rechnung")
        self.typ_cb.addItem("Vorlagen für Angebote", "Angebot")
        self.typ_cb.setCurrentIndex(self.typ_cb.findData(self.typ))
        self.typ_cb.currentIndexChanged.connect(self._typ_gewechselt)
        r.addWidget(self.typ_cb)
        r.addStretch()
        self.st = QLabel()
        r.addWidget(self.st)
        self.b_weg, self.b_sav = QPushButton("Verwerfen"), QPushButton("Speichern")
        self.b_weg.setToolTip("Zurück zum zuletzt gespeicherten Stand")
        self.b_sav.setObjectName("primary")
        self.b_weg.clicked.connect(lambda *_: self.verwerfen())
        self.b_sav.clicked.connect(lambda *_: self.save())
        r.addWidget(self.b_weg)
        r.addWidget(self.b_sav)
        if not self.embedded:
            z = QPushButton("Schließen")
            z.clicked.connect(self.reject)
            r.addWidget(z)
        for b in (self.b_weg, self.b_sav):
            b.setAutoDefault(False)
        return r

    def _links(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setIconSize(BILD)
        self.list.setMinimumWidth(215)
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSpacing(2)
        self.list.currentRowChanged.connect(self.load_current)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._rechtsklick)
        self.list.itemDoubleClicked.connect(lambda *_: self.layout_bearbeiten())
        v.addWidget(self.list, 1)
        h = QLabel("Rechtsklick: umbenennen, duplizieren, löschen")
        h.setObjectName("hint")
        h.setWordWrap(True)
        v.addWidget(h)
        return w

    def _seite(self, titel):
        """Unterreiter mit Formular, Beschriftung über den Feldern (passt auch in schmale Fenster)."""
        innen = QWidget()
        f = QFormLayout(innen)
        f.setRowWrapPolicy(QFormLayout.WrapAllRows)
        f.setContentsMargins(4, 12, 12, 12)
        f.setVerticalSpacing(8)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(innen)
        self.seiten.addTab(sc, titel)
        return f

    def _mitte(self):
        w = QWidget()
        w.setMinimumWidth(400)
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 0, 12, 0)
        # Name der Vorlage und was man mit ihr machen kann
        self.titel = QLabel()
        self.titel.setStyleSheet("font-size:16px; font-weight:600")
        self.titel.setWordWrap(True)
        v.addWidget(self.titel)
        self.f = {"name": QLineEdit()}
        self.f["name"].hide()                         # umbenennen per Rechtsklick; das Feld merkt sich nur den Namen
        v.addWidget(self.f["name"])
        r = QHBoxLayout()
        self.b_layout = QPushButton(" Layout bearbeiten …")
        self.b_layout.setIcon(icon("pinsel", T.accent(), 16))
        self.b_layout.setToolTip("Alles frei verschieben, Texte, Bilder, Linien und Flächen hinzufügen, Schriften ändern")
        self.b_layout.clicked.connect(lambda *_: self.layout_bearbeiten())
        self.b_std = QPushButton()
        self.b_std.clicked.connect(lambda *_: self.make_default())
        r.addWidget(self.b_layout)
        r.addWidget(self.b_std)
        r.addStretch()
        v.addLayout(r)
        self.seiten = QTabWidget()
        v.addWidget(self.seiten, 1)
        self._aussehen(self._seite("Aussehen"))
        self._texte(self._seite("Texte"))
        self._zahlung(self._seite("Zahlung"))
        return w

    def _aussehen(self, f):
        from .pdf_rechnung import STILE
        from .tabs import _dot_icon
        self.stil_cb = QComboBox()
        for key, label in STILE:
            self.stil_cb.addItem(label, key)
        f.addRow(mit_i("Stil", "layout"), self.stil_cb)
        self.frei_hin = QLabel("Diese Vorlage hat ein eigenes Layout. Position, Größe und Schrift änderst du über „Layout bearbeiten …“.")
        self.frei_hin.setObjectName("hint")
        self.frei_hin.setWordWrap(True)
        f.addRow(self.frei_hin)
        sw = QHBoxLayout()
        sw.setSpacing(4)
        self.tpl_swatches = []
        for nm, col in T.SCHEMES:
            b = QToolButton()
            b.setObjectName("tplSwatch")
            b.setCheckable(True)
            b.setIcon(_dot_icon(col))
            b.setIconSize(QSize(22, 22))
            b.setToolTip(nm)
            b.setProperty("farbe", col)
            b.clicked.connect(lambda _=False, c=col: self.set_tpl_color(c))
            sw.addWidget(b)
            self.tpl_swatches.append(b)
        sw.addStretch()
        f.addRow("Farbe", sw)
        cr = QHBoxLayout()
        cr.setSpacing(6)
        self.f["akzent"] = QLineEdit()
        self.f["akzent"].setFixedWidth(92)
        self.f["akzent"].setToolTip("Farbcode, z. B. #E74011")
        self.color_btn = QPushButton("Andere Farbe …")
        self.color_btn.clicked.connect(lambda *_: self.pick_color())
        b_logo = QPushButton("Aus dem Logo")
        b_logo.setToolTip("Hauptfarbe des Logos übernehmen")
        b_logo.clicked.connect(lambda *_: self.color_from_logo())
        self.b_prog = QPushButton("Wie Quittly")
        self.b_prog.setToolTip("Folgt immer dem Farbschema von Quittly (Einstellungen → Darstellung & Anpassen)")
        self.b_prog.setCheckable(True)
        self.b_prog.clicked.connect(lambda *_: self.set_tpl_color("programm"))
        for x in (self.color_btn, b_logo, self.b_prog):
            cr.addWidget(x)
        cr.addStretch()
        f.addRow(cr)
        f.addRow("Farbcode", self.f["akzent"])
        lr = QHBoxLayout()
        self.logo_bild = QLabel()
        self.logo_bild.setFixedSize(96, 64)
        self.logo_bild.setAlignment(Qt.AlignCenter)
        self.logo_bild.setStyleSheet(f"border:1px solid {T.d('#e5e7eb')}; border-radius:8px; background:#ffffff; color:#9ca3af")
        lr.addWidget(self.logo_bild)
        self.f["logo_pfad"] = QLineEdit()
        self.f["logo_pfad"].hide()
        lr.addWidget(self.f["logo_pfad"])
        lb = QPushButton("Anderes Logo …")
        lb.clicked.connect(lambda *_: self.pick_logo())
        self.b_firma = QPushButton("Firmenlogo verwenden")
        self.b_firma.clicked.connect(lambda *_: self.f["logo_pfad"].clear())
        lr.addWidget(lb)
        lr.addWidget(self.b_firma)
        lr.addStretch()
        f.addRow("Logo", lr)
        self.f["logo_breite"] = QDoubleSpinBox()
        self.f["logo_breite"].setRange(8, 60)
        self.f["logo_breite"].setDecimals(1)
        self.f["logo_breite"].setSuffix(" mm breit")
        self.f["logo_breite"].setMaximumWidth(150)
        self.lbl_breite = QLabel("Größe des Logos")
        f.addRow(self.lbl_breite, self.f["logo_breite"])

    def _mehrzeilig(self, key, hoch=66):
        w = self.f[key] = QPlainTextEdit()
        w.setFixedHeight(hoch)
        w.setTabChangesFocus(True)
        if key not in self.PLATZ:
            return w
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        v.addWidget(w)
        b = QToolButton()
        b.setObjectName("moreBtn")
        b.setText("Angabe einfügen ▾")
        b.setToolTip("Setzt einen Platzhalter ein, den Quittly auf jeder Rechnung ausfüllt")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        for p, was in self.PLATZ[key]:
            m.addAction(f"{was}   {p}", lambda p=p: (w.insertPlainText(p), w.setFocus()))
        b.setMenu(m)
        v.addWidget(b, 0, Qt.AlignLeft)
        return box

    def _texte(self, f):
        self.f["titel"], self.f["anrede"], self.f["gruss"] = QLineEdit(), QLineEdit(), QLineEdit()
        f.addRow("Überschrift", self.f["titel"])
        f.addRow("Anrede", self.f["anrede"])
        f.addRow("Einleitung", self._mehrzeilig("einleitung"))
        f.addRow("Schlusstext", self._mehrzeilig("schluss"))
        f.addRow("Grußformel (darunter steht dein Name)", self.f["gruss"])
        f.addRow("Steuerhinweis unter dem Betrag", self._mehrzeilig("kleinunternehmer_text"))

    def _zahlung(self, f):
        self.zf = f
        self.f["tage"] = QSpinBox()
        self.f["tage"].setRange(0, 365)
        self.f["tage"].setSuffix(" Tage")
        self.f["tage"].setMaximumWidth(130)
        self.lbl_tage = QLabel()
        f.addRow(self.lbl_tage, self.f["tage"])
        self.f["ohne_faellig"] = QCheckBox("Ohne Fälligkeitsdatum („sofort fällig“)")
        self.f["ohne_faellig"].setToolTip("Gilt für neue Rechnungen und lässt sich in jeder Rechnung umstellen (Häkchen bei „Fällig am“).")
        self.f["qr_code"] = QCheckBox("QR-Code zum Bezahlen auf die Rechnung")
        self.f["qr_code"].setToolTip("Banking-Apps lesen den Code: Empfänger, IBAN, Betrag und Rechnungsnummer sind ausgefüllt. "
                                     "Braucht deine IBAN in den Firmendaten.")
        f.addRow(self.f["ohne_faellig"])
        self.lbl_bed, self.lbl_hin = QLabel("Zahlungsbedingungen"), QLabel("Zahlungshinweis")
        self.w_bed, self.w_hin = self._mehrzeilig("zahlungsbedingungen"), self._mehrzeilig("zahlungshinweis", 88)
        f.addRow(self.lbl_bed, self.w_bed)
        f.addRow(self.lbl_hin, self.w_hin)
        f.addRow(self.f["qr_code"])
        self.nur_rechnung = (self.f["ohne_faellig"], self.lbl_bed, self.w_bed, self.lbl_hin, self.w_hin, self.f["qr_code"])

    def _rechts(self):
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
        from .preview import PdfZoom
        w = QWidget()
        w.setMinimumWidth(330)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.pdfdoc = QPdfDocument(self)
        self.view = QPdfView()
        self.view.setDocument(self.pdfdoc)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # sonst blendet Qt den Balken endlos ein und aus
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self._zoom = PdfZoom(self.view, "vorlage", host=w)
        r = QHBoxLayout()
        self.vor_lbl = QLabel("<b>Vorschau</b> mit Beispieldaten")
        r.addWidget(self.vor_lbl)
        r.addWidget(self._zoom.bar, 1)
        v.addLayout(r)
        v.addWidget(self.view, 1)
        return w

    def _verbinden(self):
        for w in self.f.values():
            if isinstance(w, QPlainTextEdit):
                w.textChanged.connect(self._geaendert)
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                w.valueChanged.connect(self._geaendert)
            elif isinstance(w, QCheckBox):
                w.toggled.connect(self._geaendert)
            else:
                w.textChanged.connect(self._geaendert)
        self.stil_cb.currentIndexChanged.connect(self._geaendert)

    # ================================================================ Liste
    def _typ_gewechselt(self, *_):
        neu = self.typ_cb.currentData()
        if neu != self.typ and self.cur is not None and not self.darf_weg():
            self.typ_cb.blockSignals(True)
            self.typ_cb.setCurrentIndex(self.typ_cb.findData(self.typ))
            self.typ_cb.blockSignals(False)
            return
        self.typ = neu
        re = neu == "Rechnung"
        for w in self.nur_rechnung:
            w.setVisible(re)
        self.lbl_tage.setText("Zahlungsziel" if re else "Angebot gültig")
        self.seiten.setTabText(2, "Zahlung" if re else "Gültigkeit")
        self.cur = None
        self.fill_list()

    def fill_list(self, *_, zeige=None):
        """Liste neu aufbauen; zeige = Vorlage, die danach gewählt und frisch geladen wird."""
        self.list.blockSignals(True)
        self.list.clear()
        self._offen = []
        ziel = 0
        for i, t in enumerate(self.db.templates(self.typ)):
            it = QListWidgetItem()
            it.setData(Qt.UserRole, t["id"])
            it.setSizeHint(QSize(200, BILD.height() + 12))
            self.list.addItem(it)
            self._beschriften(it, t)
            if t["id"] == zeige:
                ziel = i
        self.list.setCurrentRow(ziel)
        self.list.blockSignals(False)
        self.load_current(ziel, frisch=True)
        self.bild_timer.start()

    def _beschriften(self, it, t):
        from .pdf_rechnung import STILE
        d = json.loads(t["daten"] or "{}")
        stil = "Eigenes Layout" if d.get("stil") == "frei" else dict(STILE).get(d.get("stil") or "klassisch", "")
        it.setText("\n".join([t["name"]] + (["★ Standard"] if t["standard"] else []) + ([stil] if stil == "Eigenes Layout" else [])))
        it.setToolTip(f"Wird für neue {self.typ_cb.currentData() == 'Rechnung' and 'Rechnungen' or 'Angebote'} verwendet" if t["standard"] else "")
        k = (t["id"], t["daten"])
        if k in self._bilder:
            it.setIcon(self._bilder[k])
        else:
            leer = QPixmap(BILD)
            leer.fill(QColor("#ffffff"))
            it.setIcon(QIcon(leer))
            self._offen.append(t["id"])

    def _item(self, tid):
        return next((self.list.item(r) for r in range(self.list.count()) if self.list.item(r).data(Qt.UserRole) == tid), None)

    def _naechstes_bild(self):
        """Kleine Bilder nacheinander malen, damit das Fenster sofort da ist."""
        if not self._offen:
            return
        if not self.isVisible():
            self.bild_timer.start(400)
            return
        tid = self._offen.pop(0)
        t, it = self.db.one("SELECT * FROM templates WHERE id=?", (tid,)), self._item(tid)
        if t and it:
            from PySide6.QtGui import QPainter
            from .vorlageneditor import seitenbild
            try:
                b = seitenbild(self.db, self.typ, self.db.template(tid, self.typ), self.tmp, 420, items=self.SAMPLE)
                k = b.scaled(BILD * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                p = QPainter(k)
                p.setPen(QColor("#d1d5db"))
                p.drawRect(0, 0, k.width() - 1, k.height() - 1)
                p.end()
                ic = QIcon()
                for m in (QIcon.Normal, QIcon.Selected):           # markiert nicht einfärben
                    ic.addPixmap(k, m)
                self._bilder[(tid, t["daten"])] = ic
                it.setIcon(ic)
            except Exception:  # noqa: BLE001 – ohne Bild geht es auch
                pass
        self.bild_timer.start(30)

    def load_current(self, row, frisch=False):
        it = self.list.item(row)
        if not it:
            return
        tid = it.data(Qt.UserRole)
        if not frisch and tid != self.cur and self.cur is not None and not self.darf_weg():
            self.list.blockSignals(True)
            self.list.setCurrentItem(self._item(self.cur))
            self.list.blockSignals(False)
            return
        self._laden(tid)

    def _laden(self, tid):
        self._laedt = True
        self.cur = tid
        t = self.db.template(tid, self.typ)
        for k, w in self.f.items():
            v = t.get(k, "")
            if isinstance(w, QPlainTextEdit):
                w.setPlainText(str(v or "").replace("\\n", "\n"))
            elif isinstance(w, QDoubleSpinBox):
                w.setValue(float(v or 17.6))
            elif isinstance(w, QSpinBox):
                w.setValue(int(v or 0))
            elif isinstance(w, QCheckBox):
                w.setChecked(str(v) in ("1", "True", "true"))
            else:
                w.setText(str(v or ""))
        self.frei = t.get("layout") or ""
        i = self.stil_cb.findData("frei")
        if self.frei and i < 0:
            self.stil_cb.addItem("Eigenes Layout", "frei")
        elif not self.frei and i >= 0:
            self.stil_cb.removeItem(i)
        self.stil_cb.setCurrentIndex(max(self.stil_cb.findData(t.get("stil") or "klassisch"), 0))
        self._laedt = False
        r = self.db.one("SELECT standard FROM templates WHERE id=?", (tid,))
        self._standard_zeigen(bool(r and r["standard"]))
        self._stand = self.values()
        self._zustand()
        self.preview()

    def _standard_zeigen(self, ist):
        mz = "Rechnungen" if self.typ == "Rechnung" else "Angebote"
        self.b_std.setEnabled(not ist)
        self.b_std.setIcon(icon("stern", "#d97706" if ist else "#6b7280", 16))
        self.b_std.setText(" Ist Standard" if ist else " Als Standard verwenden")
        self.b_std.setToolTip("" if ist else f"Neue {mz} starten dann mit dieser Vorlage")

    # ================================================================ Zustand
    def values(self):
        out = {}
        for k, w in self.f.items():
            if isinstance(w, QPlainTextEdit):
                out[k] = w.toPlainText().strip()
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                out[k] = w.value()
            elif isinstance(w, QCheckBox):
                out[k] = "1" if w.isChecked() else "0"
            else:
                out[k] = w.text().strip()
        out["stil"] = self.stil_cb.currentData() or "klassisch"
        out["layout"] = self.frei
        return out

    def geaendert(self):
        return self._stand is not None and self.cur is not None and self.values() != self._stand

    def _geaendert(self, *_):
        if self._laedt:
            return
        self._zustand()
        self.timer.start()

    def _zustand(self):
        an = self.geaendert()
        self.b_weg.setEnabled(an)
        self.b_sav.setEnabled(an)
        self.st.setText(f"<b style='color:{T.d('#b45309')}'>Nicht gespeichert</b>" if an else
                        f"<span style='color:{T.d('#15803d')}'>Gespeichert</span>")
        self.titel.setText(self.f["name"].text())
        frei = self.stil_cb.currentData() == "frei"
        self.frei_hin.setVisible(frei)
        self.lbl_breite.setVisible(not frei)
        self.f["logo_breite"].setVisible(not frei)
        ak = (self.f["akzent"].text() or "").strip().upper()
        for b in self.tpl_swatches:
            b.setChecked(b.property("farbe").upper() == ak)
        self.b_prog.setChecked(ak == "PROGRAMM")
        eigen = self.f["logo_pfad"].text().strip()
        self.b_firma.setVisible(bool(eigen))
        p = self.db.resolve(eigen) or self.db.resolve(self.db.setting("logo_pfad"))
        px = QPixmap(str(p)) if p else QPixmap()
        if px.isNull():
            self.logo_bild.setText("Kein Logo")
        else:
            self.logo_bild.setPixmap(px.scaled(88, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def verwerfen(self):
        if self.cur is not None:
            self._laden(self.cur)

    def darf_weg(self):
        """Ungespeicherte Änderungen? Nachfragen. False = hier bleiben."""
        if not self.geaendert():
            return True
        box = QMessageBox(QMessageBox.Question, "Vorlage", f"„{self.f['name'].text()}“ wurde geändert, aber noch nicht gespeichert.", parent=self)
        sp = box.addButton("Speichern", QMessageBox.AcceptRole)
        vw = box.addButton("Verwerfen", QMessageBox.DestructiveRole)
        box.addButton("Hier bleiben", QMessageBox.RejectRole)
        box.setDefaultButton(sp)
        box.exec()
        if box.clickedButton() is sp:
            self._sichern()
            return True
        if box.clickedButton() is vw:
            self._stand = self.values()                # gilt als erledigt; wer weitergeht, lädt ohnehin neu
            QTimer.singleShot(0, lambda c=self.cur: self.cur == c and self._laden(c))
            return True
        return False

    def reject(self):
        if self.embedded:                              # Esc im Reiter schließt nichts
            return
        if self.darf_weg():
            super().reject()

    # ================================================================ Aktionen
    def _neu_menue(self):
        m = self.m_neu
        m.clear()
        m.addAction("Leere Vorlage", self.new)
        if self.cur is not None:
            m.addAction(f"Kopie von „{amp(self.f['name'].text())}“", self.duplicate)
        m.addAction("Aus einer vorhandenen Rechnung (PDF oder Foto) …", self.aus_rechnung)

    def _rechtsklick(self, pos):
        m = self.menue_bauen(self.list.itemAt(pos))
        if m is not None:
            m.exec(self.list.viewport().mapToGlobal(pos))

    def menue_bauen(self, it):
        m = QMenu(self)
        if it is not None:
            self.list.setCurrentItem(it)
            if self.cur != it.data(Qt.UserRole):       # „Hier bleiben“ gewählt
                return None
            m.addAction("Layout bearbeiten …", self.layout_bearbeiten)
            a = m.addAction("Als Standard verwenden", self.make_default)
            a.setEnabled(self.b_std.isEnabled())
            m.addSeparator()
            m.addAction("Umbenennen …", self.rename)
            m.addAction("Duplizieren", self.duplicate)
            m.addSeparator()
            m.addAction("Löschen …", self.delete)
            m.addSeparator()
        m.addAction("+ Leere Vorlage", self.new)
        m.addAction("+ Aus einer vorhandenen Rechnung …", self.aus_rechnung)
        return m

    def _zeige(self, tid):
        self.fill_list(zeige=tid)

    def _sichern(self):
        v = self.values()
        name = v.pop("name") or "Vorlage"
        self.cur = self.db.save_template(self.typ, name, v, self.cur)
        self._stand = self.values()

    def save(self):
        self._sichern()
        self._zeige(self.cur)

    def _freier_name(self, name):
        da = {t["name"] for t in self.db.templates(self.typ)}
        n, i = name, 2
        while n in da:
            n, i = f"{name} {i}", i + 1
        return n

    def new(self):
        if self.darf_weg():
            self._zeige(self.db.save_template(self.typ, self._freier_name(f"Neue {self.typ}s-Vorlage"), self.db.default_template(self.typ)))

    def duplicate(self):
        if self.cur is None:
            return
        v = self.values()                              # auch noch nicht gespeicherte Änderungen kommen in die Kopie
        self._zeige(self.db.save_template(self.typ, self._freier_name(v.pop("name") + " (Kopie)"), v))

    def rename(self):
        if self.cur is None:
            return
        n, ok = QInputDialog.getText(self, "Umbenennen", "Name der Vorlage:", text=self.f["name"].text())
        n = (n or "").strip()
        if not ok or not n:
            return
        self.db.run("UPDATE templates SET name=? WHERE id=?", (n, self.cur))
        self._stand["name"] = n
        self.f["name"].setText(n)
        self._liste_auffrischen()

    def _liste_auffrischen(self):
        """Namen und Stern neu, ohne die Eingaben in der Mitte anzufassen."""
        for r in range(self.list.count()):
            it = self.list.item(r)
            self._beschriften(it, self.db.one("SELECT * FROM templates WHERE id=?", (it.data(Qt.UserRole),)))
        self.bild_timer.start()

    def make_default(self):
        if self.cur is not None:
            self.db.run("UPDATE templates SET standard=(id=?) WHERE typ=?", (self.cur, self.typ))
            self._standard_zeigen(True)
            self._liste_auffrischen()

    def delete(self):
        if self.cur is None:
            return
        if self.list.count() <= 1:
            QMessageBox.information(self, "Nicht möglich", "Die letzte Vorlage kann nicht gelöscht werden.")
            return
        if QMessageBox.question(self, "Löschen?", f"Vorlage „{self.f['name'].text()}“ löschen? Bestehende Dokumente behalten ihr PDF.") \
                == QMessageBox.Yes:
            self.db.run("UPDATE documents SET vorlage_id=NULL WHERE vorlage_id=?", (self.cur,))
            self.db.run("DELETE FROM templates WHERE id=?", (self.cur,))
            if not self.db.one("SELECT 1 FROM templates WHERE typ=? AND standard=1", (self.typ,)):
                self.db.run("UPDATE templates SET standard=1 WHERE id=(SELECT MIN(id) FROM templates WHERE typ=?)", (self.typ,))
            self.cur = None
            self.fill_list()

    def layout_bearbeiten(self):
        """Freier Editor. Ein fertiger Stil wird dafür kopiert – die ursprüngliche Vorlage bleibt, wie sie ist."""
        from . import freilayout as F
        from .vorlageneditor import LayoutEditor
        v = self.values()
        if self.zum_editor:
            self.zum_editor(self.typ, self.cur, v)
            return
        tpl = dict(self.db.default_template(self.typ), **v)
        eigen = v["stil"] == "frei" and F.lesen(tpl)
        el = F.lesen(tpl) if eigen else F.aus_stil(tpl)
        name = v["name"] if eigen else f"{v['name']} (eigenes Layout)"
        dlg = LayoutEditor(self.db, self.typ, tpl, el, name, self)
        if not dlg.exec():
            return
        v.update(stil="frei", layout=json.dumps(dlg.layout_, ensure_ascii=False), akzent=dlg.tpl["akzent"])
        v.pop("name")
        self._zeige(self.db.save_template(self.typ, name, v, self.cur if eigen else None))

    def aus_rechnung(self):
        if not self.darf_weg():
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Rechnung als Vorbild wählen", str(Path.home() / "Downloads"),
                                            "Rechnungen (*.pdf *.jpg *.jpeg *.png *.heic *.webp)")
        if not fn:
            return
        from .vorlagenimport import VorlageAusRechnung
        try:
            dlg = VorlageAusRechnung(self.db, self.typ, self.db.template(None, self.typ), fn, self)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Vorlage nicht erstellt", f"Aus dieser Datei konnte Quittly keine Vorlage machen.\n{e}")
            return
        if dlg.exec():
            self._zeige(dlg.tid)

    # ================================================================ Vorschau, Farbe, Logo
    def preview(self):
        from .dialogs import load_pdf_copy
        from .pdf_rechnung import render_pdf
        v = self.values()
        heute = date.today()
        faellig = (heute + timedelta(days=int(v["tage"] or 0))).isoformat()
        if self.typ == "Rechnung" and v["ohne_faellig"] == "1":
            faellig = None
        doc = dict(typ=self.typ, nummer="", datum=heute.isoformat(), faellig=faellig, lieferdatum=heute.isoformat(),
                   empfaenger="Musterfirma GmbH\nMaria Muster\nHauptstraße 1\n4020 Linz\nÖsterreich",
                   betreff="", anrede=v["anrede"], einleitung=v["einleitung"], schluss=v["schluss"],
                   kundennummer="1001", _tpl=dict(self.db.default_template(self.typ), **v))
        self._n += 1
        path = self.tmp / f"vorschau_{self._n % 2}.pdf"
        try:
            self.pdfdoc.close()
            render_pdf(self.db, doc, self.SAMPLE, path)
            load_pdf_copy(self.pdfdoc, path, self)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Vorschau", str(e))

    def set_tpl_color(self, col):
        self.f["akzent"].setText(col)
        self._zustand()                                # Punkt bleibt auch beim zweiten Klick markiert

    def color_from_logo(self):
        from .dialogs import dominant_color
        path = self.db.resolve(self.f["logo_pfad"].text().strip()) or self.db.resolve(self.db.setting("logo_pfad"))
        img = QImage(str(path)) if path else QImage()
        if img.isNull():
            QMessageBox.information(self, "Kein Logo", "Es ist noch kein Logo hinterlegt (Einstellungen → Firma).")
            return
        col = dominant_color(img)
        if not col:
            QMessageBox.information(self, "Keine Farbe gefunden", "Das Logo ist schwarz-weiß bzw. grau – wähle eine Farbe aus den "
                                    "Farbfeldern oder „Graphit“.")
            return
        self.set_tpl_color(col)

    def pick_color(self):
        c = QColorDialog.getColor(QColor(self.f["akzent"].text() or "#E74011"), self, "Farbe der Vorlage")
        if c.isValid():
            self.f["akzent"].setText(c.name())

    def pick_logo(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Logo wählen", "", "Bilder (*.png *.jpg *.jpeg)")
        if fn:
            from .imaging import ImageError, import_image
            try:
                self.f["logo_pfad"].setText(import_image(fn, self.db.data_dir / ("logo_" + Path(fn).stem)).name)
            except ImageError as e:
                QMessageBox.warning(self, "Bild nicht lesbar", str(e))

