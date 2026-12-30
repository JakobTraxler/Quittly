"""Hauptfenster und Programmstart."""
import sys
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QLocale, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QStyledItemDelegate, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton,
                               QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import dialogs as D
from . import export
from .backup import BackupManager
from .core import APP_TITLE, VERSION, Config, Database
from .icons import icon, rich
from . import theme as T
from .pdf_rechnung import ASSETS, load_fonts
from .tabs import (BankTab, BuchungenTab, ContactsTab, DocumentsTab, EquipmentTab, OverviewTab, ProductsTab,
                   SettingsTab, TripsTab)

STYLE = """
* { font-family: 'Segoe UI Variable Text', 'Segoe UI', '.AppleSystemUIFont', 'SF Pro Text', 'Helvetica Neue', 'Jost', sans-serif; font-size: 13px; color: #1f2937; }
QMainWindow, QDialog, #content, QScrollArea, QScrollArea > QWidget > QWidget { background: #f6f7f9; }
QLabel { background: transparent; }

/* Seitenleiste */
#sidebar { background: #ffffff; border-right: 1px solid #e8eaee; }
#brand { font-size: 18px; font-weight: 700; color: #E74011; padding: 4px 8px; }
#brandSub { color: #9ca3af; font-size: 11px; padding: 0 8px 10px 8px; }
#nav { background: transparent; border: none; outline: 0; }
#nav::item { padding: 7px 10px; margin: 1px 6px; border-radius: 8px; color: #374151; }
#nav::item:hover { background: #f3f4f6; }
#nav::item:selected { background: #fff1ea; color: #c2410c; font-weight: 600; }

/* Kopfleiste */
#topbar { background: transparent; }
#pageTitle { font-size: 22px; font-weight: 700; color: #111827; }
#pageSub { color: #6b7280; font-size: 12px; }
#hint { color: #6b7280; font-size: 12px; }
#sumLabel { font-size: 14px; font-weight: 600; padding: 6px 4px; }
#cardTitle { color: #6b7280; font-size: 11px; font-weight: 600; letter-spacing: 0.5px; }
#warnBox { background: #fffbeb; border: 1px solid #fde68a; border-radius: 10px; padding: 10px 14px; color: #92400e; }
#card { background: white; border: 1px solid #eceef2; border-radius: 12px; }
#segBox { background: #eef0f3; border-radius: 10px; }
QFrame#mapCard { border: none; background: transparent; }
QPushButton#segBtnE, QPushButton#segBtnA { background: transparent; border: none; border-radius: 8px;
    padding: 7px 18px; font-weight: 600; color: #6b7280; }
QPushButton#segBtnE:hover, QPushButton#segBtnA:hover { color: #1f2937; }
QPushButton#segBtnE:checked { background: white; color: #16a34a; }
QPushButton#segBtn { background: transparent; border: none; border-radius: 8px; padding: 6px 16px; color: #6b7280;
    font-weight: 600; }
QPushButton#segBtn:hover { color: #1f2937; }
QPushButton#segBtn:checked { background: white; color: #ea580c; }
QPushButton#segBtnA:checked { background: white; color: #dc2626; }
QPushButton#todoItem { text-align: left; background: #fafbfc; border: 1px solid #eceef2; border-radius: 8px;
    padding: 7px 12px; font-weight: 500; }
QPushButton#todoItem:hover { background: #fff1ea; border-color: #fbd5c7; }
#trend { font-size: 12px; }
#bannerDraft { background: #fffbeb; border: 1px solid #fde68a; border-radius: 8px; padding: 8px 12px; color: #92400e; }
#suggestBar { background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; color: #1e3a8a; }
QPushButton#suggestChip { background: #eff6ff; border: 1px solid #bfdbfe; color: #1e40af; border-radius: 11px; padding: 2px 10px; font-size: 12px; }
QPushButton#suggestChip:hover { background: #dbeafe; }
#bannerLocked { background: #f3f4f6; border: 1px solid #e5e7eb; border-radius: 8px; padding: 8px 12px; color: #374151; }
QToolButton#primaryTool { background: #E74011; color: white; border: none; border-radius: 8px; padding: 8px 16px;
    font-weight: 600; }
QToolButton#primaryTool:hover { background: #cf3a0f; }
QPushButton#chip { background: #f3f4f6; border: 1px solid #e5e7eb; border-radius: 12px; padding: 3px 10px;
    font-size: 12px; color: #374151; }
QPushButton#chip:hover { background: #fff1ea; border-color: #fbd5c7; }
#heroTitle { font-size: 20px; font-weight: 700; color: #111827; }
#infoCard { background: #fafbfc; border: 1px solid #eceef2; border-radius: 10px; }
#infoText { color: #1f2937; font-size: 13px; }
#logoBox { background: white; border: 1px dashed #d6d9de; border-radius: 10px; color: #9ca3af; }
QToolButton#colorPick { text-align: left; padding: 5px 10px; font-size: 12px; }
QPushButton#modeBtn { padding: 9px 16px; border-radius: 10px; font-weight: 600; }
QPushButton#modeBtn:checked { border: 2px solid #E74011; background: #fff1ea; color: #111827; }
QToolButton#tplSwatch { border: 2px solid transparent; border-radius: 15px; padding: 2px; background: transparent; }
QToolButton#tplSwatch:hover { border-color: #e5e7eb; }
QToolButton#tplSwatch:checked { border-color: #1f2937; }
QToolButton#swatch { border: 2px solid transparent; border-radius: 12px; background: white; padding: 6px 4px 4px 4px;
    font-size: 12px; color: #374151; }
QToolButton#swatch:hover { border-color: #e5e7eb; background: #f9fafb; }
QToolButton#swatch:checked { border-color: #1f2937; background: white; font-weight: 600; }

/* Buttons */
QPushButton, QToolButton { padding: 7px 14px; border: 1px solid #dfe2e7; border-radius: 8px; background: white;
                           color: #1f2937; font-weight: 500; }
QPushButton:hover, QToolButton:hover { background: #f9fafb; border-color: #c9cdd4; }
QPushButton:pressed { background: #f3f4f6; }
QPushButton:disabled, QToolButton:disabled { color: #a3a8b1; background: #f3f4f6; border-color: #eceef2; }
QPushButton#primary { background: #E74011; color: white; border: 1px solid #E74011; font-weight: 600; }
QPushButton#primary:hover { background: #cf3a0f; }
QPushButton#primary:disabled { background: #f3f4f6; color: #9ca3af; border-color: #e5e7eb; }
QPushButton#primaryGreen { background: #16a34a; color: white; border: 1px solid #16a34a; font-weight: 600; }
QPushButton#primaryGreen:hover { background: #15803d; }
QPushButton#primaryRed { background: #dc2626; color: white; border: 1px solid #dc2626; font-weight: 600; }
QPushButton#primaryRed:hover { background: #b91c1c; }
QPushButton#primaryPurple { background: #7c3aed; color: white; border: 1px solid #7c3aed; font-weight: 600; }
QPushButton#primaryTeal { background: #0f766e; color: white; border: 1px solid #0f766e; font-weight: 600; }
QTreeWidget#folderTree { background: white; border: 1px solid #eceef2; border-radius: 12px; padding: 6px; outline: 0; }
QTreeWidget#folderTree::item { padding: 5px 4px; border-radius: 6px; }
QTreeWidget#folderTree::item:selected { background: #ecfdf5; color: #0f766e; font-weight: 600; }
QTreeWidget#equipTree { background: white; border: 1px solid #eceef2; border-radius: 12px; padding: 4px; outline: 0; }
QTreeWidget#equipTree::item { padding: 6px 2px; border-bottom: 1px solid #f3f4f6; }
QTreeWidget#equipTree::item:selected { background: #f5f3ff; color: #4c1d95; }
QTreeWidget#equipTree::item:hover:!selected { background: #faf9ff; }
QPushButton#primaryCyan { background: #0891b2; color: white; border: 1px solid #0891b2; font-weight: 600; }
QToolButton#saveBtn { border: 1px solid #e5e7eb; background: white; border-radius: 8px; padding: 5px; }
QToolButton#saveBtn:hover { background: #fff1ea; border-color: #fbd5c7; }
QToolButton#saveBtn:pressed { background: #ffe1d3; }
QToolButton#iconBtn { border: 1px solid transparent; background: transparent; padding: 4px; border-radius: 6px; }
QToolButton#iconBtn:hover { background: #fff1ea; border-color: #fbd5c7; }
QToolButton#iconBtn:disabled { background: transparent; }
QTabWidget::pane { border: none; border-top: 1px solid #eceef2; top: -1px; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; border: none; padding: 9px 2px 9px 2px; margin-right: 26px; color: #6b7280;
    border-bottom: 3px solid transparent; font-weight: 600; }
QTabBar::tab:selected { color: #E74011; border-bottom: 3px solid #E74011; }
QTabBar::tab:hover:!selected { color: #111827; }
QTabWidget#subTabs::pane { border: none; }

/* Buchungen: Kennzahlen + Filter-Chips */
#kpiCard, #kpiWarn { background: white; border: 1px solid #eceef2; border-radius: 12px; }
#kpiWarn { background: #fffbeb; border-color: #fcd34d; }
#kpiWarn[ok="true"] { background: #f0fdf4; border-color: #bbf7d0; }
#kpiTitle { color: #6b7280; font-size: 12px; }
#kpiValue { font-size: 21px; font-weight: 700; color: #111827; }
#kpiWarn #kpiValue { color: #b45309; }
#kpiWarn[ok="true"] #kpiValue { color: #15803d; }
QPushButton#filterChip { background: white; border: 1px solid #e5e7eb; border-radius: 14px; padding: 5px 12px;
    color: #4b5563; font-weight: 500; }
QPushButton#filterChip:hover { border-color: #c9cdd4; color: #111827; }
QPushButton#filterChip:checked { background: #2563eb; border-color: #2563eb; color: white; }
QPushButton#filterChip[warn="true"] { border-color: #fcd34d; color: #b45309; font-weight: 600; }
QPushButton#filterChip[warn="true"]:checked { background: #b45309; border-color: #b45309; color: white; }
QToolButton#moreBtn { background: white; border: 1px solid #dfe2e7; border-radius: 8px; padding: 6px 12px; color: #374151; }
QToolButton#spaltenKnopf { background: white; border: 1px solid #dfe2e7; border-radius: 8px; padding: 6px 10px; color: #374151; }
QToolButton#spaltenKnopf:hover { border-color: #9ca3af; }
QToolButton#moreBtn::menu-indicator { image: none; width: 0; }
QToolButton#iconPick { background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 2px;
    min-width: 26px; min-height: 24px; }
QToolButton#iconPick:hover { background: white; border-color: #dfe2e7; }
QToolButton#iconPick::menu-indicator { image: none; width: 0; }

/* Einheitlicher Kopf in Detailfenstern */
#dlgHead { background: transparent; }
#dlgIcon { border-radius: 11px; }
#dlgTitle { font-size: 19px; font-weight: 700; color: #111827; }
#dlgSub { color: #6b7280; font-size: 12px; }
#dlgFoot { border-top: 1px solid #eceef2; }

/* Import-Fenster */
#dropZone { border: 2px dashed #cbd5e1; border-radius: 12px; background: #f8fafc; }
#dropZone[hover="true"] { border-color: #2563eb; background: #eff6ff; }
QPushButton#importCard { background: white; border: 1px solid #e5e7eb; border-radius: 12px; padding: 12px 14px;
    text-align: left; }
QPushButton#importCard:hover { border-color: #93c5fd; background: #f8fbff; }
QPushButton#danger { color: #b91c1c; }
QPushButton#danger:hover { background: #fef2f2; border-color: #fecaca; }
QPushButton#ghost { background: white; border: 1px solid #dfe2e7; color: #374151; }
QPushButton#ghost:hover { background: #f9fafb; border-color: #c9cdd4; }
QPushButton#small { padding: 3px 10px; border-radius: 6px; font-size: 12px; }

/* Eingaben */
QLineEdit, QPlainTextEdit, QListWidget, QSpinBox, QDoubleSpinBox, QDateEdit, QComboBox {
    background: white; border: 1px solid #dfe2e7; border-radius: 7px; padding: 5px 8px; color: #1f2937;
    selection-background-color: #fbd5c7; selection-color: #1f2937; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QComboBox:focus {
    border: 1px solid #E74011; }
QComboBox { padding-right: 28px; combobox-popup: 0; }
QComboBox:hover { border-color: #c4c9d1; }
QComboBox:on { border-color: #E74011; }
QComboBox QAbstractItemView { background: white; border: 1px solid #e5e7eb; border-radius: 0; padding: 4px; min-width: 250px;
    outline: 0; selection-background-color: #fff1ea; selection-color: #111827; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 0 10px; border-radius: 7px; color: #1f2937; }
QComboBox QAbstractItemView::item:hover { background: #f5f6f8; }
QComboBox QAbstractItemView::item:selected { background: #fff1ea; color: #111827; }
QComboBox#cellCombo { padding: 2px 20px 2px 8px; border-radius: 7px; border: 1px solid #e5e7eb; background: #fafafa; }
QComboBox#cellCombo:hover { background: white; border-color: #c4c9d1; }
QComboBox#cellCombo[warn="true"] { background: #fffbeb; border-color: #fcd34d; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 16px;
    border: none; }

/* Tabellen */
QTableWidget, QTableView { background: white; border: 1px solid #eceef2; border-radius: 12px; gridline-color: #f1f2f4;
    selection-background-color: #fff1ea; selection-color: #1f2937; }
QTableWidget::item { padding: 0 8px; border-bottom: 1px solid #f3f4f6; }
QTableWidget::item:selected { background: #ffe8dc; color: #111827; }
QHeaderView { background: transparent; }
QHeaderView::section { background: white; color: #6b7280; padding: 8px; border: none;
    border-bottom: 1px solid #eceef2; font-weight: 600; font-size: 12px; }
QHeaderView::section:hover { color: #111827; }
QTableCornerButton::section { background: white; border: none; }

QGroupBox { font-weight: 600; border: 1px solid #eceef2; border-radius: 12px; margin-top: 32px; padding: 14px 14px 12px 14px;
    background: white; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 2px; top: 8px; padding: 0 2px; color: #E74011; background: transparent; }
QMenu { background: white; border: 1px solid #e5e7eb; border-radius: 10px; padding: 5px; }
QMenu::item { padding: 7px 22px 7px 12px; border-radius: 7px; color: #1f2937; }
QMenu::item:selected { background: #fff1ea; color: #111827; }
QMenu::separator { height: 1px; background: #eceef2; margin: 4px 8px; }
QMenu::icon { padding-left: 8px; }
QToolButton::menu-indicator { image: none; width: 0; }
QCalendarWidget QWidget#qt_calendar_navigationbar { background: #E74011; }
QCalendarWidget QToolButton { color: white; background: transparent; border: none; font-weight: 600; padding: 4px 8px; }
QCalendarWidget QToolButton:hover { background: rgba(255,255,255,0.18); }
QCalendarWidget QAbstractItemView { selection-background-color: #E74011; selection-color: white; outline: 0; }
QMenu::item:disabled { color: #9ca3af; }
QToolTip { background: #111827; color: white; border: none; padding: 5px 8px; border-radius: 5px; }
QStatusBar { color: #6b7280; background: #f6f7f9; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px 2px 2px 2px; border: none; }
QScrollBar::handle:vertical { background: #d3d7dd; border-radius: 4px; min-height: 32px; margin: 0 0; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:vertical:pressed { background: #aab0b9; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; border: none; }
QScrollBar::handle:horizontal { background: #d3d7dd; border-radius: 4px; min-width: 32px; }
QScrollBar::handle:horizontal:hover, QScrollBar::handle:horizontal:pressed { background: #aab0b9; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar::up-arrow, QScrollBar::down-arrow, QScrollBar::left-arrow, QScrollBar::right-arrow { width: 0; height: 0; }
QSplitter::handle { background: #eceef2; }
QListWidget { outline: 0; padding: 4px; }
QListWidget::item { padding: 5px 8px; border-radius: 6px; }
QListWidget::item:hover { background: #f5f6f8; }
QListWidget::item:selected { background: #fff1ea; color: #111827; }
QCheckBox { spacing: 6px; }
"""

NAV = [("uebersicht", "Übersicht", "#E74011"), ("auftraege", "Aufträge", "#db2777"),
       ("rechnung", "Angebote & Rechnungen", "#E74011"), ("kontakte", "Kontakte", "#E74011"),
       ("buchungen", "Buchungen", "#2563eb"), ("fahrten", "Fahrtenbuch", "#0891b2"),
       ("equipment", "Equipment", "#7c3aed"),
       ("produkte", "Kalkulation & Produkte", "#E74011"),
       ("dokumente", "Dokumente", "#0f766e"), ("wiki", "Steuer-Wiki", "#0f766e"),
       ("anleitungen", "Anleitungen", "#0f766e"),
       ("einstellungen", "Einstellungen", "#6b7280")]
# Gruppen im Menü (nach Arbeitsablauf): Überschrift vor dem jeweiligen Bereich
NAV_GRUPPEN = {"uebersicht": "ARBEIT", "buchungen": "GELD", "produkte": "PREISE", "dokumente": "ABLAGE",
               "einstellungen": ""}


class NavTabs(QWidget):
    """Seitenleiste + Seiten – bietet dieselben Methoden wie ein QTabWidget."""
    currentChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(20, 20))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.stack = QStackedWidget()
        self.stack.setObjectName("content")
        self.stack.setMinimumWidth(780)      # darf neben dem Browser schmal werden (sonst wächst das Fenster)
        self.nav.currentRowChanged.connect(self._changed)
        self.nav.viewport().installEventFilter(self)

        self._normal, self._pad = None, 7
        self.wache = None           # wird vor dem Wechsel gefragt; False = hier bleiben
        self.vorher = None          # voriger Bereich (Einstellungen → „Speichern“ geht dorthin zurück)
        self.rows = []              # Zeile im Menü → Seitenindex (None = Gruppenüberschrift)

    def _changed(self, row):
        i = self.rows[row] if 0 <= row < len(self.rows) else None
        if i is None:
            return
        alt = self.stack.currentIndex()
        if i != alt and self.wache and not self.wache():
            self.nav.blockSignals(True)
            self.nav.setCurrentRow(self.rows.index(alt))
            self.nav.blockSignals(False)
            return
        if i != alt:
            self.vorher = alt
        self.stack.setCurrentIndex(i)
        self.currentChanged.emit(i)

    def eventFilter(self, o, e):
        """Ist das Fenster niedrig, rücken die Einträge zusammen – so bleibt auch „Einstellungen“ ohne Scrollen sichtbar."""
        if e.type() == QEvent.Resize and self.nav.count():
            hoehe = e.size().height()
            if self._normal is None:
                self._normal = sum(self.nav.sizeHintForRow(i) for i in range(self.nav.count())) + 4
            fehlt = self._normal - hoehe
            p = 7 if fehlt <= 0 else max(0, 7 - -(-fehlt // (2 * self.stack.count())))
            if p != self._pad:
                self._pad = p
                self.nav.setStyleSheet("" if p == 7 else f"#nav::item {{ padding: {p}px 10px; margin: {1 if p > 4 else 0}px 6px; }}")
        return False

    def addHeader(self, text):
        it = QListWidgetItem(text)
        it.setFlags(Qt.NoItemFlags)
        f = it.font()
        f.setPointSizeF(max(f.pointSizeF() * 0.78, 7.5))
        f.setBold(True)
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 108)
        it.setFont(f)
        it.setForeground(QColor(T.d("#9ca3af")))
        if not text:
            it.setSizeHint(QSize(10, 10))
        self.nav.addItem(it)
        self.rows.append(None)

    def addTab(self, w, name, key, color):
        it = QListWidgetItem(icon(key, T.c(color)), "  " + name)
        self.nav.addItem(it)
        self.stack.addWidget(w)
        self.rows.append(self.stack.count() - 1)

    def item_for(self, i):
        return self.nav.item(self.rows.index(i)) if i in self.rows else None

    def currentWidget(self):
        return self.stack.currentWidget()

    def setCurrentWidget(self, w):
        self.setCurrentIndex(self.stack.indexOf(w))

    def setCurrentIndex(self, i):
        if i in self.rows:
            self.nav.setCurrentRow(self.rows.index(i))

    def currentIndex(self):
        return self.stack.currentIndex()

    def count(self):
        return self.stack.count()


class MainWindow(QMainWindow):
    def __init__(self, config, db, backup):
        super().__init__()
        self.config, self.db, self.backup = config, db, backup
        self.resize(1400, 860)

        self.tabs = NavTabs()
        from .dnd import NavSpring
        self._nav_spring = NavSpring(self.tabs)
        self.setAcceptDrops(True)          # Kontoauszug ins Fenster ziehen → Import
        # Seitenleiste
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(250)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 16, 10, 12)
        br = QHBoxLayout()
        br.setContentsMargins(6, 0, 0, 0)
        self.brand_icon = QLabel()
        self.brand_icon.setFixedSize(36, 36)
        self.brand = QLabel()
        self.brand.setObjectName("brand")
        br.addWidget(self.brand_icon)
        br.addWidget(self.brand, 1)
        # Logo/Name anklicken → Privatmodus ein/aus
        for w in (self.brand_icon, self.brand):
            w.setCursor(Qt.PointingHandCursor)
            w.setToolTip("Klick: Privatmodus ein/aus\n(zeigt zusätzlich private Einnahmen/Ausgaben – nie in der "
                         "Steuer)")
            w.mousePressEvent = lambda e: e.button() == Qt.LeftButton and self.toggle_private()
        self.save_btn = QToolButton()
        self.save_btn.setObjectName("saveBtn")
        self.save_btn.setIcon(icon("speichern", T.accent(), 20))
        self.save_btn.setIconSize(QSize(20, 20))
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.clicked.connect(self.save_now)
        br.addWidget(self.save_btn)
        sl.addLayout(br)
        from .hotkeys import HotkeyManager
        self.hotkeys = HotkeyManager(self)
        self.hotkeys.apply()
        self.brand_sub = QLabel()
        self.brand_sub.setObjectName("brandSub")
        bs = QHBoxLayout()
        bs.setContentsMargins(0, 0, 6, 0)
        bs.addWidget(self.brand_sub, 1)
        sl.addLayout(bs)
        yl = QHBoxLayout()
        yl.setContentsMargins(6, 0, 6, 8)
        self.year_combo = QComboBox()
        self.year_combo.currentIndexChanged.connect(self.refresh)
        yl.addWidget(self.year_combo, 1)
        b = QPushButton("+")
        b.setToolTip("Jahr hinzufügen")
        b.setFixedWidth(36)
        b.clicked.connect(self.add_year)
        yl.addWidget(b)
        sl.addLayout(yl)
        sl.addWidget(self.tabs.nav, 1)
        row = QVBoxLayout()
        row.setSpacing(6)
        such = QPushButton("  Suchen")
        such.setIcon(icon("suche", "#374151", 16))
        such.setToolTip("Überall suchen: Kunden, Aufträge, Rechnungen, Buchungen (Strg+K)")
        such.clicked.connect(lambda *_: self.global_search())
        zwei = QHBoxLayout()
        zwei.setSpacing(6)
        zwei.addWidget(such, 1)
        mail = QPushButton("  Mail")
        mail.setIcon(icon("mail", "#374151", 16))
        mail.setToolTip("Mail-Seitenleiste ein/aus – dein Webmail (Outlook, GMX …) rechts neben Quittly")
        mail.clicked.connect(self.toggle_mail)
        zwei.addWidget(mail, 1)
        row.addLayout(zwei)
        imp = QPushButton("  Importieren …")
        imp.setIcon(icon("import", "#374151", 16))
        imp.setToolTip("Kontoumsätze, Rechnungs-PDFs, Excel oder sevdesk-Export übernehmen")
        imp.clicked.connect(lambda: self.import_any())
        row.addWidget(imp)
        exp = QPushButton("  Exportieren && Abschluss …")
        exp.setIcon(icon("export", "#374151", 16))
        exp.setToolTip("Einnahmen-Ausgaben-Rechnung, E1a, Belege, Jahresabschluss und Paket für die Steuerberatung")
        exp.clicked.connect(lambda: D.ExportDialog(self).exec())
        row.addWidget(exp)
        sl.addLayout(row)
        ver = QLabel(f"Version {VERSION}")
        ver.setObjectName("brandSub")
        sl.addWidget(ver)

        self.overview = OverviewTab(self)
        from .jobs import JobsTab
        self.jobs = JobsTab(self)
        self.buchungen = BuchungenTab(self)
        self.bank = self.buchungen               # früher eigener Reiter „Bankkonto & Kassa“
        self.docs = DocumentsTab(self)
        from .files_tab import FilesTab
        self.files = FilesTab(self)
        self.equipment = EquipmentTab(self)
        self.trips = TripsTab(self)
        self.products = ProductsTab(self)
        self.contacts = ContactsTab(self)
        from .wiki import WikiTab
        self.wiki = WikiTab(self)
        from .tutorial import TutorialTab
        self.anleitungen = TutorialTab(self)
        self.settings = SettingsTab(self)
        by_key = {"uebersicht": self.overview, "auftraege": self.jobs, "rechnung": self.docs,
                  "kontakte": self.contacts, "produkte": self.products, "buchungen": self.buchungen,
                  "fahrten": self.trips, "equipment": self.equipment, "dokumente": self.files, "wiki": self.wiki,
                  "anleitungen": self.anleitungen,
                  "einstellungen": self.settings}
        pages = [by_key[k] for k, _n, _c in NAV]
        for w, (key, name, color) in zip(pages, NAV):
            w.setContentsMargins(18, 14, 18, 6)
            if key in NAV_GRUPPEN:
                self.tabs.addHeader(NAV_GRUPPEN[key])
            self.tabs.addTab(w, name, self.nav_icon(key), self.nav_color(key))
        self._pages = pages
        self.apply_nav_colors()
        self.tabs.nav.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.nav.customContextMenuRequested.connect(self._nav_menue)
        self.tabs.currentChanged.connect(lambda _: self.refresh())
        self.tabs.wache = self._darf_weg

        central = QWidget()
        hl = QHBoxLayout(central)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        hl.addWidget(side)
        rechts = QVBoxLayout()
        rechts.setContentsMargins(0, 0, 0, 0)
        rechts.setSpacing(0)
        from .kiarbeit import HandyLeser, KiLeiste
        self.ki_leiste = KiLeiste()              # was die KI gerade im Hintergrund tut
        self.ki_dialog = self.import_mini = None
        rechts.addWidget(self.ki_leiste)
        rechts.addWidget(self.tabs.stack, 1)
        hl.addLayout(rechts, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage(f"Daten: {self.db.data_dir}")
        from .timer import StatusTimer
        self.timer_widget = StatusTimer(self)
        self.statusBar().addPermanentWidget(self.timer_widget)

        from .handybelege import Waechter
        self.handy_leser = HandyLeser(self)
        self.handy = Waechter(self)              # neue Belege vom Handy (Einstellungen → Buchhaltung)
        self.handy.geaendert.connect(lambda *_: self.tabs.currentWidget() is self.overview and self.overview.refresh())
        self.apply_branding()
        self.update_save_tip()
        self.fill_years()
        self.tabs.setCurrentIndex(0)
        self.refresh()
        if not (self.db.own_contact()["name"] or "").strip():
            QTimer.singleShot(300, self.first_run)
        QTimer.singleShot(3000, self.auto_backup)   # beim Start: nur wenn heute noch keine Sicherung gemacht wurde
        QTimer.singleShot(1200, self.run_recurring)
        QTimer.singleShot(4000, self.check_updates)

    # -- Branding
    def apply_branding(self):
        from PySide6.QtGui import QPixmap
        name = self.db.setting("app_name", APP_TITLE) or APP_TITLE
        firma = self.db.setting("firmenname")
        from .testkopie import AN
        self.setWindowTitle(("TESTVERSION (Kopie deiner Daten) – " if AN else "") + (f"{name} – {firma}" if firma else name))
        self.brand.setText(T.wordmark() if name == "Quittly" else name)
        self.brand_sub.setText(firma or "Einnahmen · Ausgaben · Rechnungen")
        ic = self.db.resolve(self.db.setting("app_icon"))
        pm = QPixmap(str(ic)) if ic else T.app_pixmap(512)        # Adler in der Farbe des Farbschemas
        qicon = QIcon(pm) if ic else T.app_icon()
        self.setWindowIcon(qicon)
        if sys.platform == "darwin":            # Dock: Apple-Icon-Raster, sonst wirkt das Icon zu groß
            from .imaging import mac_dock_image
            QApplication.instance().setWindowIcon(QIcon(QPixmap.fromImage(mac_dock_image(pm.toImage()))))
        else:
            QApplication.instance().setWindowIcon(qicon)
        dpr = max(self.devicePixelRatioF(), 1.0)
        small = pm.scaled(round(34 * dpr), round(34 * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        small.setDevicePixelRatio(dpr)
        self.brand_icon.setPixmap(small)

    def first_run(self):
        dlg = D.SetupDialog(self.db, self)
        dlg.backup_dir = self.backup.dir
        if not dlg.exec():
            return
        if dlg.restore_zip:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                n = self.backup.restore(dlg.restore_zip)
            except Exception as e:
                QApplication.restoreOverrideCursor()
                QMessageBox.critical(self, "Wiederherstellen fehlgeschlagen", str(e))
                QTimer.singleShot(200, self.first_run)
                return
            QApplication.restoreOverrideCursor()
            QMessageBox.information(self, "Wiederhergestellt",
                                    f"Alles ist wieder da – Datenbank und {n} Datei(en) wurden wiederhergestellt.")
        elif getattr(dlg, "sevdesk_zip", None):
            imp = D.SevdeskImportDialog(self.db, self, dlg.sevdesk_zip)
            if imp.exec():
                self.fill_years(select=getattr(imp, "year", "aktuell"))
                self.refresh()
            if not (self.db.own_contact()["name"] or "").strip():
                QMessageBox.information(self, "Firmendaten",
                                        "Deine Firmendaten (Name, Adresse, IBAN …) sind nicht im sevdesk-Export. "
                                        "Bitte unter Einstellungen → Firma eintragen.")
                self.go("einstellungen")
            return
        self.apply_branding()
        self.fill_years(select="aktuell")
        self.refresh()

    # -- Jahr
    def fill_years(self, select="aktuell"):
        if select == "aktuell":
            select = datetime.now().year
        self.year_combo.blockSignals(True)
        self.year_combo.clear()
        self.year_combo.addItem("Alle Jahre (Gesamt)", None)
        for y in self.db.years():
            self.year_combo.addItem(f"Jahr {y}", y)
        i = 0 if select is None else self.year_combo.findData(select)
        self.year_combo.setCurrentIndex(max(i, 0))
        self.year_combo.blockSignals(False)

    def year(self):
        return self.year_combo.currentData() if hasattr(self, "year_combo") else None

    def add_year(self):
        y, ok = QInputDialog.getInt(self, "Jahr hinzufügen", "Jahr:", datetime.now().year + 1, 2000, 2100)
        if ok:
            self.db.add_year(y)
            self.fill_years(select=y)
            self.refresh()

    # -- Aktualisieren
    def refresh(self, *_):
        w = self.tabs.currentWidget() if hasattr(self, "tabs") else None
        if w is not None and hasattr(w, "refresh"):
            w.refresh()

    def changed(self, refresh=True):
        if refresh:
            self.fill_years(select=self.year())
            self.refresh()

    # -- Export
    # -- Backup
    def run_recurring(self):
        """Fällige wiederkehrende Buchungen/Rechnungen anlegen."""
        try:
            done = self.db.process_recurring()
        except Exception:
            done = []
        if done:
            self.changed()
            QMessageBox.information(self, "Wiederkehrend angelegt", "Fällig und jetzt angelegt:\n• " + "\n• ".join(done[:12])
                                    + ("\n…" if len(done) > 12 else ""))

    def auto_backup(self):
        if not self.backup.is_due():
            return
        self.statusBar().showMessage("Sicherung wird erstellt …")
        QApplication.processEvents()
        try:
            done, msg = self.backup.run()
            if done:
                self.statusBar().showMessage(f"Automatische Sicherung: {msg}", 6000)
                self.update_save_tip()
        except Exception as e:
            self.statusBar().showMessage(f"Sicherung fehlgeschlagen: {e}", 15000)

    def _nav_menue(self, pos):
        r = self.tabs.nav.indexAt(pos).row()
        i = self.tabs.rows[r] if 0 <= r < len(self.tabs.rows) else None
        if i is None:
            return
        from .tutorial import menue
        menue(self, NAV[i][0]).exec(self.tabs.nav.viewport().mapToGlobal(pos))

    def go(self, key, art=None):
        """Zu einem Bereich springen (art = Filter in Buchungen, z. B. 'E', 'A', 'offen', 'ohne_beleg')."""
        if key == "bank":
            key = "buchungen"
        if key == "handy":
            from .handybelege import oeffnen
            oeffnen(self)
            return
        if key == "equipment" and art == "garantie":
            self.equipment.show_old.setCurrentIndex(3)
        if key == "abgleich":                    # Vorschläge gleich zeigen statt nur den Bereich
            if D.AbgleichDialog(self.db, self).exec():
                self.changed()
            return
        if key == "rechnung" and art:
            self.docs.zeige_status(art)
        keys = [k for k, _n, _c in NAV]
        if key in keys:
            already = self.tabs.currentWidget() is self._pages[keys.index(key)]
            if key == "buchungen":
                self.buchungen.show_art(art or "alle", refresh=already)
                if art == "kontakt_fehlt":
                    self.buchungen.search.setText("Kontakt fehlt")
            self.tabs.setCurrentIndex(keys.index(key))

    def balance_check(self, *_):
        """Kontostand mit dem echten Konto abgleichen (Startkapital ausrechnen)."""
        from .kontostand import KontostandDialog
        if KontostandDialog(self.db, self).exec():
            self.changed()

    def check_updates(self):
        try:
            from . import updater
            updater.check_on_start(self)
        except Exception:
            pass

    def toggle_mail(self):
        from . import mailpanel
        mailpanel.toggle(self)

    # ------------------------------------------------------------ Privatmodus
    def toggle_private(self):
        from PySide6.QtCore import QSettings
        st = QSettings("Quittly", "Quittly")
        if not self.db.include_private and st.value("privatmodus/erklaert", "0") != "1":
            QMessageBox.information(
                self, "Privatmodus",
                "Im Privatmodus siehst du zusätzlich deine privaten Einnahmen und Ausgaben (und private Fahrten/"
                "Aufträge). Alle Summen – auch die Kleinunternehmer-Grenze – zeigen dann Privat + Unternehmen.\n\n"
                "Was du im Privatmodus neu einträgst, wird automatisch als privat markiert.\n\n"
                "Private Einträge kommen nie in die Gewinn-/Verlustrechnung, die E1a oder andere Steuer-Exporte. "
                "Rechnungen, Angebote und der Bankimport gehören immer zum Unternehmen.\n\n"
                "Zurück: wieder auf das Logo klicken.")
            st.setValue("privatmodus/erklaert", "1")
        self.db.include_private = not self.db.include_private
        self.apply_private_look()
        self.changed()

    def apply_private_look(self):
        on = self.db.include_private
        side = self.findChild(QFrame, "sidebar")
        if side is not None:
            side.setStyleSheet(f"QFrame#sidebar {{ background: {T.d('#f5f3ff')}; border-right: 3px solid #7c3aed; }}"
                               if on else "")
        firma = self.db.setting("firmenname")
        self.brand_sub.setText(rich("brille", "Privat + Unternehmen", "#7c3aed", 13) if on else
                               (firma or "Einnahmen · Ausgaben · Rechnungen"))
        self.brand_sub.setStyleSheet("color:#7c3aed; font-weight:600" if on else "")
        self.statusBar().showMessage("Privatmodus: private Einträge werden mitgezeigt" if on else
                                     "Unternehmensmodus: nur betriebliche Einträge", 6000)

    # Kontoauszug / Belege irgendwo ins Fenster ziehen (wo kein anderes Ziel ist) → Import
    def dragEnterEvent(self, ev):
        from .dnd import IMPORT_ENDUNGEN, local_files
        if any(f.lower().endswith(IMPORT_ENDUNGEN) for f in local_files(ev)):
            ev.acceptProposedAction()

    def dragMoveEvent(self, ev):
        self.dragEnterEvent(ev)

    def dropEvent(self, ev):
        from .dnd import IMPORT_ENDUNGEN, local_files
        files = [f for f in local_files(ev) if f.lower().endswith(IMPORT_ENDUNGEN)]
        if files:
            ev.acceptProposedAction()
            self.import_any(files)

    def open_item(self, kind, rid, parent=None):
        """Verknüpften Eintrag öffnen (Doppelklick in Listen): contact / job / doc / booking / trip."""
        from . import dialogs as D
        if not rid:
            return
        parent = parent or self
        ok = False
        if kind == "contact":
            ok = D.ContactDialog(self.db, rid, parent=parent).exec()
        elif kind == "job":
            from .jobs import JobDialog
            ok = JobDialog(self, rid, parent).exec()
            ok = True
        elif kind == "doc":
            d = self.db.one("SELECT typ FROM documents WHERE id=?", (rid,))
            if d:
                ok = D.DocumentDialog(self.db, d["typ"], rid, parent).exec()
        elif kind == "booking":
            b = self.db.one("SELECT art FROM bookings WHERE id=?", (rid,))
            if b:
                ok = D.BookingDialog(self.db, b["art"], rid, parent=parent).exec()
        elif kind == "trip":
            ok = D.TripDialog(self.db, rid, parent).exec()
        if ok:
            self.changed()

    def global_search(self):
        D.GlobalSearchDialog(self).exec()

    def import_any(self, files=None):
        from .importfenster import ImportDialog
        if self.import_mini:                     # wartet noch im Hintergrund: dort weitermachen
            self.import_mini.zeig_wieder(files)
            return
        ImportDialog(self, files).exec()

    def ki_geaendert(self):
        """KI ein- oder ausgeschaltet, fertig geladen …"""
        self.handy_leser.pruefen()
        if self.tabs.currentWidget() is self.settings:
            self.settings.ki_stand()

    def nav_color(self, key):
        """Farbe eines Bereichs: eigene Wahl aus der config, sonst Standard (Orange = Akzentfarbe)."""
        own = (self.config.get("nav_farben") or {}).get(key)
        if own:
            return own
        return T.c(next((c for k, _n, c in NAV if k == key), T.BASE))

    def nav_icon(self, key):
        """Symbol eines Bereichs: eigene Wahl aus der config, sonst passend zur Branche, sonst Standard."""
        from .core import BRANCHEN_THEMA
        own = (self.config.get("nav_icons") or {}).get(key)
        if own:
            return own
        return BRANCHEN_THEMA.get(self.db.branche(), {}).get(key) or key

    def apply_nav_colors(self):
        for i, (key, _n, _c) in enumerate(NAV):
            col = self.nav_color(key)
            it = self.tabs.item_for(i)
            if it:
                it.setIcon(icon(self.nav_icon(key), col))
            if i < len(getattr(self, "_pages", [])):
                for bar in self._pages[i].findChildren(QFrame, "headBar"):
                    bar.setStyleSheet(f"background:{col}; border-radius:2px")

    def update_save_tip(self):
        t = self.backup.last_backup_time()
        when = t.replace("T", " ")[:16] if t else "noch keine"
        from .hotkeys import get as hk, native
        self.save_btn.setToolTip(f"Jetzt sichern ({native(hk('sichern'))})\nLetzte Sicherung: {when}\n\n"
                                 "Eingaben speichert Quittly sofort – das hier erstellt die\n"
                                 "Sicherungs-ZIP mit allen Daten und Belegen.")

    def save_now(self):
        self.statusBar().showMessage("Sicherung wird erstellt …")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            done, msg = self.backup.run()
            if not done and self.backup.has_data() and "Keine Änderungen" in msg:
                msg = "Alles gesichert – seit der letzten Sicherung hat sich nichts geändert"
        except Exception as e:
            done, msg = False, f"Sicherung fehlgeschlagen: {e}"
        finally:
            QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(msg, 8000)
        if not msg.startswith("Sicherung fehlgeschlagen"):
            self.save_btn.setIcon(icon("haken", "#16a34a", 20))
            QTimer.singleShot(2500, lambda: self.save_btn.setIcon(icon("speichern", T.accent(), 20)))
        else:
            QMessageBox.warning(self, "Sicherung fehlgeschlagen", msg)
        self.update_save_tip()
        try:
            self.settings.update_backup_status()
        except Exception:
            pass

    def final_backup(self):
        """Sicherung beim Beenden – auch wenn Windows heruntergefahren wird."""
        if getattr(self, "_final_done", False):
            return
        self._final_done = True
        try:
            self.backup.run()
        except Exception:
            pass

    def _darf_weg(self):
        """Bereich verlassen: gibt es dort ungespeicherte Änderungen?"""
        w = self.tabs.currentWidget()
        if w is self.settings:
            return self.settings.darf_weg()
        if w is self.products:
            return self.products.kalk.darf_weg()
        if hasattr(w, "darf_weg"):
            return w.darf_weg()
        return True

    def closeEvent(self, ev):
        if not getattr(self, "_final_done", False):
            seiten = [self.tabs.stack.widget(i) for i in range(self.tabs.count())]
            offen = [self.products.kalk, self.settings] + [s for s in seiten if hasattr(s, "darf_weg") and s is not self.settings]
            if not all(s.darf_weg() for s in offen):
                ev.ignore()
                return
        if not getattr(self, "_final_done", False) and self.import_mini and self.import_mini.zeilen:
            n = len(self.import_mini.zeilen)
            box = QMessageBox(QMessageBox.Question, "Import noch offen", f"Im Hintergrund wartet noch ein Import mit {n} "
                              f"Datei{'en' if n > 1 else ''}. Davon ist noch nichts übernommen.", parent=self)
            weg = box.addButton("Trotzdem beenden", QMessageBox.DestructiveRole)
            box.setDefaultButton(box.addButton("Import öffnen", QMessageBox.RejectRole))
            box.exec()
            if box.clickedButton() is not weg:
                ev.ignore()
                QTimer.singleShot(0, self.import_any)
                return
        if not getattr(self, "_final_done", False):
            from .timer import schliessen_nachfrage
            if not schliessen_nachfrage(self.db, self):
                ev.ignore()
                return
        self.handy_leser.schluss()
        if self.import_mini:
            self.import_mini.done(0)
        if self.ki_dialog:
            self.ki_dialog.stop_ = True              # das Geladene bleibt für den nächsten Versuch
        self.statusBar().showMessage("Sicherung wird erstellt …")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        self.final_backup()
        QApplication.restoreOverrideCursor()
        # alle Uhren anhalten, bevor die Datenbank zugeht (sonst „closed database“ beim Beenden)
        for w in [self] + QApplication.topLevelWidgets():
            for t in w.findChildren(QTimer):
                t.stop()
        self.db.closing = True
        self.db.close()
        ev.accept()


def _excepthook(t, v, tb):
    text = "".join(traceback.format_exception(t, v, tb))
    try:
        log = Config().dir / "fehler.log"
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"\n--- {datetime.now()}\n{text}")
    except Exception:
        pass
    try:
        where = str(Config().dir)
    except Exception:
        where = "Quittly-Einstellungsordner"
    QMessageBox.critical(None, "Fehler", f"Es ist ein Fehler aufgetreten:\n\n{v}\n\n"
                         f"Details stehen in fehler.log (Ordner {where}).")


def light_palette():
    """Festes helles Farbschema – unabhängig vom Windows-Dunkelmodus."""
    p = QPalette()
    dark, white = QColor("#1f2937"), QColor("#ffffff")
    for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        p.setColor(group, QPalette.Window, QColor("#f6f7f9"))
        p.setColor(group, QPalette.Base, white)
        p.setColor(group, QPalette.AlternateBase, QColor("#fafafa"))
        p.setColor(group, QPalette.Button, white)
        p.setColor(group, QPalette.ToolTipBase, QColor("#111827"))
        p.setColor(group, QPalette.Highlight, QColor("#ffe8dc"))
        p.setColor(group, QPalette.HighlightedText, dark)
        p.setColor(group, QPalette.Link, QColor("#E74011"))
        p.setColor(group, QPalette.PlaceholderText, QColor("#9ca3af"))
        txt = QColor("#a3a8b1") if group == QPalette.Disabled else dark
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            p.setColor(group, role, txt)
        p.setColor(group, QPalette.ToolTipText, white)
        p.setColor(group, QPalette.BrightText, white)
    return p


def dark_palette():
    """Dunkles Farbschema (Darkmode)."""
    p = QPalette()
    txt, base = QColor("#e5e7eb"), QColor("#1e2128")
    for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        p.setColor(group, QPalette.Window, QColor("#15171c"))
        p.setColor(group, QPalette.Base, base)
        p.setColor(group, QPalette.AlternateBase, QColor("#23262e"))
        p.setColor(group, QPalette.Button, base)
        p.setColor(group, QPalette.ToolTipBase, QColor("#2a2e37"))
        p.setColor(group, QPalette.Highlight, QColor(T.mix(T.accent(), 0.30, "#1e2128")))
        p.setColor(group, QPalette.HighlightedText, QColor("#ffffff"))
        p.setColor(group, QPalette.Link, QColor(T.accent()))
        p.setColor(group, QPalette.PlaceholderText, QColor("#8b93a1"))
        c = QColor("#6b7280") if group == QPalette.Disabled else txt
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            p.setColor(group, role, c)
        p.setColor(group, QPalette.ToolTipText, QColor("#ffffff"))
        p.setColor(group, QPalette.BrightText, QColor("#ffffff"))
    return p


def checkbox_palette(app):
    """Rahmen leerer Kästchen im dunklen Design sichtbar machen (Qt leitet ihn aus der Fensterfarbe ab)."""
    if T.dark():
        p = dark_palette()
        for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
            p.setColor(group, QPalette.Window, QColor("#a8b0bd"))
        for cls in ("QCheckBox", "QRadioButton"):
            app.setPalette(p, cls)


def wants_dark(app, mode):
    """mode: 'hell' | 'dunkel' | 'system'."""
    if mode == "dunkel":
        return True
    if mode == "system":
        try:
            return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except Exception:
            return False
    return False


def combo_arrow_qss():
    """Moderner Pfeil für alle Dropdowns. Wird als SVG in den Einstellungsordner geschrieben,
    damit er auch in der fertigen EXE sicher gefunden wird."""
    from .icons import svg_text
    try:
        d = Config().dir / "ui"
        d.mkdir(parents=True, exist_ok=True)
        f = d / "chevron.svg"
        f.write_text(svg_text("chevron", "#a0a8b6" if T.dark() else "#6b7280", 2.2), encoding="utf-8")
        u = f.as_posix()
    except Exception:
        return ""          # ohne Datei bleibt der Standard-Pfeil sichtbar
    return (f"""
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 26px; border: none; }}
QComboBox#cellCombo::drop-down {{ width: 20px; }}
QDateEdit {{ padding-right: 28px; }}
QDateEdit::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 26px; border: none; }}
QDateEdit::down-arrow {{ image: url("{u}"); width: 12px; height: 12px; }}
QComboBox::down-arrow {{ image: url("{u}"); width: 12px; height: 12px; }}
QComboBox::down-arrow:on {{ top: 1px; }}
""")


def tidy_forms(w):
    """Einheitliche Abstände in allen Fenstern: Luft zwischen den Zeilen, zwischen Feldern und Knöpfen und zwischen Beschriftung und
    Feld. Feste Werte, weil die Vorgabe von Qt unter Windows fast keinen Abstand lässt."""
    from PySide6.QtWidgets import (QAbstractSpinBox, QCheckBox, QDialogButtonBox, QFormLayout, QGridLayout, QMessageBox, QHBoxLayout,
                                   QLabel, QLineEdit, QPlainTextEdit, QPushButton)
    # Hinweisfenster nie anfassen: Das Durchgehen ihrer Knopfzeile macht die Python-Verweise auf eigene Knöpfe
    # ungültig – danach wurde z. B. „trotzdem löschen“ nicht mehr erkannt.
    if isinstance(w, QMessageBox):
        return
    inputs = (QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit)
    for fl in w.findChildren(QFormLayout):
        if fl.property("_tidy"):
            continue
        fl.setProperty("_tidy", True)
        if fl.horizontalSpacing() < 16:
            fl.setHorizontalSpacing(16)
        if fl.verticalSpacing() < 10:
            fl.setVerticalSpacing(10)
        for r in range(fl.rowCount()):                  # Beschriftung auf Höhe der Feldmitte
            li, fi = fl.itemAt(r, QFormLayout.LabelRole), fl.itemAt(r, QFormLayout.FieldRole)
            lab = li.widget() if li else None
            if isinstance(lab, QLabel) and fi and not lab.wordWrap():
                h = fi.sizeHint().height()
                if lab.sizeHint().height() < h <= 44:
                    lab.setMinimumHeight(h)
                    lab.setAlignment((lab.alignment() & Qt.AlignHorizontal_Mask) | Qt.AlignVCenter)
    for gl in w.findChildren(QGridLayout):
        if gl.property("_tidy"):
            continue
        gl.setProperty("_tidy", True)
        teile = [gl.itemAt(i) for i in range(gl.count())]
        if any(isinstance(t.widget(), inputs) or isinstance(t.layout(), QFormLayout) for t in teile):
            gl.setVerticalSpacing(max(gl.verticalSpacing(), 10))
            gl.setHorizontalSpacing(max(gl.horizontalSpacing(), 28 if any(isinstance(t.layout(), QFormLayout) for t in teile) else 12))
    for hl in w.findChildren(QHBoxLayout):
        if hl.property("_tidy") or isinstance(hl.parentWidget(), QDialogButtonBox):
            continue
        hl.setProperty("_tidy", True)
        items = [hl.itemAt(i) for i in range(hl.count())]
        ws = [t.widget() for t in items if t.widget() is not None]
        if hl.spacing() < 8 and (any(isinstance(x, inputs) for x in ws) or sum(isinstance(x, QPushButton) for x in ws) > 1):
            hl.setSpacing(8)
        for i in range(len(items) - 2, -1, -1):
            lab = items[i].widget()
            if not isinstance(lab, (QLabel, QCheckBox)) or not isinstance(items[i + 1].widget(), inputs):
                continue
            hl.insertSpacing(i + 1, 6)
            if i > 0 and (items[i - 1].widget() is not None or items[i - 1].layout() is not None):
                hl.insertSpacing(i, 8)


class _ComboPolish(QObject):
    """Gibt allen Dropdown-Listen einen Delegate, damit Abstände/Hover aus dem Stylesheet greifen."""
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.ContextMenu and isinstance(obj, QWidget) and obj.objectName() == "qt_scrollarea_viewport":
            from .rechtsklick import standard
            return standard(obj, ev)
        if ev.type() == QEvent.Show and isinstance(obj, (QDialog, QMainWindow)):
            try:
                tidy_forms(obj)
                if isinstance(obj, QDialog):
                    D.Rollflaeche.anpassen(obj)
                    from .hotkeys import install_dialog_save
                    install_dialog_save(obj)
            except Exception:
                pass
        if ev.type() == QEvent.Polish and isinstance(obj, (QComboBox, QMenu)) and not obj.property("_polished"):
            if isinstance(obj, QComboBox):
                obj.setProperty("_polished", True)
                obj.setItemDelegate(QStyledItemDelegate(obj))
            elif isinstance(obj, QMenu):
                # runde Ecken für Menüs (Dropdown-Listen bleiben bewusst undurchsichtig – unter Windows
                # würde sonst der Hintergrund der Liste verschwinden)
                obj.setProperty("_polished", True)
                obj.setWindowFlags(obj.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
                obj.setAttribute(Qt.WA_TranslucentBackground)
        return False


def run():
    # Karte (Qt WebEngine) wird erst beim ersten Kartenklick geladen – spart 1–2 s beim Start.
    # Dafür muss diese Einstellung vor QApplication gesetzt sein.
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setApplicationName("Quittly")
    QLocale.setDefault(QLocale(QLocale.German, QLocale.Austria))
    from PySide6.QtCore import QTranslator
    deutsch = QTranslator(app)                   # Ja/Nein/Speichern/Abbrechen und Strg/Entf statt Yes/No/Ctrl/Del
    if deutsch.load(str(ASSETS / "qtbase_de.qm")):
        app.installTranslator(deutsch)
    config = Config()
    T.set_accent(config.get("akzent"))
    from . import hilfe
    hilfe.AN = bool(config.get("hilfe_i", True))
    T.set_dark(wants_dark(app, config.get("darstellung") or "hell"))
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark if T.dark() else Qt.ColorScheme.Light)  # Qt >= 6.8
    except Exception:
        pass
    app.setStyle("Fusion")
    app.setPalette(dark_palette() if T.dark() else light_palette())
    checkbox_palette(app)
    load_fonts()
    app.setStyleSheet(T.css(STYLE) + combo_arrow_qss())
    app.installEventFilter(_ComboPolish(app))
    from . import tablekit
    tablekit.install(app)          # Rechtsklick auf Spaltenüberschriften: Standard-Sortierung usw.
    sys.excepthook = _excepthook
    from . import testkopie
    if testkopie.AN:
        testkopie.vorbereiten(config)
    db = Database(config.get("data_dir"))
    backup = BackupManager(db, config.get("backup_dir"))
    win = MainWindow(config, db, backup)
    app.commitDataRequest.connect(lambda _m: win.final_backup())   # Windows wird heruntergefahren
    win.show()
    return app.exec()
