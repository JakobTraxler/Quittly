"""Umstieg von sevdesk: liest den DATEV-Export („Buchungsstapel und Belegbilder“) ein.

Inhalt der sevdesk-ZIP:
  EXTF_GP_Stamm_*.csv              Geschäftspartner (Kunden 1xxxx, Lieferanten 7xxxx)
  EXTF_Buchungsstapel_*.csv        alle Buchungen (Rechnungen, Belege, Zahlungen, Abschreibungen)
  DATEV_Rechnungsausgang_*.zip     PDFs der Ausgangsrechnungen  (+ document.xml: GUID → Datei)
  DATEV_Rechnungseingang_*.zip     Belege (PDF/Bilder)          (+ document.xml)

Quittly-Prinzip „Bankkonto ist der Chef“: Einnahmen/Ausgaben entstehen aus den Zahlungen (Konto 28xx).
Belege werden an die passende Zahlung gehängt, Rechnungen als Dokumente mit Original-PDF übernommen
und mit ihrer Zahlung verknüpft. Abschreibungen rechnet Quittly selbst – die werden übersprungen.
"""
import csv
import io
import re
import shutil
import tempfile
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

BANK_KONTEN = range(2800, 2900)        # Kasse/Bank/Verrechnung in sevdesk
VERRECHNUNG = {2890}                   # „Geldtransit“ – Zahlungen ohne zugeordneten Beleg


def _amount(s):
    s = (s or "").strip().replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _int(s):
    try:
        return int(str(s).strip())
    except ValueError:
        return None


def _read_csv(data):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    if len(rows) < 2:
        return [], []
    return rows[0], rows[1:]


def _dicts(rows):
    if not rows:
        return []
    hdr = rows[0]
    return [{hdr[i]: v for i, v in enumerate(r) if i < len(hdr)} for r in rows[1:] if any(r)]


def _beleginfo(r, art):
    for i in range(1, 9):
        if (r.get(f"Beleginfo-Art {i}") or r.get(f"Beleginfo - Art {i}") or "").strip() == art:
            return (r.get(f"Beleginfo-Inhalt {i}") or r.get(f"Beleginfo - Inhalt {i}") or "").strip()
    return ""


def _guid(r):
    m = re.search(r'"([0-9a-fA-F-]{20,})"', r.get("Beleglink") or "")
    return m.group(1).lower() if m else ""


def kategorie_fuer_konto(konto, art):
    """sevdesk-Konto → Name (Anfang) einer Quittly-Kategorie. None = nicht zuordenbar."""
    if konto is None:
        return None
    if art == "E":
        if 4000 <= konto <= 4999:
            return "Erlöse"
        return None
    if konto < 1000:                       # Anlagevermögen (Geräte, Ausstattung)
        return "Arbeitsmittel|Equipment"
    if 5000 <= konto <= 5999:
        return "Material"
    if 7480 <= konto <= 7489:
        return "Abos"
    if 7300 <= konto <= 7349:
        return "Reise"
    if 7600 <= konto <= 7699:
        return "Werbung"
    if 7200 <= konto <= 7299:
        return "Instandhaltung"
    if 7400 <= konto <= 7479:
        return "Miete"
    if 7000 <= konto <= 7099:
        return "Abschreibung"
    if 7100 <= konto <= 7999:
        return "Übrige"
    return None


class SevdeskExport:
    """Ausgelesener Export – Vorschau und Import."""

    def __init__(self, path):
        self.path = Path(path)
        self.tmp = Path(tempfile.mkdtemp(prefix="quittly_sevdesk_"))
        self.partners, self.invoices, self.receipts, self.payments, self.skipped = [], [], [], [], []
        self.files = {}                        # guid → Pfad (entpackt)
        self.year = date.today().year
        self.warnungen = []
        self._load()

    # ------------------------------------------------------------ Einlesen
    def _load(self):
        with zipfile.ZipFile(self.path) as z:
            names = z.namelist()
            gp = next((n for n in names if "GP_Stamm" in n and n.lower().endswith(".csv")), None)
            bs = next((n for n in names if "Buchungsstapel" in n and n.lower().endswith(".csv")), None)
            if not bs:
                raise ValueError("Das ist kein sevdesk-DATEV-Export (Buchungsstapel fehlt).")
            head, rows = _read_csv(z.read(bs))
            if not rows:
                raise ValueError("Der Buchungsstapel ist leer. Bitte in sevdesk den ganzen Zeitraum (z. B. das ganze "
                                 "Jahr) exportieren.")
            if len(head) > 12 and (head[12] or "").strip()[:4].isdigit():
                self.year = int(head[12].strip()[:4])
            self._buchungen = _dicts(rows)
            if gp:
                _h, gprows = _read_csv(z.read(gp))
                self._read_partners(_dicts(gprows))
            for n in names:                    # innere Archive mit PDFs/Belegen
                if n.lower().endswith(".zip"):
                    self._read_archive(z.read(n), "ausgang" if "ausgang" in n.lower() else "eingang")
        self._read_bookings()

    def _read_partners(self, rows):
        for r in rows:
            konto = _int(r.get("Konto"))
            name = (r.get("Name (Adressatentyp Unternehmen)") or "").strip()
            if not name:
                name = " ".join(x for x in ((r.get("Vorname (Adressatentyp natürl. Person)") or "").strip(),
                                            (r.get("Name (Adressatentyp natürl. Person)") or "").strip()) if x)
            if not konto or not name:
                continue
            land = (r.get("Land") or "").strip()
            self.partners.append(dict(
                konto=konto, typ="Kunde" if konto < 70000 else "Lieferant", name=name,
                strasse=(r.get("Straße") or "").strip(), plz=(r.get("Postleitzahl") or "").strip(),
                ort=(r.get("Ort") or "").strip(),
                land={"AT": "Österreich", "DE": "Deutschland", "CH": "Schweiz", "IT": "Italien"}.get(land, land
                                                                                                    or "Österreich"),
                email=(r.get("E-Mail") or "").strip(), telefon=(r.get("Telefon") or "").strip(),
                uid=(r.get("EU-Mitgliedstaat") or "") + (r.get("EU-USt-IdNr.") or "")))

    def _read_archive(self, data, kind):
        target = self.tmp / kind
        target.mkdir(exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            guid_name = {}
            if "document.xml" in z.namelist():
                root = ET.fromstring(z.read("document.xml"))
                for doc in root.iter():
                    if doc.tag.endswith("document") and doc.get("guid"):
                        ext = next((e for e in doc if e.tag.endswith("extension") and e.get("name")), None)
                        if ext is not None:
                            guid_name[doc.get("guid").lower()] = ext.get("name")
            for g, fn in guid_name.items():
                if fn in z.namelist():
                    p = target / Path(fn).name
                    p.write_bytes(z.read(fn))
                    self.files[g] = p

    def partner(self, konto):
        return next((p for p in self.partners if p["konto"] == konto), None)

    def _datum(self, r):
        d = (r.get("Belegdatum") or "").strip().zfill(4)
        try:
            return date(self.year, int(d[2:4]), int(d[:2])).isoformat()
        except ValueError:
            return f"{self.year}-01-01"

    def _read_bookings(self):
        for r in self._buchungen:
            konto, gegen = _int(r.get("Konto")), _int(r.get("Gegenkonto (ohne BU-Schlüssel)"))
            betrag = _amount(r.get("Umsatz"))
            sh = (r.get("Soll-/Haben-Kennzeichen") or "").strip().upper()
            text = (r.get("Buchungstext") or "").strip()
            beleg = (r.get("Belegfeld 1") or "").strip()
            name = _beleginfo(r, "Name")
            datum = self._datum(r)
            if konto is None or gegen is None or not betrag:
                continue
            if "abschreibung" in text.lower() or (gegen and 7000 <= gegen <= 7099 and konto < 1000):
                self.skipped.append(dict(datum=datum, betrag=betrag, text=text, grund="Abschreibung – rechnet Quittly selbst"))
                continue
            if konto in BANK_KONTEN:                      # Zahlung über Bank/Kasse
                self.payments.append(dict(datum=datum, betrag=betrag, art="E" if sh == "S" else "A", beleg=beleg,
                                          gegen=gegen, name=name, text=text,
                                          konto=konto, notiz=_beleginfo(r, "Beschreibung")))
            elif 4000 <= konto <= 4999 and gegen and 10000 <= gegen < 70000:     # Ausgangsrechnung
                self.invoices.append(dict(nummer=beleg, datum=datum, betrag=betrag if sh == "H" else -betrag,
                                          partner=gegen, name=name or text, guid=_guid(r)))
            elif konto >= 70000:                          # Eingangsbeleg (Lieferant an Aufwandskonto)
                desc = text.split(",", 1)[1].strip() if "," in text else text
                self.receipts.append(dict(beleg=beleg, datum=datum, betrag=betrag, partner=konto, name=name,
                                          beschreibung=desc, aufwand=gegen, guid=_guid(r)))
            else:
                self.skipped.append(dict(datum=datum, betrag=betrag, text=text, grund=f"Konto {konto} → {gegen}"))
        for inv in self.invoices:
            inv["datei"] = self.files.get(inv["guid"])
        for rc in self.receipts:
            rc["datei"] = self.files.get(rc["guid"])

    # ------------------------------------------------------------ Vorschau
    def summary(self):
        return dict(kunden=len([p for p in self.partners if p["typ"] == "Kunde"]),
                    lieferanten=len([p for p in self.partners if p["typ"] == "Lieferant"]),
                    rechnungen=len(self.invoices), rechnungen_pdf=len([i for i in self.invoices if i["datei"]]),
                    belege=len(self.receipts), belege_datei=len([r for r in self.receipts if r["datei"]]),
                    zahlungen=len(self.payments), uebersprungen=len(self.skipped))

    # ------------------------------------------------------------ schon vorhandene Buchungen (z. B. aus dem Bankimport)
    @staticmethod
    def _ref(pmt):
        return f"sevdesk:{pmt['datum']}:{pmt['betrag']:.2f}:{pmt['art']}:{pmt['beleg']}:{pmt['text'][:40]}"

    def find_existing(self, db):
        """Zahlungen, für die es in Quittly schon eine Buchung gibt (gleiche Art, gleicher Betrag, Datum ±2 Tage),
        die nicht aus sevdesk stammt. Ergebnis: Liste von (Index der Zahlung, Buchung)."""
        from datetime import date as _d, timedelta
        out, used = [], set()
        for i, pmt in enumerate(self.payments):
            if db.one("SELECT 1 FROM bookings WHERE bank_ref=?", (self._ref(pmt),)):
                continue
            d = _d.fromisoformat(pmt["datum"])
            # Datum der Zahlung – und das Belegdatum (Kauf oft früher erfasst als bezahlt, z. B. Amazon/Riverty)
            dates = [d]
            rc = self.receipt_for(pmt, set())
            if rc and rc.get("datum"):
                dates.append(_d.fromisoformat(rc["datum"]))
            cands = []
            for dd in dates:
                cands += db.q("SELECT b.*, c.name kat_name FROM bookings b LEFT JOIN categories c "
                              "ON c.id=b.kategorie_id WHERE b.art=? AND abs(b.betrag-?)<0.005 AND b.datum BETWEEN ? AND ? "
                              "AND COALESCE(b.bank_ref,'') NOT LIKE 'sevdesk%'",
                              (pmt["art"], pmt["betrag"], (dd - timedelta(days=2)).isoformat(),
                               (dd + timedelta(days=2)).isoformat()))
            cands = [c for c in cands if c["id"] not in used]
            if cands:
                best = min(cands, key=lambda c: min(abs((_d.fromisoformat(c["datum"]) - x).days) for x in dates))
                used.add(best["id"])
                out.append((i, best))
        return out

    def receipt_for(self, pmt, used):
        rc = next((r for j, r in enumerate(self.receipts) if j not in used and pmt["beleg"]
                   and r["beleg"] == pmt["beleg"]), None)
        if rc is None and pmt["gegen"] >= 70000:
            rc = next((r for j, r in enumerate(self.receipts) if j not in used
                       and r["partner"] == pmt["gegen"] and abs(r["betrag"] - pmt["betrag"]) < 0.01), None)
        return rc

    # ------------------------------------------------------------ Import
    def run(self, db, kontakte=True, rechnungen=True, buchungen=True, belege=True, ohne_beleg=True, merge=None):
        """merge: {Index der Zahlung: ID einer vorhandenen Buchung} – dort wird nur ergänzt (Beleg, Kategorie …)."""
        merge = merge or {}
        self.imported_items = []
        """Importiert die gewählten Teile. Gibt (Statistik, Hinweise) zurück."""
        from .importer import import_invoice, parse_invoice_pdf
        stat = dict(kontakte=0, rechnungen=0, buchungen=0, belege=0, verknuepft=0, doppelt=0, zusammengefuehrt=0)
        notes = []
        cmap = {}                                       # sevdesk-Konto → Quittly-Kontakt-ID

        def contact_for(konto, name=""):
            if konto in cmap:
                return cmap[konto]
            p = self.partner(konto)
            nm = (p["name"] if p else name) or ""
            if not nm:
                return None
            c = db.find_contact(name=nm, firma=nm, plz=p["plz"] if p else "")
            if c:
                cmap[konto] = c["id"]
                # Kundennummer 1:1 aus sevdesk übernehmen, wenn sie frei ist
                if p and str(konto) != (c["kundennummer"] or "") and not db.customer_number_taken(str(konto), c["id"]):
                    db.run("UPDATE contacts SET kundennummer=? WHERE id=?", (str(konto), c["id"]))
                return c["id"]
            if not kontakte:
                return None
            firma_like = bool(re.search(r"GmbH|KG\b|OG\b|AG\b|Ltd|Inc|S\.à|S\.A|Verein|Feuerwehr|Gastro|Amazon|Adobe",
                                        nm, re.I))
            cid = db.save_contact(dict(typ=p["typ"] if p else ("Kunde" if konto < 70000 else "Lieferant"),
                                       firma=nm if firma_like else "", name="" if firma_like else nm,
                                       strasse=p["strasse"] if p else "", plz=p["plz"] if p else "",
                                       ort=p["ort"] if p else "", land=p["land"] if p else "Österreich",
                                       email=p["email"] if p else "", telefon=p["telefon"] if p else "",
                                       kontaktart="organisation" if firma_like else "person",
                                       kundennummer=str(konto) if not db.customer_number_taken(str(konto)) else "",
                                       notiz="aus sevdesk übernommen"))
            stat["kontakte"] += 1
            cmap[konto] = cid
            return cid

        if kontakte:
            for p in self.partners:
                contact_for(p["konto"])

        def kat(art, name_start):
            if not name_start:
                return db.unassigned_category(art)
            for nm in name_start.split("|"):
                r = db.one("SELECT id FROM categories WHERE art=? AND name LIKE ? ORDER BY sort, id", (art, nm + "%"))
                if r:
                    return r["id"]
            return db.unassigned_category(art)

        # 1) Rechnungen mit Original-PDF
        doc_ids = {}
        if rechnungen:
            for inv in self.invoices:
                ex = db.one("SELECT id FROM documents WHERE typ='Rechnung' AND nummer=?", (inv["nummer"],))
                if ex:
                    doc_ids[inv["nummer"]] = ex["id"]
                    stat["doppelt"] += 1
                    continue
                if not inv["datei"]:
                    notes.append(f"{inv['nummer']}: PDF fehlt im Export – nicht übernommen")
                    continue
                try:
                    r = parse_invoice_pdf(str(inv["datei"]))
                    r["nummer"] = r["nummer"] or inv["nummer"]
                    if not r["datum"]:
                        r["datum"] = inv["datum"]
                    total = sum(i["menge"] * i["preis"] for i in r["items"])
                    if abs(abs(total) - abs(inv["betrag"])) > 0.01:
                        r["items"] = [dict(beschreibung=f"Rechnung {inv['nummer']} (aus sevdesk)", details="",
                                           menge=1.0, einheit="Pauschal", preis=inv["betrag"])]
                    cid = contact_for(inv["partner"], inv["name"])
                    did = import_invoice(db, r, "Offen", None, contact=("link", cid) if cid else ("skip",))
                    self.imported_items += r["items"]
                    doc_ids[inv["nummer"]] = did
                    stat["rechnungen"] += 1
                except Exception as e:
                    notes.append(f"{inv['nummer']}: {e}")

        # 2) Zahlungen → Einnahmen/Ausgaben (mit Beleg, Kategorie, Kontakt)
        used_receipts = set()
        if buchungen:
            for i, pmt in enumerate(self.payments):
                if not ohne_beleg and pmt["gegen"] in VERRECHNUNG:
                    continue
                ref = self._ref(pmt)
                rc = self.receipt_for(pmt, used_receipts)
                if rc is not None:
                    used_receipts.add(self.receipts.index(rc))
                if i in merge:                         # vorhandene Buchung (Bankimport) nur ergänzen
                    bid = merge[i]
                    b = db.one("SELECT b.*, c.name kat_name FROM bookings b LEFT JOIN categories c "
                               "ON c.id=b.kategorie_id WHERE b.id=?", (bid,))
                    if not b:
                        continue
                    if belege and rc and rc["datei"]:
                        have = {a["original_name"] for a in db.q("SELECT original_name FROM attachments "
                                                                 "WHERE booking_id=?", (bid,))}
                        if Path(rc["datei"]).name not in have:
                            db.add_attachment_file(bid, rc["datei"])
                            stat["belege"] += 1
                    if (b["kat_name"] or "Nicht zugeordnet") == "Nicht zugeordnet":
                        if pmt["art"] == "E" and 10000 <= pmt["gegen"] < 70000:
                            db.run("UPDATE bookings SET kategorie_id=? WHERE id=?", (kat("E", "Erlöse"), bid))
                        elif pmt["art"] == "A" and rc:
                            db.run("UPDATE bookings SET kategorie_id=? WHERE id=?",
                                   (kat("A", kategorie_fuer_konto(rc["aufwand"], "A")), bid))
                    if not b["contact_id"] and pmt["gegen"] >= 10000:
                        db.run("UPDATE bookings SET contact_id=? WHERE id=?", (contact_for(pmt["gegen"], pmt["name"]), bid))
                    did = doc_ids.get(pmt["beleg"]) if pmt["beleg"] else None
                    if did:
                        from .abgleich import link_payment
                        d = db.one("SELECT * FROM documents WHERE id=?", (did,))
                        if d["status"] != "Bezahlt":
                            link_payment(db, d, db.one("SELECT * FROM bookings WHERE id=?", (bid,)))
                            stat["verknuepft"] += 1
                    stat["zusammengefuehrt"] += 1
                    continue
                if db.one("SELECT 1 FROM bookings WHERE bank_ref=?", (ref,)):
                    stat["doppelt"] += 1
                    continue
                contact = None
                if pmt["gegen"] >= 10000:
                    contact = contact_for(pmt["gegen"], pmt["name"])
                if pmt["art"] == "E":
                    kid = kat("E", "Erlöse") if 10000 <= pmt["gegen"] < 70000 else kat("E", None)
                    besch = f"{pmt['name'] or 'Zahlung'} – {pmt['beleg'] or pmt['text']}"
                else:
                    if rc:
                        kid = kat("A", kategorie_fuer_konto(rc["aufwand"], "A"))
                        besch = f"{rc['name']} – {rc['beschreibung']}" if rc["name"] else rc["beschreibung"]
                    elif 10000 <= pmt["gegen"] < 70000:
                        kid = kat("A", "Storno")
                        besch = f"Rückzahlung {pmt['name']}"
                    else:
                        kid = db.rule_for("A", f"{pmt['name']} {pmt['text']}") or kat("A", None)
                        besch = pmt["name"] or pmt["text"].replace("Zahlung zu ", "")
                if pmt["name"] and re.search(r"Sozialversicherung|SVS", pmt["name"], re.I):
                    kid = kat("A", "Sozialversicherung")
                notiz = "aus sevdesk" + (f" · {pmt['notiz']}" if pmt["notiz"] else "")
                bid = db.save_booking(dict(art=pmt["art"], datum=pmt["datum"], betrag=pmt["betrag"], beschreibung=besch,
                                           kategorie_id=kid, contact_id=contact, zahlungsart="Bank", privatanteil=0,
                                           notiz=notiz, invoice_id=None, bank_ref=ref))
                stat["buchungen"] += 1
                if belege and rc and rc["datei"]:
                    db.add_attachment_file(bid, rc["datei"])
                    stat["belege"] += 1
                did = doc_ids.get(pmt["beleg"]) if pmt["beleg"] else None
                if did:
                    from .abgleich import link_payment
                    d = db.one("SELECT * FROM documents WHERE id=?", (did,))
                    b = db.one("SELECT * FROM bookings WHERE id=?", (bid,))
                    if d["status"] != "Bezahlt":
                        link_payment(db, d, b)
                        stat["verknuepft"] += 1

        # 3) Belege ohne Zahlung → als Ausgabe aus dem Beleg anlegen
        if buchungen:
            for j, rc in enumerate(self.receipts):
                if j in used_receipts:
                    continue
                ref = f"sevdesk-beleg:{rc['beleg']}:{rc['betrag']:.2f}"
                if db.one("SELECT 1 FROM bookings WHERE bank_ref=?", (ref,)):
                    stat["doppelt"] += 1
                    continue
                bid = db.save_booking(dict(art="A", datum=rc["datum"], betrag=rc["betrag"],
                                           beschreibung=f"{rc['name']} – {rc['beschreibung']}" if rc["name"]
                                           else rc["beschreibung"],
                                           kategorie_id=kat("A", kategorie_fuer_konto(rc["aufwand"], "A")),
                                           contact_id=contact_for(rc["partner"], rc["name"]), zahlungsart="Bank",
                                           privatanteil=0, notiz="aus sevdesk (Beleg ohne Zahlung)", invoice_id=None,
                                           bank_ref=ref))
                stat["buchungen"] += 1
                if belege and rc["datei"]:
                    db.add_attachment_file(bid, rc["datei"])
                    stat["belege"] += 1
        db.add_year(self.year)
        return stat, notes

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
