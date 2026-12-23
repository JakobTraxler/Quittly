"""Importe: bestehende Rechnungs-PDFs, Excel-Vorlage für Einnahmen/Ausgaben, Bank-JSON."""
import hashlib
import json
import re
import shutil
from datetime import date, datetime
from pathlib import Path

from .core import heute_iso

NUM = r"-?[\d.]+,\d{2}"


def _amount(s):
    return float(s.replace(".", "").replace(",", "."))


def _de_date(s):
    return datetime.strptime(s, "%d.%m.%Y").date().isoformat()


# ====================================================================== Rechnungs-PDF
def _parse_items(lines):
    items = []
    try:
        a = next(i for i, l in enumerate(lines) if l.startswith("Beschreibung") and "Gesamtpreis" in l)
        b = next(i for i, l in enumerate(lines) if l.startswith("Gesamtbetrag netto"))
    except StopIteration:
        return items
    n = NUM.replace("-?", "")
    row_re = re.compile(r"^(?:(pauschal)|(" + n + r")\s*(\S*))\s+(?:(" + NUM + r")\s*EUR\s+)?(" + NUM + r")\s*EUR$", re.I)
    inline_re = re.compile(r"^(\d+)\.\s+(.*?)\s+((?:pauschal|" + n + r"\s*\S*)\s+(?:" + NUM + r"\s*EUR\s+)?" + NUM +
                           r"\s*EUR)$", re.I)
    cur = None
    for l in lines[a + 1:b]:
        m_inline = inline_re.match(l)
        m_pos = re.match(r"^(\d+)\.\s+(.*)$", l)
        m_row = row_re.match(l)
        if m_inline:
            cur = dict(beschreibung=m_inline.group(2), details="", menge=1.0, einheit="Stk", preis=0.0)
            items.append(cur)
            m_row, l = row_re.match(m_inline.group(3)), None
        elif m_pos:
            cur = dict(beschreibung=m_pos.group(2), details="", menge=1.0, einheit="Stk", preis=0.0)
            items.append(cur)
            continue
        if m_row and cur is not None:
            gesamt = _amount(m_row.group(5))
            if m_row.group(1):
                cur.update(menge=1.0, einheit="Pauschal", preis=gesamt)
            else:
                menge = _amount(m_row.group(2))
                cur.update(menge=menge, einheit=m_row.group(3) or "Stk",
                           preis=_amount(m_row.group(4)) if m_row.group(4) else (gesamt / menge if menge else gesamt))
        elif l and cur is not None:
            cur["details"] = (cur["details"] + "\n" + l).strip()
    return items


def parse_invoice_pdf(path):
    """Liest eine Rechnung/ein Angebot (sevdesk- oder eigenes Layout) aus. Gibt ein dict zurück."""
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    norm = lambda t: re.sub(r"[ \t]+", " ", t or "")
    text = "\n".join(norm(p.extract_text()) for p in reader.pages)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    res = dict(datei=str(path), typ="Rechnung", nummer="", datum="", lieferdatum="", faellig="",
               kundennummer="", empfaenger="", items=[], total=None, warnungen=[])
    if re.search(r"\bAngebot\s+Nr\.", text):
        res["typ"] = "Angebot"
    if not text.strip():
        res["warnungen"].append("Kein Text im PDF gefunden (eingescannt?) – bitte Nummer, Datum, Kunde und Betrag "
                                "in der Tabelle eintragen.")
    storno = re.search(r"Stornorechnung\s+Nr\.\s*(\S+)\s+zur\s+Rechnung\s+Nr\.\s*(\S+)", text)
    if storno:
        res["nummer"] = storno.group(1)
        res["storno_zu"] = storno.group(2)
        res["warnungen"].append(f"Stornorechnung zu {storno.group(2)}")
    if re.search(r"Mahnung|Zahlungserinnerung|Restforderung|Bereits geleistete Zahlung", text):
        res["typ"] = "Mahnung"
        res["warnungen"].append("Das ist eine Mahnung/Zahlungserinnerung – wird nicht als Rechnung importiert.")

    def find(pattern):
        m = re.search(pattern, text)
        return m.group(1).strip() if m else ""

    res["nummer"] = res["nummer"] or find(r"(?:Rechnungs|Angebots)-Nr\.\s*(\S+)") or \
        find(r"(?:Rechnung|Angebot)\s+Nr\.\s*(\S+)") or \
        find(r"(?i)Rechnungs?[- ]?(?:nummer|nr\.?|no\.?)\s*[:#]?\s*((?=[A-Z0-9\-/_.]*\d)[A-Z0-9][A-Z0-9\-/_.]{2,})")
    if not res["nummer"]:      # Notlösung: Nummer aus dem Dateinamen (z. B. „Rechnung_27130016.pdf“)
        m = re.search(r"(?i)(?:rechnung|invoice|re)[-_ ]*([A-Z0-9][A-Z0-9\-]*\d{3,}[A-Z0-9\-]*)", Path(path).stem)
        if m:
            res["nummer"] = m.group(1)
    for key, pat in (("datum", r"(?:Rechnungs|Angebots)datum\s*(\d{2}\.\d{2}\.\d{4})"),
                     ("lieferdatum", r"(?:Liefer|Leistungs)datum\s*(\d{2}\.\d{2}\.\d{4})"),
                     ("faellig", r"bis zum\s*(\d{2}\.\d{2}\.\d{4})"),
                     ("faellig", r"Gültig bis\s*(\d{2}\.\d{2}\.\d{4})")):
        v = find(pat)
        if v and not res[key]:
            res[key] = _de_date(v)
    res["kundennummer"] = find(r"Kundennummer\s*(\S+)")
    t = find(r"Gesamtbetrag brutto\s*(" + NUM + r")")
    if not t:      # andere Layouts: letzter „Gesamt/Summe/Total …“-Betrag
        hits = re.findall(r"(?i)(?:Gesamtbetrag|Rechnungsbetrag|Endbetrag|Gesamtsumme|zu zahlen|Summe|Gesamt|Total)"
                          r"[^\d\n-]{0,30}(" + NUM + r")", text)
        t = hits[-1] if hits else ""
    if t:
        res["total"] = _amount(t)
    if not res["datum"]:
        v = find(r"(?i)datum\s*[:]?\s*(\d{1,2}\.\d{1,2}\.\d{4})") or find(r"(\d{1,2}\.\d{1,2}\.\d{4})")
        if v:
            try:
                res["datum"] = datetime.strptime(v, "%d.%m.%Y").date().isoformat()
            except ValueError:
                pass

    # Empfänger: Zeilen nach der Absenderzeile ("Name / Straße / Ort") bis zum Meta-Block
    meta = re.compile(r"(Rechnungs|Angebots)-Nr\.|Rechnung Nr\.|Angebot Nr\.")
    for i, l in enumerate(lines):
        if l.count("/") >= 2 and re.search(r"\d{4}", l) and len(l) < 120:
            block = []
            for nxt in lines[i + 1:i + 9]:
                if meta.match(nxt):
                    break
                block.append(nxt)
            if block:
                res["empfaenger"] = "\n".join(block)
                break
    if not res["empfaenger"]:
        # Absenderzeile in Einzelteilen: … "/" , "4184 Ort", Empfänger …, "Rechnungs-Nr."
        rn = next((i for i, l in enumerate(lines) if meta.match(l)), None)
        sl = [i for i, l in enumerate(lines[:rn or 0]) if l == "/"]
        if rn and sl:
            res["empfaenger"] = "\n".join(lines[sl[-1] + 2:rn][:7])

    res["items"] = _parse_items(lines)
    s = sum(it["menge"] * it["preis"] for it in res["items"])
    if not res["items"] or (res["total"] is not None and abs(s - res["total"]) > 0.01):
        layout = "\n".join(norm(p.extract_text(extraction_mode="layout")) for p in reader.pages)
        alt = _parse_items([l.strip() for l in layout.splitlines() if l.strip()])
        if alt and (res["total"] is None or abs(sum(i["menge"] * i["preis"] for i in alt) - res["total"]) < 0.01):
            res["items"] = alt
    s = sum(it["menge"] * it["preis"] for it in res["items"])
    if not res["items"] or (res["total"] is not None and abs(s - res["total"]) > 0.01):
        if res["items"]:
            res["warnungen"].append("Positionen ergeben nicht die Gesamtsumme – als eine Position übernommen.")
        res["items"] = [dict(beschreibung=f"{res['typ']} {res['nummer']} (importiert)", details="", menge=1.0,
                             einheit="Pauschal", preis=res["total"] or 0.0)]
    if not res["nummer"]:
        res["warnungen"].append("Keine Rechnungsnummer gefunden – bitte in der Tabelle eintragen.")
    if res["total"] is None and text.strip():
        res["warnungen"].append("Kein Gesamtbetrag gefunden – bitte Betrag eintragen.")
    if not res["datum"]:
        res["warnungen"].append("Kein Datum gefunden.")
        res["datum"] = heute_iso()
    if not res["faellig"]:
        res["faellig"] = res["datum"]
    return res


def contact_from_address(empfaenger, kundennummer=""):
    """Zerlegt einen Adressblock (aus der Rechnung) in Kontaktfelder."""
    lines = [l.strip() for l in (empfaenger or "").split("\n") if l.strip()]
    if not lines:
        return None
    land = "Österreich"
    if lines[-1] in ("Österreich", "Austria", "Deutschland", "Germany", "Schweiz", "Italien"):
        land = {"Austria": "Österreich", "Germany": "Deutschland"}.get(lines[-1], lines[-1])
        lines = lines[:-1]
    plz_ort = next((l for l in lines if re.match(r"^(A-|D-|CH-)?\d{4,5}\s", l)), "")
    i = lines.index(plz_ort) if plz_ort else len(lines)
    strasse = lines[i - 1] if plz_ort and i >= 2 else ""
    head = lines[:i - 1] if strasse else lines[:i]
    first = head[0] if head else lines[0]
    is_firma = bool(re.search(r"GmbH|KG\b|OG\b|e\.U\.|\bAG\b|Verein|Gesellschaft|&|Gasthaus|Hotel|Restaurant|"
                              r"Studio|Agentur|Bäckerei|Autohaus|Gemeinde|Schule|Feuerwehr|Catering|Verband|Club", first, re.I))
    if len(head) >= 2:                 # zwei Zeilen vor der Straße: Firma + Ansprechperson
        is_firma = True
    firma = first if is_firma else ""
    name = (head[1] if len(head) > 1 else "") if is_firma else first
    plz, ort = "", ""
    if plz_ort:
        m = re.match(r"^(?:A-|D-|CH-)?(\d{4,5})\s+(.*)$", plz_ort)
        plz, ort = m.group(1), m.group(2).strip()
    return dict(typ="Kunde", firma=firma, name=name, strasse=strasse, plz=plz, ort=ort, land=land,
                email="", telefon="", kundennummer=kundennummer or "")


def match_contact(db, empfaenger):
    c = contact_from_address(empfaenger)
    if not c:
        return None
    return db.find_contact(name=c["name"], firma=c["firma"], plz=c["plz"])


def import_invoice(db, r, status="Offen", bezahlt_am=None, contact=None):
    """Legt eine ausgelesene Rechnung an. Das Original-PDF wird unverändert abgelegt.
    contact: None = automatisch wie bisher, ("link", id), ("new", felder) oder ("skip",)."""
    from . import docops
    if not r["nummer"]:
        raise ValueError("Rechnungsnummer fehlt")
    if db.one("SELECT 1 FROM documents WHERE typ=? AND nummer=?", (r["typ"], r["nummer"])):
        raise ValueError("ist schon im Programm")
    if contact is not None:
        return _import_invoice_doc(db, r, status, bezahlt_am, _resolve_contact(db, contact))
    first = (r["empfaenger"] or "").split("\n")[0].strip()
    c = db.one("SELECT * FROM contacts WHERE typ='Kunde' AND (firma=? OR name=?)", (first, first)) if first else None
    if not c and first:
        lines = r["empfaenger"].split("\n")
        adr = [l for l in lines if l != "Österreich"]
        plz_ort = next((l for l in adr if re.match(r"^\d{4,5}\s", l)), "")
        strasse = adr[adr.index(plz_ort) - 1] if plz_ort and adr.index(plz_ort) > 1 else ""
        is_firma = bool(re.search(r"GmbH|KG|OG|e\.U\.|AG|Verein|Gesellschaft|&", first))
        cid = db.save_contact(dict(typ="Kunde", firma=first if is_firma else "", name="" if is_firma else first,
                                   strasse=strasse, plz=plz_ort.split(" ")[0] if plz_ort else "",
                                   ort=plz_ort.split(" ", 1)[1] if " " in plz_ort else "", land="Österreich",
                                   kundennummer=r["kundennummer"]))
    else:
        cid = c["id"] if c else None
    return _import_invoice_doc(db, r, status, bezahlt_am, cid)


def _resolve_contact(db, contact):
    kind = contact[0]
    if kind == "link":
        return contact[1]
    if kind == "new":
        return db.save_contact(dict(contact[1], typ="Kunde"))
    return None


def _import_invoice_doc(db, r, status, bezahlt_am, cid):
    from . import docops
    did = db.save_document(dict(typ=r["typ"], datum=r["datum"], faellig=r["faellig"], contact_id=cid,
                                empfaenger=r["empfaenger"],
                                betreff=f"Storno zu {r['storno_zu']}" if r.get("storno_zu") else "",
                                einleitung="", schluss="",
                                lieferdatum=r["lieferdatum"] or None, anrede="", kundennummer=r["kundennummer"]),
                           r["items"])
    d = db.one("SELECT * FROM documents WHERE id=?", (did,))
    db.run("UPDATE documents SET nummer=?, importiert=1 WHERE id=?", (r["nummer"], did))
    d = db.one("SELECT * FROM documents WHERE id=?", (did,))
    target = docops.pdf_target(db, d)
    target.parent.mkdir(parents=True, exist_ok=True)
    if Path(r["datei"]).resolve() != target.resolve():
        shutil.copy2(r["datei"], target)
    db.run("UPDATE documents SET pdf_pfad=?, status=? WHERE id=?",
           (target.relative_to(db.data_dir).as_posix(), "Offen" if status == "Bezahlt" else status, did))
    if status == "Bezahlt":
        docops.mark_paid(db, db.one("SELECT * FROM documents WHERE id=?", (did,)), bezahlt_am or r["datum"])
    return did


# ====================================================================== Excel-Vorlage
HEADERS = ["Art", "Datum", "Beschreibung", "Betrag", "Kategorie", "Kontakt", "Zahlungsart", "Privatanteil %",
           "Notiz", "Beleg (Dateipfad, optional)"]


def create_excel_template(db, path, rows=500):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Buchungen"
    ws.append(HEADERS)
    for c in ws[1]:
        c.fill = PatternFill("solid", fgColor="E74011")
        c.font = Font(bold=True, color="FFFFFF")
    lst = wb.create_sheet("Listen")
    cats = [r["name"] for r in db.categories("E")] + [r["name"] for r in db.categories("A")]
    cats = list(dict.fromkeys(cats))
    contacts = [db.contact_label(r) for r in db.contacts() if r["typ"] != "Eigene"]
    for i, v in enumerate(cats, 1):
        lst.cell(i, 1, v)
    for i, v in enumerate(contacts, 1):
        lst.cell(i, 2, v)
    lst.sheet_state = "hidden"

    def dv(formula, col, prompt):
        v = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=False)
        v.promptTitle, v.prompt = HEADERS[col - 1], prompt
        ws.add_data_validation(v)
        letter = "ABCDEFGHIJ"[col - 1]
        v.add(f"{letter}2:{letter}{rows + 1}")

    dv('"Einnahme,Ausgabe"', 1, "Einnahme oder Ausgabe")
    dv(f"Listen!$A$1:$A${max(len(cats), 1)}", 5, "Kategorie aus der Liste wählen")
    if contacts:
        dv(f"Listen!$B$1:$B${len(contacts)}", 6, "Kontakt wählen oder neuen Namen eintippen")
    dv('"Bank,Bar"', 7, "Bank oder Bar")
    for r in range(2, rows + 2):
        ws.cell(r, 2).number_format = "DD.MM.YYYY"
        ws.cell(r, 4).number_format = '#,##0.00 "€"'
    for i, w in enumerate([11, 12, 38, 12, 40, 30, 12, 14, 36, 40], 1):
        ws.column_dimensions["ABCDEFGHIJ"[i - 1]].width = w
    ws.freeze_panes = "A2"
    info = wb.create_sheet("Anleitung")
    for line in [
        "So funktioniert die Vorlage",
        "",
        "1. Im Blatt „Buchungen“ pro Zeile eine Einnahme oder Ausgabe eintragen.",
        "2. Pflicht: Art, Datum, Betrag (positiv, brutto). Alles andere ist optional.",
        "3. Kategorie, Kontakt und Zahlungsart per Auswahlliste wählen.",
        "   Unbekannte Kontakte werden beim Import automatisch angelegt.",
        "4. Privatanteil nur bei Ausgaben, die du auch privat nutzt (z. B. 60 für 60 %).",
        "5. Beleg: vollständiger Pfad zur Datei, z. B. C:\\Users\\Name\\Downloads\\Rechnung.pdf",
        "6. Speichern, dann im Programm: Einnahmen oder Ausgaben → „Aus Excel importieren …“.",
        "",
        "Bereits importierte Zeilen werden beim erneuten Import automatisch übersprungen.",
    ]:
        info.append([line])
    info["A1"].font = Font(bold=True, size=14)
    info.column_dimensions["A"].width = 100
    wb.save(path)


def read_excel(db, path):
    """Gibt eine Liste von Zeilen zurück: dict(zeile, daten, fehler, hinweis, ref)."""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    ws = wb["Buchungen"] if "Buchungen" in wb.sheetnames else wb.active
    head = [str(c.value or "").strip() for c in ws[1]]
    idx = {h: head.index(h) for h in HEADERS if h in head}
    out = []
    for n, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        get = lambda h: row[idx[h]] if h in idx and idx[h] < len(row) else None
        if all(v in (None, "") for v in row):
            continue
        fehler, hinweis = [], []
        art_raw = str(get("Art") or "").strip().lower()
        art = "E" if art_raw.startswith("e") else "A" if art_raw.startswith("a") else None
        if not art:
            fehler.append("Art fehlt (Einnahme/Ausgabe)")
        d = get("Datum")
        datum = None
        if isinstance(d, (datetime, date)):
            datum = (d.date() if isinstance(d, datetime) else d).isoformat()
        elif d:
            for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y"):
                try:
                    datum = datetime.strptime(str(d).strip()[:10], fmt).date().isoformat()
                    break
                except ValueError:
                    pass
        if not datum:
            fehler.append("Datum fehlt/ungültig")
        b = get("Betrag")
        try:
            betrag = abs(float(b)) if isinstance(b, (int, float)) else abs(_amount(str(b).replace("€", "").strip()))
        except (TypeError, ValueError):
            betrag = None
            fehler.append("Betrag fehlt/ungültig")
        kat_name = str(get("Kategorie") or "").strip()
        kat_id = None
        if art:
            r = db.one("SELECT id FROM categories WHERE art=? AND name=?", (art, kat_name)) if kat_name else None
            if r:
                kat_id = r["id"]
            else:
                kat_id = db.unassigned_category(art)
                if kat_name:
                    hinweis.append(f"Kategorie „{kat_name}“ passt nicht → Nicht zugeordnet")
        kontakt = str(get("Kontakt") or "").strip()
        za = str(get("Zahlungsart") or "Bank").strip()
        za = next((x["name"] for x in db.zahlungsarten() if x["name"].lower() == za.lower()), "Bank")
        try:
            privat = float(get("Privatanteil %") or 0)
            privat = privat * 100 if 0 < privat <= 1 else privat
        except (TypeError, ValueError):
            privat = 0
        beleg = str(get("Beleg (Dateipfad, optional)") or "").strip().strip('"')
        if beleg and not Path(beleg).exists():
            hinweis.append("Belegdatei nicht gefunden")
            beleg = ""
        beschr = str(get("Beschreibung") or "").strip()
        notiz = str(get("Notiz") or "").strip()
        ref = "xl:" + hashlib.sha1(f"{art}|{datum}|{betrag}|{beschr}".encode()).hexdigest()
        if not fehler and db.one("SELECT 1 FROM bookings WHERE bank_ref=?", (ref,)):
            hinweis.append("schon importiert – wird übersprungen")
        out.append(dict(zeile=n, fehler=fehler, hinweis=hinweis, ref=ref, kontakt=kontakt, beleg=beleg,
                        daten=dict(art=art, datum=datum, betrag=betrag, beschreibung=beschr, kategorie_id=kat_id,
                                   zahlungsart=za, privatanteil=privat if art == "A" else 0, notiz=notiz,
                                   invoice_id=None, bank_ref=ref, contact_id=None)))
    return out


def import_excel_rows(db, rows):
    n = 0
    for r in rows:
        if r["fehler"] or db.one("SELECT 1 FROM bookings WHERE bank_ref=?", (r["ref"],)):
            continue
        d = dict(r["daten"])
        if r["kontakt"]:
            c = next((c for c in db.contacts() if r["kontakt"] in (db.contact_label(c), c["firma"], c["name"])), None)
            if c:
                d["contact_id"] = c["id"]
            else:
                d["contact_id"] = db.save_contact(dict(typ="Kunde" if d["art"] == "E" else "Lieferant",
                                                       firma=r["kontakt"], land="Österreich"))
        bid = db.save_booking(d)
        if r["beleg"]:
            db.add_attachment_file(bid, r["beleg"])
        n += 1
    return n


# ====================================================================== Bank-JSON (George u. a.)
def _pick(obj, *keys):
    for k in keys:
        cur = obj
        for part in k.split("."):
            if isinstance(cur, dict) and part in cur and cur[part] not in (None, ""):
                cur = cur[part]
            else:
                cur = None
                break
        if cur not in (None, ""):
            return cur
    return None


def parse_bank_json(path):
    """Liest Kontoumsätze aus einer JSON-Datei. Gibt Liste dict(datum, betrag, text, zusatz, ref)."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        for k in ("transactions", "collection", "items", "data", "umsaetze", "bookings"):
            if isinstance(data.get(k), list):
                data = data[k]
                break
    if not isinstance(data, list):
        raise ValueError("In der JSON-Datei wurde keine Liste von Umsätzen gefunden.")
    out = []
    for t in data:
        if not isinstance(t, dict):
            continue
        amt = _pick(t, "amount", "betrag", "transactionAmount", "value")
        if isinstance(amt, dict):
            v = amt.get("value", amt.get("amount"))
            prec = amt.get("precision")
            if isinstance(v, (int, float)) and prec is not None:
                betrag = v / (10 ** int(prec))
            else:
                betrag = float(str(v).replace(",", "."))
        elif amt is not None:
            betrag = float(amt) if isinstance(amt, (int, float)) else _amount(str(amt)) if "," in str(amt) else float(amt)
        else:
            continue
        if str(_pick(t, "creditDebitIndicator") or "").upper() in ("DBIT", "DEBIT") and betrag > 0:
            betrag = -betrag
        d = str(_pick(t, "booking", "bookingDate", "buchungsdatum", "valuation", "valueDate", "date", "datum") or "")
        try:
            datum = datetime.fromisoformat(d[:10]).date().isoformat() if "-" in d[:10] else _de_date(d[:10])
        except ValueError:
            continue
        text = str(_pick(t, "partnerName", "partner.name", "creditorName", "debtorName", "counterpartyName",
                         "name", "empfaenger", "bookingText") or "").strip()
        zusatz = " ".join(str(x).strip() for x in (
            _pick(t, "reference", "remittanceInformation", "remittanceInformationUnstructured", "verwendungszweck",
                  "purpose"),
            _pick(t, "note", "additionalTexts.text1", "bookingTypeTranslation")) if x)
        tid = _pick(t, "transactionId", "id", "referenceNumber", "bookingId")
        ref = "js:" + (str(tid) if tid else hashlib.sha1(f"{datum}|{betrag:.2f}|{text}|{zusatz}".encode()).hexdigest())
        out.append(dict(datum=datum, betrag=betrag, text=text or zusatz, zusatz=zusatz if text else "", ref=ref))
    return out


def import_bank_rows(db, rows, ids_out=None):
    """Importiert Bankumsätze. Bekannte Zahler/Empfänger werden automatisch dem Kontakt zugeordnet.
    ids_out (Liste) bekommt die IDs der neuen Buchungen."""
    new = dup = 0
    for r in rows:
        if db.one("SELECT 1 FROM bookings WHERE bank_ref=?", (r["ref"],)):
            dup += 1
            continue
        art = "E" if r["betrag"] > 0 else "A"
        kat = db.rule_for(art, f"{r['text']} {r['zusatz']}") or db.unassigned_category(art)
        c = db.find_contact(name=r["text"]) if r["text"] else None
        bid = db.save_booking(dict(art=art, datum=r["datum"], betrag=abs(r["betrag"]), beschreibung=r["text"],
                                   kategorie_id=kat, contact_id=c["id"] if c else None, zahlungsart="Bank",
                                   privatanteil=0, notiz=r["zusatz"], invoice_id=None, bank_ref=r["ref"]))
        if ids_out is not None:
            ids_out.append(bid)
        new += 1
    return new, dup


_KEIN_NAME = re.compile(r"^(gutschrift|überweisung|ueberweisung|lastschrift|abbuchung|bargeld|bankomat|atm|"
                        r"kontoführung|entgelt|zinsen|spesen|einzahlung|auszahlung|paypal|sumup|stripe|klarna)",
                        re.I)


def bank_followups(db, booking_ids):
    """Vorschläge nach einem Bankimport: (neue Kontakte, Regel-Vorschläge)."""
    rows = [db.one("SELECT b.*, c.name kat_name FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id "
                   "WHERE b.id=?", (i,)) for i in booking_ids]
    rows = [r for r in rows if r]
    payers = {}
    for r in rows:
        name = (r["beschreibung"] or "").strip()
        if r["art"] == "E" and not r["contact_id"] and len(name) >= 3 and not _KEIN_NAME.match(name) \
                and not re.search(r"\d{5,}", name):
            payers.setdefault(name, []).append(r["id"])
    contacts = [dict(name=n, ids=ids, felder=dict(typ="Kunde", firma="", name=n, strasse="", plz="", ort="",
                                                     land="Österreich", email="", telefon="", kundennummer=""))
                for n, ids in payers.items()]
    # Regel-Vorschläge: nicht zugeordnete Ausgaben, deren Text mehrfach vorkommt (alle Buchungen)
    unassigned = [b for b in db.bookings("A") if (b["kat_name"] or "Nicht zugeordnet") == "Nicht zugeordnet"]
    groups = {}
    for b in unassigned:
        key = (b["beschreibung"] or "").split("*")[0].strip()
        key = re.sub(r"\s+\d[\d./-]*$", "", key)[:40].strip()
        if len(key) >= 3:
            groups.setdefault(key, []).append(b["id"])
    rules = [dict(muster=k, anzahl=len(v)) for k, v in sorted(groups.items(), key=lambda x: -len(x[1]))
             if len(v) >= 2]
    return contacts, rules[:15]


# ---------------------------------------------------------------- Belegerkennung (PDF)
def read_receipt(path):
    """Betrag, Datum und Händler aus einem PDF-Beleg lesen (Vorschlag – kein OCR für Fotos).
    Ergebnis: dict(betrag=float|None, datum='YYYY-MM-DD'|None, haendler=str)."""
    import re as _re
    from datetime import date as _d
    out = dict(betrag=None, datum=None, haendler="")
    if not str(path).lower().endswith(".pdf"):
        return out
    try:
        from pypdf import PdfReader
        text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages[:3])
    except Exception:
        return out
    if not text.strip():
        return out
    num = r"(-?\d{1,3}(?:[.\s]\d{3})*,\d{2}|-?\d+,\d{2}|-?\d{1,3}(?:,\d{3})*\.\d{2}|-?\d+\.\d{2})"

    def to_f(s):
        s = s.replace(" ", "")
        if "," in s and (s.rfind(",") > s.rfind(".")):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None
    keys = r"(Gesamtbetrag|Rechnungsbetrag|Zahlbetrag|Gesamtsumme|Endbetrag|Summe brutto|Bruttobetrag|" \
           r"Gesamt\s*\(?brutto\)?|Total|Betrag|Summe|Gesamt|Zu zahlen|Amount due|Grand total)"
    best = None
    for line in text.splitlines():
        if _re.search(keys, line, _re.I) and not _re.search(r"netto|MwSt|USt|Steuer|Rabatt|Zwischen", line, _re.I):
            vals = [to_f(v) for v in _re.findall(num, line)]
            vals = [v for v in vals if v and v > 0]
            if vals:
                v = max(vals)
                best = v if best is None or v > best else best
    if best is None:
        vals = [to_f(v) for v in _re.findall(num + r"\s*(?:€|EUR)", text)]
        vals = [v for v in vals if v and v > 0]
        best = max(vals) if vals else None
    out["betrag"] = best
    m = _re.search(r"(?:Rechnungsdatum|Belegdatum|Datum|Date|Invoice date|Ausgestellt am)[:\s]*"
                   r"(\d{1,2})[./](\d{1,2})[./](\d{2,4})", text, _re.I) or \
        _re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", text)
    if m:
        d_, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y += 2000 if y < 100 else 0
        try:
            out["datum"] = _d(y, mo, d_).isoformat()
        except ValueError:
            pass
    for line in text.splitlines():
        l = line.strip()
        if len(l) >= 3 and not _re.search(r"rechnung|invoice|seite|page|datum|^\d", l, _re.I) and \
                _re.search(r"[A-Za-zÄÖÜäöü]{3}", l):
            out["haendler"] = l[:60]
            break
    gm = _re.search(r"^\s*([A-Za-zÄÖÜ0-9][\w&.\-]*(?:[ ][\w&.\-]+){0,3}[ ](?:GmbH|AG|KG|OG|e\.U\.|Ltd\.?|Inc\.?|"
                    r"S\.à r\.l\.|B\.V\.|SE))\b", text, _re.M)
    if gm:
        out["haendler"] = gm.group(1).strip()
    for brand in ("Amazon", "Adobe", "Apple", "Google", "Microsoft", "MediaMarkt", "Thomann", "Hofer", "Billa",
                  "Spar", "OMV", "IKEA", "Hornbach", "OBI", "Bauhaus", "A1 Telekom", "Magenta", "Drei", "Canva",
                  "Anthropic", "OpenAI", "Dropbox", "Spotify", "Fotoprofi", "Calumet", "Foto Wolf"):
        if _re.search(r"\b" + _re.escape(brand) + r"\b", text):
            if not out["haendler"] or _re.search(r"\d", out["haendler"]) or brand.lower() in text[:400].lower():
                out["haendler"] = brand
            break
    if out["haendler"] and _re.search(r"\d{2,}|-\d", out["haendler"]):
        out["haendler"] = ""
    return out
