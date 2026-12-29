"""Anleitungen und häufige Fragen: Reiter in den Einstellungen und eigenes Fenster, das neben Quittly offen bleiben kann."""
import html
import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QImageReader, QTextDocument
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSplitter, QTextBrowser,
                               QToolButton, QVBoxLayout, QWidget)

from . import theme as T
from .icons import icon, search_icon
from .tutorial_daten import ANLEITUNGEN, BEREICHE, UEBERSCHRIFT, ZU
from .wiki import markieren, norm


def finde(aid):
    return next((a for a in ANLEITUNGEN if a["id"] == aid), None)


def _alles(a):
    return " ".join([a["wofuer"]] + [t + " " + " ".join(s) for t, s in a["wege"]] + [f + " " + x for f, x in a["tipps"]])


FUELL = {"wie", "was", "ist", "man", "ich", "eine", "ein", "einen", "der", "die", "das", "und", "mein", "meine", "kann", "erstelle", "mache", "zu", "im", "in"}


def suchen(text):
    """Passende Anleitungen, beste zuerst. Ohne Text alle in fester Reihenfolge. Füllwörter („wie erstelle ich eine“) zählen nicht."""
    worte = norm(text).replace("?", " ").split()
    worte = [w for w in worte if w not in FUELL] or worte
    if not worte:
        return sorted(ANLEITUNGEN, key=lambda a: BEREICHE.index(a["bereich"]))
    out = []
    for i, a in enumerate(ANLEITUNGEN):
        titel, extra, rest = norm(a["titel"]), norm(a["suche"]), norm(_alles(a))
        punkte = 0
        for w in worte:
            p = (100 if re.search(r"\b" + re.escape(w), titel) else 40 if w in titel else 0) \
                + (40 if re.search(r"\b" + re.escape(w), extra) else 10 if w in extra else 0) \
                + min(len(re.findall(r"\b" + re.escape(w), rest)), 5) * 2 + (1 if w in rest else 0)
            if not p:
                break
            punkte += p
        else:
            out.append((-punkte, i, a))
    return [a for _p, _i, a in sorted(out, key=lambda x: x[:2])]


def bild(name):
    p = Path(__file__).parent / "assets" / "anleitung" / f"{name}.png" if name else None
    return p if p and QImageReader(str(p)).canRead() else None


def als_html(a, worte=(), breite=760):
    grau = T.d("#6b7280")
    m = lambda s: markieren(s, worte)
    out = [f"<p style='color:{grau}; margin-bottom:0'>{html.escape(a['bereich'])}</p><h2 style='margin-top:2px'>{m(html.escape(a['titel']))}</h2>",
           f"<p style='margin-top:4px'>{m(a['wofuer'])}</p>"]
    for t, schritte in a["wege"]:
        if t:
            out.append(f"<p style='margin-top:18px; margin-bottom:4px; font-size:15px'><b>{m(html.escape(t))}</b></p>")
        art = "ol" if len(schritte) > 1 else "ul"
        out.append(f"<{art} style='margin-top:4px'>" + "".join(f"<li style='margin-bottom:6px'>{m(s)}</li>" for s in schritte) + f"</{art}>")
    p = bild(a["bild"])
    if p:
        g = QImageReader(str(p)).size()
        b = min(breite, g.width())
        out.append(f"<p style='margin-top:18px'><img src='{QUrl.fromLocalFile(str(p)).toString()}' width='{b}' height='{round(g.height() * b / g.width())}'></p>"
                   f"<p style='color:{grau}; font-size:12px; margin-top:2px'>Beispiel mit erfundenen Daten</p>")
    if a["tipps"]:
        out.append(f"<p style='margin-top:18px; margin-bottom:2px; color:{T.accent()}; font-weight:600'>Gut zu wissen</p>")
        out += [f"<p style='margin-top:8px; margin-bottom:0'><b>{m(html.escape(f, False))}</b><br>{m(x)}</p>" for f, x in a["tipps"]]
    if a["mehr"]:
        out.append(f"<p style='margin-top:22px; margin-bottom:2px; color:{grau}; font-weight:600'>Passt dazu</p><p style='margin-top:2px'>" +
                   " &nbsp;·&nbsp; ".join(f"<a href='anleitung:{x}'>{html.escape(finde(x)['titel'])}</a>" for x in a["mehr"]) + "</p>")
    return f"<div style='font-size:14px'>{''.join(out)}</div>"


def springen(main, wohin):
    """„Dorthin springen“: Bereich, Unterreiter der Einstellungen oder Fenster öffnen."""
    if wohin == "importieren":
        main.import_any()
    elif wohin == "exportieren":
        from .dialogs import ExportDialog
        ExportDialog(main).exec()
    elif wohin == "vorlagen":
        main.go("rechnung")
        main.docs.inner.setCurrentIndex(1)
    elif wohin.startswith("einstellungen:"):
        main.go("einstellungen")
        main.settings.zeige(wohin.split(":", 1)[1])
    else:
        main.go(wohin)
        if wohin == "rechnung":
            main.docs.inner.setCurrentIndex(0)


class _Seite(QTextBrowser):
    """Textfeld, das Bilder schon in der angezeigten Größe liefert: Qt verkleinert sie sonst grob, und die Schrift darin wird unleserlich."""
    breite = 760

    def loadResource(self, art, url):
        if art == QTextDocument.ImageResource.value or art == QTextDocument.ImageResource:
            img = QImage(url.toLocalFile())
            if not img.isNull():
                f = self.devicePixelRatioF()
                b = round(min(self.breite, img.width()) * f)
                if b < img.width():
                    img = img.convertToFormat(QImage.Format_RGB32).scaledToWidth(b, Qt.SmoothTransformation)
                    img.setDevicePixelRatio(f)
                return img
        return super().loadResource(art, url)


class TutorialAnsicht(QWidget):
    """Liste mit Suche links, Anleitung rechts. Wird im Reiter und im eigenen Fenster verwendet."""

    def __init__(self, main, im_fenster=False):
        super().__init__()
        self.main, self.im_fenster = main, im_fenster
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Was möchtest du tun? z. B. Sicherung, Beleg, Mahnung …")
        search_icon(self.search)
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(380 if not im_fenster else 300)
        self.search.textChanged.connect(self.fill)
        self.count = QLabel()
        self.count.setObjectName("hint")
        self.b_ziel = QPushButton()
        self.b_ziel.setObjectName("primary")
        self.b_ziel.setAutoDefault(False)
        self.b_ziel.clicked.connect(self._ziel)
        if im_fenster:
            bar.addWidget(self.search)
            bar.addWidget(self.count)
            bar.addStretch(1)
            bar.addWidget(self.b_ziel)
        else:                                    # im Reiter wie überall: Suche rechts oben
            b = QPushButton("In eigenem Fenster")
            b.setToolTip("Bleibt offen, während du in Quittly weiterarbeitest")
            b.clicked.connect(lambda: zeigen(main, self.current_id()))
            bar.addWidget(self.b_ziel)
            bar.addWidget(b)
            bar.addStretch(1)
            bar.addWidget(self.count)
            bar.addWidget(self.search)
        lay.addLayout(bar)
        sp = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.currentItemChanged.connect(self.show_current)
        self.view = _Seite()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self.link)
        self.view.document().setDocumentMargin(22)
        sp.addWidget(self.list)
        sp.addWidget(self.view)
        sp.setSizes([330, 780] if not im_fenster else [310, 590])
        sp.setStretchFactor(1, 1)
        lay.addWidget(sp, 1)
        self.search.returnPressed.connect(self.list.setFocus)
        self._breit = 0
        self._uhr = QTimer(self)
        self._uhr.setSingleShot(True)
        self._uhr.setInterval(120)
        self._uhr.timeout.connect(self._neu_breit)
        self.fill()

    def fill(self, *_):
        cur, q = self.current_id(), self.search.text().strip()
        treffer = suchen(q)
        self.list.blockSignals(True)
        self.list.clear()
        letzter = None
        for a in treffer:
            if not q and a["bereich"] != letzter:
                letzter = a["bereich"]
                h = QListWidgetItem(letzter)
                h.setFlags(Qt.NoItemFlags)
                f = h.font()
                f.setBold(True)
                h.setFont(f)
                self.list.addItem(h)
            it = QListWidgetItem(("" if q else "   ") + a["titel"])
            it.setToolTip(a["titel"])
            it.setData(Qt.UserRole, a["id"])
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.count.setText("" if not q else "nichts gefunden" if not treffer else f"{len(treffer)} Treffer")
        if treffer:
            self.open(treffer[0]["id"] if q or not cur else cur, clear=False)
        else:
            self.b_ziel.hide()
            self.view.setHtml(f"<p style='color:{T.d('#6b7280')}'>Dazu gibt es noch keine Anleitung. Versuch ein kürzeres oder anderes Wort.<br><br>"
                              "Geht es um Steuern? Dann schau ins <a href='ziel:wiki'>Steuer-Wiki</a>.</p>")

    def current_id(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def open(self, aid, clear=True):
        if clear and self.search.text():
            self.search.clear()
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == aid:
                self.list.setCurrentRow(i)
                self.show_current()
                return

    def show_current(self, *_):
        a = finde(self.current_id())
        if not a:
            return
        self._breit = max(self.view.viewport().width() - 60, 300)
        self.view.breite = self._breit
        self.view.setHtml(als_html(a, [w for w in norm(self.search.text()).split() if w not in FUELL], self._breit))
        self.b_ziel.setVisible(bool(a["ziel"]))
        if a["ziel"]:
            self.b_ziel.setText(a["ziel"][0] + "  →")

    def _neu_breit(self):
        if abs(self.view.viewport().width() - 60 - self._breit) > 20:
            v = self.view.verticalScrollBar().value()
            self.show_current()
            self.view.verticalScrollBar().setValue(v)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._uhr.start()

    def _ziel(self):
        a = finde(self.current_id())
        if a and a["ziel"]:
            springen(self.main, a["ziel"][1])

    def link(self, url):
        if url.scheme() == "anleitung":
            self.open(url.toString().split(":", 1)[1])
        elif url.scheme() == "ziel":
            springen(self.main, url.toString().split(":", 1)[1])
        else:
            QDesktopServices.openUrl(QUrl(url))


class TutorialTab(QWidget):
    """Eigener Bereich im Menü, aufgebaut wie das Steuer-Wiki."""

    def __init__(self, main):
        super().__init__()
        from .tabs import header
        lay = QVBoxLayout(self)
        lay.addWidget(header("Anleitungen", "So geht's in Quittly: jede Funktion Schritt für Schritt, dazu Antworten auf häufige Fragen.", "#0f766e"))
        self.ansicht = TutorialAnsicht(main)
        lay.addWidget(self.ansicht, 1)


class TutorialFenster(QDialog):
    """Bleibt neben Quittly offen, damit man die Schritte gleich mitmachen kann."""

    def __init__(self, main):
        super().__init__(main)
        self.setWindowTitle("Anleitungen")
        self.setModal(False)
        self.resize(960, 720)
        lay = QVBoxLayout(self)
        self.ansicht = TutorialAnsicht(main, True)
        lay.addWidget(self.ansicht)


def zeigen(main, aid=None):
    f = getattr(main, "_anleitung", None)
    if f is None:
        f = main._anleitung = TutorialFenster(main)
    f.ansicht.search.clear()
    f.ansicht.open(aid or ANLEITUNGEN[0]["id"])
    f.show()
    f.raise_()
    f.activateWindow()
    return f


def knopf(titel):
    """Kleines, graues „Anleitung“ neben der Überschrift eines Bereichs (None, wenn es keine gibt)."""
    aid = UEBERSCHRIFT.get(titel)
    if not aid:
        return None
    from . import hilfe
    b = QToolButton()
    b.setObjectName("anleitungKnopf")
    b.setText("Anleitung")
    b.setIcon(icon("anleitungen", "#9ca3af", 14))
    b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.setToolTip(f"So geht's: {finde(aid)['titel']}")
    b.setStyleSheet(f"QToolButton {{ border:none; background:transparent; color:{T.d('#9ca3af')}; font-size:12px; padding:2px 4px; }}"
                    f"QToolButton:hover {{ color:{T.accent()}; }}")

    def auf():
        w = b.window()
        if hasattr(w, "ki_leiste"):
            zeigen(w, aid)
    b.clicked.connect(auf)
    if not hilfe.AN:
        b.hide()
    hilfe._knoepfe.add(b)
    return b


def menue(main, key):
    """Rechtsklick auf einen Punkt im Menü links."""
    from PySide6.QtWidgets import QMenu
    m = QMenu(main)
    if key in ZU:
        m.addAction(icon("anleitungen", "#6b7280", 16), f"Anleitung: {finde(ZU[key])['titel'].replace('&', '&&')}", lambda: zeigen(main, ZU[key]))
    m.addAction("Alle Anleitungen", lambda: main.go("anleitungen"))
    return m
