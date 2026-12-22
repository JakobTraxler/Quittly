"""Eigenes Datumsfeld (ersetzt QDateEdit überall).

Frei tippen: 3.5. · 03.05.2025 · 3.5.25 · 030525 · 03052025 · 2025-05-03 · 3/5
Kürzel: h = heute, g = gestern, m = morgen; Pfeil ↑/↓ = ±1 Tag, Bild ↑/↓ = ±1 Monat, +/− = ±1 Tag
Der Knopf öffnet den Kalender – ein Klick auf einen Tag übernimmt ihn sofort. Ungültiges wird rot markiert statt verworfen.
API wie QDateEdit: date(), setDate(), dateChanged, setEnabled(), setReadOnly(), setDisplayFormat()/setCalendarPopup()
(ohne Wirkung), setMinimumDate()/setMaximumDate()."""
import re

from PySide6.QtCore import QDate, QPoint, Qt, Signal
from PySide6.QtWidgets import (QCalendarWidget, QFrame, QHBoxLayout, QLineEdit, QToolButton, QVBoxLayout, QWidget,
                               QPushButton)

from .icons import icon

FMT = "dd.MM.yyyy"


def parse(text, ref=None):
    """Text → QDate (ungültig = QDate())."""
    t = (text or "").strip().lower()
    today = QDate.currentDate()
    ref = ref if ref is not None and ref.isValid() else today
    if not t:
        return QDate()
    if t in ("h", "heute", "t", "today"):
        return today
    if t in ("g", "gestern"):
        return today.addDays(-1)
    if t in ("m", "morgen"):
        return today.addDays(1)
    m = re.fullmatch(r"([+-])\s*(\d{1,4})", t)
    if m:
        n = int(m.group(2))
        return ref.addDays(n if m.group(1) == "+" else -n)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return QDate(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if re.fullmatch(r"\d{6}|\d{8}", t):
        d, mo, y = int(t[:2]), int(t[2:4]), int(t[4:])
    elif re.fullmatch(r"\d{3,4}", t):                   # 0305 → 3.5. aktuelles Jahr
        t = t.zfill(4)
        d, mo, y = int(t[:2]), int(t[2:]), today.year()
    else:
        parts = [p for p in re.split(r"[.\-/, ]+", t) if p]
        if not parts or not all(p.isdigit() for p in parts) or len(parts) > 3:
            return QDate()
        if len(parts) == 1:                              # nur Tag → aktueller Monat
            d, mo, y = int(parts[0]), ref.month(), ref.year()
        else:
            d, mo = int(parts[0]), int(parts[1])
            y = int(parts[2]) if len(parts) == 3 else today.year()
    if y < 100:
        y += 2000
    q = QDate(y, mo, d)
    return q if q.isValid() else QDate()


class _CalPopup(QFrame):
    def __init__(self, field):
        super().__init__(field, Qt.Popup)
        self.field = field
        self.setFrameShape(QFrame.StyledPanel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.cal = QCalendarWidget()
        self.cal.setGridVisible(False)
        self.cal.setFirstDayOfWeek(Qt.Monday)
        self.cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.cal.clicked.connect(self.pick)
        self.cal.activated.connect(self.pick)
        lay.addWidget(self.cal)
        row = QHBoxLayout()
        for text, fn in (("Heute", lambda: self.pick(QDate.currentDate())),
                         ("Gestern", lambda: self.pick(QDate.currentDate().addDays(-1)))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)

    def pick(self, d):
        self.hide()
        self.field.setDate(d)
        self.field.edit.setFocus()


class DateField(QWidget):
    dateChanged = Signal(QDate)

    def __init__(self, date=None, parent=None):
        super().__init__(parent)
        self._date = date if isinstance(date, QDate) and date.isValid() else QDate.currentDate()
        self._min, self._max = QDate(1900, 1, 1), QDate(2200, 12, 31)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("TT.MM.JJJJ")
        self.edit.setToolTip("Tippen z. B. 3.5. oder 030525 · h = heute, g = gestern · ↑/↓ = ±1 Tag, "
                             "Bild ↑/↓ = ±1 Monat")
        self.edit.setMinimumWidth(96)
        self.edit.setMaximumWidth(130)
        self.edit.editingFinished.connect(self.commit)
        self.edit.textEdited.connect(self._live)
        self.edit.installEventFilter(self)
        h.addWidget(self.edit)
        self.btn = QToolButton()
        self.btn.setIcon(icon("kalender", "#6b7280", 16))
        self.btn.setToolTip("Kalender")
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.clicked.connect(self.open_calendar)
        h.addWidget(self.btn)
        h.addStretch()
        self._popup = None
        self._show()

    # ------------------------------------------------------------ QDateEdit-API
    def date(self):
        d = parse(self.edit.text(), self._date)
        return d if d.isValid() else self._date

    def setDate(self, d):
        if not isinstance(d, QDate) or not d.isValid():
            return
        d = max(self._min, min(self._max, d))
        changed = d != self._date
        self._date = d
        self._show()
        if changed:
            self.dateChanged.emit(d)

    def setReadOnly(self, ro):
        self.edit.setReadOnly(ro)
        self.btn.setEnabled(not ro)

    def setMinimumDate(self, d):
        self._min = d

    def setMaximumDate(self, d):
        self._max = d

    def setDisplayFormat(self, *_):
        pass

    def setCalendarPopup(self, *_):
        pass

    def setFocus(self, *a):
        self.edit.setFocus(*a)

    # ------------------------------------------------------------ intern
    def _show(self):
        self.edit.setText(self._date.toString(FMT))
        self._mark(True)

    def _mark(self, ok):
        self.edit.setStyleSheet("" if ok else "border:1px solid #dc2626; background:#fef2f2; color:#991b1b")
        self.edit.setToolTip(self.edit.toolTip() if ok else "Unbekanntes Datum – z. B. 3.5.2025 oder 030525")

    def _live(self, text):
        self._mark(not text.strip() or parse(text, self._date).isValid() or len(text.strip()) < 3
                   or text.strip().endswith("."))

    def commit(self):
        d = parse(self.edit.text(), self._date)
        if d.isValid():
            self.setDate(d)
            self._show()
        else:
            self._mark(False)

    def step(self, days=0, months=0):
        base = self.date()
        self.setDate(base.addMonths(months).addDays(days) if months else base.addDays(days))
        self.edit.selectAll()

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.edit and ev.type() == QEvent.KeyPress and not self.edit.isReadOnly():
            k = ev.key()
            if k == Qt.Key_Up:
                self.step(1)
                return True
            if k == Qt.Key_Down:
                self.step(-1)
                return True
            if k == Qt.Key_PageUp:
                self.step(months=1)
                return True
            if k == Qt.Key_PageDown:
                self.step(months=-1)
                return True
            if ev.text() in ("+", "-") and (self.edit.hasSelectedText() or not self.edit.text().strip()
                                            or parse(self.edit.text()).isValid() and self.edit.cursorPosition()
                                            == len(self.edit.text())):
                self.step(1 if ev.text() == "+" else -1)
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self.commit()
                return False
            if k == Qt.Key_F4 or (k == Qt.Key_Down and ev.modifiers() & Qt.AltModifier):
                self.open_calendar()
                return True
        if obj is self.edit and ev.type() == QEvent.FocusIn:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self.edit.selectAll)
        return super().eventFilter(obj, ev)

    def open_calendar(self):
        if self._popup is None:
            self._popup = _CalPopup(self)
        self._popup.cal.setSelectedDate(self.date())
        self._popup.adjustSize()
        p = self.mapToGlobal(QPoint(0, self.height()))
        self._popup.move(p)
        self._popup.show()
        self._popup.cal.setFocus()
