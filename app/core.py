"""Kern: Konfiguration, Datenbank, Hilfsfunktionen."""
import json
import os
import re
import shutil
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

APP_NAME = "Quittly"
APP_TITLE = "Quittly"
OLD_APP_NAMES = ("Belegwerk", "FotoBuchhaltung")
VERSION = "1.0.8"


# ---------------------------------------------------------------- Hilfen
def eur(v, zeichen=True):
    v = v or 0.0
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s + (" €" if zeichen else "")


GLEICHE_ORDNER = [{"Beleuchtung", "Licht", "Licht & Effekte"}, {"Zubehör", "Kabel & Zubehör"}, {"Audio", "PA & Audio"}]


def gleicher_ordner(a, b):
    """Meinen zwei Equipment-Ordner aus verschiedenen Branchen dasselbe („Beleuchtung“ und „Licht & Effekte“)?"""
    return a != b and any(a in g and b in g for g in GLEICHE_ORDNER)


def amp(t):
    """Text für Knöpfe, Menüs und Haken: Qt macht aus einem „&“ sonst einen Unterstrich."""
    return (t or "").replace("&", "&&")


def uhrzeit(t):
    """„14“, „1430“, „14.30“, „14h30“, „14 Uhr“ → „14:30“. Was keine Uhrzeit ist, bleibt, wie es ist."""
    t = (t or "").strip()
    m = re.fullmatch(r"(\d{1,2})(?:\s*[:.,hH]\s*(\d{2})|(\d{2}))?\s*(?:h|uhr)?", t, re.I)
    if not m:
        return t
    h, mi = int(m[1]), int(m[2] or m[3] or 0)
    return f"{h:02d}:{mi:02d}" if h < 24 and mi < 60 or (h == 24 and mi == 0) else t


_MM = {f"{m:02d}" for m in range(1, 13)}


def iso_to_de(s):
    if not s:
        return ""
    if len(s) >= 10 and s[4] == s[7] == "-" and s[:4].isdigit() and s[5:7] in _MM and s[8:10].isdigit() and "01" <= s[8:10] <= "28":
        return f"{s[8:10]}.{s[5:7]}.{s[:4]}"                    # der Normalfall, viel schneller
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return s


def heute_iso():
    return date.today().isoformat()


def documents_dir():
    home = Path.home()
    for name in ("Documents", "Dokumente"):
        p = home / name
        if p.exists():
            return p
    return home


# ---------------------------------------------------------------- Konfiguration
def zeile(menge, preis):
    """Zeilenbetrag einer Position, kaufmännisch auf Cent gerundet. Die Rechnungssumme ist die Summe dieser Beträge."""
    from decimal import ROUND_HALF_UP, Decimal
    v = (Decimal(repr(float(menge or 0))) * Decimal(repr(float(preis or 0)))).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return float(v)


def summe(items):
    return round(sum(zeile(i["menge"], i["preis"]) for i in items), 2)


class Config:
    """Kleine JSON-Datei mit Datenordner und Backup-Ordner (liegt in %APPDATA%)."""

    def __init__(self):
        if os.environ.get("APPDATA"):
            base = Path(os.environ["APPDATA"])
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = Path.home() / ".config"
        test = bool(os.environ.get("QUITTLY_TEST"))            # Testversion: eigene Einstellungen (testkopie.py)
        self.dir = base / (APP_NAME + ("-Test" if test else ""))
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "config.json"
        for old_name in () if test else OLD_APP_NAMES:        # Umzug von früheren Programmnamen
            old = base / old_name / "config.json"
            if not self.path.exists() and old.exists():
                self.path.write_text(old.read_text(encoding="utf-8"), encoding="utf-8")
        self.data = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                self.data = {}
        self.data.setdefault("data_dir", str(documents_dir() / "Quittly"))
        self.data.setdefault("backup_dir", str(documents_dir() / "Quittly-Backup"))
        self.save()

    def get(self, k, d=None):
        return self.data.get(k, d)

    def set(self, k, v):
        self.data[k] = v
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- Datenbank
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS years (year INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY, typ TEXT NOT NULL DEFAULT 'Kunde',
    firma TEXT DEFAULT '', name TEXT DEFAULT '', strasse TEXT DEFAULT '',
    plz TEXT DEFAULT '', ort TEXT DEFAULT '', land TEXT DEFAULT 'Österreich',
    email TEXT DEFAULT '', telefon TEXT DEFAULT '', uid TEXT DEFAULT '',
    iban TEXT DEFAULT '', bic TEXT DEFAULT '', bank TEXT DEFAULT '',
    gisa TEXT DEFAULT '', notiz TEXT DEFAULT '', kundennummer TEXT DEFAULT '',
    steuernummer TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY, art TEXT NOT NULL, name TEXT NOT NULL,
    kz TEXT DEFAULT '', sort INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY, art TEXT NOT NULL, datum TEXT NOT NULL,
    betrag REAL NOT NULL DEFAULT 0, beschreibung TEXT DEFAULT '',
    kategorie_id INTEGER, contact_id INTEGER, zahlungsart TEXT DEFAULT 'Bank',
    privatanteil REAL DEFAULT 0, notiz TEXT DEFAULT '', invoice_id INTEGER,
    bank_ref TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY, booking_id INTEGER NOT NULL,
    pfad TEXT NOT NULL, original_name TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY, typ TEXT NOT NULL, nummer TEXT DEFAULT '',
    datum TEXT, faellig TEXT, contact_id INTEGER, empfaenger TEXT DEFAULT '',
    betreff TEXT DEFAULT '', einleitung TEXT DEFAULT '', schluss TEXT DEFAULT '',
    status TEXT DEFAULT 'Entwurf', bezahlt_am TEXT, pdf_pfad TEXT DEFAULT '',
    aus_angebot INTEGER, lieferdatum TEXT, anrede TEXT DEFAULT '',
    kundennummer TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, details TEXT DEFAULT '',
    einheit TEXT DEFAULT 'Pauschal', preis REAL DEFAULT 0, sort INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS equipment (
    id INTEGER PRIMARY KEY, booking_id INTEGER, name TEXT NOT NULL, kaufdatum TEXT, preis REAL DEFAULT 0,
    nutzungsdauer INTEGER DEFAULT 5, seriennummer TEXT DEFAULT '', notiz TEXT DEFAULT '',
    ausgeschieden_am TEXT, verkaufspreis REAL);
CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY, typ TEXT NOT NULL, name TEXT NOT NULL, daten TEXT NOT NULL DEFAULT '{}',
    standard INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY, muster TEXT NOT NULL, art TEXT DEFAULT '*', kategorie_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY, datum TEXT NOT NULL, start TEXT DEFAULT '', ziel TEXT DEFAULT '',
    zweck TEXT DEFAULT '', contact_id INTEGER, km REAL DEFAULT 0, hin_zurueck INTEGER DEFAULT 1,
    satz REAL DEFAULT 0.5, notiz TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS time_entries (
    id INTEGER PRIMARY KEY, job_id INTEGER, start TEXT, ende TEXT, sekunden INTEGER DEFAULT 0,
    taetigkeit TEXT DEFAULT '', notiz TEXT DEFAULT '', verrechnet INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS calculations (
    id INTEGER PRIMARY KEY, name TEXT DEFAULT '', job_id INTEGER, vorlage INTEGER DEFAULT 0,
    daten TEXT DEFAULT '{}', geaendert TEXT);
-- Welche Kalkulation gehört zu welchem Auftrag? „plan“ ist der Stand beim Zuordnen und ändert sich danach nicht mehr.
CREATE TABLE IF NOT EXISTS calc_jobs (
    job_id INTEGER PRIMARY KEY, calc_id INTEGER, plan TEXT DEFAULT '', erstellt TEXT, ist TEXT);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY, booking_id INTEGER NOT NULL, document_id INTEGER NOT NULL, betrag REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_pay_booking ON payments(booking_id);
CREATE INDEX IF NOT EXISTS idx_pay_doc ON payments(document_id);
CREATE TRIGGER IF NOT EXISTS trg_pay_book_del AFTER DELETE ON bookings
    BEGIN DELETE FROM payments WHERE booking_id=old.id; END;
CREATE TRIGGER IF NOT EXISTS trg_pay_doc_del AFTER DELETE ON documents
    BEGIN DELETE FROM payments WHERE document_id=old.id; END;
CREATE TRIGGER IF NOT EXISTS trg_pay_book_ins AFTER INSERT ON bookings WHEN new.invoice_id IS NOT NULL
    BEGIN INSERT INTO payments(booking_id, document_id, betrag) VALUES(new.id, new.invoice_id, new.betrag); END;
CREATE TRIGGER IF NOT EXISTS trg_pay_book_upd AFTER UPDATE OF invoice_id ON bookings
    WHEN new.invoice_id IS NOT NULL AND NOT EXISTS
         (SELECT 1 FROM payments WHERE booking_id=new.id AND document_id=new.invoice_id)
    BEGIN DELETE FROM payments WHERE booking_id=new.id;
          INSERT INTO payments(booking_id, document_id, betrag) VALUES(new.id, new.invoice_id, new.betrag); END;
CREATE TRIGGER IF NOT EXISTS trg_pay_book_null AFTER UPDATE OF invoice_id ON bookings WHEN new.invoice_id IS NULL
    BEGIN DELETE FROM payments WHERE booking_id=new.id; END;
CREATE TABLE IF NOT EXISTS recurring (
    id INTEGER PRIMARY KEY, art TEXT NOT NULL DEFAULT 'buchung', bezeichnung TEXT DEFAULT '',
    intervall TEXT DEFAULT 'monatlich', naechstes TEXT, aktiv INTEGER DEFAULT 1, daten TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY, titel TEXT DEFAULT '', contact_id INTEGER, art TEXT DEFAULT '', datum TEXT,
    zeit TEXT DEFAULT '', ort TEXT DEFAULT '', ansprechpartner TEXT DEFAULT '', telefon TEXT DEFAULT '',
    status TEXT DEFAULT 'Anfrage', liefertermin TEXT, anzahlung INTEGER DEFAULT 0, bilder INTEGER DEFAULT 0,
    galerie TEXT DEFAULT '', notiz TEXT DEFAULT '', packliste TEXT DEFAULT '', erstellt TEXT);
CREATE TRIGGER IF NOT EXISTS trg_calc_job_del AFTER DELETE ON jobs
    BEGIN DELETE FROM calc_jobs WHERE job_id=old.id; END;
CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY, job_id INTEGER, document_id INTEGER, name TEXT DEFAULT '', pfad TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, stufe INTEGER DEFAULT 1, datum TEXT,
    frist TEXT, gebuehr REAL DEFAULT 0, pdf_pfad TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS document_items (
    id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, pos INTEGER,
    beschreibung TEXT DEFAULT '', details TEXT DEFAULT '', menge REAL DEFAULT 1, einheit TEXT DEFAULT 'Stk',
    preis REAL DEFAULT 0);
"""

# Kennzahlen laut E1a – vor der Steuererklärung mit der aktuellen Ausfüllhilfe abgleichen!
DEFAULT_CATEGORIES = [
    ("E", "Erlöse (Leistungen)", "9040"),
    ("E", "Sonstige Einnahmen", ""),
    ("E", "Nicht zugeordnet", ""),
    ("E", "Versicherungsersatz / Schadenersatz (zählt nicht zur 55.000-€-Grenze)", "9090"),
    ("E", "Privat / nicht betrieblich", "–"),
    ("E", "Storno / Gutschrift von Lieferanten (mindert Ausgaben)", ""),
    ("A", "Material & Waren", "9100"),
    ("A", "Fremdleistungen", "9110"),
    ("A", "Abschreibung (AfA)", "9130"),
    ("A", "Geringwertige Wirtschaftsgüter (bis 1.000 €)", "9130"),
    ("A", "Instandhaltung & Reparatur", "9230"),
    ("A", "Reise- & Fahrtkosten (Kilometergeld)", "9160"),
    ("A", "Miete & Leasing", "9180"),
    ("A", "Lizenzen & Software", "9190"),
    ("A", "Abos & Mitgliedschaften", "9230"),
    ("A", "Arbeitsmittel (Geräte, Werkzeug, Zubehör)", "9130"),
    ("A", "Werbung (Website, Inserate, Visitenkarten)", "9200"),
    ("A", "Sozialversicherung (SVS)", "9225"),
    ("A", "Übrige Ausgaben (Telefon, Bankgebühren, Büro)", "9230"),
    ("A", "Nicht zugeordnet", ""),
    ("A", "Privat / nicht betrieblich (z. B. Einkommensteuer)", "–"),
    ("A", "Storno / Rückzahlung an Kunden (mindert Einnahmen)", "9040"),
]

DEFAULT_SETTINGS = {
    "rechnung_vorbefuellen": "1",
    "km_satz_kunde": "0.50",
    "svs_grenze": "6613.20",
    "miet_aufschlag": "0",
    "kleinunternehmer_text": "Der Rechnungsbetrag enthält gem. §6 Abs. 1 Z 27 UStG 1994 keine Umsatzsteuer",
    "zahlungsziel_tage": "7",
    "angebot_gueltig_tage": "30",
    "rechnung_nummer_start": "1000",
    "angebot_nummer_start": "1000",
    "anrede": "Sehr geehrte Damen und Herren,",
    "zahlungsbedingungen": "Zahlungsbedingungen: Zahlung innerhalb von {tage} Tagen ab Rechnungseingang ohne Abzüge.",
    "zahlungshinweis": "Bitte überweisen Sie den Rechnungsbetrag unter Angabe der Rechnungsnummer auf das unten angegebene Konto.\nDer Rechnungsbetrag ist bis zum {faellig} fällig.",
    "gruss": "Mit freundlichen Grüßen",
    "mail_betreff_rechnung": "Rechnung {nummer} – {auftrag} – {firma}",
    "mail_betreff_angebot": "Angebot {nummer} – {auftrag} – {firma}",
    "mail_betreff_mahnung": "Zahlungserinnerung zu Rechnung {nummer} – {auftrag} – {firma}",
    "mail_text": "Sehr geehrte Damen und Herren,\n\nim Anhang finden Sie {dokument} {nummer}.\n\nBei Fragen melden Sie sich gerne jederzeit.\n\nMit freundlichen Grüßen\n{name}\n{firma}",
    "mail_anrede_person": "Guten Tag {kunde},",
    "mail_anrede_firma": "Sehr geehrte Damen und Herren,",
    "mail_text_rechnung": "{anrede}\n\nvielen Dank für Ihren Auftrag! Anbei sende ich Ihnen die Rechnung {nummer} über {betrag}. "
                          "Bitte überweisen Sie den Betrag bis {faellig}.\n\nBei Fragen melden Sie sich gerne jederzeit."
                          "\n\nMit freundlichen Grüßen\n{name}\n{firma}",
    "mail_text_angebot": "{anrede}\n\nvielen Dank für Ihre Anfrage! Anbei finden Sie mein Angebot {nummer} über {betrag}"
                         " – gültig bis {faellig}.\n\nIch freue mich auf Ihre Rückmeldung.\n\nMit freundlichen Grüßen"
                         "\n{name}\n{firma}",
    "mail_text_mahnung": "{anrede}\n\nanbei sende ich Ihnen eine Zahlungserinnerung zu meiner Rechnung {nummer} über "
                         "{betrag}. Falls Sie inzwischen bezahlt haben, betrachten Sie diese Nachricht bitte als "
                         "gegenstandslos.\n\nMit freundlichen Grüßen\n{name}\n{firma}",
    "mail_betreff_termin": "Terminbestätigung: {auftrag} am {termin}",
    "mail_text_termin": "{anrede}\n\nhiermit bestätige ich unseren Termin:\n\n{auftrag}\nDatum: {termin}\nUhrzeit: {uhrzeit}\nOrt: {ort}\n\n"
                        "Falls sich etwas ändert, melden Sie sich gerne jederzeit.\n\nMit freundlichen Grüßen\n{name}\n{firma}",
    "mail_betreff_galerie": "Eure Galerie – {auftrag}",
    "mail_text_galerie": "Hallo {kunde_vorname},\n\neure Bilder sind fertig! Hier geht es zur Galerie:\n{galerie}\nPasswort: {passwort}\n\n"
                         "Viel Freude damit!\n\nLiebe Grüße\n{name}",
    "mail_betreff_danke": "Vielen Dank – {firma}",
    "mail_text_danke": "{anrede}\n\nvielen Dank für die angenehme Zusammenarbeit und Ihr Vertrauen! Ich würde mich freuen, wenn Sie mich "
                       "weiterempfehlen oder mir eine kurze Rückmeldung geben.\n\nMit freundlichen Grüßen\n{name}\n{firma}",
    "mail_betreff_frei": "",
    "mail_text_frei": "{anrede}\n\n\n\nMit freundlichen Grüßen\n{name}\n{firma}",
    "mail_kopie": "0",
    "mail_kopie_an": "",
    "mail_beispiele": "",
    "mail_bearbeiten_rechnung": "1",
    "mail_bearbeiten_angebot": "1",
    "mail_bearbeiten_mahnung": "0",
    "app_name": "Quittly",
    "firmenname": "",
    "app_icon": "",
    "km_satz": "0.50",
    "fahrt_start": "",
    "mahnung_titel_1": "Zahlungserinnerung",
    "mahnung_titel_2": "1. Mahnung",
    "mahnung_titel_3": "2. Mahnung",
    "mahnung_text_1": "sicherlich haben Sie unsere Rechnung {nummer} vom {datum} in Ihrem Postfach übersehen. Ich bitte Sie höflich, den offenen Betrag bis zum {frist} zu begleichen.",
    "mahnung_text_2": "leider konnte ich zu meiner Rechnung {nummer} vom {datum} trotz Zahlungserinnerung noch keinen Zahlungseingang feststellen. Bitte überweisen Sie den offenen Betrag bis spätestens {frist}.",
    "mahnung_text_3": "trotz Mahnung ist meine Rechnung {nummer} vom {datum} weiterhin offen. Bitte begleichen Sie den Betrag umgehend, spätestens bis {frist}. Andernfalls muss ich weitere Schritte einleiten.",
    "mahnung_schluss": "Sofern Sie die Zahlung zwischenzeitlich veranlasst haben, betrachten Sie dieses Schreiben bitte als gegenstandslos.",
    "bank_anfangssaldo": "0",
    "logo_pfad": "",
    "rechnung_einleitung": "vielen Dank für Ihren Auftrag und das damit verbundene Vertrauen!\nHiermit stelle ich Ihnen die folgenden Leistungen in Rechnung:",
    "rechnung_schluss": "",
    "angebot_einleitung": "vielen Dank für Ihre Anfrage!\nGerne biete ich Ihnen die folgenden Leistungen an:",
    "angebot_schluss": "Dieses Angebot ist gültig bis zum {gueltig}. Ich freue mich auf Ihre Rückmeldung!",
}

# Spalten, die in späteren Versionen dazugekommen sind (werden bei alten Datenbanken ergänzt)
MIGRATIONS = [
    ("contacts", "kundennummer", "TEXT DEFAULT ''"), ("contacts", "steuernummer", "TEXT DEFAULT ''"),
    ("documents", "lieferdatum", "TEXT"), ("documents", "anrede", "TEXT DEFAULT ''"),
    ("documents", "kundennummer", "TEXT DEFAULT ''"), ("documents", "importiert", "INTEGER DEFAULT 0"),
    ("document_items", "details", "TEXT DEFAULT ''"), ("documents", "vorlage_id", "INTEGER"),
    ("documents", "korrektur_von", "INTEGER"),
    ("documents", "job_id", "INTEGER"), ("bookings", "job_id", "INTEGER"), ("trips", "job_id", "INTEGER"),
    ("jobs", "extra", "TEXT DEFAULT ''"), ("documents", "rechnungsart", "TEXT DEFAULT ''"),
    ("contacts", "rechtsform", "TEXT DEFAULT ''"), ("contacts", "kontaktart", "TEXT DEFAULT ''"),
    ("contacts", "anrede", "TEXT DEFAULT ''"), ("equipment", "gruppe", "TEXT DEFAULT ''"),
    ("trips", "rechnung_id", "INTEGER"),
    # 0.16
    ("contacts", "zahlungsziel", "INTEGER"), ("bookings", "steuerjahr", "INTEGER"),
    ("bookings", "leistungsdatum", "TEXT"), ("bookings", "privat", "INTEGER DEFAULT 0"),
    ("trips", "privat", "INTEGER DEFAULT 0"), ("jobs", "privat", "INTEGER DEFAULT 0"),
    ("contacts", "privat", "INTEGER DEFAULT 0"), ("documents", "bezahlt_ohne_buchung", "INTEGER DEFAULT 0"),
    # 0.16.2
    ("equipment", "verkauf_buchung", "INTEGER"),
    # 0.17
    ("equipment", "garantie_bis", "TEXT"), ("equipment", "garantie_notiz", "TEXT DEFAULT ''"),
    ("documents", "zahlungstext", "TEXT"), ("documents", "erlassen", "REAL DEFAULT 0"),
    ("bookings", "zahlungsart_name", "TEXT DEFAULT ''"),
    ("documents", "kalk_id", "INTEGER"), ("documents", "kalk_plan", "TEXT"),
    # 0.18
    ("bookings", "gutschrift_zu", "INTEGER"), ("bookings", "gutschrift_kat", "INTEGER"),
    ("bookings", "fixkosten", "INTEGER DEFAULT 0"), ("documents", "summe_fix", "REAL"),
    ("products", "grund", "REAL"), ("products", "inkl", "REAL"), ("document_items", "rabatt", "REAL"),
]

# Standard-Status für Aufträge – in Quittly frei anpassbar (Name, Farbe, Reihenfolge, „abgeschlossen“)
DEFAULT_JOB_STATUS = [
    {"name": "Anfrage", "farbe": "#e0e7ff", "phase": "offen"},
    {"name": "Angebot gesendet", "farbe": "#dbeafe", "phase": "offen"},
    {"name": "Gebucht", "farbe": "#fef3c7", "phase": "offen"},
    {"name": "In Arbeit", "farbe": "#fed7aa", "phase": "offen"},
    {"name": "Geliefert", "farbe": "#d1fae5", "phase": "geliefert"},
    {"name": "Abgeschlossen", "farbe": "#a7f3d0", "phase": "fertig"},
    {"name": "Abgesagt", "farbe": "#f3f4f6", "phase": "fertig"},
]
# Häufige österreichische Postleitzahlen (Rest kommt aus den eigenen Kontakten)
PLZ_AT = {"1010": "Wien", "1020": "Wien", "1030": "Wien", "1040": "Wien", "1050": "Wien", "1060": "Wien",
          "1070": "Wien", "1080": "Wien", "1090": "Wien", "1100": "Wien", "1110": "Wien", "1120": "Wien",
          "1130": "Wien", "1140": "Wien", "1150": "Wien", "1160": "Wien", "1170": "Wien", "1180": "Wien",
          "1190": "Wien", "1200": "Wien", "1210": "Wien", "1220": "Wien", "1230": "Wien",
          "4020": "Linz", "4030": "Linz", "4040": "Linz", "4050": "Traun", "4060": "Leonding", "4061": "Pasching",
          "4070": "Eferding", "4100": "Ottensheim", "4150": "Rohrbach-Berg", "4160": "Aigen-Schlägl",
          "4170": "Haslach an der Mühl", "4190": "Bad Leonfelden", "4201": "Gramastetten", "4210": "Gallneukirchen",
          "4222": "St. Georgen an der Gusen", "4240": "Freistadt", "4300": "St. Valentin", "4310": "Mauthausen",
          "4320": "Perg", "4400": "Steyr", "4407": "Steyr-Gleink", "4470": "Enns", "4481": "Asten",
          "4490": "St. Florian", "4502": "St. Marien", "4600": "Wels", "4614": "Marchtrenk", "4623": "Gunskirchen",
          "4650": "Lambach", "4690": "Schwanenstadt", "4710": "Grieskirchen", "4780": "Schärding",
          "4800": "Attnang-Puchheim", "4810": "Gmunden", "4820": "Bad Ischl", "4840": "Vöcklabruck",
          "4860": "Lenzing", "4910": "Ried im Innkreis", "5020": "Salzburg", "5280": "Braunau am Inn",
          "6020": "Innsbruck", "8010": "Graz", "8020": "Graz", "9020": "Klagenfurt", "9500": "Villach",
          "3100": "St. Pölten", "3300": "Amstetten", "2700": "Wiener Neustadt", "7000": "Eisenstadt",
          "6900": "Bregenz"}

JOB_PHASEN = [("offen", "läuft (Liefertermin wird überwacht)"), ("geliefert", "geliefert (nur noch abrechnen)"),
              ("fertig", "abgeschlossen (nicht mehr bei den aktiven)")]
JOB_ARTEN = ["Hochzeit", "Business / Portrait", "Event", "Produkt", "Familie / Baby", "Immobilie", "Sonstiges"]
BILD_ENDUNGEN = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".webp", ".cr2", ".cr3", ".nef", ".arw",
                 ".raf", ".orf", ".rw2", ".dng", ".mp4", ".mov"}

PREISARTEN = ["Pauschal", "Stk", "Std", "Tag", "km", "Bilder", "Set", "Paket"]

# ------------------------------------------------------------------ Branchen-Vorschläge für die anpassbaren Listen
BRANCHEN = ["Fotograf", "DJ", "Videograf", "Sonstiges"]
BRANCHEN_LISTEN = {
    "Fotograf": {
        "auftragsart": JOB_ARTEN,
        "einheiten": PREISARTEN,
        "packvorlagen": {
            "Hochzeit": ["Kamera-Body 1", "Kamera-Body 2 (Backup)", "Weitwinkel-Zoom", "Standard-Zoom", "Tele-Zoom",
                         "Festbrennweite 50/85 mm", "Aufsteckblitz + Ersatz", "Akkus geladen", "Speicherkarten formatiert",
                         "Stativ", "Reflektor", "Regenschutz", "Shotlist ausgedruckt"],
            "Portrait / Business": ["Kamera", "Portrait-Objektiv", "Blitz + Softbox", "Lichtstativ", "Hintergrund",
                                    "Akkus geladen", "Speicherkarten formatiert", "Laptop für Tethering"],
        },
    },
    "DJ": {
        "auftragsart": ["Hochzeit", "Geburtstag", "Firmenfeier", "Weihnachtsfeier", "Club / Bar", "Ball",
                        "Sonstiges"],
        "einheiten": ["Pauschal", "Std", "Verlängerungsstd", "Stk", "Tag", "km", "Set"],
        "packvorlagen": {
            "Hochzeit komplett": ["Controller / Mixer", "Laptop + Netzteil", "Backup-USB-Stick", "Kopfhörer",
                                  "Lautsprecher (2×)", "Subwoofer", "Boxenstative", "Funkmikrofon + Batterien",
                                  "Lichteffekte", "Nebelmaschine + Fluid", "XLR- und Stromkabel",
                                  "Mehrfachsteckdosen / Kabeltrommel", "Gaffa / Kabelbrücke", "Ablaufplan ausgedruckt"],
            "Kleines Setup": ["Controller", "Laptop + Netzteil", "Backup-USB-Stick", "Kopfhörer",
                              "Aktivlautsprecher (2×)", "Mikrofon", "Kabel", "Mehrfachsteckdose"],
        },
    },
    "Videograf": {
        "auftragsart": ["Hochzeit", "Imagefilm", "Event", "Social Media", "Musikvideo", "Sonstiges"],
        "einheiten": ["Pauschal", "Std", "Tag", "Stk", "Minute Film", "km"],
        "packvorlagen": {
            "Dreh komplett": ["Kamera A", "Kamera B", "Gimbal", "Objektive", "Funkstrecken / Lavaliers",
                              "Audio-Recorder", "Stativ", "Slider", "Drohne + Akkus", "LED-Licht", "Akkus geladen",
                              "Speicherkarten formatiert", "ND-Filter"],
        },
    },
    "Sonstiges": {
        "auftragsart": ["Auftrag", "Projekt", "Event", "Beratung", "Sonstiges"],
        "einheiten": PREISARTEN,
        "packvorlagen": {"Standard": ["Unterlagen", "Laptop", "Ladegeräte"]},
    },
}
LISTEN = {"auftragsart": "Auftragsarten", "einheiten": "Einheiten / Preisarten", "equipmentgruppen": "Equipment-Gruppen",
          "anreden": "Anreden", "rechtsformen": "Rechtsformen"}
LISTEN_STANDARD = {            # Listen, die nicht von der Branche abhängen
    "anreden": ["Frau", "Herr", "Divers"],
    "rechtsformen": ["Einzelunternehmen", "e.U.", "OG", "KG", "GmbH", "FlexCo", "GmbH & Co KG", "AG", "Verein", "Sonstige"],
}
BRANCHEN_LISTEN["Fotograf"]["equipmentgruppen"] = ["Kamera", "Objektive", "Beleuchtung", "Zubehör", "IT & Software",
                                                  "Sonstiges"]
BRANCHEN_LISTEN["DJ"]["equipmentgruppen"] = ["Audio", "Licht & Effekte", "Controller & Laptop", "Kabel & Zubehör",
                                            "Transport", "Sonstiges"]
BRANCHEN_LISTEN["Videograf"]["equipmentgruppen"] = ["Kamera", "Objektive", "Audio", "Licht", "Stabilisierung & Drohne",
                                                   "IT & Software", "Sonstiges"]
BRANCHEN_LISTEN["Sonstiges"]["equipmentgruppen"] = ["Geräte", "IT & Software", "Zubehör", "Sonstiges"]
# weitere Branchen (0.16)
BRANCHEN_LISTEN["Handwerk"] = {
    "auftragsart": ["Reparatur", "Montage", "Wartung", "Neubau / Umbau", "Notdienst", "Beratung", "Sonstiges"],
    "einheiten": ["Pauschal", "Std", "Stk", "m", "m²", "lfm", "kg", "km", "Tag"],
    "packvorlagen": {"Baustelle": ["Werkzeugkoffer", "Akkuschrauber + Akkus", "Messgeräte", "Material laut Liste",
                                   "Schutzausrüstung", "Abdeckfolie", "Kabeltrommel", "Arbeitsbericht-Formular"]},
    "equipmentgruppen": ["Werkzeug", "Maschinen", "Fahrzeug", "Messgeräte", "IT & Software", "Sonstiges"]}
BRANCHEN_LISTEN["Grafik & Design"] = {
    "auftragsart": ["Logo / Branding", "Website", "Print", "Social Media", "Illustration", "Sonstiges"],
    "einheiten": ["Pauschal", "Std", "Stk", "Korrekturschleife", "Tag"],
    "packvorlagen": {"Kundentermin": ["Laptop", "Tablet + Stift", "Moodboard", "Farbmuster", "Präsentation"]},
    "equipmentgruppen": ["Computer", "Software", "Tablet", "Drucker & Papier", "Sonstiges"]}
BRANCHEN_LISTEN["Musiker / Band"] = {
    "auftragsart": ["Hochzeit", "Konzert", "Firmenfeier", "Kirche / Trauung", "Unterricht", "Studio", "Sonstiges"],
    "einheiten": ["Pauschal", "Std", "Set", "Stk", "km", "Tag"],
    "packvorlagen": {"Gig": ["Instrumente", "Stimmgerät", "Ersatzsaiten", "Kabel", "PA / Monitor", "Mikrofone",
                             "Notenständer + Noten", "Setlist ausgedruckt", "Mehrfachsteckdose"]},
    "equipmentgruppen": ["Instrumente", "PA & Audio", "Mikrofone", "Kabel & Zubehör", "Transport", "Sonstiges"]}
BRANCHEN = ["Fotograf", "Videograf", "DJ", "Musiker / Band", "Handwerk", "Grafik & Design", "Sonstiges"]

# Branchen-Theme: Symbole und eigene Felder im Auftrag (gespeichert in jobs.extra["felder"])
BRANCHEN_THEMA = {
    "Fotograf": {"equipment": "equipment", "auftraege": "auftraege"},
    "Videograf": {"equipment": "video", "auftraege": "auftraege"},
    "DJ": {"equipment": "lautsprecher", "auftraege": "musik"},
    "Musiker / Band": {"equipment": "musik", "auftraege": "musik"},
    "Handwerk": {"equipment": "werkzeug", "auftraege": "werkzeug"},
    "Grafik & Design": {"equipment": "laptop", "auftraege": "pinsel"},
    "Sonstiges": {"equipment": "box", "auftraege": "auftraege"},
}
BRANCHEN_FELDER = {   # (Schlüssel, Bezeichnung, Art: text | lang | zahl)
    "Fotograf": [("bildstil", "Bildstil / Look", "text"), ("bildanzahl", "Vereinbarte Bildanzahl", "zahl"),
                 ("nutzungsrechte", "Nutzungsrechte", "text")],
    "Videograf": [("filmlaenge", "Filmlänge", "text"), ("musik", "Musikwunsch", "text"),
                  ("drohne", "Drohne erlaubt / Genehmigung", "text"), ("abgabeformat", "Abgabeformat", "text")],
    "DJ": [("gaeste", "Gästeanzahl", "zahl"), ("moderation", "Moderation / Ansagen", "lang"),
           ("dresscode", "Dresscode", "text")],
    "Musiker / Band": [("setlist", "Setlist / Wunschlieder", "lang"), ("besetzung", "Besetzung", "text"),
                       ("buehne", "Bühne / Strom", "text")],
    "Handwerk": [("baustelle", "Baustelle / Zugang", "text"), ("material", "Material", "lang"),
                 ("arbeitsstunden", "Geschätzte Arbeitsstunden", "zahl")],
    "Grafik & Design": [("formate", "Formate / Größen", "text"), ("korrekturen", "Korrekturschleifen", "zahl"),
                        ("farben", "Farben / CI", "text")],
    "Sonstiges": [],
}

RECHTSFORMEN = LISTEN_STANDARD["rechtsformen"]
ICON_AUSWAHL = ["uebersicht", "auftraege", "rechnung", "kontakte", "produkte", "buchungen", "fahrten", "auto",
                "equipment", "werkzeug", "laptop", "lautsprecher", "musik", "video", "pinsel", "box", "koffer",
                "kalender", "dokumente", "ordner", "bank", "stern", "herz", "einstellungen"]

FRAGEBOGEN = {
    "DJ": ["Wie viele Gäste erwartet ihr ungefähr?", "Musikrichtungen, die gut ankommen:",
           "Must-play-Songs (unbedingt spielen):", "Do-not-play (bitte nicht spielen):",
           "Song für den Eröffnungstanz / Einzug:", "Besondere Programmpunkte (Torte, Spiele, Reden …) mit Uhrzeit:",
           "Gibt es eine Sperrstunde oder Lautstärkebegrenzung?", "Ansprechpartner am Tag (Name, Telefon):"],
    "Fotograf": ["Wie viele Gäste erwartet ihr ungefähr?", "Welche Momente sind euch besonders wichtig?",
                 "Familien- / Gruppenfotos – welche Konstellationen?", "Gibt es Personen, die unbedingt aufs Foto müssen?",
                 "Ablauf des Tages mit Uhrzeiten:", "Location(s) für das Paarshooting:",
                 "Ansprechpartner am Tag (Name, Telefon):"],
}
FRAGEBOGEN["Videograf"] = FRAGEBOGEN["Fotograf"]
FRAGEBOGEN["Sonstiges"] = FRAGEBOGEN["Fotograf"]
FRAGEBOGEN["Musiker / Band"] = FRAGEBOGEN["DJ"]
FRAGEBOGEN["Handwerk"] = ["Wo genau ist der Einsatzort (Adresse, Stockwerk, Zufahrt)?", "Was soll gemacht werden?",
                          "Gibt es Fotos oder Pläne?", "Wann ist der Zugang möglich?", "Wer ist vor Ort erreichbar?"]
FRAGEBOGEN["Grafik & Design"] = ["Wofür wird das Design verwendet?", "Gibt es bestehende Farben/Schriften (CI)?",
                                 "Welche Formate werden gebraucht?", "Beispiele, die dir gefallen:",
                                 "Bis wann wird es gebraucht?"]

JOB_EXTRA_DEFAULT = {"aufbau": "", "beginn": "", "ende": "", "abbau": "", "verl_std": 0.0, "verl_satz": 0.0,
                     "ablauf": [], "must": "", "dont": "", "eroeffnung": "", "wuensche": "",
                     "loc_kontakt": "", "loc_strom": "", "loc_ladezone": "", "loc_laerm": "", "loc_sperrstunde": "",
                     "loc_notiz": "", "verleih": []}

RECHNUNG_STATUS = ["Entwurf", "Offen", "Bezahlt", "Überfällig", "Storniert"]
ANGEBOT_STATUS = ["Entwurf", "Gesendet", "Angenommen", "Abgelehnt"]
STATUS_FARBEN = {
    "Entwurf": "#e5e7eb", "Offen": "#fef3c7", "Bezahlt": "#d1fae5",
    "Überfällig": "#fee2e2", "Storniert": "#f3f4f6", "Gesendet": "#dbeafe",
    "Angenommen": "#d1fae5", "Abgelehnt": "#fee2e2",
}


class Database:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for sub in ("Belege", "Rechnungen", "Angebote"):
            (self.data_dir / sub).mkdir(exist_ok=True)
        self.path = self.data_dir / "daten.db"
        self.include_private = False      # Privatmodus: private Einträge mit anzeigen
        self.open()

    # -- Privatmodus
    def only_business(self):
        """with db.only_business(): … – für Steuer-Exporte: private Einträge nie dabei."""
        db = self

        class _Ctx:
            def __enter__(self):
                self.old = db.include_private
                db.include_private = False
                return db

            def __exit__(self, *a):
                db.include_private = self.old
        return _Ctx()

    def _priv(self, alias=""):
        return "" if self.include_private else f" AND COALESCE({alias}privat,0)=0"

    @classmethod
    def tax_date(cls, r):
        """Datum für steuerliche Zeiträume: Zahlungsdatum, bei abweichendem Steuerjahr der 31.12. bzw. 1.1."""
        y = cls.tax_year(r)
        dy = int((r["datum"] or "0000")[:4] or 0)
        if y == dy:
            return r["datum"]
        return f"{y}-12-31" if y < dy else f"{y}-01-01"

    @staticmethod
    def tax_year(r):
        """Steuerjahr einer Buchung: abweichend eingetragen oder Jahr des Zahlungsdatums (Zuflussprinzip)."""
        try:
            sj = r["steuerjahr"]
        except (IndexError, KeyError):
            sj = None
        return int(sj) if sj else int((r["datum"] or "0000")[:4] or 0)

    # -- Verbindung
    def open(self):
        self.con = sqlite3.connect(self.path)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.create_function("zeile", 2, zeile, deterministic=True)
        self.con.executescript(SCHEMA)
        self._migrate()
        self._seed()

    def _migrate(self):
        for table, col, typ in MIGRATIONS:
            cols = [r[1] for r in self.con.execute(f"PRAGMA table_info({table})")]
            if col not in cols:
                self.con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        # Indizes für schnelle Listen (nach den Spalten-Migrationen, da z. B. job_id erst so dazukommt)
        for sql in ("CREATE INDEX IF NOT EXISTS idx_book_invoice ON bookings(invoice_id)",
                    "CREATE INDEX IF NOT EXISTS idx_book_datum ON bookings(datum)",
                    "CREATE INDEX IF NOT EXISTS idx_book_job ON bookings(job_id)",
                    "CREATE INDEX IF NOT EXISTS idx_items_doc ON document_items(document_id)",
                    "CREATE INDEX IF NOT EXISTS idx_att_booking ON attachments(booking_id)",
                    "CREATE INDEX IF NOT EXISTS idx_doc_job ON documents(job_id)",
                    "CREATE INDEX IF NOT EXISTS idx_trip_job ON trips(job_id)"):
            try:
                self.con.execute(sql)
            except sqlite3.OperationalError:
                pass
        self.con.commit()

    def close(self):
        try:
            self.con.close()
        except Exception:
            pass

    def _seed(self):
        c = self.con
        if not c.execute("SELECT 1 FROM categories LIMIT 1").fetchone():
            for i, (art, name, kz) in enumerate(DEFAULT_CATEGORIES):
                c.execute("INSERT INTO categories(art,name,kz,sort) VALUES(?,?,?,?)", (art, name, kz, i))
        if not c.execute("SELECT 1 FROM contacts WHERE typ='Eigene'").fetchone():
            c.execute("INSERT INTO contacts(typ, name, land) VALUES('Eigene', '', 'Österreich')")
        # E1a: Kennzahl 9150 gilt nur für Gebäude-Instandhaltung – Reparaturen an Geräten gehören zu 9230
        if not c.execute("SELECT 1 FROM settings WHERE key='kz_fix_9150'").fetchone():
            c.execute("UPDATE categories SET kz='9230' WHERE kz='9150' AND name LIKE 'Instandhaltung%'")
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('kz_fix_9150','1')")
        for art, name, kz in DEFAULT_CATEGORIES:          # neue Standard-Kategorien bei alten Datenbanken
            if name.startswith(("Privat", "Storno", "Versicherungsersatz")) and not c.execute(
                    "SELECT 1 FROM categories WHERE art=? AND name=?", (art, name)).fetchone():
                c.execute("INSERT INTO categories(art,name,kz,sort) VALUES(?,?,?,?)", (art, name, kz, 5))
        # alte Einstellung „mail_text“ (ein Text für alles) – wenn selbst geändert, für alle Typen übernehmen
        if not c.execute("SELECT 1 FROM settings WHERE key='mail_text_rechnung'").fetchone():
            old = c.execute("SELECT value FROM settings WHERE key='mail_text'").fetchone()
            if old and old[0] and old[0].replace("\\n", "\n") != DEFAULT_SETTINGS["mail_text"]:
                for k in ("mail_text_rechnung", "mail_text_angebot", "mail_text_mahnung"):
                    c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, old[0]))
        # Zahlungs-Zuordnungen (eine Zahlung → mehrere Rechnungen): bestehende Verknüpfungen übernehmen
        if not c.execute("SELECT 1 FROM settings WHERE key='payments_migrated'").fetchone():
            c.execute("INSERT INTO payments(booking_id, document_id, betrag) SELECT b.id, b.invoice_id, b.betrag "
                      "FROM bookings b WHERE b.invoice_id IS NOT NULL AND NOT EXISTS "
                      "(SELECT 1 FROM payments p WHERE p.booking_id=b.id)")
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('payments_migrated','1')")
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
        # ab 1.0.5 zeigt Quittly jede Mail zuerst im E-Mail-Fenster (abschaltbar in den Einstellungen)
        if not c.execute("SELECT 1 FROM settings WHERE key='mail_fenster_105'").fetchone():
            c.execute("UPDATE settings SET value='1' WHERE key IN ('mail_bearbeiten_rechnung','mail_bearbeiten_angebot','mail_bearbeiten_mahnung')")
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('mail_fenster_105','1')")
        # ab 1.0.8 steht der Auftrag im Betreff, auch bei schon angepassten Vorlagen (danach frei änderbar)
        if not c.execute("SELECT 1 FROM settings WHERE key='mail_auftrag_108'").fetchone():
            for k in ("rechnung", "angebot", "mahnung"):
                b = c.execute("SELECT value FROM settings WHERE key=?", (f"mail_betreff_{k}",)).fetchone()[0] or ""
                if b and "{auftrag}" not in b:
                    b = b.replace("{nummer}", "{nummer} – {auftrag}", 1) if "{nummer}" in b else b + " – {auftrag}"
                    c.execute("UPDATE settings SET value=? WHERE key=?", (b, f"mail_betreff_{k}"))
            # Korrigierte Rechnungen haben früher den Auftrag verloren: vom stornierten Original zurückholen
            for _ in range(5):                       # auch Korrektur einer Korrektur
                c.execute("UPDATE documents SET job_id=(SELECT o.job_id FROM documents o WHERE o.id=documents.korrektur_von) "
                          "WHERE job_id IS NULL AND korrektur_von IS NOT NULL")
            c.execute("INSERT INTO settings(key,value) VALUES('mail_auftrag_108','1')")
        c.execute("INSERT OR IGNORE INTO years(year) VALUES(?)", (date.today().year,))
        c.commit()
        self._seed_templates()
        self._seed_rules()
        self._migrate_branding()
        self._private_restore()

    def _private_restore(self):
        """Nur mit privater Wiederherstellungsdatei (nicht im Repository): leere eigene Felder (Bankdaten, Icon …) einmalig wieder befüllen."""
        f = Path(__file__).parent / "assets" / "private" / "wiederherstellen.json"
        if not f.exists():
            return
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            return
        own = self.own_contact()
        if (own["name"] or "").strip() not in ("", data.get("nur_fuer", "")):
            return              # fremde Installation → nichts anfassen
        cur = {k: own[k] or "" for k in own.keys()}
        for k, v in data.get("kontakt", {}).items():
            if k in cur and not cur[k].strip():
                cur[k] = v
        self.save_contact(cur, own["id"])
        priv = f.parent
        for key, src, name in (("logo_pfad", data.get("logo"), "logo.png"),):
            if src and (priv / src).exists() and not self.resolve(self.setting(key)):
                shutil.copy2(priv / src, self.data_dir / name)
                self.set_setting(key, name)
        if data.get("firmenname") and not self.setting("firmenname"):
            self.set_setting("firmenname", data["firmenname"])
        try:
            f.rename(f.with_suffix(".erledigt"))      # nur einmal ausführen
        except OSError:
            pass

    def _seed_rules(self):
        if self.one("SELECT 1 FROM rules LIMIT 1") or self.one("SELECT 1 FROM settings WHERE key='regeln_angelegt'"):
            return
        defaults = [("ADOBE", "A", "Abos"), ("ANTHROPIC", "A", "Abos"), ("OPENAI", "A", "Abos"),
                    ("Sozialversicherungsanstalt", "A", "Sozialversicherung"), ("SVS", "A", "Sozialversicherung"),
                    ("Wirtschaftskammer", "A", "Übrige"), ("sevDesk", "A", "Lizenzen"),
                    ("FA Österreich", "A", "Privat"), ("Finanzamt", "A", "Privat")]
        for muster, art, kat in defaults:
            k = self.one("SELECT id FROM categories WHERE art=? AND name LIKE ? ORDER BY sort LIMIT 1", (art, kat + "%"))
            if k:
                self.run("INSERT INTO rules(muster, art, kategorie_id) VALUES(?,?,?)", (muster, art, k["id"]))
        self.set_setting("regeln_angelegt", "1")
        self.apply_rules()          # bestehende, noch nicht zugeordnete Buchungen gleich mitnehmen

    def _migrate_branding(self):
        if self.setting("app_name") == "Belegwerk":          # Zwischenname aus Version 0.4
            self.set_setting("app_name", "Quittly")
        """Ältere Installationen: Logo/Icon aus dem Programm in den eigenen Datenordner übernehmen."""
        if self.setting("branding_migriert") == "1":
            return
        own = self.own_contact()
        priv = Path(__file__).parent / "assets" / "private"
        if own and own["name"] and priv.exists():
            for src, key in (("logo.png", "logo_pfad"),):
                if (priv / src).exists() and not self.setting(key):
                    name = src
                    shutil.copy2(priv / src, self.data_dir / name)
                    self.set_setting(key, name)
            if not self.setting("firmenname"):
                self.set_setting("firmenname", own["firma"] or own["name"])
        self.set_setting("branding_migriert", "1")

    # -- Basis
    def resolve(self, p):
        """Dateipfad aus den Einstellungen auflösen – relativ zum Datenordner oder (nach Umzug) per Dateiname."""
        if not p:
            return None
        P = Path(p)
        if not P.is_absolute():
            P = self.data_dir / P
        if P.exists():
            return P
        alt = self.data_dir / Path(p).name
        return alt if alt.exists() else None

    def q(self, sql, args=()):
        return self.con.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.con.execute(sql, args).fetchone()

    def run(self, sql, args=()):
        cur = self.con.execute(sql, args)
        self.con.commit()
        return cur.lastrowid

    # -- Einstellungen
    def setting(self, key, default=""):
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return r["value"] if r else default

    def set_setting(self, key, value):
        self.run("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))

    # -- Jahre
    def years(self):
        ys = {r["year"] for r in self.q("SELECT year FROM years")}
        ys |= {int(r["y"]) for r in self.q("SELECT DISTINCT substr(datum,1,4) y FROM bookings") if r["y"]}
        ys |= {int(r["y"]) for r in self.q("SELECT DISTINCT substr(datum,1,4) y FROM documents WHERE datum IS NOT NULL") if r["y"]}
        return sorted(ys, reverse=True)

    def add_year(self, y):
        self.run("INSERT OR IGNORE INTO years(year) VALUES(?)", (int(y),))

    # -- Kontakte
    def contacts(self, typ=None):
        if typ:
            return self.q("SELECT * FROM contacts WHERE typ=? ORDER BY firma, name", (typ,))
        return self.q("SELECT * FROM contacts ORDER BY typ='Eigene' DESC, firma, name")

    def own_contact(self):
        return self.one("SELECT * FROM contacts WHERE typ='Eigene'")

    def save_contact(self, data, cid=None):
        cols = ["typ", "firma", "name", "strasse", "plz", "ort", "land", "email", "telefon",
                "uid", "iban", "bic", "bank", "gisa", "notiz", "kundennummer", "steuernummer", "rechtsform",
                "kontaktart", "anrede"]
        if data.get("typ") == "Kunde" and not data.get("kundennummer"):
            data = dict(data, kundennummer=self.next_customer_number())
        if cid and any(c not in data for c in ("rechtsform", "kontaktart", "anrede")):
            old = self.one("SELECT * FROM contacts WHERE id=?", (cid,))
            if old:
                data = dict({c: old[c] or "" for c in ("rechtsform", "kontaktart", "anrede")}, **data)
        vals = [data.get(c, "") or "" for c in cols]
        for opt in ("zahlungsziel", "privat"):              # Zahlen/None – nur wenn mitgegeben
            if opt in data:
                cols.append(opt)
                vals.append(data[opt] or None if opt == "zahlungsziel" else int(data[opt] or 0))
        if cid:
            self.run(f"UPDATE contacts SET {', '.join(c + '=?' for c in cols)} WHERE id=?", vals + [cid])
            return cid
        return self.run(f"INSERT INTO contacts({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})", vals)

    def plz_ort(self, plz):
        """Ort zu einer PLZ aus den eigenen Kontakten/Aufträgen (häufigster Treffer)."""
        plz = (plz or "").strip()
        if len(plz) < 4:
            return None
        r = self.one("SELECT ort, COUNT(*) n FROM contacts WHERE plz=? AND ort<>'' GROUP BY ort ORDER BY n DESC "
                     "LIMIT 1", (plz,))
        if r:
            return r["ort"]
        return PLZ_AT.get(plz)

    def similar_contacts(self, name, firma="", email="", exclude=None):
        """Mögliche Duplikate (gleicher Name/Firma oder gleiche E-Mail)."""
        out = []
        for c in self.contacts():
            if c["id"] == exclude or c["typ"] == "Eigene":
                continue
            if email and (c["email"] or "").strip().lower() == email.strip().lower():
                out.append(c)
            elif name and (c["name"] or "").strip().lower() == name.strip().lower() and len(name) > 2:
                out.append(c)
            elif firma and (c["firma"] or "").strip().lower() == firma.strip().lower() and len(firma) > 2:
                out.append(c)
        return out

    @staticmethod
    def contact_label(r):
        if r is None:
            return ""
        if r["firma"] and r["name"]:
            return f"{r['firma']} ({r['name']})"
        return r["firma"] or r["name"] or "(ohne Namen)"

    @staticmethod
    def firm_name(r):
        """Firmenname inkl. Rechtsform (z. B. „Muster GmbH“), wenn sie nicht schon im Namen steht."""
        if r is None:
            return ""
        firma = (r["firma"] or "").strip()
        try:
            rf = (r["rechtsform"] or "").strip()
        except (IndexError, KeyError):
            rf = ""
        if firma and rf and rf not in ("Einzelunternehmen", "Sonstige") and rf.lower() not in firma.lower():
            return f"{firma} {rf}"
        return firma

    @staticmethod
    def address_block(r):
        if r is None:
            return ""
        lines = [Database.firm_name(r), r["name"], r["strasse"], f"{r['plz']} {r['ort']}".strip()]
        if r["land"] and r["land"] != "Österreich":
            lines.append(r["land"])
        return "\n".join(l for l in lines if l and l.strip())

    @staticmethod
    def rechnungsadresse(c):
        """Adresse, wie sie auf Rechnungen und Angebote kommt."""
        block = Database.address_block(c)
        return block + "\nÖsterreich" if c is not None and c["land"] == "Österreich" else block

    def kundendaten(self, d):
        """Aktuelle Adresse und Kundennummer für eine Kopie von d. Hat der Kunde keine Adresse, bleibt, was auf d steht."""
        c = self.one("SELECT * FROM contacts WHERE id=?", (d["contact_id"],)) if d["contact_id"] else None
        if c is None or not ((c["strasse"] or "").strip() or (c["ort"] or "").strip()):
            return dict(empfaenger=d["empfaenger"], kundennummer=d["kundennummer"])
        return dict(empfaenger=self.rechnungsadresse(c), kundennummer=(c["kundennummer"] or "").strip() or d["kundennummer"])

    # -- Kategorien
    def categories(self, art):
        return self.q("SELECT * FROM categories WHERE art=? ORDER BY sort, id", (art,))

    def unassigned_category(self, art):
        r = self.one("SELECT id FROM categories WHERE art=? AND name='Nicht zugeordnet'", (art,))
        if r:
            return r["id"]
        return self.run("INSERT INTO categories(art,name,kz,sort) VALUES(?,?,?,999)", (art, "Nicht zugeordnet", ""))

    # -- Buchungen
    def bookings(self, art=None, year=None, zahlungsart=None, search=""):
        sql = ("SELECT b.*, c.name AS kat_name, c.kz AS kat_kz, "
               "(SELECT COUNT(*) FROM attachments a WHERE a.booking_id=b.id) AS n_belege "
               "FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id WHERE 1=1")
        args = []
        if art:
            sql += " AND b.art=?"
            args.append(art)
        if year:
            sql += " AND COALESCE(b.steuerjahr, CAST(substr(b.datum,1,4) AS INTEGER))=?"
            args.append(int(year))
        sql += self._priv("b.")
        if zahlungsart:
            sql += " AND b.zahlungsart=?"
            args.append(zahlungsart)
        if search:
            sql += " AND (b.beschreibung LIKE ? OR b.notiz LIKE ?)"
            args += [f"%{search}%"] * 2
        sql += " ORDER BY b.datum DESC, b.id DESC"
        return self.q(sql, args)

    def save_booking(self, d, bid=None):
        cols = ["art", "datum", "betrag", "beschreibung", "kategorie_id", "contact_id",
                "zahlungsart", "privatanteil", "notiz", "invoice_id", "bank_ref"]
        for opt in ("steuerjahr", "leistungsdatum", "privat", "gutschrift_zu", "gutschrift_kat", "fixkosten"):   # nur wenn mitgegeben
            if opt in d:
                cols.append(opt)
        d = dict(d)
        za = d.get("zahlungsart") or "Bank"
        if za not in ("Bank", "Bar"):                             # eigene Zahlungsart, z. B. PayPal
            d["zahlungsart"], d["zahlungsart_name"] = self.zahlungsart_konto(za), za
        d["zahlungsart_name"] = d.get("zahlungsart_name") or ""
        cols.append("zahlungsart_name")
        if d.get("contact_id") and self.MARK_NO_CONTACT in (d.get("notiz") or ""):   # neu zugeordnet → Hinweis weg
            d = dict(d)
            d["notiz"] = "\n".join(ln for ln in (d["notiz"] or "").split("\n")
                                   if self.MARK_NO_CONTACT not in ln).strip()
        vals = [d.get(c) for c in cols]
        if bid:
            self.run(f"UPDATE bookings SET {', '.join(c + '=?' for c in cols)} WHERE id=?", vals + [bid])
        else:
            bid = self.run(f"INSERT INTO bookings({', '.join(cols)}, created) VALUES({', '.join('?' * len(cols))}, ?)",
                           vals + [datetime.now().isoformat(timespec="seconds")])
        self.sync_equipment(bid)
        al = self.q("SELECT id, document_id FROM payments WHERE booking_id=?", (bid,))
        if len(al) == 1:                    # eine Rechnung: zugeordneter Betrag = Buchungsbetrag
            self.run("UPDATE payments SET betrag=? WHERE id=?", (d.get("betrag") or 0, al[0]["id"]))
            self.refresh_payment_status(al[0]["document_id"])
        return bid

    def set_category(self, bid, kat_id):
        self.run("UPDATE bookings SET kategorie_id=? WHERE id=?", (kat_id, bid))
        self.sync_equipment(bid)

    # -- Zahlungen ↔ Rechnungen (eine Zahlung kann mehrere Rechnungen bezahlen, auch teilweise)
    def allocations(self, bid):
        return self.q("SELECT p.*, d.nummer, d.typ FROM payments p LEFT JOIN documents d ON d.id=p.document_id "
                      "WHERE p.booking_id=? ORDER BY p.id", (bid,))

    def doc_payments(self, did):
        return self.q("SELECT p.*, b.datum, b.beschreibung, b.betrag AS buchung_betrag FROM payments p "
                      "JOIN bookings b ON b.id=p.booking_id WHERE p.document_id=? ORDER BY b.datum", (did,))

    def payment_days(self, cid):
        """Zahlungsziel des Kunden in Tagen (None = Standard aus der Vorlage)."""
        if not cid:
            return None
        r = self.one("SELECT zahlungsziel FROM contacts WHERE id=?", (cid,))
        return r["zahlungsziel"] if r and r["zahlungsziel"] else None

    def doc_paid(self, did):
        return self.one("SELECT COALESCE(SUM(betrag),0) s FROM payments WHERE document_id=?", (did,))["s"] or 0.0

    def doc_open_amount(self, did):
        """Noch offener Betrag einer Rechnung (Gesamt − zugeordnete Zahlungen − erlassener Rest)."""
        return round(abs(self.document_total(did)) - self.doc_paid(did) - self.doc_erlassen(did), 2)

    def doc_erlassen(self, did):
        return (self.one("SELECT erlassen e FROM documents WHERE id=?", (did,)) or {"e": 0})["e"] or 0.0

    def rest_erlassen(self, did, an=True):
        """Kunde hat etwas weniger bezahlt (Skonto, Rundung) und der Rest wird nicht mehr verlangt. Einnahme bleibt nur, was wirklich kam."""
        self.run("UPDATE documents SET erlassen=0 WHERE id=?", (did,))
        if an:
            self.run("UPDATE documents SET erlassen=? WHERE id=?", (max(self.doc_open_amount(did), 0.0), did))
        self.refresh_payment_status(did)

    def refresh_payment_status(self, did):
        d = self.one("SELECT * FROM documents WHERE id=?", (did,))
        if not d or d["typ"] != "Rechnung" or d["status"] in ("Storniert", "Entwurf"):
            return
        total, paid = abs(self.document_total(did)), self.doc_paid(did)
        paid += self.doc_erlassen(did) if paid > 0.005 else 0.0
        if total > 0.005 and paid >= total - 0.01:
            last = self.one("SELECT MAX(b.datum) m FROM payments p JOIN bookings b ON b.id=p.booking_id "
                            "WHERE p.document_id=?", (did,))["m"]
            self.run("UPDATE documents SET status='Bezahlt', bezahlt_am=? WHERE id=?", (last or heute_iso(), did))
        elif d["status"] == "Bezahlt" and not d["bezahlt_ohne_buchung"]:
            self.run("UPDATE documents SET status='Offen', bezahlt_am=NULL WHERE id=?", (did,))

    def set_allocations(self, bid, allocs):
        """Buchung bid auf Rechnungen verteilen: allocs = [(document_id, betrag), …]. Leere Liste = keine Rechnung."""
        allocs = [(int(d), round(float(a), 2)) for d, a in allocs if a and abs(a) > 0.004]
        before = {r["document_id"] for r in self.q("SELECT document_id FROM payments WHERE booking_id=?", (bid,))}
        self.run("UPDATE bookings SET invoice_id=? WHERE id=?", (allocs[0][0] if allocs else None, bid))
        self.run("DELETE FROM payments WHERE booking_id=?", (bid,))
        for did, a in allocs:
            self.run("UPDATE documents SET bezahlt_ohne_buchung=0 WHERE id=?", (did,))
            self.run("INSERT INTO payments(booking_id, document_id, betrag) VALUES(?,?,?)", (bid, did, a))
        b = self.one("SELECT * FROM bookings WHERE id=?", (bid,))
        for did in before | {d for d, _ in allocs}:
            self.refresh_payment_status(did)
            doc = self.one("SELECT job_id FROM documents WHERE id=?", (did,))
            if doc and doc["job_id"] and b and not b["job_id"]:
                self.run("UPDATE bookings SET job_id=? WHERE id=?", (doc["job_id"], bid))

    # -- Kontakte löschen / zusammenführen
    CONTACT_TABLES = (("bookings", "Buchung(en)"), ("documents", "Rechnung(en)/Angebot(e)"),
                      ("jobs", "Auftrag/Aufträge"), ("trips", "Fahrt(en)"))
    MARK_NO_CONTACT = "Kontakt fehlt"

    def contact_usage(self, cid):
        return {t: self.one(f"SELECT COUNT(*) n FROM {t} WHERE contact_id=?", (cid,))["n"]
                for t, _ in self.CONTACT_TABLES}

    def merge_contact(self, old, new, fill_fields=True):
        """Alles von Kontakt old auf new übertragen (Duplikat zusammenführen) und old löschen."""
        o = self.one("SELECT * FROM contacts WHERE id=?", (old,))
        n = self.one("SELECT * FROM contacts WHERE id=?", (new,))
        if not o or not n or old == new:
            return
        for t, _ in self.CONTACT_TABLES:
            self.run(f"UPDATE {t} SET contact_id=? WHERE contact_id=?", (new, old))
        if fill_fields:                     # leere Felder des Ziels mit Angaben des Duplikats füllen
            cols = [r[1] for r in self.con.execute("PRAGMA table_info(contacts)")
                    if r[1] not in ("id", "typ", "kundennummer")]
            upd = {c: o[c] for c in cols if (o[c] not in (None, "")) and (n[c] in (None, ""))}
            if upd:
                self.run(f"UPDATE contacts SET {', '.join(c + '=?' for c in upd)} WHERE id=?",
                         list(upd.values()) + [new])
        self.run("DELETE FROM contacts WHERE id=?", (old,))

    def detach_contact(self, cid):
        """Kontakt löschen, Verknüpfungen leeren. Buchungen bekommen einen Hinweis, damit man sie neu zuordnet."""
        c = self.one("SELECT * FROM contacts WHERE id=?", (cid,))
        label = self.contact_label(c) if c else ""
        for b in self.q("SELECT id, notiz FROM bookings WHERE contact_id=?", (cid,)):
            note = (b["notiz"] or "").strip()
            mark = f"{self.MARK_NO_CONTACT} (war: {label}) – bitte neu zuordnen"
            self.run("UPDATE bookings SET contact_id=NULL, notiz=? WHERE id=?",
                     ((note + "\n" if note else "") + mark, b["id"]))
        for t in ("documents", "jobs", "trips"):
            self.run(f"UPDATE {t} SET contact_id=NULL WHERE contact_id=?", (cid,))
        self.run("DELETE FROM contacts WHERE id=?", (cid,))

    def bookings_missing_contact(self):
        return self.one("SELECT COUNT(*) n FROM bookings WHERE contact_id IS NULL AND notiz LIKE ?",
                        (f"%{self.MARK_NO_CONTACT}%",))["n"]

    def move_doc_payments(self, alt, neu):
        """Rechnung wird durch eine korrigierte ersetzt: alle Zahlungen – auch bar – gehören ab jetzt zur neuen."""
        self.run("UPDATE payments SET document_id=? WHERE document_id=?", (neu, alt))
        self.run("UPDATE bookings SET invoice_id=? WHERE invoice_id=?", (neu, alt))
        self.run("UPDATE documents SET erlassen=0 WHERE id=?", (alt,))
        if self.one("SELECT 1 FROM documents WHERE id=? AND bezahlt_ohne_buchung=1", (alt,)):
            self.run("UPDATE documents SET bezahlt_ohne_buchung=1 WHERE id=?", (neu,))
            self.run("UPDATE documents SET bezahlt_ohne_buchung=0 WHERE id=?", (alt,))

    def release_doc_payments(self, did):
        """Rechnung ist nicht (mehr) bezahlt: Bankumsätze bleiben (nur Zuordnung lösen), Bar-/Automatik-Einnahmen
        nur für diese Rechnung werden gelöscht. Teilt sich eine Zahlung mehrere Rechnungen, bleibt der Rest."""
        self.run("UPDATE documents SET bezahlt_ohne_buchung=0, erlassen=0 WHERE id=?", (did,))
        bids = {r["booking_id"] for r in self.q("SELECT booking_id FROM payments WHERE document_id=?", (did,))}
        bids |= {r["id"] for r in self.q("SELECT id FROM bookings WHERE invoice_id=?", (did,))}
        for bid in bids:
            b = self.one("SELECT * FROM bookings WHERE id=?", (bid,))
            if not b:
                continue
            rest = [(r["document_id"], r["betrag"]) for r in self.allocations(bid) if r["document_id"] != did]
            if b["bank_ref"] or rest:
                self.set_allocations(bid, rest)
            else:
                self.delete_booking(bid)

    def open_invoices(self):
        """Fertige Rechnungen mit offenem Restbetrag."""
        out = []
        for d in self.q("SELECT * FROM documents WHERE typ='Rechnung' AND nummer<>'' "
                        "AND status NOT IN ('Storniert','Entwurf') ORDER BY datum DESC"):
            if self.doc_open_amount(d["id"]) > 0.005:
                out.append(d)
        return out

    def delete_booking(self, bid):
        self.run("UPDATE equipment SET verkauf_buchung=NULL WHERE verkauf_buchung=?", (bid,))
        self.run("UPDATE bookings SET gutschrift_zu=NULL, gutschrift_kat=COALESCE(gutschrift_kat, "
                 "(SELECT kategorie_id FROM bookings WHERE id=?)) WHERE gutschrift_zu=?", (bid, bid))
        docs = [r["document_id"] for r in self.q("SELECT document_id FROM payments WHERE booking_id=?", (bid,))]
        self.run("DELETE FROM equipment WHERE booking_id=?", (bid,))
        self.run("DELETE FROM attachments WHERE booking_id=?", (bid,))
        self.run("DELETE FROM bookings WHERE id=?", (bid,))
        for did in docs:
            self.refresh_payment_status(did)

    def attachments(self, bid):
        return self.q("SELECT * FROM attachments WHERE booking_id=? ORDER BY id", (bid,))

    def add_attachment_file(self, bid, src_path):
        """Kopiert eine Datei in Belege/<Jahr>/ und verknüpft sie mit der Buchung."""
        import shutil
        b = self.one("SELECT * FROM bookings WHERE id=?", (bid,))
        year = (b["datum"] or heute_iso())[:4]
        src = Path(src_path)
        target_dir = self.data_dir / "Belege" / year
        target_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in src.stem)[:60]
        name = f"{b['datum']}_{'E' if b['art'] == 'E' else 'A'}{bid:04d}_{safe}{src.suffix.lower()}"
        target = target_dir / name
        i = 2
        while target.exists():
            target = target_dir / f"{Path(name).stem}_{i}{src.suffix.lower()}"
            i += 1
        shutil.copy2(src, target)
        rel = target.relative_to(self.data_dir).as_posix()
        self.run("INSERT INTO attachments(booking_id,pfad,original_name) VALUES(?,?,?)", (bid, rel, src.name))
        return target

    def link_attachment(self, bid, rel_path, name):
        self.run("INSERT INTO attachments(booking_id,pfad,original_name) VALUES(?,?,?)", (bid, rel_path, name))

    def remove_attachment(self, aid):
        # Datei bleibt aus Sicherheitsgründen auf der Platte, nur die Verknüpfung wird entfernt
        self.run("DELETE FROM attachments WHERE id=?", (aid,))

    # -- Auswertungen
    @staticmethod
    def steuerlich(r):
        """Betrag nach Abzug des Privatanteils (nur Ausgaben)."""
        if r["art"] == "A":
            return r["betrag"] * (1 - (r["privatanteil"] or 0) / 100.0)
        return r["betrag"]

    # -- Equipment / AfA
    GWG_GRENZE = 1000.0

    def equipment(self):
        return self.q("SELECT e.*, (SELECT COUNT(*) FROM attachments a WHERE a.booking_id=e.booking_id) n_belege "
                      "FROM equipment e ORDER BY COALESCE(kaufdatum,'') DESC, id DESC")

    def is_equipment_category(self, kat_id):
        r = self.one("SELECT name FROM categories WHERE id=?", (kat_id,)) if kat_id else None
        return bool(r and r["name"].lower().startswith(("equipment", "arbeitsmittel")))

    def sync_equipment(self, bid):
        """Hält den Equipment-Eintrag passend zur Kategorie der Buchung."""
        b = self.one("SELECT * FROM bookings WHERE id=?", (bid,))
        e = self.one("SELECT * FROM equipment WHERE booking_id=?", (bid,))
        if b and b["art"] == "A" and self.is_equipment_category(b["kategorie_id"]):
            name = (b["notiz"] or "").split("\n")[0].strip() or b["beschreibung"] or "Equipment"
            if e:
                self.run("UPDATE equipment SET preis=?, kaufdatum=? WHERE id=?", (self.steuerlich(b), b["datum"], e["id"]))
            else:
                self.run("INSERT INTO equipment(booking_id,name,kaufdatum,preis,nutzungsdauer) VALUES(?,?,?,?,5)",
                         (bid, name[:120], b["datum"], self.steuerlich(b)))
        elif e:
            self.run("DELETE FROM equipment WHERE id=?", (e["id"],))

    def gutschriften(self, bid):
        """Gutschriften des Händlers zu einer Ausgabe (Rückgabe, Preisnachlass): [(Steuerjahr, voller Betrag, absetzbarer Teil)]."""
        if not bid:
            return []
        k = self.one("SELECT betrag, privatanteil FROM bookings WHERE id=?", (bid,))
        teil = 1 - ((k["privatanteil"] or 0) / 100 if k else 0)
        return [(self.tax_year(g), g["betrag"], g["betrag"] * teil) for g in
                self.q("SELECT * FROM bookings WHERE art='E' AND gutschrift_zu=? ORDER BY datum", (bid,))]

    def _kauf(self, e):
        """(voller Preis, absetzbarer Preis) nach Gutschriften aus dem Kaufjahr – die senken den Anschaffungspreis."""
        ab = e["preis"] or 0
        voll = ab
        if e["booking_id"]:
            b = self.one("SELECT * FROM bookings WHERE id=?", (e["booking_id"],))
            if b:
                voll = max(voll, b["betrag"] or 0)
                kj = self.tax_year(b)
                for y, v, t in self.gutschriften(b["id"]):
                    if y <= kj:
                        voll, ab = voll - v, ab - t
        return max(round(voll, 2), 0.0), max(round(ab, 2), 0.0)

    def eq_preis(self, e):
        """Anschaffungspreis nach Rückgabe oder Preisnachlass."""
        return self._kauf(e)[1]

    def is_gwg(self, e):
        """Geringwertig? Es zählt der volle Preis, auch wenn wegen Privatnutzung nur ein Teil abgesetzt wird."""
        return self._kauf(e)[0] <= self.GWG_GRENZE

    def afa_teile(self, e):
        """{Jahr: [Abschreibung, Restbuchwert beim Verkauf]} – Halbjahresregel: Kauf im 2. bzw. Verkauf im 1. Halbjahr zählt
        nur halb. Eine Gutschrift in einem späteren Jahr senkt den Restwert ab diesem Jahr."""
        preis = self.eq_preis(e)
        if not e["kaufdatum"]:
            return {}
        jahr, monat = int(e["kaufdatum"][:4]), int(e["kaufdatum"][5:7])
        if self.is_gwg(e):
            return {jahr: [preis, 0.0]}
        spaeter = {}
        for y, _v, t in self.gutschriften(e["booking_id"]):
            if y > jahr:
                spaeter[y] = spaeter.get(y, 0.0) + t
        nd = max(int(e["nutzungsdauer"] or 5), 1)
        weg = e["ausgeschieden_am"] or ""
        wj = int(weg[:4]) if weg else None
        plan, rest, y = {}, preis, jahr
        halbe = nd * 2                                    # offene Halbjahresraten
        while rest > 0.005 or any(k >= y for k in spaeter):
            if wj is not None and y > wj:
                break
            zurueck = spaeter.pop(y, 0.0)
            minus = max(zurueck - rest, 0.0)              # mehr zurückbekommen, als noch übrig war
            rest = max(rest - zurueck, 0.0)
            n = 1 if y == jahr and monat >= 7 else 2
            if wj == y and int(weg[5:7]) <= 6:
                n = min(n, 1)
            afa = rest * min(n, halbe) / halbe if halbe > 0 else rest
            halbe -= n
            if halbe <= 0:
                afa = rest
            rest -= afa
            plan[y] = [round(afa - minus, 2), 0.0]
            y += 1
        if wj is not None and rest > 0.005:
            plan.setdefault(wj, [0.0, 0.0])
            plan[wj][1 if self.eq_verkauft(e) else 0] += round(rest, 2)
        return plan

    @staticmethod
    def eq_verkauft(e):
        """Verkauft (Restbuchwert → KZ 9210) oder kaputt/verloren (→ Abschreibung, KZ 9130)?"""
        return bool((e["verkaufspreis"] or 0) > 0 or e["verkauf_buchung"])

    def afa_plan(self, e):
        """{Jahr: Betrag} – Abschreibung samt Restwert beim Ausscheiden."""
        return {y: round(a + b, 2) for y, (a, b) in self.afa_teile(e).items()}

    def restwert(self, e, year=None):
        year = year or date.today().year
        teile = self.afa_teile(e)
        spaeter = sum(t for y, _v, t in self.gutschriften(e["booking_id"])
                      if e["kaufdatum"] and int(e["kaufdatum"][:4]) < y <= year) if not self.is_gwg(e) else 0
        return max(round(self.eq_preis(e) - spaeter - sum(sum(v) for y, v in teile.items() if y <= year), 2), 0.0)

    BUCHWERT_KEY = ("A", "Buchwert verkaufter Geräte", "9210")

    def _storno_ziel(self, r):
        """Gutschrift/Rückzahlung: welche Kategorie wird gemindert? (Art, Name, Kennzahl) und Betrag."""
        art = "E" if r["art"] == "A" else "A"
        v = self.steuerlich(r)
        if r["art"] == "E":
            z = self.one("SELECT b.*, c.name kn, c.kz kk FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id "
                         "WHERE b.id=?", (r["gutschrift_zu"],)) if r["gutschrift_zu"] else None
            if z:
                return (art, z["kn"] or "Ohne Kategorie", z["kk"] or ""), v * (1 - (z["privatanteil"] or 0) / 100)
            k = self.one("SELECT name, kz FROM categories WHERE id=?", (r["gutschrift_kat"],)) if r["gutschrift_kat"] else None
            if k:
                return (art, k["name"], k["kz"] or ""), v
        return (art, r["kat_name"], r["kat_kz"] or ""), v

    # -- Kilometergeld (amtlich höchstens 30.000 km pro Kalenderjahr)
    KM_MAX = 30000

    def km_geld(self, trips):
        """{Fahrt-ID: absetzbarer Betrag}. Ab 30.000 km im Jahr zählt nichts mehr dazu."""
        jahr, out = {}, {}
        for t in sorted(trips, key=lambda t: (t["datum"], t["id"])):
            if t["privat"]:
                out[t["id"]] = 0.0 if not self.include_private else self.trip_amount(t)
                continue
            y, km = t["datum"][:4], self.trip_km(t)
            frei = max(self.KM_MAX - jahr.get(y, 0.0), 0.0)
            jahr[y] = jahr.get(y, 0.0) + km
            out[t["id"]] = self.trip_amount(t) if km <= frei else round(frei * (t["satz"] or 0), 2)
        return out

    def _ym(self, r, basis):
        """(Jahr, Monatsindex) einer Buchung je nach Sicht: Steuer (Zahlung/Steuerjahr) oder Leistungsdatum."""
        if basis == "leistung" and r["leistungsdatum"]:
            d = r["leistungsdatum"]
            return int(d[:4]), int(d[5:7]) - 1
        y = self.tax_year(r)
        dy = int(r["datum"][:4])
        if y == dy:
            return y, int(r["datum"][5:7]) - 1
        return y, (11 if y < dy else 0)

    def summary(self, year=None, cutoff=None, basis="steuer"):
        """cutoff = „MM-TT“: nur Buchungen/Fahrten bis zu diesem Tag im Jahr (für den Vorjahresvergleich).
        basis = "steuer" (Zahlungsdatum bzw. abweichendes Steuerjahr) oder "leistung" (Leistungsdatum, nur Ansicht)."""
        rows = self.bookings(year=None)
        if cutoff:
            rows = [r for r in rows if r["datum"][5:10] <= cutoff]
        afa_items = {e["booking_id"]: e for e in self.equipment() if e["booking_id"] and not self.is_gwg(e)}
        afa_kat = self.one("SELECT name, kz FROM categories WHERE art='A' AND name LIKE 'Abschreibung%' LIMIT 1")
        afa_key = ("A", afa_kat["name"] if afa_kat else "Abschreibung (AfA)", afa_kat["kz"] if afa_kat else "9130")
        ein = aus = 0.0
        months = [[0.0, 0.0] for _ in range(12)]
        per_year, per_cat = {}, {}

        def add(y, m, art, key, v):
            nonlocal ein, aus
            idx = 0 if art == "E" else 1
            per_year.setdefault(y, [0.0, 0.0])[idx] += v
            if year and y != year:
                return
            if art == "E":
                ein += v
            else:
                aus += v
            months[m][idx] += v
            per_cat[key] = per_cat.get(key, 0.0) + v

        for r in rows:
            if r["id"] in afa_items:
                continue        # Anschaffung > 1.000 € wirkt nur über die AfA
            if (r["kat_name"] or "").startswith("Privat"):
                continue        # zählt nicht zum Gewinn
            if (r["kat_name"] or "").startswith("Storno"):
                # Rückzahlung an Kunden mindert die Einnahmen, Gutschrift vom Lieferanten mindert die Ausgaben
                if r["gutschrift_zu"] in afa_items:
                    continue        # steckt schon in der Abschreibung des Geräts
                key, v = self._storno_ziel(r)
                add(*self._ym(r, basis), key[0], key, -v)
                continue
            add(*self._ym(r, basis), r["art"],
                (r["art"], r["kat_name"] or "Ohne Kategorie", r["kat_kz"] or ""), self.steuerlich(r))
        for e in afa_items.values():
            for y, (v, buchwert) in self.afa_teile(e).items():
                add(y, 11, "A", afa_key, v)
                if buchwert:
                    add(y, 11, "A", self.BUCHWERT_KEY, buchwert)
        km_kat = self.one("SELECT name, kz FROM categories WHERE art='A' AND name LIKE 'Reise%' LIMIT 1")
        km_key = ("A", km_kat["name"] if km_kat else "Reise- & Fahrtkosten (Kilometergeld)", km_kat["kz"] if km_kat else "9160")
        fahrten = self.trips()
        geld = self.km_geld(fahrten)
        for t in fahrten:
            if cutoff and t["datum"][5:10] > cutoff:
                continue
            add(int(t["datum"][:4]), int(t["datum"][5:7]) - 1, "A", km_key, geld[t["id"]])
        offen = 0.0
        for d in self.q("SELECT id FROM documents WHERE typ='Rechnung' AND status IN ('Offen','Überfällig')"):
            rest = max(self.doc_open_amount(d["id"]), 0.0)          # Teilzahlungen sind schon abgezogen
            offen += rest if self.document_total(d["id"]) >= 0 else -rest
        n = len([r for r in rows if not year or self.tax_year(r) == int(year)])
        offen_kat = len([r for r in rows if (not year or self.tax_year(r) == int(year))
                         and (r["kat_name"] or "Nicht zugeordnet") == "Nicht zugeordnet"])
        return {"einnahmen": ein, "ausgaben": aus, "gewinn": ein - aus, "months": months,
                "per_year": per_year, "per_cat": per_cat, "offen": offen, "anzahl": n, "unzugeordnet": offen_kat}

    # -- wiederkehrende Buchungen / Rechnungen
    INTERVALLE = {"monatlich": 1, "vierteljährlich": 3, "halbjährlich": 6, "jährlich": 12}

    def recurring(self):
        return self.q("SELECT * FROM recurring ORDER BY aktiv DESC, naechstes, id")

    def save_recurring(self, d, rid=None):
        cols = ["art", "bezeichnung", "intervall", "naechstes", "aktiv", "daten"]
        vals = [d.get(c) for c in cols]
        if rid:
            self.run(f"UPDATE recurring SET {', '.join(c + '=?' for c in cols)} WHERE id=?", vals + [rid])
            return rid
        return self.run(f"INSERT INTO recurring({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})", vals)

    @staticmethod
    def add_months(iso, n, tag=None):
        """n Monate weiter. tag = gewünschter Tag im Monat (31 → 28.2., 31.3., 30.4. …)."""
        from calendar import monthrange
        y, m, d = map(int, iso.split("-"))
        d = max(d, int(tag or 0))
        m += n
        y += (m - 1) // 12
        m = (m - 1) % 12 + 1
        return f"{y:04d}-{m:02d}-{min(d, monthrange(y, m)[1]):02d}"

    def process_recurring(self, today=None):
        """Fällige Einträge anlegen: Buchungen direkt, Rechnungen als Entwurf. Gibt Texte zurück."""
        today = today or heute_iso()
        done = []
        for r in self.q("SELECT * FROM recurring WHERE aktiv=1 AND naechstes IS NOT NULL AND naechstes<=?", (today,)):
            try:
                data = json.loads(r["daten"] or "{}")
            except ValueError:
                data = {}
            nxt, guard = r["naechstes"], 0
            tag = int(data.get("tag") or nxt[8:10])
            if not data.get("tag"):
                data["tag"] = tag
                self.run("UPDATE recurring SET daten=? WHERE id=?", (json.dumps(data, ensure_ascii=False), r["id"]))
            while nxt <= today and guard < 24:
                guard += 1
                if r["art"] == "rechnung":
                    src = self.one("SELECT * FROM documents WHERE id=?", (data.get("vorlage_doc"),))
                    if src:
                        nd = {k: src[k] for k in ("typ", "contact_id", "empfaenger", "betreff", "einleitung",
                                                  "schluss", "anrede", "kundennummer", "vorlage_id")}
                        nd.update(self.kundendaten(src), typ="Rechnung", datum=nxt, lieferdatum=nxt,
                                  faellig=self.default_due("Rechnung", nxt, src["contact_id"], src["vorlage_id"]))
                        items = [dict(beschreibung=i["beschreibung"], details=i["details"], menge=i["menge"],
                                      einheit=i["einheit"], preis=i["preis"], rabatt=i["rabatt"]) for i in self.document_items(src["id"])]
                        self.save_document(nd, items)
                        done.append(f"Rechnungsentwurf „{r['bezeichnung']}“ ({iso_to_de(nxt)})")
                else:
                    ref = f"wiederkehrend:{r['id']}:{nxt}"
                    if not self.one("SELECT 1 FROM bookings WHERE bank_ref=?", (ref,)):
                        self.save_booking(dict(art=data.get("art", "A"), datum=nxt, betrag=float(data.get("betrag") or 0),
                                               beschreibung=data.get("beschreibung") or r["bezeichnung"],
                                               kategorie_id=data.get("kategorie_id"), contact_id=data.get("contact_id"),
                                               zahlungsart=data.get("zahlungsart") or "Bar", privatanteil=0,
                                               notiz="wiederkehrend", invoice_id=None, bank_ref=ref))
                        done.append(f"Buchung „{r['bezeichnung']}“ ({iso_to_de(nxt)})")
                nxt = self.add_months(nxt, self.INTERVALLE.get(r["intervall"], 1), tag)
            self.run("UPDATE recurring SET naechstes=? WHERE id=?", (nxt, r["id"]))
        return done

    def period_summary(self, von, bis):
        """Einnahmen-Ausgaben-Rechnung für einen frei gewählten Zeitraum (von/bis als ISO-Datum, inklusive).
        Abschreibungen werden anteilig nach Tagen des jeweiligen Jahres eingerechnet."""
        from datetime import date as _d
        d0, d1 = _d.fromisoformat(von), _d.fromisoformat(bis)
        rows = [r for r in self.bookings() if von <= self.tax_date(r) <= bis]
        afa_items = {e["booking_id"]: e for e in self.equipment() if e["booking_id"] and not self.is_gwg(e)}
        afa_kat = self.one("SELECT name, kz FROM categories WHERE art='A' AND name LIKE 'Abschreibung%' LIMIT 1")
        afa_key = ("A", afa_kat["name"] if afa_kat else "Abschreibung (AfA)", afa_kat["kz"] if afa_kat else "9130")
        per_cat, ein, aus = {}, 0.0, 0.0

        def add(art, key, v):
            nonlocal ein, aus
            if art == "E":
                ein += v
            else:
                aus += v
            per_cat[key] = per_cat.get(key, 0.0) + v
        for r in rows:
            if r["id"] in afa_items or (r["kat_name"] or "").startswith("Privat"):
                continue
            if (r["kat_name"] or "").startswith("Storno"):
                if r["gutschrift_zu"] in afa_items:
                    continue
                key, v = self._storno_ziel(r)
                add(key[0], key, -v)
                continue
            add(r["art"], (r["art"], r["kat_name"] or "Ohne Kategorie", r["kat_kz"] or ""), self.steuerlich(r))
        for e in afa_items.values():
            for y, (v, buchwert) in self.afa_teile(e).items():
                ys, ye = _d(y, 1, 1), _d(y, 12, 31)
                lo, hi = max(ys, d0), min(ye, d1)
                if lo <= hi:
                    add("A", afa_key, v * ((hi - lo).days + 1) / ((ye - ys).days + 1))
                if buchwert and von <= e["ausgeschieden_am"] <= bis:
                    add("A", self.BUCHWERT_KEY, buchwert)
        km_kat = self.one("SELECT name, kz FROM categories WHERE art='A' AND name LIKE 'Reise%' LIMIT 1")
        km_key = ("A", km_kat["name"] if km_kat else "Reise- & Fahrtkosten (Kilometergeld)", km_kat["kz"] if km_kat else "9160")
        fahrten = self.trips()
        geld = self.km_geld(fahrten)
        for t in fahrten:
            if von <= t["datum"] <= bis:
                add("A", km_key, geld[t["id"]])
        return {"einnahmen": ein, "ausgaben": aus, "gewinn": ein - aus, "per_cat": per_cat, "rows": rows,
                "von": von, "bis": bis}

    def e1a(self, von, bis):
        """Summen je E1a-Kennzahl. Kategorien ohne Kennzahl landen bei 9090 (Einnahmen) bzw. 9230 (Ausgaben)."""
        s = self.period_summary(von, bis)
        kz = {}
        ohne = []
        for (art, name, k), v in s["per_cat"].items():
            if not v or k == "–":
                continue
            code = k or ("9090" if art == "E" else "9230")
            if name in ("Nicht zugeordnet", "Ohne Kategorie"):
                ohne.append((art, v))
            kz[code] = kz.get(code, 0.0) + v
        return {"kz": kz, "summary": s, "unzugeordnet": ohne}

    # -- Aufträge
    def jobs(self, year=None, status=None, search=""):
        sql = "SELECT j.* FROM jobs j LEFT JOIN contacts c ON c.id=j.contact_id WHERE 1=1" + self._priv("j.")
        args = []
        if year:
            sql += " AND substr(COALESCE(j.datum, j.erstellt),1,4)=?"
            args.append(str(year))
        if status:
            sql += " AND j.status=?"
            args.append(status)
        if search:
            sql += " AND (j.titel LIKE ? OR j.ort LIKE ? OR j.notiz LIKE ? OR c.name LIKE ? OR c.firma LIKE ?)"
            args += [f"%{search}%"] * 5
        sql += " ORDER BY COALESCE(j.datum,'9999') DESC, j.id DESC"
        return self.q(sql, args)

    def job_statuses(self):
        try:
            st = json.loads(self.setting("auftrag_status") or "[]")
        except ValueError:
            st = []
        return [dict(x) for x in (st or DEFAULT_JOB_STATUS)]

    def save_job_statuses(self, statuses, renames=None):
        """renames = {alter Name: neuer Name} – bestehende Aufträge werden mit umbenannt."""
        self._umbenennen("jobs", "status", renames)
        self.set_setting("auftrag_status", json.dumps(statuses, ensure_ascii=False))

    def job_status_info(self, name):
        for s in self.job_statuses():
            if s["name"] == name:
                return s
        return {"name": name or "", "farbe": "#f3f4f6", "phase": "offen"}

    def job_open(self, j):
        """Aktiv = noch nicht abgeschlossen."""
        return self.job_status_info(j["status"]).get("phase") != "fertig"

    def job_late(self, j, today=None):
        today = today or date.today().isoformat()
        return bool(j["liefertermin"] and j["liefertermin"] < today
                    and self.job_status_info(j["status"]).get("phase", "offen") == "offen")

    def job(self, jid):
        return self.one("SELECT * FROM jobs WHERE id=?", (jid,))

    JOB_COLS = ["titel", "contact_id", "art", "datum", "zeit", "ort", "ansprechpartner", "telefon", "status",
                "liefertermin", "anzahlung", "bilder", "galerie", "notiz", "packliste", "extra", "privat"]

    def job_extra(self, j):
        """Zusatzfelder eines Auftrags (Zeiten, Ablauf, Wünsche, Location, Verleih) als dict."""
        out = json.loads(json.dumps(JOB_EXTRA_DEFAULT))
        try:
            out.update(json.loads((j["extra"] if j else "") or "{}"))
        except (ValueError, TypeError, IndexError, KeyError):
            pass
        return out

    # ------------------------------------------------ anpassbare Listen
    def branche(self):
        b = self.setting("branche", "Fotograf")
        return b if b in BRANCHEN_LISTEN else "Fotograf"

    def branche_felder(self):
        """Felder im Auftrag: die der eigenen Branche plus zusätzlich eingeblendete anderer Branchen."""
        own = self.branche()
        extra = [x for x in (self.setting("branche_extra") or "").split("|") if x in BRANCHEN_FELDER and x != own]
        out, seen = [], set()
        for br in [own] + extra:
            for f in BRANCHEN_FELDER.get(br, []):
                if f[0] not in seen:
                    seen.add(f[0])
                    out.append(f)
        return out

    def liste(self, key):
        raw = self.setting(f"liste_{key}", "")
        try:
            val = json.loads(raw) if raw else None
        except ValueError:
            val = None
        if val is None:
            val = LISTEN_STANDARD[key] if key in LISTEN_STANDARD else BRANCHEN_LISTEN[self.branche()][key]
        return val

    LISTEN_FELDER = {"auftragsart": [("jobs", "art")], "einheiten": [("document_items", "einheit"), ("products", "einheit")],
                     "equipmentgruppen": [("equipment", "gruppe")], "anreden": [("contacts", "anrede")],
                     "rechtsformen": [("contacts", "rechtsform")]}

    def _umbenennen(self, table, col, renames):
        """Alle Umbenennungen in einem Schritt – so funktioniert auch Tauschen (A→B und B→A)."""
        r = [(o, n) for o, n in (renames or {}).items() if o and n and o != n]
        if r:
            self.run(f"UPDATE {table} SET {col}=CASE {col} " + "WHEN ? THEN ? " * len(r) + f"ELSE {col} END WHERE {col} IN "
                     f"({','.join('?' * len(r))})", [x for p in r for x in p] + [o for o, _ in r])

    # ------------------------------------------------ Zahlungsarten
    # bookings.zahlungsart ist immer „Bank“ oder „Bar“ (= wo das Geld zählt); eigene Arten stehen in zahlungsart_name.
    def zahlungsarten(self):
        try:
            own = json.loads(self.setting("liste_zahlungsarten", "") or "[]")
        except ValueError:
            own = []
        return [{"name": "Bank", "konto": "Bank"}, {"name": "Bar", "konto": "Bar"}] + \
               [{"name": x["name"], "konto": "Bar" if x.get("konto") == "Bar" else "Bank"} for x in own if x.get("name")]

    def save_zahlungsarten(self, rows, renames=None):
        own = [{"name": x["name"], "konto": x["konto"]} for x in rows if x["name"] not in ("Bank", "Bar")]
        self.set_setting("liste_zahlungsarten", json.dumps(own, ensure_ascii=False))
        self._umbenennen("bookings", "zahlungsart_name", renames)
        for r in self.q("SELECT id, daten FROM recurring"):
            try:
                d = json.loads(r["daten"] or "{}")
            except ValueError:
                continue
            if (renames or {}).get(d.get("zahlungsart")):
                d["zahlungsart"] = renames[d["zahlungsart"]]
                self.run("UPDATE recurring SET daten=? WHERE id=?", (json.dumps(d, ensure_ascii=False), r["id"]))
        for x in own:                     # „zählt zu“ gilt auch für bestehende Buchungen
            self.run("UPDATE bookings SET zahlungsart=? WHERE zahlungsart_name=? AND zahlungsart<>?",
                     (x["konto"], x["name"], x["konto"]))

    def zahlungsart_konto(self, name):
        """Zählt diese Zahlungsart zum Konto („Bank“) oder zur Kassa („Bar“)?"""
        for x in self.zahlungsarten():
            if x["name"] == name:
                return x["konto"]
        r = self.one("SELECT zahlungsart FROM bookings WHERE zahlungsart_name=?", (name,))   # Art wurde entfernt
        return r["zahlungsart"] if r else "Bank"

    @staticmethod
    def zahlungsart_text(b):
        return b["zahlungsart_name"] or ("Bar" if b["zahlungsart"] == "Bar" else "Bank")

    def save_liste(self, key, values, renames=None):
        renames = {o: n for o, n in (renames or {}).items() if o and n and o != n}
        if key == "equipmentgruppen" and renames:          # Unterordner („Kamera/Objektive“) ziehen mit
            pfade = set(values) | {e["gruppe"] for e in self.q("SELECT DISTINCT gruppe FROM equipment") if e["gruppe"]}
            for p in sorted(pfade):
                alt = next((o for o in renames if p.startswith(o + "/")), None)
                if alt and p not in renames:
                    renames[p] = renames[alt] + p[len(alt):]
            values = list(dict.fromkeys(renames.get(v, v) if v not in renames.values() else v for v in values))
        self.set_setting(f"liste_{key}", json.dumps(values, ensure_ascii=False))
        for table, col in self.LISTEN_FELDER.get(key, []):
            self._umbenennen(table, col, renames)

    def apply_branche(self, branche, replace=False):
        """Listen auf die Vorschläge einer Branche setzen (replace) oder fehlende Einträge ergänzen."""
        self.set_setting("branche", branche)
        pre = BRANCHEN_LISTEN.get(branche, BRANCHEN_LISTEN["Sonstiges"])
        for key in ("auftragsart", "einheiten", "equipmentgruppen"):
            cur = [] if replace else self.liste(key)
            self.save_liste(key, cur + [x for x in pre[key] if x not in cur and not (
                key == "equipmentgruppen" and any(gleicher_ordner(x, y) for y in cur))])
        cur = {} if replace else dict(self.liste("packvorlagen"))
        for k, v in pre["packvorlagen"].items():
            cur.setdefault(k, v)
        self.save_liste("packvorlagen", cur)

    def save_job(self, d, jid=None):
        vals = [d.get(c) for c in self.JOB_COLS]
        if jid:
            self.run(f"UPDATE jobs SET {', '.join(c + '=?' for c in self.JOB_COLS)} WHERE id=?", vals + [jid])
            return jid
        return self.run(f"INSERT INTO jobs({', '.join(self.JOB_COLS)}, erstellt) "
                        f"VALUES({', '.join('?' * len(self.JOB_COLS))}, ?)",
                        vals + [datetime.now().isoformat(timespec="seconds")])

    def delete_job(self, jid):
        """Löscht nur den Auftrag – Rechnungen, Buchungen, Fahrten und Foto-Ordner bleiben unverändert."""
        for t in ("documents", "bookings", "trips"):
            self.run(f"UPDATE {t} SET job_id=NULL WHERE job_id=?", (jid,))
        self.run("DELETE FROM folders WHERE job_id=?", (jid,))
        self.run("DELETE FROM jobs WHERE id=?", (jid,))

    def set_job(self, table, rid, jid):
        assert table in ("documents", "bookings", "trips")
        self.run(f"UPDATE {table} SET job_id=? WHERE id=?", (jid, rid))
        if table == "documents":     # Zahlungseingänge der Rechnung gehören automatisch dazu
            self.run("UPDATE bookings SET job_id=? WHERE invoice_id=? OR id IN "
                     "(SELECT booking_id FROM payments WHERE document_id=?)", (jid, rid, rid))

    def job_documents(self, jid):
        return self.q("SELECT * FROM documents WHERE job_id=? ORDER BY typ, datum", (jid,))

    def job_bookings(self, jid):
        return self.q("SELECT b.*, c.name AS kat_name, "
                      "(SELECT COUNT(*) FROM attachments a WHERE a.booking_id=b.id) AS n_belege "
                      "FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id "
                      "WHERE (b.job_id=? OR b.invoice_id IN (SELECT id FROM documents WHERE job_id=?) "
                      "OR b.id IN (SELECT p.booking_id FROM payments p JOIN documents d ON d.id=p.document_id "
                      "WHERE d.job_id=?))" + self._priv("b.") + " ORDER BY b.datum", (jid, jid, jid))

    def job_trips(self, jid):
        return self.q("SELECT * FROM trips WHERE job_id=? ORDER BY datum", (jid,))

    # -- Positionen aus dem Auftrag (Fahrten, Mietmaterial, Verlängerung)
    def trip_item(self, t):
        km = self.trip_km(t)
        satz = float(self.setting("km_satz_kunde", "0.50") or 0.5)
        strecke = f"{t['start']} – {t['ziel']}".strip(" –") or "Fahrt"
        return dict(beschreibung=f"Fahrtkosten {strecke}, {iso_to_de(t['datum'])}",
                    details="hin & retour" if t["hin_zurueck"] else "", menge=round(km, 1), einheit="km", preis=satz,
                    _trip=t["id"])

    def job_billed_texts(self, jid, exclude_doc=None):
        """Positionstexte, die schon auf einer (nicht stornierten) Rechnung dieses Auftrags stehen –
        damit nichts doppelt verrechnet wird (z. B. Verlängerung oder Miete extra und nochmal in der Schlussrechnung)."""
        out = set()
        for d in self.job_documents(jid):
            if d["typ"] != "Rechnung" or d["status"] == "Storniert" or d["id"] == exclude_doc:
                continue
            for i in self.document_items(d["id"]):
                out.add((i["beschreibung"] or "").strip().lower())
        return out

    def job_prefill_items(self, jid, skip_billed=True):
        """Zusätzliche Rechnungspositionen aus dem Auftrag – nur wenn in den Einstellungen aktiviert.
        Schon verrechnete Fahrten, Mietgegenstände und Verlängerungen werden ausgelassen."""
        if self.setting("rechnung_vorbefuellen", "1") != "1":
            return []
        billed = self.job_billed_texts(jid) if skip_billed else set()
        out = self._job_prefill_raw(jid)
        return [i for i in out if i.get("_trip") or i["beschreibung"].strip().lower() not in billed]

    def _job_prefill_raw(self, jid):
        out = []
        for t in self.job_trips(jid):
            if not t["rechnung_id"]:
                out.append(self.trip_item(t))
        ex = self.job_extra(self.job(jid))
        auf = float(self.setting("miet_aufschlag", "0") or 0)
        for v in ex.get("verleih") or []:
            if v.get("gegenstand") and float(v.get("kosten") or 0) > 0:
                out.append(dict(beschreibung=f"Miete {v['gegenstand']}",
                                details=f"Verleih: {v['verleiher']}" if v.get("verleiher") else "", menge=1,
                                einheit="Pauschal", preis=round(float(v["kosten"]) * (1 + auf / 100), 2)))
        std, satz = float(ex.get("verl_std") or 0), float(ex.get("verl_satz") or 0)
        if std and satz:
            out.append(dict(beschreibung="Verlängerung", details=f"{eur(std, False).rstrip('0').rstrip(',')} Std. über "
                            "die vereinbarte Zeit hinaus", menge=std, einheit="Std", preis=satz))
        return out

    def job_summary(self, jid):
        ein = aus = 0.0
        for b in self.job_bookings(jid):
            if (b["kat_name"] or "").startswith("Privat"):
                continue
            if b["art"] == "E":
                ein += b["betrag"]
            else:
                aus += self.steuerlich(b)
        fahrt = sum(self.trip_km(t) * (t["satz"] or 0) for t in self.job_trips(jid))
        offen = angebot = entwurf = verrechnet = 0.0
        for d in self.job_documents(jid):
            tot = self.document_total(d["id"])
            st = self.effective_status(d)
            if d["typ"] == "Rechnung":
                if st == "Entwurf":
                    entwurf += tot
                elif st != "Storniert":
                    verrechnet += tot
                    if st in ("Offen", "Überfällig", "Gesendet"):
                        offen += max(self.doc_open_amount(d["id"]), 0.0)
            elif d["typ"] == "Angebot" and d["status"] not in ("Abgelehnt", "Storniert"):
                angebot = max(angebot, tot) if d["status"] != "Angenommen" else tot
        return {"einnahmen": ein, "ausgaben": aus, "fahrten": fahrt, "gewinn": ein - aus - fahrt,
                "offen": round(offen, 2), "angebot": angebot, "entwurf": round(entwurf, 2),
                "verrechnet": round(verrechnet, 2)}

    def leistungstag(self, jid, sonst=None):
        """Tag der Leistung für die Rechnung: das Auftragsdatum, sonst der übergebene Tag."""
        j = self.job(jid) if jid else None
        return (j["datum"] if j and j["datum"] else None) or sonst or date.today().isoformat()

    def status_suggestions(self, jid):
        """Vorschläge für Status-Änderungen (werden nie automatisch gesetzt – nur angeboten).
        Liefert [(Text, Art, Ziel-ID, neuer Status)]; Art = 'doc' oder 'job'."""
        out = []
        j = self.job(jid)
        if not j:
            return out
        docs = self.job_documents(jid)
        invoices = [d for d in docs if d["typ"] == "Rechnung" and d["status"] != "Storniert"]
        offers = [d for d in docs if d["typ"] == "Angebot"]
        for o in offers:
            if o["status"] in ("Gesendet", "Offen", "Entwurf") and o["nummer"] and \
                    (invoices or any(d["aus_angebot"] == o["id"] for d in docs if "aus_angebot" in d.keys())):
                out.append((f"Angebot {o['nummer']} wurde verrechnet – auf „Angenommen“ setzen?", "doc", o["id"],
                            "Angenommen"))
        names = {x["name"]: x for x in self.job_statuses()}
        phase = (names.get(j["status"]) or {}).get("phase", "offen") if names else "offen"
        # „Abgeschlossen“ nur vorschlagen, wenn wirklich alles erledigt ist: kein Entwurf mehr offen, nicht bloß die
        # Anzahlung bezahlt und der Termin nicht erst in der Zukunft
        fertig = bool(invoices) and all(self.effective_status(d) == "Bezahlt" for d in invoices) \
            and any((d["rechnungsart"] or "") != "anzahlung" for d in invoices) \
            and (not j["datum"] or j["datum"] <= date.today().isoformat())
        if fertig and phase != "fertig":
            target = next((n for n, x in names.items() if x["phase"] == "fertig"), None)
            if target:
                out.append((f"Alle Rechnungen sind bezahlt – Auftrag auf „{target}“ setzen?", "job", jid, target))
        elif any(o["status"] == "Angenommen" for o in offers) and j["status"] in ("Anfrage", "Angebot gesendet"):
            target = next((n for n in ("Gebucht", "Bestätigt", "Zugesagt", "Fix") if n in names), None)
            if target:
                out.append((f"Angebot angenommen – Auftrag auf „{target}“ setzen?", "job", jid, target))
        elif offers and j["status"] == "Anfrage" and any(o["nummer"] for o in offers) and "Angebot gesendet" in names:
            out.append(("Angebot ist erstellt – Auftrag auf „Angebot gesendet“ setzen?", "job", jid,
                        "Angebot gesendet"))
        return out

    def job_label(self, j):
        if not j:
            return ""
        c = self.one("SELECT * FROM contacts WHERE id=?", (j["contact_id"],)) if j["contact_id"] else None
        when = iso_to_de(j["datum"]) if j["datum"] else ""
        return " · ".join(x for x in (j["titel"] or "(ohne Titel)", self.contact_label(c) if c else "", when) if x)

    # -- Foto-Ordner
    def folders(self, job_id=None, document_id=None):
        if job_id:
            return self.q("SELECT * FROM folders WHERE job_id=? ORDER BY id", (job_id,))
        return self.q("SELECT * FROM folders WHERE document_id=? ORDER BY id", (document_id,))

    def add_folder(self, pfad, name="", job_id=None, document_id=None):
        return self.run("INSERT INTO folders(job_id,document_id,name,pfad) VALUES(?,?,?,?)",
                        (job_id, document_id, name, str(pfad)))

    def rename_folder(self, fid, name):
        self.run("UPDATE folders SET name=? WHERE id=?", (name, fid))

    def delete_folder(self, fid):
        self.run("DELETE FROM folders WHERE id=?", (fid,))

    def document_folders(self, did):
        """Ordner direkt an der Rechnung + Ordner des verknüpften Auftrags."""
        d = self.one("SELECT job_id FROM documents WHERE id=?", (did,))
        out = list(self.folders(document_id=did))
        if d and d["job_id"]:
            out += list(self.folders(job_id=d["job_id"]))
        return out

    @staticmethod
    def folder_stats(pfad, limit=50000):
        """(vorhanden, Anzahl Fotos/Videos, Größe in Bytes)."""
        p = Path(pfad)
        if not p.exists():
            return False, 0, 0
        n = size = seen = 0
        for root, _dirs, files in os.walk(p):
            for f in files:
                seen += 1
                if seen > limit:
                    return True, n, size
                if os.path.splitext(f)[1].lower() in BILD_ENDUNGEN:
                    n += 1
                    try:
                        size += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass
        return True, n, size

    def find_contact(self, name="", firma="", plz="", strasse=""):
        """Sucht einen passenden Kontakt (auch bei leicht anderer Schreibweise). Gibt Row oder None."""
        import difflib

        def norm(x):
            x = (x or "").lower()
            for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
                x = x.replace(a, b)
            return "".join(ch for ch in x if ch.isalnum())
        want = [norm(v) for v in (firma, name) if v and v.strip()]
        if not want:
            return None
        best, score = None, 0.0
        for c in self.q("SELECT * FROM contacts WHERE typ<>'Eigene'"):
            have = [norm(v) for v in (c["firma"], c["name"]) if v and v.strip()]
            if not have:
                continue
            sc = max(difflib.SequenceMatcher(None, w, h).ratio() for w in want for h in have)
            full_w, full_h = norm((firma or "") + (name or "")), norm((c["firma"] or "") + (c["name"] or ""))
            sc = max(sc, difflib.SequenceMatcher(None, full_w, full_h).ratio())
            if plz and c["plz"] and plz.strip() == c["plz"].strip():
                sc += 0.08
            if sc > score:
                best, score = c, sc
        return best if score >= 0.86 else None

    # -- Kundenakte
    def contact_bookings(self, cid, art=None):
        """Buchungen eines Kontakts – direkt oder über eine verknüpfte Rechnung (ohne Privat-Kategorien)."""
        return self.q("SELECT b.*, c.name AS kat_name FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id "
                      "LEFT JOIN documents d ON d.id=b.invoice_id "
                      "WHERE COALESCE(NULLIF(b.contact_id,0), d.contact_id)=? AND COALESCE(c.name,'') NOT LIKE 'Privat%'"
                      + (" AND b.art=?" if art else "") + self._priv("b.") + " ORDER BY b.datum DESC, b.id DESC",
                      (cid, art) if art else (cid,))

    def contact_overview(self, cid, year):
        """Zahlen für die Kundenakte. Storno-Buchungen mindern die Gegenseite."""
        r = {"ein": 0.0, "aus": 0.0, "ein_jahr": 0.0, "aus_jahr": 0.0, "offen": 0.0}
        for b in self.contact_bookings(cid):
            storno = (b["kat_name"] or "").startswith("Storno")
            key = ("aus" if b["art"] == "E" else "ein") if storno else ("ein" if b["art"] == "E" else "aus")
            v = -b["betrag"] if storno else b["betrag"]
            r[key] += v
            if self.tax_year(b) == int(year):
                r[key + "_jahr"] += v
        docs = self.q("SELECT * FROM documents WHERE contact_id=? ORDER BY COALESCE(datum,'9999') DESC, id DESC", (cid,))
        for d in docs:
            if d["typ"] == "Rechnung" and self.effective_status(d) in ("Offen", "Überfällig") \
                    and self.document_total(d["id"]) > 0:
                r["offen"] += max(self.doc_open_amount(d["id"]), 0.0)
        r["docs"] = docs
        r["jobs"] = [j for j in self.jobs() if j["contact_id"] == cid]
        return r

    def top_customers(self, year=None, n=5):
        """Einnahmen pro Kunde (Bankeingänge; Kunde aus der Buchung oder der verknüpften Rechnung)."""
        sql = ("SELECT COALESCE(NULLIF(b.contact_id,0), d.contact_id) cid, SUM(b.betrag) summe, COUNT(*) anzahl "
               "FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id "
               "LEFT JOIN documents d ON d.id=b.invoice_id "
               "WHERE b.art='E' AND COALESCE(c.name,'') NOT LIKE 'Privat%' AND COALESCE(c.name,'') NOT LIKE 'Storno%'"
               + self._priv("b."))
        args = []
        if year:
            sql += " AND substr(b.datum,1,4)=?"
            args.append(str(year))
        sql += " GROUP BY cid ORDER BY summe DESC"
        out = []
        for r in self.q(sql, args):
            c = self.one("SELECT * FROM contacts WHERE id=?", (r["cid"],)) if r["cid"] else None
            out.append((self.contact_label(c) if c else "Ohne Kunde", r["summe"] or 0.0, r["anzahl"]))
        return out[:n]

    def warranties_ending(self, days=30):
        """Geräte, deren Garantie in den nächsten Tagen endet."""
        h = date.today()
        return self.q("SELECT * FROM equipment WHERE garantie_bis IS NOT NULL AND garantie_bis BETWEEN ? AND ? "
                      "AND COALESCE(ausgeschieden_am,'')='' ORDER BY garantie_bis",
                      (h.isoformat(), (h + timedelta(days=days)).isoformat()))

    def todo_counts(self, year=None):
        """Offene Punkte für die Übersicht."""
        y = str(year) if year else None
        rows = self.bookings(year=year)
        ohne_beleg = len([r for r in rows if r["art"] == "A" and not r["n_belege"]
                          and not (r["kat_name"] or "").startswith(("Privat", "Storno"))])
        unzug = len([r for r in rows if (r["kat_name"] or "Nicht zugeordnet") == "Nicht zugeordnet"])
        docs = self.q("SELECT status, faellig FROM documents WHERE typ='Rechnung'" +
                      (" AND substr(datum,1,4)=?" if y else ""), (y,) if y else ())
        today = date.today().isoformat()
        ueber = len([d for d in docs if d["status"] == "Überfällig"
                     or (d["status"] == "Offen" and d["faellig"] and d["faellig"] < today)])
        entwurf = len([d for d in docs if d["status"] == "Entwurf"])
        return {"ohne_beleg": ohne_beleg, "unzugeordnet": unzug, "ueberfaellig": ueber, "entwurf": entwurf}

    # -- Fahrtenbuch
    def trips(self, year=None):
        p = self._priv()
        if year:
            return self.q(f"SELECT * FROM trips WHERE substr(datum,1,4)=?{p} ORDER BY datum DESC, id DESC",
                          (str(year),))
        return self.q(f"SELECT * FROM trips WHERE 1=1{p} ORDER BY datum DESC, id DESC")

    @staticmethod
    def trip_km(t):
        return (t["km"] or 0) * (2 if t["hin_zurueck"] else 1)

    def trip_amount(self, t):
        return round(self.trip_km(t) * (t["satz"] or 0), 2)

    # -- Regeln
    def rules(self):
        return self.q("SELECT r.*, c.name kat_name, c.art kat_art FROM rules r LEFT JOIN categories c "
                      "ON c.id=r.kategorie_id ORDER BY r.muster")

    def rule_for(self, art, text):
        t = (text or "").lower()
        for r in self.rules():
            if r["kat_art"] == art and r["muster"].strip() and r["muster"].lower() in t:
                return r["kategorie_id"]
        return None

    def apply_rules(self, only_unassigned=True):
        n = 0
        for b in self.bookings():
            if only_unassigned and (b["kat_name"] or "Nicht zugeordnet") != "Nicht zugeordnet":
                continue
            if b["invoice_id"]:
                continue
            k = self.rule_for(b["art"], f"{b['beschreibung']} {b['notiz']}")
            if k and k != b["kategorie_id"]:
                self.set_category(b["id"], k)
                n += 1
        return n

    # -- Vorlagen
    TEMPLATE_KEYS = ["anrede", "einleitung", "schluss", "kleinunternehmer_text", "zahlungsbedingungen",
                     "zahlungshinweis", "gruss", "tage", "akzent", "logo_pfad", "logo_breite", "titel", "stil",
                     "qr_code", "ohne_faellig", "layout"]

    def templates(self, typ=None):
        if typ:
            return self.q("SELECT * FROM templates WHERE typ=? ORDER BY standard DESC, name", (typ,))
        return self.q("SELECT * FROM templates ORDER BY typ DESC, standard DESC, name")

    def template(self, tid=None, typ="Rechnung"):
        r = self.one("SELECT * FROM templates WHERE id=?", (tid,)) if tid else None
        if not r:
            r = self.one("SELECT * FROM templates WHERE typ=? ORDER BY standard DESC, id LIMIT 1", (typ,))
        data = json.loads(r["daten"]) if r else {}
        out = self.default_template(typ)
        out.update({k: v for k, v in data.items() if v is not None})
        out["id"] = r["id"] if r else None
        out["name"] = r["name"] if r else "Standard"
        return out

    def default_template(self, typ):
        re_ = typ == "Rechnung"
        g = self.setting
        return dict(anrede=g("anrede"), einleitung=g("rechnung_einleitung" if re_ else "angebot_einleitung"),
                    schluss="" if re_ else g("angebot_schluss"), kleinunternehmer_text=g("kleinunternehmer_text"),
                    zahlungsbedingungen=g("zahlungsbedingungen") if re_ else "",
                    zahlungshinweis=g("zahlungshinweis") if re_ else "", gruss=g("gruss"),
                    tage=int(g("zahlungsziel_tage" if re_ else "angebot_gueltig_tage", "7") or 7), ohne_faellig="0",
                    akzent="#E74011", logo_pfad=g("logo_pfad"), logo_breite=17.6,
                    titel="Rechnung" if re_ else "Angebot", stil="klassisch")

    def save_template(self, typ, name, data, tid=None, standard=None):
        js = json.dumps({k: data.get(k) for k in self.TEMPLATE_KEYS}, ensure_ascii=False)
        if tid:
            self.run("UPDATE templates SET name=?, daten=? WHERE id=?", (name, js, tid))
        else:
            tid = self.run("INSERT INTO templates(typ,name,daten,standard) VALUES(?,?,?,0)", (typ, name, js))
        if standard:
            self.run("UPDATE templates SET standard=(id=?) WHERE typ=?", (tid, typ))
        return tid

    DESIGN_VORLAGEN = [("Modern", "modern", None), ("Minimal", "minimal", "#111827"),
                       ("Elegant", "elegant", "#8B6F47"), ("Kräftig", "kraeftig", "#0F766E"),
                       ("Kompakt", "kompakt", "#1E3A8A")]

    def _seed_templates(self):
        for typ in ("Rechnung", "Angebot"):
            if not self.one("SELECT 1 FROM templates WHERE typ=?", (typ,)):
                self.save_template(typ, f"Standard {typ}", self.default_template(typ), standard=True)
        if self.setting("design_vorlagen_v1") != "1":
            for typ in ("Rechnung", "Angebot"):
                base = self.template(None, typ)          # Texte der Standard-Vorlage übernehmen
                for name, stil, farbe in self.DESIGN_VORLAGEN:
                    if self.one("SELECT 1 FROM templates WHERE typ=? AND name=?", (typ, name)):
                        continue
                    data = dict(base, stil=stil, akzent=farbe or base.get("akzent") or "#E74011")
                    self.save_template(typ, name, data)
            self.set_setting("design_vorlagen_v1", "1")
        if self.setting("summe_v1") != "1":                  # fertige Rechnungen behalten ihre Summe, auch wenn neu gerundet wird
            for d in self.q("SELECT document_id i, SUM(menge*preis) s FROM document_items WHERE document_id IN "
                            "(SELECT id FROM documents WHERE nummer<>'') GROUP BY document_id"):
                if abs(self.document_total(d["i"]) - d["s"]) > 0.004:
                    self.run("UPDATE documents SET summe_fix=? WHERE id=?", (round(d["s"], 2), d["i"]))
            self.set_setting("summe_v1", "1")
        if self.setting("calc_jobs_v1") != "1":             # vor 0.18: eine Kalkulation kannte nur einen Auftrag
            from . import kalkulation as K
            for r in self.q("SELECT id, job_id FROM calculations WHERE job_id IS NOT NULL"):
                if self.one("SELECT 1 FROM jobs WHERE id=?", (r["job_id"],)):
                    K.zuordnen(self, r["job_id"], r["id"])
            self.set_setting("calc_jobs_v1", "1")
        if self.setting("faellig_optional_v1") != "1":       # vor 0.17 hieß „leer“ nicht „sofort fällig“
            for d in self.q("SELECT id, typ, datum, contact_id, vorlage_id FROM documents WHERE status='Entwurf' "
                            "AND faellig IS NULL AND datum IS NOT NULL"):
                self.run("UPDATE documents SET faellig=? WHERE id=?",
                         (self.default_due(d["typ"], d["datum"], d["contact_id"], d["vorlage_id"]), d["id"]))
            self.set_setting("faellig_optional_v1", "1")

    # -- Rechnungen / Angebote
    def documents(self, typ=None):
        sql = "SELECT * FROM documents"
        args = []
        if typ:
            sql += " WHERE typ=?"
            args.append(typ)
        sql += " ORDER BY COALESCE(datum,'9999') DESC, id DESC"
        return self.q(sql, args)

    def document_items(self, did):
        return self.q("SELECT * FROM document_items WHERE document_id=? ORDER BY pos, id", (did,))

    def document_total(self, did):
        r = self.one("SELECT COALESCE((SELECT summe_fix FROM documents WHERE id=?), "
                     "(SELECT ROUND(SUM(zeile(menge,preis)),2) FROM document_items WHERE document_id=?), 0) s", (did, did))
        return r["s"]

    def save_document(self, d, items, did=None):
        cols = ["typ", "datum", "faellig", "contact_id", "empfaenger", "betreff", "einleitung", "schluss",
                "lieferdatum", "anrede", "kundennummer", "vorlage_id", "zahlungstext"]
        for opt in ("job_id", "rechnungsart"):       # nur setzen, wenn mitgegeben (sonst bleibt der Wert)
            if opt in d and (d.get(opt) is not None or did):
                cols.append(opt)
        vals = [d.get(c) for c in cols]
        if did:
            self.run(f"UPDATE documents SET {', '.join(c + '=?' for c in cols)}, summe_fix=NULL WHERE id=?", vals + [did])
        else:
            did = self.run(f"INSERT INTO documents({', '.join(cols)}, status) VALUES({', '.join('?' * len(cols))}, 'Entwurf')", vals)
        self.run("DELETE FROM document_items WHERE document_id=?", (did,))
        for i, it in enumerate(items):
            self.run("INSERT INTO document_items(document_id,pos,beschreibung,details,menge,einheit,preis,rabatt) "
                     "VALUES(?,?,?,?,?,?,?,?)",
                     (did, i + 1, it["beschreibung"], it.get("details", ""), it["menge"], it["einheit"], it["preis"],
                      it.get("rabatt")))
        return did

    def next_number(self, typ, year):
        """Nächste freie Nummer im eingestellten Format (Einstellungen → Buchhaltung & Texte)."""
        from .nummern import naechste
        return naechste(self, typ, int(year))

    def default_due(self, typ, datum, contact_id=None, vorlage_id=None):
        """Fälligkeit bzw. Gültigkeit laut Kunde/Vorlage; None = kein Datum („sofort fällig“)."""
        tpl = self.template(vorlage_id, typ)
        days = self.payment_days(contact_id) if typ == "Rechnung" and contact_id else None
        if typ == "Rechnung" and not days and self.no_due(tpl):
            return None
        days = days if days else self.template_days(tpl)
        return (date.fromisoformat((datum or heute_iso())[:10]) + timedelta(days=int(days))).isoformat()

    @staticmethod
    def no_due(tpl):
        return str(tpl.get("ohne_faellig") or "0") in ("1", "True", "true")

    @staticmethod
    def template_days(tpl):
        t = tpl.get("tage")
        return 7 if t is None or t == "" else int(t)

    def customer_number_taken(self, nr, cid=None):
        nr = (nr or "").strip()
        if not nr:
            return None
        return self.one("SELECT * FROM contacts WHERE kundennummer=? AND id<>? AND typ<>'Eigene'", (nr, cid or -1))

    def duplicate_customer_numbers(self):
        return [r["kundennummer"] for r in self.q(
            "SELECT kundennummer, count(*) n FROM contacts WHERE kundennummer<>'' AND typ<>'Eigene' "
            "GROUP BY kundennummer HAVING n>1")]

    def next_customer_number(self, typ="Kunde"):
        n = 70000 if typ == "Lieferant" else 1000
        for r in self.q("SELECT kundennummer FROM contacts WHERE kundennummer<>'' AND typ=?", (typ,)):
            try:
                n = max(n, int(r["kundennummer"]))
            except ValueError:
                pass
        return str(n + 1)

    def document_counts(self):
        out = {}
        for d in self.q("SELECT * FROM documents WHERE typ='Rechnung'"):
            st = self.effective_status(d)
            n, s = out.get(st, (0, 0.0))
            out[st] = (n + 1, s + self.document_total(d["id"]))
        return out

    # -- Produkte
    def products(self):
        return self.q("SELECT * FROM products ORDER BY sort, name")

    def save_product(self, d, pid=None):
        vals = [d["name"], d.get("details", ""), d.get("einheit", "Pauschal"), d.get("preis", 0), d.get("grund"), d.get("inkl")]
        if pid:
            self.run("UPDATE products SET name=?, details=?, einheit=?, preis=?, grund=?, inkl=? WHERE id=?", vals + [pid])
            return pid
        return self.run("INSERT INTO products(name,details,einheit,preis,grund,inkl) VALUES(?,?,?,?,?,?)", vals)

    def effective_status(self, d):
        if d["typ"] == "Rechnung" and d["status"] == "Offen" and d["faellig"] and d["faellig"] < heute_iso():
            return "Überfällig"
        return d["status"]
