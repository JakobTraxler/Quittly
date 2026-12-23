"""Steuer-Wiki: kurze Erklärungen mit Beispiel, Gesetzesstelle und „so rechnet Quittly“ – durchsuchbar, ohne Internet."""
import html
import re
from datetime import date

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QSplitter, QTextBrowser,
                               QVBoxLayout, QWidget)

from . import theme as T
from .icons import search_icon
from .wiki_daten import BEREICHE, EINTRAEGE, GEPRUEFT


def norm(s):
    s = re.sub(r"<[^>]+>", " ", s or "").lower().replace("ß", "ss")
    return s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")


def suchen(text):
    """Passende Einträge, beste zuerst. Leerer Text = alle in Bereichs-Reihenfolge."""
    worte = norm(text).split()
    if not worte:
        return sorted(EINTRAEGE, key=lambda e: BEREICHE.index(e["bereich"]))
    out = []
    for i, e in enumerate(EINTRAEGE):
        titel, extra = norm(e["titel"]), norm(e["suche"])
        rest = norm(" ".join((e["text"], e["beispiel"], e["quittly"], e["gesetz"])))
        punkte = 0
        for w in worte:
            p = (100 if re.search(r"\b" + re.escape(w), titel) else 40 if w in titel else 0) \
                + (30 if re.search(r"\b" + re.escape(w), extra) else 10 if w in extra else 0) \
                + min(len(re.findall(r"\b" + re.escape(w), rest)), 5) * 2 + (1 if w in rest else 0)
            if not p:
                break
            punkte += p
        else:
            out.append((-punkte, i, e))
    return [e for _p, _i, e in sorted(out, key=lambda x: x[:2])]


def markieren(h, worte):
    """Suchwörter im sichtbaren Text hervorheben (nicht in HTML-Tags)."""
    if not worte:
        return h
    var = {"ae": "(?:ae|ä)", "oe": "(?:oe|ö)", "ue": "(?:ue|ü)", "ss": "(?:ss|ß)"}
    pats = [re.sub("ae|oe|ue|ss", lambda m: var[m.group(0)], re.escape(w)) for w in worte]
    rx = re.compile("(" + "|".join(sorted(pats, key=len, reverse=True)) + ")", re.I)
    bg, fg = ("#854d0e", "#fef9c3") if T.dark() else ("#fde68a", "#111827")
    teile = re.split(r"(<[^>]+>)", h)
    return "".join(t if t.startswith("<") else rx.sub(
        rf"<span style='background-color:{bg}; color:{fg}'>\1</span>", t) for t in teile)


def als_html(e, worte=()):
    grau, akz = T.d("#6b7280"), T.accent()

    def block(titel, text, farbe=None):
        return (f"<p style='margin-top:16px; margin-bottom:3px; color:{farbe or grau}; font-weight:600'>{titel}</p>"
                f"<div>{markieren(text, worte)}</div>") if text else ""
    alt = e["bis"] and date.today().year > e["bis"]
    kopf = (f"<p style='color:{grau}; margin-bottom:0'>{e['bereich']}</p>"
            f"<h2 style='margin-top:2px'>{markieren(html.escape(e['titel']), worte)}</h2>")
    if alt:
        kopf += (f"<p style='color:#b45309'><b>Achtung:</b> Die Beträge hier sind nur bis {e['bis']} geprüft. Schau bei den "
                 "Quellen unten nach, ob sie noch stimmen, oder aktualisiere Quittly.</p>")
    links = "<br>".join(f"<a href='{html.escape(u)}'>{html.escape(n)}</a>" for n, u in e["links"])
    stand = f"Geprüft am {GEPRUEFT}" + (f", Beträge gelten für {'2026 und 2027' if e['bis'] == 2027 else e['bis']}" if e["bis"] else "")
    return (f"<div style='font-size:14px'>{kopf}<div>{markieren(e['text'], worte)}</div>"
            + block("Beispiel", e["beispiel"]) + block("So rechnet Quittly" if e["quittly"] else "", e["quittly"], akz)
            + block("Gesetz", html.escape(e["gesetz"])) + block("Zum Nachlesen", links)
            + f"<p style='margin-top:20px; color:{grau}; font-size:12px'>{stand}. Kurz erklärt, keine Steuerberatung, ohne "
              "Gewähr.</p></div>")


class WikiTab(QWidget):
    def __init__(self, main):
        super().__init__()
        from .tabs import header
        self.main = main
        lay = QVBoxLayout(self)
        lay.addWidget(header("Steuer-Wiki", "Die wichtigsten Steuerregeln für Kleinunternehmer in Österreich, und wie Quittly damit "
                                            "rechnet. Kurz erklärt, keine Steuerberatung.", "#0f766e"))
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Suchen, z. B. gwg, Kilometergeld, 55.000 …")
        search_icon(self.search)
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(420)
        self.search.textChanged.connect(self.fill)
        bar.addWidget(self.search, 1)
        self.count = QLabel()
        self.count.setObjectName("hint")
        bar.addWidget(self.count)
        bar.addStretch(1)
        lay.addLayout(bar)
        sp = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self.show_current)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self.link)
        self.view.document().setDocumentMargin(22)
        sp.addWidget(self.list)
        sp.addWidget(self.view)
        sp.setSizes([330, 800])
        sp.setStretchFactor(1, 1)
        lay.addWidget(sp, 1)
        self.search.returnPressed.connect(self.list.setFocus)
        self.fill()

    def refresh(self):
        self.show_current()

    def fill(self, *_):
        cur = self.current_id()
        q = self.search.text().strip()
        treffer = suchen(q)
        self.list.blockSignals(True)
        self.list.clear()
        letzter = None
        for e in treffer:
            if not q and e["bereich"] != letzter:
                letzter = e["bereich"]
                h = QListWidgetItem(letzter)
                h.setFlags(Qt.NoItemFlags)
                f = h.font()
                f.setBold(True)
                h.setFont(f)
                self.list.addItem(h)
            it = QListWidgetItem(("" if q else "   ") + e["titel"])
            it.setData(Qt.UserRole, e["id"])
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.count.setText("" if not q else "nichts gefunden" if not treffer else
                           f"{len(treffer)} Treffer")
        if treffer:
            self.open(treffer[0]["id"] if q or not cur else cur, clear=False)
        else:
            self.view.setHtml(f"<p style='color:{T.d('#6b7280')}'>Dazu gibt es noch keinen Eintrag. Versuch ein kürzeres oder "
                              "anderes Wort.<br><br>Offizielle Infos: <a href='https://www.usp.gv.at/'>usp.gv.at</a>, "
                              "<a href='https://www.wko.at/steuern'>wko.at/steuern</a>, "
                              "<a href='https://www.bmf.gv.at/'>bmf.gv.at</a></p>")

    def current_id(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def open(self, eid, clear=True):
        if clear and self.search.text():
            self.search.clear()
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == eid:
                self.list.setCurrentRow(i)
                self.show_current()
                return

    def show_current(self, *_):
        e = next((x for x in EINTRAEGE if x["id"] == self.current_id()), None)
        if e:
            self.view.setHtml(als_html(e, norm(self.search.text()).split()))

    def link(self, url):
        if url.scheme() == "wiki":
            self.open(url.path() or url.toString().split(":", 1)[1])
        else:
            QDesktopServices.openUrl(QUrl(url))
