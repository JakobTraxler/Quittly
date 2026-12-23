"""Nummernformat für Rechnungen und Angebote: aus Bausteinen zusammengesetzt, ohne Kürzel oder Formeln."""
import json
import re
from datetime import date

# Bausteine je Art: Text · Zeichen · Jahr · Zeichen · Nummer (mit Nullen aufgefüllt)
JAHR = [("4", "2026"), ("2", "26"), ("0", "kein Jahr")]
ZEICHEN = [("", "nichts"), ("-", "-  (Bindestrich)"), ("/", "/  (Schrägstrich)"), (".", ".  (Punkt)"),
           ("_", "_  (Unterstrich)"), (" ", "Leerzeichen")]
STANDARD = {"Rechnung": dict(text="RE", z1="-", jahr="4", z2="", stellen=4, neu=True, start=1000),
            "Angebot": dict(text="AN", z1="-", jahr="4", z2="", stellen=4, neu=True, start=1000)}


def _k(typ):
    return "rechnung" if typ == "Rechnung" else "angebot"


def laden(db, typ):
    f = dict(STANDARD[typ])
    try:
        f.update(json.loads(db.setting(f"{_k(typ)}_nummernformat", "") or "{}"))
    except ValueError:
        pass
    try:
        f["start"] = max(int(db.setting(f"{_k(typ)}_nummer_start", "1000") or 1000), 1)
    except ValueError:
        f["start"] = 1000
    if f["jahr"] == "0":
        f["neu"] = False            # ohne Jahr darf die Zählung nie neu beginnen (sonst doppelte Nummern)
    return f


def speichern(db, typ, f, naechste=None, jahr=None):
    """Format merken; naechste = gewünschte nächste Nummer für das angegebene Jahr."""
    db.set_setting(f"{_k(typ)}_nummernformat", json.dumps({k: f[k] for k in ("text", "z1", "jahr", "z2", "stellen", "neu")},
                                                           ensure_ascii=False))
    db.set_setting(f"{_k(typ)}_nummer_start", int(f["start"]))
    if naechste is not None:
        w = _wunsch(db, typ)
        w[_reihe(f, jahr or date.today().year)] = int(naechste)
        db.set_setting(f"{_k(typ)}_nummer_wunsch", json.dumps(w, ensure_ascii=False))


def _wunsch(db, typ):
    try:
        return json.loads(db.setting(f"{_k(typ)}_nummer_wunsch", "") or "{}")
    except ValueError:
        return {}


def _jahr_text(f, jahr):
    return {"4": f"{int(jahr):04d}", "2": f"{int(jahr) % 100:02d}"}.get(f["jahr"], "")


def _reihe(f, jahr):
    """Kennung einer Zählreihe: bei jährlichem Neubeginn eine pro Jahr, sonst eine gemeinsame."""
    return bauen(f, jahr, None) if f["neu"] else "alle:" + "|".join((f["text"], f["z1"], f["jahr"], f["z2"]))


def bauen(f, jahr, n):
    """Nummer zusammensetzen; n=None liefert nur den Teil vor der laufenden Zahl."""
    j = _jahr_text(f, jahr)
    kopf = f["text"] + (f["z1"] if f["text"] else "")
    if j:
        kopf += j + f["z2"]
    return kopf + (f"{n:0{int(f['stellen'])}d}" if n is not None else "")


def _muster(f, jahr=None):
    """Regulärer Ausdruck, der Nummern dieses Formats erkennt (jahr=None: jedes Jahr)."""
    j = {"4": r"\d{4}", "2": r"\d{2}"}.get(f["jahr"], "") if jahr is None else re.escape(_jahr_text(f, jahr))
    kopf = re.escape(f["text"] + (f["z1"] if f["text"] else ""))
    return re.compile("^" + kopf + (j + re.escape(f["z2"]) if j else "") + r"(\d+)$")


def vergeben(db, typ, f, jahr):
    """Alle laufenden Zahlen, die es in dieser Zählreihe schon gibt."""
    m = _muster(f, jahr if f["neu"] else None)
    out = set()
    for r in db.q("SELECT nummer FROM documents WHERE typ=? AND nummer<>''", (typ,)):
        t = m.match(r["nummer"] or "")
        if t:
            out.add(int(t.group(1)))
    return out


def kleinste(db, typ, f, jahr):
    """Kleinste Zahl, mit der es fortlaufend weitergehen kann (0 = noch keine Rechnung in dieser Reihe)."""
    v = vergeben(db, typ, f, jahr)
    return max(v) + 1 if v else 0


def naechste_zahl(db, typ, jahr, f=None):
    f = f or laden(db, typ)
    wunsch = _wunsch(db, typ).get(_reihe(f, jahr))
    n = kleinste(db, typ, f, jahr)
    if wunsch:
        return max(int(wunsch), n)
    return n or f["start"]


def naechste(db, typ, jahr, f=None):
    """Nächste freie Nummer als Text. Eine Nummer wird nie zweimal vergeben."""
    f = f or laden(db, typ)
    n = naechste_zahl(db, typ, jahr, f)
    while db.one("SELECT 1 FROM documents WHERE nummer=?", (bauen(f, jahr, n),)):
        n += 1
    return bauen(f, jahr, n)


def fehler(f):
    """Verständlicher Hinweis, warum ein Format nicht geht ('' = alles in Ordnung)."""
    if re.search(r'[\\:*?"<>|]', f["text"]):
        return "Im Text am Anfang bitte nur Buchstaben, Zahlen und - / . _ verwenden."
    if not f["text"].strip() and f["jahr"] == "0":
        return "Ohne Text und ohne Jahr besteht die Nummer nur aus einer Zahl. Das geht, ist aber leicht zu verwechseln."
    if f["text"][-1:].isdigit() and not f["z1"]:
        return "Der Text endet mit einer Ziffer. Bitte ein Zeichen danach wählen, sonst verschwimmt die Nummer."
    return ""
