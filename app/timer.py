"""Zeiterfassung pro Auftrag: Start / Pause / Stopp, läuft weiter wenn das Fenster zu ist (Anzeige unten in der
Statusleiste), Zeiten nachträglich bearbeitbar, Stunden auf die Rechnung oder in die Kalkulation."""
import json
from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QToolButton,
                               QVBoxLayout, QWidget, QAbstractItemView, QHeaderView)

from .core import eur, iso_to_de
from .icons import icon, push

TAETIGKEITEN = ["Shooting", "Bildbearbeitung", "Vorbereitung", "Besprechung", "Fahrt", "Aufbau / Abbau",
                "Videoschnitt", "Sonstiges"]


def _now():
    return datetime.now().replace(microsecond=0)


def fmt(sek, short=False):
    sek = int(max(sek, 0))
    h, r = divmod(sek, 3600)
    m, s = divmod(r, 60)
    if short:
        return f"{h}:{m:02d} h"
    return f"{h}:{m:02d}:{s:02d}"


def hours_txt(sek):
    return f"{sek / 3600:.2f}".replace(".", ",").rstrip("0").rstrip(",") + " h"


# ---------------------------------------------------------------- Zustand (in der Datenbank – bleibt beim Schließen)
def state(db):
    try:
        return json.loads(db.setting("timer_laufend") or "{}") or {}
    except ValueError:
        return {}


def _set_state(db, st):
    db.set_setting("timer_laufend", json.dumps(st) if st else "")


def running(db):
    st = state(db)
    return st if st.get("start") else None


def paused(db):
    st = state(db)
    return st if st.get("job_id") and not st.get("start") else None


def elapsed(db):
    """Sekunden des laufenden Blocks."""
    st = running(db)
    if not st:
        return 0
    return int((_now() - datetime.fromisoformat(st["start"])).total_seconds())


def session(db):
    """Sekunden der aktuellen Sitzung (alle Abschnitte seit Start, Pausen nicht mitgezählt)."""
    st = state(db)
    return int(st.get("sitzung") or 0) + elapsed(db)


def start(db, jid, taetigkeit="", sitzung=0):
    st = running(db)
    if st and st["job_id"] != jid:
        stop(db)
    elif st:
        return
    _set_state(db, {"job_id": jid, "start": _now().isoformat(), "taetigkeit": taetigkeit or "",
                    "sitzung": int(sitzung or 0)})


def _save_block(db, st):
    s = datetime.fromisoformat(st["start"])
    e = _now()
    sek = int((e - s).total_seconds())
    if sek >= 5:
        db.run("INSERT INTO time_entries(job_id, start, ende, sekunden, taetigkeit) VALUES(?,?,?,?,?)",
               (st["job_id"], s.isoformat(), e.isoformat(), sek, st.get("taetigkeit") or ""))
    return sek


def pause(db):
    st = running(db)
    if not st:
        return
    sek = _save_block(db, st)
    _set_state(db, {"job_id": st["job_id"], "taetigkeit": st.get("taetigkeit") or "",
                    "sitzung": int(st.get("sitzung") or 0) + max(sek, 0)})


def resume(db):
    st = paused(db)
    if st:
        start(db, st["job_id"], st.get("taetigkeit"), st.get("sitzung"))


def stop(db):
    st = running(db)
    if st:
        _save_block(db, st)
    _set_state(db, {})


def set_activity(db, text):
    st = state(db)
    if st:
        st["taetigkeit"] = text
        _set_state(db, st)


def entries(db, jid):
    return db.q("SELECT * FROM time_entries WHERE job_id=? ORDER BY start DESC, id DESC", (jid,))


def total(db, jid, only_open=False):
    r = db.one("SELECT COALESCE(SUM(sekunden),0) s FROM time_entries WHERE job_id=?" +
               (" AND COALESCE(verrechnet,0)=0" if only_open else ""), (jid,))["s"] or 0
    st = running(db)
    if st and st["job_id"] == jid:
        r += elapsed(db)
    return r


def per_activity(db, jid, only_open=True):
    out = {}
    for e in entries(db, jid):
        if only_open and e["verrechnet"]:
            continue
        out[e["taetigkeit"] or "Arbeitszeit"] = out.get(e["taetigkeit"] or "Arbeitszeit", 0) + e["sekunden"]
    return out


def invoice_items(db, jid, satz):
    """Rechnungspositionen aus noch nicht verrechneten Zeiten (pro Tätigkeit)."""
    from .kalkulation import grund_positionen, taetigkeit_info
    items = []
    for t, sek in per_activity(db, jid).items():
        h = round(sek / 3600, 2)
        x = taetigkeit_info(db, t)
        if h > 0 and x.get("grund") and satz is None:
            items += grund_positionen(t, "Arbeitszeit lt. Zeiterfassung", h, "Std", x.get("satz"), x["grund"], x.get("inkl"))
        elif h > 0:
            items.append(dict(beschreibung=t, details="Arbeitszeit lt. Zeiterfassung", menge=h, einheit="Std",
                              preis=satz if satz is not None else rate_for(db, t) or 60.0))
    return items


LANG = 10 * 3600


def stopp_nachfrage(db, parent):
    """Vor dem Stoppen eines sehr langen Timers: Wann war wirklich Schluss? False = weiterlaufen lassen."""
    st = running(db)
    if not st or elapsed(db) <= LANG:
        return True
    j = db.job(st["job_id"])
    dlg = StoppDialog(datetime.fromisoformat(st["start"]), j["titel"] if j else "", parent)
    if not dlg.exec():
        return False
    ende = dlg.ende()
    s = datetime.fromisoformat(st["start"])
    sek = int((ende - s).total_seconds())
    if sek >= 5:
        db.run("INSERT INTO time_entries(job_id, start, ende, sekunden, taetigkeit) VALUES(?,?,?,?,?)",
               (st["job_id"], s.isoformat(), ende.isoformat(), sek, st.get("taetigkeit") or ""))
    _set_state(db, {})
    return True


def schliessen_nachfrage(db, parent):
    """Quittly wird beendet, der Timer läuft: weiterlaufen lassen oder stoppen? False = nicht beenden."""
    st = running(db)
    if not st:
        return True
    j = db.job(st["job_id"])
    box = QMessageBox(QMessageBox.Question, "Timer läuft noch", f"Der Timer für „{j['titel'] if j else 'einen Auftrag'}“ läuft seit "
                      f"{fmt(elapsed(db), short=True)}.", parent=parent)
    box.setInformativeText("Weiterlaufen lassen heißt: Die Zeit zählt auch, wenn Quittly zu und der PC aus ist.")
    b_st = box.addButton("Stoppen", QMessageBox.AcceptRole)
    b_w = box.addButton("Weiterlaufen lassen", QMessageBox.ActionRole)
    box.addButton("Abbrechen", QMessageBox.RejectRole)
    box.setDefaultButton(b_st)
    box.exec()
    if box.clickedButton() is b_w:
        return True
    if box.clickedButton() is not b_st or not stopp_nachfrage(db, parent):
        return False
    stop(db)
    return True


class StoppDialog(QDialog):
    def __init__(self, start_, titel, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QDateTime
        self.start = start_
        self.setWindowTitle("Wann hast du aufgehört?")
        self.resize(440, 200)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        l = QLabel(f"Der Timer für „{titel or 'den Auftrag'}“ läuft schon seit {fmt((_now() - start_).total_seconds(), True)} "
                   f"(Beginn {start_:%d.%m.%Y %H:%M}). Hast du ihn vergessen? Dann trag ein, wann du wirklich fertig warst.")
        l.setWordWrap(True)
        lay.addWidget(l)
        self.e = QDateTimeEdit(QDateTime(_now()))
        self.e.setCalendarPopup(True)
        self.e.setDisplayFormat("dd.MM.yyyy HH:mm")
        self.e.setMinimumDateTime(QDateTime(start_))
        self.e.setMaximumDateTime(QDateTime(_now()))
        lay.addWidget(self.e)
        self.d = QLabel()
        lay.addWidget(self.d)
        self.e.dateTimeChanged.connect(self._zeigen)
        self._zeigen()
        lay.addStretch()
        from .dialogs import dialog_footer
        lay.addWidget(dialog_footer([], "Stoppen und speichern", self.accept, "Weiterlaufen lassen", self.reject))

    def ende(self):
        return self.e.dateTime().toPython().replace(microsecond=0)

    def _zeigen(self, *_):
        self.d.setText(f"Das sind <b>{hours_txt(max((self.ende() - self.start).total_seconds(), 0))}</b>.")


# ---------------------------------------------------------------- Statusleiste
class StatusTimer(QWidget):
    """Uhr-Icon · Hochzeit Huber 1:23:45 · Pause · Stopp – unten rechts im Hauptfenster, solange ein Timer läuft oder pausiert ist."""

    def __init__(self, main):
        super().__init__()
        self.main = main
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 8, 0)
        h.setSpacing(4)
        self.lbl = QPushButton()
        self.lbl.setObjectName("timerChip")
        self.lbl.setCursor(Qt.PointingHandCursor)
        self.lbl.setIcon(icon("uhr", "#6b7280", 16))
        self.lbl.setToolTip("Auftrag öffnen")
        self.lbl.clicked.connect(self.open_job)
        self.pp = QToolButton()
        self.pp.clicked.connect(self.toggle)
        self.st = QToolButton()
        self.st.setIcon(icon("stopp", "#dc2626", 16))
        self.st.setToolTip("Stoppen und speichern")
        self.st.clicked.connect(self.stop)
        for w in (self.lbl, self.pp, self.st):
            h.addWidget(w)
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self.update_view)
        self.tick.start()
        self.update_view()

    def update_view(self):
        if getattr(self.main.db, "closing", False):
            self.tick.stop()
            return
        try:
            self._update_view()
        except Exception:  # noqa: BLE001 – z. B. Datenbank gerade geschlossen
            self.tick.stop()

    def _update_view(self):
        db = self.main.db
        st = state(db)
        if not st.get("job_id"):
            self.setVisible(False)
            return
        j = db.job(st["job_id"])
        if not j:
            _set_state(db, {})
            self.setVisible(False)
            return
        self.setVisible(True)
        run = bool(st.get("start"))
        t = total(db, st["job_id"])
        act = f" · {st['taetigkeit']}" if st.get("taetigkeit") else ""
        self.lbl.setText(f"{(j['titel'] or 'Auftrag')[:28]}{act}  {fmt(session(db))}" + ("" if run else "  (Pause)"))
        self.lbl.setToolTip(f"Diese Sitzung – im Auftrag insgesamt {fmt(t)}")
        self.pp.setIcon(icon("pause" if run else "start", "#374151", 16))
        self.pp.setToolTip("Pause" if run else "Weiter")

    def toggle(self):
        db = self.main.db
        if running(db):
            if not stopp_nachfrage(db, self.main):
                return
            pause(db)
        else:
            resume(db)
        self.update_view()

    def stop(self):
        if not stopp_nachfrage(self.main.db, self.main):
            return
        stop(self.main.db)
        self.update_view()

    def open_job(self):
        st = state(self.main.db)
        if st.get("job_id"):
            self.main.open_item("job", st["job_id"])


# ---------------------------------------------------------------- Reiter im Auftrag
def activities(db):
    try:
        from .kalkulation import rates
        r = list(rates(db))
        return r or TAETIGKEITEN
    except Exception:  # noqa: BLE001
        return TAETIGKEITEN


def rate_for(db, taetigkeit):
    """Stundensatz einer Tätigkeit (Grunddaten); ohne/unbekannte Tätigkeit: Standard-Satz."""
    from .kalkulation import rates, stundensatz
    return rates(db).get(taetigkeit or "", stundensatz(db))


def value(db, jid, only_open=False):
    """Wert der erfassten Arbeit in € (Stunden × Satz der Tätigkeit)."""
    from .kalkulation import lbetrag, taetigkeit_info
    std = {}
    for e in entries(db, jid):
        if not (only_open and e["verrechnet"]):
            std[e["taetigkeit"] or ""] = std.get(e["taetigkeit"] or "", 0.0) + e["sekunden"] / 3600
    st = running(db)
    if st and st["job_id"] == jid:
        std[st.get("taetigkeit") or ""] = std.get(st.get("taetigkeit") or "", 0.0) + elapsed(db) / 3600
    return round(sum(lbetrag(dict(taetigkeit_info(db, t), stunden=h, satz=rate_for(db, t))) for t, h in std.items()), 2)


class EntryDialog(QDialog):
    def __init__(self, db, jid, eid=None, parent=None):
        super().__init__(parent)
        self.db, self.jid, self.eid = db, jid, eid
        e = db.one("SELECT * FROM time_entries WHERE id=?", (eid,)) if eid else None
        self.setWindowTitle("Zeit bearbeiten" if e else "Zeit nachtragen")
        f = QFormLayout(self)
        now = _now()
        s = datetime.fromisoformat(e["start"]) if e else now - timedelta(hours=1)
        en = datetime.fromisoformat(e["ende"]) if e and e["ende"] else (s + timedelta(seconds=e["sekunden"]) if e
                                                                        else now)
        from PySide6.QtCore import QDateTime
        self.s = QDateTimeEdit(QDateTime(s))
        self.e = QDateTimeEdit(QDateTime(en))
        for w in (self.s, self.e):
            w.setCalendarPopup(True)
            w.setDisplayFormat("dd.MM.yyyy HH:mm")
        self.act = QComboBox()
        self.act.setEditable(True)
        self.act.addItems(activities(db))
        self.act.setCurrentText(e["taetigkeit"] if e else "")
        self.notiz = QLineEdit(e["notiz"] if e else "")
        f.addRow("Beginn", self.s)
        f.addRow("Ende", self.e)
        f.addRow("Tätigkeit", self.act)
        f.addRow("Notiz", self.notiz)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def save(self):
        s = self.s.dateTime().toPython().replace(microsecond=0)
        e = self.e.dateTime().toPython().replace(microsecond=0)
        sek = int((e - s).total_seconds())
        if sek <= 0:
            QMessageBox.warning(self, "Zeit", "Das Ende muss nach dem Beginn liegen.")
            return
        vals = (s.isoformat(), e.isoformat(), sek, self.act.currentText().strip(), self.notiz.text().strip())
        if self.eid:
            self.db.run("UPDATE time_entries SET start=?, ende=?, sekunden=?, taetigkeit=?, notiz=? WHERE id=?",
                        vals + (self.eid,))
        else:
            self.db.run("INSERT INTO time_entries(start, ende, sekunden, taetigkeit, notiz, job_id) VALUES(?,?,?,?,?,?)",
                        vals + (self.jid,))
        self.accept()


class JobTimerTab(QWidget):
    def __init__(self, dlg):
        super().__init__()
        self.dlg = dlg
        self.db = dlg.db
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.big = QLabel("0:00:00")
        self.big.setStyleSheet("font-size:30px; font-weight:700; font-family:Consolas, Menlo, monospace")
        top.addWidget(self.big)
        top.addSpacing(16)
        self.act = QComboBox()
        self.act.setEditable(True)
        self.act.addItems(activities(self.db))
        self.act.setCurrentText("")
        self.act.lineEdit().setPlaceholderText("Tätigkeit (optional)")
        self.act.setToolTip("Optional – mit Tätigkeit wird die Zeit mit dem passenden Stundensatz bewertet "
                            "(Kalkulation & Produkte → Grunddaten)")
        self.act.setMinimumWidth(190)
        self.act.currentTextChanged.connect(self._act_changed)
        top.addWidget(self.act)
        self.b_start = push("start", "Start", "#ffffff")
        self.b_start.setObjectName("primary")
        self.b_pause = push("pause", "Pause")
        self.b_stop = push("stopp", "Stopp", "#dc2626")
        self.b_start.clicked.connect(self.on_start)
        self.b_pause.clicked.connect(self.on_pause)
        self.b_stop.clicked.connect(self.on_stop)
        for b in (self.b_start, self.b_pause, self.b_stop):
            top.addWidget(b)
        top.addStretch()
        lay.addLayout(top)
        self.info = QLabel()
        self.info.setObjectName("hint")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Datum", "Von", "Bis", "Dauer", "Tätigkeit", "Wert", "Notiz"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        for c, wd in ((0, 100), (1, 70), (2, 70), (3, 80), (4, 220), (5, 100)):
            self.table.setColumnWidth(c, wd)
        self.table.doubleClicked.connect(self.edit)
        lay.addWidget(self.table, 1)
        bar = QHBoxLayout()
        for text, fn in (("+ Zeit nachtragen …", self.add), ("Bearbeiten …", self.edit), ("Löschen", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.table, bar)
        self.b_inv = QPushButton("Offene Stunden → Rechnung …")
        self.b_inv.clicked.connect(self.to_invoice)
        bar.addWidget(self.b_inv)
        lay.addLayout(bar)
        from .hilfe import mit_i
        kr = QHBoxLayout()
        kr.addWidget(mit_i("Kalkulation", "nachkalkulation"))
        self.kalk = QComboBox()
        self.kalk.setMinimumWidth(280)
        self.kalk.activated.connect(self._kalk_wahl)
        kr.addWidget(self.kalk)
        self.b_nach = QPushButton("Nachkalkulation …")
        self.b_nach.setToolTip("Geplant und tatsächlich vergleichen")
        self.b_nach.clicked.connect(lambda *_: self.nachkalkulation())
        kr.addWidget(self.b_nach)
        kr.addStretch()
        lay.addLayout(kr)
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self.update_clock)
        self.tick.start()
        self.refresh()

    @property
    def jid(self):
        return self.dlg.jid

    def _act_changed(self, t):
        st = state(self.db)
        if self.jid and st.get("job_id") == self.jid:
            set_activity(self.db, t)

    def on_start(self):
        if not self.dlg.ensure_saved():
            return
        st = state(self.db)
        if st.get("job_id") and st["job_id"] != self.jid and st.get("start"):
            other = self.db.job(st["job_id"])
            if QMessageBox.question(self, "Anderer Timer läuft",
                                    f"Für „{other['titel'] if other else 'einen anderen Auftrag'}“ läuft gerade die "
                                    "Zeit. Diese stoppen und hier starten?") != QMessageBox.Yes:
                return
            if not stopp_nachfrage(self.db, self):
                return
            stop(self.db)
        if paused(self.db) and paused(self.db)["job_id"] == self.jid:
            resume(self.db)
            set_activity(self.db, self.act.currentText().strip())
        else:
            start(self.db, self.jid, self.act.currentText().strip())
        self.refresh()

    def on_pause(self):
        if not stopp_nachfrage(self.db, self):
            return
        pause(self.db)
        self.refresh()

    def on_stop(self):
        if not stopp_nachfrage(self.db, self):
            return
        stop(self.db)
        self.refresh()

    def update_clock(self):
        if not self.jid or getattr(self.db, "closing", False):
            return
        try:
            self._update_clock()
        except Exception:  # noqa: BLE001
            self.tick.stop()

    def _update_clock(self):
        st = state(self.db)
        mine = st.get("job_id") == self.jid
        run = mine and bool(st.get("start"))
        self.big.setText((fmt(session(self.db)) + ("" if run else "  Pause")) if mine else fmt(0))
        self.big.setStyleSheet("font-size:30px; font-weight:700; font-family:Consolas, Menlo, monospace; color:"
                               + ("#16a34a" if run else "#6b7280"))
        self.b_start.setEnabled(not run)
        self.b_start.setText(" Weiter" if mine and not run else " Start")
        self.b_pause.setEnabled(run)
        self.b_stop.setEnabled(mine)
        tot = total(self.db, self.jid)
        open_ = total(self.db, self.jid, only_open=True)
        txt = f"Gesamt erfasst: <b>{hours_txt(tot)}</b> · Wert der Arbeit: <b>{eur(value(self.db, self.jid))}</b>"
        if open_ != tot:
            txt += f" · davon noch nicht verrechnet: {hours_txt(open_)} ({eur(value(self.db, self.jid, True))})"
        txt += "  —  Der Timer läuft auch weiter, wenn du das Fenster schließt (unten rechts im Hauptfenster)."
        self.info.setText(txt)

    def _kalk_fuellen(self):
        from . import kalkulation as K
        cid = K.zuordnung(self.db, self.jid)[0] if self.jid else None
        self.kalk.clear()
        self.kalk.addItem("— keine —", None)
        for k in K.templates(self.db):
            self.kalk.addItem(k["name"] or "(ohne Name)", k["id"])
        self.kalk.setCurrentIndex(max(self.kalk.findData(cid), 0))
        self.b_nach.setEnabled(bool(cid))

    def _kalk_wahl(self, *_):
        from . import kalkulation as K
        neu = self.kalk.currentData()
        if not self.dlg.ensure_saved():
            self._kalk_fuellen()
            return
        alt = K.zuordnung(self.db, self.jid)[0]
        if neu != alt and (not alt or QMessageBox.question(
                self, "Kalkulation ändern?", "Der gemerkte Plan für diesen Auftrag wird dabei ersetzt. Fortfahren?"
                ) == QMessageBox.Yes):
            K.zuordnen(self.db, self.jid, neu)
        self._kalk_fuellen()

    def nachkalkulation(self):
        from .kalkulation import NachkalkDialog
        if self.jid:
            NachkalkDialog(self.dlg.main, self.jid, self).exec()
            self.refresh()
            self.dlg.refresh_links()

    def refresh(self):
        self.table.setRowCount(0)
        self._kalk_fuellen()
        if not self.jid:
            self.update_clock()
            return
        for e in entries(self.db, self.jid):
            r = self.table.rowCount()
            self.table.insertRow(r)
            s = datetime.fromisoformat(e["start"]) if e["start"] else None
            en = datetime.fromisoformat(e["ende"]) if e["ende"] else None
            vals = [iso_to_de(e["start"][:10]) if e["start"] else "", s.strftime("%H:%M") if s else "",
                    en.strftime("%H:%M") if en else "", fmt(e["sekunden"], short=True),
                    (e["taetigkeit"] or "") + ("  (verrechnet)" if e["verrechnet"] else ""),
                    eur(e["sekunden"] / 3600 * rate_for(self.db, e["taetigkeit"])), e["notiz"] or ""]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setData(Qt.UserRole, e["id"])
                self.table.setItem(r, c, it)
        self.update_clock()

    def _sel(self):
        r = self.table.currentRow()
        return self.table.item(r, 0).data(Qt.UserRole) if r >= 0 and self.table.item(r, 0) else None

    def add(self):
        if not self.dlg.ensure_saved():
            return
        if EntryDialog(self.db, self.jid, None, self).exec():
            self.refresh()

    def edit(self, *_):
        eid = self._sel()
        if eid and EntryDialog(self.db, self.jid, eid, self).exec():
            self.refresh()

    def delete(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        ids = [self.table.item(r, 0).data(Qt.UserRole) for r in rows]
        if ids and QMessageBox.question(self, "Löschen?", f"{len(ids)} Zeiteintrag/-einträge löschen?") == \
                QMessageBox.Yes:
            for i in ids:
                self.db.run("DELETE FROM time_entries WHERE id=?", (i,))
            self.refresh()

    def to_invoice(self):
        from .jobs import _new_job_invoice
        if running(self.db) and running(self.db)["job_id"] == self.jid:
            pause(self.db)
        items = invoice_items(self.db, self.jid, None)
        if not items:
            QMessageBox.information(self, "Keine offenen Stunden", "Es gibt keine noch nicht verrechneten Zeiten.")
            return
        j = self.db.job(self.jid)
        ids = [e["id"] for e in entries(self.db, self.jid) if not e["verrechnet"]]
        if _new_job_invoice(self.db, self.jid, self, items, f"Arbeitszeit – {j['titel'] or ''}".strip(" –")):
            for i in ids:
                self.db.run("UPDATE time_entries SET verrechnet=1 WHERE id=?", (i,))
        self.refresh()
        self.dlg.refresh_links()
