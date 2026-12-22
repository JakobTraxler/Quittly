"""Kalkulation & Produkte (ab 0.16.1).

Grunddaten (einmal eintragen):
  - Stundensätze pro Tätigkeit (Shooting, Bildbearbeitung …) – auch für den Timer im Auftrag
  - Equipment: Wert (Vorschlag aus dem Equipment-Bereich), Nutzungsdauer, Einsätze pro Jahr → Abnutzung pro Einsatz
  - Fixkosten pro Jahr (Vorschlag aus den Buchungen) und Aufträge pro Jahr → Fixkosten-Anteil pro Auftrag
  - Standard-Aufschlag, km-Satz für Kunden; Mindest-Stundensatz als Info

Eine Kalkulation besteht aus Bausteinen: Leistungen (Tätigkeit × Stunden), Equipment (anhaken), Fahrt, Material.
Ergebnis: Selbstkosten, Preis für den Kunden, effektiver Stundenlohn. Daraus: Produkt, Angebot oder Rechnung.
Equipment-Abnutzung und Fixkosten sind interne Posten – sie werden bei der Übernahme anteilig eingerechnet und
erscheinen nie als eigene Zeile beim Kunden."""
import json
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea, QSplitter, QTableWidget,
                               QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from . import theme as T
from .icons import img
from .core import eur, iso_to_de

STANDARD_TAETIGKEITEN = [("Shooting", 90.0), ("Bildbearbeitung", 60.0), ("Vorbereitung & Besprechung", 60.0),
                         ("Fahrtzeit", 30.0)]


def _f(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- Grunddaten
def grund(db):
    try:
        g = json.loads(db.setting("kalk_grund") or "{}")
    except ValueError:
        g = {}
    if not g.get("taetigkeiten"):
        old = _f(db.setting("stundensatz", "0"))
        g["taetigkeiten"] = [{"name": n, "satz": old or s} for n, s in STANDARD_TAETIGKEITEN]
    g.setdefault("equipment", {})
    g.setdefault("einsaetze_jahr", 40)
    g.setdefault("fixkosten_jahr", 0)
    g.setdefault("auftraege_jahr", 40)
    g.setdefault("aufschlag", 0)
    return g


def save_grund(db, g):
    db.set_setting("kalk_grund", json.dumps(g, ensure_ascii=False))
    if g.get("taetigkeiten"):          # erster Satz = Standard-Stundensatz (z. B. für Timer ohne Tätigkeit)
        db.set_setting("stundensatz", f"{_f(g['taetigkeiten'][0]['satz']):.2f}")


def rates(db):
    """{Tätigkeit: Stundensatz}"""
    return {t["name"]: _f(t["satz"]) for t in grund(db)["taetigkeiten"] if t.get("name")}


def stundensatz(db):
    return _f(db.setting("stundensatz", "0"))


def equipment_list(db, g=None):
    """Aktives Equipment mit Abnutzung pro Einsatz."""
    g = g or grund(db)
    out = []
    for e in db.equipment():
        if e["ausgeschieden_am"]:
            continue
        ov = g["equipment"].get(str(e["id"]), {})
        jahre = _f(ov.get("jahre"), e["nutzungsdauer"] or 5) or 5
        eins = _f(ov.get("einsaetze"), g["einsaetze_jahr"]) or 1
        wert = _f(e["preis"])
        out.append(dict(id=e["id"], name=e["name"], wert=wert, jahre=jahre, einsaetze=eins,
                        pro_einsatz=round(wert / jahre / eins, 2) if wert else 0.0))
    return out


def mindest_satz(db, g=None):
    """Mindest-Stundensatz = (Wunschgewinn + Fixkosten + Abnutzung pro Jahr) ÷ verrechenbare Stunden."""
    g = g or grund(db)
    abn = sum(e["wert"] / e["jahre"] for e in equipment_list(db, g) if e["wert"])
    std = _f(g.get("stunden_jahr"), 800) or 800
    return (_f(g.get("wunschgewinn"), 30000) + _f(g["fixkosten_jahr"]) + abn) / std


def fix_anteil(g):
    return round(_f(g["fixkosten_jahr"]) / max(_f(g["auftraege_jahr"]), 1), 2)


# ---------------------------------------------------------------- Rechnen
def empty():
    return {"v": 2, "leistungen": [], "equipment": [], "fahrt_km": 0, "material": [], "fixkosten": True,
            "aufschlag": None, "rabatt": 0}


def upgrade(d):
    """Kalkulationen aus 0.16.0 (Zeilen-Format) übernehmen."""
    d = dict(d or {})
    if d.get("v") == 2:
        return d
    n = empty()
    for l in d.get("zeilen") or []:
        if l.get("art") == "Zeit" and not l.get("intern"):
            n["leistungen"].append({"taetigkeit": l.get("text") or "Arbeitszeit", "stunden": _f(l.get("menge")),
                                    "satz": _f(l.get("preis"))})
        elif l.get("art") == "Fahrt" and not l.get("intern"):
            n["fahrt_km"] += _f(l.get("menge"))
        else:
            n["material"].append({"text": l.get("text") or "", "betrag": _f(l.get("menge")) * _f(l.get("preis")),
                                  "intern": bool(l.get("intern"))})
    if d.get("zeilen") is not None:
        n["aufschlag"] = _f(d.get("aufschlag"))
        n["rabatt"] = _f(d.get("rabatt"))
        n["fixkosten"] = False
    return n


def totals(db, d, g=None):
    g = g or grund(db)
    eq = {e["id"]: e for e in equipment_list(db, g)}
    arbeit = sum(_f(l["stunden"]) * _f(l["satz"]) for l in d["leistungen"])
    stunden = sum(_f(l["stunden"]) for l in d["leistungen"])
    km_satz = _f(db.setting("km_satz_kunde", "0.50"), 0.5)
    fahrt = _f(d.get("fahrt_km")) * km_satz
    mat = sum(_f(m["betrag"]) for m in d["material"] if not m.get("intern"))
    mat_int = sum(_f(m["betrag"]) for m in d["material"] if m.get("intern"))
    abn = sum(eq[i]["pro_einsatz"] for i in d["equipment"] if i in eq)
    fix = fix_anteil(g) if d.get("fixkosten") else 0.0
    basis = arbeit + fahrt + mat + mat_int + abn + fix
    auf_p = _f(d.get("aufschlag") if d.get("aufschlag") is not None else g["aufschlag"])
    auf = basis * auf_p / 100
    rab = (basis + auf) * _f(d.get("rabatt")) / 100
    gesamt = round(basis + auf - rab, 2)
    kosten = fahrt + mat + mat_int + abn + fix
    return dict(arbeit=arbeit, stunden=stunden, fahrt=fahrt, km_satz=km_satz, material=mat, material_intern=mat_int,
                abnutzung=abn, fix=fix, basis=basis, aufschlag=auf, aufschlag_p=auf_p, rabatt=rab, gesamt=gesamt,
                selbstkosten=round(kosten, 2), stundenlohn=(gesamt - kosten) / stunden if stunden else None)


def to_items(db, d, mode="vereinfacht", title=""):
    """Positionen für Angebot/Rechnung. Interne Kosten (Abnutzung, Fixkosten, interne Materialien), Aufschlag und
    Rabatt werden anteilig auf die sichtbaren Positionen verteilt – die Summe ist immer der Kalkulationspreis."""
    t = totals(db, d)
    vis = []
    for l in d["leistungen"]:
        if _f(l["stunden"]) * _f(l["satz"]):
            vis.append(dict(beschreibung=l["taetigkeit"], details="", menge=_f(l["stunden"]), einheit="Std",
                            preis=_f(l["satz"]), art="Leistung"))
    if t["fahrt"]:
        vis.append(dict(beschreibung="Fahrtkosten", details=f"{_f(d['fahrt_km']):g} km", menge=_f(d["fahrt_km"]),
                        einheit="km", preis=t["km_satz"], art="Fahrt"))
    for m in d["material"]:
        if not m.get("intern") and _f(m["betrag"]):
            vis.append(dict(beschreibung=m["text"] or "Material", details="", menge=1, einheit="Pauschal",
                            preis=_f(m["betrag"]), art="Material"))
    s_vis = sum(i["menge"] * i["preis"] for i in vis)
    if mode == "pauschal" or not vis or s_vis <= 0:
        inkl = ", ".join(i["beschreibung"] for i in vis)[:180]
        return [dict(beschreibung=title or "Pauschalpreis", details=f"inkl. {inkl}" if inkl else "", menge=1,
                     einheit="Pauschal", preis=t["gesamt"])]
    f = t["gesamt"] / s_vis
    out = []
    if mode == "vereinfacht":
        groups = {}
        for i in vis:
            g = groups.setdefault(i["art"], [0.0, []])
            g[0] += i["menge"] * i["preis"]
            g[1].append(i["beschreibung"])
        names = {"Leistung": "Leistungen", "Fahrt": "Fahrtkosten", "Material": "Material"}
        for art in ("Leistung", "Fahrt", "Material"):
            if art in groups:
                s, texts = groups[art]
                out.append(dict(beschreibung=title if art == "Leistung" and title else names[art],
                                details=", ".join(texts)[:160] if art != "Fahrt" else "", menge=1,
                                einheit="Pauschal", preis=round(s * f, 2)))
    else:
        for i in vis:
            out.append(dict(beschreibung=i["beschreibung"], details=i["details"], menge=i["menge"],
                            einheit=i["einheit"], preis=round(i["preis"] * f, 2)))
    diff = round(t["gesamt"] - sum(i["menge"] * i["preis"] for i in out), 2)
    if abs(diff) >= 0.01:
        p = next((i for i in out if i["menge"] == 1), None)
        if p:
            p["preis"] = round(p["preis"] + diff, 2)
    return out


# ---------------------------------------------------------------- Nachkalkulation
def compare(db, d, jid):
    """Geplant (Kalkulation) gegen tatsächlich (Zeiten, Fahrten, Ausgaben, Rechnungen des Auftrags).
    Abnutzung und Fixkosten-Anteil lassen sich nicht messen – sie gehen auf beiden Seiten gleich ein."""
    from . import timer
    p = totals(db, d)
    std = timer.total(db, jid) / 3600
    km = sum(db.trip_km(t) for t in db.job_trips(jid))
    fahrt = km * p["km_satz"]
    reise = [b for b in db.job_bookings(jid) if b["art"] == "A"
             and not (b["kat_name"] or "").startswith(("Privat", "Storno"))
             and not db.is_equipment_category(b["kategorie_id"])]
    mat = sum(db.steuerlich(b) for b in reise)
    s = db.job_summary(jid)
    preis = s["verrechnet"]
    quelle = "verrechnet"
    if not preis and s["entwurf"]:
        preis, quelle = s["entwurf"], "Rechnungsentwurf"
    if not preis and s["angebot"]:
        preis, quelle = s["angebot"], "laut Angebot"
    if not preis:
        quelle = "noch nichts verrechnet"
    intern = p["abnutzung"] + p["fix"]
    kosten = fahrt + mat + intern
    plan_kosten = p["selbstkosten"]
    plan_akt = {}
    for l in d["leistungen"]:
        plan_akt[l["taetigkeit"]] = plan_akt.get(l["taetigkeit"], 0.0) + _f(l["stunden"])
    ist_akt = {k: v / 3600 for k, v in timer.per_activity(db, jid, only_open=False).items()}
    return dict(plan=dict(stunden=p["stunden"], km=_f(d.get("fahrt_km")), fahrt=p["fahrt"],
                          material=p["material"] + p["material_intern"], intern=intern, preis=p["gesamt"],
                          kosten=plan_kosten, rest=p["gesamt"] - plan_kosten, lohn=p["stundenlohn"]),
                ist=dict(stunden=std, km=km, fahrt=fahrt, material=mat, intern=intern, preis=preis, kosten=kosten,
                         rest=preis - kosten, lohn=(preis - kosten) / std if std and preis else None),
                quelle=quelle, plan_akt=plan_akt, ist_akt=ist_akt)


# ---------------------------------------------------------------- Datenbank
def load(db, cid):
    r = db.one("SELECT * FROM calculations WHERE id=?", (cid,))
    if not r:
        return None
    d = upgrade(json.loads(r["daten"] or "{}"))
    d["_id"], d["_name"], d["_job"] = r["id"], r["name"], r["job_id"]
    return d


def save(db, data, cid=None, name="", job_id=None, vorlage=1):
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


# ---------------------------------------------------------------- kleine Helfer
def _money(v=0.0, maxv=1e7, suffix=" €"):
    s = QDoubleSpinBox()
    s.setRange(0, maxv)
    s.setDecimals(2)
    s.setSuffix(suffix)
    s.setGroupSeparatorShown(True)
    s.setValue(_f(v))
    s.setMaximumWidth(150)
    return s


def _hint(text):
    h = QLabel(text)
    h.setObjectName("hint")
    h.setWordWrap(True)
    return h


def _table(cols, stretch=0):
    t = QTableWidget(0, len(cols))
    t.setHorizontalHeaderLabels(cols)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(36)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.Stretch)
    return t


def _num(it):
    if it is None:
        return 0.0
    t = it.text().replace("€", "").replace(" ", "").strip()
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return _f(t)


# ---------------------------------------------------------------- Reiter „Grunddaten“
class GrunddatenPage(QScrollArea):
    def __init__(self, main, on_change=None):
        super().__init__()
        self.main, self.db, self.on_change = main, main.db, on_change
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 8, 8, 8)
        self.g = grund(self.db)
        self._loading = True

        gb = QGroupBox("1 · Stundensätze pro Tätigkeit")
        gl = QVBoxLayout(gb)
        gl.addWidget(_hint("Was eine Stunde je Tätigkeit kostet. Wird in Kalkulationen vorgeschlagen und vom Timer im "
                           "Auftrag verwendet (Wert der Arbeit). Der erste Eintrag ist der Standard-Satz."))
        self.rt = _table(["Tätigkeit", "Stundensatz (€)"])
        self.rt.setColumnWidth(1, 150)
        self.rt.setMaximumHeight(220)
        gl.addWidget(self.rt)
        rb = QHBoxLayout()
        for text, fn in (("+ Tätigkeit", self.add_rate), ("Entfernen", self.del_rate)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            rb.addWidget(b)
        rb.addStretch()
        gl.addLayout(rb)
        lay.addWidget(gb)

        gb = QGroupBox("2 · Equipment – Abnutzung pro Einsatz")
        gl = QVBoxLayout(gb)
        gl.addWidget(_hint("Werte kommen aus dem Bereich Equipment. Abnutzung pro Einsatz = Wert ÷ Nutzungsdauer ÷ "
                           "Einsätze pro Jahr. Nutzungsdauer und Einsätze kannst du je Gerät anpassen. In der "
                           "Kalkulation hakst du an, was du mitnimmst."))
        er = QHBoxLayout()
        er.addWidget(QLabel("Einsätze pro Jahr (Standard):"))
        self.eins = QDoubleSpinBox()
        self.eins.setRange(1, 1000)
        self.eins.setDecimals(0)
        self.eins.setValue(_f(self.g["einsaetze_jahr"], 40))
        self.eins.setMaximumWidth(100)
        self.eins.valueChanged.connect(self.save)
        er.addWidget(self.eins)
        er.addStretch()
        gl.addLayout(er)
        self.et = _table(["Gerät", "Wert", "Nutzungsdauer (Jahre)", "Einsätze / Jahr", "Abnutzung pro Einsatz"])
        for c, w in ((1, 110), (2, 160), (3, 120), (4, 160)):
            self.et.setColumnWidth(c, w)
        self.et.setMinimumHeight(180)
        gl.addWidget(self.et)
        lay.addWidget(gb)

        gb = QGroupBox("3 · Fixkosten")
        f = QFormLayout(gb)
        self.fix = _money(self.g["fixkosten_jahr"])
        self.fix.valueChanged.connect(self.save)
        fr = QHBoxLayout()
        fr.addWidget(self.fix)
        sug = self._fix_suggestion()
        if sug:
            b = QPushButton(f"Vorschlag aus den Buchungen {datetime.now().year - 1}: {eur(sug)}")
            b.clicked.connect(lambda: self.fix.setValue(sug))
            fr.addWidget(b)
        fr.addStretch()
        f.addRow("Fixkosten pro Jahr", fr)
        f.addRow("", _hint("Versicherung, Software, Website, SVS … – alles, was unabhängig von einzelnen Aufträgen "
                           "anfällt (ohne Equipment-Käufe, die stecken in der Abnutzung)."))
        self.auftr = QDoubleSpinBox()
        self.auftr.setRange(1, 2000)
        self.auftr.setDecimals(0)
        self.auftr.setValue(_f(self.g["auftraege_jahr"], 40))
        self.auftr.setMaximumWidth(100)
        self.auftr.valueChanged.connect(self.save)
        ar = QHBoxLayout()
        ar.addWidget(self.auftr)
        n = self._jobs_last_year()
        if n:
            b = QPushButton(f"Vorschlag: {n} (Aufträge {datetime.now().year - 1})")
            b.clicked.connect(lambda: self.auftr.setValue(n))
            ar.addWidget(b)
        ar.addStretch()
        f.addRow("Aufträge pro Jahr", ar)
        self.fix_lbl = QLabel()
        f.addRow("Fixkosten-Anteil pro Auftrag", self.fix_lbl)
        lay.addWidget(gb)

        gb = QGroupBox("4 · Preis")
        f = QFormLayout(gb)
        self.auf = QDoubleSpinBox()
        self.auf.setRange(-50, 300)
        self.auf.setSuffix(" %")
        self.auf.setValue(_f(self.g["aufschlag"]))
        self.auf.setMaximumWidth(120)
        self.auf.valueChanged.connect(self.save)
        f.addRow("Standard-Aufschlag (Gewinn/Risiko)", self.auf)
        self.km = _money(_f(self.db.setting("km_satz_kunde", "0.50"), 0.5), 10, " € / km")
        self.km.valueChanged.connect(lambda v: (self.db.set_setting("km_satz_kunde", f"{v:.2f}"), self.changed()))
        f.addRow("km-Satz für Kunden", self.km)
        self.gewinn = _money(_f(self.g.get("wunschgewinn"), 30000))
        self.gewinn.valueChanged.connect(self.save)
        f.addRow("Gewünschter Gewinn pro Jahr", self.gewinn)
        self.std_w = QDoubleSpinBox()
        self.std_w.setRange(1, 3000)
        self.std_w.setDecimals(0)
        self.std_w.setSuffix(" Std")
        self.std_w.setValue(_f(self.g.get("stunden_jahr"), 800))
        self.std_w.setMaximumWidth(140)
        self.std_w.valueChanged.connect(self.save)
        f.addRow("Verrechenbare Stunden pro Jahr", self.std_w)
        self.min_lbl = QLabel()
        self.min_lbl.setWordWrap(True)
        self.min_lbl.setTextFormat(Qt.RichText)
        f.addRow("→ Mindest-Stundensatz", self.min_lbl)
        lay.addWidget(gb)
        lay.addStretch()
        self.rt.itemChanged.connect(lambda *_: self.save())
        self.et.itemChanged.connect(lambda *_: self.save())
        self.fill()
        self._loading = False
        self.update_labels()

    def _fix_suggestion(self):
        try:
            y = datetime.now().year - 1
            rows = [b for b in self.db.bookings(year=y) if b["art"] == "A" and
                    not self.db.is_equipment_category(b["kategorie_id"]) and
                    not (b["kat_name"] or "").lower().startswith(("privat", "abschreibung"))]
            return round(sum(self.db.steuerlich(b) for b in rows), 0)
        except Exception:  # noqa: BLE001
            return 0

    def _jobs_last_year(self):
        try:
            return len(self.db.jobs(datetime.now().year - 1))
        except Exception:  # noqa: BLE001
            return 0

    def fill(self):
        self._loading = True
        self.g = grund(self.db)
        self.rt.setRowCount(0)
        for t in self.g["taetigkeiten"]:
            self._rate_row(t["name"], t["satz"])
        self.et.setRowCount(0)
        for e in equipment_list(self.db, self.g):
            r = self.et.rowCount()
            self.et.insertRow(r)
            it = QTableWidgetItem(e["name"])
            it.setData(Qt.UserRole, e["id"])
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.et.setItem(r, 0, it)
            w = QTableWidgetItem(eur(e["wert"]))
            w.setFlags(Qt.ItemIsEnabled)
            self.et.setItem(r, 1, w)
            self.et.setItem(r, 2, QTableWidgetItem(f"{e['jahre']:g}"))
            self.et.setItem(r, 3, QTableWidgetItem(f"{e['einsaetze']:g}"))
            p = QTableWidgetItem(eur(e["pro_einsatz"]))
            p.setFlags(Qt.ItemIsEnabled)
            self.et.setItem(r, 4, p)
        if not self.et.rowCount():
            self.et.insertRow(0)
            it = QTableWidgetItem("Noch kein Equipment erfasst (Bereich Equipment)")
            it.setFlags(Qt.ItemIsEnabled)
            self.et.setItem(0, 0, it)
        self._loading = False

    def _rate_row(self, name="", satz=0.0):
        r = self.rt.rowCount()
        self.rt.insertRow(r)
        self.rt.setItem(r, 0, QTableWidgetItem(name))
        self.rt.setItem(r, 1, QTableWidgetItem(eur(_f(satz), False)))

    def add_rate(self):
        self._rate_row("Neue Tätigkeit", stundensatz(self.db) or 60)
        self.save()
        self.rt.editItem(self.rt.item(self.rt.rowCount() - 1, 0))

    def del_rate(self):
        r = self.rt.currentRow()
        if r >= 0 and self.rt.rowCount() > 1:
            self.rt.removeRow(r)
            self.save()

    def save(self, *_):
        if self._loading:
            return
        g = self.g
        g["taetigkeiten"] = []
        for r in range(self.rt.rowCount()):
            n = (self.rt.item(r, 0).text() if self.rt.item(r, 0) else "").strip()
            if n:
                g["taetigkeiten"].append({"name": n, "satz": _num(self.rt.item(r, 1))})
        for r in range(self.et.rowCount()):
            it = self.et.item(r, 0)
            if it and it.data(Qt.UserRole):
                g["equipment"][str(it.data(Qt.UserRole))] = {"jahre": _num(self.et.item(r, 2)) or 5,
                                                             "einsaetze": _num(self.et.item(r, 3)) or 40}
        g["einsaetze_jahr"] = self.eins.value()
        g["fixkosten_jahr"] = self.fix.value()
        g["auftraege_jahr"] = self.auftr.value()
        g["aufschlag"] = self.auf.value()
        g["wunschgewinn"] = self.gewinn.value()
        g["stunden_jahr"] = self.std_w.value()
        save_grund(self.db, g)
        self._loading = True
        for e in equipment_list(self.db, g):
            for r in range(self.et.rowCount()):
                it = self.et.item(r, 0)
                if it and it.data(Qt.UserRole) == e["id"] and self.et.item(r, 4):
                    self.et.item(r, 4).setText(eur(e["pro_einsatz"]))
        self._loading = False
        self.update_labels()
        self.changed()

    def changed(self):
        if self.on_change:
            self.on_change()

    def update_labels(self):
        self.fix_lbl.setText(f"<b>{eur(fix_anteil(self.g))}</b>")
        abn_year = sum(e["wert"] / e["jahre"] for e in equipment_list(self.db, self.g) if e["wert"])
        need = self.gewinn.value() + self.fix.value() + abn_year
        rate = need / self.std_w.value() if self.std_w.value() else 0
        self.min_lbl.setText(f"<b style='font-size:15px'>{eur(rate)}</b> pro Stunde &nbsp;"
                             f"<span style='color:#6b7280'>= (Gewinn + Fixkosten + Abnutzung {eur(abn_year)}/Jahr) ÷ "
                             f"verrechenbare Stunden</span>")


# ---------------------------------------------------------------- Kalkulations-Editor
class CalcEditor(QWidget):
    changed = Signal()

    def __init__(self, main, parent=None):
        super().__init__(parent)
        self.main, self.db = main, main.db
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)

        g1 = QGroupBox("Leistungen")
        l1 = QVBoxLayout(g1)
        self.lt = _table(["Tätigkeit", "Stunden", "Stundensatz", "Summe"])
        for c, w in ((1, 80), (2, 110), (3, 110)):
            self.lt.setColumnWidth(c, w)
        self.lt.itemChanged.connect(self._edited)
        l1.addWidget(self.lt)
        b = QHBoxLayout()
        self.add_l = QToolButton()
        self.add_l.setText("+ Leistung ▾")
        self.add_l.setPopupMode(QToolButton.InstantPopup)
        self.lmenu = QMenu(self.add_l)
        self.lmenu.aboutToShow.connect(self._fill_lmenu)
        self.add_l.setMenu(self.lmenu)
        b.addWidget(self.add_l)
        rm = QPushButton("Entfernen")
        rm.clicked.connect(lambda: self._remove(self.lt))
        b.addWidget(rm)
        b.addStretch()
        l1.addLayout(b)
        grid.addWidget(g1, 0, 0)

        g2 = QGroupBox("Equipment (Abnutzung)")
        l2 = QVBoxLayout(g2)
        self.eq = QListWidget()
        self.eq.itemChanged.connect(self._edited)
        l2.addWidget(self.eq)
        l2.addWidget(_hint("Anhaken, was du für diesen Auftrag brauchst."))
        grid.addWidget(g2, 0, 1)

        g3 = QGroupBox("Material && Sonstiges")
        l3 = QVBoxLayout(g3)
        self.mt = _table(["Beschreibung", "Betrag", "intern"])
        self.mt.setColumnWidth(1, 110)
        self.mt.setColumnWidth(2, 60)
        self.mt.itemChanged.connect(self._edited)
        l3.addWidget(self.mt)
        b = QHBoxLayout()
        a = QPushButton("+ Material")
        a.clicked.connect(lambda: self._mat_row("", 0, False, edit=True))
        rm = QPushButton("Entfernen")
        rm.clicked.connect(lambda: self._remove(self.mt))
        b.addWidget(a)
        b.addWidget(rm)
        b.addStretch()
        l3.addLayout(b)
        grid.addWidget(g3, 1, 0)

        g4 = QGroupBox("Fahrt && Preis")
        f4 = QFormLayout(g4)
        self.km = QDoubleSpinBox()
        self.km.setRange(0, 100000)
        self.km.setDecimals(0)
        self.km.setSuffix(" km")
        self.km.setMaximumWidth(120)
        self.km.valueChanged.connect(self._edited)
        f4.addRow("Fahrt (hin/zurück)", self.km)
        self.fixc = QCheckBox("Fixkosten-Anteil einrechnen")
        self.fixc.toggled.connect(self._edited)
        f4.addRow("", self.fixc)
        self.auf = QDoubleSpinBox()
        self.auf.setRange(-50, 300)
        self.auf.setSuffix(" %")
        self.auf.setMaximumWidth(110)
        self.auf.valueChanged.connect(self._edited)
        f4.addRow("Aufschlag", self.auf)
        self.rab = QDoubleSpinBox()
        self.rab.setRange(0, 100)
        self.rab.setSuffix(" %")
        self.rab.setMaximumWidth(110)
        self.rab.valueChanged.connect(self._edited)
        f4.addRow("Rabatt", self.rab)
        grid.addWidget(g4, 1, 1)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        lay.addLayout(grid, 1)

        self.res = QLabel()
        self.res.setObjectName("infoCard")
        self.res.setTextFormat(Qt.RichText)
        self.res.setWordWrap(True)
        self.res.setMargin(12)
        lay.addWidget(self.res)

    def _fill_lmenu(self):
        self.lmenu.clear()
        for n, s in rates(self.db).items():
            self.lmenu.addAction(f"{n}  ({eur(s)}/Std)", lambda n=n, s=s: self._lei_row(n, 1, s, edit=True))
        self.lmenu.addSeparator()
        self.lmenu.addAction("Andere …", lambda: self._lei_row("", 1, stundensatz(self.db), edit=True))

    def set_data(self, d):
        self._loading = True
        data = upgrade(d or empty())
        g = grund(self.db)
        self.lt.setRowCount(0)
        for l in data["leistungen"]:
            self._lei_row(l["taetigkeit"], l["stunden"], l["satz"])
        self.eq.clear()
        for e in equipment_list(self.db, g):
            it = QListWidgetItem(f"{e['name']}  ·  {eur(e['pro_einsatz'])}")
            it.setData(Qt.UserRole, e["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if e["id"] in data["equipment"] else Qt.Unchecked)
            self.eq.addItem(it)
        if not self.eq.count():
            self.eq.addItem("Noch kein Equipment erfasst")
        self.mt.setRowCount(0)
        for m in data["material"]:
            self._mat_row(m["text"], m["betrag"], m.get("intern"))
        self.km.setValue(_f(data.get("fahrt_km")))
        self.fixc.setChecked(bool(data.get("fixkosten")))
        self.auf.setValue(_f(data["aufschlag"]) if data.get("aufschlag") is not None else _f(g["aufschlag"]))
        self.rab.setValue(_f(data.get("rabatt")))
        self._loading = False
        self.update_result()

    def collect(self):
        d = empty()
        for r in range(self.lt.rowCount()):
            n = (self.lt.item(r, 0).text() if self.lt.item(r, 0) else "").strip()
            d["leistungen"].append({"taetigkeit": n or "Arbeitszeit", "stunden": _num(self.lt.item(r, 1)),
                                    "satz": _num(self.lt.item(r, 2))})
        for i in range(self.eq.count()):
            it = self.eq.item(i)
            if it.data(Qt.UserRole) and it.checkState() == Qt.Checked:
                d["equipment"].append(it.data(Qt.UserRole))
        for r in range(self.mt.rowCount()):
            chk = self.mt.item(r, 2)
            d["material"].append({"text": (self.mt.item(r, 0).text() if self.mt.item(r, 0) else "").strip(),
                                  "betrag": _num(self.mt.item(r, 1)),
                                  "intern": bool(chk and chk.checkState() == Qt.Checked)})
        d["fahrt_km"] = self.km.value()
        d["fixkosten"] = self.fixc.isChecked()
        d["aufschlag"] = self.auf.value()
        d["rabatt"] = self.rab.value()
        return d

    def _lei_row(self, name, std, satz, edit=False):
        was, self._loading = self._loading, True
        r = self.lt.rowCount()
        self.lt.insertRow(r)
        self.lt.setItem(r, 0, QTableWidgetItem(name))
        self.lt.setItem(r, 1, QTableWidgetItem(f"{_f(std):g}".replace(".", ",")))
        self.lt.setItem(r, 2, QTableWidgetItem(eur(_f(satz), False)))
        s = QTableWidgetItem("")
        s.setFlags(Qt.ItemIsEnabled)
        s.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lt.setItem(r, 3, s)
        self._loading = was
        if edit:
            self._edited()
            self.lt.editItem(self.lt.item(r, 1 if name else 0))

    def _mat_row(self, text, betrag, intern, edit=False):
        was, self._loading = self._loading, True
        r = self.mt.rowCount()
        self.mt.insertRow(r)
        self.mt.setItem(r, 0, QTableWidgetItem(text))
        self.mt.setItem(r, 1, QTableWidgetItem(eur(_f(betrag), False)))
        c = QTableWidgetItem("")
        c.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
        c.setCheckState(Qt.Checked if intern else Qt.Unchecked)
        c.setToolTip("Interner Posten – der Kunde sieht ihn nie als eigene Zeile")
        self.mt.setItem(r, 2, c)
        self._loading = was
        if edit:
            self._edited()
            self.mt.editItem(self.mt.item(r, 0))

    def _remove(self, t):
        rows = sorted({i.row() for i in t.selectedIndexes()}, reverse=True) or (
            [t.currentRow()] if t.currentRow() >= 0 else [])
        for r in rows:
            t.removeRow(r)
        self._edited()

    def _edited(self, *_):
        if self._loading:
            return
        self.update_result()
        self.changed.emit()

    def update_result(self):
        d = self.collect()
        t = totals(self.db, d)
        was, self._loading = self._loading, True
        for r, l in enumerate(d["leistungen"]):
            if self.lt.item(r, 3):
                self.lt.item(r, 3).setText(eur(l["stunden"] * l["satz"]))
        self._loading = was
        rows = [("Leistungen", t["arbeit"], f"{t['stunden']:g} Std".replace(".", ",")),
                ("Fahrt", t["fahrt"], f"{_f(d['fahrt_km']):g} km × {eur(t['km_satz'])}"),
                ("Material", t["material"], ""),
                ("Material (intern)", t["material_intern"], "intern"),
                ("Equipment-Abnutzung", t["abnutzung"], "intern"),
                ("Fixkosten-Anteil", t["fix"], "intern"),
                (f"Aufschlag {t['aufschlag_p']:g} %", t["aufschlag"], ""),
                ("Rabatt", -t["rabatt"], "")]
        body = "".join(f"<tr><td>{n}</td><td align='right'>&nbsp;&nbsp;{eur(v)}</td>"
                       f"<td style='color:#6b7280'>&nbsp; {x}</td></tr>" for n, v, x in rows if abs(v) >= 0.005)
        sl = t["stundenlohn"]
        satz = mindest_satz(self.db)
        warn = (f"<br><span style='color:#b91c1c'>" + img("warnung", "#b91c1c") + f"&nbsp; Stundenlohn unter deinem Mindest-Stundensatz ({eur(satz)}, "
                f"siehe Grunddaten).</span>" if sl is not None and satz and sl < satz - 0.5 else "")
        self.res.setText(
            f"<table cellspacing='0' cellpadding='1'>{body}</table>"
            f"<div style='margin-top:6px'>Selbstkosten {eur(t['selbstkosten'])}"
            + (f" · effektiver Stundenlohn <b>{eur(sl)}</b>" if sl is not None else "") + "</div>"
            f"<div style='font-size:17px; margin-top:4px'><b>Preis für den Kunden: {eur(t['gesamt'])}</b></div>"
            + warn)


# ---------------------------------------------------------------- Nachkalkulation (Anzeige)
class ComparePage(QWidget):
    """Kalkulation mit einem Auftrag vergleichen: geplant / tatsächlich / Unterschied."""

    def __init__(self, page):
        super().__init__()
        self.page, self.main, self.db = page, page.main, page.db
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        r = QHBoxLayout()
        r.addWidget(QLabel("Vergleichen mit Auftrag"))
        self.job = QComboBox()
        self.job.setMinimumWidth(340)
        self.job.currentIndexChanged.connect(self._picked)
        r.addWidget(self.job)
        self.b_open = QPushButton("Auftrag öffnen")
        self.b_open.clicked.connect(lambda: self.main.open_item("job", self.job.currentData(), self))
        r.addWidget(self.b_open)
        r.addStretch()
        lay.addLayout(r)
        self.info = _hint("Wähl einen Auftrag aus. Quittly vergleicht die Kalkulation dann mit den erfassten Zeiten, "
                          "Fahrten, Ausgaben und Rechnungen dieses Auftrags.")
        lay.addWidget(self.info)
        self.t = _table(["", "Geplant", "Tatsächlich", "Unterschied"])
        for c in (1, 2, 3):
            self.t.setColumnWidth(c, 150)
        self.t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t.setSelectionMode(QAbstractItemView.NoSelection)
        self.t.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.t, 1)
        self.res = QLabel()
        self.res.setObjectName("infoCard")
        self.res.setWordWrap(True)
        self.res.setTextFormat(Qt.RichText)
        self.res.setMargin(12)
        lay.addWidget(self.res)

    def fill(self, jid):
        """Auftragsliste neu füllen (neueste zuerst) und den gemerkten Auftrag wählen."""
        self._loading = True
        self.job.clear()
        self.job.addItem("— Auftrag wählen —", None)
        for j in self.db.jobs():
            self.job.addItem(f"{iso_to_de(j['datum']) + ' · ' if j['datum'] else ''}{j['titel'] or '(ohne Titel)'}", j["id"])
        self.job.setCurrentIndex(max(self.job.findData(jid), 0) if jid else 0)
        self._loading = False
        self.show_result()

    def _picked(self, *_):
        if self._loading or not self.page.cur:
            return
        self.db.run("UPDATE calculations SET job_id=? WHERE id=?", (self.job.currentData(), self.page.cur))
        self.show_result()

    def _row(self, name, plan, ist, fmt, mehr_gut=False, bold=False, indent=False):
        r = self.t.rowCount()
        self.t.insertRow(r)
        diff = None if plan is None or ist is None else ist - plan
        vals = [("      " if indent else "") + name, fmt(plan) if plan is not None else "–",
                fmt(ist) if ist is not None else "–",
                "" if diff is None or abs(diff) < 0.005 else ("+" if diff > 0 else "−") + fmt(abs(diff))]
        for c, v in enumerate(vals):
            it = QTableWidgetItem(v)
            if c:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if bold:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            if indent:
                it.setForeground(QColor(T.d("#6b7280")))
            if c == 3 and v and mehr_gut is not None:
                gut = (diff > 0) == mehr_gut
                it.setForeground(QColor("#4ade80" if gut and T.dark() else "#15803d" if gut else
                                        "#f87171" if T.dark() else "#b91c1c"))
            self.t.setItem(r, c, it)

    def show_result(self):
        jid = self.job.currentData()
        self.b_open.setEnabled(bool(jid))
        self.info.setVisible(not jid)
        self.t.setVisible(bool(jid))
        self.res.setVisible(bool(jid))
        self.t.setRowCount(0)
        if not jid:
            return
        c = compare(self.db, self.page.ed.collect(), jid)
        p, i = c["plan"], c["ist"]

        def std(v):
            return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " Std"

        def km(v):
            return f"{v:g} km".replace(".", ",")
        self._row("Arbeitszeit", p["stunden"], i["stunden"], std, bold=True)
        for a in list(c["plan_akt"]) + [x for x in c["ist_akt"] if x not in c["plan_akt"]]:
            self._row(a, c["plan_akt"].get(a, 0.0), c["ist_akt"].get(a, 0.0), std, indent=True)
        self._row("Gefahrene Kilometer", p["km"], i["km"], km)
        self._row("Fahrtkosten", p["fahrt"], i["fahrt"], eur)
        self._row("Material & Ausgaben", p["material"], i["material"], eur)
        self._row("Abnutzung + Fixkosten (Schätzung)", p["intern"], i["intern"], eur, mehr_gut=None)
        self._row("Kosten gesamt", p["kosten"], i["kosten"], eur, bold=True)
        self._row(f"Preis ({c['quelle']})", p["preis"], i["preis"], eur, True, bold=True)
        self._row("Bleibt für deine Arbeit", p["rest"], i["rest"] if i["preis"] else None, eur, True, bold=True)
        self._row("Stundenlohn", p["lohn"], i["lohn"], eur, True, bold=True)
        if not i["stunden"]:
            txt = "Für diesen Auftrag sind noch keine Zeiten erfasst (Auftrag → Zeiten) – deshalb gibt es keinen Stundenlohn."
        elif not i["preis"]:
            txt = "Noch nichts verrechnet – der tatsächliche Stundenlohn erscheint mit der Rechnung oder dem Angebot."
        else:
            satz = mindest_satz(self.db)
            txt = f"Tatsächlicher Stundenlohn <b>{eur(i['lohn'])}</b>"
            if p["lohn"] is not None:
                txt += f" statt geplant {eur(p['lohn'])}"
            txt += f". Dein Mindest-Stundensatz laut Grunddaten: {eur(satz)}."
            if i["stunden"] > p["stunden"] * 1.1 and p["stunden"]:
                txt += f"<br>Du hast {std(i['stunden'] - p['stunden'])} länger gebraucht als kalkuliert."
        self.res.setText(txt)


# ---------------------------------------------------------------- Reiter „Kalkulationen“
class KalkulationPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main, self.db = main, main.db
        self.cur = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        nb = QPushButton("+ Neue Kalkulation")
        nb.setObjectName("primary")
        nb.clicked.connect(self.new)
        ll.addWidget(nb)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.load_current)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.menu)
        ll.addWidget(self.list, 1)
        ll.addWidget(_hint("Rechtsklick: umbenennen, duplizieren, löschen"))
        split.addWidget(left)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(10, 0, 0, 0)
        top = QHBoxLayout()
        self.title = QLabel()
        self.title.setStyleSheet("font-size:16px; font-weight:600")
        top.addWidget(self.title, 1)
        self.b_prod = QPushButton("→ Als Produkt speichern …")
        self.b_prod.clicked.connect(self.to_product)
        top.addWidget(self.b_prod)
        self.b_ang = QToolButton()
        self.b_ang.setText("→ Angebot ▾")
        self.b_re = QToolButton()
        self.b_re.setText("→ Rechnung ▾")
        for b, typ in ((self.b_ang, "Angebot"), (self.b_re, "Rechnung")):
            b.setPopupMode(QToolButton.InstantPopup)
            m = QMenu(b)
            for mode, label in (("pauschal", "Pauschal (eine Position)"), ("vereinfacht", "Vereinfacht (nach Art)"),
                                ("detailliert", "Detailliert (jede Leistung)")):
                m.addAction(label, lambda mo=mode, t=typ: self.transfer(t, mo))
            b.setMenu(m)
            top.addWidget(b)
        rl.addLayout(top)
        self.ed = CalcEditor(main)
        self.ed.changed.connect(self.autosave)
        self.sub = QTabWidget()
        self.sub.addTab(self.ed, "Kalkulation")
        self.cmp = ComparePage(self)
        self.sub.addTab(self.cmp, "Nachkalkulation")
        self.sub.currentChanged.connect(lambda i: i == 1 and self.cmp.show_result())
        rl.addWidget(self.sub, 1)
        self.empty = QLabel("Noch keine Kalkulation – „+ Neue Kalkulation“ legt eine an (z. B. „Hochzeit ganztags“). "
                            "Trag vorher unter Grunddaten deine Stundensätze ein.")
        self.empty.setObjectName("hint")
        self.empty.setWordWrap(True)
        rl.addWidget(self.empty)
        rl.addStretch()
        split.addWidget(right)
        split.setSizes([240, 1000])
        lay.addWidget(split)

    def refresh(self):
        cur = self.cur
        self.list.blockSignals(True)
        self.list.clear()
        for t in templates(self.db):
            d = upgrade(json.loads(t["daten"] or "{}"))
            it = QListWidgetItem(f"{t['name'] or '(ohne Name)'}\n{eur(totals(self.db, d)['gesamt'])}")
            it.setData(Qt.UserRole, t["id"])
            self.list.addItem(it)
        self.list.blockSignals(False)
        ids = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        has = bool(ids)
        for w in (self.sub, self.b_prod, self.b_ang, self.b_re, self.title):
            w.setVisible(has)
        self.empty.setVisible(not has)
        if has:
            self.list.setCurrentRow(ids.index(cur) if cur in ids else 0)
            self.load_current(self.list.currentRow())

    def load_current(self, row):
        it = self.list.item(row)
        if not it:
            return
        self.cur = it.data(Qt.UserRole)
        d = load(self.db, self.cur)
        self.title.setText(d["_name"])
        self.ed.set_data(d)
        self.cmp.fill(d["_job"])

    def autosave(self):
        if self.cur:
            d = self.ed.collect()
            save(self.db, d, self.cur)
            it = self.list.currentItem()
            if it:
                it.setText(f"{self.title.text()}\n{eur(totals(self.db, d)['gesamt'])}")

    def new(self):
        name, ok = QInputDialog.getText(self, "Neue Kalkulation", "Name (z. B. Hochzeit ganztags):")
        if not ok or not name.strip():
            return
        d = empty()
        for n, s in list(rates(self.db).items())[:2]:
            d["leistungen"].append({"taetigkeit": n, "stunden": 1, "satz": s})
        self.cur = save(self.db, d, name=name.strip())
        self.refresh()

    def menu(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        self.list.setCurrentItem(it)
        m = QMenu(self)
        m.addAction("Umbenennen …", self.rename)
        m.addAction("Duplizieren", self.duplicate)
        m.addSeparator()
        m.addAction("Löschen", self.delete)
        m.exec(self.list.viewport().mapToGlobal(pos))

    def rename(self):
        d = load(self.db, self.cur)
        name, ok = QInputDialog.getText(self, "Umbenennen", "Name:", text=d["_name"])
        if ok and name.strip():
            self.db.run("UPDATE calculations SET name=? WHERE id=?", (name.strip(), self.cur))
            self.refresh()

    def duplicate(self):
        d = load(self.db, self.cur)
        self.cur = save(self.db, d, name=d["_name"] + " (Kopie)")
        self.refresh()

    def delete(self):
        if QMessageBox.question(self, "Löschen?", "Diese Kalkulation löschen?") == QMessageBox.Yes:
            self.db.run("DELETE FROM calculations WHERE id=?", (self.cur,))
            self.cur = None
            self.refresh()

    def to_product(self):
        d = self.ed.collect()
        t = totals(self.db, d)
        name, ok = QInputDialog.getText(self, "Als Produkt speichern", "Name des Produkts:", text=self.title.text())
        if not ok or not name.strip():
            return
        details = ", ".join(l["taetigkeit"] for l in d["leistungen"])[:160]
        ex = self.db.one("SELECT id FROM products WHERE name=?", (name.strip(),))
        if ex:
            if QMessageBox.question(self, "Produkt gibt es schon", f"„{name.strip()}“ gibt es schon – Preis auf "
                                    f"{eur(t['gesamt'])} aktualisieren?") != QMessageBox.Yes:
                return
            self.db.run("UPDATE products SET preis=?, details=? WHERE id=?", (t["gesamt"], details, ex["id"]))
        else:
            self.db.run("INSERT INTO products(name, details, einheit, preis) VALUES(?,?,?,?)",
                        (name.strip(), details, "Pauschal", t["gesamt"]))
        self.main.statusBar().showMessage(f"Produkt „{name.strip()}“ gespeichert ({eur(t['gesamt'])})", 6000)
        self.main.changed()

    def transfer(self, typ, mode):
        from . import dialogs as D
        items = to_items(self.db, self.ed.collect(), mode, self.title.text())
        D.DocumentDialog(self.db, typ, None, self, preset={"items": items, "betreff": self.title.text()}).exec()
        self.main.changed()
