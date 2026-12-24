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
import re
from datetime import date, datetime, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea, QSplitter, QTableWidget,
                               QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from . import theme as T
from .hilfe import InfoBox, mit_i
from .icons import img
from .core import amp, eur, iso_to_de, summe, zeile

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
    if "wunsch" not in g:                   # bis 0.17: „gewünschter Gewinn“ und „verrechenbare Stunden“ pro Jahr
        gew, std, auf = _f(g.get("wunschgewinn"), 30000), _f(g.get("stunden_jahr"), 800), max(_f(g["auftraege_jahr"], 40), 1)
        eigene = std > 0 and (gew, std) != (30000, 800)
        je = round(std / auf, 1) if eigene else 10
        g["wunsch"] = round(gew / std, 2) if eigene else 35
        g["std_ort"] = round(je * 0.4, 1) if eigene else 4
        g["std_rest"] = round(je - g["std_ort"], 1) if eigene else 6
    g.setdefault("wunsch_art", "stunde")    # oder „monat“
    return g


def bedarf(db, g=None):
    """Was muss eine Stunde mindestens bringen? Alles pro Arbeitsstunde, dazu umgelegt auf die Zeit vor Ort."""
    g = g or grund(db)
    ort, rest = _f(g["std_ort"]), _f(g["std_rest"])
    je = ort + rest
    std = max(_f(g["auftraege_jahr"]), 0) * je
    abn = sum(e["wert"] / e["jahre"] for e in equipment_list(db, g) if e["wert"])
    if not std:
        return None
    bleibt = _f(g["wunsch"]) * (12 / std if g["wunsch_art"] == "monat" else 1)
    fix, eq = _f(g["fixkosten_jahr"]) / std, abn / std
    satz = bleibt + fix + eq
    return dict(bleibt=bleibt, fix=fix, equipment=eq, satz=satz, ort=satz * je / ort if ort else None, stunden=std,
                equipment_jahr=abn, je=je)


# ---------------------------------------------------------------- Vorschläge aus den eigenen Daten (nur auf Klick)
def _vor_12_monaten():
    h = date.today()
    return (h.replace(year=h.year - 1) if (h.month, h.day) != (2, 29) else h - timedelta(days=366)).isoformat()


def fixkosten_aus_buchungen(db, nur_markierte=True):
    """[(Beschreibung, pro Jahr, Buchungen)] der letzten 12 Monate. Monatliche Kosten, die erst später begonnen haben,
    werden auf ein ganzes Jahr hochgerechnet."""
    ab, heute = _vor_12_monaten(), date.today()
    with db.only_business():
        rows = [b for b in db.bookings("A") if ab < (b["datum"] or "") <= heute.isoformat()
                and not (b["kat_name"] or "").startswith(("Privat", "Storno", "Abschreibung"))
                and not db.is_equipment_category(b["kategorie_id"])]
    grp = {}
    for b in rows:
        if nur_markierte and not b["fixkosten"]:
            continue
        grp.setdefault((b["beschreibung"] or b["kat_name"] or "").strip().lower(), []).append(b)
    out = []
    for bs in grp.values():
        monate = {b["datum"][:7] for b in bs}
        if not nur_markierte:                   # Vorschlag: regelmäßig oder typische Fixkosten, nicht an einem Auftrag
            typisch = (bs[0]["kat_name"] or "").startswith(("Abos", "Sozialversicherung", "Lizenzen", "Miete"))
            if any(b["job_id"] for b in bs) or not (len(monate) >= 3 or typisch):
                continue
        s = sum(db.steuerlich(b) for b in bs)
        if len(monate) >= 3:
            y, m = map(int, min(monate).split("-"))
            seit = min((heute.year - y) * 12 + heute.month - m + 1, 12)
            if seit < 12 and len(monate) >= seit - 1:
                s = s / len(monate) * 12
        out.append((bs[0]["beschreibung"] or bs[0]["kat_name"] or "", round(s, 2), bs))
    return sorted(out, key=lambda x: -x[1])


def auftraege_vorschlag(db):
    ab = _vor_12_monaten()
    with db.only_business():
        return len([j for j in db.jobs() if ab < (j["datum"] or "") <= date.today().isoformat()
                    and "absag" not in (j["status"] or "").lower() and "abgesagt" not in (j["status"] or "").lower()])


_VOR_ORT = ("shooting", "event", "gig", "dreh", "auflegen", "aufbau", "vor ort", "fotografie", "reportage")


def stunden_vorschlag(db):
    """(Ø vor Ort, Ø Rest) pro Auftrag aus der Zeiterfassung der letzten 12 Monate – oder None."""
    ort = rest = 0
    jobs = set()
    erste = next(iter(rates(db)), "").lower()
    for e in db.q("SELECT * FROM time_entries WHERE start>? AND job_id IN (SELECT id FROM jobs)", (_vor_12_monaten(),)):
        t = (e["taetigkeit"] or "").lower()
        jobs.add(e["job_id"])
        if t and (t == erste or any(w in t for w in _VOR_ORT)):
            ort += e["sekunden"]
        else:
            rest += e["sekunden"]
    if not jobs:
        return None
    return round(ort / 3600 / len(jobs), 1), round(rest / 3600 / len(jobs), 1)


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
        wert = _f(db.eq_preis(e))
        out.append(dict(id=e["id"], name=e["name"], wert=wert, jahre=jahre, einsaetze=eins,
                        pro_einsatz=round(wert / jahre / eins, 2) if wert else 0.0))
    return out


def mindest_satz(db, g=None):
    """Was dir pro Arbeitsstunde mindestens bleiben soll (Fixkosten und Abnutzung stehen in der Kalkulation extra)."""
    b = bedarf(db, g)
    return b["bleibt"] if b else 0.0


# ---------------------------------------------------------------- Grundpreis (z. B. 100 € für die 1. Stunde, danach 60 €)
def lbetrag(l):
    """Betrag einer Leistung – mit Grundpreis: Pauschale für die ersten Stunden, der Rest pro Stunde."""
    h, satz, g = _f(l.get("stunden")), _f(l.get("satz")), _f(l.get("grund"))
    if g and h > 0:
        return g + max(h - _f(l.get("inkl"), 1), 0) * satz
    return h * satz


def grund_text(grund_, inkl, satz=None, einheit="Std"):
    t = f"{eur(_f(grund_))} für {_hz(_f(inkl, 1))} {einheit}"
    return t + (f", danach {eur(_f(satz))}/{einheit}" if satz is not None else "")


def grund_positionen(name, details, menge, einheit, satz, grund_, inkl):
    """Zwei nachvollziehbare Rechnungszeilen: Grundpreis und jede weitere Einheit."""
    inkl = _f(inkl, 1)
    out = [dict(beschreibung=name, details="; ".join(x for x in (details, f"Grundpreis inkl. {_hz(inkl)} {einheit}") if x),
                menge=1, einheit="Pauschal", preis=_f(grund_))]
    mehr = round(_f(menge) - inkl, 4)
    if mehr > 0:
        out.append(dict(beschreibung=f"{name} – jede weitere {einheit}", details="", menge=mehr, einheit=einheit, preis=_f(satz)))
    return out


def taetigkeit_info(db, name):
    return next((t for t in grund(db)["taetigkeiten"] if t.get("name") == name), {})


def fix_anteil(g):
    return round(_f(g["fixkosten_jahr"]) / max(_f(g["auftraege_jahr"]), 1), 2)


# ---------------------------------------------------------------- Rechnen
def empty():
    return {"v": 2, "leistungen": [], "equipment": [], "fahrt_km": 0, "material": [], "fixkosten": True, "extra": False,
            "aufschlag": None, "rabatt": 0}


def upgrade(d):
    """Kalkulationen aus 0.16.0 (Zeilen-Format) übernehmen."""
    d = dict(d or {})
    if d.get("v") == 2:
        d.setdefault("extra", True)             # bis 1.0.1 kamen Fixkosten und Abnutzung immer extra dazu – Preise bleiben gleich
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
        n["fixkosten"], n["extra"] = False, True
    return n


def totals(db, d, g=None):
    g = g or grund(db)
    eq = {e["id"]: e for e in equipment_list(db, g)}
    arbeit = sum(lbetrag(l) for l in d["leistungen"])
    stunden = sum(_f(l["stunden"]) for l in d["leistungen"])
    km_satz = _f(db.setting("km_satz_kunde", "0.50"), 0.5)
    fahrt = _f(d.get("fahrt_km")) * km_satz
    mat = sum(_f(m["betrag"]) for m in d["material"] if not m.get("intern"))
    mat_int = sum(_f(m["betrag"]) for m in d["material"] if m.get("intern"))
    abn = sum(eq[i]["pro_einsatz"] for i in d["equipment"] if i in eq)
    fix = fix_anteil(g) if d.get("fixkosten") else 0.0
    intern = abn + fix                          # kostet dich der Auftrag auf jeden Fall …
    if not d.get("extra", True):                # … steckt aber schon im Stundensatz und darf den Preis nicht noch einmal erhöhen
        abn = fix = 0.0
    basis = arbeit + fahrt + mat + mat_int + abn + fix
    auf_p = _f(d.get("aufschlag") if d.get("aufschlag") is not None else g["aufschlag"])
    auf = basis * auf_p / 100
    brutto = round(basis + auf, 2)
    rab = round(brutto * _f(d.get("rabatt")) / 100, 2)
    gesamt = round(brutto - rab, 2)
    kosten = fahrt + mat + mat_int + intern
    return dict(arbeit=arbeit, stunden=stunden, fahrt=fahrt, km_satz=km_satz, material=mat, material_intern=mat_int,
                abnutzung=abn, fix=fix, intern=intern, basis=basis, aufschlag=auf, aufschlag_p=auf_p, rabatt=rab, gesamt=gesamt,
                selbstkosten=round(kosten, 2), stundenlohn=(gesamt - kosten) / stunden if stunden else None)


def to_items(db, d, mode="vereinfacht", title=""):
    """Positionen für Angebot/Rechnung. Interne Kosten (Abnutzung, Fixkosten, interne Materialien) und Aufschlag werden
    anteilig auf die sichtbaren Positionen verteilt, der Rabatt steht als eigene Zeile. Summe = Kalkulationspreis."""
    t = totals(db, d)
    brutto = round(t["gesamt"] + t["rabatt"], 2)

    def mit_rabatt(items):
        if t["rabatt"]:
            p = _f(d.get("rabatt"))
            items.append(dict(beschreibung=f"Rabatt {_hz(p)} %", details="", menge=1, einheit="Pauschal",
                              preis=-t["rabatt"], rabatt=p))
        return items
    vis = []
    for l in d["leistungen"]:
        if _f(l.get("grund")) and _f(l["stunden"]) > 0:
            vis += [dict(p, art="Leistung") for p in grund_positionen(l["taetigkeit"], "", l["stunden"], "Std", l["satz"],
                                                                      l["grund"], l.get("inkl"))]
        elif _f(l["stunden"]) * _f(l["satz"]):
            vis.append(dict(beschreibung=l["taetigkeit"], details="", menge=_f(l["stunden"]), einheit="Std",
                            preis=_f(l["satz"]), art="Leistung"))
    if t["fahrt"]:
        vis.append(dict(beschreibung="Fahrtkosten", details=f"{_f(d['fahrt_km']):g} km", menge=_f(d["fahrt_km"]),
                        einheit="km", preis=t["km_satz"], art="Fahrt"))
    for m in d["material"]:
        if not m.get("intern") and _f(m["betrag"]):
            vis.append(dict(beschreibung=m["text"] or "Material", details="", menge=1, einheit="Pauschal",
                            preis=_f(m["betrag"]), art="Material"))
    s_vis = summe(vis)
    if mode == "pauschal" or not vis or s_vis <= 0:
        inkl = ", ".join(i["beschreibung"] for i in vis)[:180]
        return mit_rabatt([dict(beschreibung=title or "Pauschalpreis", details=f"inkl. {inkl}" if inkl else "", menge=1,
                                einheit="Pauschal", preis=brutto)])
    f = brutto / s_vis
    out = []
    if mode == "vereinfacht":
        groups = {}
        for i in vis:
            g = groups.setdefault(i["art"], [0.0, []])
            g[0] += zeile(i["menge"], i["preis"])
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
    diff = round(brutto - summe(out), 2)
    if abs(diff) >= 0.01:
        p = next((i for i in out if i["menge"] == 1), None)
        if not p:                               # keine Zeile mit Menge 1: letzte Zeile als Pauschale, damit die Summe stimmt
            p = out[-1]
            p["details"] = "; ".join(x for x in (p["details"], f"{_hz(p['menge'])} {p['einheit']}") if x)
            p.update(preis=zeile(p["menge"], p["preis"]), menge=1, einheit="Pauschal")
        p["preis"] = round(p["preis"] + diff, 2)
    return mit_rabatt(out)


# ---------------------------------------------------------------- Nachkalkulation
def compare(db, d, jid, p=None, ist=None):
    """Geplant (Kalkulation) gegen tatsächlich (Zeiten, Fahrten, Ausgaben, Rechnungen des Auftrags).
    Abnutzung und Fixkosten-Anteil lassen sich nicht messen – sie gehen auf beiden Seiten gleich ein."""
    from . import timer
    p = p or totals(db, d)              # p = gemerkte Summen des Plans (spätere Änderungen der Grunddaten zählen nicht)
    lst = ist if ist is not None else dict(gespeichert(db, jid) or {}, akt=None)
    std = sum(lst["akt"].values()) if lst["akt"] is not None else timer.total(db, jid) / 3600
    fahrten = db.job_trips(jid)
    km = sum(db.trip_km(t) for t in fahrten) if ist is None and fahrten and not lst.get("km_hand") else _f(lst.get("km"))
    fahrt = km * p["km_satz"]
    reise = [b for b in db.job_bookings(jid) if b["art"] == "A"
             and not (b["kat_name"] or "").startswith(("Privat", "Storno"))
             and not db.is_equipment_category(b["kategorie_id"])]
    mat = sum(db.steuerlich(b) for b in reise) + sum(_f(k["betrag"]) for k in lst.get("kosten") or [])
    s = db.job_summary(jid)
    preis = s["verrechnet"]
    quelle = "verrechnet"
    if not preis and s["entwurf"]:
        preis, quelle = s["entwurf"], "Rechnungsentwurf"
    if not preis and s["angebot"]:
        preis, quelle = s["angebot"], "laut Angebot"
    if not preis:
        quelle = "noch nichts verrechnet"
    intern = p.get("intern", p["abnutzung"] + p["fix"])
    kosten = fahrt + mat + intern
    plan_kosten = p["selbstkosten"]
    plan_akt = {}
    for l in d["leistungen"]:
        plan_akt[l["taetigkeit"]] = plan_akt.get(l["taetigkeit"], 0.0) + _f(l["stunden"])
    ist_akt = dict(lst["akt"]) if lst["akt"] is not None else {
        k: v / 3600 for k, v in timer.per_activity(db, jid, only_open=False).items()}
    return dict(plan=dict(stunden=p["stunden"], km=_f(d.get("fahrt_km")), fahrt=p["fahrt"],
                          material=p["material"] + p["material_intern"], intern=intern, preis=p["gesamt"],
                          kosten=plan_kosten, rest=p["gesamt"] - plan_kosten, lohn=p["stundenlohn"]),
                ist=dict(stunden=std, km=km, fahrt=fahrt, material=mat, intern=intern, preis=preis, kosten=kosten,
                         rest=preis - kosten, lohn=(preis - kosten) / std if std and preis else None),
                quelle=quelle, plan_akt=plan_akt, ist_akt=ist_akt, buchungen=reise)


# ---------------------------------------------------------------- Kalkulation ↔ Auftrag
def plan_von(db, d):
    """Kalkulation samt Summen einfrieren (Preise und Sätze von heute)."""
    return {"daten": {k: v for k, v in d.items() if not k.startswith("_")}, "summen": totals(db, d)}


def zuordnen(db, jid, cid, plan=None):
    """Auftrag einer Kalkulation zuordnen. Der Plan wird eingefroren. cid=None heißt: bewusst keine."""
    if cid and plan is None:
        plan = plan_von(db, load(db, cid))
    db.run("INSERT OR REPLACE INTO calc_jobs(job_id, calc_id, plan, erstellt) VALUES(?,?,?,?)",
           (jid, cid, json.dumps(plan, ensure_ascii=False) if cid else "", datetime.now().isoformat(timespec="seconds")))


def _aus_dokumenten(db):
    """Angebote/Rechnungen aus einer Kalkulation, die inzwischen an einem Auftrag hängen: Auftrag erbt Kalkulation und Plan."""
    for x in db.q("SELECT job_id, kalk_id, kalk_plan FROM documents d WHERE kalk_id IS NOT NULL AND job_id IS NOT NULL "
                  "AND NOT EXISTS (SELECT 1 FROM calc_jobs c WHERE c.job_id=d.job_id) "
                  "AND EXISTS (SELECT 1 FROM calculations k WHERE k.id=d.kalk_id) "
                  "ORDER BY CASE typ WHEN 'Angebot' THEN 1 ELSE 0 END, d.id"):      # das letzte Angebot gewinnt
        zuordnen(db, x["job_id"], x["kalk_id"], json.loads(x["kalk_plan"]) if x["kalk_plan"] else None)


def zuordnung(db, jid):
    """(Kalkulations-ID, Plan) eines Auftrags oder (None, None)."""
    _aus_dokumenten(db)
    x = db.one("SELECT * FROM calc_jobs WHERE job_id=?", (jid,))
    if not x or not x["calc_id"]:
        return None, None
    return x["calc_id"], json.loads(x["plan"] or "{}") or plan_von(db, load(db, x["calc_id"]))


def auftraege(db, cid):
    """Alle Aufträge einer Kalkulation, neueste zuerst."""
    _aus_dokumenten(db)
    return db.q("SELECT j.* FROM jobs j JOIN calc_jobs c ON c.job_id=j.id WHERE c.calc_id=? "
                "ORDER BY j.datum IS NULL, j.datum DESC, j.id DESC", (cid,))


def gespeichert(db, jid):
    """Gespeicherte Nachkalkulation eines Auftrags: {"akt": {Tätigkeit: Std}, "kosten": [{text, betrag}], "km": …}"""
    x = db.one("SELECT ist FROM calc_jobs WHERE job_id=?", (jid,))
    return json.loads(x["ist"]) if x and x["ist"] else None


def ist_liste(db, jid, plan):
    """Ausgangspunkt der Nachkalkulation: der gespeicherte Stand, sonst die Positionen der Kalkulation."""
    g = gespeichert(db, jid)
    if g:
        return g
    d = plan["daten"]
    akt = {}
    for l in d["leistungen"]:
        akt[l["taetigkeit"]] = akt.get(l["taetigkeit"], 0.0) + _f(l["stunden"])
    gebucht = any(b["art"] == "A" for b in db.job_bookings(jid))        # echte Ausgaben da → nicht doppelt zählen
    return {"akt": akt, "km": _f(d.get("fahrt_km")), "neu": True,
            "kosten": [{"text": m["text"] or "Material", "betrag": 0.0 if gebucht else _f(m["betrag"])} for m in d["material"]]}


def vergleich(db, jid):
    cid, plan = zuordnung(db, jid)
    return compare(db, plan["daten"], jid, plan["summen"]) if cid else None


def durchschnitt(vs):
    """Mittelwert mehrerer Vergleiche. Stundenlohn = alles, was übrig blieb ÷ alle Stunden."""
    n = len(vs)

    def mittel(seite):
        keys = [k for k in vs[0][seite] if k != "lohn"]
        out = {k: sum(v[seite][k] or 0 for v in vs) / n for k in keys}
        out["lohn"] = out["rest"] / out["stunden"] if out["stunden"] and out["preis"] else None
        return out

    def akt(key):
        namen = list(dict.fromkeys(a for v in vs for a in v[key]))
        return {a: sum(v[key].get(a, 0) for v in vs) / n for a in namen}
    return dict(plan=mittel("plan"), ist=mittel("ist"), quelle=f"Durchschnitt aus {n}", plan_akt=akt("plan_akt"),
                ist_akt=akt("ist_akt"))


def _hz(v):
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def ist_stunden_setzen(db, jid, taetigkeit, stunden):
    """Tatsächliche Stunden einer Tätigkeit im Auftrag eintragen. Mehr → Zeiteintrag „Nachtrag“. Weniger → zuerst eigene
    Nachträge kürzen, dann den längsten Eintrag (meist der vergessene Timer), schon verrechnete zuletzt."""
    from . import timer
    name = "" if taetigkeit == "Arbeitszeit" else taetigkeit

    def meine():
        return [e for e in timer.entries(db, jid) if (e["taetigkeit"] or "Arbeitszeit") == taetigkeit]
    diff = int(round(stunden * 3600)) - sum(e["sekunden"] for e in meine())
    if abs(diff) < 30:
        return
    if diff > 0:
        j = db.job(jid)
        tag = (j["datum"] or "")[:10] if j else ""
        if not tag or tag > date.today().isoformat():
            tag = date.today().isoformat()
        s = datetime.fromisoformat(tag + "T08:00:00")
        db.run("INSERT INTO time_entries(job_id, start, ende, sekunden, taetigkeit, notiz) VALUES(?,?,?,?,?,?)",
               (jid, s.isoformat(), (s + timedelta(seconds=diff)).isoformat(), diff, name, "Nachtrag"))
        return
    weg = -diff
    for e in sorted(meine(), key=lambda e: (e["notiz"] != "Nachtrag", bool(e["verrechnet"]), -e["sekunden"])):
        if not weg:
            break
        k = min(weg, e["sekunden"])
        weg -= k
        if e["sekunden"] - k < 30:
            db.run("DELETE FROM time_entries WHERE id=?", (e["id"],))
        else:
            rest = e["sekunden"] - k
            ende = datetime.fromisoformat(e["start"]) + timedelta(seconds=rest)
            db.run("UPDATE time_entries SET sekunden=?, ende=? WHERE id=?", (rest, ende.isoformat(), e["id"]))


def wurde_fertig(db, alt, neu):
    """Status wechselt auf „fertig“ – abgesagte Aufträge zählen nicht."""
    if not neu or alt == neu or any(w in neu.lower() for w in ("absag", "abgesagt", "storn")):
        return False
    return db.job_status_info(neu)["phase"] == "fertig" and (not alt or db.job_status_info(alt)["phase"] != "fertig")


def abschluss_hinweis(main, jid, parent=None):
    """Nach dem Abschließen: kurzer Vergleich mit dem Plan (abschaltbar in den Einstellungen)."""
    db = main.db
    if db.setting("nachkalk_hinweis", "1") != "1":
        return
    v = vergleich(db, jid)
    if not v or (not v["ist"]["preis"] and not v["ist"]["stunden"]):
        return
    fehlt = [n for n, da in (("Zeiten", v["ist"]["stunden"]), ("Fahrten", v["ist"]["km"] or not v["plan"]["km"]),
                             ("eine Rechnung", v["ist"]["preis"])) if not da]
    j = db.job(jid)
    if v["ist"]["lohn"] is not None:
        text = f"Stundenlohn {eur(v['ist']['lohn'])}"
        if v["plan"]["lohn"] is not None:
            text += f" statt geplant {eur(v['plan']['lohn'])}"
        text += "."
    else:
        text = "Der tatsächliche Stundenlohn lässt sich noch nicht ausrechnen."
    box = QMessageBox(QMessageBox.Information, "Nachkalkulation", f"„{j['titel']}“ ist abgeschlossen.\n\n{text}",
                      parent=parent or main)
    if fehlt:
        box.setInformativeText("Es fehlt noch: " + ", ".join(fehlt) + ".")
    ansehen = box.addButton("Ansehen", QMessageBox.AcceptRole)
    box.addButton("Schließen", QMessageBox.RejectRole)
    box.exec()
    if box.clickedButton() is ansehen:
        NachkalkDialog(main, jid, parent or main).exec()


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
class GrunddatenPage(QWidget):
    """Drei Fragen, ein Ergebnis: Was muss ich pro Stunde verlangen? Alles wird sofort gespeichert."""

    def __init__(self, main, on_change=None):
        super().__init__()
        self.main, self.db, self.on_change = main, main.db, on_change
        self.g = grund(self.db)
        self._loading = True
        aussen = QHBoxLayout(self)
        aussen.setContentsMargins(0, 8, 0, 0)
        aussen.setSpacing(16)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        sc.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 8, 8)
        aussen.addWidget(sc, 1)

        # ---- 1
        gb = InfoBox("1 · Was soll dir pro Stunde bleiben?", "mindestsatz")
        h = QHBoxLayout(gb)
        self.wunsch = _money(self.g["wunsch"])
        self.wunsch.valueChanged.connect(self.save)
        self.w_art = QComboBox()
        self.w_art.addItem("pro Stunde", "stunde")
        self.w_art.addItem("pro Monat", "monat")
        self.w_art.setCurrentIndex(max(self.w_art.findData(self.g["wunsch_art"]), 0))
        self.w_art.activated.connect(self._art_gewechselt)
        h.addWidget(self.wunsch)
        h.addWidget(self.w_art)
        h.addWidget(_hint("vor Steuer und Sozialversicherung"))
        h.addStretch()
        lay.addWidget(gb)

        # ---- 2
        gb = InfoBox("2 · Wie viel arbeitest du?", "arbeitsmenge")
        f = QFormLayout(gb)
        self.auftr = self._zahl(self.g["auftraege_jahr"], 5000, 0, "")
        self.v_auf = self._vorschlag(self._auf_vorschlag)
        f.addRow("Aufträge pro Jahr", self._reihe(self.auftr, self.v_auf))
        self.ort = self._zahl(self.g["std_ort"], 1000, 1, " Std")
        self.v_std = self._vorschlag(self._std_vorschlag)
        f.addRow("Pro Auftrag vor Ort", self._reihe(self.ort, self.v_std))
        self.rest = self._zahl(self.g["std_rest"], 1000, 1, " Std")
        f.addRow("Pro Auftrag Bearbeitung und Rest", self._reihe(self.rest))
        lay.addWidget(gb)

        # ---- 3
        gb = InfoBox("3 · Was kostet dich deine Arbeit?", "fixkosten")
        f = QFormLayout(gb)
        self.fix = _money(self.g["fixkosten_jahr"])
        self.fix.valueChanged.connect(self.save)
        self.v_fix = self._vorschlag(self._fix_vorschlag)
        self.b_fix = QPushButton("Fixkosten suchen …")
        self.b_fix.setToolTip("Regelmäßige Ausgaben aus deinen Buchungen anhaken")
        self.b_fix.clicked.connect(lambda *_: self.fix_suchen())
        f.addRow("Fixkosten pro Jahr", self._reihe(self.fix, self.v_fix, self.b_fix))
        self.eq_lbl = QLabel()
        f.addRow(mit_i("Equipment pro Jahr", "abnutzung"), self.eq_lbl)
        lay.addWidget(gb)

        # ---- Stundensätze
        gb = InfoBox("Deine Stundensätze", "stundensaetze")
        gl = QVBoxLayout(gb)
        self.rt = _table(["Tätigkeit", "Stundensatz (€)", "Grundpreis", "Deckt deine Kosten?"])
        for c, w in ((1, 130), (2, 150), (3, 190)):
            self.rt.setColumnWidth(c, w)
        self.rt.setMinimumHeight(215)
        self.rt.cellDoubleClicked.connect(lambda r, c: c == 2 and self.grundpreis(r))
        gl.addWidget(self.rt)
        rb = QHBoxLayout()
        for text, fn in (("+ Tätigkeit", self.add_rate), ("Entfernen", self.del_rate),
                         ("Grundpreis …", lambda: self.grundpreis(self.rt.currentRow()))):
            b = QPushButton(text)
            b.clicked.connect(lambda *_, f_=fn: f_())
            rb.addWidget(b)
        rb.addStretch()
        gl.addLayout(rb)
        lay.addWidget(gb)

        # ---- Weitere Einstellungen (eingeklappt)
        self.b_mehr = QToolButton()
        self.b_mehr.setText("▸ Weitere Einstellungen (Geräte, Aufschlag, km-Satz)")
        self.b_mehr.setCursor(Qt.PointingHandCursor)
        self.b_mehr.setStyleSheet("QToolButton { border:none; background:transparent; font-weight:600; }")
        self.b_mehr.clicked.connect(lambda *_: self._mehr(not self.mehr.isVisible()))
        lay.addWidget(self.b_mehr)
        self.mehr = QWidget()
        ml = QVBoxLayout(self.mehr)
        ml.setContentsMargins(0, 0, 0, 0)
        gb = QGroupBox("Preis")
        f = QFormLayout(gb)
        self.auf = QDoubleSpinBox()
        self.auf.setRange(-50, 300)
        self.auf.setSuffix(" %")
        self.auf.setValue(_f(self.g["aufschlag"]))
        self.auf.setMaximumWidth(120)
        self.auf.valueChanged.connect(self.save)
        f.addRow("Standard-Aufschlag", self.auf)
        self.km = _money(_f(self.db.setting("km_satz_kunde", "0.50"), 0.5), 10, " € / km")
        self.km.valueChanged.connect(lambda v: (self.db.set_setting("km_satz_kunde", f"{v:.2f}"), self.changed()))
        f.addRow("km-Satz für Kunden", self.km)
        self.fix_lbl = QLabel()
        f.addRow("Fixkosten-Anteil pro Auftrag", self.fix_lbl)
        ml.addWidget(gb)
        gb = InfoBox("Equipment – Abnutzung pro Einsatz", "abnutzung")
        gl = QVBoxLayout(gb)
        self.eins = self._zahl(self.g["einsaetze_jahr"], 1000, 0, "")
        gl.addLayout(self._reihe(QLabel("Einsätze pro Jahr (Standard):"), self.eins))
        self.et = _table(["Gerät", "Wert", "Nutzungsdauer (Jahre)", "Einsätze / Jahr", "Abnutzung pro Einsatz"])
        for c, w in ((1, 110), (2, 160), (3, 120), (4, 160)):
            self.et.setColumnWidth(c, w)
        self.et.setMinimumHeight(220)
        gl.addWidget(self.et)
        ml.addWidget(gb)
        self.mehr.setVisible(False)
        lay.addWidget(self.mehr)
        lay.addStretch()

        # ---- Ergebnis, immer sichtbar
        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(310)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 18, 20, 18)
        t = QLabel("DAS MUSST DU VERLANGEN")
        t.setObjectName("cardTitle")
        cl.addWidget(t)
        self.erg = QLabel()
        self.erg.setTextFormat(Qt.RichText)
        self.erg.setWordWrap(True)
        cl.addWidget(self.erg)
        cl.addStretch()
        aussen.addWidget(card)
        self.min_lbl = self.erg

        self.rt.itemChanged.connect(lambda *_: self.save())
        self.et.itemChanged.connect(lambda *_: self.save())
        self.fill()
        self._loading = False
        self.update_labels()

    # ------------------------------------------------ Bausteine
    def _zahl(self, wert, maxv, dez, suffix):
        w = QDoubleSpinBox()
        w.setRange(0, maxv)
        w.setDecimals(dez)
        w.setSuffix(suffix)
        w.setValue(_f(wert))
        w.setMaximumWidth(120)
        w.valueChanged.connect(self.save)
        return w

    @staticmethod
    def _reihe(*ws):
        h = QHBoxLayout()
        for w in ws:
            h.addWidget(w)
        h.addStretch()
        return h

    @staticmethod
    def _vorschlag(fn):
        b = QPushButton()
        b.setObjectName("chip")
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip("Aus deinen Daten der letzten 12 Monate – ein Klick übernimmt den Wert")
        b.clicked.connect(lambda *_: fn(True))
        return b

    def _mehr(self, an):
        self.mehr.setVisible(an)
        self.b_mehr.setText(("▾" if an else "▸") + " Weitere Einstellungen (Geräte, Aufschlag, km-Satz)")

    # ------------------------------------------------ Vorschläge
    def _auf_vorschlag(self, nehmen=False):
        n = auftraege_vorschlag(self.db)
        self.v_auf.setText(f"Vorschlag: {n}")
        self.v_auf.setVisible(bool(n) and n != self.auftr.value())
        if nehmen:
            self.auftr.setValue(n)

    def _std_vorschlag(self, nehmen=False):
        v = stunden_vorschlag(self.db)
        self.v_std.setVisible(bool(v) and v != (self.ort.value(), self.rest.value()))
        if v:
            self.v_std.setText(f"Vorschlag aus deinen Zeiten: {_hz(v[0])} vor Ort, {_hz(v[1])} Rest")
            if nehmen:
                self.ort.setValue(v[0])
                self.rest.setValue(v[1])

    def _fix_vorschlag(self, nehmen=False):
        s = round(sum(x[1] for x in fixkosten_aus_buchungen(self.db)), 2)
        self.v_fix.setText(f"Vorschlag aus deinen Buchungen: {eur(s)}")
        self.v_fix.setVisible(s > 0 and abs(s - self.fix.value()) > 0.01)
        if nehmen:
            self.fix.setValue(s)

    def fix_suchen(self):
        dlg = FixkostenDialog(self.db, self)
        if dlg.exec():
            self._fix_vorschlag(True)

    def vorschlaege(self):
        self._auf_vorschlag()
        self._std_vorschlag()
        self._fix_vorschlag()

    # ------------------------------------------------ Tabellen
    def fill(self):
        self._loading = True
        self.g = grund(self.db)
        self.rt.setRowCount(0)
        for t in self.g["taetigkeiten"]:
            self._rate_row(t["name"], t["satz"], t.get("grund"), t.get("inkl"))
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
            self.et.setItem(r, 2, QTableWidgetItem(_hz(e["jahre"])))
            self.et.setItem(r, 3, QTableWidgetItem(_hz(e["einsaetze"])))
            p = QTableWidgetItem(eur(e["pro_einsatz"]))
            p.setFlags(Qt.ItemIsEnabled)
            self.et.setItem(r, 4, p)
        if not self.et.rowCount():
            self.et.insertRow(0)
            it = QTableWidgetItem("Noch kein Equipment erfasst (Bereich Equipment)")
            it.setFlags(Qt.ItemIsEnabled)
            self.et.setItem(0, 0, it)
        self._loading = False
        self.vorschlaege()

    def _rate_row(self, name="", satz=0.0, grund_=0, inkl=1):
        r = self.rt.rowCount()
        self.rt.insertRow(r)
        self.rt.setItem(r, 0, QTableWidgetItem(name))
        self.rt.setItem(r, 1, QTableWidgetItem(eur(_f(satz), False)))
        CalcEditor._grund_zelle(self.rt, r, 2, grund_, inkl)
        it = QTableWidgetItem("")
        it.setFlags(Qt.ItemIsEnabled)
        self.rt.setItem(r, 3, it)

    def grundpreis(self, r):
        if r < 0 or r >= self.rt.rowCount():
            QMessageBox.information(self, "Grundpreis", "Bitte zuerst eine Tätigkeit anklicken.")
            return
        g, inkl = self.rt.item(r, 2).data(Qt.UserRole) or (0, 1)
        dlg = GrundpreisDialog(self.rt.item(r, 0).text(), g, inkl, _num(self.rt.item(r, 1)), self)
        if dlg.exec():
            g, inkl, satz = dlg.werte()
            self._loading = True
            self.rt.item(r, 1).setText(eur(satz, False))
            CalcEditor._grund_zelle(self.rt, r, 2, g, inkl)
            self._loading = False
            self.save()

    def add_rate(self):
        self._loading = True
        self._rate_row("Neue Tätigkeit", stundensatz(self.db) or 60)
        self._loading = False
        self.save()
        self.rt.editItem(self.rt.item(self.rt.rowCount() - 1, 0))

    def del_rate(self):
        r = self.rt.currentRow()
        if r >= 0 and self.rt.rowCount() > 1:
            self.rt.removeRow(r)
            self.save()

    def _art_gewechselt(self, *_):
        """Stunde ↔ Monat: den Wert umrechnen, damit das Ergebnis gleich bleibt."""
        neu = self.w_art.currentData()
        std = self.auftr.value() * (self.ort.value() + self.rest.value())
        if neu != self.g["wunsch_art"] and std:
            v = self.wunsch.value() * std / 12 if neu == "monat" else self.wunsch.value() * 12 / std
            self._loading = True
            self.wunsch.setValue(round(v, 2))
            self._loading = False
        self.save()

    # ------------------------------------------------ Speichern
    def save(self, *_):
        if self._loading:
            return
        g = self.g
        g["taetigkeiten"] = []
        for r in range(self.rt.rowCount()):
            n = (self.rt.item(r, 0).text() if self.rt.item(r, 0) else "").strip()
            if n:
                gp, inkl = (self.rt.item(r, 2).data(Qt.UserRole) if self.rt.item(r, 2) else None) or (0, 1)
                g["taetigkeiten"].append({"name": n, "satz": _num(self.rt.item(r, 1)),
                                          **({"grund": gp, "inkl": inkl} if gp else {})})
        for r in range(self.et.rowCount()):
            it = self.et.item(r, 0)
            if it and it.data(Qt.UserRole):
                g["equipment"][str(it.data(Qt.UserRole))] = {"jahre": _num(self.et.item(r, 2)) or 5,
                                                             "einsaetze": _num(self.et.item(r, 3)) or 40}
        g["einsaetze_jahr"] = self.eins.value()
        g["fixkosten_jahr"] = self.fix.value()
        g["auftraege_jahr"] = self.auftr.value()
        g["aufschlag"] = self.auf.value()
        g["wunsch"], g["wunsch_art"] = self.wunsch.value(), self.w_art.currentData()
        g["std_ort"], g["std_rest"] = self.ort.value(), self.rest.value()
        save_grund(self.db, g)
        self._loading = True
        for e in equipment_list(self.db, g):
            for r in range(self.et.rowCount()):
                it = self.et.item(r, 0)
                if it and it.data(Qt.UserRole) == e["id"] and self.et.item(r, 4):
                    self.et.item(r, 4).setText(eur(e["pro_einsatz"]))
        self._loading = False
        self.update_labels()
        self.vorschlaege()
        self.changed()

    def changed(self):
        if self.on_change:
            self.on_change()

    def update_labels(self):
        self.fix_lbl.setText(f"<b>{eur(fix_anteil(self.g))}</b>")
        b = bedarf(self.db, self.g)
        grau = T.d("#6b7280")
        was, self._loading = self._loading, True
        if not b:
            self.eq_lbl.setText("")
            self.erg.setText("Trag bei Frage 2 ein, wie viele Aufträge und Stunden es ungefähr sind. Dann rechnet Quittly "
                             "deinen Stundensatz aus.")
        else:
            self.eq_lbl.setText(f"<b>{eur(b['equipment_jahr'])}</b> &nbsp;<span style='color:{grau}'>kommt automatisch aus "
                                "deinem Equipment</span>")

            def z(n, v):
                return f"<tr><td>{n}</td><td align='right'>&nbsp;&nbsp;{eur(v)}</td></tr>"
            self.erg.setText(
                f"<div style='font-size:28px; font-weight:700; margin-top:4px'>{eur(b['satz'])}</div>"
                f"<div style='color:{grau}'>mindestens pro Arbeitsstunde</div>"
                f"<table cellspacing='0' cellpadding='2' style='margin-top:12px'>{z('Bleibt dir', b['bleibt'])}"
                f"{z('Fixkosten', b['fix'])}{z('Equipment', b['equipment'])}</table>"
                + (f"<p style='margin-top:16px'>Verrechnest du nur die Zeit vor Ort, sind das</p>"
                   f"<div style='font-size:20px; font-weight:700'>{eur(b['ort'])} pro Stunde</div>"
                   f"<p style='color:{grau}'>weil {_hz(self.ort.value())} von {_hz(b['je'])} Stunden bezahlt werden</p>"
                   if b["ort"] and self.rest.value() else "")
                + f"<p style='color:{grau}; margin-top:12px'>Gerechnet mit {_hz(b['stunden'])} Arbeitsstunden im Jahr.</p>")
        for r in range(self.rt.rowCount()):
            it = self.rt.item(r, 3)
            if not it:
                continue
            satz = _num(self.rt.item(r, 1))
            if not b or not satz:
                it.setText("")
            elif satz >= b["satz"] - 0.005:
                it.setText("Ja, genau" if satz - b["satz"] < 0.005 else f"Ja, {eur(satz - b['satz'])} über Minimum")
                it.setForeground(QColor(T.d("#15803d")))
            else:
                it.setText(f"Nein, {eur(b['satz'] - satz)} zu wenig")
                it.setForeground(QColor(T.d("#b45309")))
        self._loading = was


class FixkostenDialog(QDialog):
    """Regelmäßige Ausgaben der letzten 12 Monate – was angehakt ist, bekommt den Haken „Fixkosten“."""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        from .dialogs import dialog_footer
        self.db = db
        self.setWindowTitle("Fixkosten suchen")
        self.resize(640, 480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.addWidget(_hint("Diese Ausgaben kommen regelmäßig vor oder sind typische Fixkosten. Hak an, was wirklich unabhängig von "
                            "Aufträgen anfällt. Einzelne Buchungen markierst du auch direkt unter Buchungen."))
        self.t = _table(["Ausgabe", "Kategorie", "Buchungen", "pro Jahr"])
        for c, w in ((1, 170), (2, 90), (3, 110)):
            self.t.setColumnWidth(c, w)
        self.t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.z = []
        da = {b["id"] for x in fixkosten_aus_buchungen(db) for b in x[2]}
        for name, betrag, bs in fixkosten_aus_buchungen(db, nur_markierte=False):
            self._zeile(name, betrag, bs, all(b["id"] in da for b in bs) or not da)
        gezeigt = {b["id"] for _i, bs in self.z for b in bs}
        for name, betrag, bs in fixkosten_aus_buchungen(db):
            if not {b["id"] for b in bs} & gezeigt:
                self._zeile(name, betrag, bs, True)
        self.t.itemChanged.connect(lambda *_: self._sum())
        lay.addWidget(self.t, 1)
        self.sum = QLabel()
        lay.addWidget(self.sum)
        lay.addWidget(dialog_footer([], "Übernehmen", self.accept, "Abbrechen", self.reject))
        self._sum()

    def _zeile(self, name, betrag, bs, an):
        r = self.t.rowCount()
        self.t.insertRow(r)
        it = QTableWidgetItem(name)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if an else Qt.Unchecked)
        it.setData(Qt.UserRole, betrag)
        self.t.setItem(r, 0, it)
        for c, v in ((1, bs[0]["kat_name"] or ""), (2, str(len(bs))), (3, eur(betrag))):
            x = QTableWidgetItem(v)
            x.setFlags(Qt.ItemIsEnabled)
            if c > 1:
                x.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.t.setItem(r, c, x)
        self.z.append((it, bs))

    def _sum(self):
        s = sum(it.data(Qt.UserRole) for it, _b in self.z if it.checkState() == Qt.Checked)
        self.sum.setText(f"Zusammen <b>{eur(s)}</b> pro Jahr" if self.z else "In den letzten 12 Monaten gibt es keine "
                         "regelmäßigen Ausgaben.")

    def accept(self):
        for it, bs in self.z:
            for b in bs:
                self.db.run("UPDATE bookings SET fixkosten=? WHERE id=?", (int(it.checkState() == Qt.Checked), b["id"]))
        super().accept()


# ---------------------------------------------------------------- Grundpreis
class GrundpreisDialog(QDialog):
    """Fixer Preis für die ersten Stunden, danach pro Stunde. Zugleich der Mindestpreis."""

    def __init__(self, name, grund_, inkl, satz, parent=None, einheit="Std"):
        super().__init__(parent)
        from .dialogs import dialog_footer
        self.einheit = einheit
        self.setWindowTitle("Grundpreis")
        self.resize(430, 280)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        self.an = QCheckBox(f"Grundpreis für „{amp(name) or 'diese Leistung'}“")
        self.an.setChecked(bool(grund_))
        lay.addWidget(self.an)
        f = QFormLayout()
        self.g = _money(_f(grund_) or 100)
        self.i = QDoubleSpinBox()
        self.i.setRange(0.25, 1000)
        self.i.setDecimals(2)
        self.i.setSuffix(f" {einheit}")
        self.i.setValue(_f(inkl, 1) or 1)
        self.s = _money(satz)
        f.addRow("Fixer Preis", self.g)
        f.addRow("gilt für die ersten", self.i)
        f.addRow(f"danach pro {einheit}", self.s)
        lay.addLayout(f)
        self.bsp = _hint("")
        lay.addWidget(self.bsp)
        lay.addStretch()
        lay.addWidget(dialog_footer([], "Übernehmen", self.accept, "Abbrechen", self.reject))
        for w in (self.g, self.i, self.s):
            w.valueChanged.connect(self._zeigen)
        self.an.toggled.connect(self._zeigen)
        self._zeigen()

    def _zeigen(self, *_):
        for w in (self.g, self.i):
            w.setEnabled(self.an.isChecked())
        g, i, s = self.werte()
        h = i + 2
        self.bsp.setText(f"Beispiel: {_hz(h)} {self.einheit} kosten {eur(lbetrag(dict(stunden=h, satz=s, grund=g, inkl=i)))}."
                         + (f" Auch wer kürzer bucht, zahlt {eur(g)}." if g else ""))

    def werte(self):
        return (self.g.value() if self.an.isChecked() else 0.0), self.i.value(), self.s.value()


# ---------------------------------------------------------------- Kalkulations-Editor
class CalcEditor(QWidget):
    changed = Signal()

    def __init__(self, main, parent=None):
        super().__init__(parent)
        self.main, self.db = main, main.db
        self._loading = False
        self.setFocusPolicy(Qt.ClickFocus)      # Klick auf eine leere Stelle schließt die Eingabe in der Tabelle ab
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)

        g1 = QGroupBox("Leistungen")
        l1 = QVBoxLayout(g1)
        self.lt = _table(["Tätigkeit", "Std", "€/Std", "Grundpreis", "Summe"])
        for c, w in ((1, 50), (2, 66), (3, 92), (4, 84)):
            self.lt.setColumnWidth(c, w)
        self.lt.itemChanged.connect(self._edited)
        self.lt.cellDoubleClicked.connect(lambda r, c: c == 3 and self.grundpreis(r))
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
        gp = QPushButton("Grundpreis …")
        gp.setToolTip("Fixer Preis für die ersten Stunden, danach pro Stunde")
        gp.clicked.connect(lambda *_: self.grundpreis(self.lt.currentRow()))
        b.addWidget(mit_i(gp, "grundpreis"))
        b.addStretch()
        l1.addLayout(b)
        grid.addWidget(g1, 0, 0)

        g2 = QGroupBox("Equipment (Abnutzung)")
        l2 = QVBoxLayout(g2)
        self.eq = QListWidget()
        self.eq.itemChanged.connect(self._edited)
        l2.addWidget(self.eq)
        er = QHBoxLayout()
        self.b_alle = QPushButton("Alles auswählen")
        self.b_alle.clicked.connect(lambda *_: self.alle_geraete())
        er.addWidget(self.b_alle)
        er.addWidget(_hint("Jedes angehakte Gerät erhöht den Preis um seine Abnutzung."), 1)
        l2.addLayout(er)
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
        self.fixc = QComboBox()
        self.fixc.addItem("sind im Stundensatz enthalten", "satz")
        self.fixc.addItem("extra dazurechnen", "beides")
        self.fixc.addItem("nur Equipment extra", "eq")
        self.fixc.setToolTip("Der Mindestsatz aus den Grunddaten deckt Fixkosten und Equipment schon ab. Extra dazurechnen brauchst du sie\n"
                             "nur, wenn deine Stundensätze ohne diese Kosten gerechnet sind.")
        self.fixc.currentIndexChanged.connect(self._edited)
        f4.addRow("Fixkosten, Equipment", self.fixc)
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
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 1)
        g1.setMinimumWidth(435)
        innen = QWidget()                        # Eingaben scrollen auf kleinen Bildschirmen, der Preis bleibt sichtbar
        innen.setLayout(grid)
        grid.setContentsMargins(0, 0, 4, 0)
        rolle = QScrollArea()
        rolle.setWidgetResizable(True)
        rolle.setFrameShape(QFrame.NoFrame)
        rolle.setWidget(innen)
        lay.addWidget(rolle, 1)

        self.res = QLabel()
        self.res.setObjectName("infoCard")
        self.res.setTextFormat(Qt.RichText)
        self.res.setWordWrap(True)
        self.res.setMargin(12)
        lay.addWidget(self.res)

    def abschliessen(self):
        """Offenes Eingabefeld übernehmen (z. B. vor dem Speichern oder Beenden)."""
        w = QApplication.focusWidget()
        if w is not None and self.isAncestorOf(w):
            w.clearFocus()

    def ist_werte(self, stunden, km):
        """Tatsächliche Stunden und Kilometer eintragen. Mehrere Zeilen einer Tätigkeit werden im gleichen Verhältnis angepasst."""
        from .timer import rate_for
        d = self.collect()
        for a, h in stunden.items():
            zeilen = [l for l in d["leistungen"] if l["taetigkeit"] == a]
            alt = sum(l["stunden"] for l in zeilen)
            if not zeilen:
                d["leistungen"].append({"taetigkeit": a, "stunden": h, "satz": rate_for(self.db, a)})
            elif alt:
                for l in zeilen:
                    l["stunden"] = round(l["stunden"] * h / alt, 2)
            else:
                zeilen[0]["stunden"] = h
        if km is not None:
            d["fahrt_km"] = km
        self.set_data(d)

    def alle_geraete(self):
        its = [self.eq.item(i) for i in range(self.eq.count()) if self.eq.item(i).data(Qt.UserRole)]
        an = any(it.checkState() != Qt.Checked for it in its)
        self._loading = True
        for it in its:
            it.setCheckState(Qt.Checked if an else Qt.Unchecked)
        self._loading = False
        self._edited()

    def grundpreis(self, r):
        if r < 0 or r >= self.lt.rowCount():
            QMessageBox.information(self, "Grundpreis", "Bitte zuerst eine Leistung anklicken.")
            return
        g, inkl = self.lt.item(r, 3).data(Qt.UserRole) or (0, 1)
        dlg = GrundpreisDialog(self.lt.item(r, 0).text(), g, inkl, _num(self.lt.item(r, 2)), self)
        if dlg.exec():
            g, inkl, satz = dlg.werte()
            self._loading = True
            self.lt.item(r, 2).setText(eur(satz, False))
            self._grund_zelle(self.lt, r, 3, g, inkl)
            self._loading = False
            self._edited()

    @staticmethod
    def _grund_zelle(t, r, c, g, inkl):
        it = QTableWidgetItem(f"{eur(_f(g))} / {_hz(_f(inkl, 1))} Std" if _f(g) else "–")
        it.setData(Qt.UserRole, [_f(g), _f(inkl, 1)])
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        it.setTextAlignment(Qt.AlignCenter)
        it.setToolTip("Doppelklick: Grundpreis für die ersten Stunden einstellen")
        t.setItem(r, c, it)

    def _fill_lmenu(self):
        self.lmenu.clear()
        for x in grund(self.db)["taetigkeiten"]:
            n, s, g, i = x.get("name"), _f(x.get("satz")), _f(x.get("grund")), _f(x.get("inkl"), 1)
            if n:
                self.lmenu.addAction(f"{amp(n)}  ({grund_text(g, i, s) if g else eur(s) + '/Std'})",
                                     lambda n=n, s=s, g=g, i=i: self._lei_row(n, 1, s, g, i, edit=True))
        self.lmenu.addSeparator()
        self.lmenu.addAction("Andere …", lambda: self._lei_row("", 1, stundensatz(self.db), edit=True))

    def set_data(self, d):
        self._loading = True
        data = upgrade(d or empty())
        g = grund(self.db)
        self.lt.setRowCount(0)
        for l in data["leistungen"]:
            self._lei_row(l["taetigkeit"], l["stunden"], l["satz"], l.get("grund"), l.get("inkl"))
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
        self.fixc.setCurrentIndex(self.fixc.findData("satz" if not data.get("extra", True) else "beides" if data.get("fixkosten") else "eq"))
        self.auf.setValue(_f(data["aufschlag"]) if data.get("aufschlag") is not None else _f(g["aufschlag"]))
        self.rab.setValue(_f(data.get("rabatt")))
        self._loading = False
        self.update_result()

    def collect(self):
        d = empty()
        for r in range(self.lt.rowCount()):
            n = (self.lt.item(r, 0).text() if self.lt.item(r, 0) else "").strip()
            g, inkl = (self.lt.item(r, 3).data(Qt.UserRole) if self.lt.item(r, 3) else None) or (0, 1)
            d["leistungen"].append({"taetigkeit": n or "Arbeitszeit", "stunden": _num(self.lt.item(r, 1)),
                                    "satz": _num(self.lt.item(r, 2)), **({"grund": g, "inkl": inkl} if g else {})})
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
        d["fixkosten"], d["extra"] = self.fixc.currentData() != "eq", self.fixc.currentData() != "satz"
        d["aufschlag"] = self.auf.value()
        d["rabatt"] = self.rab.value()
        return d

    def _lei_row(self, name, std, satz, grund_=0, inkl=1, edit=False):
        was, self._loading = self._loading, True
        r = self.lt.rowCount()
        self.lt.insertRow(r)
        self.lt.setItem(r, 0, QTableWidgetItem(name))
        self.lt.setItem(r, 1, QTableWidgetItem(f"{_f(std):g}".replace(".", ",")))
        self.lt.setItem(r, 2, QTableWidgetItem(eur(_f(satz), False)))
        self._grund_zelle(self.lt, r, 3, grund_, inkl)
        s = QTableWidgetItem("")
        s.setFlags(Qt.ItemIsEnabled)
        s.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lt.setItem(r, 4, s)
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
            if self.lt.item(r, 4):
                self.lt.item(r, 4).setText(eur(lbetrag(l)))
        geraete = [self.eq.item(i) for i in range(self.eq.count()) if self.eq.item(i).data(Qt.UserRole)]
        self.b_alle.setEnabled(bool(geraete))
        self.b_alle.setText("Alle abwählen" if geraete and all(i.checkState() == Qt.Checked for i in geraete) else "Alles auswählen")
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
        warn = (f"<br><span style='color:#b91c1c'>" + img("warnung", "#b91c1c") + f"&nbsp; Dir bleibt weniger als die {eur(satz)} pro Stunde, die du in den "
                f"Grunddaten eingetragen hast.</span>" if sl is not None and satz and sl < satz - 0.5 else "")
        b = bedarf(self.db)
        dazu = t["abnutzung"] + t["fix"]
        if dazu >= 0.005 and b and d["leistungen"] and all(l["satz"] >= b["satz"] - 0.005 for l in d["leistungen"]):
            warn += (f"<br><span style='color:#b45309'>" + img("warnung", "#b45309") + f"&nbsp; Doppelt gerechnet? Deine Stundensätze decken "
                     f"Fixkosten und Equipment schon ab, hier kommen {eur(dazu)} noch einmal dazu. Umstellen: „Fixkosten, Equipment“ → "
                     "„sind im Stundensatz enthalten“.</span>")
        self.res.setText(
            f"<table cellspacing='0' cellpadding='1'>{body}</table>"
            f"<div style='margin-top:6px'>Selbstkosten {eur(t['selbstkosten'])}"
            + (f" (davon {eur(t['intern'])} Fixkosten und Equipment, im Stundensatz enthalten)" if t["intern"] - dazu >= 0.005 else "")
            + (f" · effektiver Stundenlohn <b>{eur(sl)}</b>" if sl is not None else "") + "</div>"
            f"<div style='font-size:17px; margin-top:4px'><b>Preis für den Kunden: {eur(t['gesamt'])}</b></div>"
            + warn)


# ---------------------------------------------------------------- Nachkalkulation (Anzeige)
class ComparePage(QWidget):
    """Geplant / tatsächlich / Unterschied – für einen Auftrag oder als Durchschnitt aller Aufträge der Kalkulation.
    Die Spalte „Tatsächlich“ startet mit den Positionen der Kalkulation und ist frei bearbeitbar. Beim Speichern landet
    alles im Auftrag. page: Reiter in „Kalkulationen“. jid: fester Auftrag (Fenster aus dem Auftrag heraus)."""
    ALLE = "alle"
    changed = Signal()
    ART, WERT = Qt.UserRole, Qt.UserRole + 1

    def __init__(self, main, page=None, jid=None):
        super().__init__()
        from .hilfe import InfoKnopf
        self.page, self.main, self.db = page, main, main.db
        self.cid, self.fix_jid = None, jid
        self.liste, self.offen, self._liste_jid = None, False, None
        self._loading = False
        self._v = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        r = QHBoxLayout()
        self.job = QComboBox()
        self.job.setMinimumWidth(340)
        self.job.activated.connect(self._picked)
        self.b_open = QPushButton("Auftrag öffnen")
        self.b_open.clicked.connect(lambda *_: self._oeffnen())
        if jid is None:
            r.addWidget(QLabel("Auftrag"))
            r.addWidget(self.job)
            r.addWidget(self.b_open)
        r.addWidget(InfoKnopf("nachkalkulation"))
        r.addStretch()
        self.b_mehr = QToolButton()
        self.b_mehr.setText("Mehr ▾")
        self.b_mehr.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self.b_mehr)
        self.a_ist = m.addAction("Echte Werte in die Kalkulation übernehmen …", self._uebernehmen)
        self.a_plan = m.addAction("Plan neu merken …", self._plan_neu)
        self.a_weg = m.addAction("Zuordnung zum Auftrag lösen …", self._loesen)
        self.b_mehr.setMenu(m)
        r.addWidget(self.b_mehr)
        lay.addLayout(r)
        self.info = _hint("Wähl oben einen Auftrag aus. Quittly merkt sich dafür den heutigen Stand der Kalkulation als Plan. "
                          "Danach trägst du ein, was es wirklich war.")
        lay.addWidget(self.info)
        self.t = _table(["Position", "Geplant", "Tatsächlich", "Unterschied"])
        for c in (1, 2, 3):
            self.t.setColumnWidth(c, 140)
        self.t.verticalHeader().setDefaultSectionSize(32)
        self.t.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.SelectedClicked |
                               QAbstractItemView.AnyKeyPressed)
        self.t.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.t.itemChanged.connect(self._geaendert)
        self.t.setContextMenuPolicy(Qt.CustomContextMenu)
        self.t.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.t, 1)
        self.bar = QWidget()
        b = QHBoxLayout(self.bar)
        b.setContentsMargins(0, 0, 0, 0)
        self.b_neu = QToolButton()
        self.b_neu.setText("+ Position ▾")
        self.b_neu.setPopupMode(QToolButton.InstantPopup)
        self.m_neu = QMenu(self.b_neu)
        self.m_neu.aboutToShow.connect(self._neu_menu)
        self.b_neu.setMenu(self.m_neu)
        self.b_del = QPushButton("Entfernen")
        self.b_del.clicked.connect(lambda *_: self._entfernen())
        self.b_timer = QPushButton("Vom Auftrags-Timer übernehmen")
        self.b_timer.clicked.connect(lambda *_: self._vom_timer())
        self.l_timer = _hint("")
        for w in (self.b_neu, self.b_del, self.b_timer):
            b.addWidget(w)
        b.addWidget(self.l_timer, 1)
        lay.addWidget(self.bar)
        self.res = QLabel()
        self.res.setObjectName("infoCard")
        self.res.setWordWrap(True)
        self.res.setTextFormat(Qt.RichText)
        self.res.setMargin(12)
        lay.addWidget(self.res)

    # ------------------------------------------------ Auswahl
    def fill(self, cid):
        """Auftragsliste füllen: zuerst die zugeordneten, dann alle anderen."""
        wahl = self.job.currentData() if cid == self.cid else None
        self.cid = cid
        self._loading = True
        self.job.clear()

        def name(j):
            return f"{iso_to_de(j['datum']) + ' · ' if j['datum'] else ''}{j['titel'] or '(ohne Titel)'}"
        eigene = auftraege(self.db, cid) if cid else []
        ids = {j["id"] for j in eigene}
        if not eigene:
            self.job.addItem("— Auftrag wählen —", None)
        if len(eigene) > 1:
            self.job.addItem(f"Durchschnitt aller {len(eigene)} Aufträge", self.ALLE)
        for j in eigene:
            self.job.addItem(name(j), j["id"])
        andere = [j for j in self.db.jobs() if j["id"] not in ids]
        if andere and eigene:
            self.job.insertSeparator(self.job.count())
        for j in andere:
            self.job.addItem("Zuordnen: " + name(j), j["id"])
        i = self.job.findData(wahl) if wahl == self.ALLE or wahl in ids else -1
        if i < 0 and eigene:
            i = self.job.findData(eigene[0]["id"])
        self.job.setCurrentIndex(max(i, 0))
        self._loading = False
        self.show_result()

    def _jid(self):
        d = self.fix_jid if self.fix_jid is not None else self.job.currentData()
        return d if d != self.ALLE else None

    def _picked(self, *_):
        jid = self._jid()
        if self._loading or not self.cid:
            return
        if self.page and jid != self._liste_jid and (self.offen or self.page.offen):    # als Plan zählt nur, was gespeichert ist
            ziel = self.job.currentData()
            if not self.page.darf_weg():
                self._loading = True
                self.job.setCurrentIndex(max(self.job.findData(self._liste_jid), 0))
                self._loading = False
                return
            self.job.setCurrentIndex(max(self.job.findData(ziel), 0))
        if jid:
            alt, _p = zuordnung(self.db, jid)
            if alt != self.cid:
                if alt:
                    k = load(self.db, alt)
                    if QMessageBox.question(self, "Schon zugeordnet", f"Dieser Auftrag gehört zur Kalkulation "
                                            f"„{k['_name']}“. Stattdessen hier zuordnen? Der gemerkte Plan wird dabei "
                                            "ersetzt.") != QMessageBox.Yes:
                        self.fill(self.cid)
                        return
                zuordnen(self.db, jid, self.cid)
                self.fill(self.cid)
                self.job.setCurrentIndex(self.job.findData(jid))
        self.show_result()

    def _oeffnen(self):
        if self._jid() and (not self.page or self.page.darf_weg()):
            self.main.open_item("job", self._jid(), self)
            self.show_result()

    def _loesen(self):
        jid = self._jid()
        if jid and QMessageBox.question(self, "Zuordnung lösen?", "Der gemerkte Plan und die Nachkalkulation für diesen Auftrag "
                                        "werden gelöscht. Zeiten, Fahrten und Rechnungen bleiben. Fortfahren?") == QMessageBox.Yes:
            zuordnen(self.db, jid, None)
            self.offen = False
            self.fill(self.cid)
            self.changed.emit()

    def _plan_neu(self):
        jid = self._jid()
        cid = zuordnung(self.db, jid)[0] if jid else None
        if not cid or (self.page and not self.page.darf_weg()):
            return
        if QMessageBox.question(self, "Plan neu merken?", "Der bisherige Plan für diesen Auftrag wird durch den aktuellen "
                                "Stand der Kalkulation ersetzt.\n\nSinnvoll, wenn du dich beim Planen vertippt hast. Hast du nur "
                                "länger gebraucht, lass den Plan so – sonst siehst du den Unterschied nicht mehr."
                                ) == QMessageBox.Yes:
            ist = gespeichert(self.db, jid)
            zuordnen(self.db, jid, cid)
            if ist:
                self.db.run("UPDATE calc_jobs SET ist=? WHERE job_id=?", (json.dumps(ist, ensure_ascii=False), jid))
            self.show_result()

    # ------------------------------------------------ Anzeige
    def _row(self, name, plan, ist, fmt, mehr_gut=False, bold=False, indent=False, art=None, wert=None, umbenennen=False):
        r = self.t.rowCount()
        self.t.insertRow(r)
        diff = None if plan is None or ist is None else ist - plan
        vals = [("      " if indent else "") + name, fmt(plan) if plan is not None else "–",
                fmt(ist) if ist is not None else "–",
                "" if diff is None or abs(diff) < 0.005 else ("+" if diff > 0 else "−") + fmt(abs(diff))]
        for c, v in enumerate(vals):
            it = QTableWidgetItem(v)
            it.setFlags(Qt.ItemIsEnabled | (Qt.ItemIsSelectable if art else Qt.NoItemFlags))
            it.setData(self.ART, art)
            it.setData(self.WERT, wert)
            if c:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if bold:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            if indent and c != 2:
                it.setForeground(QColor(T.d("#6b7280")))
            if (c == 2 and art in ("akt", "kost", "km")) or (c == 0 and umbenennen):
                it.setFlags(it.flags() | Qt.ItemIsEditable)
                it.setToolTip("Doppelklick zum Ändern")
                if c == 2:
                    it.setBackground(QColor(T.d("#fff7ed")))
            if c == 3 and v and mehr_gut is not None:
                gut = (diff > 0) == mehr_gut
                it.setForeground(QColor("#4ade80" if gut and T.dark() else "#15803d" if gut else
                                        "#f87171" if T.dark() else "#b91c1c"))
            self.t.setItem(r, c, it)

    def show_result(self):
        jid = self._jid()
        alle = self.fix_jid is None and self.job.currentData() == self.ALLE
        cid, plan = zuordnung(self.db, jid) if jid else (None, None)
        if jid and cid:
            if jid != self._liste_jid or not self.offen:
                self.liste, self._liste_jid, self.offen = ist_liste(self.db, jid, plan), jid, False
        else:
            self.liste, self._liste_jid, self.offen = None, None, False
        self._zeichnen(jid, plan, alle)

    def _zeichnen(self, jid, plan, alle=False):
        from . import timer
        je = []
        if alle:
            je = [(j, vergleich(self.db, j["id"])) for j in auftraege(self.db, self.cid)]
            fertig = [v for _j, v in je if v and v["ist"]["stunden"] and v["ist"]["preis"]]
            v = durchschnitt(fertig) if fertig else None
        else:
            v = compare(self.db, plan["daten"], jid, plan["summen"], self.liste) if self.liste else None
        self._v = v
        einzeln = bool(v and not alle)
        self.b_open.setEnabled(bool(jid))
        self.a_weg.setEnabled(einzeln)
        self.a_plan.setEnabled(einzeln)
        self.a_ist.setEnabled(bool(v))
        self.info.setVisible(not v and not alle)
        self.t.setVisible(bool(v))
        self.bar.setVisible(einzeln)
        self.res.setVisible(bool(v) or alle)
        if einzeln:
            std = timer.total(self.db, jid) / 3600
            self.b_timer.setEnabled(bool(std))
            self.l_timer.setText(f"Im Auftrag erfasst: {_hz(std)} Std" if std else "Im Auftrag sind noch keine Zeiten erfasst.")
        self._loading = True
        zeile_ = self.t.currentRow()
        self.t.setRowCount(0)
        if v:
            self._zeilen(v, einzeln)
        if 0 <= zeile_ < self.t.rowCount():
            self.t.setCurrentCell(zeile_, 2)
        self._loading = False
        if alle:
            self.res.setText(self._text_alle(je, v))
        elif v:
            self.res.setText(self._text(v))

    def _zeilen(self, c, aenderbar):
        p, i = c["plan"], c["ist"]

        def std(v):
            return _hz(v) + " Std"

        def km(v):
            return _hz(v) + " km"
        self._row("Arbeitszeit", p["stunden"], i["stunden"], std, bold=True)
        for a in list(c["plan_akt"]) + [x for x in c["ist_akt"] if x not in c["plan_akt"]]:
            self._row(a, c["plan_akt"].get(a, 0.0), c["ist_akt"].get(a, 0.0), std, indent=True,
                      art="akt" if aenderbar else None, wert=a, umbenennen=aenderbar and a not in c["plan_akt"])
        self._row("Gefahrene Kilometer", p["km"], i["km"], km, art="km" if aenderbar else None)
        self._row("Fahrtkosten", p["fahrt"], i["fahrt"], eur)
        self._row("Material & Ausgaben", p["material"], i["material"], eur, bold=True)
        if aenderbar:
            geplant = {}
            for m in zuordnung(self.db, self._jid())[1]["daten"]["material"]:
                geplant[m["text"] or "Material"] = geplant.get(m["text"] or "Material", 0.0) + _f(m["betrag"])
            namen = [k["text"] for k in self.liste["kosten"]]
            for n, k in enumerate(self.liste["kosten"]):
                erste = namen.index(k["text"]) == n
                self._row(k["text"], geplant.get(k["text"], 0.0) if erste else 0.0, k["betrag"], eur, indent=True, art="kost",
                          wert=n, umbenennen=k["text"] not in geplant)
            for t, b in geplant.items():
                if t not in namen:
                    self._row(t, b, 0.0, eur, indent=True, art="kost-plan", wert=t)
            for b in c["buchungen"]:
                self._row(f"Buchung: {b['beschreibung'] or b['kat_name'] or 'Ausgabe'}", 0.0, self.db.steuerlich(b), eur, indent=True,
                          art="buch", wert=b["id"])
        self._row("Abnutzung + Fixkosten (Schätzung)", p["intern"], i["intern"], eur, mehr_gut=None)
        self._row("Kosten gesamt", p["kosten"], i["kosten"], eur, bold=True)
        self._row(f"Preis ({c['quelle']})", p["preis"], i["preis"], eur, True, bold=True)
        self._row("Bleibt für deine Arbeit", p["rest"], i["rest"] if i["preis"] else None, eur, True, bold=True)
        self._row("Stundenlohn", p["lohn"], i["lohn"], eur, True, bold=True)

    def _text(self, c):
        p, i = c["plan"], c["ist"]
        vor = ("<b>Das sind noch die geplanten Werte.</b> Trag in der Spalte „Tatsächlich“ ein, was es wirklich war, oder hol die "
               "Zeiten vom Timer.<br>" if self.liste.get("neu") else "")
        if not i["stunden"]:
            return vor + "Noch keine Arbeitszeit eingetragen – deshalb gibt es keinen Stundenlohn."
        if not i["preis"]:
            return vor + "Noch nichts verrechnet – der tatsächliche Stundenlohn erscheint mit der Rechnung oder dem Angebot."
        txt = f"Tatsächlicher Stundenlohn <b>{eur(i['lohn'])}</b>"
        if p["lohn"] is not None:
            txt += f" statt geplant {eur(p['lohn'])}"
        txt += f". Bleiben sollen dir laut Grunddaten {eur(mindest_satz(self.db))} pro Stunde."
        if i["stunden"] > p["stunden"] * 1.1 and p["stunden"]:
            txt += f"<br>Du hast {_hz(i['stunden'] - p['stunden'])} Std länger gebraucht als kalkuliert."
        return vor + txt

    def _text_alle(self, je, v):
        import html
        z = []
        for j, x in je:
            lohn = x["ist"]["lohn"] if x else None
            z.append(f"<tr><td>{html.escape(j['titel'] or '(ohne Titel)')}</td><td align='right'>&nbsp;&nbsp;"
                     + (f"{_hz(x['ist']['stunden'])} Std</td><td align='right'>&nbsp;&nbsp;<b>{eur(lohn)}</b> pro Stunde"
                        if lohn is not None else "</td><td>&nbsp;&nbsp;zählt noch nicht mit (Zeiten oder Rechnung fehlen)")
                     + "</td></tr>")
        kopf = "" if v else "Noch kein Auftrag mit Zeiten und Rechnung – deshalb gibt es noch keinen Durchschnitt.<br>"
        return kopf + f"<table cellspacing='0' cellpadding='1'>{''.join(z)}</table>"

    # ------------------------------------------------ Werte ändern
    def _neu_zeichnen(self):
        from PySide6.QtCore import QTimer
        self.liste.pop("neu", None)
        self.offen = True
        self.changed.emit()
        QTimer.singleShot(0, self, lambda: self.liste and self._zeichnen(self._jid(), zuordnung(self.db, self._jid())[1]))

    def _geaendert(self, it):
        art, w = it.data(self.ART), it.data(self.WERT)
        if self._loading or not self.liste or not art:
            return
        if it.column() == 0:
            neu = it.text().strip()
            if neu and art == "akt" and neu != w:
                self.liste["akt"] = {neu if k == w else k: v for k, v in self.liste["akt"].items() if k != neu or k == w}
            elif neu and art == "kost":
                self.liste["kosten"][w]["text"] = neu
        else:
            roh = re.sub(r"(?i)std|km|€|eur|h", "", it.text()).strip().replace(" ", "")
            if "," in roh:
                roh = roh.replace(".", "").replace(",", ".")
            try:
                v = float(roh or 0)
                ok = 0 <= v <= 1_000_000
            except ValueError:
                ok = False
            if not ok:
                QMessageBox.information(self, "Wert", "Bitte eine Zahl eintragen, z. B. 7,5.")
            elif art == "akt":
                self.liste["akt"][w] = v
            elif art == "km":
                self.liste["km"], self.liste["km_hand"] = v, True
            else:
                self.liste["kosten"][w]["betrag"] = v
        self._neu_zeichnen()

    def _neu_menu(self):
        self.m_neu.clear()
        if not self.liste:
            return
        for n in rates(self.db):
            if n not in self.liste["akt"]:
                self.m_neu.addAction(f"Zeit: {amp(n)}", lambda n=n: self._neu_zeit(n))
        self.m_neu.addAction("Zeit: andere Tätigkeit …", lambda: self._neu_zeit(""))
        self.m_neu.addSeparator()
        self.m_neu.addAction("Kosten …", self._neu_kosten)
        self.m_neu.addAction("Fahrt ins Fahrtenbuch …", self._neu_fahrt)

    def _neu_zeit(self, name):
        if not name:
            name, ok = QInputDialog.getText(self, "Neue Position", "Tätigkeit:")
            name = name.strip()
            if not ok or not name:
                return
        std, ok = QInputDialog.getDouble(self, name, "Stunden:", 1, 0, 2000, 2)
        if ok:
            self.liste["akt"][name] = self.liste["akt"].get(name, 0.0) + std
            self._neu_zeichnen()

    def _neu_kosten(self):
        name, ok = QInputDialog.getText(self, "Kosten", "Wofür?\n(Zählt nur hier. Echte Ausgaben mit Beleg trägst du unter "
                                        "Buchungen ein, sie erscheinen dann von selbst.)")
        if not ok or not name.strip():
            return
        v, ok = QInputDialog.getDouble(self, name.strip(), "Betrag in €:", 0, 0, 1_000_000, 2)
        if ok:
            self.liste["kosten"].append({"text": name.strip(), "betrag": v})
            self._neu_zeichnen()

    def _neu_fahrt(self):
        from .dialogs import TripDialog
        jid = self._jid()
        dlg = TripDialog(self.db, None, self, job_id=jid)
        if dlg.exec():
            self.liste["km"] = sum(self.db.trip_km(t) for t in self.db.job_trips(jid))
            self.liste.pop("km_hand", None)
            self._neu_zeichnen()

    def _menu(self, pos):
        it = self.t.itemAt(pos)
        if not it or not it.data(self.ART) or not self.liste:
            return
        self.t.setCurrentItem(it)
        m = QMenu(self)
        if it.data(self.ART) == "buch":
            m.addAction("Buchung öffnen", self._entfernen)
        else:
            m.addAction("Ändern", lambda: self.t.editItem(self.t.item(it.row(), 2)))
            m.addAction("Entfernen", self._entfernen)
        m.exec(self.t.viewport().mapToGlobal(pos))

    def _entfernen(self):
        it = self.t.currentItem()
        art, w = (it.data(self.ART), it.data(self.WERT)) if it else (None, None)
        if art == "akt":
            self.liste["akt"].pop(w, None)
        elif art == "kost":
            self.liste["kosten"].pop(w)
        elif art == "km":
            self.liste["km"] = 0.0
        elif art == "buch":
            self.main.open_item("booking", w, self)
            self._zeichnen(self._jid(), zuordnung(self.db, self._jid())[1])
            return
        else:
            QMessageBox.information(self, "Entfernen", "Bitte zuerst eine Position anklicken, z. B. eine Tätigkeit.")
            return
        self._neu_zeichnen()

    def _vom_timer(self):
        from . import timer
        jid = self._jid()
        if self.offen and QMessageBox.question(self, "Zeiten übernehmen?", "Du hast hier schon etwas geändert. Die Stunden werden "
                                               "durch die Zeiten aus dem Auftrag ersetzt. Fortfahren?") != QMessageBox.Yes:
            return
        echt = {k: round(v / 3600, 2) for k, v in timer.per_activity(self.db, jid, only_open=False).items()}
        plan = zuordnung(self.db, jid)[1]["daten"]["leistungen"]
        self.liste["akt"] = {**{l["taetigkeit"]: 0.0 for l in plan}, **echt}
        fahrten = self.db.job_trips(jid)
        if fahrten:
            self.liste["km"] = sum(self.db.trip_km(t) for t in fahrten)
            self.liste.pop("km_hand", None)
        st = timer.running(self.db)
        if st and st["job_id"] == jid:
            QMessageBox.information(self, "Timer läuft noch", "Die gerade laufende Zeit ist noch nicht dabei. Stopp den Timer im "
                                    "Auftrag und übernimm die Zeiten dann noch einmal.")
        self._neu_zeichnen()

    # ------------------------------------------------ Speichern
    def abschliessen(self):
        w = QApplication.focusWidget()
        if w is not None and self.t.isAncestorOf(w):
            w.clearFocus()

    def sichern(self):
        """In den Auftrag schreiben. False = nicht gespeichert (Timer läuft oder abgebrochen)."""
        from . import timer
        self.abschliessen()
        jid = self._liste_jid
        if not self.offen or not jid:
            return True
        st = timer.running(self.db)
        if st and st["job_id"] == jid:
            QMessageBox.information(self, "Timer läuft", "Für diesen Auftrag läuft gerade der Timer. Bitte zuerst stoppen, dann "
                                    "speichern.")
            return False
        echt = timer.per_activity(self.db, jid, only_open=False)
        nach = {}
        for e in timer.entries(self.db, jid):
            if e["notiz"] == "Nachtrag":
                k = e["taetigkeit"] or "Arbeitszeit"
                nach[k] = nach.get(k, 0) + e["sekunden"]
        akt = self.liste["akt"]
        kuerzer = [f"{k}: {_hz(s / 3600)} → {_hz(akt.get(k, 0))} Std" for k, s in echt.items()
                   if s - nach.get(k, 0) > akt.get(k, 0) * 3600 + 30]
        if kuerzer and QMessageBox.question(
                self, "Erfasste Zeiten ändern?", "Im Auftrag stehen mehr Stunden, als du hier eingetragen hast. Sie werden "
                "angepasst:\n\n" + "\n".join(kuerzer) + "\n\nFortfahren?") != QMessageBox.Yes:
            return False
        for k in dict.fromkeys([*akt, *echt]):
            ist_stunden_setzen(self.db, jid, k, akt.get(k, 0.0))
        self.liste.pop("neu", None)
        self.db.run("UPDATE calc_jobs SET ist=? WHERE job_id=?", (json.dumps(self.liste, ensure_ascii=False), jid))
        self.offen = False
        self.show_result()
        self.changed.emit()
        return True

    def verwerfen(self):
        self.abschliessen()
        if self.offen:
            self.offen = False
            self.show_result()
        self.changed.emit()

    def _uebernehmen(self):
        v = self._v
        cid = self.cid or (zuordnung(self.db, self._jid())[0] if self._jid() else None)
        if not v or not cid:
            return
        if self.page:
            self.page.ed.abschliessen()
        jetzt = self.page.ed.collect() if self.page else load(self.db, cid)
        akt = {}
        for l in jetzt["leistungen"]:
            akt[l["taetigkeit"]] = akt.get(l["taetigkeit"], 0.0) + _f(l["stunden"])
        dlg = EchteWerteDialog(akt, _f(jetzt.get("fahrt_km")), v, self)
        if not dlg.exec():
            return
        stunden, km = dlg.werte()
        if self.page:
            self.page.ed.ist_werte(stunden, km)
            self.page.geaendert()
            self.page.sub.setCurrentIndex(0)                # ansehen, dann selbst speichern
            return
        ed = CalcEditor(self.main)
        ed.set_data(jetzt)
        ed.ist_werte(stunden, km)
        save(self.db, ed.collect(), cid)
        ed.deleteLater()
        QMessageBox.information(self, "Übernommen", f"Die Kalkulation „{jetzt['_name']}“ rechnet ab jetzt mit den echten "
                                "Werten. Der Plan dieses Auftrags bleibt, wie er war.")


class EchteWerteDialog(QDialog):
    """Welche tatsächlichen Werte sollen in die Kalkulation? Jede Zeile einzeln anhakbar."""

    def __init__(self, akt, km, v, parent=None):
        super().__init__(parent)
        from .dialogs import dialog_footer
        self.setWindowTitle("Echte Werte übernehmen")
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.addWidget(_hint("Ändert die Kalkulation für die nächsten Angebote. Bestehende Aufträge behalten ihren Plan. "
                            "Material trägst du bei Bedarf selbst nach, weil es aus einzelnen Posten besteht."))
        self.t = _table(["Wert", "Bisher", "Neu"])
        self.t.setColumnWidth(1, 110)
        self.t.setColumnWidth(2, 110)
        self.t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.z = []
        for a, h in v["ist_akt"].items():
            neu = round(h * 4) / 4 or 0.25                  # auf Viertelstunden
            if h and abs(neu - akt.get(a, 0)) >= 0.01:
                self._zeile(a, akt.get(a, 0.0), neu, "Std", a)
        if v["ist"]["km"] and abs(round(v["ist"]["km"]) - km) >= 1:
            self._zeile("Kilometer", km, float(round(v["ist"]["km"])), "km", None)
        lay.addWidget(self.t, 1)
        if not self.z:
            lay.addWidget(_hint("Die Kalkulation stimmt schon mit den echten Werten überein."))
        lay.addWidget(dialog_footer([], "Übernehmen", self.accept, "Abbrechen", self.reject))

    def _zeile(self, name, alt, neu, einheit, key):
        r = self.t.rowCount()
        self.t.insertRow(r)
        it = QTableWidgetItem(name)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked)
        self.t.setItem(r, 0, it)
        for c, w in ((1, alt), (2, neu)):
            x = QTableWidgetItem(f"{_hz(w)} {einheit}")
            x.setFlags(Qt.ItemIsEnabled)
            x.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.t.setItem(r, c, x)
        self.z.append((key, neu))

    def werte(self):
        stunden, km = {}, None
        for r, (key, neu) in enumerate(self.z):
            if self.t.item(r, 0).checkState() == Qt.Checked:
                if key is None:
                    km = neu
                else:
                    stunden[key] = neu
        return stunden, km


class NachkalkDialog(QDialog):
    """Nachkalkulation direkt aus dem Auftrag."""

    def __init__(self, main, jid, parent=None):
        super().__init__(parent)
        db = main.db
        cid, _p = zuordnung(db, jid)
        k = load(db, cid) if cid else None
        self.setWindowTitle(f"Nachkalkulation – {db.job(jid)['titel'] or ''}")
        self.resize(940, 720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        t = QLabel(f"Kalkulation „{k['_name']}“" if k else "Keine Kalkulation zugeordnet")
        t.setObjectName("dlgTitle")
        lay.addWidget(t)
        self.view = ComparePage(main, jid=jid)
        lay.addWidget(self.view, 1)
        r = QHBoxLayout()
        self.st = QLabel()
        self.st.setTextFormat(Qt.RichText)
        r.addWidget(self.st, 1)
        self.b_ueb, self.b_sav, self.b_abb = QPushButton("Übernehmen"), QPushButton("Speichern"), QPushButton("Abbrechen")
        self.b_sav.setObjectName("primary")
        self.b_ueb.clicked.connect(lambda *_: self.view.sichern())
        self.b_sav.clicked.connect(lambda *_: self.view.sichern() and self.accept())
        self.b_abb.clicked.connect(lambda *_: (self.view.verwerfen(), super(NachkalkDialog, self).reject()))
        for b in (self.b_ueb, self.b_sav, self.b_abb):
            b.setAutoDefault(False)
            r.addWidget(b)
        lay.addLayout(r)
        self.view.changed.connect(self._status)
        self.view.show_result()
        self._status()

    def _status(self):
        an = self.view.offen
        self.b_ueb.setEnabled(an)
        self.st.setText(f"<b style='color:{T.d('#b45309')}'>Nicht gespeichert</b>" if an else
                        f"<span style='color:{T.d('#15803d')}'>Gespeichert</span>")

    def reject(self):
        """Fenster-X oder Esc: nichts still verwerfen."""
        self.view.abschliessen()
        if self.view.offen:
            box = QMessageBox(QMessageBox.Question, "Nachkalkulation", "Du hast etwas geändert, aber noch nicht gespeichert.",
                              parent=self)
            sp = box.addButton("Speichern", QMessageBox.AcceptRole)
            vw = box.addButton("Verwerfen", QMessageBox.DestructiveRole)
            box.addButton("Hier bleiben", QMessageBox.RejectRole)
            box.setDefaultButton(sp)
            box.exec()
            if box.clickedButton() is sp:
                if not self.view.sichern():
                    return
            elif box.clickedButton() is not vw:
                return
        super().reject()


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
        self.ed.changed.connect(self.geaendert)
        self.sub = QTabWidget()
        self.sub.addTab(self.ed, "Kalkulation")
        self.cmp = ComparePage(main, self)
        self.cmp.changed.connect(self._status)
        self.sub.addTab(self.cmp, "Nachkalkulation")
        self.sub.currentChanged.connect(lambda i: i == 1 and (self.ed.abschliessen(), self.cmp.show_result()))
        rl.addWidget(self.sub, 1)
        # Übernehmen · Speichern · Abbrechen – wie in den Einstellungen
        self.offen = False
        self._zuletzt = ""
        self.leiste = QFrame()
        self.leiste.setObjectName("dlgFoot")
        fl = QHBoxLayout(self.leiste)
        fl.setContentsMargins(4, 10, 4, 6)
        self.st_lbl = QLabel()
        self.st_lbl.setTextFormat(Qt.RichText)
        fl.addWidget(self.st_lbl, 1)
        self.b_ueb, self.b_sav, self.b_abb = QPushButton("Übernehmen"), QPushButton("Speichern"), QPushButton("Abbrechen")
        self.b_sav.setObjectName("primary")
        self.b_ueb.setToolTip("Änderungen speichern und hier bleiben")
        self.b_sav.setToolTip("Änderungen speichern und zurück zum vorigen Bereich")
        self.b_abb.setToolTip("Änderungen verwerfen und zurück zum vorigen Bereich")
        for b, fn in ((self.b_ueb, self.sichern), (self.b_sav, self.speichern), (self.b_abb, self.abbrechen)):
            b.clicked.connect(lambda *_, f=fn: f())
            fl.addWidget(b)
        rl.addWidget(self.leiste)
        self.empty = QLabel("Noch keine Kalkulation – „+ Neue Kalkulation“ legt eine an (z. B. „Hochzeit ganztags“). "
                            "Trag vorher unter Grunddaten deine Stundensätze ein.")
        self.empty.setObjectName("hint")
        self.empty.setWordWrap(True)
        rl.addWidget(self.empty)
        rl.addStretch()
        split.addWidget(right)
        split.setSizes([205, 1035])
        lay.addWidget(split)

    # ------------------------------------------------ Speichern
    def geaendert(self):
        if self.cur:
            self.offen = True
            self._status()

    def _status(self):
        offen = self.offen or self.cmp.offen
        self.b_ueb.setEnabled(offen)
        if offen:
            self.st_lbl.setText(f"<b style='color:{T.d('#b45309')}'>Nicht gespeichert</b>")
        else:
            self.st_lbl.setText(f"<span style='color:{T.d('#15803d')}'>Gespeichert{self._zuletzt}</span>")

    def sichern(self):
        """Speichern und bleiben. False = Nachkalkulation konnte nicht gespeichert werden (Hinweis kam schon)."""
        self.ed.abschliessen()
        if not self.cmp.sichern():
            return False
        if self.cur and self.offen:
            d = self.ed.collect()
            save(self.db, d, self.cur)
            self._zuletzt = f" um {datetime.now():%H:%M}"
            for i in range(self.list.count()):
                it = self.list.item(i)
                if it.data(Qt.UserRole) == self.cur:
                    it.setText(f"{self.title.text()}\n{eur(totals(self.db, d)['gesamt'])}")
        self.offen = False
        self._status()
        return True

    def verwerfen(self):
        self.ed.abschliessen()
        self.offen = False
        self.cmp.verwerfen()
        if self.cur:
            self._laden(self.cur)

    def _zurueck(self):
        t = self.main.tabs
        t.setCurrentIndex(t.vorher if t.vorher is not None and t.vorher != t.currentIndex() else 0)

    def speichern(self):
        if self.sichern():
            self._zurueck()

    def abbrechen(self):
        self.verwerfen()
        self._zurueck()

    def darf_weg(self):
        """Ungespeicherte Änderungen? Nachfragen. False = hier bleiben."""
        self.ed.abschliessen()
        self.cmp.abschliessen()
        if not (self.offen or self.cmp.offen) or not self.cur:
            return True
        box = QMessageBox(QMessageBox.Question, "Kalkulation", f"{'Die Nachkalkulation zu ' if not self.offen else ''}"
                          f"„{self.title.text()}“ wurde geändert, aber noch nicht gespeichert.", parent=self)
        sp = box.addButton("Speichern", QMessageBox.AcceptRole)
        vw = box.addButton("Verwerfen", QMessageBox.DestructiveRole)
        box.addButton("Hier bleiben", QMessageBox.RejectRole)
        box.setDefaultButton(sp)
        box.exec()
        if box.clickedButton() is sp:
            return self.sichern()
        if box.clickedButton() is vw:
            self.verwerfen()
            return True
        return False

    # ------------------------------------------------ Liste
    def refresh(self):
        cur = self.cur
        self.list.blockSignals(True)
        self.list.clear()
        for t in templates(self.db):
            d = upgrade(json.loads(t["daten"] or "{}"))
            it = QListWidgetItem(f"{t['name'] or '(ohne Name)'}\n{eur(totals(self.db, d)['gesamt'])}")
            it.setData(Qt.UserRole, t["id"])
            self.list.addItem(it)
        ids = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        has = bool(ids)
        for w in (self.sub, self.b_prod, self.b_ang, self.b_re, self.title, self.leiste):
            w.setVisible(has)
        self.empty.setVisible(not has)
        if has:
            self.list.setCurrentRow(ids.index(cur) if cur in ids else 0)
        self.list.blockSignals(False)
        if has and self.offen and cur in ids:       # ungespeicherte Eingaben nicht überschreiben
            self.cmp.fill(cur)
        elif has:
            self._laden(ids[self.list.currentRow()])
        else:
            self.cur, self.offen, self.cmp.offen = None, False, False

    def _zeile_waehlen(self, cid):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == cid:
                self.list.setCurrentRow(i)
        self.list.blockSignals(False)

    def load_current(self, row):
        it = self.list.item(row)
        if not it:
            return
        cid = it.data(Qt.UserRole)
        if cid != self.cur and not self.darf_weg():
            self._zeile_waehlen(self.cur)
            return
        self._laden(cid)

    def _laden(self, cid):
        if cid != self.cur:
            self._zuletzt = ""
        self.cur = cid
        d = load(self.db, cid)
        self.title.setText(d["_name"])
        self.ed.set_data(d)
        self.offen = False
        self._status()
        self.cmp.fill(cid)

    def new(self):
        if not self.darf_weg():
            return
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
        if self.cur != it.data(Qt.UserRole):        # „Hier bleiben“ gewählt
            return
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
        if not self.darf_weg():
            return
        d = load(self.db, self.cur)
        self.cur = save(self.db, d, name=d["_name"] + " (Kopie)")
        self.refresh()

    def delete(self):
        n = len(auftraege(self.db, self.cur))
        extra = f" Sie gehört zu {n} Auftrag/Aufträgen, deren gemerkter Plan geht dabei verloren." if n else ""
        if QMessageBox.question(self, "Löschen?", f"Diese Kalkulation löschen?{extra}") == QMessageBox.Yes:
            self.db.run("DELETE FROM calc_jobs WHERE calc_id=?", (self.cur,))
            self.db.run("DELETE FROM calculations WHERE id=?", (self.cur,))
            self.cur, self.offen = None, False
            self.refresh()

    def to_product(self):
        if not self.sichern():                      # Produkt und Kalkulation sollen zusammenpassen
            return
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
        if not self.sichern():
            return
        d = self.ed.collect()
        items = to_items(self.db, d, mode, self.title.text())
        dlg = D.DocumentDialog(self.db, typ, None, self, preset={"items": items, "betreff": self.title.text()})
        dlg.exec()
        if dlg.did:                                 # geplante Stunden für den späteren Vergleich merken
            self.db.run("UPDATE documents SET kalk_id=?, kalk_plan=? WHERE id=?",
                        (self.cur, json.dumps(plan_von(self.db, d), ensure_ascii=False), dlg.did))
        self.main.changed()
