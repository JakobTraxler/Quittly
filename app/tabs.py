"""Die Seiten des Hauptfensters."""
from datetime import date, timedelta
import html
import re
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QIcon, QKeySequence, QPainter
from PySide6.QtWidgets import (QApplication, QHeaderView, QStyledItemDelegate, QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTabWidget, QTableWidget,
                               QMenu, QStackedWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
                               QInputDialog, QTreeWidget, QTreeWidgetItem)

from . import dialogs as D
from .abgleich import ART_DOPPELT
from .hilfe import InfoBox, InfoKnopf
from .icons import icon, img, rich, search_icon
from . import docops
from . import theme as T
from .core import ANGEBOT_STATUS, RECHNUNG_STATUS, STATUS_FARBEN, amp, eur, gleicher_ordner, heute_iso, iso_to_de

ACCENT = "#E74011"
GREEN = "#16a34a"
RED = "#dc2626"
MUTED = "#6b7280"
from . import spalten  # noqa: E402
from .tablekit import SORT, SortItem  # noqa: E402,F401


# ====================================================================== Helfer
def cell(text, right=False, data=None, sort=None, color=None, bold=False, ic=None, klasse=None):
    """Tabellenzelle; ic = Icon-Name oder (Name, Farbe)."""
    it = (klasse or SortItem)("" if text is None else str(text))
    if ic:
        n, col = ic if isinstance(ic, tuple) else (ic, color or "#6b7280")
        it.setIcon(icon(n, col, 16))
    if right:
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if data is not None:
        it.setData(Qt.UserRole, data)
    if sort is not None:
        it.setData(SORT, sort)
    if color:
        c = T.d(color)
        if T.dark() and color.lower() in ("#16a34a", "#15803d"):
            c = "#4ade80"
        elif T.dark() and color.lower() in ("#dc2626", "#b91c1c"):
            c = "#f87171"
        it.setForeground(QColor(c))
    if bold:
        it.setFont(_fett())
    return it


def _fett(_f=[]):
    """Eine fette Schrift für alle Zellen (spart Speicher in langen Listen)."""
    if not _f:
        f = SortItem("").font()
        f.setBold(True)
        _f.append(f)
    return _f[0]


def _settings():
    from PySide6.QtCore import QSettings
    return QSettings("Quittly", "Quittly")


def make_table(headers, stretch_col=1, multi=True):
    """Tabelle mit verstellbaren Spaltenbreiten (werden pro Tabelle gespeichert)."""
    import hashlib
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setObjectName("t_" + hashlib.md5("|".join(headers).encode()).hexdigest()[:10])
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.ExtendedSelection if multi else QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(False)
    t.setShowGrid(False)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(36)
    h = t.horizontalHeader()
    h.setStretchLastSection(True)
    h.setMinimumSectionSize(36)
    h.setHighlightSections(False)
    h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    h.setToolTip("Spaltenbreite: Trennlinie ziehen · Doppelklick auf die Trennlinie = passend · "
                 "Rechtsklick = zurücksetzen")
    h.setContextMenuPolicy(Qt.CustomContextMenu)
    h.customContextMenuRequested.connect(lambda pos: _header_menu(t, pos))
    h.sectionResized.connect(lambda *_: _save_widths(t))
    t._defaults, t._haupt = {}, stretch_col
    t.setWordWrap(False)
    t.setSortingEnabled(True)
    t._wache = _Breitenwache(t)
    return t


def _save_widths(t):
    """Merkt sich Breiten nur, wenn wirklich jemand an der Trennlinie gezogen hat – nicht beim Vergrößern des Fensters."""
    from PySide6.QtWidgets import QApplication
    if t.property("sized") and not t.property("restoring") and (
            t.horizontalHeader().underMouse() and QApplication.mouseButtons() & Qt.LeftButton):
        _settings().setValue(f"breite/{t.objectName()}", [t.columnWidth(c) for c in range(t.columnCount())])


_KURZ = re.compile(r"^\W*(\d[\d.,:/ ]*(€|km|h|Std\.?|%|MB|KB)?|—|–)?\W*$")


def _fest(t, c):
    """Spalte mit Betrag, Datum, Menge oder Bedienelement: darf nie abgeschnitten werden. → (fest, rechtsbündig)"""
    kopf = t.horizontalHeaderItem(c)
    if kopf and kopf.text() in ("Typ", "Nummer", "Rechnung", "Kd.-Nr.", "Telefon", "Konto") and t.rowCount():
        return True, False
    n = rechts = zahl = voll = 0
    for r in range(min(t.rowCount(), 60)):
        if t.cellWidget(r, c):
            return True, False
        it = t.item(r, c)
        if it is None or t.columnSpan(r, c) > 1:
            continue
        n += 1
        voll += bool(it.text())
        rechts += bool(it.textAlignment() & int(Qt.AlignRight))
        zahl += bool(_KURZ.match(it.text()))
    return bool(n and (rechts > n / 2 or zahl == n and voll)), bool(n and rechts > n / 2)


def _auto_widths(t):
    """Spalten so breit wie nötig. Wird es eng, geben nur Textspalten nach; ist Platz übrig, bekommen sie ihn."""
    n = t.columnCount()
    h = t.horizontalHeader()
    sicht = sorted((c for c in range(n) if not t.isColumnHidden(c)), key=h.visualIndex)
    if not sicht:
        return
    t.setProperty("restoring", True)
    breit, fest = {}, set()
    pfeil = h.sortIndicatorSection()

    def kopfbreit(c):                                   # Qt rechnet überall Platz für den Sortierpfeil ein
        return h.sectionSizeHint(c) - (0 if c == pfeil else 16)
    for c in sicht:
        f, rechts = _fest(t, c)
        kopf = kopfbreit(c)
        inhalt = t.sizeHintForColumn(c) + (10 if f else 6)
        breit[c] = max(inhalt, kopf, 48)
        if f:
            fest.add(c)
        else:
            breit[c] = min(breit[c], 420)
        it = t.horizontalHeaderItem(c)
        if it:
            it.setTextAlignment((Qt.AlignRight if rechts else Qt.AlignLeft) | Qt.AlignVCenter)
    platz = t.viewport().width() - 3
    text = [c for c in sicht if c not in fest]
    summe = sum(breit.values())
    if summe > platz and text:                          # zu eng: lange Texte kürzen, die längsten zuerst
        haupt = getattr(t, "_haupt", None)           # wichtigste Spalte (Beschreibung, Titel) bleibt am längsten lesbar
        mind = {c: min(breit[c], max(kopfbreit(c), 180 if c == haupt else 80)) for c in text}
        zuviel = summe - platz
        while zuviel > 0:
            luft = [c for c in text if breit[c] > mind[c]]
            if not luft:
                break
            m = max(breit[c] for c in luft)
            lang = [c for c in luft if breit[c] == m]
            naechste = max([breit[c] for c in luft if breit[c] < m] + [mind[c] for c in lang])
            ab = min(m - naechste, max(zuviel // len(lang), 1)) or 1
            for c in lang:
                k = min(ab, breit[c] - mind[c])
                breit[c] -= k
                zuviel -= k
    elif summe < platz and text:                        # Platz übrig: auf die Textspalten verteilen
        teil = (platz - summe) // len(text)
        for c in text:
            breit[c] += teil
    for c in sicht:
        t.setColumnWidth(c, int(breit[c]))
    t.setProperty("restoring", False)
    _refit_last(t, int(breit[sicht[-1]]))


def _apply_widths(t):
    saved = _settings().value(f"breite/{t.objectName()}")
    if saved and len(saved) <= t.columnCount():
        t.setProperty("restoring", True)
        for c in range(t.columnCount()):            # die ganz rechte Spalte füllt danach den Rest aus
            if t.isColumnHidden(c):
                continue
            w = int(saved[c]) if c < len(saved) else 0
            if w < 20:                              # war beim Merken ausgeblendet
                w = min(max(t.sizeHintForColumn(c) + 8, t.horizontalHeader().sectionSizeHint(c)), 320)
            t.setColumnWidth(c, max(w, t.sizeHintForColumn(c) + 8 if _fest(t, c)[0] else 0))
        t.setProperty("restoring", False)
        _refit_last(t)
    else:
        _auto_widths(t)
    t.setProperty("sized", True)


def _refit_last(t, mindestens=60):
    """Letzte Spalte neu an die Fensterbreite anpassen (sonst rutschen rechtsbündige Beträge aus dem Bild)."""
    h = t.horizontalHeader()
    t.setProperty("restoring", True)
    h.setStretchLastSection(False)
    c = max([c for c in range(t.columnCount()) if not t.isColumnHidden(c)] or [0], key=h.visualIndex)
    if sum(t.columnWidth(k) for k in range(t.columnCount()) if k != c and not t.isColumnHidden(k)) + mindestens <= t.viewport().width():
        t.setColumnWidth(c, mindestens)
        h.setStretchLastSection(True)
    else:                                               # passt nicht ins Fenster: volle Breite behalten und rollen
        t.setColumnWidth(c, mindestens)
    t.setProperty("restoring", False)


class _Breitenwache(QObject):
    """Fenster größer oder kleiner → Spalten neu verteilen."""

    def __init__(self, t):
        super().__init__(t)
        self.t, self.w = t, 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.los)
        t.viewport().installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() in (QEvent.Resize, QEvent.Show) and o.width() != self.w:
            self.w = o.width()
            self.timer.start()
        return False

    def los(self):
        if self.t.property("sized"):
            _apply_widths(self.t)


def _header_menu(t, pos):
    from PySide6.QtWidgets import QMenu
    m = QMenu(t)
    m.addAction("Spaltenbreiten passend machen", lambda: (_settings().remove(f"breite/{t.objectName()}"), _auto_widths(t)))
    m.exec(t.horizontalHeader().mapToGlobal(pos))


class Filling:
    """with Filling(table): … – Sortierung beim Befüllen kurz ausschalten."""

    def __init__(self, t):
        self.t = t

    def __enter__(self):
        self.t.setSortingEnabled(False)
        self.t.blockSignals(True)
        self.t.setUpdatesEnabled(False)
        self.t.clearSpans()
        self.t.setRowCount(0)
        self.t._fill_n = 0                  # add_row zählt mit – Zeilen werden blockweise angelegt (schneller)
        return self.t

    def __exit__(self, *a):
        n = getattr(self.t, "_fill_n", None)
        if n is not None:
            self.t.setRowCount(n)
            self.t._fill_n = None
        if hasattr(self.t, "_sp"):
            self.t._sp.fuellen()
        self.t.setUpdatesEnabled(True)
        self.t.blockSignals(False)
        grouped = bool(getattr(self.t, "_grouped", False))
        self.t.setSortingEnabled(not grouped)          # gruppiert: Reihenfolge = Monate
        self.t.horizontalHeader().setSortIndicatorShown(not grouped)
        _apply_widths(self.t)


def add_row(t, items):
    n = getattr(t, "_fill_n", None)
    if n is not None:                       # innerhalb von Filling: Platz in Blöcken reservieren
        r = n
        t._fill_n = n + 1
        if r >= t.rowCount():
            t.setRowCount(r + 256)
    else:
        r = t.rowCount()
        t.insertRow(r)
    for c, it in enumerate(items):
        if it is not None:
            t.setItem(r, c, it)
    return r


def selected_ids(table):
    rows = sorted({i.row() for i in table.selectedIndexes()})
    return [table.item(r, 0).data(Qt.UserRole) for r in rows
            if table.item(r, 0) and table.item(r, 0).data(Qt.UserRole) is not None]


def such_feld(text, slot):
    """Suchfeld – in jedem Bereich gleich breit und ganz rechts oben."""
    s = QLineEdit()
    s.setPlaceholderText(text)
    search_icon(s)
    s.setClearButtonEnabled(True)
    s.setFixedWidth(270)
    s.textChanged.connect(slot)
    return s


def new_button(items, primary_text="+ Neu"):
    """Einheitlicher Hauptknopf „+ Neu ▾“ (bei nur einer Art ein normaler Knopf). items = [(Text, Funktion)]."""
    from PySide6.QtWidgets import QToolButton, QMenu
    if len(items) == 1:                           # überall derselbe Knopf an derselben Stelle; was angelegt wird, sagt der Hinweis
        b = button(primary_text, items[0][1], "primary")
        b.setToolTip(items[0][0])
        return b
    tb = QToolButton()
    tb.setText(f"{primary_text} ▾")
    tb.setObjectName("primaryTool")
    tb.setPopupMode(QToolButton.InstantPopup)
    m = QMenu(tb)
    for text, fn in items:
        if text == "-":
            m.addSeparator()
        else:
            m.addAction(text, fn)
    tb.setMenu(m)
    return tb


def row_menu(table, build, neu=()):
    """Rechtsklick-Menü für eine Liste. build(menu, ids) füllt es (ids = markierte Zeilen, ≥1).
    neu = [(Text, Funktion)] für den Rechtsklick auf die leere Fläche.
    Ein Rechtsklick auf eine nicht markierte Zeile markiert zuerst nur diese."""
    from PySide6.QtWidgets import QMenu
    table.setContextMenuPolicy(Qt.CustomContextMenu)

    def show(pos):
        idx = table.indexAt(pos)
        if not idx.isValid():
            leer_menue(table, pos, neu)
            return
        if idx.row() not in {i.row() for i in table.selectedIndexes()}:
            table.selectRow(idx.row())
        ids = selected_ids(table)
        if not ids:
            return
        m = QMenu(table)
        build(m, ids)
        from .rechtsklick import kopieren_anhaengen
        kopieren_anhaengen(m, table, idx)
        if not m.isEmpty():
            m.exec(table.viewport().mapToGlobal(pos))
    table.customContextMenuRequested.connect(show)


def leer_menue(table, pos, neu):
    from PySide6.QtWidgets import QMenu
    m = QMenu(table)
    for text, fn in neu:
        m.addAction(text, fn)
    if not m.isEmpty():
        m.exec(table.viewport().mapToGlobal(pos))


def selected_id(table):
    r = table.currentRow()
    if r < 0 or not table.item(r, 0):
        return None
    return table.item(r, 0).data(Qt.UserRole)


def button(text, fn, kind=""):
    """Knopf. „icon-name|Text“ zeigt links ein Icon."""
    ic, _, rest = text.partition("|")
    b = QPushButton(f" {rest}" if rest else text)
    if rest:
        b.setIcon(icon(ic, "#ffffff" if kind == "primary" else "#374151", 16))
    b.clicked.connect(lambda *_: fn())      # Qt schickt „angehakt“ (False) mit – das darf nie beim Empfänger landen
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    return b


def header(title, subtitle="", color=None):
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 6)
    color = T.c(color) if color else T.accent()
    bar = QFrame()
    bar.setObjectName("headBar")
    bar.setFixedSize(5, 34)
    bar.setStyleSheet(f"background:{color}; border-radius:2px")
    l.addWidget(bar)
    v = QVBoxLayout()
    v.setSpacing(0)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    from .tutorial import knopf
    k = knopf(title)
    if k is None:
        v.addWidget(t)
    else:
        z = QHBoxLayout()
        z.setSpacing(10)
        z.addWidget(t)
        z.addWidget(k, 0, Qt.AlignVCenter)
        z.addStretch()
        v.addLayout(z)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("pageSub")
        s.setWordWrap(True)
        v.addWidget(s)
    l.addLayout(v, 1)
    w.title_label = t
    return w


def hint(text):
    l = QLabel(text)
    l.setWordWrap(True)
    l.setObjectName("hint")
    return l


KAT_ROLE = Qt.UserRole + 5


def cat_cell(b):
    """Kategorie-Zelle: Text + Pfeil; Daten für den Dropdown beim Anklicken."""
    name = b["kat_name"] or "Nicht zugeordnet"
    it = cell(f"{name}  ▾", sort=name, color="#d97706" if name == "Nicht zugeordnet" else None,
              bold=name == "Nicht zugeordnet")
    it.setData(KAT_ROLE, (b["id"], b["art"], b["kategorie_id"]))
    it.setFlags(it.flags() | Qt.ItemIsEditable)
    it.setToolTip("Klicken, um die Kategorie zu ändern")
    return it


class CategoryDelegate(QStyledItemDelegate):
    def __init__(self, tab):
        super().__init__(tab.table)
        self.tab = tab

    def createEditor(self, parent, option, index):
        item = self.tab.table.item(index.row(), index.column())
        data = item.data(KAT_ROLE) if item else None
        if not data:
            return None
        bid, art, kat = data

        def changed(k, it=item, bid=bid, art=art):
            self.tab.set_cat(bid, k)
            name = next((c["name"] for c in self.tab.main.db.categories(art) if c["id"] == k), "")
            self.tab.table.blockSignals(True)
            it.setText(f"{name}  ▾")
            it.setData(SORT, name)
            it.setData(KAT_ROLE, (bid, art, k))
            it.setForeground(QColor(T.d("#d97706")) if name == "Nicht zugeordnet" else self.tab.table.palette().text())
            f = it.font()
            f.setBold(name == "Nicht zugeordnet")
            it.setFont(f)
            self.tab.table.blockSignals(False)
        cb = category_combo(self.tab.main.db, art, kat, changed)
        cb.setParent(parent)
        QTimer.singleShot(0, cb.showPopup)
        return cb

    def setEditorData(self, editor, index):
        pass

    def setModelData(self, editor, model, index):
        pass


def category_combo(db, art, current, on_change):
    cb = QComboBox()
    cb.setObjectName("cellCombo")
    for c in db.categories(art):
        cb.addItem(c["name"], c["id"])
    cb.insertSeparator(cb.count())
    cb.addItem("Kategorien anpassen …", "__anpassen__")
    i = cb.findData(current)
    cb.setCurrentIndex(max(i, 0))
    if cb.currentText() == "Nicht zugeordnet":
        cb.setProperty("warn", True)
    cb._prev = cb.currentIndex()

    def changed(_):
        if cb.currentData() == "__anpassen__":
            cb.blockSignals(True)
            cb.setCurrentIndex(cb._prev)
            cb.blockSignals(False)
            w = cb.window()
            main = getattr(w, "settings", None) and w
            if main:
                main.go("einstellungen")
                main.settings.zeige("Buchhaltung")
            return
        cb._prev = cb.currentIndex()
        on_change(cb.currentData())
    cb.currentIndexChanged.connect(changed)
    cb.setFocusPolicy(Qt.StrongFocus)
    cb.wheelEvent = lambda e: e.ignore()       # Mausrad scrollt die Liste, nicht die Auswahl
    return cb


def open_belege(db, bid, parent):
    att = db.attachments(bid)
    if not att:
        QMessageBox.information(parent, "Kein Beleg", "Zu dieser Buchung ist noch kein Beleg hinterlegt.\n"
                                "Doppelklick auf eine andere Spalte öffnet die Buchung – dort „Hinzufügen …“.")
        return
    for a in att:
        D.open_file(db.data_dir / a["pfad"])


_CLIP = None


def belege_cell(n):
    """Beleg-Spalte: Büroklammer-Icon + Anzahl (bzw. blasser Strich, wenn kein Beleg)."""
    global _CLIP
    if not n:
        return cell("—", sort=0, color="#c0c4cc")
    if _CLIP is None:
        _CLIP = icon("clip", T.accent(), 16)
    it = cell(str(n), sort=n, color="#374151")
    it.setIcon(_CLIP)
    it.setToolTip(f"{n} Beleg(e) – Doppelklick öffnet")
    return it


# ====================================================================== Übersicht
class BarChart(QWidget):
    """Monats-/Jahresbalken (Einnahmen grün, Ausgaben rot) + optional kumulierte Gewinn-Linie."""

    def __init__(self):
        super().__init__()
        self.data = []
        self.line = None
        self.setMinimumHeight(230)

    def set_data(self, data, line=None):
        self.data = data
        self.line = line
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        left, bottom, top = 78, 28, 30
        vals = [max(e, a) for _, e, a in self.data] + list(self.line or []) + [1]
        mx = max(vals)
        mn = min([0.0] + list(self.line or []))
        span = (mx - mn) or 1
        ph = h - top - bottom

        def ypos(v):
            return top + ph * (mx - v) / span
        f = p.font()
        f.setPointSize(8)
        p.setFont(f)
        for i in range(5):
            v = mx - span * i / 4
            y = ypos(v)
            p.setPen(QColor(T.d("#eef0f3")))
            p.drawLine(left, int(y), w - 10, int(y))
            p.setPen(QColor(T.d("#9ca3af")))
            p.drawText(QRectF(0, y - 8, left - 8, 16), Qt.AlignRight | Qt.AlignVCenter, eur(v))
        if mn < 0:
            p.setPen(QColor(T.d("#c4c9d1")))
            p.drawLine(left, int(ypos(0)), w - 10, int(ypos(0)))
        n = max(len(self.data), 1)
        slot = (w - left - 10) / n
        bw = min(slot * 0.3, 22)
        y0 = ypos(0)
        for i, (label, e, a) in enumerate(self.data):
            x = left + slot * i + slot / 2
            for j, (v, col) in enumerate(((e, GREEN), (a, RED))):
                bh = ph * max(v, 0) / span
                p.setBrush(QBrush(QColor(col)))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(QRectF(x - bw - 1 + j * (bw + 2), y0 - bh, bw, bh), 3, 3)
            p.setPen(QColor(T.d("#6b7280")))
            p.drawText(QRectF(x - slot / 2, h - bottom + 6, slot, 18), Qt.AlignCenter, label)
        legend = [("Einnahmen", GREEN), ("Ausgaben", RED)]
        if self.line:
            from PySide6.QtGui import QPen
            acc = QColor(T.d("#1f2937"))
            pts = [(left + slot * i + slot / 2, ypos(v)) for i, v in enumerate(self.line)]
            p.setPen(QPen(acc, 2.2))
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                p.drawLine(int(x1), int(y1), int(x2), int(y2))
            p.setBrush(QColor(T.surface()))
            for x, y in pts:
                p.drawEllipse(QRectF(x - 3.5, y - 3.5, 7, 7))
            legend.append(("Gewinn (kumuliert)", T.d("#1f2937")))
        x = left
        for t, col in legend:
            p.setBrush(QColor(col))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(x, 6, 11, 11, 3, 3)
            p.setPen(QColor(T.d("#374151")))
            p.drawText(x + 17, 16, t)
            x += 30 + p.fontMetrics().horizontalAdvance(t)


class Card(QFrame):
    def __init__(self, title, color):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        t = QLabel(title.upper())
        t.setObjectName("cardTitle")
        self.value = QLabel("–")
        self.value.setStyleSheet(f"font-size:26px; font-weight:700; color:{T.d(color)}")
        self.sub = QLabel("")
        self.sub.setObjectName("hint")
        self.trend = QLabel("")
        self.trend.setObjectName("trend")
        lay.addWidget(t)
        lay.addWidget(self.value)
        lay.addWidget(self.trend)
        lay.addWidget(self.sub)

    def set_trend(self, cur, prev, prev_label, good_up=True):
        if prev is None or abs(prev) < 0.01:
            self.trend.setVisible(False)
            return
        diff = (cur - prev) / abs(prev) * 100
        up = diff >= 0
        good = up if good_up else not up
        col = ("#4ade80" if good else "#f87171") if T.dark() else ("#15803d" if good else "#b91c1c")
        bg = T.d("#ecfdf5" if good else "#fef2f2")
        arrow = "▲" if up else "▼"
        self.trend.setText(f"<span style='color:{col}; background:{bg}; font-weight:600'>&nbsp;{arrow} "
                           f"{abs(diff):.0f} %&nbsp;</span> <span style='color:#9ca3af'>{prev_label}</span>")
        self.trend.setVisible(True)


def _bar_css(col, pct, radius):
    if pct >= 0.995:
        return f"background:{col}; border-radius:{radius}px"
    tr = T.d("#eef0f3")
    return (f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {col}, stop:{pct:.3f} {col}, "
            f"stop:{pct + 0.002:.3f} {tr}, stop:1 {tr}); border-radius:{radius}px")


class RankList(QFrame):
    """Kleine Rangliste mit Balken (Top-Kunden, größte Ausgaben)."""

    def __init__(self, title, color):
        super().__init__()
        self.setObjectName("card")
        self.color = color
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 12, 16, 12)
        self.lay.setSpacing(6)
        t = QLabel(title.upper())
        t.setObjectName("cardTitle")
        self.lay.addWidget(t)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(7)
        self.lay.addLayout(self.rows)
        self.lay.addStretch()

    def set_items(self, items, empty="Noch keine Daten"):
        while self.rows.count():
            w = self.rows.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        if not items:
            l = hint(empty)
            self.rows.addWidget(l)
            return
        mx = max(v for _, v, _ in items) or 1
        for name, v, extra in items:
            w = QWidget()
            g = QGridLayout(w)
            g.setContentsMargins(0, 0, 0, 0)
            g.setHorizontalSpacing(8)
            g.setVerticalSpacing(3)
            n = QLabel(name)
            n.setToolTip(name)
            n.setMinimumWidth(40)
            a = QLabel(eur(v))
            a.setStyleSheet("font-weight:600")
            a.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            bar = QFrame()
            bar.setFixedHeight(6)
            pct = min(max(v / mx, 0.02), 1.0)
            bar.setStyleSheet(_bar_css(self.color, pct, 3))
            g.addWidget(n, 0, 0)
            g.addWidget(a, 0, 1)
            g.addWidget(bar, 1, 0, 1, 2)
            if extra:
                n.setText(f"{name}  <span style='color:#9ca3af'>{extra}</span>")
            g.setColumnStretch(0, 1)
            self.rows.addWidget(w)


class TodoCard(QFrame):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 12, 16, 12)
        self.lay.setSpacing(4)
        t = QLabel("WAS IST NOCH ZU TUN?")
        t.setObjectName("cardTitle")
        self.lay.addWidget(t)
        self.box = QVBoxLayout()
        self.box.setSpacing(2)
        self.lay.addLayout(self.box)
        self.lay.addStretch()

    def set_items(self, items):
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        if not items:
            ok = QLabel(img("haken", "#16a34a") + "&nbsp;<span style='color:#16a34a; font-weight:600'>Alles erledigt</span> "
                        "<span style='color:#9ca3af'>– keine offenen Punkte</span>")
            self.box.addWidget(ok)
            return
        for n, text, target, col in items:
            b = QPushButton(f"{n}  {amp(text)}   →")
            b.setObjectName("todoItem")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton#todoItem {{ border-left: 3px solid {col}; }}")
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.setMinimumWidth(60)
            key, art = target if isinstance(target, tuple) else (target, None)
            b.clicked.connect(lambda _=False, k=key, a=art: self.main.go(k, a))
            self.box.addWidget(b)


class LimitCard(QFrame):
    """Fortschritt Richtung Kleinunternehmer-Umsatzgrenze (55.000 €, 10 % Toleranz im laufenden Jahr)."""
    TITEL = "KLEINUNTERNEHMER-GRENZE"
    GRENZE = 55000.0
    TOLERANZ = 60500.0

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)
        t = QLabel(self.TITEL)
        t.setObjectName("cardTitle")
        lay.addWidget(t)
        self.val = QLabel()
        self.val.setStyleSheet("font-size:18px; font-weight:700")
        lay.addWidget(self.val)
        self.bar = QFrame()
        self.bar.setFixedHeight(10)
        lay.addWidget(self.bar)
        self.sub = hint("")
        lay.addWidget(self.sub)
        lay.addStretch()

    def _show(self, wert, grenze):
        pct = max(0.0, wert / grenze)
        col = "#16a34a" if pct < 0.75 else ("#d97706" if pct < 0.95 else "#dc2626")
        self.bar.setStyleSheet(_bar_css(col, max(min(pct, 1.0), 0.005), 5))
        self.val.setText(f"{pct * 100:.1f} %".replace(".", ",") + f"  <span style='font-size:12px; font-weight:400; "
                         f"color:#6b7280'>{eur(wert)} von {eur(grenze)}</span>")

    def set_value(self, umsatz):
        self._show(umsatz, self.GRENZE)
        if umsatz <= self.GRENZE:
            self.sub.setText(f"Noch {eur(self.GRENZE - umsatz)} Umsatz bis zur Grenze (brutto, pro Jahr).")
        elif umsatz <= self.TOLERANZ:
            self.sub.setText(f"Grenze überschritten, aber noch in der 10-%-Toleranz (bis {eur(self.TOLERANZ)}): In diesem "
                             "Jahr bleibst du umsatzsteuerfrei, ab dem nächsten Jahr fällt Umsatzsteuer an. Bitte "
                             "Steuerberatung fragen.")
        else:
            self.sub.setText(f"Auch die 10-%-Toleranz ({eur(self.TOLERANZ)}) ist überschritten – ab dem Umsatz, der darüber "
                             "geht, ist Umsatzsteuer zu verrechnen. Bitte Steuerberatung fragen.")


class SvsCard(LimitCard):
    """Fortschritt Richtung Versicherungsgrenze der SVS (Gewinn, Neue Selbständige ohne Gewerbeschein)."""
    TITEL = "SVS-GRENZE (OHNE GEWERBESCHEIN)"

    def set_value(self, gewinn, grenze, year):
        self._show(max(gewinn, 0.0), grenze)
        if gewinn <= grenze:
            self.sub.setText(f"Noch {eur(grenze - max(gewinn, 0.0))} Gewinn bis zur Versicherungsgrenze {year}.")
        else:
            self.sub.setText("Grenze überschritten – das musst du der SVS melden. Bitte dort nachfragen, was für dich gilt.")


class NextJobsCard(QFrame):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(4)
        t = QLabel("NÄCHSTE AUFTRÄGE")
        t.setObjectName("cardTitle")
        lay.addWidget(t)
        self.box = QVBoxLayout()
        self.box.setSpacing(2)
        lay.addLayout(self.box)
        lay.addStretch()

    def set_jobs(self, jobs):
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        if not jobs:
            self.box.addWidget(hint("Keine anstehenden Termine. Neue Aufträge legst du im Reiter „Aufträge“ an."))
            return
        db = self.main.db
        for j in jobs:
            c = db.one("SELECT * FROM contacts WHERE id=?", (j["contact_id"],)) if j["contact_id"] else None
            when = iso_to_de(j["datum"]) + (f", {j['zeit']}" if j["zeit"] else "")
            b = QPushButton(f"{when}   {amp(j['titel']) or '(ohne Titel)'}" + (f"  ·  {amp(db.contact_label(c))}" if c else "")
                            + (f"  ·  {amp(j['ort'])}" if j["ort"] else ""))
            b.setObjectName("todoItem")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton#todoItem {{ border-left: 3px solid "
                            f"{QColor(db.job_status_info(j['status'])['farbe']).darker(140).name()}; }}")
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.setMinimumWidth(60)
            b.setToolTip(f"Status: {j['status']} – Klick öffnet den Auftrag")
            b.clicked.connect(lambda _=False, jid=j["id"]: self.open(jid))
            self.box.addWidget(b)

    def open(self, jid):
        from .jobs import JobDialog
        JobDialog(self.main, jid, self).exec()
        self.main.changed()


OV_OPTIONEN = [("vergleich", "Vergleich mit dem Vorjahr"), ("auftraege", "Nächste Aufträge"),
               ("todo", "Was ist noch zu tun?"),
               ("grenze", "Kleinunternehmer-Grenze"), ("svs", "SVS-Grenze (Sozialversicherung)"), ("linie", "Gewinn-Linie im Diagramm"),
               ("kunden", "Top-Kunden"), ("ausgaben", "Größte Ausgaben"), ("kennzahlen", "Summen pro Kennzahl (E1a)")]


class OverviewTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("content")
        sc.setWidget(inner)
        outer.addWidget(sc)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 6, 0)
        self.head = header("Übersicht")
        cust = QToolButton()
        cust.setText("Anpassen")
        cust.setIcon(icon("einstellungen", "#374151", 16))
        cust.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        cust.setPopupMode(QToolButton.InstantPopup)
        cust.setCursor(Qt.PointingHandCursor)
        cust.setToolTip("Auswählen, was in der Übersicht angezeigt wird")
        from PySide6.QtWidgets import QMenu
        m = QMenu(cust)
        self.opt_actions = {}
        for key, label in OV_OPTIONEN:
            a = m.addAction(label)
            a.setCheckable(True)
            a.toggled.connect(lambda on, k=key: self.set_option(k, on))
            self.opt_actions[key] = a
        cust.setMenu(m)
        self.basis = QComboBox()
        self.basis.addItem("nach Zahlungsdatum (Steuer)", "steuer")
        self.basis.addItem("nach Leistungsdatum", "leistung")
        self.basis.setToolTip("Steuer: zählt, wann das Geld geflossen ist (bzw. ein abweichend eingetragenes Steuerjahr).\n"
                              "Leistungsdatum: zeigt Einnahmen/Ausgaben im Monat der Leistung – nur zur Ansicht, "
                              "Exporte bleiben steuerlich.")
        self.basis.setCurrentIndex(max(self.basis.findData(main.db.setting("uebersicht_basis", "steuer")), 0))
        self.basis.currentIndexChanged.connect(lambda *_: (self.main.db.set_setting("uebersicht_basis",
                                                                                     self.basis.currentData()),
                                                           self.refresh()))
        self.head.layout().addWidget(self.basis, 0, Qt.AlignTop)
        self.head.layout().addWidget(cust, 0, Qt.AlignTop)
        lay.addWidget(self.head)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.c_ein = Card("Einnahmen", GREEN)
        self.c_aus = Card("Ausgaben (steuerlich)", RED)
        self.c_gew = Card("Gewinn", "#111827")
        self.c_off = Card("Offene Rechnungen", "#b45309")
        for c in (self.c_ein, self.c_aus, self.c_gew, self.c_off):
            cards.addWidget(c)
        lay.addLayout(cards)
        mid = QHBoxLayout()
        mid.setSpacing(12)
        self.next_jobs = NextJobsCard(main)
        self.todo = TodoCard(main)
        self.limit = LimitCard()
        mid.addWidget(self.next_jobs, 2)
        mid.addWidget(self.todo, 2)
        self.svs = SvsCard()
        lims = QVBoxLayout()
        lims.setSpacing(12)
        lims.addWidget(self.limit)
        lims.addWidget(self.svs)
        mid.addLayout(lims, 1)
        lay.addLayout(mid)
        chart_box = QFrame()
        chart_box.setObjectName("card")
        cl = QVBoxLayout(chart_box)
        self.chart = BarChart()
        cl.addWidget(self.chart)
        lay.addWidget(chart_box)
        ranks = QHBoxLayout()
        ranks.setSpacing(12)
        self.r_kunden = RankList("Top-Kunden", GREEN)
        self.r_ausgaben = RankList("Größte Ausgaben", RED)
        ranks.addWidget(self.r_kunden)
        ranks.addWidget(self.r_ausgaben)
        lay.addLayout(ranks)
        row = QHBoxLayout()
        self.cat = make_table(["Art", "Kategorie", "Kennzahl E1a", "Summe"], multi=False)
        self.cat.setMinimumHeight(300)
        row.addWidget(self.cat, 3)
        self.years = make_table(["Jahr", "Einnahmen", "Ausgaben", "Gewinn"], stretch_col=0, multi=False)
        self.years.setMinimumHeight(300)
        row.addWidget(self.years, 2)
        lay.addLayout(row, 1)
        self.hint = hint("")
        lay.addWidget(self.hint)

    def opt(self, key):
        return self.main.db.setting(f"uebersicht_{key}", "1") != "0"

    def set_option(self, key, on):
        self.main.db.set_setting(f"uebersicht_{key}", "1" if on else "0")
        self.refresh()

    def refresh(self):
        db, year = self.main.db, self.main.year()
        for key, a in self.opt_actions.items():
            a.blockSignals(True)
            a.setChecked(self.opt(key))
            a.blockSignals(False)
        basis = self.basis.currentData() or "steuer"
        s = db.summary(year, basis=basis)
        self.head.title_label.setText((f"Übersicht {year}" if year else "Übersicht – alle Jahre")
                                      + (" · nach Leistungsdatum" if basis == "leistung" else ""))
        self.c_ein.value.setText(eur(s["einnahmen"]))
        self.c_aus.value.setText(eur(s["ausgaben"]))
        self.c_gew.value.setText(eur(s["gewinn"]))
        self.c_off.value.setText(eur(s["offen"]))
        cnt = db.document_counts()
        parts = [f"{cnt[st][0]}× {st}" for st in ("Offen", "Überfällig", "Entwurf") if st in cnt]
        self.c_off.sub.setText(" · ".join(parts) if parts else "alles bezahlt")
        self.c_ein.sub.setText("Rechnungen zählen ab „Bezahlt“")
        self.c_aus.sub.setText("inkl. AfA, ohne Privatanteile")
        self.c_gew.sub.setText("unter 730 € → steuerfrei (Veranlagungsfreibetrag)" if year and 0 <= s["gewinn"] <= 730
                               else ("Verlust – wird mit dem Lohn ausgeglichen" if year and s["gewinn"] < 0 else ""))

        # Vorjahresvergleich
        prev = None
        if year and self.opt("vergleich") and (year - 1) in s["per_year"]:
            today = date.today()
            if year == today.year:
                cut = today.strftime("%m-%d")
                prev = db.summary(year - 1, cutoff=cut, basis=basis)
                lbl = f"zum Vorjahr (bis {today:%d.%m.})"
            else:
                prev = db.summary(year - 1, basis=basis)
                lbl = f"zu {year - 1}"
        for card, key, good in ((self.c_ein, "einnahmen", True), (self.c_aus, "ausgaben", False),
                                (self.c_gew, "gewinn", True)):
            card.set_trend(s[key], prev[key] if prev else None, lbl if prev else "", good)
        self.c_off.trend.setVisible(False)

        # Nächste Aufträge
        self.next_jobs.setVisible(self.opt("auftraege"))
        if self.opt("auftraege"):
            today = date.today().isoformat()
            nxt = [j for j in db.jobs() if j["datum"] and j["datum"] >= today and db.job_open(j)]
            nxt.sort(key=lambda j: (j["datum"], j["zeit"] or ""))
            self.next_jobs.set_jobs(nxt[:4])

        # Zu erledigen
        self.todo.setVisible(self.opt("todo"))
        if self.opt("todo"):
            t = db.todo_counts(year)
            from . import abgleich
            alle = abgleich.proposals(db)
            n_props = len([p for p in alle if p["art"] in abgleich.ART_ZAHLUNG])
            n_dopp = len([p for p in alle if p["art"] == abgleich.ART_DOPPELT])
            items = []
            if t["unzugeordnet"]:
                items.append((t["unzugeordnet"], "Buchung(en) ohne Kategorie – zuordnen", ("buchungen", "offen"), "#d97706"))
            if t["ohne_beleg"]:
                items.append((t["ohne_beleg"], "Ausgabe(n) ohne Beleg – Beleg anhängen", ("buchungen", "ohne_beleg"), RED))
            if t["ueberfaellig"]:
                items.append((t["ueberfaellig"], "Rechnung(en) überfällig – Erinnerung/Mahnung senden", ("rechnung", "Überfällig"), RED))
            if n_props:
                items.append((n_props, "Zahlung(en) können Rechnungen zugeordnet werden – abgleichen", "abgleich",
                              "#2563eb"))
            if n_dopp:
                items.append((n_dopp, "Buchung(en) vermutlich doppelt (Abo + Bankumsatz) – zusammenführen",
                              "abgleich", "#d97706"))
            n_nok = db.bookings_missing_contact()
            if n_nok:
                items.append((n_nok, "Buchung(en) ohne Kontakt (Kontakt gelöscht) – neu zuordnen",
                              ("buchungen", "kontakt_fehlt"), "#d97706"))
            if t["entwurf"]:
                items.append((t["entwurf"], "Rechnungsentwurf/-entwürfe noch nicht abgeschlossen", ("rechnung", "Entwurf"), "#6b7280"))
            from .handybelege import neue_belege
            n_handy = len(neue_belege(self.main.config))
            if n_handy:
                from .kiarbeit import handy_vorschlaege
                vor = handy_vorschlaege(self.main)
                t_ = "neue Handy-Belege" if n_handy > 1 else "neuer Handy-Beleg"
                if vor and n_handy == 1:
                    d_ = vor[0][1]
                    b_ = d_.get("gesamtbetrag_brutto")
                    was = ", ".join(x for x in (str(d_.get("aussteller") or "")[:34], eur(b_) if isinstance(b_, (int, float)) and b_ and str(
                        d_.get("waehrung") or "EUR").upper() in ("EUR", "€") else "") if x)
                    t_ += f": {was}" if was else ", Vorschlag liegt bereit"
                elif vor:
                    t_ += ", Vorschläge liegen bereit" if len(vor) == n_handy else f", {len(vor)} davon schon gelesen"
                items.insert(0, (n_handy, t_ + " – zuordnen", "handy", "#0f766e"))
            offen_gut = db.q("SELECT id FROM bookings WHERE art='E' AND gutschrift_zu IS NULL AND gutschrift_kat IS NULL AND "
                             "kategorie_id IN (SELECT id FROM categories WHERE art='E' AND name LIKE 'Storno%')" + db._priv())
            if offen_gut:
                items.append((len(offen_gut), "Gutschrift(en) noch keiner Ausgabe zugeordnet – öffnen und „Gehört zu“ wählen",
                              ("buchungen", "gutschrift"), "#d97706"))
            gar = db.warranties_ending()
            if gar:
                items.append((len(gar), (f"Garantie endet am {iso_to_de(gar[0]['garantie_bis'])}: {gar[0]['name'][:30]} – Mängel melden?"
                                         if len(gar) == 1 else "Garantien enden in den nächsten 30 Tagen – Mängel melden?"),
                              ("equipment", "garantie"), "#d97706"))
            today = date.today().isoformat()
            late = [j for j in db.jobs() if db.job_late(j, today)]
            if late:
                items.append((len(late), "Auftrag/Aufträge über dem Liefertermin – Bilder liefern", "auftraege", RED))
            self.todo.set_items(items)
        self.limit.setVisible(self.opt("grenze") and bool(year))
        if year:
            # Verkäufe von eigenem Equipment und echter Schadenersatz zählen nicht zur Umsatzgrenze (siehe Steuer-Wiki)
            anlagen = sum(v for (art, name, _kz), v in s["per_cat"].items() if art == "E" and name.startswith(("Anlagenverkauf", "Versicherungsersatz")))
            self.limit.set_value(max(s["einnahmen"] - anlagen, 0))
        grenze = float(db.setting("svs_grenze", "6613.20") or 0)
        self.svs.setVisible(self.opt("svs") and bool(year) and grenze > 0)
        if year and grenze > 0:
            with db.only_business():
                self.svs.set_value(db.summary(year)["gewinn"], grenze, year)

        # Diagramm
        if year:
            mon = ["Jän", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
            line = None
            if self.opt("linie"):
                cum, line = 0.0, []
                last = 12 if year < date.today().year else date.today().month
                for i, (e, a) in enumerate(s["months"]):
                    cum += e - a
                    if i < last:
                        line.append(cum)
            self.chart.set_data([(mon[i], e, a) for i, (e, a) in enumerate(s["months"])], line)
        else:
            self.chart.set_data([(str(y), e, a) for y, (e, a) in sorted(s["per_year"].items())])

        # Ranglisten
        self.r_kunden.setVisible(self.opt("kunden"))
        self.r_ausgaben.setVisible(self.opt("ausgaben"))
        if self.opt("kunden"):
            self.r_kunden.set_items([(n, v, f"{k}×") for n, v, k in db.top_customers(year)],
                                    "Noch keine Einnahmen mit Kunde")
        if self.opt("ausgaben"):
            aus = sorted([(name, v, "") for (art, name, kz), v in s["per_cat"].items() if art == "A" and v > 0],
                         key=lambda x: -x[1])[:5]
            self.r_ausgaben.set_items(aus, "Noch keine Ausgaben")

        show_tab = self.opt("kennzahlen")
        self.cat.setVisible(show_tab)
        self.hint.setVisible(show_tab)
        with Filling(self.cat) as t:
            for (art, name, kz), v in s["per_cat"].items():
                add_row(t, [cell("Einnahme" if art == "E" else "Ausgabe", color=GREEN if art == "E" else RED),
                            cell(name), cell(kz), cell(eur(v), True, sort=v)])
        self.cat.sortItems(0)
        self.years.setVisible(not year)
        with Filling(self.years) as t:
            for y, (e, a) in sorted(s["per_year"].items(), reverse=True):
                add_row(t, [cell(y, sort=y), cell(eur(e), True, sort=e), cell(eur(a), True, sort=a),
                            cell(eur(e - a), True, sort=e - a)])
        self.hint.setText("Die Summen pro Kennzahl kannst du in die Beilage E1a übertragen – Kennzahlen vorher mit "
                          "der aktuellen Ausfüllhilfe des BMF abgleichen. Kategorien mit „Privat“ zählen nicht.")


def delete_bookings(main, ids, parent):
    db = main.db
    if not ids:
        return
    rows = [db.one("SELECT * FROM bookings WHERE id=?", (i,)) for i in ids]
    linked = [r for r in rows if r["invoice_id"]]
    if linked and QMessageBox.question(parent, "Mit Rechnung verknüpft",
                                       f"{len(linked)} der Buchungen gehören zu einer Rechnung. Wenn du sie löschst, "
                                       "steht die Rechnung wieder auf „Offen“. Trotzdem löschen?") != QMessageBox.Yes:
        return
    total = sum(r["betrag"] for r in rows)
    text = (f"„{rows[0]['beschreibung']}“ ({eur(rows[0]['betrag'])})" if len(rows) == 1
            else f"{len(rows)} Buchungen ({eur(total)})")
    if QMessageBox.question(parent, "Löschen?", f"{text} wirklich löschen?\nBelegdateien bleiben im Ordner erhalten.") \
            != QMessageBox.Yes:
        return
    for r in rows:
        if r["invoice_id"]:
            db.run("UPDATE documents SET status='Offen', bezahlt_am=NULL WHERE id=?", (r["invoice_id"],))
        db.delete_booking(r["id"])
    main.changed()


# ====================================================================== Buchungen (Bank + Bar, Einnahmen + Ausgaben)
class BuchungenTab(QWidget):
    """Die Zentrale: alle Einnahmen und Ausgaben – Bank und Bar – in einer Liste mit Filtern."""
    COLS = ["Datum", "Konto", "Beschreibung", "Kontakt", "Kategorie", "Betrag", "Belege", "Auftrag", "Rechnung",
            "Notiz (Doppelklick)"]
    FILTERS = [("alle", "Alle"), ("E", "Einnahmen"), ("A", "Ausgaben"), ("Bank", "Bank"), ("Bar", "Bar"),
               ("offen", "Noch zuordnen"), ("ohne_beleg", "Ohne Beleg"), ("gutschrift", "Gutschrift ohne Ausgabe")]

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.filter = "alle"
        lay = QVBoxLayout(self)
        lay.addWidget(header("Buchungen", "Alle Einnahmen und Ausgaben an einem Ort – aus dem Bankimport oder händisch "
                                          "(Bank oder Bar). Kategorie direkt in der Liste wählen, Doppelklick auf die "
                                          "Büroklammer öffnet den Beleg.", "#2563eb"))
        # Kennzahlen
        kr = QHBoxLayout()
        kr.setSpacing(12)
        self.kpi = {}
        for key, title in (("ein", "Einnahmen"), ("aus", "Ausgaben"), ("gew", "Gewinn"), ("offen", "Noch zuordnen")):
            fr = QFrame()
            fr.setObjectName("kpiWarn" if key == "offen" else "kpiCard")
            v = QVBoxLayout(fr)
            v.setContentsMargins(16, 10, 16, 10)
            v.setSpacing(0)
            t = QLabel(title)
            t.setObjectName("kpiTitle")
            val = QLabel("–")
            val.setObjectName("kpiValue")
            v.addWidget(t)
            v.addWidget(val)
            kr.addWidget(fr, 1)
            self.kpi[key] = (t, val, fr)
            if key == "offen":
                fr.setCursor(Qt.PointingHandCursor)
                fr.mousePressEvent = lambda e: self.set_filter("offen")
        lay.addLayout(kr)
        # Aktionen + Filter
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(new_button([("Einnahme", lambda: self.new("E")), ("Ausgabe", lambda: self.new("A")), ("-", None),
                                  ("Wiederkehrende Buchung …", lambda: self.recurring_from(None))]))
        bar.addSpacing(8)
        self.chips = {}
        for key, text in self.FILTERS:
            c = QPushButton(text)
            c.setObjectName("filterChip")
            c.setCheckable(True)
            c.setCursor(Qt.PointingHandCursor)
            c.clicked.connect(lambda _=False, k=key: self.set_filter(k))
            bar.addWidget(c)
            self.chips[key] = c
        bar.addStretch()
        self.search = such_feld("Suchen …", self.refresh)
        bar.addWidget(self.search)
        lay.addLayout(bar)
        from .listfilter import ListFilter
        self.lf = ListFilter("buchungen", main.db, kunde_label="Alle Kontakte", kategorie=True)
        self.lf.changed.connect(self.refresh)
        lay.addWidget(self.lf)
        self.table = make_table(self.COLS, stretch_col=2)
        self.table.horizontalHeaderItem(9).setText("Notiz")
        self.table.horizontalHeaderItem(9).setToolTip("Doppelklick in die Zelle zum Schreiben")
        self.table._defaults[2] = 300
        self.table._defaults[3] = 170
        self.table._defaults[4] = 240
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.itemChanged.connect(self.note_changed)
        self.table.doubleClicked.connect(self.double)
        # Kategorie: Text in der Zelle, Dropdown erst beim Anklicken (viel schneller als ein Dropdown pro Zeile)
        self.table.setItemDelegateForColumn(4, CategoryDelegate(self))
        spalten.einrichten(self.table, "buchungen", main, self.refresh, bar, self.search, ende=[9])
        # Beleg (PDF/Foto) direkt auf eine Buchungszeile ziehen
        self.table.setAcceptDrops(True)
        self.table.viewport().setAcceptDrops(True)
        self.table.viewport().installEventFilter(self)
        self.table.clicked.connect(lambda idx: idx.column() == 4 and self.table.edit(idx))
        from .dnd import enable_row_drag
        enable_row_drag(self.table, "booking")
        self._hints = {}
        row_menu(self.table, self.context, [("+ Einnahme", lambda: self.new("E")), ("+ Ausgabe", lambda: self.new("A")),
                                            ("+ Wiederkehrende Buchung …", lambda: self.recurring_from(None))])
        self.table.setDragDropMode(QAbstractItemView.DragDrop)
        self.table.sortItems(0, Qt.DescendingOrder)
        lay.addWidget(self.table)
        self.sum = QLabel()
        self.sum.linkActivated.connect(self.main.balance_check)
        self.sum.setAlignment(Qt.AlignRight)
        self.sum.setObjectName("sumLabel")
        lay.addWidget(self.sum)
        self._mark_chips()

    # ------------------------------------------------------------ Filter
    def _mark_chips(self):
        for k, c in self.chips.items():
            c.setChecked(k == self.filter)

    def set_filter(self, key, refresh=True):
        self.filter = key
        self._mark_chips()
        if refresh:
            self.refresh()

    def show_art(self, art, refresh=True):           # für Sprünge aus der Übersicht
        self.set_filter(art if art in dict(self.FILTERS) else "alle", refresh)

    def _passt(self, b):
        f = self.filter
        if f in ("E", "A"):
            return b["art"] == f
        if f in ("Bank", "Bar"):
            return b["zahlungsart"] == f
        if f == "offen":
            return (b["kat_name"] or "Nicht zugeordnet") == "Nicht zugeordnet"
        if f == "ohne_beleg":
            return b["art"] == "A" and not b["n_belege"] and not (b["kat_name"] or "").startswith(("Privat", "Storno"))
        if f == "gutschrift":
            return self._gut_offen(b)
        return True

    @staticmethod
    def _gut_offen(b):
        return b["art"] == "E" and (b["kat_name"] or "").startswith("Storno") and b["gutschrift_zu"] is None \
            and b["gutschrift_kat"] is None

    # ------------------------------------------------------------ Liste
    def refresh(self):
        db, year = self.main.db, self.main.year()
        try:
            saldo = float(db.setting("bank_anfangssaldo", "0") or 0)
        except ValueError:
            saldo = 0.0
        self.lf.fill_contacts()
        self.lf.fill_categories()
        try:
            from .abgleich import booking_hints
            self._hints = booking_hints(db)
        except Exception:  # noqa: BLE001
            self._hints = {}
        allrows = sorted(db.bookings(), key=lambda r: (r["datum"], r["id"]))
        names = {r["id"]: db.contact_label(r) for r in db.contacts()}
        jobs = {j["id"]: j["titel"] or "(Auftrag)" for j in db.jobs()}
        nummern = {d["id"]: d["nummer"] for d in db.documents()}
        alloc = {}
        for r in db.q("SELECT booking_id, document_id FROM payments ORDER BY id"):
            alloc.setdefault(r["booking_id"], []).append(r["document_id"])
        q = self.search.text().strip().lower()
        jahr, out = [], []
        n_offen = n_ohne = n_gut = 0
        for b in allrows:
            if b["zahlungsart"] == "Bank":
                saldo += b["betrag"] if b["art"] == "E" else -b["betrag"]
            if year and db.tax_year(b) != year:
                continue
            jahr.append(b)
            if (b["kat_name"] or "Nicht zugeordnet") == "Nicht zugeordnet":
                n_offen += 1
            if b["art"] == "A" and not b["n_belege"] and not (b["kat_name"] or "").startswith(("Privat", "Storno")):
                n_ohne += 1
            n_gut += self._gut_offen(b)
            if not self._passt(b):
                continue
            if q and q not in f"{b['beschreibung']} {b['notiz'] or ''} {names.get(b['contact_id'], '')}".lower():
                continue
            if not self.lf.match(b["datum"], b["contact_id"], kat=b["kategorie_id"]):
                continue
            out.append(b)
        self.chips["offen"].setText(f"Noch zuordnen  {n_offen}" if n_offen else "Noch zuordnen")
        self.chips["offen"].setProperty("warn", bool(n_offen))
        self.chips["ohne_beleg"].setText(f"Ohne Beleg  {n_ohne}" if n_ohne else "Ohne Beleg")
        self.chips["gutschrift"].setVisible(bool(n_gut) or self.filter == "gutschrift")     # nur, wenn es etwas gibt
        self.chips["gutschrift"].setText(f"Gutschrift ohne Ausgabe  {n_gut}")
        for c in (self.chips["offen"],):
            c.style().unpolish(c)
            c.style().polish(c)
        t = self.table
        t._grouped = self.lf.grouped()
        if t._grouped:
            out.sort(key=lambda b: (b["datum"], b["id"]), reverse=True)

        def month_sum(rows):
            e_ = sum(b["betrag"] for b in rows if b["art"] == "E")
            a_ = sum(b["betrag"] for b in rows if b["art"] == "A")
            return "  /  ".join(x for x in ((f"+{eur(e_)}" if e_ else ""), (f"−{eur(a_)}" if a_ else "")) if x) \
                or eur(0)
        with Filling(t):
            if t._grouped:
                from .listfilter import add_group_row, month_label
                last = None
                for b in out:
                    if b["datum"][:7] != last:
                        last = b["datum"][:7]
                        grp = [x for x in out if x["datum"][:7] == last]
                        add_group_row(t, f"{month_label(b['datum'])}  ·  {len(grp)} "
                                         f"{'Buchung' if len(grp) == 1 else 'Buchungen'}  ·  "
                                         f"{month_sum(grp)}", add_row)
                    self._add_booking_row(t, b, names, jobs, nummern, alloc)
            else:
                for b in out:
                    self._add_booking_row(t, b, names, jobs, nummern, alloc)
        self._after_fill(db, year, jahr, out, n_offen, saldo)

    def _add_booking_row(self, t, b, names, jobs, nummern, alloc):
        e = b["art"] == "E"
        betrag = b["betrag"] if e else -b["betrag"]
        tip = f"Privatanteil {int(b['privatanteil'])} %" if b["privatanteil"] else ""
        items = [cell(iso_to_de(b["datum"]), data=b["id"], sort=(b["datum"], b["id"])),
                 cell(self.main.db.zahlungsart_text(b), ic="geld" if b["zahlungsart"] == "Bar" else "bank",
                      color="#92400e" if b["zahlungsart"] == "Bar" else MUTED),
                 cell(b["beschreibung"], bold=True), cell(names.get(b["contact_id"], ""), data=b["contact_id"]),
                 cat_cell(b),
                 cell(("+" if e else "−") + eur(b["betrag"]), True, sort=betrag, color=GREEN if e else RED,
                      bold=True),
                 belege_cell(b["n_belege"]), cell(jobs.get(b["job_id"], ""), color="#db2777",
                                                  data=b["job_id"]),
                 cell(", ".join(nummern.get(x, "") for x in alloc.get(b["id"], [b["invoice_id"]] if
                                                                      b["invoice_id"] else [])),
                      data=(alloc.get(b["id"]) or ([b["invoice_id"]] if b["invoice_id"] else [None]))[0]),
                 cell(b["notiz"] or "")]
        if tip:
            items[5].setToolTip(tip)
        hint_ = self._hints.get(b["id"])
        if hint_ and not items[8].text():
            dopp = hint_["art"] == ART_DOPPELT
            items[8].setText("doppelt?" if dopp else f"{hint_['nummern']}?")
            items[8].setIcon(icon("tauschen" if dopp else "idee", "#d97706" if dopp else "#2563eb", 16))
            items[8].setForeground(QColor(T.d("#d97706" if dopp else "#2563eb")))
            items[8].setToolTip(hint_["text"] + "\nRechtsklick → „Vorschlag übernehmen“")
        if b["steuerjahr"] and int(b["steuerjahr"]) != int(b["datum"][:4]):
            items[0].setText(items[0].text() + f"  → {b['steuerjahr']}")
            items[0].setToolTip(f"Steuerlich im Jahr {b['steuerjahr']} (abweichend vom Zahlungsdatum)")
        elif b["leistungsdatum"]:
            items[0].setToolTip(f"Leistungsdatum: {iso_to_de(b['leistungsdatum'])}")
        if b["privat"]:
            items[2].setIcon(icon("brille", "#7c3aed", 16))
            items[2].setToolTip("Privat – nur im Privatmodus sichtbar, nie in Steuer-Exporten")
        fest = items[0].flags() & ~Qt.ItemIsEditable
        for it in items[:9]:
            it.setFlags(fest)
        add_row(t, items)

    def _after_fill(self, db, year, jahr, out, n_offen, saldo):
        # Kennzahlen (steuerlich – ohne Privat, mit Privatanteil)
        s = db.summary(year) if year else None
        if s:
            ein, aus, gew = s["einnahmen"], s["ausgaben"], s["gewinn"]
        else:
            ein = sum(db.steuerlich(b) for b in jahr if b["art"] == "E")
            aus = sum(db.steuerlich(b) for b in jahr if b["art"] == "A")
            gew = ein - aus
        suffix = f" {year}" if year else " gesamt"
        self.kpi["ein"][0].setText("Einnahmen" + suffix)
        self.kpi["aus"][0].setText("Ausgaben" + suffix)
        self.kpi["ein"][1].setText(f"<span style='color:{T.d(GREEN)}'>{eur(ein)}</span>")
        self.kpi["aus"][1].setText(f"<span style='color:{T.d(RED)}'>{eur(aus)}</span>")
        self.kpi["gew"][1].setText(eur(gew))
        self.kpi["offen"][1].setText(f"{n_offen} Buchung{'en' if n_offen != 1 else ''}" if n_offen else "Alles erledigt")
        self.kpi["offen"][2].setProperty("ok", not n_offen)
        for wdg in (self.kpi["offen"][2], self.kpi["offen"][1], self.kpi["offen"][0]):
            wdg.style().unpolish(wdg)
            wdg.style().polish(wdg)
        e_sum = sum(b["betrag"] for b in out if b["art"] == "E")
        a_sum = sum(b["betrag"] for b in out if b["art"] == "A")
        self.sum.setText(f"{len(out)} Buchungen  ·  Eingänge <span style='color:{GREEN}'>{eur(e_sum)}</span>  ·  "
                         f"Ausgänge <span style='color:{RED}'>{eur(a_sum)}</span>  ·  Kontostand Bank laut Quittly: "
                         f"<a href='abgleich' style='color:{T.d('#2563eb')}'>{eur(saldo)}</a>")
        self.sum.setToolTip("Klick auf den Kontostand: mit dem echten Konto abgleichen")

    BELEG_ENDUNGEN = (".pdf", ".jpg", ".jpeg", ".png", ".heic", ".webp", ".tif", ".tiff")

    def _drop_files(self, ev):
        md = ev.mimeData()
        if not md.hasUrls():
            return []
        return [u.toLocalFile() for u in md.urls()
                if u.isLocalFile() and u.toLocalFile().lower().endswith(self.BELEG_ENDUNGEN)]

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.table.viewport() and ev.type() in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            from .dnd import payload
            pl = payload(ev)
            row = self.table.rowAt(ev.position().toPoint().y())
            if pl is not None:
                if pl["kind"] != "doc" or row < 0 or not self.table.item(row, 0) or \
                        self.table.item(row, 0).data(Qt.UserRole) is None:
                    ev.ignore()
                    return True
                if ev.type() != QEvent.Drop:
                    self.table.selectRow(row)
                    ev.setDropAction(Qt.LinkAction)
                    ev.accept()
                    return True
                ev.setDropAction(Qt.LinkAction)
                ev.accept()
                self.link_invoices(self.table.item(row, 0).data(Qt.UserRole), pl["ids"])
                return True
            files = self._drop_files(ev)
            if not files or row < 0 or not self.table.item(row, 0) or self.table.item(row, 0).data(Qt.UserRole) is None:
                return False
            if ev.type() != QEvent.Drop:
                self.table.selectRow(row)
                ev.acceptProposedAction()
                return True
            bid = self.table.item(row, 0).data(Qt.UserRole)
            b = self.main.db.one("SELECT * FROM bookings WHERE id=?", (bid,))
            # eigene Rechnungs-PDF (Name = Rechnungsnummer)? → als Zahlung zuordnen statt anhängen
            inv = []
            for f in list(files):
                d = self.main.db.one("SELECT id FROM documents WHERE typ='Rechnung' AND nummer=?", (Path(f).stem,))
                if d:
                    inv.append(d["id"])
                    files.remove(f)
            ev.acceptProposedAction()
            if inv and b["art"] == "E":
                self.link_invoices(bid, inv)
                if not files:
                    return True
            for f in files:
                self.main.db.add_attachment_file(bid, f)
            ev.acceptProposedAction()
            self.main.statusBar().showMessage(
                f"{len(files)} Beleg(e) an „{b['beschreibung'] or 'Buchung'}“ ({eur(b['betrag'])}) angehängt", 6000)
            self.main.changed()
            return True
        return super().eventFilter(obj, ev)

    def link_invoices(self, bid, doc_ids):
        """Rechnung(en) auf eine Buchung gezogen → Zahlung zuordnen (bei mehreren: verteilen)."""
        db = self.main.db
        b = db.one("SELECT * FROM bookings WHERE id=?", (bid,))
        docs = [db.one("SELECT * FROM documents WHERE id=?", (i,)) for i in doc_ids]
        docs = [d for d in docs if d and d["typ"] == "Rechnung"]
        if not docs:
            QMessageBox.information(self, "Nur Rechnungen", "Auf eine Buchung kann man Rechnungen ziehen – "
                                    "die Zahlung wird dann zugeordnet.")
            return
        if b["art"] != "E" and QMessageBox.question(
                self, "Ausgabe?", "Das ist eine Ausgabe. Trotzdem als Zahlung der Rechnung zuordnen?") != QMessageBox.Yes:
            return
        cur = {r["document_id"] for r in db.allocations(bid)}
        D.AllocationDialog(db, bid, self, preselect=cur | {d["id"] for d in docs}).exec()
        self.main.changed()

    def set_cat(self, bid, kat):
        self.main.db.set_category(bid, kat)
        self.main.changed(refresh=False)

    def double(self, idx):
        if idx.column() == 4:
            return
        if idx.column() == 9:
            return    # Notiz wird direkt bearbeitet
        bid = self.table.item(idx.row(), 0).data(Qt.UserRole)
        it = self.table.item(idx.row(), idx.column())
        rid = it.data(Qt.UserRole) if it else None
        if idx.column() == 6:
            open_belege(self.main.db, bid, self)
        elif idx.column() == 3 and rid:
            self.main.open_item("contact", rid, self)
        elif idx.column() == 7 and rid:
            self.main.open_item("job", rid, self)
        elif idx.column() == 8 and rid:
            self.main.open_item("doc", rid, self)
        else:
            self.edit(bid)

    def note_changed(self, it):
        if it.column() != 9:
            return
        bid = self.table.item(it.row(), 0).data(Qt.UserRole)
        self.main.db.run("UPDATE bookings SET notiz=? WHERE id=?", (it.text(), bid))
        self.main.db.sync_equipment(bid)

    # ------------------------------------------------------------ Aktionen
    def allocate_selected(self):
        bid = selected_id(self.table)
        if not bid:
            QMessageBox.information(self, "Buchung wählen", "Bitte zuerst den Zahlungseingang in der Liste anklicken.")
            return
        if D.AllocationDialog(self.main.db, bid, self).exec():
            self.main.changed()

    def rule_from_selection(self):
        db = self.main.db
        bid = selected_id(self.table)
        if not bid:
            QMessageBox.information(self, "Auswahl", "Klick zuerst eine Buchung an, deren Kategorie schon passt – z. B. "
                                    "„ADOBE“ mit Kategorie „Abos“.")
            return
        b = db.one("SELECT b.*, c.name kat_name FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id "
                   "WHERE b.id=?", (bid,))
        if (b["kat_name"] or "Nicht zugeordnet") == "Nicht zugeordnet":
            QMessageBox.information(self, "Kategorie fehlt", "Wähl zuerst die passende Kategorie für diese Buchung.")
            return
        from PySide6.QtWidgets import QInputDialog
        muster, ok = QInputDialog.getText(self, "Regel erstellen",
                                          f"Buchungen, deren Text das hier enthält, bekommen automatisch die Kategorie\n"
                                          f"„{b['kat_name']}“:", text=(b["beschreibung"] or "").split("*")[0].strip()[:40])
        if not ok or not muster.strip():
            return
        db.run("INSERT INTO rules(muster, art, kategorie_id) VALUES(?,?,?)", (muster.strip(), b["art"], b["kategorie_id"]))
        n = db.apply_rules()
        self.main.changed()
        self.main.statusBar().showMessage(f"Regel gespeichert – {n} weitere Buchung(en) automatisch zugeordnet.", 8000)

    # ------------------------------------------------------------ Rechtsklick
    def context(self, m, ids):
        db = self.main.db
        if len(ids) == 1:
            bid = ids[0]
            b = db.one("SELECT * FROM bookings WHERE id=?", (bid,))
            m.addAction("Bearbeiten", lambda: self.edit(bid))
            m.addAction(icon("clip", "#6b7280", 16), "Belege …", lambda: open_belege(db, bid, self))
            m.addSeparator()
            hint_ = self._hints.get(bid)
            if hint_:
                m.addAction(icon("idee", "#2563eb", 16), f"Vorschlag übernehmen: {hint_['nummern']}",
                            lambda: self.apply_hint(bid))
                if hint_.get("ablehnen"):
                    m.addAction("Nicht doppelt – beide behalten", lambda: (hint_["ablehnen"](), self.main.changed()))
            if b["art"] == "E":
                m.addAction(icon("rechnung", "#6b7280", 16), "Mit Rechnung abgleichen … (auch mehrere)", self.allocate_selected)
            m.addAction(icon("blitz", "#6b7280", 16), "Regel aus dieser Buchung …", self.rule_from_selection)
            m.addAction(icon("wiederholen", "#6b7280", 16), "Als wiederkehrend einrichten …", lambda: self.recurring_from(b))
            if b["job_id"]:
                m.addAction("Auftrag öffnen", lambda: self.main.open_item("job", b["job_id"], self))
            if b["contact_id"]:
                m.addAction("Kontakt öffnen", lambda: self.main.open_item("contact", b["contact_id"], self))
            m.addSeparator()
        km = m.addMenu("Kategorie setzen")
        for art, title in (("E", "Einnahmen"), ("A", "Ausgaben")):
            sub = km.addMenu(title)
            for c in db.categories(art):
                sub.addAction(amp(c["name"]), lambda k=c["id"]: [self.set_cat(i, k) for i in ids])
        if db.one(f"SELECT 1 FROM bookings WHERE art='A' AND id IN ({','.join('?' * len(ids))})", ids):
            an = not all(r["fixkosten"] for r in db.q(f"SELECT fixkosten FROM bookings WHERE art='A' AND id IN "
                                                      f"({','.join('?' * len(ids))})", ids))
            m.addAction("Als Fixkosten markieren" if an else "Fixkosten-Haken entfernen", lambda: self.set_fix(ids, an))
        pm = m.addMenu(icon("brille", "#6b7280", 16), "Privat")
        pm.addAction("Als privat markieren", lambda: self.set_private(ids, 1))
        pm.addAction("Als betrieblich markieren", lambda: self.set_private(ids, 0))
        m.addSeparator()
        if self._hints:
            m.addAction(icon("tauschen", "#6b7280", 16), f"Alle Vorschläge prüfen ({len(self._hints)}) …", self.main_abgleich)
        m.addAction(icon("wiederholen", "#6b7280", 16), "Wiederkehrende verwalten …", lambda: D.RecurringDialog(db, self).exec() and self.main.changed())
        m.addAction("Excel-Vorlage für den Import …", self.excel_template)
        m.addSeparator()
        m.addAction(f"Löschen ({len(ids)})" if len(ids) > 1 else "Löschen", self.delete)

    def apply_hint(self, bid):
        p = self._hints.get(bid)
        if p:
            p["apply"]()
            self.main.changed()
            self.main.statusBar().showMessage(("Zusammengeführt – der Bankumsatz bleibt" if p["art"] == ART_DOPPELT else
                                              f"Zahlung zugeordnet: {p['nummern']}"), 6000)

    def set_fix(self, ids, an):
        self.main.db.run(f"UPDATE bookings SET fixkosten=? WHERE art='A' AND id IN ({','.join('?' * len(ids))})",
                         [int(an)] + list(ids))
        self.main.statusBar().showMessage("Als Fixkosten markiert – zählt für den Vorschlag in der Kalkulation" if an else
                                          "Kein Fixkosten-Haken mehr", 5000)
        self.main.changed()

    def set_private(self, ids, v):
        for i in ids:
            self.main.db.run("UPDATE bookings SET privat=? WHERE id=?", (v, i))
        self.main.changed()

    def recurring_from(self, b):
        pre = None
        if b is not None:
            pre = dict(bezeichnung=b["beschreibung"], art=b["art"], betrag=b["betrag"], kategorie_id=b["kategorie_id"],
                       zahlungsart=self.main.db.zahlungsart_text(b), datum=b["datum"])
        if D.RecurringEditDialog(self.main.db, None, "buchung", self, prefill=pre).exec():
            self.main.db.process_recurring()
            self.main.changed()

    def main_abgleich(self):
        dlg = D.AbgleichDialog(self.main.db, self)
        if dlg.exec():
            self.main.changed()

    def new(self, art):
        za = "Bar" if self.filter == "Bar" else "Bank"
        if D.BookingDialog(self.main.db, art, parent=self, defaults={"zahlungsart": za}).exec():
            self.main.changed()

    def excel_template(self):
        from .importer import create_excel_template
        fn, _ = QFileDialog.getSaveFileName(self, "Excel-Vorlage speichern",
                                            str(Path.home() / "Downloads" / "Buchungen_Vorlage.xlsx"), "Excel (*.xlsx)")
        if fn:
            create_excel_template(self.main.db, fn)
            D.open_file(fn)

    def edit(self, bid=None):
        bid = bid or selected_id(self.table)
        if not bid:
            return
        b = self.main.db.one("SELECT art FROM bookings WHERE id=?", (bid,))
        if D.BookingDialog(self.main.db, b["art"], bid, parent=self).exec():
            self.main.changed()

    def delete(self):
        delete_bookings(self.main, selected_ids(self.table), self)


BankTab = BuchungenTab      # alter Name


# ====================================================================== Equipment
class _EquipTree(QTreeWidget):
    """Baum mit Drag & Drop: Geräte in Gruppen ziehen, Gruppen in Gruppen (Unterordner)."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls() and ev.source() is not self:
            ev.acceptProposedAction()
            return
        super().dragEnterEvent(ev)

    def dragMoveEvent(self, ev):
        if ev.mimeData().hasUrls() and ev.source() is not self:
            it = self.itemAt(ev.position().toPoint())
            if it is not None and it.data(0, EquipmentTab.EID):
                self.setCurrentItem(it)
                ev.acceptProposedAction()
            else:
                ev.ignore()
            return
        super().dragMoveEvent(ev)

    def dropEvent(self, ev):
        if ev.mimeData().hasUrls() and ev.source() is not self:
            it = self.itemAt(ev.position().toPoint())
            ev.acceptProposedAction()
            if it is not None and it.data(0, EquipmentTab.EID):
                self.tab.attach_files(it.data(0, EquipmentTab.EID),
                                      [u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()])
            return
        target = self.itemAt(ev.position().toPoint())
        moved = self.selectedItems()
        ev.ignore()                      # Qt soll nichts selbst umhängen – wir machen das über die Daten
        group = None
        if target is not None:
            group = target.data(0, EquipmentTab.GROUP) if target.data(0, EquipmentTab.GROUP) is not None \
                else target.parent().data(0, EquipmentTab.GROUP) if target.parent() else ""
        else:
            group = ""
        self.tab.move_items(moved, group or "")


class EquipmentTab(QWidget):
    COLS = ["Bezeichnung", "Kaufdatum", "Preis", "Steuerlich", "AfA dieses Jahr", "Restwert", "Seriennummer",
            "Belege", "Garantie", "Notiz"]
    GROUP = Qt.UserRole + 7        # Gruppenpfad, z. B. "Objektive/Zoom"; "" = Ohne Gruppe
    EID = Qt.UserRole

    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.addWidget(header("Equipment", "Alles, was du für deine Arbeit besitzt – in Ordnern wie bei E-Mails. "
                                          "Geräte per Drag & Drop in einen Ordner ziehen, Ordner lassen sich auch "
                                          "ineinander ziehen. Ausgaben mit Kategorie „Arbeitsmittel“ bzw. "
                                          "„Equipment“ erscheinen automatisch. Bis 1.000 € wird sofort abgesetzt "
                                          "(GWG), darüber über die Nutzungsdauer (AfA).", "#7c3aed"))
        bar = QHBoxLayout()
        bar.addWidget(new_button([("Gerät (nur Inventar, ohne Ausgabe)", self.new),
                                  ("Ordner", lambda: self.new_group(self.current_group()))]))
        self.show_old = QComboBox()
        self.show_old.addItems(["Aktuelles Equipment", "Inkl. verkauft/ausgeschieden", "Noch Garantie",
                                "Garantie endet in 30 Tagen"])
        self.show_old.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.show_old)
        bar.addStretch()
        self.search = such_feld("Suchen (Name, Seriennummer, Notiz) …", self.refresh)
        bar.addWidget(self.search)
        lay.addLayout(bar)
        t = _EquipTree(self)
        t.setColumnCount(len(self.COLS))
        t.setHeaderLabels(self.COLS)
        t.setObjectName("equipTree")
        t.setRootIsDecorated(True)
        t.setUniformRowHeights(True)
        t.setAlternatingRowColors(False)
        t.header().setStretchLastSection(True)
        t.setColumnWidth(0, 330)
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(self.context_menu)
        t.itemDoubleClicked.connect(self.double)
        t.itemExpanded.connect(lambda it: self.remember(it, True))
        t.itemCollapsed.connect(lambda it: self.remember(it, False))
        self.tree = t
        spalten.einrichten(t, "equipment", main, self.refresh, bar, self.search, ende=[9])
        lay.addWidget(t)
        self.sum = QLabel()
        self.sum.setAlignment(Qt.AlignRight)
        self.sum.setObjectName("sumLabel")
        lay.addWidget(self.sum)
        self._filling = False

    # ------------------------------------------------------------ Gruppen-Daten
    def groups(self):
        """Alle Ordnerpfade (inkl. übergeordneter und solcher, die nur bei Geräten vorkommen)."""
        db = self.main.db
        out = []
        for g in list(db.liste("equipmentgruppen")) + [e["gruppe"] for e in db.equipment() if e["gruppe"]]:
            parts = [p for p in (g or "").split("/") if p.strip()]
            for i in range(1, len(parts) + 1):
                path = "/".join(parts[:i])
                if path not in out:
                    out.append(path)
        # Leere Vorschlags-Ordner verschiedener Branchen, die dasselbe meinen, nur einmal zeigen (Ordner mit Geräten bleiben immer)
        voll = {(e["gruppe"] or "").split("/")[0] for e in db.equipment()} | {p.split("/")[0] for p in out if "/" in p}
        weg = {p for i, p in enumerate(out) if p not in voll and any(
            gleicher_ordner(p, x) and (x in voll or k < i) for k, x in enumerate(out))}
        return [p for p in out if p not in weg]

    def save_groups(self, groups):
        self.main.db.save_liste("equipmentgruppen", groups)

    def _collapsed(self):
        v = _settings().value("equipment/zugeklappt") or []
        return set([v] if isinstance(v, str) else v)

    def remember(self, it, expanded):
        if self._filling:
            return
        g = it.data(0, self.GROUP)
        if g is None:
            return
        c = self._collapsed()
        (c.discard if expanded else c.add)(g or "_ohne")
        _settings().setValue("equipment/zugeklappt", sorted(c))

    # ------------------------------------------------------------ Anzeige
    def _values(self, e, y):
        db = self.main.db
        if not e["booking_id"]:
            art, afa = "nur Inventar", 0
        elif db.eq_preis(e) < 0.005 and (e["preis"] or 0) > 0:
            art, afa = "zurückgegeben", 0
        elif db.is_gwg(e):
            art, afa = "GWG – sofort abgesetzt", db.afa_plan(e).get(y, 0)
        else:
            art, afa = f"AfA {e['nutzungsdauer']} Jahre", db.afa_plan(e).get(y, 0)
        rw = db.restwert(e, y) if e["booking_id"] else (e["preis"] or 0)
        return art, afa, rw

    def refresh(self):
        db = self.main.db
        y = self.main.year() or date.today().year
        fi = self.show_old.currentIndex()
        heute, bald = heute_iso(), (date.today() + timedelta(days=30)).isoformat()
        rows = [e for e in db.equipment() if not (e["ausgeschieden_am"] and fi != 1)]
        if fi >= 2:
            rows = [e for e in rows if e["garantie_bis"] and heute <= e["garantie_bis"] <= (bald if fi == 3 else "9999")]
        q = self.search.text().strip().lower()
        if q:
            rows = [e for e in rows if q in " ".join(str(e[k] or "") for k in ("name", "seriennummer", "notiz", "gruppe")).lower()]
        groups = self.groups() if fi < 2 and not q else []
        collapsed = self._collapsed() if not q else set()
        sel = {it.data(0, self.EID) for it in self.tree.selectedItems()}
        self._filling = True
        t = self.tree
        t.clear()
        nodes = {}
        purple = QColor(T.d("#5b21b6"))

        def node(path):
            if path in nodes:
                return nodes[path]
            parent = node(path.rsplit("/", 1)[0]) if "/" in path else None
            it = QTreeWidgetItem([path.rsplit("/", 1)[-1] if path else "Ohne Ordner"])
            it.setData(0, self.GROUP, path)
            it.setIcon(0, icon("ordner", "#7c3aed" if path else "#9ca3af", 18))
            f = it.font(0)
            f.setBold(True)
            for c in range(len(self.COLS)):
                it.setFont(c, f)
            it.setForeground(0, purple if path else QColor(T.d("#6b7280")))
            fl = it.flags() | Qt.ItemIsDropEnabled
            it.setFlags(fl | Qt.ItemIsDragEnabled if path else fl & ~Qt.ItemIsDragEnabled)
            (parent.addChild(it) if parent else t.addTopLevelItem(it))
            nodes[path] = it
            it._sum = [0, 0.0, 0.0]          # Anzahl, Anschaffung, Restwert (inkl. Unterordner)
            return it
        for g in groups:
            node(g)
        n = wert = rest = 0.0
        for e in sorted(rows, key=lambda e: e["kaufdatum"] or "", reverse=True):
            g = e["gruppe"] or ""
            parent = node(g)
            art, afa, rw = self._values(e, y)
            weg = bool(e["ausgeschieden_am"])
            it = QTreeWidgetItem([e["name"] + ("  (verkauft)" if weg else ""), iso_to_de(e["kaufdatum"]),
                                  eur(db.eq_preis(e)) if e["booking_id"] else eur(e["preis"]), art, eur(afa) if afa else "", eur(rw), e["seriennummer"] or "",
                                  str(e["n_belege"]) if e["n_belege"] else "",
                                  iso_to_de(e["garantie_bis"]) if e["garantie_bis"] else "", e["notiz"] or ""])
            if e["garantie_bis"]:
                g_da = e["garantie_bis"] >= heute
                it.setForeground(8, QColor(T.d(("#b45309" if e["garantie_bis"] <= bald else "#15803d") if g_da else "#9ca3af")))
                it.setToolTip(8, ("Garantie läuft noch" if g_da else "Garantie abgelaufen")
                              + (f"\n{e['garantie_notiz']}" if e["garantie_notiz"] else ""))
            it.setData(0, self.EID, e["id"])
            if e["n_belege"]:
                it.setIcon(7, icon("clip", "#6b7280", 16))
            it.setFlags((it.flags() | Qt.ItemIsDragEnabled) & ~Qt.ItemIsDropEnabled)
            for c in (2, 4, 5):
                it.setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
            if weg:
                for c in range(len(self.COLS)):
                    it.setForeground(c, QColor(T.d("#9ca3af")))
            parent.addChild(it)
            if e["id"] in sel:
                it.setSelected(True)
            if not weg:
                n += 1
                wert += (db.eq_preis(e) if e["booking_id"] else e["preis"]) or 0
                rest += rw
                p = parent
                while p is not None:
                    p._sum[0] += 1
                    p._sum[1] += (db.eq_preis(e) if e["booking_id"] else e["preis"]) or 0
                    p._sum[2] += rw
                    p = p.parent()
        if "" in nodes and nodes[""].childCount() == 0:
            t.takeTopLevelItem(t.indexOfTopLevelItem(nodes[""]))
            nodes.pop("")
        for path, it in nodes.items():
            cnt, w, r = it._sum
            it.setText(0, f"{it.text(0)}  ({cnt})")
            it.setText(2, eur(w) if cnt else "")
            it.setText(5, eur(r) if cnt else "")
            for c in (2, 5):
                it.setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
                it.setForeground(c, purple)
            it.setExpanded((path or "_ohne") not in collapsed)
        t._sp.fuellen_baum(self.EID, T.d("#9ca3af"))
        self._filling = False
        self._breiten()
        self.sum.setText(f"{int(n)} {'Teil' if n == 1 else 'Teile'}  ·  Anschaffungswert {eur(wert)}  ·  steuerlicher Restwert Ende {y}: {eur(rest)}")

    def _breiten(self):
        """Beträge, Datum und Kaufart immer ganz zeigen; Bezeichnung und Notiz teilen sich den Rest."""
        t = self.tree
        h = t.header()
        rest = t.viewport().width()
        fm = t.fontMetrics()
        alle = []

        def lauf(it):
            alle.append(it)
            for i in range(it.childCount()):
                lauf(it.child(i))
        for i in range(t.topLevelItemCount()):
            lauf(t.topLevelItem(i))
        sicht = sorted((c for c in range(1, t.columnCount()) if not t.isColumnHidden(c)), key=h.visualIndex)
        for c in sicht[:-1]:
            w = max([h.sectionSizeHint(c)] + [fm.horizontalAdvance(it.text(c)) * 11 // 10 + (24 if c != 7 else 44) for it in alle if it.text(c)])
            t.setColumnWidth(c, min(w, 200) if c == 6 or c >= len(self.COLS) else w)
            rest -= t.columnWidth(c)
        t.setColumnWidth(0, max(200, min(rest - 90, 460)))

    def set_all(self, on):
        self._filling = True
        for it in self._all_groups():
            it.setExpanded(on)
        self._filling = False
        _settings().setValue("equipment/zugeklappt", [] if on else
                             sorted((it.data(0, self.GROUP) or "_ohne") for it in self._all_groups()))

    def _all_groups(self):
        out = []

        def walk(it):
            if it.data(0, self.GROUP) is not None:
                out.append(it)
            for i in range(it.childCount()):
                walk(it.child(i))
        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))
        return out

    # ------------------------------------------------------------ Auswahl
    def selected_eids(self):
        return [it.data(0, self.EID) for it in self.tree.selectedItems() if it.data(0, self.EID) is not None]

    def current_group(self):
        it = self.tree.currentItem()
        if it is None:
            return ""
        g = it.data(0, self.GROUP)
        if g is not None:
            return g
        return it.parent().data(0, self.GROUP) if it.parent() else ""

    # ------------------------------------------------------------ Ordner bearbeiten
    def new_group(self, parent=""):
        name, ok = QInputDialog.getText(self, "Neuer Ordner",
                                        f"Name des Ordners{' in „' + parent + '“' if parent else ''}:")
        name = (name or "").strip().replace("/", "-")
        if not ok or not name:
            return
        path = f"{parent}/{name}" if parent else name
        gs = self.groups()
        doppelt = next((x for x in gs if gleicher_ordner(x, path)), None)
        if doppelt and doppelt != path:
            QMessageBox.information(self, "Gibt es schon", f"Dafür gibt es schon den Ordner „{doppelt}“. Umbenennen geht mit Rechtsklick.")
            return
        if path in gs:
            QMessageBox.information(self, "Gibt es schon", f"„{name}“ gibt es hier schon.")
            return
        gs.append(path)
        self.save_groups(gs)
        c = self._collapsed()
        c.discard(parent or "_ohne")
        _settings().setValue("equipment/zugeklappt", sorted(c))
        self.refresh()

    def rename_group(self, path):
        old_name = path.rsplit("/", 1)[-1]
        name, ok = QInputDialog.getText(self, "Ordner umbenennen", "Neuer Name:", text=old_name)
        name = (name or "").strip().replace("/", "-")
        if not ok or not name or name == old_name:
            return
        new = (path.rsplit("/", 1)[0] + "/" + name) if "/" in path else name
        self._repath(path, new)

    def merge_group(self, alt, neu):
        """Alle Geräte und Unterordner von alt nach neu, alt fällt weg."""
        n = sum(1 for e in self.main.db.equipment() if e["gruppe"] == alt or (e["gruppe"] or "").startswith(alt + "/"))
        if n and QMessageBox.question(self, "Ordner zusammenführen?", f"„{alt}“ mit „{neu}“ zusammenführen?\n\n"
                                      f"{n} Gerät{'e' if n != 1 else ''} wander{'n' if n != 1 else 't'} nach „{neu}“, der Ordner „{alt}“ "
                                      "verschwindet.") != QMessageBox.Yes:
            return
        self._repath(alt, neu)

    def _repath(self, old, new):
        db = self.main.db
        if new == old or new.startswith(old + "/"):
            return
        gs = []
        for g in self.groups():
            if g == old or g.startswith(old + "/"):
                g = new + g[len(old):]
            if g not in gs:
                gs.append(g)
        self.save_groups(gs)
        for e in db.equipment():
            g = e["gruppe"] or ""
            if g == old or g.startswith(old + "/"):
                db.run("UPDATE equipment SET gruppe=? WHERE id=?", (new + g[len(old):], e["id"]))
        self.main.changed()

    def delete_group(self, path):
        db = self.main.db
        parent = path.rsplit("/", 1)[0] if "/" in path else ""
        if QMessageBox.question(self, "Ordner löschen?",
                                f"Ordner „{path.rsplit('/', 1)[-1]}“ löschen?\n\nDie Geräte und Unterordner darin "
                                f"wandern eine Ebene nach oben{' nach „' + parent + '“' if parent else ''}. "
                                "Es wird kein Gerät gelöscht.") != QMessageBox.Yes:
            return
        gs = []
        for g in self.groups():
            if g == path:
                continue
            if g.startswith(path + "/"):
                rest = g[len(path) + 1:]
                g = f"{parent}/{rest}" if parent else rest
            if g not in gs:
                gs.append(g)
        self.save_groups(gs)
        for e in db.equipment():
            g = e["gruppe"] or ""
            if g == path:
                db.run("UPDATE equipment SET gruppe=? WHERE id=?", (parent, e["id"]))
            elif g.startswith(path + "/"):
                rest = g[len(path) + 1:]
                db.run("UPDATE equipment SET gruppe=? WHERE id=?", (f"{parent}/{rest}" if parent else rest, e["id"]))
        self.main.changed()

    def move_items(self, items, group):
        """Drag & Drop: Geräte in den Ordner `group`, Ordner werden Unterordner von `group`."""
        db = self.main.db
        changed = False
        for it in items:
            eid = it.data(0, self.EID)
            if eid is not None:
                db.run("UPDATE equipment SET gruppe=? WHERE id=?", (group, eid))
                changed = True
        for it in items:
            g = it.data(0, self.GROUP)
            if g:
                new = f"{group}/{g.rsplit('/', 1)[-1]}" if group else g.rsplit("/", 1)[-1]
                if new != g and not (group == g or group.startswith(g + "/")):
                    self._repath(g, new)
                    changed = False
        if changed:
            self.main.changed()

    def context_menu(self, pos):
        it = self.tree.itemAt(pos)
        m = QMenu(self)
        g = it.data(0, self.GROUP) if it else None
        if it is None:
            m.addAction("+ Gerät", self.new)
            m.addAction("+ Ordner", lambda: self.new_group(""))
        elif g is not None:
            m.addAction("+ Neuer Unterordner", lambda: self.new_group(g))
            if g:
                m.addAction("Umbenennen …", lambda: self.rename_group(g))
                zus = m.addMenu("Zusammenführen mit")
                for path in self.groups():
                    if path != g and not path.startswith(g + "/"):
                        zus.addAction(amp(path.replace("/", " › ")), lambda p=path: self.merge_group(g, p))
                m.addAction("Ordner löschen …", lambda: self.delete_group(g))
                if "/" in g:
                    m.addAction("Eine Ebene nach oben", lambda: self.move_items([it], g.rsplit("/", 1)[0].rsplit("/", 1)[0]
                                                                                if g.count("/") > 1 else ""))
            m.addSeparator()
            m.addAction("+ Neuer Ordner (oberste Ebene)", lambda: self.new_group(""))
        else:
            m.addAction("Bearbeiten …", self.edit)
            m.addAction("Rechnung / Beleg öffnen", self.beleg)
            sub = m.addMenu("Verschieben nach")
            sub.addAction("Ohne Ordner", lambda: self.move_items(self.tree.selectedItems(), ""))
            for path in self.groups():
                sub.addAction(("    " * path.count("/")) + amp(path.rsplit("/", 1)[-1]),
                              lambda p=path: self.move_items(self.tree.selectedItems(), p))
            m.addSeparator()
            m.addAction("Löschen …", self.delete)
            from .rechtsklick import kopieren_anhaengen
            kopieren_anhaengen(m, self.tree, self.tree.indexAt(pos))
        if it is None or g is not None:
            m.addSeparator()
            m.addAction("Alle Ordner aufklappen", lambda: self.set_all(True))
            m.addAction("Alle Ordner zuklappen", lambda: self.set_all(False))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ Aktionen
    def double(self, it, col):
        g = it.data(0, self.GROUP)
        if g is not None:
            if g:
                self.rename_group(g)
            return
        if col == 7:
            self.beleg()
        else:
            self.edit()

    def edit(self, *_):
        ids = self.selected_eids()
        if ids and D.EquipmentDialog(self.main.db, ids[0], self).exec():
            self.main.changed()

    def new(self):
        dlg = D.EquipmentDialog(self.main.db, parent=self)
        if dlg.exec():
            if dlg.eid:
                self.main.db.run("UPDATE equipment SET gruppe=? WHERE id=?", (self.current_group(), dlg.eid))
            self.main.changed()

    def attach_files(self, eid, files):
        db = self.main.db
        e = db.one("SELECT * FROM equipment WHERE id=?", (eid,))
        if not e or not files:
            return
        if not e["booking_id"]:
            QMessageBox.information(self, "Keine Ausgabe", "Dieses Equipment wurde von Hand erfasst und hat keine "
                                    "Ausgabe, an die der Beleg kommen könnte. Lege die Ausgabe unter Buchungen an "
                                    "(Kategorie Equipment) – dann erscheint es hier mit Beleg.")
            return
        for f in files:
            db.add_attachment_file(e["booking_id"], f)
        self.main.statusBar().showMessage(f"{len(files)} Beleg(e) an „{e['name']}“ angehängt", 6000)
        self.main.changed()

    def beleg(self):
        ids = self.selected_eids()
        if not ids:
            return
        e = self.main.db.one("SELECT * FROM equipment WHERE id=?", (ids[0],))
        if e["booking_id"]:
            open_belege(self.main.db, e["booking_id"], self)
        else:
            QMessageBox.information(self, "Kein Beleg", "Manuell erfasstes Equipment hat keine Buchung/keinen Beleg.")

    def delete(self):
        db = self.main.db
        it = self.tree.currentItem()
        if it is not None and it.data(0, self.GROUP) and not self.selected_eids():
            return self.delete_group(it.data(0, self.GROUP))
        ids = self.selected_eids()
        rows = [db.one("SELECT * FROM equipment WHERE id=?", (i,)) for i in ids]
        if any(r["booking_id"] for r in rows):
            QMessageBox.information(self, "Aus Buchung", "Equipment aus einer Ausgabe verschwindet, wenn du bei der "
                                    "Buchung eine andere Kategorie wählst. Verkauft? → Bearbeiten → „Verkauft am“.")
            rows = [r for r in rows if not r["booking_id"]]
        if rows and QMessageBox.question(self, "Löschen?", f"{len(rows)} Eintrag/Einträge löschen?") == QMessageBox.Yes:
            for r in rows:
                db.run("DELETE FROM equipment WHERE id=?", (r["id"],))
            self.main.changed()


# ====================================================================== Rechnungen & Angebote
class DocumentsTab(QWidget):
    COLS = ["Typ", "Kunde", "Nummer", "Ausgestellt am", "Fällig / gültig bis", "Betrag", "Status", "Bezahlt am",
            "Auftrag", ""]

    def __init__(self, main):
        super().__init__()
        self.main = main
        outer = QVBoxLayout(self)
        kopf = header("Angebote & Rechnungen", "Status direkt in der Liste ändern, Rechtsklick für alle "
                                               "Aktionen. Doppelklick öffnet.")
        outer.addWidget(kopf)
        self.inner = QTabWidget()
        outer.addWidget(self.inner, 1)
        pg = QWidget()
        lay = QVBoxLayout(pg)
        lay.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        bar.addWidget(new_button([("Rechnung", lambda: self.new("Rechnung")),
                                  ("Angebot", lambda: self.new("Angebot"))]))
        self.filter = QComboBox()
        self.filter.addItems(["Alle", "Rechnungen", "Angebote"])
        self.filter.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.filter)
        from .listfilter import ListFilter
        self.lf = ListFilter("rechnungen", main.db, kunde_typ=None,
                             status=["Entwurf", "Offen", "Überfällig", "Bezahlt", "teilweise bezahlt", "Gesendet",
                                     "Angenommen", "Abgelehnt", "Storniert"])
        self.lf.changed.connect(self.refresh)
        bar.addStretch()
        self.search = such_feld("Suchen (Nummer, Kunde, Betreff) …", self.refresh)
        bar.addWidget(self.search)
        lay.addLayout(bar)
        lay.addWidget(self.lf)
        self.table = make_table(self.COLS)
        self.table.horizontalHeaderItem(3).setText("Datum")
        self.table.horizontalHeaderItem(4).setText("Fällig / gültig")
        spalten.einrichten(self.table, "rechnungen", main, self.refresh, bar, self.search, ende=[9], namen={9: "Knöpfe (PDF, Mail, Ordner)"})
        self.table._defaults[1] = 250
        self.table._defaults[6] = 158
        self.table._defaults[8] = 170
        self.table._defaults[9] = 160
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.doubleClicked.connect(self.double)
        from .dnd import enable_row_drag
        enable_row_drag(self.table, "doc")
        row_menu(self.table, self.context, [("+ Rechnung", lambda: self.new("Rechnung")), ("+ Angebot", lambda: self.new("Angebot"))])
        self.table.sortItems(2, Qt.DescendingOrder)
        lay.addWidget(self.table)
        leg = QHBoxLayout()
        for st in ["Entwurf", "Offen", "Bezahlt", "Überfällig", "Storniert", "Gesendet"]:
            l = QLabel(f"<span style='color:{QColor(T.d(STATUS_FARBEN[st])).darker(130).name()}; font-size:15px'>■</span> {st}")
            l.setObjectName("hint")              # nur Erklärung der Zeilenfarben, kein Knopf
            leg.addWidget(l)
        leg.addStretch()
        leg.addWidget(hint("Pfeil-Symbol = importiert · Rechtsklick = alle Aktionen, auch Stornieren und Korrigieren"))
        leg.addWidget(InfoKnopf("storno"))
        lay.addLayout(leg)
        self.sum = QLabel()
        self.sum.setAlignment(Qt.AlignRight)
        self.sum.setObjectName("sumLabel")
        lay.addWidget(self.sum)
        self.inner.addTab(pg, "Übersicht")
        self.tpl_page = QStackedWidget()         # Vorlagen und das Bearbeiten ihres Layouts an einem Ort
        self.tpl_liste = QWidget()
        QVBoxLayout(self.tpl_liste).setContentsMargins(0, 8, 0, 0)
        self.tpl_page.addWidget(self.tpl_liste)
        self.inner.addTab(self.tpl_page, "Vorlagen")
        self._tpl = None
        from .vorlageneditor import EditorSeite
        self.ed_page = EditorSeite(main)
        self.ed_page.zurueck.connect(self._zur_liste)
        self.tpl_page.addWidget(self.ed_page)

        def platz(*_):                                   # beim Layout zählt jeder Zentimeter Höhe
            weg = self.inner.currentWidget() is self.tpl_page and self.tpl_page.currentWidget() is self.ed_page
            kopf.setVisible(not weg)
            self.inner.tabBar().setVisible(not weg)

        self.tpl_page.currentChanged.connect(platz)
        self.inner.currentChanged.connect(platz)
        self._letzter = 0
        self.inner.currentChanged.connect(self._tab_changed)

    def _tab_changed(self, i):
        w, alt = self.inner.widget(i), self.inner.widget(self._letzter)
        if alt is self.tpl_page and w is not alt and not self.darf_weg():
            self.inner.blockSignals(True)
            self.inner.setCurrentIndex(self._letzter)
            self.inner.blockSignals(False)
            return
        self._letzter = i
        if w is self.tpl_page:
            self._zur_liste()
        else:
            self.refresh()

    def _zur_liste(self):
        if self._tpl is None:
            self._tpl = D.TemplateEditor(self.main.db, "Rechnung", self.tpl_liste, embedded=True)
            self._tpl.zum_editor = self._layout_oeffnen
            self.tpl_liste.layout().addWidget(self._tpl)
        if self.ed_page.gespeichert:                     # Layout geändert → hier den neuen Stand zeigen
            typ, tid = self.ed_page.gespeichert
            self.ed_page.gespeichert = None
            self._tpl._stand = None                      # die Eingaben stecken schon im gespeicherten Layout
            self._tpl.typ_cb.setCurrentIndex(self._tpl.typ_cb.findData(typ))
            self._tpl._zeige(tid)
        self.tpl_page.setCurrentWidget(self.tpl_liste)

    def zeige_status(self, status):
        """Sprung aus der Übersicht: nur diese Rechnungen (z. B. „Entwurf“, „Überfällig“)."""
        self.inner.setCurrentIndex(0)
        for w, i in ((self.filter, 1), (self.lf.status, self.lf.status.findData(status))):
            w.blockSignals(True)
            w.setCurrentIndex(i)
            w.blockSignals(False)
        self.search.clear()
        for w in (self.lf.zeit, self.lf.kunde):
            w.setCurrentIndex(0)
        self.lf._emit()

    def _layout_oeffnen(self, typ, tid, werte):
        """„Layout bearbeiten …“ in den Vorlagen: dieselbe Vorlage im Editor öffnen."""
        self.ed_page.laden(typ, tid, werte)
        self.inner.setCurrentWidget(self.tpl_page)
        self.tpl_page.setCurrentWidget(self.ed_page)

    def darf_weg(self):
        if self.tpl_page.currentWidget() is self.ed_page:
            if not self.ed_page.darf_weg():
                return False
            if self.ed_page.gespeichert:                 # Eingaben aus der Liste wurden mitgespeichert
                return True
        return self._tpl is None or self._tpl.darf_weg()

    def context(self, m, ids):
        db = self.main.db
        docs = [self.doc(i) for i in ids]
        if len(docs) == 1:
            d = docs[0]
            st = db.effective_status(d)
            m.addAction("Öffnen", self.edit)
            m.addAction("PDF öffnen", lambda: self.show_pdf(d["id"]))
            m.addAction("PDF exportieren …", lambda: self.export_pdf(d["id"]))
            m.addAction(icon("mail", "#6b7280", 16), "Per E-Mail senden …", lambda: self.mail(d["id"]))
            m.addSeparator()
            if d["typ"] == "Angebot":
                m.addAction("Angebot → Rechnung", self.to_invoice)
            else:
                if st in ("Offen", "Überfällig"):
                    m.addAction("Als bezahlt markieren …", lambda: self.status_changed(d["id"], "Bezahlt"))
                    rest = db.doc_open_amount(d["id"])
                    if rest > 0.004 and db.doc_paid(d["id"]) > 0.004:
                        m.addAction(f"Rest erlassen ({eur(rest)}) …", lambda: self.erlassen(d["id"]))
                    m.addAction("Zahlungserinnerung / Mahnung …", lambda: self.reminder(d["id"]))
                if db.doc_erlassen(d["id"]) > 0.004:
                    m.addAction(f"Erlass zurücknehmen ({eur(db.doc_erlassen(d['id']))})", lambda: (db.rest_erlassen(d["id"], False),
                                                                                                  self.main.changed()))
                if d["nummer"] and st != "Storniert":
                    m.addAction("Korrigieren (Storno + neue Rechnung)", self.correct)
            m.addAction("Duplizieren", self.duplicate)
            if d["typ"] == "Rechnung":
                m.addAction(icon("wiederholen", "#6b7280", 16), "Als wiederkehrende Rechnung einrichten …", lambda: D.RecurringEditDialog(
                    db, None, "rechnung", self, prefill=dict(vorlage_doc=d["id"], bezeichnung=d["betreff"] or "",
                                                            datum=d["datum"])).exec() and self.main.changed())
            if d["job_id"]:
                m.addAction("Auftrag öffnen", lambda: self.main.open_item("job", d["job_id"], self))
            if d["contact_id"]:
                m.addAction("Kunde öffnen", lambda: self.main.open_item("contact", d["contact_id"], self))
            m.addAction(icon("ordner", "#6b7280", 16), "Ordner öffnen", lambda: self.open_folders(d["id"]))
            m.addSeparator()
        sm = m.addMenu("Status setzen")
        typ = {d["typ"] for d in docs}
        opts = (["Offen", "Bezahlt", "Storniert"] if typ == {"Rechnung"} else
                ["Gesendet", "Angenommen", "Abgelehnt"] if typ == {"Angebot"} else [])
        for o in opts:
            sm.addAction(o, lambda o=o: [self.status_changed(d["id"], o) for d in docs])
        sm.setEnabled(bool(opts))
        a = m.addAction(f"Löschen ({len(docs)})" if len(docs) > 1 else "Löschen", self.delete)
        a.setObjectName("danger")

    def refresh(self):
        db = self.main.db
        year = self.main.year()
        self.lf.fill_contacts()
        typ = {1: "Rechnung", 2: "Angebot"}.get(self.filter.currentIndex())
        names = {r["id"]: db.contact_label(r) for r in db.contacts()}
        jobs = {r["id"]: r["titel"] for r in db.q("SELECT id, titel FROM jobs")}
        paid = {r["document_id"]: r["s"] for r in db.q("SELECT document_id, SUM(betrag) s FROM payments "
                                                         "GROUP BY document_id")}
        for r in db.q("SELECT id, erlassen FROM documents WHERE COALESCE(erlassen,0)>0"):
            paid[r["id"]] = paid.get(r["id"], 0.0) + r["erlassen"]
        t = self.table
        q = self.search.text().strip().lower()
        docs = []
        for d in db.documents(typ):
            if year and (d["datum"] or "")[:4] != str(year) and d["status"] not in ("Entwurf",):
                continue
            st = db.effective_status(d)
            total = db.document_total(d["id"])
            open_amt = (abs(total) - paid.get(d["id"], 0.0)) if d["typ"] == "Rechnung" else 0
            st_f = "teilweise bezahlt" if d["typ"] == "Rechnung" and st in ("Offen", "Überfällig") and \
                0.005 < open_amt < abs(total) - 0.005 else st
            kunde = names.get(d["contact_id"]) or (d["empfaenger"] or "").split("\n")[0]
            if not self.lf.match(d["datum"], d["contact_id"]):
                continue
            if self.lf.status is not None and self.lf.status.currentData() and \
                    self.lf.status.currentData() not in (st, st_f):
                continue
            if q and q not in f"{d['nummer'] or ''} {kunde} {d['betreff'] or ''}".lower():
                continue
            docs.append(d)
        t._grouped = self.lf.grouped()
        if t._grouped:
            docs.sort(key=lambda d: (d["datum"] or "", d["id"]), reverse=True)
        sum_re = sum(db.document_total(d["id"]) for d in docs if d["typ"] == "Rechnung" and
                     db.effective_status(d) not in ("Storniert", "Entwurf"))
        sum_open = sum(max(abs(db.document_total(d["id"])) - paid.get(d["id"], 0.0), 0) for d in docs
                       if d["typ"] == "Rechnung" and db.effective_status(d) in ("Offen", "Überfällig"))
        sum_an = sum(db.document_total(d["id"]) for d in docs if d["typ"] == "Angebot" and
                     d["status"] not in ("Abgelehnt", "Storniert"))
        n_re = sum(1 for d in docs if d["typ"] == "Rechnung")
        self.sum.setText(f"{len(docs)} Einträge  ·  Rechnungen ({n_re}): <b>{eur(sum_re)}</b>  ·  davon offen "
                         f"<span style='color:#b45309'>{eur(sum_open)}</span>  ·  Angebote: {eur(sum_an)}"
                         + ("  ·  Entwürfe aus allen Jahren werden angezeigt" if year else ""))
        last_month = [None]
        from .listfilter import add_group_row, month_label
        with Filling(t):
            for d in docs:
                if t._grouped and (d["datum"] or "")[:7] != last_month[0]:
                    last_month[0] = (d["datum"] or "")[:7]
                    grp = [x for x in docs if (x["datum"] or "")[:7] == last_month[0]]
                    gs = sum(db.document_total(x["id"]) for x in grp if x["typ"] == "Rechnung"
                             and x["status"] not in ("Storniert", "Entwurf"))
                    add_group_row(t, f"{month_label(d['datum']) if d['datum'] else 'Ohne Datum'}  ·  {len(grp)} "
                                     f"{'Eintrag' if len(grp) == 1 else 'Einträge'}  ·  Rechnungen {eur(gs)}", add_row)
                st = db.effective_status(d)
                color = QColor(T.d(STATUS_FARBEN.get(st, "#ffffff")))
                kunde = names.get(d["contact_id"]) or (d["empfaenger"] or "").split("\n")[0]
                nummer = d["nummer"] or f"{db.next_number(d['typ'], (d['datum'] or heute_iso())[:4])} (Entwurf)"
                total = db.document_total(d["id"])
                open_amt = (abs(total) - paid.get(d["id"], 0.0)) if d["typ"] == "Rechnung" else 0
                jid = d["job_id"] if "job_id" in d.keys() else None
                items = [cell(d["typ"], data=d["id"]), cell(kunde, data=d["contact_id"]),
                         cell(nummer, sort=d["nummer"] or "~", ic="export" if d["importiert"] else None),
                         cell(iso_to_de(d["datum"]), sort=d["datum"] or ""),
                         cell(iso_to_de(d["faellig"]) if d["faellig"] else ("sofort" if d["typ"] == "Rechnung" else ""),
                              sort=d["faellig"] or d["datum"] or ""),
                         cell(eur(total), True, sort=total, bold=True), cell("", sort=st),
                         cell(iso_to_de(d["bezahlt_am"]) if d["bezahlt_am"] else
                              (f"teilw. – offen {eur(open_amt)}" if 0.005 < open_amt < abs(total) - 0.005 else ""),
                              sort=d["bezahlt_am"] or ""),
                         cell(("↗ " + (jobs.get(jid) or "")) if jid else "", data=jid), cell("")]
                if jid:
                    items[8].setToolTip("Doppelklick öffnet den Auftrag")
                if not d["nummer"]:
                    items[2].setToolTip("Voraussichtliche Nummer: Die bekommt der Entwurf, wenn du ihn jetzt fertigstellst.")
                    nf = items[2].font()
                    nf.setItalic(True)
                    items[2].setFont(nf)
                    items[2].setForeground(QColor(T.d("#6b7280")))
                for it in items:
                    it.setBackground(color)
                    if st == "Storniert":
                        f = it.font()
                        f.setStrikeOut(True)
                        it.setFont(f)
                        it.setForeground(QColor(T.d("#9ca3af")))
                r = add_row(t, items)
                cb = QComboBox()
                cb.setObjectName("cellCombo")
                for o in (RECHNUNG_STATUS if d["typ"] == "Rechnung" else ANGEBOT_STATUS):
                    if (o == "Überfällig" and st != "Überfällig") or (o == "Entwurf" and d["nummer"]):
                        continue
                    cb.addItem(o)
                cb.setCurrentText(st)
                cb.setStyleSheet(f"QComboBox#cellCombo {{ background:{T.d(STATUS_FARBEN.get(st, '#fff'))}; font-weight:600; }}")
                cb.currentTextChanged.connect(lambda new, did=d["id"]: self.status_changed(did, new))
                cb.wheelEvent = lambda e: e.ignore()
                t.setCellWidget(r, 6, self._wrap(cb))
                w = QWidget()
                hl = QHBoxLayout(w)
                hl.setContentsMargins(4, 3, 4, 3)
                hl.setSpacing(2)
                n_rem = db.one("SELECT COUNT(*) n FROM reminders WHERE document_id=?", (d["id"],))["n"]
                actions = [("anzeigen", "PDF öffnen", self.show_pdf, True),
                           ("export", "PDF exportieren (speichern unter …)", self.export_pdf, True),
                           ("mail", "Als E-Mail an den Kunden senden", self.mail, True)]
                n_dirs = len(db.document_folders(d["id"]))
                actions.append(("ordner", f"Foto-Ordner öffnen ({n_dirs})" if n_dirs else
                                "Keine Foto-Ordner verknüpft (im Auftrag oder in der Rechnung verknüpfen)",
                                self.open_folders, bool(n_dirs)))
                if d["typ"] == "Rechnung":
                    actions.append(("mahnung", "Zahlungserinnerung / Mahnung erstellen"
                                    + (f" (bisher {n_rem})" if n_rem else ""), self.reminder,
                                    st in ("Offen", "Überfällig")))
                for key, tip, fn, enabled in actions:
                    b = QToolButton()
                    b.setObjectName("iconBtn")
                    b.setIcon(icon(key, T.accent() if key == "mahnung" and st == "Überfällig" else "#374151", 18))
                    b.setToolTip(tip)
                    b.setEnabled(enabled)
                    b.setCursor(Qt.PointingHandCursor)
                    b.clicked.connect(lambda _=False, did=d["id"], fn=fn: fn(did))
                    hl.addWidget(b)
                if n_rem:
                    badge = QLabel(f"M{n_rem}")
                    badge.setToolTip(f"{n_rem} Erinnerung(en)/Mahnung(en) erstellt")
                    badge.setStyleSheet(f"background:{T.d('#fee2e2')}; color:{'#fca5a5' if T.dark() else '#b91c1c'}; border-radius:8px; padding:1px 6px; "
                                        "font-size:11px; font-weight:600")
                    hl.addWidget(badge)
                hl.addStretch()
                t.setCellWidget(r, 9, w)

    def open_folders(self, did):
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QCursor
        dirs = self.main.db.document_folders(did)
        if len(dirs) == 1:
            if Path(dirs[0]["pfad"]).exists():
                D.open_file(dirs[0]["pfad"])
            else:
                QMessageBox.information(self, "Nicht gefunden", f"Ordner nicht erreichbar:\n{dirs[0]['pfad']}\n\n"
                                        "Ist die externe Festplatte angesteckt?")
            return
        m = QMenu(self)
        for f in dirs:
            ok = Path(f["pfad"]).exists()
            a = m.addAction(icon("ordner", "#0f766e" if ok else "#9ca3af", 16),
                            (f["name"] or Path(f["pfad"]).name) + ("" if ok else "  (nicht verbunden)"),
                            lambda p=f["pfad"]: D.open_file(p))
            a.setEnabled(ok)
        m.exec(QCursor.pos())

    @staticmethod
    def _wrap(widget):
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(4, 3, 4, 3)
        hl.addWidget(widget)
        return w

    def doc(self, did):
        return self.main.db.one("SELECT * FROM documents WHERE id=?", (did,))

    def current(self):
        did = selected_id(self.table)
        return self.doc(did) if did else None

    def dialog(self, typ, did=None):
        return D.DocumentDialog(self.main.db, typ, did, parent=self)

    def new(self, typ):
        self.dialog(typ).exec()
        self.main.changed()

    def edit(self, *_):
        d = self.current()
        if d:
            self.dialog(d["typ"], d["id"]).exec()
            self.main.changed()

    def double(self, idx):
        """Doppelklick: auf Kunde → Kontakt, auf Auftrag → Auftrag, sonst Rechnung/Angebot öffnen."""
        it = self.table.item(idx.row(), idx.column())
        rid = it.data(Qt.UserRole) if it else None
        if idx.column() == 1 and rid:
            return self.main.open_item("contact", rid, self)
        if idx.column() == 8 and rid:
            return self.main.open_item("job", rid, self)
        self.edit()

    # -- Status
    def status_changed(self, did, status):
        from . import docops
        db = self.main.db
        d = self.doc(did)
        if status == db.effective_status(d) or status == "Überfällig":
            self.refresh()
            return
        if d["status"] == "Entwurf":
            if QMessageBox.question(self, "Festschreiben?",
                                    f"{d['typ']} wird jetzt nummeriert, als PDF gespeichert und festgeschrieben. "
                                    "Korrekturen danach über „Korrigieren“ (Storno + neue Fassung). Fortfahren?") \
                    != QMessageBox.Yes:
                self.refresh()
                return
            d = docops.finalize(db, did)
        if status != "Bezahlt":
            weg = [p for p in db.doc_payments(did) if not db.one("SELECT bank_ref FROM bookings WHERE id=?",
                                                                 (p["booking_id"],))["bank_ref"]
                   and len(db.allocations(p["booking_id"])) == 1]
            if weg and QMessageBox.question(
                    self, "Einnahme löschen?", f"Zu {d['nummer']} ist eine Einnahme über {eur(sum(p['betrag'] for p in weg))} "
                    f"gebucht (bar oder selbst eingetragen). Mit dem Status „{status}“ wird sie gelöscht, und dein Gewinn sinkt.\n\n"
                    "Hast du das Geld behalten, brich hier ab. Zum Ändern einer Rechnung nimm „Korrigieren“, dann bleibt die "
                    "Einnahme.\n\nEinnahme löschen und Status ändern?") != QMessageBox.Yes:
                self.refresh()
                return
        if status == "Bezahlt":
            if not D.PaymentDialog(db, d, self).exec():
                self.main.changed()
                return
        else:
            db.release_doc_payments(did)     # Bankumsätze bleiben, nur die Zuordnung wird gelöst
            db.run("UPDATE documents SET status=?, bezahlt_am=NULL WHERE id=?", (status, did))
        self.main.changed()

    # -- Zeilen-Buttons
    def show_pdf(self, did):
        from . import docops
        D.open_file(docops.pdf_file(self.main.db, self.doc(did)))

    def _ensure_final(self, did):
        from . import docops
        d = self.doc(did)
        if d["nummer"]:
            return d
        box = QMessageBox(QMessageBox.Question, "Entwurf versenden",
                          f"Das ist noch ein Entwurf ({d['typ']} ohne fixe Nummer).", parent=self)
        nr = self.main.db.next_number(d["typ"], (d["datum"] or heute_iso())[:4])
        box.setInformativeText(f"Festschreiben vergibt fix die Nummer {nr}. Du kannst ihn aber auch als Entwurf (mit "
                               "Wasserzeichen „ENTWURF“) weitergeben – z. B. zur Abstimmung mit dem Kunden.")
        fin = box.addButton("Festschreiben", QMessageBox.AcceptRole)
        dr = box.addButton("Als Entwurf (Wasserzeichen)", QMessageBox.ActionRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is dr:
            return d
        if box.clickedButton() is not fin:
            return None
        d = docops.finalize(self.main.db, did)
        self.main.changed()
        return d

    def export_pdf(self, did):
        from . import docops
        d = self._ensure_final(did)
        if not d:
            return
        fn, _ = QFileDialog.getSaveFileName(self, "PDF exportieren",
                                            str(Path.home() / "Downloads" / f"{docops.datei_name(d['nummer']) or 'Entwurf'}.pdf"),
                                            "PDF (*.pdf)")
        if fn:
            docops.export_copy(self.main.db, d, fn)
            self.main.statusBar().showMessage(f"Exportiert: {fn}", 6000)

    def mail(self, did):
        from . import docops
        d = self._ensure_final(did)
        if not d:
            return
        D.send_document_mail(self.main.db, d, self)

    def erlassen(self, did):
        db, d = self.main.db, self.doc(did)
        rest = db.doc_open_amount(did)
        if QMessageBox.question(self, "Rest erlassen?", f"Bei {d['nummer']} fehlen noch {eur(rest)}, zum Beispiel wegen Skonto.\n\n"
                                "Wenn du den Rest erlässt, gilt die Rechnung als bezahlt. Als Einnahme zählt weiterhin nur, was wirklich "
                                "gekommen ist. Die Rechnung selbst bleibt unverändert.") == QMessageBox.Yes:
            db.rest_erlassen(did)
            self.main.changed()

    def reminder(self, did):
        d = self.doc(did)
        if D.ReminderDialog(self.main.db, d, self).exec():
            self.main.changed()

    # -- Aktionen
    def correct(self):
        """Festgeschriebene Rechnung korrigieren: Original wird storniert, Kopie als neuer Entwurf."""
        db = self.main.db
        d = self.current()
        if not d:
            QMessageBox.information(self, "Auswahl", "Bitte zuerst eine Rechnung/ein Angebot anklicken.")
            return
        if not d["nummer"]:
            self.edit()
            return
        bezahlt = db.doc_paid(d["id"])
        zahlung = (f"\n\nBereits bezahlt: {eur(bezahlt)}. Die Zahlung bleibt gebucht und gehört dann zur neuen Rechnung."
                   if bezahlt else "")
        if QMessageBox.question(self, "Korrigieren?",
                                f"{d['nummer']} wird auf „Storniert“ gesetzt (bleibt in der Liste) und eine "
                                "bearbeitbare Kopie als neuer Entwurf angelegt. Die korrigierte Fassung bekommt beim "
                                "Festschreiben eine neue Nummer.\n\nTipp: Schick dem Kunden kurz einen Hinweis, dass "
                                f"{d['nummer']} durch die neue Rechnung ersetzt wird." + zahlung) != QMessageBox.Yes:
            return
        nd = {k: d[k] for k in ("typ", "datum", "faellig", "contact_id", "empfaenger", "betreff", "einleitung",
                                "schluss", "lieferdatum", "anrede", "kundennummer", "vorlage_id", "zahlungstext", "job_id", "rechnungsart")}
        new_id = db.save_document(nd, [dict(it) for it in db.document_items(d["id"])])
        db.run("UPDATE documents SET korrektur_von=?, aus_angebot=?, kalk_id=?, kalk_plan=? WHERE id=?",
               (d["id"], d["aus_angebot"], d["kalk_id"], d["kalk_plan"], new_id))
        db.run("UPDATE trips SET rechnung_id=? WHERE rechnung_id=?", (new_id, d["id"]))
        db.move_doc_payments(d["id"], new_id)
        db.run("UPDATE documents SET status='Storniert', bezahlt_am=NULL WHERE id=?", (d["id"],))
        self.main.changed()
        self.dialog(d["typ"], new_id).exec()
        self.main.changed()

    def templates(self):
        typ = "Angebot" if self.filter.currentIndex() == 2 else "Rechnung"
        D.TemplateEditor(self.main.db, typ, self).exec()
        self.main.changed()

    def abgleich(self):
        if D.AbgleichDialog(self.main.db, self).exec():
            self.main.changed()

    def to_invoice(self):
        from . import docops
        db = self.main.db
        d = self.current()
        if not d or d["typ"] != "Angebot":
            QMessageBox.information(self, "Angebot wählen", "Bitte zuerst ein Angebot in der Liste anklicken.")
            return
        from .jobs import offer_to_invoice
        new_id = offer_to_invoice(db, d["id"], self)
        self.main.changed()
        self.dialog("Rechnung", new_id).exec()
        self.main.changed()

    def duplicate(self):
        db = self.main.db
        d = self.current()
        if not d:
            return
        nd = {k: d[k] for k in ("typ", "contact_id", "empfaenger", "betreff", "einleitung", "schluss", "anrede",
                                "kundennummer", "vorlage_id")}
        if d["status"] == "Storniert":               # Ersatz für eine stornierte Rechnung: gehört zum selben Auftrag
            nd.update(job_id=d["job_id"], rechnungsart=d["rechnungsart"])
        nd.update(db.kundendaten(d), datum=heute_iso(), lieferdatum=heute_iso(),
                  faellig=db.default_due(d["typ"], heute_iso(), d["contact_id"], d["vorlage_id"]))
        db.save_document(nd, [dict(it) for it in db.document_items(d["id"])])
        self.main.changed()

    def delete(self):
        db = self.main.db
        ids = selected_ids(self.table)
        docs = [self.doc(i) for i in ids]
        numbered = [d for d in docs if d["nummer"]]
        drafts = [d for d in docs if not d["nummer"]]
        delete = list(drafts)
        fix = [d for d in numbered if d["typ"] == "Rechnung" and not d["importiert"]]
        if fix:                       # in Quittly geschriebene, fertige Rechnungen: nur stornieren, nie löschen
            offen = [d for d in fix if d["status"] != "Storniert"]
            nums = ", ".join(d["nummer"] for d in fix[:6]) + (" …" if len(fix) > 6 else "")
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Information)
            box.setWindowTitle("Fertige Rechnung")
            box.setText(f"<b>{nums}</b> {'ist' if len(fix) == 1 else 'sind'} fertig und bleib{'t' if len(fix) == 1 else 'en'} "
                        "in der Liste.")
            box.setInformativeText("Fertige Rechnungen lassen sich nicht löschen, damit in den Nummern keine Lücke entsteht "
                                   "(7 Jahre aufbewahren)."
                                   + (" Ist sie falsch, stornierst du sie. Sie zählt dann nicht mehr. Für eine berichtigte "
                                      "Fassung: Rechtsklick → „Korrigieren“." if offen else " Stornierte Rechnungen zählen "
                                      "nirgends mit."))
            b_st = box.addButton("Stornieren", QMessageBox.AcceptRole) if offen else None
            box.addButton("Abbrechen" if offen else "OK", QMessageBox.RejectRole)
            box.exec()
            if b_st is None or box.clickedButton() is not b_st:
                return
            for d in offen:
                self.status_changed(d["id"], "Storniert")
            numbered = [d for d in numbered if d not in fix]
            if not numbered and not drafts:
                return
        if numbered:
            nums = ", ".join(d["nummer"] for d in numbered[:6]) + (" …" if len(numbered) > 6 else "")
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Fertige Dokumente löschen?")
            re_imp = any(d["typ"] == "Rechnung" for d in numbered)
            box.setText(f"<b>{nums}</b> wirklich löschen?")
            box.setInformativeText(
                ("Importierte Rechnungen lassen sich löschen, z. B. wenn der Import etwas falsch übernommen hat. Echte, "
                 "verschickte Rechnungen musst du 7 Jahre aufbewahren – dann besser stornieren." if re_imp else
                 "Fertige Angebote kannst du löschen. Das PDF wandert in den Papierkorb des Dokumente-Ordners."))
            b_storno = box.addButton("Stattdessen stornieren", QMessageBox.AcceptRole) if re_imp else None
            b_del = box.addButton("Löschen", QMessageBox.DestructiveRole)
            box.addButton("Abbrechen", QMessageBox.RejectRole)
            if b_storno:
                box.setDefaultButton(b_storno)
            box.exec()
            if b_storno and box.clickedButton() is b_storno:
                for d in numbered:
                    if d["typ"] == "Rechnung" and d["status"] != "Storniert":
                        self.status_changed(d["id"], "Storniert")
                numbered = []
            elif box.clickedButton() is b_del:
                delete += numbered
            else:
                return
        elif drafts and QMessageBox.question(self, "Löschen?", f"{len(drafts)} Entwurf/Entwürfe löschen?") \
                != QMessageBox.Yes:
            return
        if delete:
            for d in delete:
                db.release_doc_payments(d["id"])   # Bankumsatz bleibt, nur die Verknüpfung wird gelöst
                if d["pdf_pfad"]:         # PDF in den Papierkorb der Dokumente (nicht endgültig weg)
                    src = db.resolve(d["pdf_pfad"])
                    if src and Path(src).exists():
                        trash = db.data_dir / "Dokumente" / "_Papierkorb"
                        trash.mkdir(parents=True, exist_ok=True)
                        try:
                            Path(src).replace(trash / Path(src).name)
                        except OSError:
                            pass
                db.run("UPDATE documents SET aus_angebot=NULL WHERE aus_angebot=?", (d["id"],))
                db.run("UPDATE trips SET rechnung_id=NULL WHERE rechnung_id=?", (d["id"],))
                db.run("DELETE FROM document_items WHERE document_id=?", (d["id"],))
                db.run("DELETE FROM documents WHERE id=?", (d["id"],))
            self.main.changed()

    def open_folder(self):
        D.open_file(self.main.db.data_dir / ("Angebote" if self.filter.currentIndex() == 2 else "Rechnungen"))


# ====================================================================== Produkte
class ProductsTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        outer = QVBoxLayout(self)
        outer.addWidget(header("Kalkulation & Produkte", "Drei Fragen in den Grunddaten beantworten, daraus Kalkulationen bauen – "
                                                         "und daraus Produkte, Angebote oder Rechnungen."))
        self.inner = QTabWidget()
        outer.addWidget(self.inner, 1)
        from .kalkulation import GrunddatenPage, KalkulationPage
        self.grund = GrunddatenPage(main, on_change=lambda: None)
        self.inner.addTab(self.grund, "Grunddaten")
        self.kalk = KalkulationPage(main)
        self.inner.addTab(self.kalk, "Kalkulationen")
        pg = QWidget()
        lay = QVBoxLayout(pg)
        lay.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        bar.addWidget(new_button([("Neues Produkt", self.new)]))
        bar.addStretch()
        self.search = such_feld("Suchen (Name, Details) …", self.refresh)
        bar.addWidget(self.search)
        lay.addLayout(bar)
        self.table = make_table(["Name", "Details (2. Zeile)", "Preisart", "Preis"])
        spalten.einrichten(self.table, "produkte", main, self.refresh, bar, self.search, ende=[3])
        self.table.doubleClicked.connect(self.edit)
        row_menu(self.table, lambda m, ids: (m.addAction("Bearbeiten", self.edit), m.addSeparator(),
                                             m.addAction(f"Löschen ({len(ids)})" if len(ids) > 1 else "Löschen",
                                                         self.delete)), [("+ Produkt", self.new)])
        lay.addWidget(self.table)
        self.sum = QLabel()
        self.sum.setAlignment(Qt.AlignRight)
        self.sum.setObjectName("sumLabel")
        lay.addWidget(self.sum)
        self.inner.addTab(pg, "Produkte")
        self.inner.currentChanged.connect(self._tab)

    def _tab(self, i):
        w = self.inner.widget(i)
        if w is self.grund:
            self.grund.fill()
            self.grund.update_labels()
        elif w is self.kalk:
            self.kalk.refresh()

    def refresh(self):
        if self.inner.currentWidget() is self.grund:          # neues Equipment, neue Buchungen: gleich mit aktuellen Werten rechnen
            self.grund.fill()
            self.grund.update_labels()
        from .kalkulation import grund_text
        if hasattr(self, "kalk"):
            self.kalk.refresh()
        q = self.search.text().strip().lower()
        ps = [p for p in self.main.db.products() if not q or q in f"{p['name']} {p['details']} {p['einheit']}".lower()]
        self.sum.setText(f"{len(ps)} Produkt{'e' if len(ps) != 1 else ''} · in Rechnungen über „+ Aus Produkten“ einfügen")
        with Filling(self.table) as t:
            for p in ps:
                add_row(t, [cell(p["name"], data=p["id"], bold=True), cell(p["details"]), cell(p["einheit"]),
                            cell(grund_text(p["grund"], p["inkl"], p["preis"], p["einheit"]) if p["grund"] else
                                 eur(p["preis"]) + ("" if p["einheit"] == "Pauschal" else f" / {p['einheit']}"),
                                 True, sort=p["preis"])])

    def new(self):
        if D.ProductDialog(self.main.db, parent=self).exec():
            self.refresh()

    def edit(self, *_):
        pid = selected_id(self.table)
        if pid and D.ProductDialog(self.main.db, pid, parent=self).exec():
            self.refresh()

    def delete(self):
        ids = selected_ids(self.table)
        if ids and QMessageBox.question(self, "Löschen?", f"{len(ids)} Produkt(e) löschen? Bestehende Rechnungen "
                                        "bleiben unverändert.") == QMessageBox.Yes:
            for pid in ids:
                self.main.db.run("DELETE FROM products WHERE id=?", (pid,))
            self.refresh()


# ====================================================================== Kontakte
class _KontaktItem(SortItem):
    """Die eigenen Daten bleiben oben, egal nach welcher Spalte und in welche Richtung sortiert wird."""
    OBEN = Qt.UserRole + 40

    def __lt__(self, other):
        a, b = bool(self.data(self.OBEN)), bool(other.data(self.OBEN))
        if a != b:
            t = self.tableWidget()
            auf = t is None or t.horizontalHeader().sortIndicatorOrder() == Qt.AscendingOrder
            return a if auf else b
        return super().__lt__(other)


class ContactsTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.addWidget(header("Kontakte", "Kunden und Lieferanten. Deine eigenen Daten stehen immer ganz oben."))
        bar = QHBoxLayout()
        bar.addWidget(new_button([("Kunde", lambda: self.new("Kunde")), ("Lieferant", lambda: self.new("Lieferant"))]))
        self.filter = QComboBox()
        self.filter.addItems(["Alle", "Kunden", "Lieferanten"])
        self.filter.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.filter)
        bar.addStretch()
        self.search = such_feld("Suchen (Name, Ort, E-Mail) …", self.refresh)
        bar.addWidget(self.search)
        lay.addLayout(bar)
        self.dup = QLabel()
        self.dup.setObjectName("bannerDraft")
        self.dup.setWordWrap(True)
        self.dup.setVisible(False)
        lay.addWidget(self.dup)
        self.table = make_table(["Typ", "Firma / Name", "Kd.-Nr.", "Adresse", "E-Mail", "Telefon", "Notiz"])
        spalten.einrichten(self.table, "kontakte", main, self.refresh, bar, self.search, ende=[6])
        self.table.doubleClicked.connect(self.edit)
        row_menu(self.table, self.context, [("+ Kunde", lambda: self.new("Kunde")), ("+ Lieferant", lambda: self.new("Lieferant"))])
        lay.addWidget(self.table)
        self.sum = QLabel()
        self.sum.setAlignment(Qt.AlignRight)
        self.sum.setObjectName("sumLabel")
        lay.addWidget(self.sum)

    def refresh(self):
        db = self.main.db
        dups = db.duplicate_customer_numbers()
        self.dup.setText(img("warnung", "#b45309") + f"&nbsp; Diese Kundennummern sind mehrfach vergeben: {', '.join(dups)}. Bitte bei einem der "
                         "Kontakte eine andere Nummer eintragen (oder leeren – dann vergibt Quittly die nächste freie)."
                         if dups else "")
        self.dup.setVisible(bool(dups))
        f = {1: "Kunde", 2: "Lieferant"}.get(self.filter.currentIndex())
        rows = [r for r in db.contacts() if r["typ"] == "Eigene" or not f or r["typ"] == f]
        q = self.search.text().strip().lower()
        if q:
            rows = [r for r in rows if q in " ".join(str(r[k] or "") for k in ("firma", "name", "strasse", "plz", "ort", "email", "telefon",
                                                                              "kundennummer", "notiz")).lower()]
        nk, nl = (sum(1 for r in rows if r["typ"] == x) for x in ("Kunde", "Lieferant"))
        self.sum.setText(f"{nk} Kunde{'n' if nk != 1 else ''} · {nl} Lieferant{'en' if nl != 1 else ''}")
        with Filling(self.table) as t:
            for c in rows:
                own = c["typ"] == "Eigene"
                adr = ", ".join(x for x in (c["strasse"], f"{c['plz']} {c['ort']}".strip()) if x)
                k = _KontaktItem
                items = [cell("Ich" if own else c["typ"], ic=("stern", T.accent()) if own else None, data=c["id"], sort="0" if own else c["typ"], bold=own, klasse=k),
                         cell(db.contact_label(c), bold=own, klasse=k),
                         cell(c["kundennummer"] or "", ic="warnung" if c["kundennummer"] in dups else None,
                              sort=int(c["kundennummer"]) if (c["kundennummer"] or "").isdigit() else 0,
                              color="#b91c1c" if c["kundennummer"] in dups else None, klasse=k),
                         cell(adr, klasse=k), cell(c["email"], klasse=k), cell(c["telefon"], klasse=k),
                         cell((c["notiz"] or "").replace("\n", " "), klasse=k)]
                if own:
                    for it in items:
                        it.setData(k.OBEN, True)
                        it.setBackground(QColor(T.d("#fff4ef")))
                add_row(t, items)

    def new(self, typ):
        if D.ContactDialog(self.main.db, typ=typ, parent=self).exec():
            self.main.changed()

    def context(self, m, ids):
        db = self.main.db
        if len(ids) == 1:
            c = db.one("SELECT * FROM contacts WHERE id=?", (ids[0],))
            m.addAction("Bearbeiten", self.edit)
            if c and c["typ"] == "Kunde":
                m.addSeparator()
                m.addAction("+ Auftrag für diesen Kunden", lambda: self.new_for(c["id"], "job"))
                m.addAction("+ Angebot", lambda: self.new_for(c["id"], "Angebot"))
                m.addAction("+ Rechnung", lambda: self.new_for(c["id"], "Rechnung"))
            if c:
                m.addAction(icon("mail", "#6b7280", 16), "E-Mail schreiben …", lambda: docops.contact_mail(db, c, self))
            m.addSeparator()
        m.addAction(f"Löschen ({len(ids)}) …" if len(ids) > 1 else "Löschen …", self.delete)

    def new_for(self, cid, what):
        db = self.main.db
        if what == "job":
            from .jobs import JobDialog
            dlg = JobDialog(self.main, None, self)
            i = dlg.kunde.findData(cid)
            if i >= 0:
                dlg.kunde.setCurrentIndex(i)
            dlg.exec()
        else:
            D.DocumentDialog(db, what, None, self, preset={"contact_id": cid}).exec()
        self.main.changed()

    def edit(self, *_):
        cid = selected_id(self.table)
        if cid and D.ContactDialog(self.main.db, cid, parent=self).exec():
            self.main.changed()

    def delete(self):
        db = self.main.db
        free, used = [], []
        for cid in selected_ids(self.table):
            c = db.one("SELECT * FROM contacts WHERE id=?", (cid,))
            if not c or c["typ"] == "Eigene":
                continue
            (used if sum(db.contact_usage(cid).values()) else free).append(c)
        if free and QMessageBox.question(self, "Löschen?", f"{len(free)} Kontakt(e) löschen?") == QMessageBox.Yes:
            for c in free:
                db.run("DELETE FROM contacts WHERE id=?", (c["id"],))
        for c in used:                      # verwendete Kontakte: übertragen oder ohne Kontakt lassen
            if not D.ContactDeleteDialog(db, c["id"], self).exec():
                break
        self.main.changed()


# ====================================================================== Fahrtenbuch
class TripsTab(QWidget):
    COLS = ["Datum", "Zweck", "Von", "Nach", "Kunde", "km", "€/km", "Betrag", "Notiz"]

    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.addWidget(header("Fahrtenbuch", "Betriebliche Fahrten mit dem Privatauto. Das Kilometergeld (amtlich "
                                            "0,50 €/km) zählt automatisch als Ausgabe (Reise- & Fahrtkosten, KZ 9160). "
                                            "Pro Fahrt: Datum, Strecke, Zweck und Kilometer.", "#0891b2"))
        bar = QHBoxLayout()
        bar.addWidget(new_button([("Neue Fahrt", self.new)]))
        bar.addStretch()
        self.search = such_feld("Suchen (Zweck, Ort) …", self.refresh)
        bar.addWidget(self.search)
        lay.addLayout(bar)
        from .listfilter import ListFilter
        self.lf = ListFilter("fahrten", main.db, kunde_typ="Kunde")
        self.lf.changed.connect(self.refresh)
        lay.addWidget(self.lf)
        self.table = make_table(self.COLS)
        self.table.doubleClicked.connect(self.double)
        from .dnd import enable_row_drag
        enable_row_drag(self.table, "trip")
        spalten.einrichten(self.table, "fahrten", main, self.refresh, bar, self.search, ende=[8])
        row_menu(self.table, self.context, [("+ Fahrt", self.new)])
        self.table.sortItems(0, Qt.DescendingOrder)
        lay.addWidget(self.table)
        self.sum = QLabel()
        self.sum.setAlignment(Qt.AlignRight)
        self.sum.setObjectName("sumLabel")
        lay.addWidget(self.sum)

    def refresh(self):
        db = self.main.db
        names = {r["id"]: db.contact_label(r) for r in db.contacts()}
        km_sum = eur_sum = 0.0
        self.lf.fill_contacts()
        q = self.search.text().strip().lower()
        rows = [tr for tr in db.trips(self.main.year()) if self.lf.match(tr["datum"], tr["contact_id"])
                and (not q or q in f"{tr['zweck']} {tr['start']} {tr['ziel']} {tr['notiz'] or ''}".lower())]
        nummern = {d["id"]: d["nummer"] or "Entwurf" for d in db.q("SELECT id, nummer FROM documents")}
        self.table._grouped = self.lf.grouped()
        geld = db.km_geld(db.trips(self.main.year()))
        last = [None]
        from .listfilter import add_group_row, month_label
        with Filling(self.table) as t:
            for tr in rows:
                if t._grouped and tr["datum"][:7] != last[0]:
                    last[0] = tr["datum"][:7]
                    grp = [x for x in rows if x["datum"][:7] == last[0]]
                    gkm = sum(db.trip_km(x) for x in grp)
                    add_group_row(t, f"{month_label(tr['datum'])}  ·  {len(grp)} "
                                     f"{'Fahrt' if len(grp) == 1 else 'Fahrten'}  ·  "
                                     f"{gkm:.0f} km  ·  {eur(sum(geld[x["id"]] for x in grp))}", add_row)
                km = db.trip_km(tr)
                amount = geld[tr["id"]]
                km_sum += km
                eur_sum += amount
                add_row(t, [cell(iso_to_de(tr["datum"]), data=tr["id"], sort=tr["datum"]),
                            cell(tr["zweck"] or "", bold=True, ic=("brille", "#7c3aed") if tr["privat"] else None),
                            cell(tr["start"]), cell(tr["ziel"]), cell(names.get(tr["contact_id"], ""), data=tr["contact_id"]),
                            cell(f"{km:.1f}".replace(".", ",") + (" (H+R)" if tr["hin_zurueck"] else ""), True, sort=km),
                            cell(eur(tr["satz"]), True, sort=tr["satz"]),
                            cell(eur(amount), True, sort=amount, color=RED, bold=True),
                            cell((f"verrechnet ({nummern.get(tr['rechnung_id'], '?')})  " if tr["rechnung_id"] else "")
                                 + (tr["notiz"] or ""), color="#15803d" if tr["rechnung_id"] else None,
                                 ic="haken" if tr["rechnung_id"] else None)])
        km_txt = f"{km_sum:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
        self.sum.setText(f"{len(rows)} Fahrten  ·  {km_txt} km  ·  Kilometergeld: "
                         f"<span style='color:{RED}'>{eur(eur_sum)}</span>" if rows else "Noch keine Fahrten erfasst.")

    def new(self):
        if D.TripDialog(self.main.db, parent=self).exec():
            self.main.changed()

    def context(self, m, ids):
        db = self.main.db
        if len(ids) == 1:
            t = db.one("SELECT * FROM trips WHERE id=?", (ids[0],))
            m.addAction("Bearbeiten", self.edit)
            m.addAction("Duplizieren", self.duplicate)
            if t and t["contact_id"]:
                m.addAction("Kunde öffnen", lambda: self.main.open_item("contact", t["contact_id"], self))
            if t and t["job_id"]:
                m.addAction("Auftrag öffnen", lambda: self.main.open_item("job", t["job_id"], self))
            m.addSeparator()
        pm = m.addMenu(icon("brille", "#6b7280", 16), "Privat")
        pm.addAction("Als privat markieren", lambda: self._priv(ids, 1))
        pm.addAction("Als betrieblich markieren", lambda: self._priv(ids, 0))
        m.addAction(f"Löschen ({len(ids)})" if len(ids) > 1 else "Löschen", self.delete)

    def _priv(self, ids, v):
        for i in ids:
            self.main.db.run("UPDATE trips SET privat=? WHERE id=?", (v, i))
        self.main.changed()

    def double(self, idx):
        it = self.table.item(idx.row(), idx.column())
        if idx.column() == 4 and it and it.data(Qt.UserRole):
            return self.main.open_item("contact", it.data(Qt.UserRole), self)
        self.edit()

    def edit(self, *_):
        tid = selected_id(self.table)
        if tid and D.TripDialog(self.main.db, tid, self).exec():
            self.main.changed()

    def duplicate(self):
        db = self.main.db
        tid = selected_id(self.table)
        if not tid:
            return
        t = db.one("SELECT * FROM trips WHERE id=?", (tid,))
        db.run("INSERT INTO trips(datum,start,ziel,zweck,contact_id,km,hin_zurueck,satz,notiz) VALUES(?,?,?,?,?,?,?,?,?)",
               (heute_iso(), t["start"], t["ziel"], t["zweck"], t["contact_id"], t["km"], t["hin_zurueck"], t["satz"],
                t["notiz"]))
        self.main.changed()

    def delete(self):
        ids = selected_ids(self.table)
        if ids and QMessageBox.question(self, "Löschen?", f"{len(ids)} Fahrt(en) löschen?") == QMessageBox.Yes:
            for i in ids:
                self.main.db.run("DELETE FROM trips WHERE id=?", (i,))
            self.main.changed()


# ====================================================================== Einstellungen
def _dot_icon(col):
    from PySide6.QtGui import QPainter, QPixmap
    pm = QPixmap(60, 60)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(col))
    p.setPen(Qt.NoPen)
    p.drawEllipse(4, 4, 52, 52)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def _page():
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    inner = QWidget()
    sc.setWidget(inner)
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(4, 10, 4, 4)
    return sc, lay


class SettingsTab(QWidget):
    TEXTS = [("mahnung_titel_1", "Stufe 1 – Titel"), ("mahnung_text_1", "Stufe 1 – Text\n{nummer} {datum} {frist}"),
             ("mahnung_titel_2", "Stufe 2 – Titel"), ("mahnung_text_2", "Stufe 2 – Text"),
             ("mahnung_titel_3", "Stufe 3 – Titel"), ("mahnung_text_3", "Stufe 3 – Text"),
             ("mahnung_schluss", "Schlusssatz Mahnungen")]

    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.addWidget(header("Einstellungen"))
        self.tabs = QTabWidget()
        self.tabs.setObjectName("subTabs")
        lay.addWidget(self.tabs, 1)

        # --- Firma
        pg, pl = _page()
        hero = QFrame()
        hero.setObjectName("card")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(22, 20, 22, 20)
        hl.setSpacing(22)
        lv = QVBoxLayout()
        self.logo_prev = QLabel()
        self.logo_prev.setFixedSize(220, 110)
        self.logo_prev.setObjectName("logoBox")
        self.logo_prev.setAlignment(Qt.AlignCenter)
        lv.addWidget(self.logo_prev)
        lb = QHBoxLayout()
        lb.addWidget(button("Logo wählen …", self.choose_logo))
        lb.addWidget(button("Entfernen", lambda: self.set_branding("logo_pfad", "")))
        lv.addLayout(lb)
        lv.addWidget(hint("Erscheint auf Rechnungen und Angeboten. PNG ohne Hintergrund ideal – "
                          "Ränder werden automatisch abgeschnitten."))
        lv.addStretch()
        hl.addLayout(lv)
        rv = QVBoxLayout()
        rv.setSpacing(2)
        self.own_title = QLabel()
        self.own_title.setObjectName("heroTitle")
        self.own_sub = QLabel()
        self.own_sub.setObjectName("pageSub")
        rv.addWidget(self.own_title)
        rv.addWidget(self.own_sub)
        rv.addSpacing(12)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        self.info_cards = {}
        for i, (key, title) in enumerate([("adresse", "ADRESSE"), ("kontakt", "KONTAKT"),
                                          ("bank", "BANKVERBINDUNG"), ("steuer", "STEUER && GEWERBE")]):
            box = QFrame()
            box.setObjectName("infoCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(14, 10, 14, 12)
            t = QLabel(title.replace("&&", "&"))
            t.setObjectName("cardTitle")
            v = QLabel()
            v.setObjectName("infoText")
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.setWordWrap(True)
            bl.addWidget(t)
            bl.addWidget(v)
            bl.addStretch()
            grid.addWidget(box, i // 2, i % 2)
            self.info_cards[key] = v
        rv.addLayout(grid)
        rv.addSpacing(10)
        eb = QHBoxLayout()
        eb.addWidget(button("Firmendaten bearbeiten …", self.edit_own, "primary"))
        eb.addStretch()
        rv.addLayout(eb)
        hl.addLayout(rv, 1)
        pl.addWidget(hero)
        gb = QGroupBox("Name in Seitenleiste && E-Mails")
        fb = QFormLayout(gb)
        self.firmenname = QLineEdit()
        self.firmenname.setPlaceholderText("z. B. Muster Studio")
        fb.addRow("Firmen-/Markenname", self.firmenname)
        fb.addRow("", hint("Steht unter dem Programmnamen in der Seitenleiste, im Fenstertitel und in E-Mails ({firma})."))
        pl.addWidget(gb)
        gbr = QGroupBox("Branche")
        fbr = QFormLayout(gbr)
        from .core import BRANCHEN
        self.branche = QComboBox()
        self.branche.addItems(BRANCHEN)
        fbr.addRow("Ich arbeite als", self.branche)
        lr = QHBoxLayout()
        lr.addWidget(button("Auswahllisten öffnen", lambda: self.zeige("Auswahllisten")))
        lr.addStretch()
        fbr.addRow("Dropdowns anpassen", lr)
        fbr.addRow("", hint("Die Branche bestimmt die Vorschläge (z. B. Auftragsarten, Packlisten, Fragebogen), die "
                            "Symbole im Menü und die zusätzlichen Felder im Auftrag. Beim Wechsel kommen die "
                            "Vorschläge der neuen Branche zu deinen Listen dazu, deine Einträge bleiben."))
        from .core import BRANCHEN_FELDER
        xr = QGridLayout()
        xr.setHorizontalSpacing(18)
        self.br_extra = {}
        for br in BRANCHEN:
            if not BRANCHEN_FELDER.get(br):
                continue
            cb = QCheckBox(amp(br))
            self.br_extra[br] = cb
            xr.addWidget(cb, (len(self.br_extra) - 1) // 3, (len(self.br_extra) - 1) % 3)
        xr.setColumnStretch(3, 1)
        fbr.addRow("Felder anderer Branchen\nzusätzlich einblenden", xr)
        pl.addWidget(gbr)
        pl.addStretch()
        self.tabs.addTab(pg, "Firma")
        self.t_look = self._unter("Darstellung && Anpassen")
        self.t_buch = self._unter("Buchhaltung && Texte")

        # --- Aussehen
        pg, pl = _page()
        top = QHBoxLayout()
        top.addWidget(hint("Farben gelten nur für die Programm-Oberfläche – Rechnungen haben eigene Farben (Vorlagen)."), 1)
        top.addWidget(button("wiederholen|Auf Standard zurücksetzen", self.reset_look))
        pl.addLayout(top)
        gd = QGroupBox("Darstellung")
        dl = QHBoxLayout(gd)
        self.mode_btns = {}
        for key, text in (("hell", "sonne|Hell"), ("dunkel", "mond|Dunkel"), ("system", "system|Wie System")):
            b = QPushButton(" " + text.split("|")[1])
            b.setIcon(icon(text.split("|")[0], "#6b7280", 16))
            b.setObjectName("modeBtn")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumWidth(130)
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k))
            dl.addWidget(b)
            self.mode_btns[key] = b
        dl.addWidget(hint("„Wie System“ folgt der Einstellung von Windows bzw. macOS. Rechnungen bleiben immer weiß."), 1)
        pl.addWidget(gd)
        ga = QGroupBox("Farbschema")
        al = QVBoxLayout(ga)
        al.addWidget(hint("Bestimmt die Akzentfarbe von Quittly: Knöpfe, Auswahl, Symbole, Überschriften und das "
                          "Standard-Programm-Icon. Rechnungen behalten ihre eigene Farbe (Vorlagen)."))
        sw = QHBoxLayout()
        sw.setSpacing(10)
        self.swatches = []
        for name, col in T.SCHEMES:
            b = QToolButton()
            b.setObjectName("swatch")
            b.setCheckable(True)
            b.setFixedSize(86, 70)
            b.setText(name)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIcon(_dot_icon(col))
            b.setIconSize(QSize(30, 30))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=col: self.set_accent(c))
            b.setProperty("farbe", col)
            sw.addWidget(b)
            self.swatches.append(b)
        sw.addStretch()
        al.addLayout(sw)
        cr = QHBoxLayout()
        cr.addWidget(button("Eigene Farbe …", self.custom_accent))
        self.accent_lbl = QLabel()
        self.accent_lbl.setObjectName("hint")
        cr.addWidget(self.accent_lbl)
        cr.addStretch()
        al.addLayout(cr)
        pl.addWidget(ga)
        gn = QGroupBox("Farben der Bereiche (linkes Menü)")
        gl = QGridLayout(gn)
        gl.setHorizontalSpacing(18)
        gl.setVerticalSpacing(8)
        gl.addWidget(hint("Klick aufs Symbol = anderes Symbol wählen · rechts die Farbe von Symbol und "
                          "Überschriften-Balken. Das Menü zeigt die Änderung gleich als Vorschau."), 0, 0, 1, 4)
        self.nav_btns = {}
        from .main_window import NAV
        for i, (key, name, _col) in enumerate(NAV):
            r, c = 1 + i // 2, (i % 2) * 2
            ic = QToolButton()
            ic.setFixedSize(34, 30)
            ic.setIconSize(QSize(20, 20))
            ic.setObjectName("iconPick")
            ic.setPopupMode(QToolButton.InstantPopup)
            ic.setToolButtonStyle(Qt.ToolButtonIconOnly)
            ic.setCursor(Qt.PointingHandCursor)
            ic.setToolTip("Symbol ändern")
            ic.setMenu(self._icon_menu(key))
            lbl = QLabel(name)
            b = QToolButton()
            b.setObjectName("colorPick")
            b.setPopupMode(QToolButton.InstantPopup)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumWidth(170)
            b.setMenu(self._color_menu(key))
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(ic)
            row.addWidget(lbl, 1)
            gl.addLayout(row, r, c)
            gl.addWidget(b, r, c + 1)
            self.nav_btns[key] = (ic, b)
        gl.setColumnStretch(0, 1)
        gl.setColumnStretch(2, 1)
        pl.addWidget(gn)
        gi = QGroupBox("Programmname && Icon")
        fi = QFormLayout(gi)
        self.app_name = QLineEdit()
        fi.addRow("Programmname", self.app_name)
        self.icon_prev = QLabel()
        self.icon_prev.setFixedSize(64, 64)
        self.icon_prev.setObjectName("logoBox")
        self.icon_prev.setAlignment(Qt.AlignCenter)
        ir = QHBoxLayout()
        ir.addWidget(self.icon_prev)
        ir.addWidget(button("Icon wählen …", self.choose_icon))
        ir.addWidget(button("Standard", lambda: self.set_branding("app_icon", "")))
        ir.addStretch()
        fi.addRow("Programm-Icon", ir)
        fi.addRow("", hint("Quadratisches PNG, mind. 256 × 256 px. Gilt für Fenster und Taskleiste. Das Standard-Icon "
                           "nimmt automatisch die Farbe des Farbschemas an."))
        pl.addWidget(gi)
        gx = QGroupBox("Erklärungen")
        fx = QFormLayout(gx)
        self.hilfe_i = QCheckBox("Kleines i neben Feldern und „Anleitung“ neben Überschriften anzeigen")
        fx.addRow("", self.hilfe_i)
        pl.addWidget(gx)
        pl.addStretch()
        self.t_look.addTab(pg, "Darstellung")
        from .auswahllisten import AuswahllistenSeite
        self.listen = AuswahllistenSeite(self.main)
        self.t_look.addTab(self.listen, "Auswahllisten")

        # --- Rechnungen & E-Mail
        (p_re, l_re), (p_an, l_an), (p_ma, l_ma), (p_au, l_au) = _page(), _page(), _page(), _page()
        self.nr_lbl = {}
        for typ, ziel in (("Rechnung", l_re), ("Angebot", l_an)):
            g2 = InfoBox("Rechnungsnummern" if typ == "Rechnung" else "Angebotsnummern", "nummernformat")
            g2v = QVBoxLayout(g2)
            f2 = QFormLayout()
            g2v.addWidget(hint("Texte, Logo, Farbe und " + ("Zahlungsziel" if typ == "Rechnung" else "Gültigkeit") +
                               " stellst du in den Vorlagen ein: Angebote & Rechnungen → Reiter „Vorlagen“ (mit "
                               "Live-Vorschau)."))
            nl = QLabel()
            nl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.nr_lbl[typ] = nl
            nr = QHBoxLayout()
            nr.addWidget(nl)
            nr.addSpacing(12)
            nr.addWidget(button("Format ändern …", lambda typ=typ: self.number_format(typ)))
            nr.addStretch()
            f2.addRow("Nächste Nummer", nr)
            g2v.addLayout(f2)
            ziel.addWidget(g2)
        g2b = QGroupBox("Mahnungen")
        f2b = QFormLayout(g2b)
        self.texts = {}
        for key, label in self.TEXTS:
            e = QPlainTextEdit()
            e.setMaximumHeight(64 if "text" in key or "schluss" in key else 36)
            self.texts[key] = e
            f2b.addRow(label, e)
        l_re.addWidget(g2b)

        # --- E-Mail (gleiche Seite: alle Texte an einem Ort)
        ga = QGroupBox("E-Mail: Versand && Anrede")
        fa = QFormLayout(ga)
        self.mail_weg = QComboBox()
        self.mail_weg.addItem("im Mailprogramm (Outlook, Apple Mail …)", "programm")
        self.mail_weg.addItem("im Browser rechts in Quittly (Webmail)", "browser")
        fa.addRow("E-Mails öffnen", self.mail_weg)
        self.anr_person, self.anr_firma = QLineEdit(), QLineEdit()
        self.anr_person.setPlaceholderText("z. B. Guten Tag {kunde}, / Hallo {kunde_vorname},")
        fa.addRow("Kunde mit Namen", self.anr_person)
        fa.addRow("Firma ohne Ansprechperson", self.anr_firma)
        fa.addRow("", hint("Ergibt den Platzhalter {anrede}. Bei Firmen mit Ansprechperson wird die erste Zeile "
                           "verwendet."))
        for w in (self.anr_person, self.anr_firma):
            w.textChanged.connect(self.mail_preview)
        kz = QHBoxLayout()
        self.mail_kopie = QCheckBox("Bei jeder Mail anhaken, an")
        self.mail_kopie_an = QLineEdit()
        self.mail_kopie_an.setPlaceholderText("leer = E-Mail aus deinen Firmendaten")
        kz.addWidget(self.mail_kopie)
        kz.addWidget(self.mail_kopie_an, 1)
        fa.addRow("Kopie an mich", kz)
        self.mail_bsp = QPlainTextEdit()
        self.mail_bsp.setMaximumHeight(90)
        self.mail_bsp.setPlaceholderText("Zwei, drei eigene Mails hineinkopieren (ohne Kundendaten). Daran orientiert sich die KI bei ihren Vorschlägen.")
        fa.addRow("So schreibe ich", self.mail_bsp)
        l_ma.addWidget(ga)
        gm = QGroupBox("E-Mail: Betreff && Text")
        gm.setMinimumHeight(470)
        ml = QHBoxLayout(gm)
        left = QVBoxLayout()
        self.mail_kind = QComboBox()
        for key, label in docops.ANLAESSE:
            self.mail_kind.addItem(label, key)
        self.mail_kind.currentIndexChanged.connect(self.mail_kind_changed)
        left.addWidget(self.mail_kind)
        fm = QFormLayout()
        self.mail_betreff = QLineEdit()
        self.mail_text = QPlainTextEdit()
        self.mail_text.setMinimumHeight(210)
        self.mail_edit = QCheckBox("Vor dem Senden in Quittly anzeigen und anpassen")
        fm.addRow("Betreff", self.mail_betreff)
        fm.addRow("Text", self.mail_text)
        fm.addRow("", self.mail_edit)
        left.addLayout(fm)
        chips = QGridLayout()
        chips.setSpacing(4)
        from .docops import MAIL_PLATZHALTER
        for i, (ph, tip) in enumerate(MAIL_PLATZHALTER):
            b = QPushButton(ph)
            b.setObjectName("chip")
            b.setToolTip(f"{tip} – Klick fügt ein")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, p=ph: self.mail_text.insertPlainText(p))
            chips.addWidget(b, i // 5, i % 5)
        left.addWidget(QLabel("Platzhalter (Klick fügt an der Cursor-Position ein):"))
        left.addLayout(chips)
        br = QHBoxLayout()
        br.addWidget(button("Diesen Text auf Standard", self.reset_mail))
        br.addStretch()
        left.addLayout(br)
        ml.addLayout(left, 3)
        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Vorschau</b> (mit deinem letzten Dokument)"))
        self.mail_prev = QLabel()
        self.mail_prev.setObjectName("infoCard")
        self.mail_prev.setWordWrap(True)
        self.mail_prev.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.mail_prev.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.mail_prev.setMargin(12)
        right.addWidget(self.mail_prev, 1)
        ml.addLayout(right, 2)
        self.mail_betreff.textChanged.connect(self.mail_preview)
        self.mail_text.textChanged.connect(self.mail_preview)
        self._mail_buf = {}
        l_ma.addWidget(gm, 1)
        # Vertrag / AGB
        gv = QGroupBox("Vertrag / AGB zum Angebot")
        fv = QFormLayout(gv)
        self.agb_on = QCheckBox("An jedes Angebot als eigene Seite(n) anhängen")
        self.agb_titel = QLineEdit()
        self.agb_titel.setPlaceholderText("Allgemeine Geschäftsbedingungen")
        self.agb_text = QPlainTextEdit()
        self.agb_text.setMinimumHeight(200)
        self.agb_text.setPlaceholderText("# Leistungen\nWas im Angebot enthalten ist …\n\n# Anzahlung\n…\n\n"
                                         "# Stornobedingungen\nBis 90 Tage vor dem Termin … % …")
        fv.addRow("", self.agb_on)
        fv.addRow("Überschrift", self.agb_titel)
        fv.addRow("Text", self.agb_text)
        avr = QHBoxLayout()
        avr.addWidget(hint("Absätze mit Leerzeile trennen. Eine Zeile mit „#“ am Anfang wird zur Zwischenüberschrift. "
                           "Kein Rechtsrat – lass deine AGB im Zweifel von der WKO oder einem Anwalt prüfen."), 1)
        avr.addWidget(button("Vorlage einfügen", self.agb_template))
        fv.addRow("", avr)
        l_an.addWidget(gv)
        # Fragebogen
        gq = QGroupBox("Fragebogen für Kunden (Auftrag → Ablauf && Wünsche)")
        fq = QFormLayout(gq)
        self.fragen = QPlainTextEdit()
        self.fragen.setMinimumHeight(150)
        fq.addRow("Fragen", self.fragen)
        fqr = QHBoxLayout()
        fqr.addWidget(hint("Eine Frage pro Zeile. Leer lassen = Vorschlag für deine Branche."), 1)
        fqr.addWidget(button("Vorschlag laden", self.fragen_preset))
        fq.addRow("", fqr)
        l_au.addWidget(gq)
        gk = InfoBox("Nachkalkulation", "nachkalkulation")
        fk = QFormLayout(gk)
        self.nachkalk = QCheckBox("Beim Abschließen eines Auftrags den tatsächlichen Stundenlohn anzeigen")
        fk.addRow("", self.nachkalk)
        l_au.addWidget(gk)
        # Rechnungen aus Aufträgen vorbefüllen
        gp = QGroupBox("Rechnungen aus Aufträgen")
        fp = QFormLayout(gp)
        self.prefill = QCheckBox("Rechnungen aus Aufträgen vorbefüllen (Fahrten, Mietmaterial, Verlängerung)")
        fp.addRow("", self.prefill)
        self.miet_auf = QDoubleSpinBox()
        self.miet_auf.setRange(0, 500)
        self.miet_auf.setDecimals(0)
        self.miet_auf.setSuffix(" %")
        fp.addRow("Aufschlag auf Mietmaterial", self.miet_auf)
        fp.addRow("", hint("Den km-Satz für Kunden findest du unter Kalkulation & Produkte → Grunddaten."))
        self.prefill.toggled.connect(lambda on: self.miet_auf.setEnabled(on))
        prr = QHBoxLayout()
        prr.addWidget(hint("Gilt für „+ Rechnung“ und die Schlussrechnung im Auftrag. Der km-Satz wird auch bei "
                           "„+ Aus Fahrtenbuch“ in der Rechnung verwendet. Positionen, die nicht passen, einfach "
                           "aus der Rechnung löschen."), 1)
        fp.addRow("", prr)
        l_re.addWidget(gp)
        for p_, l_, n_ in ((p_re, l_re, "Rechnungen"), (p_an, l_an, "Angebote"), (p_ma, l_ma, "Mail"),
                           (p_au, l_au, "Aufträge")):
            l_.addStretch()
            self.t_buch.addTab(p_, n_)

        # --- Kategorien & Regeln
        pg, pl = _page()
        g4 = InfoBox("Kategorien && Kennzahlen (E1a)", "kennzahlen")
        l4 = QVBoxLayout(g4)
        self.cats = make_table(["Art", "Name", "Kennzahl"], multi=False)
        self.cats.setSortingEnabled(False)
        self.cats.setEditTriggers(QAbstractItemView.DoubleClicked)
        self.cats.itemChanged.connect(self.cat_changed)
        self.cats.setMinimumHeight(330)
        self.cats._defaults = {0: 110, 1: 420}
        l4.addWidget(self.cats)
        cr = QHBoxLayout()
        cr.addWidget(button("+ Einnahme-Kategorie", lambda: self.add_cat("E")))
        cr.addWidget(button("+ Ausgabe-Kategorie", lambda: self.add_cat("A")))
        cr.addWidget(button("Kategorie löschen", self.del_cat, "danger"))
        cr.addStretch()
        l4.addLayout(cr)
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.cats, cr)
        pl.addWidget(g4)
        g5 = InfoBox("Automatische Kategorie-Regeln", "regeln")
        l5 = QVBoxLayout(g5)
        self.rules = make_table(["Suchtext (Doppelklick ändert)", "Kategorie", "Art"], stretch_col=1, multi=True)
        self.rules.setSortingEnabled(False)
        self.rules.setEditTriggers(QAbstractItemView.DoubleClicked)
        self.rules.itemChanged.connect(self.rule_changed)
        self.rules.setMinimumHeight(260)
        self.rules._defaults = {0: 260, 1: 300}
        l5.addWidget(self.rules)
        rr = QHBoxLayout()
        rr.addWidget(button("+ Regel (Ausgabe)", lambda: self.add_rule("A")))
        rr.addWidget(button("+ Regel (Einnahme)", lambda: self.add_rule("E")))
        rr.addWidget(button("Löschen", self.del_rule, "danger"))
        rr.addStretch()
        rr.addWidget(button("blitz|Jetzt auf nicht zugeordnete anwenden", self.apply_rules, "primary"))
        l5.addLayout(rr)
        aus_knoepfen(self.rules, rr)
        pl.addWidget(g5)

        # --- Bank & Fahrten (gleiche Seite „Buchhaltung“)
        g3 = InfoBox("Bankkonto", "startkapital")
        f3 = QFormLayout(g3)
        self.anfang = QDoubleSpinBox()
        self.anfang.setRange(-1e7, 1e7)
        self.anfang.setDecimals(2)
        self.anfang.setSuffix(" €")
        ar = QHBoxLayout()
        ar.addWidget(self.anfang)
        ar.addWidget(button("Mit echtem Kontostand abgleichen …", self.abgleichen))
        ar.addStretch()
        f3.addRow("Startkapital", ar)
        pl.addWidget(g3)
        gh = InfoBox("Handy-Belege", "handybelege")
        fh = QFormLayout(gh)
        self.handy_lbl = QLabel()
        self.handy_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.handy_lbl.setWordWrap(True)
        hr = QHBoxLayout()
        hr.addWidget(self.handy_lbl, 1)
        self.handy_wahl = button("Ordner wählen …", self.choose_handy)
        hr.addWidget(self.handy_wahl)
        self.handy_aus = button("Ausschalten", self.handy_off, "ghost")
        hr.addWidget(self.handy_aus)
        fh.addRow("Ordner", hr)
        self.handy_danach = QComboBox()
        self.handy_danach.addItem("in den Unterordner „Erledigt“ verschieben", "verschieben")
        self.handy_danach.addItem("in den Papierkorb legen", "papierkorb")
        fh.addRow("Nach dem Eintragen", self.handy_danach)
        self.handy_stat = hint("")
        fh.addRow("", self.handy_stat)
        pl.addWidget(gh)
        gk = InfoBox("KI-Erkennung", "ki")
        fk = QHBoxLayout(gk)
        self.ki_lbl = QLabel()
        self.ki_lbl.setWordWrap(True)
        fk.addWidget(self.ki_lbl, 1)
        self.ki_btn = button("Einrichten …", self.ki_fenster)
        fk.addWidget(self.ki_btn)
        pl.addWidget(gk)
        gs = QGroupBox("Grenze der Sozialversicherung (SVS)")
        fs = QFormLayout(gs)
        self.svs = QDoubleSpinBox()
        self.svs.setRange(0, 1e6)
        self.svs.setDecimals(2)
        self.svs.setGroupSeparatorShown(True)
        self.svs.setSuffix(" € Gewinn pro Jahr")
        fs.addRow("Versicherungsgrenze", self.svs)
        fs.addRow("", hint("Wert für 2026: 6.613,20 € (Neue Selbständige, also ohne Gewerbeschein). Er kann sich jedes "
                           "Jahr ändern – aktueller Wert auf svs.at. Die Anzeige in der Übersicht lässt sich dort unter "
                           "„Anpassen“ ausblenden."))
        pl.addWidget(gs)
        g6 = QGroupBox("Fahrtenbuch")
        f6 = QFormLayout(g6)
        self.km_satz = QDoubleSpinBox()
        self.km_satz.setRange(0, 5)
        self.km_satz.setDecimals(2)
        self.km_satz.setSuffix(" €/km")
        self.fahrt_start = QLineEdit()
        f6.addRow("Kilometergeld für dich (Steuer)", self.km_satz)
        f6.addRow("", hint("Amtlich seit 1.1.2025: 0,50 €/km für PKW, max. 30.000 km/Jahr. Das ist deine "
                           "Betriebsausgabe im Fahrtenbuch. Gilt für neue Fahrten."))
        f6.addRow("", hint("Was du dem Kunden pro km verrechnest, stellst du unter Kalkulation & Produkte → "
                           "Grunddaten ein („km-Satz für Kunden“)."))
        f6.addRow("Standard-Startort", self.fahrt_start)
        pl.addWidget(g6)
        pl.addStretch()
        self.t_buch.insertTab(0, pg, "Buchhaltung")
        self.t_buch.setCurrentIndex(0)

        # --- Sicherung
        pg, pl = _page()
        g1 = QGroupBox("Speicherorte && Sicherung")
        f1 = QGridLayout(g1)
        self.data_lbl, self.backup_lbl, self.backup_status = QLabel(), QLabel(), QLabel()
        for l in (self.data_lbl, self.backup_lbl):
            l.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f1.addWidget(QLabel("Datenordner:"), 0, 0)
        f1.addWidget(self.data_lbl, 0, 1)
        f1.addWidget(button("Öffnen", lambda: D.open_file(self.main.db.data_dir), "ghost"), 0, 2)
        f1.addWidget(button("Ändern …", self.change_data_dir, "ghost"), 0, 3)
        f1.addWidget(QLabel("Backup-Ordner:"), 1, 0)
        f1.addWidget(self.backup_lbl, 1, 1)
        f1.addWidget(button("Öffnen", lambda: D.open_file(self.main.backup.dir), "ghost"), 1, 2)
        f1.addWidget(button("Ändern …", self.change_backup_dir, "ghost"), 1, 3)
        f1.addWidget(self.backup_status, 2, 0, 1, 2)
        f1.addWidget(button("Jetzt sichern", self.backup_now), 2, 2)
        f1.addWidget(button("Wiederherstellen …", self.restore), 2, 3)
        f1.addWidget(hint("Jede Sicherung ist eine ZIP-Datei mit allem – Datenbank, Belege, Rechnungen, Dokumente, Logo. "
                          "Damit läuft Quittly auch auf einem neuen PC wieder wie vorher. Gesichert wird beim Schließen "
                          "(wenn sich etwas geändert hat, auch beim Herunterfahren) und beim Start, falls heute noch keine Sicherung gemacht wurde. "
                          "Aufbewahrt: die letzten 3 Sicherungen und in Jahresordnern (z. B. 2026) eine pro Monat für 12 Monate. "
                          "Tipp: Backup-Ordner in OneDrive oder auf eine externe Festplatte – den Datenordner nicht."), 3, 0, 1, 4)
        f1.setColumnStretch(1, 1)
        pl.addWidget(g1)
        pl.addStretch()
        self.tabs.addTab(pg, "Sicherung")

        # --- Tastenkürzel
        pg, pl = _page()
        from . import hotkeys as HK
        from PySide6.QtWidgets import QKeySequenceEdit, QTableWidget
        pl.addWidget(hint("Alle Tastenkürzel von Quittly. In das Feld „Kürzel“ klicken und die neue Tastenkombination "
                          "drücken · „×“ entfernt ein Kürzel. Am Mac entspricht Strg der ⌘-Taste."))
        self.hk_table = QTableWidget(len(HK.HOTKEYS), 4)
        self.hk_table.setHorizontalHeaderLabels(["Funktion", "Beschreibung", "Kürzel", ""])
        self.hk_table.verticalHeader().setVisible(False)
        self.hk_table.setShowGrid(False)
        self.hk_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.hk_table.verticalHeader().setDefaultSectionSize(40)
        hh = self.hk_table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        self.hk_table.setColumnWidth(0, 230)
        self.hk_table.setColumnWidth(2, 170)
        self.hk_table.setColumnWidth(3, 118)
        self.hk_edits = {}
        for r, (key, default, name, desc, grp) in enumerate(HK.HOTKEYS):
            it = cell(name, bold=True)
            it.setToolTip(grp)
            self.hk_table.setItem(r, 0, it)
            d = cell(desc or ("Wechselt direkt in diesen Bereich." if key.startswith("g_") else ""))
            d.setToolTip(desc)
            self.hk_table.setItem(r, 1, d)
            ed = QKeySequenceEdit()
            ed.setMaximumSequenceLength(1) if hasattr(ed, "setMaximumSequenceLength") else None
            ed.setClearButtonEnabled(True) if hasattr(ed, "setClearButtonEnabled") else None
            self.hk_edits[key] = ed
            self.hk_table.setCellWidget(r, 2, ed)
            rb = QPushButton("Standard")
            rb.setToolTip(f"Standard: {HK.native(default)}")
            rb.clicked.connect(lambda _=False, e=ed, dflt=default: e.setKeySequence(QKeySequence(dflt)))
            self.hk_table.setCellWidget(r, 3, rb)
        self.hk_table.setMinimumHeight(40 * len(HK.HOTKEYS) + 40)
        pl.addWidget(self.hk_table)
        hr = QHBoxLayout()
        self.hk_info = hint("")
        hr.addWidget(self.hk_info, 1)
        hr.addWidget(button("Alle auf Standard", self.hk_reset))
        pl.addLayout(hr)
        pl.addStretch()
        self.t_look.addTab(pg, "Tastenkürzel")

        # --- Passwort-Tresor
        from .vault import VaultPage
        self.vault = VaultPage(self.main.db)
        self.tabs.addTab(self.vault, icon("schluessel", "#6b7280", 16), "Passwörter")

        # --- Versionen
        pg, pl = _page()
        from PySide6.QtWidgets import QTextBrowser
        from .changelog import changelog_html
        from . import updater as UP
        gu = QGroupBox("Updates")
        ul = QVBoxLayout(gu)
        self.up_info = QLabel()
        self.up_info.setWordWrap(True)
        ul.addWidget(self.up_info)
        self.up_auto = QCheckBox("Beim Start automatisch nach Updates suchen (höchstens einmal am Tag)")
        self.up_auto.setChecked(UP.auto_enabled())
        self.up_auto.toggled.connect(UP.set_auto)
        ul.addWidget(self.up_auto)
        ur = QHBoxLayout()
        ur.addWidget(button("Jetzt nach Updates suchen", lambda: UP.check_manual(self, self.update_info), "primary"))
        self.up_unskip = button("Übersprungene Version wieder anbieten", self.unskip)
        ur.addWidget(self.up_unskip)
        ur.addWidget(button("Alle Versionen auf GitHub", lambda: QDesktopServices.openUrl(QUrl(UP.RELEASES))))
        ur.addStretch()
        ul.addLayout(ur)
        pl.addWidget(gu)
        self.update_info()
        self.versions = QTextBrowser()
        self.versions.setOpenExternalLinks(False)
        self.versions.setObjectName("versionView")
        self._open_versions = None
        self.versions.setOpenLinks(False)
        self.versions.anchorClicked.connect(self._toggle_version)
        self.versions.setHtml(changelog_html())
        self.versions.setMinimumHeight(560)
        pl.addWidget(self.versions, 1)
        self.tabs.addTab(pg, "Versionen")
        self._leiste_bauen(lay)

    def _unter(self, name):
        t = QTabWidget()
        t.setObjectName("subTabs")
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 6, 0, 0)
        bl.addWidget(t)
        self.tabs.addTab(box, name)
        return t

    def zeige(self, name):
        """Zu einem Reiter oder Unterreiter springen, z. B. „Auswahllisten“."""
        for t in (self.t_look, self.t_buch, self.tabs):
            for i in range(t.count()):
                if t.tabText(i).replace("&&", "&") == name:
                    t.setCurrentIndex(i)
                    if t is not self.tabs:
                        self.tabs.setCurrentWidget(t.parentWidget())
                    return

    # ------------------------------------------------------------ Übernehmen · Speichern · Abbrechen (für alle Reiter)
    def _leiste_bauen(self, lay):
        foot = QFrame()
        foot.setObjectName("dlgFoot")
        h = QHBoxLayout(foot)
        h.setContentsMargins(4, 10, 4, 6)
        self.st_lbl = QLabel()
        self.st_lbl.setObjectName("hint")
        h.addWidget(self.st_lbl, 1)
        self.b_ueb = button("Übernehmen", self.anwenden)
        self.b_ueb.setToolTip("Änderungen speichern und in den Einstellungen bleiben")
        self.b_sav = button("Speichern", self.speichern, "primary")
        self.b_sav.setToolTip("Änderungen speichern und zurück zum vorigen Bereich")
        self.b_abb = button("Abbrechen", self.abbrechen)
        self.b_abb.setToolTip("Änderungen verwerfen und zurück zum vorigen Bereich")
        for b in (self.b_ueb, self.b_sav, self.b_abb):
            h.addWidget(b)
        lay.addWidget(foot)
        self._mode, self._akz = "hell", T.BASE
        self._undo = []             # Kategorien/Regeln wirken sofort – hier steht, wie man sie zurücknimmt
        self._basis = None
        db, cfg = self.main.db, self.main.config

        def zeile(w):
            return w.text, w.setText

        def text(w):
            return w.toPlainText, w.setPlainText

        def haken(w):
            return w.isChecked, w.setChecked

        def zahl(w):
            return (lambda: round(w.value(), 2)), w.setValue

        def wahl(w):
            return w.currentData, lambda v: w.setCurrentIndex(max(w.findData(v), 0))

        def setze_mail(v):
            self._mail_buf, self._mail_cur = dict(v), None
            self.mail_kind_changed()

        def setze_extra(v):
            for br, cb in self.br_extra.items():
                cb.setChecked(br in v)

        def setze_hk(v):
            for k, seq in v.items():
                self.hk_edits[k].setKeySequence(QKeySequence(seq))

        def setze_look(attr):
            def f(v):
                setattr(self, attr, v)
                self._look_zeigen()
            return f

        def setze_nav(key):
            def f(v):
                cfg.set(key, dict(v))
                self.main.apply_nav_colors()
                self._look_zeigen()
            return f
        self.F = {"app_name": zeile(self.app_name), "firmenname": zeile(self.firmenname),
                  "branche": (self.branche.currentText, self.branche.setCurrentText),
                  "branche_extra": (lambda: tuple(b for b, c in self.br_extra.items() if c.isChecked()), setze_extra),
                  "mail_weg": wahl(self.mail_weg), "anr_person": zeile(self.anr_person), "anr_firma": zeile(self.anr_firma),
                  "mail_kopie": haken(self.mail_kopie), "mail_kopie_an": zeile(self.mail_kopie_an),
                  "mail_bsp": (self.mail_bsp.toPlainText, self.mail_bsp.setPlainText),
                  "mail": (lambda: (self._mail_store(), dict(self._mail_buf))[1], setze_mail),
                  "agb_on": haken(self.agb_on), "agb_titel": zeile(self.agb_titel), "agb_text": text(self.agb_text),
                  "fragen": text(self.fragen), "prefill": haken(self.prefill), "nachkalk": haken(self.nachkalk),
                  "hilfe_i": haken(self.hilfe_i), "miet_auf": zahl(self.miet_auf),
                  "anfang": zahl(self.anfang), "handy_danach": wahl(self.handy_danach), "svs": zahl(self.svs),
                  "km_satz": zahl(self.km_satz), "fahrt_start": zeile(self.fahrt_start),
                  "hk": (lambda: {k: e.keySequence().toString(QKeySequence.PortableText) for k, e in self.hk_edits.items()},
                         setze_hk),
                  "mode": (lambda: self._mode, setze_look("_mode")), "akzent": (lambda: self._akz, setze_look("_akz")),
                  "nav_farben": (lambda: dict(cfg.get("nav_farben") or {}), setze_nav("nav_farben")),
                  "nav_icons": (lambda: dict(cfg.get("nav_icons") or {}), setze_nav("nav_icons"))}
        for k, e in self.texts.items():
            self.F["text:" + k] = text(e)
        self._uhr = QTimer(self)
        self._uhr.setInterval(300)
        self._uhr.timeout.connect(self.leiste)

    SOFORT = ("nav_farben", "nav_icons")        # werden als Vorschau gleich angezeigt

    def showEvent(self, e):
        super().showEvent(e)
        self._uhr.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._uhr.stop()

    def _werte(self):
        return {k: g() for k, (g, _s) in self.F.items()}

    def _anders(self):
        if self._basis is None:
            return []
        return [k for k, v in self._werte().items() if v != self._basis[k]]

    def geaendert(self):
        return bool(self._basis is not None and (self._undo or self._anders() or self.listen.geaendert()))

    def leiste(self):
        if getattr(self.main.db, "closing", False):
            return
        an = self.geaendert()
        self.b_ueb.setEnabled(an)
        self.st_lbl.setText("Nicht gespeicherte Änderungen" if an else "Gilt für alle Reiter der Einstellungen")

    def anwenden(self):
        """Alles speichern. False = etwas passt nicht (Hinweis kam schon), None = Quittly startet neu."""
        db, cfg, main = self.main.db, self.main.config, self.main
        self.setFocus()                           # Eingabe im aktuellen Feld bzw. in der Tabelle abschließen
        ch = set(self._anders())
        if "hk" in ch and not self.hk_pruefen():
            self.zeige("Tastenkürzel")
            return False
        listen = self.listen.geaendert()
        if not self.listen.sichern():
            self.zeige("Auswahllisten")
            return False
        w = self._werte()
        if "hk" in ch:
            self.hk_save()
        if ch & {"app_name", "firmenname"}:
            self.save_branding()
        if "branche_extra" in ch:
            db.set_setting("branche_extra", "|".join(w["branche_extra"]))
        if "branche" in ch:
            db.apply_branche(w["branche"])
        if any(k.startswith("text:") for k in ch):
            self.save_invoice()
        if "mail_weg" in ch:
            docops.set_mail_weg(w["mail_weg"])
        if ch & {"mail_kopie", "mail_kopie_an", "mail_bsp"}:
            for k_, v_ in (("mail_kopie", "1" if w["mail_kopie"] else "0"), ("mail_kopie_an", w["mail_kopie_an"].strip()), ("mail_beispiele", w["mail_bsp"].strip())):
                self.main.db.set_setting(k_, v_)
        if ch & {"mail", "anr_person", "anr_firma"}:
            self.save_mail()
        if ch & {"agb_on", "agb_titel", "agb_text"}:
            self.save_agb()
        if "fragen" in ch:
            self.save_fragen()
        if ch & {"prefill", "miet_auf"}:
            self.save_prefill()
        for k, name in (("anfang", "bank_anfangssaldo"), ("km_satz", "km_satz"), ("fahrt_start", "fahrt_start")):
            if k in ch:
                db.set_setting(name, w[k])
        if "svs" in ch:
            db.set_setting("svs_grenze", f"{w['svs']:.2f}")
        if "nachkalk" in ch:
            db.set_setting("nachkalk_hinweis", "1" if w["nachkalk"] else "0")
        if "hilfe_i" in ch:
            from . import hilfe
            cfg.set("hilfe_i", w["hilfe_i"])
            hilfe.anzeigen(w["hilfe_i"])
        if "handy_danach" in ch:
            cfg.set("handy_danach", w["handy_danach"])
        if "mode" in ch:
            cfg.set("darstellung", w["mode"])
        if "akzent" in ch:
            cfg.set("akzent", w["akzent"])
        self._undo = []
        self._basis = None
        if ch or listen:
            main.jobs.fill_filter()
        main.apply_nav_colors()
        main.changed()
        if self._basis is None:
            self.refresh()
        self.leiste()
        main.statusBar().showMessage("Einstellungen gespeichert", 5000)
        if ch & {"mode", "akzent"} and QMessageBox.question(
                self, "Neues Aussehen", "Hell/Dunkel und Farbschema gelten nach einem Neustart von Quittly.\n\n"
                "Jetzt neu starten?") == QMessageBox.Yes:
            from PySide6.QtCore import QProcess
            args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
            QProcess.startDetached(sys.executable, args)
            main.close()
            return None                           # Fenster ist zu – danach nichts mehr anfassen
        return True

    def verwerfen(self):
        if self._basis is None:
            return
        self.setFocus()
        for sql, args in reversed(self._undo):
            self.main.db.run(sql, args)
        self._undo = []
        for k in self.SOFORT:
            if self.F[k][0]() != self._basis[k]:
                self.F[k][1](self._basis[k])
        self._basis = None
        self.listen.laden(alle=True)
        self.refresh()

    def _zurueck(self):
        t = self.main.tabs
        t.setCurrentIndex(t.vorher if t.vorher is not None and t.vorher != t.currentIndex() else 0)

    def speichern(self):
        if self.anwenden():
            self._zurueck()

    def abbrechen(self):
        self.verwerfen()
        self._zurueck()

    def darf_weg(self):
        """Beim Verlassen: ungespeicherte Änderungen speichern oder verwerfen? False = hier bleiben."""
        if not self.geaendert():
            return True
        box = QMessageBox(QMessageBox.Question, "Einstellungen", "Du hast Einstellungen geändert, aber noch nicht "
                          "gespeichert.", parent=self)
        sp = box.addButton("Speichern", QMessageBox.AcceptRole)
        vw = box.addButton("Verwerfen", QMessageBox.DestructiveRole)
        box.addButton("Hier bleiben", QMessageBox.RejectRole)
        box.setDefaultButton(sp)
        box.exec()
        if box.clickedButton() is sp:
            return bool(self.anwenden())
        if box.clickedButton() is vw:
            self.verwerfen()
            return True
        return False

    def abgleichen(self):
        if "anfang" in self._anders():            # der Abgleich rechnet das Startkapital selbst aus
            self.anfang.setValue(self._basis["anfang"])
        self.main.balance_check()

    # ------------------------------------------------------------ Branche, AGB, Fragebogen
    AGB_VORLAGE = ("# Leistungsumfang\nDer Umfang der Leistung ergibt sich aus dem Angebot. Zusätzliche Leistungen "
                   "werden gesondert vereinbart und verrechnet.\n\n"
                   "# Termin & Anzahlung\nDer Termin ist mit Eingang der Anzahlung von 30 % verbindlich reserviert. "
                   "Die Anzahlung wird mit der Schlussrechnung verrechnet.\n\n"
                   "# Verlängerung\nWird über die vereinbarte Zeit hinaus gearbeitet, wird jede angefangene halbe "
                   "Stunde zum vereinbarten Stundensatz verrechnet.\n\n"
                   "# Stornobedingungen\nBei Absage durch den Auftraggeber: bis 90 Tage vor dem Termin bleibt die "
                   "Anzahlung einbehalten; ab 89 Tagen 50 %, ab 30 Tagen 80 % und ab 7 Tagen 100 % des "
                   "Auftragswertes.\n\n"
                   "# Ausfall\nKann der Termin aus wichtigem Grund (z. B. Krankheit) nicht wahrgenommen werden, "
                   "bemühe ich mich um gleichwertigen Ersatz. Gelingt das nicht, wird die Anzahlung zurückerstattet. "
                   "Weitere Ansprüche sind ausgeschlossen.\n\n"
                   "# Zahlung\nRechnungen sind innerhalb von 14 Tagen ohne Abzug zahlbar.")

    def agb_template(self):
        if self.agb_text.toPlainText().strip() and QMessageBox.question(
                self, "Vorlage", "Den aktuellen Text durch die Vorlage ersetzen?") != QMessageBox.Yes:
            return
        self.agb_text.setPlainText(self.AGB_VORLAGE)

    def save_agb(self):
        db = self.main.db
        db.set_setting("agb_text", self.agb_text.toPlainText().strip())
        db.set_setting("agb_titel", self.agb_titel.text().strip())
        db.set_setting("agb_angebot", "1" if self.agb_on.isChecked() else "0")
        self.main.statusBar().showMessage("Vertrag / AGB gespeichert", 5000)

    def fragen_preset(self):
        from .core import FRAGEBOGEN
        self.fragen.setPlainText("\n".join(FRAGEBOGEN[self.main.db.branche()]))

    def _toggle_version(self, url):
        from .changelog import VERSIONEN, changelog_html
        u = url.toString()
        if not u.startswith("toggle:"):
            QDesktopServices.openUrl(url)
            return
        ver = u.split(":", 1)[1]
        if self._open_versions is None:
            self._open_versions = {VERSIONEN[0][0]}
        self._open_versions ^= {ver}
        pos = self.versions.verticalScrollBar().value()
        self.versions.setHtml(changelog_html(self._open_versions))
        self.versions.verticalScrollBar().setValue(pos)

    # ------------------------------------------------------------ Updates
    def update_info(self):
        from . import updater as UP
        from .core import VERSION
        last = UP.last_check().replace("T", " ")
        sk = UP.skipped()
        self.up_info.setText(f"Installierte Version: <b>{VERSION}</b> &nbsp;·&nbsp; Zuletzt gesucht: "
                             f"{last or 'noch nie'}" + (f" &nbsp;·&nbsp; Übersprungen: {sk}" if sk else ""))
        self.up_unskip.setVisible(bool(sk))

    def unskip(self):
        from . import updater as UP
        UP.set_skipped("")
        self.update_info()

    # ------------------------------------------------------------ Tastenkürzel
    def hk_load(self):
        from . import hotkeys as HK
        for key, ed in self.hk_edits.items():
            ed.setKeySequence(QKeySequence(HK.get(key)))
        self.hk_info.setText("")

    def hk_reset(self):
        from . import hotkeys as HK
        for key, default, *_ in HK.HOTKEYS:
            self.hk_edits[key].setKeySequence(QKeySequence(default))
        self.hk_info.setText("Standard geladen.")

    def hk_pruefen(self):
        from . import hotkeys as HK
        vals = {k: e.keySequence().toString(QKeySequence.PortableText) for k, e in self.hk_edits.items()}
        names = {h[0]: h[2] for h in HK.HOTKEYS}
        main_keys = [k for k in vals if k != "dialog_speichern"]      # Fenster-Kürzel darf doppelt sein
        seen, clash = {}, []
        for k in main_keys:
            v = vals[k]
            if not v:
                continue
            if v in seen:
                clash.append(f"{HK.native(v)}: „{names[seen[v]]}“ und „{names[k]}“")
            seen[v] = k
        if clash:
            QMessageBox.warning(self, "Doppelt belegt", "Diese Kürzel sind mehrfach vergeben:\n\n" + "\n".join(clash))
            return False
        return True

    def hk_save(self):
        from . import hotkeys as HK
        HK.set_all({k: e.keySequence().toString(QKeySequence.PortableText) for k, e in self.hk_edits.items()})
        self.main.hotkeys.apply()
        self.main.update_save_tip()

    def save_prefill(self):
        db = self.main.db
        db.set_setting("rechnung_vorbefuellen", "1" if self.prefill.isChecked() else "0")
        db.set_setting("miet_aufschlag", f"{self.miet_auf.value():.0f}")
        self.main.statusBar().showMessage("Einstellungen für Rechnungen aus Aufträgen gespeichert", 5000)

    def save_fragen(self):
        self.main.db.set_setting("fragebogen_fragen", self.fragen.toPlainText().strip())
        self.main.statusBar().showMessage("Fragebogen gespeichert", 5000)

    # ------------------------------------------------------------ Laden
    def refresh(self):
        """Neu laden. Was gerade geändert, aber noch nicht gespeichert ist, bleibt stehen."""
        offen = {}
        if self._basis is not None:
            w = self._werte()
            offen = {k: w[k] for k in self._anders()}
        alt = self._basis
        self._laden()
        self._basis = self._werte()
        for k, v in offen.items():
            if k in self.SOFORT:
                self._basis[k] = alt[k]
            else:
                self.F[k][1](v)
        self.listen.laden()
        self.leiste()

    def _look_zeigen(self):
        for k, b in self.mode_btns.items():
            b.setChecked(k == self._mode)
        for b in self.swatches:
            b.setChecked(b.property("farbe").upper() == self._akz)
        name = next((n for n, c in T.SCHEMES if c.upper() == self._akz), "Eigene Farbe")
        self.accent_lbl.setText(f"Gewählt: {name} ({self._akz})" + ("" if self._akz == T.accent() else " – gilt nach einem Neustart"))
        for key, (ic, b) in self.nav_btns.items():
            col = self.main.nav_color(key)
            ic.setIcon(icon(self.main.nav_icon(key), col, 20))
            b.setIcon(_dot_icon(col))
            custom = key in (self.main.config.get("nav_farben") or {})
            b.setText(f"  {col.upper()}" + ("" if custom else "  (Standard)"))

    def _laden(self):
        from PySide6.QtGui import QPixmap
        db = self.main.db
        o = db.own_contact()
        self.hk_load()
        self.branche.setCurrentText(db.branche())
        _ex = (db.setting("branche_extra") or "").split("|")
        for _br, _cb in self.br_extra.items():
            _cb.blockSignals(True)
            _cb.setChecked(_br in _ex)
            _cb.setVisible(_br != db.branche())
            _cb.blockSignals(False)
        self.agb_text.setPlainText(db.setting("agb_text") or "")
        self.agb_titel.setText(db.setting("agb_titel") or "")
        self.agb_on.setChecked(db.setting("agb_angebot", "1") == "1")
        self.fragen.setPlainText(db.setting("fragebogen_fragen") or "")
        self.prefill.setChecked(db.setting("rechnung_vorbefuellen", "1") == "1")
        self.nachkalk.setChecked(db.setting("nachkalk_hinweis", "1") == "1")
        self.hilfe_i.setChecked(bool(self.main.config.get("hilfe_i", True)))
        self.miet_auf.setValue(float(db.setting("miet_aufschlag", "0") or 0))
        self.miet_auf.setEnabled(self.prefill.isChecked())
        self.own_title.setText(db.firm_name(o) or o["name"] or "Noch keine Firmendaten")
        self.own_sub.setText(o["name"] if o["firma"] and o["name"] and o["firma"] != o["name"] else
                             ("Inhaber/in" if o["name"] else "Klick auf „Firmendaten bearbeiten …“"))
        leer = "<span style='color:#9ca3af'>noch nicht eingetragen</span>"

        def block(*rows):
            r = [f"<span style='color:#6b7280'>{k}</span>&nbsp; {html.escape(v)}" if k else html.escape(v)
                 for k, v in rows if v and v.strip()]
            return "<br>".join(r) or leer
        self.info_cards["adresse"].setText(block(("", o["strasse"]), ("", f"{o['plz']} {o['ort']}".strip()),
                                                 ("", o["land"] if o["strasse"] or o["ort"] else "")))
        self.info_cards["kontakt"].setText(block(("E-Mail", o["email"]), ("Telefon", o["telefon"])))
        iban = " ".join(o["iban"].replace(" ", "")[i:i + 4] for i in range(0, len(o["iban"].replace(" ", "")), 4))
        self.info_cards["bank"].setText(block(("", o["bank"]), ("IBAN", iban), ("BIC", o["bic"])))
        self.info_cards["steuer"].setText(block(("Rechtsform", o["rechtsform"] or "Einzelunternehmen"),
                                                ("Steuer-Nr.", o["steuernummer"]), ("USt-ID", o["uid"]),
                                                ("GISA", o["gisa"])))
        self._mode = self.main.config.get("darstellung") or "hell"
        self._akz = (self.main.config.get("akzent") or T.BASE).upper()
        self._look_zeigen()
        self.app_name.setText(db.setting("app_name", "Quittly"))
        self.firmenname.setText(db.setting("firmenname"))
        logo = db.resolve(db.setting("logo_pfad"))
        pm = QPixmap(str(logo)) if logo else QPixmap()
        self.logo_prev.setPixmap(pm.scaled(196, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation) if not pm.isNull() else QPixmap())
        if pm.isNull():
            self.logo_prev.setText("Noch kein Logo")
        ic = db.resolve(db.setting("app_icon"))
        from .pdf_rechnung import ASSETS
        pm2 = QPixmap(str(ic)) if ic else T.app_pixmap(104)
        self.icon_prev.setPixmap(pm2.scaled(52, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.data_lbl.setText(str(db.data_dir))
        self.backup_lbl.setText(str(self.main.backup.dir))
        self.update_backup_status()
        for typ, nl in self.nr_lbl.items():
            nl.setText(f"<b>{html.escape(db.next_number(typ, date.today().year))}</b>")
        for k, e in self.texts.items():
            e.setPlainText(db.setting(k).replace("\\n", "\n"))
        self.mail_load()
        self.anfang.setValue(float(db.setting("bank_anfangssaldo", "0") or 0))
        from . import handybelege as HB
        hp = HB.ordner(self.main.config)
        self.handy_lbl.setText(str(hp) if hp else "noch kein Ordner gewählt")
        self.handy_wahl.setText("Ändern …" if hp else "Ordner wählen …")
        self.handy_aus.setVisible(bool(hp))
        self.handy_danach.setCurrentIndex(max(self.handy_danach.findData(self.main.config.get("handy_danach") or "verschieben"), 0))
        n_h = len(HB.neue_belege(self.main.config))
        self.handy_stat.setText("" if not hp else "Ordner gerade nicht erreichbar – läuft das Cloud-Programm?" if not hp.is_dir()
                                else f"Ordner gefunden, {n_h} neue{'r' if n_h == 1 else ''} Beleg{'' if n_h == 1 else 'e'}. "
                                "Bearbeitete Belege liegen als Kopie in Quittly und in deinen Sicherungen.")
        self.ki_stand()
        self.km_satz.setValue(float(db.setting("km_satz", "0.50") or 0.5))
        self.svs.setValue(float(db.setting("svs_grenze", "6613.20") or 0))
        self.fahrt_start.setText(db.setting("fahrt_start"))
        self.cats.blockSignals(True)
        self.cats.setRowCount(0)
        for art in ("E", "A"):
            for c in db.categories(art):
                a = cell("Einnahme" if art == "E" else "Ausgabe", data=c["id"], color=GREEN if art == "E" else RED)
                a.setFlags(a.flags() & ~Qt.ItemIsEditable)
                add_row(self.cats, [a, cell(c["name"]), cell(c["kz"])])
        self.cats.blockSignals(False)
        if not self.cats.property("sized"):
            _apply_widths(self.cats)
        self.fill_rules()

    def fill_rules(self):
        db = self.main.db
        self.rules.blockSignals(True)
        self.rules.setRowCount(0)
        for r in db.rules():
            art = r["kat_art"] or r["art"]
            row = add_row(self.rules, [cell(r["muster"], data=r["id"]), None,
                                       cell("Einnahme" if art == "E" else "Ausgabe", color=GREEN if art == "E" else RED)])
            self.rules.item(row, 2).setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.rules.setCellWidget(row, 1, category_combo(db, art, r["kategorie_id"],
                                                            lambda k, rid=r["id"], alt=r["kategorie_id"]: (
                                                                self._undo.append(("UPDATE rules SET kategorie_id=? WHERE "
                                                                                   "id=?", (alt, rid))),
                                                                db.run("UPDATE rules SET kategorie_id=? WHERE id=?",
                                                                       (k, rid)))))
        self.rules.blockSignals(False)
        if not self.rules.property("sized"):
            _apply_widths(self.rules)

    def update_backup_status(self):
        t = self.main.backup.last_backup_time()
        n = sum(1 for b in self.main.backup.list_backups() if b[2] != "alt")
        self.backup_status.setText(f"Letzte Sicherung: {(iso_to_de(t[:10]) + ', ' + t[11:16]) if t else 'noch keine'}  ·  "
                                   f"{n} Sicherungen")

    # ------------------------------------------------------------ Aktionen
    def edit_own(self):
        if D.ContactDialog(self.main.db, self.main.db.own_contact()["id"], parent=self).exec():
            self.main.changed()

    def _import(self, fn, name, square=False):
        from .imaging import ImageError, import_image
        try:
            return import_image(fn, self.main.db.data_dir / name, square=square).name
        except ImageError as e:
            QMessageBox.warning(self, "Bild nicht lesbar", str(e))
            return None

    def choose_logo(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Logo wählen", "", "Bilder (*.png *.jpg *.jpeg *.webp *.bmp)")
        if fn:
            name = self._import(fn, "logo")
            if name:
                self.set_branding("logo_pfad", name)
                self.main.statusBar().showMessage("Logo übernommen – leere/durchsichtige Ränder wurden "
                                                  "automatisch abgeschnitten.", 8000)

    def choose_icon(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Programm-Icon wählen", "", "Bilder (*.png *.jpg *.jpeg *.ico *.webp)")
        if fn:
            name = self._import(fn, "app_icon", square=True)
            if name:
                self.set_branding("app_icon", name)

    def set_branding(self, key, value):
        self.main.db.set_setting(key, value)
        self.main.apply_branding()
        self.refresh()

    def set_accent(self, col):
        self._akz = col.upper()
        self._look_zeigen()
        self.leiste()

    def _color_menu(self, key):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        for name, col in T.SCHEMES + [("Türkis", "#0891B2"), ("Indigo", "#4F46E5"), ("Braun", "#92400E")]:
            m.addAction(_dot_icon(col), name, lambda c=col: self.set_nav_color(key, c))
        m.addSeparator()
        m.addAction("Eigene Farbe …", lambda: self.pick_nav_color(key))
        m.addAction("Standardfarbe", lambda: self.set_nav_color(key, None))
        return m

    def _icon_menu(self, key):
        from .core import ICON_AUSWAHL
        m = QMenu(self)
        m.addAction("Standard-Symbol", lambda: self.set_nav_icon(key, ""))
        m.addSeparator()
        names = {"uebersicht": "Kacheln", "auftraege": "Aktentasche", "rechnung": "Dokument", "kontakte": "Personen",
                 "produkte": "Paket", "buchungen": "Pfeile", "fahrten": "Auto", "auto": "Auto (klein)",
                 "equipment": "Kamera", "werkzeug": "Werkzeug", "laptop": "Laptop", "lautsprecher": "Lautsprecher",
                 "musik": "Musik", "video": "Video", "pinsel": "Pinsel", "box": "Box", "koffer": "Koffer",
                 "kalender": "Kalender", "dokumente": "Ablage", "ordner": "Ordner", "bank": "Bank", "stern": "Stern",
                 "herz": "Herz", "einstellungen": "Zahnrad"}
        for name in ICON_AUSWAHL:
            m.addAction(icon(name, "#374151", 18), names.get(name, name), lambda n=name: self.set_nav_icon(key, n))
        return m

    def set_nav_icon(self, key, name):
        icons = dict(self.main.config.get("nav_icons") or {})
        if name and name != key:
            icons[key] = name
        else:
            icons.pop(key, None)
        self.main.config.set("nav_icons", icons)
        self.main.apply_nav_colors()
        self.refresh()

    def pick_nav_color(self, key):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self.main.nav_color(key)), self, "Farbe wählen")
        if c.isValid():
            self.set_nav_color(key, c.name())

    def set_nav_color(self, key, col):
        farben = dict(self.main.config.get("nav_farben") or {})
        if col:
            farben[key] = col.upper()
        else:
            farben.pop(key, None)
        self.main.config.set("nav_farben", farben)
        self.main.apply_nav_colors()
        self.refresh()

    def reset_look(self):
        self.main.config.set("nav_farben", {})
        self.main.config.set("nav_icons", {})
        self.main.apply_nav_colors()
        self.set_accent(T.BASE)

    def set_mode(self, mode):
        self._mode = mode
        self._look_zeigen()
        self.leiste()

    def custom_accent(self):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self._akz), self, "Eigene Akzentfarbe")
        if c.isValid():
            self.set_accent(c.name())

    def save_branding(self):
        db = self.main.db
        db.set_setting("app_name", self.app_name.text().strip() or "Quittly")
        db.set_setting("firmenname", self.firmenname.text().strip())
        self.main.apply_branding()
        self.main.statusBar().showMessage("Gespeichert", 4000)

    def change_data_dir(self):
        import sqlite3
        import shutil
        from PySide6.QtCore import QProcess
        main = self.main
        cur = Path(main.db.data_dir).resolve()
        d = QFileDialog.getExistingDirectory(self, "Neuer Datenordner", str(cur.parent))
        if not d:
            return
        new = Path(d).resolve()
        if new == cur:
            return
        if cur in new.parents:
            QMessageBox.warning(self, "Ungültiger Ordner", "Der neue Datenordner darf nicht im aktuellen Datenordner liegen.")
            return
        hinweis = ("\n\nHinweis: Der Ordner liegt in OneDrive. Das funktioniert, solange Quittly nur auf einem PC "
                   "gleichzeitig offen ist. Stell in OneDrive für diesen Ordner „Immer auf diesem Gerät behalten“ ein."
                   if "onedrive" in str(new).lower() else "")
        if (new / "daten.db").exists():
            if QMessageBox.question(self, "Daten gefunden",
                                    f"In {new} liegen bereits Quittly-Daten.\n\nQuittly ab jetzt mit DIESEN Daten "
                                    f"verwenden? Die Daten im bisherigen Ordner bleiben unverändert liegen.{hinweis}"
                                    ) != QMessageBox.Yes:
                return
        else:
            box = QMessageBox(QMessageBox.Question, "Datenordner wechseln",
                              f"Neuer Datenordner:\n{new}\n\nSollen deine Daten (Buchungen, Belege, Rechnungen, "
                              f"Dokumente, Logo) dorthin kopiert werden? Der bisherige Ordner bleibt als Kopie "
                              f"erhalten.{hinweis}", parent=self)
            copy_b = box.addButton("Daten kopieren (empfohlen)", QMessageBox.AcceptRole)
            empty_b = box.addButton("Leer neu beginnen", QMessageBox.DestructiveRole)
            box.addButton("Abbrechen", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is empty_b:
                if QMessageBox.warning(self, "Wirklich leer beginnen?",
                                       "Quittly startet dann ohne Buchungen und Rechnungen. Deine bisherigen Daten "
                                       "bleiben im alten Ordner und sind über „Datenordner ändern“ wieder erreichbar.",
                                       QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                    return
            elif box.clickedButton() is copy_b:
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    new.mkdir(parents=True, exist_ok=True)
                    dst = sqlite3.connect(new / "daten.db")
                    main.db.con.backup(dst)
                    dst.close()
                    for src, rel in main.backup._data_files():
                        t = new / rel
                        t.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, t)
                except Exception as e:
                    QApplication.restoreOverrideCursor()
                    QMessageBox.critical(self, "Kopieren fehlgeschlagen",
                                         f"{e}\n\nEs wurde nichts umgestellt, Quittly arbeitet weiter im alten Ordner.")
                    return
                QApplication.restoreOverrideCursor()
            else:
                return
        main.config.set("data_dir", str(new))
        QMessageBox.information(self, "Neustart", "Quittly startet jetzt mit dem neuen Datenordner neu.")
        args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
        QProcess.startDetached(sys.executable, args)
        main.close()

    def change_backup_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Backup-Ordner wählen")
        if d:
            self.main.config.set("backup_dir", d)
            self.main.backup.set_dir(d)
            self.backup_now()
            self.refresh()

    def backup_now(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            done, msg = self.main.backup.run(force=True)
        except Exception as e:
            done, msg = False, f"Sicherung fehlgeschlagen: {e}"
        finally:
            QApplication.restoreOverrideCursor()
        self.main.statusBar().showMessage(msg, 8000)
        self.update_backup_status()

    def restore(self):
        dlg = D.RestoreDialog(self.main.backup, self)
        if dlg.exec() and dlg.chosen:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                n = self.main.backup.restore(dlg.chosen)
            finally:
                QApplication.restoreOverrideCursor()
            self.main.changed()
            QMessageBox.information(self, "Wiederhergestellt", f"Daten wiederhergestellt ({n} Datei(en) zurückkopiert).")

    # -- E-Mail
    def _mail_store(self):
        k = getattr(self, "_mail_cur", None)
        if k:
            self._mail_buf[k] = (self.mail_betreff.text(), self.mail_text.toPlainText(), self.mail_edit.isChecked())

    def mail_load(self):
        db = self.main.db
        self._mail_buf = {k: (db.setting(f"mail_betreff_{k}"),
                              (db.setting(f"mail_text_{k}") or "").replace("\\n", "\n"),
                              db.setting(f"mail_bearbeiten_{k}", "0") == "1") for k, _n in docops.ANLAESSE}
        self.mail_weg.setCurrentIndex(max(self.mail_weg.findData(docops.mail_weg()), 0))
        self.anr_person.setText(db.setting("mail_anrede_person"))
        self.anr_firma.setText(db.setting("mail_anrede_firma"))
        self.mail_kopie.setChecked(db.setting("mail_kopie", "0") == "1")
        self.mail_kopie_an.setText(db.setting("mail_kopie_an", ""))
        self.mail_bsp.setPlainText(db.setting("mail_beispiele", ""))
        self._mail_cur = None
        self.mail_kind_changed()

    def mail_kind_changed(self, *_):
        self._mail_store()
        k = self.mail_kind.currentData()
        b, t, e = self._mail_buf.get(k, ("", "", False))
        self._mail_cur = None
        self.mail_betreff.setText(b)
        self.mail_text.setPlainText(t)
        self.mail_edit.setChecked(e)
        self.mail_edit.setVisible(k in ("rechnung", "angebot", "mahnung"))        # die anderen kommen immer ins Fenster
        self._mail_cur = k
        self.mail_preview()

    def mail_preview(self, *_):
        from . import docops
        db = self.main.db
        k = self.mail_kind.currentData()
        if k not in ("rechnung", "angebot", "mahnung"):
            c = db.one("SELECT * FROM contacts WHERE typ='Kunde' AND name<>'' ORDER BY id DESC")
            vals = docops.anlass_werte(db, None, c)
            vals["{anrede}"] = docops._replace(self.anr_person.text() if c else self.anr_firma.text(), vals)
            vals.update({"{auftrag}": "Hochzeit Beispiel", "{termin}": "12.06.2027", "{uhrzeit}": "14:00", "{ort}": "Linz",
                         "{galerie}": "https://galerie.example/hochzeit", "{passwort}": "geheim"})
            self.mail_prev.setText("<b>Beispiel</b><br><b>Betreff:</b> " + html.escape(docops.betreff_text(self.mail_betreff.text(), vals)) + "<hr>" +
                                   html.escape(docops._replace(self.mail_text.toPlainText(), vals)).replace("\n", "<br>"))
            return
        typ = "Angebot" if k == "angebot" else "Rechnung"
        d = db.one("SELECT * FROM documents WHERE typ=? AND nummer IS NOT NULL ORDER BY datum DESC, id DESC", (typ,))
        if not d:
            self.mail_prev.setText("<span style='color:#9ca3af'>Noch kein Dokument für eine Vorschau vorhanden.</span>")
            return
        vals = docops.mail_values(db, d, k == "mahnung")
        c = db.one("SELECT * FROM contacts WHERE id=?", (d["contact_id"],)) if d["contact_id"] else None
        tpl = self.anr_person.text() if (c and c["name"]) or not c else self.anr_firma.text()
        vals["{anrede}"] = docops._replace(tpl, vals)
        betr = docops.betreff_text(self.mail_betreff.text(), vals)
        text = docops._replace(self.mail_text.toPlainText(), vals)
        self.mail_prev.setText(f"<b>An:</b> {html.escape(docops.customer_email(db, d) or '—')}<br>"
                               f"<b>Betreff:</b> {html.escape(betr)}<hr>"
                               + html.escape(text).replace("\n", "<br>"))

    def save_mail(self):
        db = self.main.db
        self._mail_store()
        for k, (b, t, e) in self._mail_buf.items():
            db.set_setting(f"mail_betreff_{k}", b.strip())
            db.set_setting(f"mail_text_{k}", t.strip())
            if k in ("rechnung", "angebot", "mahnung"):
                db.set_setting(f"mail_bearbeiten_{k}", "1" if e else "0")
        db.set_setting("mail_anrede_person", self.anr_person.text().strip())
        db.set_setting("mail_anrede_firma", self.anr_firma.text().strip())
        self.main.statusBar().showMessage("E-Mail-Texte gespeichert", 5000)

    def reset_mail(self):
        from .core import DEFAULT_SETTINGS
        k = self.mail_kind.currentData()
        self.mail_betreff.setText(DEFAULT_SETTINGS[f"mail_betreff_{k}"])
        self.mail_text.setPlainText(DEFAULT_SETTINGS[f"mail_text_{k}"])

    def ki_stand(self):
        from . import ki
        da = ki.eingerichtet()
        self.ki_lbl.setText(("Eingeschaltet" if ki.aktiv() else "Ausgeschaltet") + f" – {ki.NAMEN.get(ki.modell(), ki.modell())}" if da else
                            "Nicht eingerichtet. Belege werden ohne KI gelesen.")
        self.ki_btn.setText("Öffnen …" if da else "Einrichten …")

    def ki_fenster(self):
        from .ki import fenster
        fenster(self.main.db, self)
        self.ki_stand()

    def choose_handy(self):
        from . import handybelege as HB
        if HB.cloud_ordner():
            m = HB.vorschlag_menu(self, self.main, self.refresh)
            m.exec(self.handy_wahl.mapToGlobal(self.handy_wahl.rect().bottomLeft()))
        elif HB.einstellen(self, self.main):
            self.refresh()

    def handy_off(self):
        self.main.config.set("handy_ordner", "")
        self.main.handy.neu_starten()
        self.refresh()

    def number_format(self, typ):
        from .nummernformat import NumberFormatDialog
        if NumberFormatDialog(self.main.db, typ, self).exec():
            self.refresh()

    def save_invoice(self):
        db = self.main.db
        for k, e in self.texts.items():
            db.set_setting(k, e.toPlainText().strip())
        self.main.statusBar().showMessage("Einstellungen gespeichert", 5000)

    def cat_changed(self, it):
        cid = self.cats.item(it.row(), 0).data(Qt.UserRole)
        col = {1: "name", 2: "kz"}.get(it.column())
        if col:
            db = self.main.db
            alt = db.one(f"SELECT {col} v FROM categories WHERE id=?", (cid,))["v"]
            if alt != it.text().strip():
                self._undo.append((f"UPDATE categories SET {col}=? WHERE id=?", (alt, cid)))
                db.run(f"UPDATE categories SET {col}=? WHERE id=?", (it.text().strip(), cid))

    def add_cat(self, art):
        cid = self.main.db.run("INSERT INTO categories(art,name,kz,sort) VALUES(?,?,?,500)", (art, "Neue Kategorie", ""))
        self._undo.append(("DELETE FROM categories WHERE id=? AND NOT EXISTS (SELECT 1 FROM bookings WHERE kategorie_id=?)",
                           (cid, cid)))
        self.refresh()

    def del_cat(self):
        r = self.cats.currentRow()
        if r < 0:
            return
        cid = self.cats.item(r, 0).data(Qt.UserRole)
        n = self.main.db.one("SELECT COUNT(*) n FROM bookings WHERE kategorie_id=?", (cid,))["n"]
        if n:
            QMessageBox.information(self, "Wird verwendet", f"Die Kategorie wird bei {n} Buchung(en) verwendet.")
            return
        self._merke_zeilen("rules", "kategorie_id", cid)
        self._merke_zeilen("categories", "id", cid)
        self.main.db.run("DELETE FROM rules WHERE kategorie_id=?", (cid,))
        self.main.db.run("DELETE FROM categories WHERE id=?", (cid,))
        self.refresh()

    def _merke_zeilen(self, table, col, val):
        """Zeilen vor dem Löschen merken, damit „Abbrechen“ sie zurückholt."""
        for r in self.main.db.q(f"SELECT * FROM {table} WHERE {col}=?", (val,)):
            ks = list(r.keys())
            self._undo.append((f"INSERT INTO {table}({','.join(ks)}) VALUES({','.join('?' * len(ks))})", tuple(r)))

    def rule_changed(self, it):
        if it.column() == 0:
            rid = it.data(Qt.UserRole)
            alt = self.main.db.one("SELECT muster FROM rules WHERE id=?", (rid,))["muster"]
            if alt == it.text().strip():
                return
            self._undo.append(("UPDATE rules SET muster=? WHERE id=?", (alt, rid)))
            self.main.db.run("UPDATE rules SET muster=? WHERE id=?", (it.text().strip(), it.data(Qt.UserRole)))

    def add_rule(self, art):
        k = self.main.db.unassigned_category(art)
        rid = self.main.db.run("INSERT INTO rules(muster, art, kategorie_id) VALUES(?,?,?)", ("NEUER SUCHTEXT", art, k))
        self._undo.append(("DELETE FROM rules WHERE id=?", (rid,)))
        self.fill_rules()

    def del_rule(self):
        for rid in selected_ids(self.rules):
            self._merke_zeilen("rules", "id", rid)
            self.main.db.run("DELETE FROM rules WHERE id=?", (rid,))
        self.fill_rules()

    def apply_rules(self):
        if self.geaendert() and not self.anwenden():      # Regeln wirken auf Buchungen – vorher speichern
            return
        n = self.main.db.apply_rules()
        self.main.changed()
        QMessageBox.information(self, "Regeln angewendet", f"{n} Buchung(en) automatisch zugeordnet.")
