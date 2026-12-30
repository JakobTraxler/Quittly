"""Für alle Tabellen in Quittly: Rechtsklick auf die Spaltenüberschrift →
Standard-Sortierung festlegen, Spalten ein-/ausblenden, Spaltenbreiten zurücksetzen.
Wird einmal für die ganze App installiert (install(app)) und merkt sich alles pro Tabelle."""
import hashlib

from PySide6.QtCore import QEvent, QObject, QSettings, Qt
from PySide6.QtWidgets import QAbstractItemView, QMenu, QTableWidget, QTableWidgetItem, QTreeWidget
import re as _re

SORT = Qt.UserRole + 1
_NUM = _re.compile(r"^\s*([+\-−]?)\s*([\d.\s]*\d(?:,\d+)?)\s*(€|eur|km|std|h|min|%|stk|x|×)?\s*$", _re.I)
_DATE = _re.compile(r"^\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
_PARTS = _re.compile(r"(\d+)")


def sort_key(text):
    """Sortierschlüssel für Zellentext: Zahlen (auch „1.234,56 €“, „31,5 km“) nach Wert, Datum dd.mm.yyyy
    chronologisch, sonst „natürlich“ (RE-11 vor RE-100)."""
    t = (text or "").strip()
    d = _DATE.match(t)
    if d:
        return (1, int(d.group(3)) * 10000 + int(d.group(2)) * 100 + int(d.group(1)), t.lower())
    m = _NUM.match(t)
    if m and _re.search(r"\d", m.group(2)):
        num = m.group(2).replace(" ", "")
        if "," in num or num.count(".") > 1 or _re.search(r"\.\d{3}$", num):
            num = num.replace(".", "").replace(",", ".")
        try:
            v = float(num)
            return (0, -v if m.group(1) in ("-", "−") else v, "")
        except ValueError:
            pass
    return (2, 0, tuple((0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in _PARTS.split(t) if p))


class SortItem(QTableWidgetItem):
    """Tabellenzelle: sortiert nach eigenem Wert (SORT-Rolle) oder sinnvoll nach dem Text (Zahlen nach Wert)."""

    def __lt__(self, other):
        a, b = self.data(SORT), other.data(SORT)
        if a is not None and b is not None:
            try:
                return a < b
            except TypeError:
                return str(a) < str(b)
        ka, kb = sort_key(self.text()), sort_key(other.text())
        if ka[0] != kb[0]:
            return ka[0] < kb[0]
        return ka < kb


def _settings():
    return QSettings("Quittly", "Quittly")


def _headers(t):
    if isinstance(t, QTreeWidget):
        h = t.headerItem()
        return [h.text(c) for c in range(t.columnCount())]
    return [(t.horizontalHeaderItem(c).text() if t.horizontalHeaderItem(c) else str(c))
            for c in range(t.columnCount())]


def table_key(t):
    if t.objectName().startswith("t_"):
        return t.objectName()
    w = t.window()
    raw = f"{type(w).__name__}|{'|'.join(_headers(t))}"
    return "x_" + hashlib.md5(raw.encode()).hexdigest()[:10]


def _header(t):
    return t.header() if isinstance(t, QTreeWidget) else t.horizontalHeader()


def _sortable(t):
    """Nur Tabellen sortieren, bei denen die Reihenfolge keine Bedeutung hat (keine Eingabetabellen)."""
    if t.isSortingEnabled():
        return True
    if isinstance(t, QTreeWidget):
        return False
    return t.editTriggers() == QAbstractItemView.NoEditTriggers and t.columnCount() > 1


def apply(t):
    """Gespeicherte Sortierung und ausgeblendete Spalten anwenden."""
    key = table_key(t)
    s = _settings()
    hidden = s.value(f"tabelle/{key}/versteckt") or []
    if isinstance(hidden, str):
        hidden = [hidden]
    if hasattr(t, "_sp"):
        t._sp.anwenden()
    for c in range(t.columnCount() if not hasattr(t, "_sp") else 0):
        want = str(c) in [str(x) for x in hidden]
        if isinstance(t, QTreeWidget):
            t.setColumnHidden(c, want)
        elif t.isColumnHidden(c) != want:
            t.setColumnHidden(c, want)
    sort = s.value(f"tabelle/{key}/sortierung")
    if sort and _sortable(t):
        try:
            col, order = int(sort[0]), Qt.AscendingOrder if str(sort[1]) == "auf" else Qt.DescendingOrder
        except (ValueError, IndexError, TypeError):
            return
        if col < t.columnCount():
            if isinstance(t, QTreeWidget):
                t.setSortingEnabled(True)
                t.sortItems(col, order)
            else:
                t.setSortingEnabled(True)
                t.sortItems(col, order)


def menu(t, pos):
    h = _header(t)
    col = h.logicalIndexAt(pos)
    heads = _headers(t)
    key = table_key(t)
    s = _settings()
    m = QMenu(t)
    if _sortable(t) and 0 <= col < len(heads):
        name = heads[col] or f"Spalte {col + 1}"
        m.addSection(f"Spalte „{name}“")
        m.addAction(f"Standardmäßig nach „{name}“ sortieren – aufsteigend (A→Z, alt→neu)",
                    lambda: _set_sort(t, col, "auf"))
        m.addAction(f"Standardmäßig nach „{name}“ sortieren – absteigend (Z→A, neu→alt)",
                    lambda: _set_sort(t, col, "ab"))
        if s.value(f"tabelle/{key}/sortierung"):
            m.addAction("Standard-Sortierung entfernen", lambda: s.remove(f"tabelle/{key}/sortierung"))
        m.addSeparator()
    if hasattr(t, "_sp"):
        m.addAction("Spalten auswählen …", t._sp.fenster)
        sichtbar, folge = t._sp.stand()
        if 0 <= col < len(heads) and len(sichtbar) > 1 and not (t._sp.baum and col == 0):
            k = t._sp.ids()[col]
            m.addAction(f"„{t._sp.titel(col).replace('&', '&&')}“ ausblenden", lambda: t._sp.setzen(sichtbar - {k}, folge))
    sub = m.addMenu("Spalten ein-/ausblenden") if not hasattr(t, "_sp") else None
    for c, name in enumerate(heads if sub else []):
        if not name.strip():
            continue
        a = sub.addAction(name.replace("&", "&&"))
        a.setCheckable(True)
        a.setChecked(not t.isColumnHidden(c))
        a.toggled.connect(lambda on, c=c: _set_hidden(t, c, not on))
    m.addSeparator()
    if hasattr(t, "_defaults"):            # Tabellen aus make_table (merken sich Breiten selbst)
        from .tabs import _auto_widths
        m.addAction("Spaltenbreiten passend machen", lambda: (_settings().remove(f"breite/{t.objectName()}"), _auto_widths(t)))
    else:
        m.addAction("Spaltenbreiten passend machen", lambda: [t.resizeColumnToContents(c) for c in range(len(heads))
                                                              if not t.isColumnHidden(c)])
    m.exec(h.mapToGlobal(pos))


def _set_sort(t, col, order):
    _settings().setValue(f"tabelle/{table_key(t)}/sortierung", [col, order])
    apply(t)


def _set_hidden(t, col, hide):
    key = table_key(t)
    s = _settings()
    hidden = [str(x) for x in (s.value(f"tabelle/{key}/versteckt") or [])]
    if hide and str(col) not in hidden:
        if t.columnCount() - len(hidden) <= 1:
            return
        hidden.append(str(col))
    if not hide:
        hidden = [x for x in hidden if x != str(col)]
    s.setValue(f"tabelle/{key}/versteckt", hidden)
    t.setColumnHidden(col, hide)
    if hasattr(t, "_defaults"):
        from .tabs import _apply_widths
        _apply_widths(t)


def enhance(t):
    if getattr(t, "_tk", False):
        return
    h = _header(t)
    if h is None or h.isHidden():
        t._tk = True
        return
    t._tk = True
    try:
        h.customContextMenuRequested.disconnect()
    except (RuntimeError, TypeError):
        pass
    h.setContextMenuPolicy(Qt.CustomContextMenu)
    h.customContextMenuRequested.connect(lambda pos: menu(t, pos))
    tip = h.toolTip()
    if "Rechtsklick" not in tip:
        h.setToolTip((tip + " · " if tip else "") + ("Rechtsklick = Spalten auswählen, Standard-Sortierung" if hasattr(t, "_sp") else
                                                      "Rechtsklick = Standard-Sortierung, Spalten ein-/ausblenden"))


class _Filter(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and isinstance(obj, (QTableWidget, QTreeWidget)):
            first = not getattr(obj, "_tk", False)
            enhance(obj)
            if first and not _header(obj).isHidden():
                apply(obj)
        return False


_filter = None


def install(app):
    global _filter
    _filter = _Filter(app)
    app.installEventFilter(_filter)
