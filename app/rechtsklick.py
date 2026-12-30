"""Rechtsklick überall gleich: dieselben Aktionen wie die Knöpfe daneben, dazu Ändern, Anhaken und Kopieren.

aus_knoepfen(liste, …) verbindet eine Liste mit ihren Knöpfen. Listen ohne eigene Aktionen bekommen über standard()
(aufgerufen vom Programm-Filter) wenigstens „Kopieren“."""
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QLayout, QListView, QMenu, QPushButton, QTableView, QToolButton)


def _knoepfe(quellen):
    for q in quellen:
        if isinstance(q, QLayout):
            for i in range(q.count()):
                it = q.itemAt(i)
                if it.widget() is not None:
                    yield from _knoepfe([it.widget()])
                elif it.layout() is not None:
                    yield from _knoepfe([it.layout()])
        elif isinstance(q, (QPushButton, QToolButton)):
            yield q
        elif isinstance(q, tuple):
            yield q
        elif q is not None and q.layout() is not None and not isinstance(q, QAbstractItemView):   # z. B. Knopf mit kleinem i daneben
            yield from _knoepfe([q.layout()])


NAMEN = {"↑": "Nach oben", "▲ Nach oben": "Nach oben", "↓": "Nach unten", "▼ Nach unten": "Nach unten", "− Entfernen": "Entfernen"}


def _text(b):
    t = b.text().strip().rstrip("▾").strip()
    return NAMEN.get(t, t)


def zeilentext(view, idx):
    """Ganze Zeile als Text (für „Kopieren“)."""
    if isinstance(view, QListView):
        return idx.data(Qt.DisplayRole) or ""
    m, out = view.model(), []
    spalten = list(range(m.columnCount(idx.parent())))
    if isinstance(view, QTableView):                 # so, wie man sie sieht (Spalten lassen sich verschieben)
        spalten.sort(key=view.horizontalHeader().visualIndex)
    for c in spalten:
        if isinstance(view, QTableView) and view.isColumnHidden(c):
            continue
        t = m.index(idx.row(), c, idx.parent()).data(Qt.DisplayRole)
        if t not in (None, ""):
            out.append(str(t))
    return "\t".join(out)


def kopieren_anhaengen(m, view, idx):
    t = idx.data(Qt.DisplayRole)
    zeile = zeilentext(view, idx)
    if not zeile:
        return
    if m.actions() and not m.actions()[-1].isSeparator():
        m.addSeparator()
    if t not in (None, "") and str(t) != zeile:
        kurz = " ".join(str(t).split())
        kurz = (kurz[:32] + " …" if len(kurz) > 33 else kurz).replace("&", "&&")
        m.addAction(f"„{kurz}“ kopieren", lambda: QApplication.clipboard().setText(str(t)))
        m.addAction("Ganze Zeile kopieren", lambda: QApplication.clipboard().setText(zeile))
    else:
        m.addAction("Kopieren", lambda: QApplication.clipboard().setText(zeile))


def _haken(view, idx):
    """Index der Zelle mit Haken in dieser Zeile (Listen: die Zeile selbst)."""
    m = view.model()
    n = 1 if isinstance(view, QListView) else m.columnCount(idx.parent())
    for c in [idx.column()] + [c for c in range(n) if c != idx.column()]:
        i = m.index(idx.row(), c, idx.parent())
        if i.flags() & Qt.ItemIsUserCheckable and i.data(Qt.CheckStateRole) is not None:
            return i
    return QModelIndex()


def menue(view, pos, quellen=(), oeffnen=None):
    """Baut das Menü für die Stelle pos. Neben den Einträgen (leere Fläche) bleiben nur die Knöpfe, die etwas anlegen."""
    idx = view.indexAt(pos)
    m = QMenu(view)
    if idx.isValid():
        sm = view.selectionModel()
        if sm is not None and view.selectionMode() != QAbstractItemView.NoSelection and not sm.isRowSelected(idx.row(), idx.parent()) \
                and not sm.isSelected(idx):
            view.setCurrentIndex(idx)
            if view.currentIndex() != idx and view.currentIndex().row() != idx.row():
                return None                                   # „Hier bleiben“ gewählt
        elif view.currentIndex().row() != idx.row() and sm is not None:
            from PySide6.QtCore import QItemSelectionModel
            sm.setCurrentIndex(idx, QItemSelectionModel.NoUpdate)
        if oeffnen:
            m.addAction(oeffnen[0], oeffnen[1])
        if view.editTriggers() != QAbstractItemView.NoEditTriggers and idx.flags() & Qt.ItemIsEditable and idx.flags() & Qt.ItemIsEnabled:
            m.addAction("Ändern", lambda: view.edit(idx))
        h = _haken(view, idx)
        if h.isValid() and h.flags() & Qt.ItemIsEnabled:
            an = Qt.CheckState(h.data(Qt.CheckStateRole)) == Qt.Checked
            m.addAction("Haken entfernen" if an else "Anhaken",
                        lambda: view.model().setData(h, Qt.Unchecked.value if an else Qt.Checked.value, Qt.CheckStateRole))
    neu, rest = [], []
    for b in _knoepfe(quellen):
        if isinstance(b, tuple):
            (neu if b[0].startswith("+") else rest).append(b)
        elif b.isVisibleTo(b.window()) and b.isEnabled() and _text(b):
            (neu if _text(b).startswith("+") else rest).append(b)

    def dazu(b):
        if isinstance(b, tuple):
            m.addAction(b[0], b[1])
        elif isinstance(b, QToolButton) and b.menu():
            u = b.menu()
            a = m.addAction(_text(b))
            a.setMenu(u)
        else:
            m.addAction(_text(b), b.click)
    if idx.isValid():
        weg = [b for b in rest if not isinstance(b, tuple) and any(w in _text(b) for w in ("Entfern", "Lösch"))
               or isinstance(b, tuple) and any(w in b[0] for w in ("Entfern", "Lösch"))]
        for b in rest:
            if b not in weg:
                dazu(b)
        if neu:
            if m.actions():
                m.addSeparator()
            for b in neu:
                dazu(b)
        if weg:
            m.addSeparator()
            for b in weg:
                dazu(b)
        kopieren_anhaengen(m, view, idx)
    else:
        for b in neu:
            dazu(b)
    return m


def zeigen(view, pos, quellen=(), oeffnen=None):
    m = menue(view, pos, quellen, oeffnen)
    if m is not None and not m.isEmpty():
        m.exec(view.viewport().mapToGlobal(pos))
        return True
    return False


def aus_knoepfen(view, *quellen, oeffnen=None):
    """quellen: Knöpfe, Layouts mit Knöpfen oder (Text, Funktion). oeffnen: (Text, Funktion) für den Doppelklick."""
    view.setContextMenuPolicy(Qt.CustomContextMenu)
    view.customContextMenuRequested.connect(lambda pos: zeigen(view, pos, quellen, oeffnen))


def standard(viewport, ev):
    """Rechtsklick in einer Liste ohne eigenes Menü. True = erledigt."""
    view = viewport.parent()
    if not isinstance(view, QAbstractItemView) or view.contextMenuPolicy() != Qt.DefaultContextMenu or view.viewport() is not viewport \
            or view.window().windowType() == Qt.Popup:
        return False
    return zeigen(view, ev.pos())
