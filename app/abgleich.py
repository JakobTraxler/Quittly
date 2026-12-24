"""Zahlungsabgleich: Rechnungen mit Bankumsätzen verknüpfen (keine Doppelzählung) + Aufräumen."""
import json
import re

from .core import iso_to_de


def _norm(s):
    return re.sub(r"[^a-z0-9äöüß]", "", (s or "").lower())


def score(db, d, b, total=None):
    """Wie gut passt Bankumsatz b zur Rechnung d? 0 = gar nicht."""
    total = db.document_total(d["id"]) if total is None else total
    want_art = "A" if total < 0 else "E"       # Stornorechnung = Geld geht zurück an den Kunden
    if b["art"] != want_art or abs(b["betrag"] - abs(total)) > 0.01:
        return 0
    sc = 1
    text = _norm((b["beschreibung"] or "") + " " + (b["notiz"] or ""))
    nr = _norm(d["nummer"])
    digits = re.sub(r"\D", "", d["nummer"] or "")
    if nr and nr in text:
        sc += 5
    elif digits:
        zahlen = re.findall(r"\d+", (b["beschreibung"] or "") + " " + (b["notiz"] or ""))
        if digits in zahlen or (len(digits) >= 6 and digits in text):
            sc += 4                             # die ganze Nummer steht im Text
        elif len(digits) >= 4 and digits[-4:] in zahlen:
            sc += 2                             # nur die letzten vier Ziffern – ein Vorschlag, aber nicht sicher
    names = []
    if d["contact_id"]:
        c = db.one("SELECT firma, name FROM contacts WHERE id=?", (d["contact_id"],))
        if c:
            names += [c["firma"], c["name"]]
    names += (d["empfaenger"] or "").split("\n")[:2]
    for n in names:
        for tok in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", n or ""):
            if _norm(tok) in text and _norm(tok) not in ("gmbh", "marketing", "veranstaltungs"):
                sc += 2
                break
        else:
            continue
        break
    if d["datum"] and b["datum"] >= d["datum"]:
        sc += 1
    return sc


def candidates(db, d):
    """Unverknüpfte Bank-Eingänge, sortiert nach Passgenauigkeit."""
    total = db.document_total(d["id"])
    rows = db.q("SELECT * FROM bookings WHERE art=? AND invoice_id IS NULL AND bank_ref IS NOT NULL "
                "AND bank_ref NOT LIKE 'wiederkehrend:%' AND bank_ref NOT LIKE 'verkauf:%' AND bank_ref NOT LIKE 'gebuehr:%'",
                ("A" if total < 0 else "E",))
    out = [(score(db, d, b, total), b) for b in rows]
    return sorted([x for x in out if x[0] > 0], key=lambda x: (-x[0], x[1]["datum"]))


def link_payment(db, d, b):
    """Rechnung d ist durch Bankumsatz b bezahlt."""
    for g in db.q("SELECT id FROM bookings WHERE invoice_id=? AND bank_ref IS NULL", (d["id"],)):
        db.delete_booking(g["id"])           # automatisch erzeugte Einnahme entfernen
    if b["art"] == "A":
        k = db.one("SELECT id FROM categories WHERE art='A' AND name LIKE 'Storno%' LIMIT 1")
        kat = k["id"] if k else b["kategorie_id"]
    else:
        kat = db.one("SELECT id FROM categories WHERE art='E' ORDER BY sort, id LIMIT 1")["id"]
    old = b["notiz"] or ""
    db.run("UPDATE bookings SET invoice_id=?, kategorie_id=?, contact_id=COALESCE(contact_id, ?), notiz=? WHERE id=?",
           (d["id"], kat, d["contact_id"], (old + ("\n" if old else "") + f"Zahlung zu {d['nummer']}").strip(), b["id"]))
    if d["pdf_pfad"] and not db.one("SELECT 1 FROM attachments WHERE booking_id=? AND pfad=?", (b["id"], d["pdf_pfad"])):
        db.link_attachment(b["id"], d["pdf_pfad"], d["pdf_pfad"].split("/")[-1])
    db.run("UPDATE documents SET status='Bezahlt', bezahlt_am=?, bezahlt_ohne_buchung=0 WHERE id=?", (b["datum"], d["id"]))


def link_gebuehr(db, d, b):
    """Zahlungsdienst (PayPal, SumUp …) hat seine Gebühr abgezogen: volle Einnahme buchen, Gebühr als Ausgabe."""
    voll = abs(db.document_total(d["id"]))
    gebuehr = round(voll - b["betrag"], 2)
    k = db.one("SELECT id FROM categories WHERE art='A' AND name LIKE 'Übrige%' ORDER BY sort, id LIMIT 1")
    db.run("UPDATE bookings SET betrag=? WHERE id=?", (voll, b["id"]))
    link_payment(db, d, db.one("SELECT * FROM bookings WHERE id=?", (b["id"],)))
    db.save_booking(dict(art="A", datum=b["datum"], betrag=gebuehr, beschreibung=f"Gebühr Zahlungsdienst zu {d['nummer']}",
                         kategorie_id=k["id"] if k else db.unassigned_category("A"), contact_id=None,
                         zahlungsart=b["zahlungsart_name"] or b["zahlungsart"], privatanteil=0,
                         notiz=f"{voll:.2f} € verrechnet, {b['betrag']:.2f} € angekommen".replace(".", ","), invoice_id=None,
                         bank_ref=f"gebuehr:{b['id']}", privat=0))


_DIENST = re.compile(r"paypal|sumup|stripe|klarna|zettle|mollie|wise|square", re.I)


def gebuehr_proposals(db, docs, linked, used):
    """Eingang etwas kleiner als die Rechnung und von einem Zahlungsdienst: Gebühr vorschlagen (nie als „sicher“)."""
    out = []
    banks = db.q("SELECT * FROM bookings WHERE art='E' AND bank_ref IS NOT NULL AND invoice_id IS NULL AND betrag>0")
    for d in docs:
        if d["id"] in linked or ("d", d["id"]) in used or d["status"] != "Offen":
            continue
        voll = db.document_total(d["id"])
        for b in banks:
            text = f"{b['beschreibung'] or ''} {b['notiz'] or ''}"
            if ("b", b["id"]) in used or not _DIENST.search(text) or b["datum"] < (d["datum"] or ""):
                continue
            diff = round(voll - b["betrag"], 2)
            if not 0.005 < diff <= max(voll * 0.05 + 0.5, 0.6):
                continue
            used |= {("d", d["id"]), ("b", b["id"])}
            out.append(dict(art="Zahlung zuordnen", text=f"{d['nummer']} ↔ {iso_to_de(b['datum'])}: {b['beschreibung']}",
                            detail=f"{voll:.2f} € verrechnet, {b['betrag']:.2f} € angekommen – {diff:.2f} € als Gebühr buchen"
                            .replace(".", ","), sicher=False, booking_id=b["id"], nummern=d["nummer"],
                            apply=lambda d=d, b=b: link_gebuehr(db, d, b)))
            break
    return out


def link_multi(db, b, docs):
    """Ein Bankeingang bezahlt mehrere Rechnungen (Sammelzahlung)."""
    for d in docs:
        for g in db.q("SELECT id FROM bookings WHERE invoice_id=? AND bank_ref IS NULL", (d["id"],)):
            db.delete_booking(g["id"])       # automatisch erzeugte Einnahmen entfernen (sonst doppelt)
    db.set_allocations(b["id"], [(d["id"], abs(db.document_total(d["id"]))) for d in docs])
    kat = db.one("SELECT id FROM categories WHERE art='E' ORDER BY sort, id LIMIT 1")["id"]
    old = b["notiz"] or ""
    nrs = ", ".join(d["nummer"] for d in docs)
    db.run("UPDATE bookings SET kategorie_id=?, contact_id=COALESCE(contact_id, ?), notiz=? WHERE id=?",
           (kat, docs[0]["contact_id"], (old + ("\n" if old else "") + f"Sammelzahlung zu {nrs}").strip(), b["id"]))
    for d in docs:
        if d["pdf_pfad"] and not db.one("SELECT 1 FROM attachments WHERE booking_id=? AND pfad=?",
                                        (b["id"], d["pdf_pfad"])):
            db.link_attachment(b["id"], d["pdf_pfad"], d["pdf_pfad"].split("/")[-1])


def multi_proposals(db, docs, linked, used):
    """Sammelzahlungen erkennen: Rechnungsnummern im Verwendungszweck oder Summe zweier/dreier offener Rechnungen
    desselben Kunden."""
    from itertools import combinations
    open_docs = [d for d in docs if d["id"] not in linked and ("d", d["id"]) not in used
                 and db.document_total(d["id"]) > 0]
    if len(open_docs) < 2:
        return []
    totals = {d["id"]: round(db.document_total(d["id"]), 2) for d in open_docs}
    out = []
    banks = db.q("SELECT * FROM bookings WHERE art='E' AND bank_ref IS NOT NULL AND invoice_id IS NULL "
                 "AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.booking_id=bookings.id)")
    for b in banks:
        if ("b", b["id"]) in used:
            continue
        text = _norm((b["beschreibung"] or "") + " " + (b["notiz"] or ""))
        amount = round(b["betrag"], 2)
        avail = [d for d in open_docs if ("d", d["id"]) not in used]
        hit = [d for d in avail if d["nummer"] and _norm(d["nummer"]) in text]
        choice, sicher = None, False
        if len(hit) >= 2 and abs(sum(totals[d["id"]] for d in hit) - amount) < 0.01:
            choice, sicher = hit, True
        else:
            by_contact = {}
            for d in avail:
                if d["contact_id"] and (not d["datum"] or d["datum"] <= b["datum"]):
                    by_contact.setdefault(d["contact_id"], []).append(d)
            for cid, ds in by_contact.items():
                if len(ds) < 2:
                    continue
                c = db.one("SELECT firma, name FROM contacts WHERE id=?", (cid,))
                toks = [_norm(t) for t in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", f"{c['firma']} {c['name']}" if c else "")]
                if not any(t and t in text and t not in ("gmbh", "marketing") for t in toks):
                    continue
                for n in (2, 3):
                    for combo in combinations(ds[:12], n):
                        if abs(sum(totals[d["id"]] for d in combo) - amount) < 0.01:
                            choice = list(combo)
                            break
                    if choice:
                        break
                if choice:
                    break
        if not choice:
            continue
        used |= {("b", b["id"])} | {("d", d["id"]) for d in choice}
        nrs = " + ".join(d["nummer"] for d in choice)
        out.append(dict(art="Sammelzahlung zuordnen",
                        text=f"{nrs} ↔ Bank {iso_to_de(b['datum'])}: {b['beschreibung']}",
                        detail=f"eine Zahlung für {len(choice)} Rechnungen, bezahlt am {iso_to_de(b['datum'])}",
                        sicher=sicher, booking_id=b["id"], nummern=nrs,
                        apply=lambda b=b, ds=choice: link_multi(db, b, ds)))
    return out


_cache = {}


def proposals(db):
    """Vorschläge (zwischengespeichert, bis sich in der Datenbank etwas ändert)."""
    key = (id(db), db.con.total_changes)
    if _cache.get("key") != key:
        _cache["key"], _cache["val"] = key, _proposals(db)
    return list(_cache["val"])


ART_ZAHLUNG = ("Zahlung zuordnen", "Sammelzahlung zuordnen")
ART_DOPPELT = "Doppelte Buchung zusammenführen"


def open_proposals(db):
    """Vorschläge, die nach einem Import gezeigt werden (Zahlungen und doppelte Buchungen)."""
    return [p for p in proposals(db) if p["art"] in ART_ZAHLUNG + (ART_DOPPELT,)]


def _words(t):
    return {w for w in re.findall(r"[a-zäöüß0-9]{4,}", (t or "").lower())
            if w not in ("gmbh", "monatlich", "zahlung", "rechnung", "verkauf", "abos")}


def double_proposals(db):
    """Von Quittly angelegte Buchung (Abo, Equipment-Verkauf) und derselbe Umsatz aus dem Bankimport."""
    from datetime import date
    out, used = [], set()
    own = db.q("SELECT * FROM bookings WHERE (bank_ref LIKE 'wiederkehrend:%' OR bank_ref LIKE 'verkauf:%')"
               " ORDER BY datum")
    if not own:
        return out
    bank = db.q("SELECT * FROM bookings WHERE bank_ref IS NOT NULL AND bank_ref NOT LIKE 'wiederkehrend:%' "
                "AND bank_ref NOT LIKE 'verkauf:%'")
    nein = set(json.loads(db.setting("nicht_doppelt") or "[]"))
    for a in own:
        best = None
        for b in bank:
            if f"{a['id']}-{b['id']}" in nein or b["id"] in used or b["art"] != a["art"] or abs(b["betrag"] - a["betrag"]) > 0.005:
                continue
            try:
                tage = abs((date.fromisoformat(b["datum"]) - date.fromisoformat(a["datum"])).days)
            except ValueError:
                continue
            if tage > 10:
                continue
            name = bool(_words(a["beschreibung"]) & _words((b["beschreibung"] or "") + " " + (b["notiz"] or "")))
            if not name and a["zahlungsart"] != "Bank":
                continue
            if best is None or (name, -tage) > best[0]:
                best = ((name, -tage), b)
        if not best:
            continue
        b, sicher = best[1], best[0][0]
        used.add(b["id"])
        out.append(dict(art=ART_DOPPELT, booking_id=b["id"], nummern=f"doppelt mit „{a['beschreibung']}“", sicher=sicher,
                        text=f"„{a['beschreibung']}“ ({iso_to_de(a['datum'])}) ↔ Bank {iso_to_de(b['datum'])}: "
                             f"{b['beschreibung']}",
                        detail="Der Bankumsatz bleibt, die selbst angelegte Buchung wird entfernt",
                        apply=lambda a=a, b=b: merge_double(db, a, b),
                        ablehnen=lambda a=a, b=b: not_double(db, a["id"], b["id"])))
    return out


def not_double(db, a, b):
    """Merken: diese zwei Buchungen gehören nicht zusammen (Vorschlag kommt nicht wieder)."""
    db.set_setting("nicht_doppelt", json.dumps(json.loads(db.setting("nicht_doppelt") or "[]") + [f"{a}-{b}"]))


def merge_double(db, a, b):
    """a (von Quittly angelegt) in b (Bankumsatz) aufgehen lassen: Kategorie, Kontakt, Auftrag, Belege übernehmen."""
    a = db.one("SELECT * FROM bookings WHERE id=?", (a["id"],))
    b = db.one("SELECT * FROM bookings WHERE id=?", (b["id"],))
    if not a or not b:
        return
    k = db.one("SELECT name FROM categories WHERE id=?", (b["kategorie_id"],)) if b["kategorie_id"] else None
    kat = a["kategorie_id"] if a["kategorie_id"] and (not k or k["name"] == "Nicht zugeordnet") else b["kategorie_id"]
    notiz = "\n".join(x for x in (b["notiz"], a["notiz"] if a["notiz"] != "wiederkehrend" else "") if x)
    db.run("UPDATE bookings SET kategorie_id=?, contact_id=COALESCE(contact_id,?), job_id=COALESCE(job_id,?), "
           "privatanteil=CASE WHEN COALESCE(privatanteil,0)=0 THEN ? ELSE privatanteil END, "
           "steuerjahr=COALESCE(steuerjahr,?), leistungsdatum=COALESCE(leistungsdatum,?), notiz=? WHERE id=?",
           (kat, a["contact_id"], a["job_id"], a["privatanteil"] or 0, a["steuerjahr"], a["leistungsdatum"], notiz, b["id"]))
    db.run("UPDATE attachments SET booking_id=? WHERE booking_id=?", (b["id"], a["id"]))
    db.run("UPDATE equipment SET verkauf_buchung=? WHERE verkauf_buchung=?", (b["id"], a["id"]))
    if db.one("SELECT 1 FROM equipment WHERE booking_id=?", (a["id"],)) and \
            not db.one("SELECT 1 FROM equipment WHERE booking_id=?", (b["id"],)):
        db.run("UPDATE equipment SET booking_id=? WHERE booking_id=?", (b["id"], a["id"]))
    db.delete_booking(a["id"])
    db.sync_equipment(b["id"])


def _proposals(db):
    """Vorschläge für den Abgleich-Dialog. Liste von dicts (art, text, apply)."""
    out = []
    used = set()
    docs = db.q("SELECT * FROM documents WHERE typ='Rechnung' AND nummer<>'' AND status IN ('Offen','Bezahlt')")
    linked = {r["document_id"] for r in db.q("SELECT p.document_id FROM payments p JOIN bookings b "
                                             "ON b.id=p.booking_id WHERE b.bank_ref IS NOT NULL")}
    pairs = []
    for d in docs:
        if d["id"] in linked:
            continue
        for sc, b in candidates(db, d):
            if sc >= 3:
                pairs.append((sc, d, b))
    for sc, d, b in sorted(pairs, key=lambda x: -x[0]):
        if ("d", d["id"]) in used or ("b", b["id"]) in used:
            continue
        used |= {("d", d["id"]), ("b", b["id"])}
        dup = db.one("SELECT COUNT(*) n FROM bookings WHERE invoice_id=? AND bank_ref IS NULL", (d["id"],))["n"]
        txt = (f"{d['nummer']} ({(d['empfaenger'] or '').split(chr(10))[0]}) ↔ Bank {iso_to_de(b['datum'])}: "
               f"{b['beschreibung']} {('– ' + b['notiz']) if b['notiz'] else ''}")
        hint = "doppelte Einnahme wird entfernt, " if dup else ""
        out.append(dict(art="Zahlung zuordnen", text=txt, detail=f"{hint}bezahlt am {iso_to_de(b['datum'])}",
                        sicher=sc >= 5, booking_id=b["id"], nummern=d["nummer"],
                        apply=lambda d=d, b=b: link_payment(db, d, b)))
    out += multi_proposals(db, docs, linked, used)
    out += gebuehr_proposals(db, docs, linked, used)
    out += double_proposals(db)
    for b in db.q("SELECT * FROM bookings WHERE bank_ref IS NOT NULL AND ABS(betrag) < 0.005"):
        out.append(dict(art="0-€-Infozeile löschen", text=f"{iso_to_de(b['datum'])}: {(b['beschreibung'] or '')[:90]}",
                        detail="Info der Bank, kein Geldfluss", sicher=True,
                        apply=lambda b=b: db.delete_booking(b["id"])))
    for d in db.q("SELECT * FROM documents WHERE importiert=1"):
        if abs(db.document_total(d["id"])) < 0.005:
            def rm(d=d):
                for g in db.q("SELECT id FROM bookings WHERE invoice_id=?", (d["id"],)):
                    db.delete_booking(g["id"])
                db.run("DELETE FROM document_items WHERE document_id=?", (d["id"],))
                db.run("DELETE FROM documents WHERE id=?", (d["id"],))
            out.append(dict(art="Fehlimport entfernen", text=f"{d['nummer']} – 0,00 € (vermutlich Mahnung)",
                            detail="Dokument + 0-€-Einnahme löschen", sicher=True, apply=rm))
    return out


def booking_hints(db):
    """{booking_id: Vorschlag} – für den Hinweis direkt in der Buchungsliste."""
    return {p["booking_id"]: p for p in proposals(db) if p.get("booking_id")}
