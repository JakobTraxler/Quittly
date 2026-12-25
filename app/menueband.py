"""Menüband für den Layout-Editor, aufgebaut wie in Word: Start · Einfügen · Element · Ansicht."""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QComboBox, QFontComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget)

from . import theme as T
from .icons import icon

GRAU = "#374151"


def _stil():
    d = T.d
    return f"""
QTabWidget#band {{ background: transparent; }}
QTabWidget#band::pane {{ border: 1px solid {d('#e5e7eb')}; border-radius: 8px; background: {d('#ffffff')}; top: 0px; }}
QTabWidget#band > QTabBar::tab {{ padding: 5px 4px 6px 4px; margin-right: 20px; }}
QWidget#bandSeite {{ background: {d('#ffffff')}; }}
QScrollArea#bandRolle {{ background: {d('#ffffff')}; border: none; border-radius: 8px; }}
QToolButton#band {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 3px; color: {d('#374151')}; }}
QToolButton#band:hover {{ background: {d('#f3f4f6')}; }}
QToolButton#band:checked {{ background: {d('#fff1ea')}; border-color: {d('#fbd5c7')}; }}
QToolButton#band:disabled {{ color: {d('#c4c8cf')}; }}
QToolButton#band::menu-indicator {{ image: none; width: 0; }}
QLabel#bandName {{ color: {d('#9ca3af')}; font-size: 11px; }}
QFrame#bandStrich {{ background: {d('#e5e7eb')}; border: none; }}
"""


def knopf(text="", ic=None, tip="", fn=None, merk=False, gross=False, menue=None):
    """Knopf im Band. gross = Symbol über dem Text (wie „Bild“ in Word), merk = bleibt gedrückt (F, K, U)."""
    b = QToolButton()
    b.setObjectName("band")
    b.setStyleSheet(_stil())
    b.setFocusPolicy(Qt.NoFocus)                       # wer gerade schreibt, schreibt weiter
    b.setCheckable(merk)
    if ic:
        b.setIcon(icon(ic, GRAU, 24 if gross else 17))
        b.setIconSize(QSize(24, 24) if gross else QSize(17, 17))
    if text:
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon if gross else Qt.ToolButtonTextBesideIcon if ic else Qt.ToolButtonTextOnly)
    b.setMinimumSize(*((62, 60) if gross else (30, 29)))
    if tip:
        b.setToolTip(tip)
    if fn:
        b.clicked.connect(lambda *_: fn())
    if menue:
        b.setPopupMode(QToolButton.InstantPopup)
        b.setMenu(menue)
    return b


class Band(QTabWidget):
    HOCH = 138

    def __init__(self):
        super().__init__()
        self.setObjectName("band")
        self.setStyleSheet(_stil())
        self.setFixedHeight(self.HOCH)
        self.setFocusPolicy(Qt.NoFocus)
        self.tabBar().setFocusPolicy(Qt.NoFocus)

    def seite(self, name):
        w = QWidget()
        w.setObjectName("bandSeite")
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 4, 8, 3)
        h.setSpacing(8)
        r = QScrollArea()
        r.setObjectName("bandRolle")
        r.setWidgetResizable(True)
        r.setFrameShape(QFrame.NoFrame)
        r.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        r.setWidget(w)
        self.addTab(r, name)
        h.addStretch()
        return h

    @staticmethod
    def leeren(h):
        while h.count() > 1:                            # der Abstand am Ende bleibt
            it = h.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()

    @staticmethod
    def gruppe(h, name):
        """Neue Gruppe rechts neben den vorhandenen. Gibt ein Raster zurück (Zeile 0 und 1)."""
        if h.count() > 1:
            s = QFrame()
            s.setObjectName("bandStrich")
            s.setFixedWidth(1)
            h.insertWidget(h.count() - 1, s)
        w = QWidget()
        w.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        g = QGridLayout()
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(3)
        g.setVerticalSpacing(3)
        v.addLayout(g)
        v.addStretch()
        lb = QLabel(name)
        lb.setObjectName("bandName")
        lb.setAlignment(Qt.AlignCenter)
        v.addWidget(lb)
        h.insertWidget(h.count() - 1, w)
        return g


class Schriftwahl(QFontComboBox):
    gewaehlt = Signal(str)

    def __init__(self):
        super().__init__()
        self.setEditable(False)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(10)
        self.setFixedWidth(186)
        self.setToolTip("Schriftart")
        self.currentFontChanged.connect(lambda f: self.gewaehlt.emit(f.family()))

    def zeig(self, name):
        self.blockSignals(True)
        self.setCurrentFont(QFont(name))
        self.blockSignals(False)


class Groessenwahl(QComboBox):
    gewaehlt = Signal(float)
    STUFEN = (6, 7, 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72)

    def __init__(self):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.addItems([str(x) for x in self.STUFEN])
        self.setFixedWidth(84)
        self.setToolTip("Schriftgröße in Punkt")
        self.wert = 10.0
        self.activated.connect(lambda *_: self._nimm())
        self.lineEdit().editingFinished.connect(self._nimm)

    @staticmethod
    def _text(v):
        return f"{v:g}".replace(".", ",")

    def zeig(self, v):
        self.wert = float(v or 10)
        self.setCurrentText(self._text(self.wert))
        self.lineEdit().setCursorPosition(0)

    def _nimm(self):
        try:
            v = max(4.0, min(float(self.currentText().replace(",", ".")), 72.0))
        except ValueError:
            v = self.wert
        neu = v != self.wert
        self.zeig(v)
        if neu:
            self.gewaehlt.emit(v)

    def schritt(self, auf):
        v = self.wert
        self.zeig(next((x for x in self.STUFEN if x > v), 72) if auf else next((x for x in reversed(self.STUFEN) if x < v), 4))
        self.gewaehlt.emit(self.wert)
