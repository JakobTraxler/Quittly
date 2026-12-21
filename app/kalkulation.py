"""Preiskalkulation: Stundensatz-Rechner, Kalkulations-Vorlagen und Kalkulation pro Auftrag.
Übernahme ins Angebot / in die Rechnung als Pauschale, vereinfacht (nach Art) oder detailliert –
interne Posten (z. B. Versicherung, Abnutzung) erscheinen nie beim Kunden, ihr Betrag wird anteilig eingerechnet."""
import json
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame,
                               QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from .core import eur

ARTEN = ["Zeit", "Material", "Fahrt", "Miete", "Sonstiges"]
EINHEIT = {"Zeit": "Std", "Material": "Stk", "Fahrt": "km", "Miete": "Pauschal", "Sonstiges": "Pauschal"}
ART_TEXT = {"Zeit": "Arbeitszeit", "Material": "Material", "Fahrt": "Fahrtkosten", "Miete": "Miete / Leihgebühr",
            "Sonstiges": "Sonstiges"}


def _num(txt):
    try:
        return float(str(txt).replace("€", "").replace(".", "").replace(",", ".").strip() or 0) \
            if "," in str(txt) else float(str(txt).replace("€", "").strip() or 0)
    except ValueError:
        return 0.0


# ---------------------------------------------------------------- Rechnen
def totals(data):
    lines = data.get("zeilen") or []
    vis = sum(l["menge"] * l["preis"] for l in lines if not l.get("intern"))
    intern = sum(l["menge"] * l["preis"] for l in lines if l.get("intern"))
    zwischen = vis + intern
    auf = zwischen * float(data.get("aufschlag") or 0) / 100
    rab = (zwischen + auf) * float(data.get("rabatt") or 0) / 100
    gesamt = round(zwischen + auf - rab, 2)
    std = sum(l["menge"] for l in lines if l.get("art") == "Zeit")
    sach = sum(l["menge"] * l["preis"] for l in lines if l.get("art") != "Zeit")
    return {"sichtbar": vis, "intern": intern, "zwischen": zwischen, "aufschlag": auf, "rabatt": rab,
            "gesamt": gesamt, "stunden": std, "sachkosten": sach,
            "stundenlohn": (gesamt - sach) / std if std else None}


def calc_to_items(data, mode="vereinfacht", title=""):
    """Positionen für Angebot/Rechnung. Interne Posten, Aufschlag und Rabatt werden anteilig verteilt,
    sodass die Summe immer dem Gesamtpreis der Kalkulation entspricht."""
    t = totals(data)
    lines = [l for l in (data.get("zeilen") or []) if not l.get("intern") and l["menge"] * l["preis"]]
    if mode == "pauschal" or not lines or t["sichtbar"] <= 0:
        inkl = ", ".join(l["text"] for l in lines if l.get("text"))[:180]
        return [dict(beschreibung=title or "Pauschalpreis", details=f"inkl. {inkl}" if inkl else "", menge=1,
                     einheit="Pauschal", preis=t["gesamt"])]
    f = t["gesamt"] / t["sichtbar"]
    out = []
    if mode == "vereinfacht":
        groups = {}
        for l in lines:
            g = groups.setdefault(l.get("art") or "Sonstiges", [0.0, []])
            g[0] += l["menge"] * l["preis"]
            if l.get("text"):
                g[1].append(l["text"])
        for art in ARTEN:
            if art in groups:
                s, texts = groups[art]
                out.append(dict(beschreibung=ART_TEXT.get(art, art), details=", ".join(texts)[:160], menge=1,
                                einheit="Pauschal", preis=round(s * f, 2)))
    else:
        for l in lines:
            out.append(dict(beschreibung=l.get("text") or ART_TEXT.get(l.get("art"), ""), details="",
                            menge=l["menge"], einheit=l.get("einheit") or "Pauschal",
                            preis=round(l["preis"] * f, 2)))
    diff = round(t["gesamt"] - sum(i["menge"] * i["preis"] for i in out), 2)
    if abs(diff) >= 0.01:            # Rundungsrest auf die erste Pauschal-Position (oder als eigene Zeile)
        p = next((i for i in out if i["menge"] == 1), None)
        if p:
            p["preis"] = round(p["preis"] + diff, 2)
        elif abs(diff) >= 1:          # nur bei größerem Rest eine eigene Zeile – Cent-Rundungen bleiben weg
            out.append(dict(beschreibung="Ausgleich", details="", menge=1, einheit="Pauschal", preis=diff))
    return out


# ---------------------------------------------------------------- Datenbank
def load(db, cid):
    r = db.one("SELECT * FROM calculations WHERE id=?", (cid,))
    if not r:
        return None
    d = json.loads(r["daten"] or "{}")
    d["_id"], d["_name"] = r["id"], r["name"]
    return d


def save(db, data, cid=None, name="", job_id=None, vorlage=0):
    clean = {k: v for k, v in data.items() if not k.startswith("_")}
    now = datetime.now().isoformat(timespec="seconds")
    if cid:
        db.run("UPDATE calculations SET daten=?, name=COALESCE(NULLIF(?, ''), name), geaendert=? WHERE id=?",
               (json.dumps(clean, ensure_ascii=False), name, now, cid))
        return cid
    return db.run("INSERT INTO calculations(name, job_id, vorlage, daten, geaendert) VALUES(?,?,?,?,?)",
                  (name, job_id, vorlage, json.dumps(clean, ensure_ascii=False), now))


def templates(db):
    return db.q("SELECT * FROM calculations WHERE vorlage=1 ORDER BY name")


def job_calc(db, jid):
    r = db.one("SELECT id FROM calculations WHERE job_id=? AND vorlage=0 ORDER BY id DESC LIMIT 1", (jid,))
    return load(db, r["id"]) if r else None


def stundensatz(db):
    return float(db.setting("stundensatz", "0") or 0)


# ---------------------------------------------------------------- Editor
class CalcEditor(QWidget):
    changed = Signal()
    COLS = ["Art", "Beschreibung", "Menge", "Einheit", "Preis / Einheit", "Summe", "intern"]

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        for c, w in ((0, 135), (2, 80), (3, 128), (4, 115), (5, 110), (6, 56)):
            self.table.setColumnWidth(c, w)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.itemChanged.connect(self._item_changed)
        lay.addWidget(self.table, 1)
        bar = QHBoxLayout()
        add = QToolButton()
        add.setText("+ Zeile ▾")
        add.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(add)
        for art in ARTEN:
            m.addAction(ART_TEXT[art], lambda a=art: self.add_line(art=a))
        m.addSeparator()
        m.addAction("Interner Posten (Kunde sieht ihn nie)", lambda: self.add_line(art="Sonstiges", intern=True))
        m.addAction("Aus Produkten …", self.add_product)
        add.setMenu(m)
        bar.addWidget(add)
        rm = QPushButton("Entfernen")
        rm.clicked.connect(self.remove_line)
        bar.addWidget(rm)
        bar.addStretch()
        bar.addWidget(QLabel("Aufschlag"))
        self.auf = QDoubleSpinBox()
        self.auf.setRange(-100, 500)
        self.auf.setSuffix(" %")
        self.auf.setDecimals(1)
        bar.addWidget(self.auf)
        bar.addWidget(QLabel("Rabatt"))
        self.rab = QDoubleSpinBox()
        self.rab.setRange(0, 100)
        self.rab.setSuffix(" %")
        self.rab.setDecimals(1)
        bar.addWidget(self.rab)
        for w in (self.auf, self.rab):
            w.valueChanged.connect(self.update_sum)
        lay.addLayout(bar)
        self.sum = QLabel()
        self.sum.setObjectName("infoCard")
        self.sum.setWordWrap(True)
        self.sum.setMargin(10)
        self.sum.setTextFormat(Qt.RichText)
        lay.addWidget(self.sum)

    # ------------------------------------------------------------ Daten
    def set_data(self, data):
        self._loading = True
        self.table.setRowCount(0)
        for l in (data or {}).get("zeilen") or []:
            self.add_line(**l, _emit=False)
        self.auf.setValue(float((data or {}).get("aufschlag") or 0))
        self.rab.setValue(float((data or {}).get("rabatt") or 0))
        self._loading = False
        self.update_sum()

    def data(self):
        out = []
        for r in range(self.table.rowCount()):
            cb = self.table.cellWidget(r, 0)
            unit = self.table.cellWidget(r, 3)
            chk = self.table.cellWidget(r, 6)
            out.append(dict(art=cb.currentText() if cb else "Sonstiges",
                            text=(self.table.item(r, 1).text() if self.table.item(r, 1) else "").strip(),
                            menge=_num(self.table.item(r, 2).text() if self.table.item(r, 2) else 0),
                            einheit=unit.currentText() if unit else "Pauschal",
                            preis=_num(self.table.item(r, 4).text() if self.table.item(r, 4) else 0),
                            intern=bool(chk.findChild(QCheckBox).isChecked()) if chk else False))
        return {"zeilen": out, "aufschlag": self.auf.value(), "rabatt": self.rab.value()}

    def add_line(self, art="Zeit", text="", menge=None, einheit=None, preis=None, intern=False, _emit=True, **_):
        self._loading, was = True, self._loading
        r = self.table.rowCount()
        self.table.insertRow(r)
        cb = QComboBox()
        cb.addItems(ARTEN)
        cb.setCurrentText(art)
        self.table.setCellWidget(r, 0, cb)
        if menge is None:
            menge = 1.0
        if preis is None:
            preis = stundensatz(self.db) if art == "Zeit" else (
                float(self.db.setting("km_satz_kunde", "0.50") or 0.5) if art == "Fahrt" else 0.0)
        self.table.setItem(r, 1, QTableWidgetItem(text or ""))
        self.table.setItem(r, 2, QTableWidgetItem(eur(menge, False)))
        unit = QComboBox()
        units = ["Std", "Stk", "km", "Pauschal", "Tag", "m", "m²", "Set"]
        e = einheit or EINHEIT.get(art, "Pauschal")
        if e not in units:
            units.append(e)
        unit.addItems(units)
        unit.setCurrentText(e)
        self.table.setCellWidget(r, 3, unit)
        self.table.setItem(r, 4, QTableWidgetItem(eur(preis, False)))
        s = QTableWidgetItem("")
        s.setFlags(Qt.ItemIsEnabled)
        s.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setItem(r, 5, s)
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(14, 0, 0, 0)
        chk = QCheckBox()
        chk.setChecked(bool(intern))
        chk.setToolTip("Interner Posten: nur für deine Rechnung, erscheint nie beim Kunden")
        chk.toggled.connect(self.update_sum)
        hl.addWidget(chk)
        self.table.setCellWidget(r, 6, w)

        def art_changed(a, row_w=cb):
            row = next((i for i in range(self.table.rowCount()) if self.table.cellWidget(i, 0) is row_w), -1)
            if row < 0:
                return
            u = self.table.cellWidget(row, 3)
            u.setCurrentText(EINHEIT.get(a, "Pauschal"))
            if a == "Zeit" and not _num(self.table.item(row, 4).text()):
                self.table.item(row, 4).setText(eur(stundensatz(self.db), False))
            self.update_sum()
        cb.currentTextChanged.connect(art_changed)
        self._loading = was
        if _emit:
            self.update_sum()
            self.table.setCurrentCell(r, 1)

    def add_product(self):
        prods = self.db.products()
        if not prods:
            QMessageBox.information(self, "Produkte", "Noch keine Produkte angelegt.")
            return
        labels = [f"{p['name']} – {eur(p['preis'])}" for p in prods]
        txt, ok = QInputDialog.getItem(self, "Aus Produkten", "Produkt:", labels, 0, False)
        if ok:
            p = prods[labels.index(txt)]
            art = "Zeit" if p["einheit"] in ("Std", "Stunde", "Stunden") else "Sonstiges"
            self.add_line(art=art, text=p["name"], menge=1, einheit=p["einheit"], preis=p["preis"])

    def remove_line(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True) or \
            ([self.table.currentRow()] if self.table.currentRow() >= 0 else [])
        for r in rows:
            self.table.removeRow(r)
        self.update_sum()

    def _item_changed(self, it):
        if not self._loading and it.column() in (1, 2, 4):
            self.update_sum()

    def update_sum(self, *_):
        if self._loading:
            return
        d = self.data()
        self._loading = True
        for r, l in enumerate(d["zeilen"]):
            it = self.table.item(r, 5)
            if it:
                it.setText(eur(l["menge"] * l["preis"]))
                it.setForeground(Qt.gray if l["intern"] else Qt.black)
        self._loading = False
        t = totals(d)
        sl = t["stundenlohn"]
        satz = stundensatz(self.db)
        warn = ""
        if sl is not None and satz and sl < satz - 0.5:
            warn = (f"<br><span style='color:#b91c1c'>⚠ Dein Stundenlohn liegt hier unter deinem "
                    f"Mindest-Stundensatz ({eur(satz)}).</span>")
        self.sum.setText(
            f"Sichtbare Posten {eur(t['sichtbar'])} · interne Posten {eur(t['intern'])}"
            + (f" · Aufschlag {eur(t['aufschlag'])}" if t["aufschlag"] else "")
            + (f" · Rabatt −{eur(t['rabatt'])}" if t["rabatt"] else "")
            + f"<br><span style='font-size:16px'><b>Preis für den Kunden: {eur(t['gesamt'])}</b></span>"
            + (f"  ·  {eur(t['stunden'], False).rstrip('0').rstrip(',')} Std · effektiver Stundenlohn "
               f"<b>{eur(sl)}</b>" if sl is not None else "") + warn)
        self.changed.emit()


def transfer_menu(owner, get_data, on_pick, title_fn=lambda: ""):
    """Menü „→ Angebot / Rechnung“: pauschal, vereinfacht, detailliert."""
    m = QMenu(owner)
    for mode, label in (("pauschal", "Pauschal (eine Position)"), ("vereinfacht", "Vereinfacht (nach Art)"),
                        ("detailliert", "Detailliert (jede Zeile)")):
        m.addAction(label, lambda mo=mode: on_pick(calc_to_items(get_data(), mo, title_fn()), mo))
    return m


# ---------------------------------------------------------------- Stundensatz-Rechner
class StundensatzBox(QGroupBox):
    FELDER = [("gewinn", "Gewünschter Gewinn pro Jahr", " €", 0, 1e7, 30000),
              ("kosten", "Fixkosten pro Jahr (Versicherung, Software, Equipment …)", " €", 0, 1e7, 6000),
              ("wochen", "Arbeitswochen pro Jahr", " Wochen", 1, 52, 44),
              ("stunden", "Verrechenbare Stunden pro Woche", " Std", 1, 80, 20),
              ("puffer", "Puffer (Akquise, Ausfälle)", " %", 0, 100, 15)]

    def __init__(self, db, on_change=None):
        super().__init__("Stundensatz-Rechner – was du mindestens verlangen solltest")
        self.db, self.on_change = db, on_change
        f = QFormLayout(self)
        try:
            saved = json.loads(db.setting("stundensatz_rechner") or "{}")
        except ValueError:
            saved = {}
        self.w = {}
        for key, label, suf, lo, hi, default in self.FELDER:
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(0)
            sp.setSuffix(suf)
            sp.setValue(float(saved.get(key, default)))
            sp.setMaximumWidth(180)
            sp.valueChanged.connect(self.calc)
            f.addRow(label, sp)
            self.w[key] = sp
        last = self._last_year_costs()
        if last:
            b = QPushButton(f"Fixkosten aus dem Vorjahr übernehmen ({eur(last)})")
            b.clicked.connect(lambda: self.w["kosten"].setValue(last))
            f.addRow("", b)
        self.res = QLabel()
        self.res.setTextFormat(Qt.RichText)
        self.res.setWordWrap(True)
        f.addRow(self.res)
        row = QHBoxLayout()
        self.satz = QDoubleSpinBox()
        self.satz.setRange(0, 10000)
        self.satz.setDecimals(2)
        self.satz.setSuffix(" € / Std")
        self.satz.setValue(stundensatz(db))
        self.satz.valueChanged.connect(self.save_rate)
        take = QPushButton("Ergebnis übernehmen")
        take.clicked.connect(lambda: self.satz.setValue(round(self._result, 0)))
        row.addWidget(self.satz)
        row.addWidget(take)
        row.addStretch()
        f.addRow("Dein Stundensatz", row)
        hint = QLabel("Wird in Kalkulationen für Zeit-Posten vorgeschlagen und mit dem tatsächlichen Stundenlohn "
                      "(Timer) verglichen. Rechnung ohne Steuer/Sozialversicherung – die kommen beim Gewinn noch weg.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        f.addRow(hint)
        self._result = 0
        self.calc()

    def _last_year_costs(self):
        try:
            y = datetime.now().year - 1
            s = self.db.summary(y)
            return round(s["ausgaben"], 0) if s["ausgaben"] else 0
        except Exception:  # noqa: BLE001
            return 0

    def calc(self, *_):
        v = {k: w.value() for k, w in self.w.items()}
        self.db.set_setting("stundensatz_rechner", json.dumps(v))
        std = v["wochen"] * v["stunden"] * (1 - v["puffer"] / 100)
        self._result = (v["gewinn"] + v["kosten"]) / std if std > 0 else 0
        self.res.setText(f"→ {std:.0f} verrechenbare Stunden im Jahr · Mindest-Stundensatz: "
                         f"<b style='font-size:15px'>{eur(self._result)}</b>")

    def save_rate(self, *_):
        self.db.set_setting("stundensatz", f"{self.satz.value():.2f}")
        if self.on_change:
            self.on_change()


# ---------------------------------------------------------------- Bereich „Kalkulation“ (Vorlagen)
class KalkulationPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.db = main.db
        self.cur = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("<b>Kalkulations-Vorlagen</b>"))
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.load_current)
        ll.addWidget(self.list, 1)
        bl = QHBoxLayout()
        for text, fn in (("+ Neu", self.new), ("Duplizieren", self.duplicate), ("Umbenennen", self.rename),
                         ("Löschen", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bl.addWidget(b)
        ll.addLayout(bl)
        split.addWidget(left)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        self.title = QLabel()
        self.title.setStyleSheet("font-size:15px; font-weight:600")
        rl.addWidget(self.title)
        self.ed = CalcEditor(self.db)
        self.ed.changed.connect(self.autosave)
        rl.addWidget(self.ed, 1)
        split.addWidget(right)
        split.setSizes([260, 900])
        lay.addWidget(split, 3)
        self.rate = StundensatzBox(self.db)
        lay.addWidget(self.rate)
        self.refresh()

    def refresh(self):
        cur = self.cur
        self.list.blockSignals(True)
        self.list.clear()
        for t in templates(self.db):
            it = QListWidgetItem(t["name"] or "(ohne Name)")
            it.setData(Qt.UserRole, t["id"])
            self.list.addItem(it)
        self.list.blockSignals(False)
        rows = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        if not rows:
            self.cur = None
            self.title.setText("Noch keine Vorlage – „+ Neu“ legt eine an (z. B. „Hochzeit ganztags“).")
            self.ed.setEnabled(False)
            return
        self.ed.setEnabled(True)
        self.list.setCurrentRow(rows.index(cur) if cur in rows else 0)
        self.load_current(self.list.currentRow())

    def load_current(self, row):
        it = self.list.item(row)
        if not it:
            return
        self.cur = it.data(Qt.UserRole)
        d = load(self.db, self.cur)
        self.title.setText(d["_name"])
        self.ed.set_data(d)

    def autosave(self):
        if self.cur and not self.ed._loading:
            save(self.db, self.ed.data(), self.cur)

    def new(self):
        name, ok = QInputDialog.getText(self, "Neue Vorlage", "Name (z. B. Hochzeit ganztags):")
        if ok and name.strip():
            data = {"zeilen": [dict(art="Zeit", text="Shooting", menge=8, einheit="Std", preis=stundensatz(self.db)),
                               dict(art="Zeit", text="Bildbearbeitung", menge=10, einheit="Std",
                                    preis=stundensatz(self.db)),
                               dict(art="Fahrt", text="Anfahrt", menge=60, einheit="km",
                                    preis=float(self.db.setting("km_satz_kunde", "0.50") or 0.5)),
                               dict(art="Sonstiges", text="Versicherung & Abnutzung (anteilig)", menge=1,
                                    einheit="Pauschal", preis=50, intern=True)],
                    "aufschlag": 0, "rabatt": 0}
            self.cur = save(self.db, data, name=name.strip(), vorlage=1)
            self.refresh()

    def duplicate(self):
        if not self.cur:
            return
        d = load(self.db, self.cur)
        self.cur = save(self.db, d, name=d["_name"] + " (Kopie)", vorlage=1)
        self.refresh()

    def rename(self):
        if not self.cur:
            return
        d = load(self.db, self.cur)
        name, ok = QInputDialog.getText(self, "Umbenennen", "Name:", text=d["_name"])
        if ok and name.strip():
            self.db.run("UPDATE calculations SET name=? WHERE id=?", (name.strip(), self.cur))
            self.refresh()

    def delete(self):
        if self.cur and QMessageBox.question(self, "Löschen?", "Diese Vorlage löschen?") == QMessageBox.Yes:
            self.db.run("DELETE FROM calculations WHERE id=?", (self.cur,))
            self.cur = None
            self.refresh()


# ---------------------------------------------------------------- Reiter „Kalkulation“ im Auftrag
class JobCalcTab(QWidget):
    def __init__(self, dlg):
        super().__init__()
        self.dlg, self.db = dlg, dlg.db
        self.cid = None
        lay = QVBoxLayout(self)
        bar = QHBoxLayout()
        tb = QToolButton()
        tb.setText("Vorlage laden ▾")
        tb.setPopupMode(QToolButton.InstantPopup)
        self.tpl_menu = QMenu(tb)
        self.tpl_menu.aboutToShow.connect(self.fill_templates)
        tb.setMenu(self.tpl_menu)
        bar.addWidget(tb)
        sv = QPushButton("Als Vorlage speichern …")
        sv.clicked.connect(self.save_as_template)
        bar.addWidget(sv)
        bar.addStretch()
        for typ in ("Angebot", "Rechnung"):
            b = QToolButton()
            b.setText(f"→ {typ} ▾")
            b.setPopupMode(QToolButton.InstantPopup)
            b.setMenu(transfer_menu(b, self.ed_data, lambda items, mode, t=typ: self.transfer(t, items),
                                    lambda: self.dlg.titel.text().strip()))
            bar.addWidget(b)
        lay.addLayout(bar)
        self.ed = CalcEditor(self.db)
        self.ed.changed.connect(self.autosave)
        lay.addWidget(self.ed, 1)
        hint = QLabel("Interne Posten (z. B. Versicherung, Abnutzung, Einkauf) erscheinen nie beim Kunden – ihr "
                      "Betrag wird bei der Übernahme anteilig in die sichtbaren Positionen eingerechnet.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.reload()

    def ed_data(self):
        return self.ed.data()

    def reload(self):
        if not self.dlg.jid:
            self.ed.set_data({})
            return
        d = job_calc(self.db, self.dlg.jid)
        self.cid = d["_id"] if d else None
        self.ed.set_data(d or {})

    def autosave(self):
        if self.ed._loading or not self.dlg.jid:
            return
        data = self.ed.data()
        if not data["zeilen"] and not self.cid:
            return
        self.cid = save(self.db, data, self.cid, name="", job_id=self.dlg.jid)

    def fill_templates(self):
        self.tpl_menu.clear()
        ts = templates(self.db)
        if not ts:
            a = self.tpl_menu.addAction("Noch keine Vorlagen (Produkte & Preise → Kalkulation)")
            a.setEnabled(False)
        for t in ts:
            self.tpl_menu.addAction(t["name"], lambda i=t["id"]: self.load_template(i))

    def load_template(self, tid):
        if not self.dlg.ensure_saved():
            return
        if self.ed.data()["zeilen"] and QMessageBox.question(self, "Vorlage laden", "Die aktuelle Kalkulation "
                                                             "ersetzen?") != QMessageBox.Yes:
            return
        d = load(self.db, tid)
        self.ed.set_data(d)
        self.autosave()

    def save_as_template(self):
        name, ok = QInputDialog.getText(self, "Als Vorlage speichern", "Name der Vorlage:",
                                        text=self.dlg.titel.text().strip())
        if ok and name.strip():
            save(self.db, self.ed.data(), name=name.strip(), vorlage=1)
            QMessageBox.information(self, "Gespeichert", f"Vorlage „{name.strip()}“ gespeichert.")

    def transfer(self, typ, items):
        from . import dialogs as D
        if not self.dlg.ensure_saved():
            return
        j = self.db.job(self.dlg.jid)
        preset = {"contact_id": j["contact_id"], "betreff": j["titel"] or "", "items": items}
        dlg = D.DocumentDialog(self.db, typ, None, self, job_id=self.dlg.jid, preset=preset)
        dlg.exec()
        self.dlg.refresh_links()

    def planned_hours(self):
        return totals(self.ed.data())["stunden"]

    def total(self):
        return totals(self.ed.data())
