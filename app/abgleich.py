"""Zahlungsabgleich: Rechnungen mit Bankumsätzen verknüpfen (keine Doppelzählung) + Aufräumen."""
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
    elif digits and (digits in text or digits[-4:] in re.findall(r"\d{4,}", text)[-1:] or
                     any(t.endswith(digits[-4:]) for t in re.findall(r"\d{4,}", text))):
        sc += 4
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
    rows = db.q("SELECT * FROM bookings WHERE art=? AND invoice_id IS NULL AND bank_ref IS NOT NULL",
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
    db.run("UPDATE documents SET status='Bezahlt', bezahlt_am=? WHERE id=?", (b["datum"], d["id"]))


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
