"""Listen frei zusammenstellen: Welche Spalten eine Liste zeigt und in welcher Reihenfolge.

Jede große Liste hat ihre festen Spalten und dazu Zusatzspalten (alles, was Quittly zu einem Eintrag weiß). Zusatzspalten sind
anfangs ausgeblendet und werden erst berechnet, wenn sie sichtbar sind.
Neue Zusatzspalten in LISTEN immer HINTEN anhängen: Sortierung und Breite merken sich die Spaltennummer."""
import json
from datetime import date, datetime
from functools import cached_property

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QToolButton, QTreeWidget, QVBoxLayout)

from .core import eur, iso_to_de
from .icons import icon, search_icon


# ---------------------------------------------------------------- Werte: Text oder (Text, Sortierwert, rechtsbündig)
def _d(v):
    return (iso_to_de(v), v, False) if v else ""


def _g(v, null=False):
    return (eur(v), v, True) if v or (null and v is not None) else ""


def _n(v):
    return (str(v), v, True) if v else ""


def _ja(v):
    return "ja" if v else ""


def _t(v):
    return " ".join(str(v or "").split())


def _adr(c):
    return ", ".join(x for x in (_t(c["strasse"]), f"{c['plz'] or ''} {c['ort'] or ''}".strip()) if x) if c else ""


def _tage(iso, heute):
    return (date.fromisoformat(iso[:10]) - heute).days


class Werte:
    """Nachschlagewerte für alle Zeilen – jede Abfrage läuft höchstens einmal pro Aufbau der Liste."""

    def __init__(self, db):
        self.db, self.heute = db, date.today()

    def _nach(self, sql, feld="id"):
        return {r[feld]: r for r in self.db.q(sql)}

    def _gruppe(self, sql, feld):
        out = {}
        for r in self.db.q(sql):
            out.setdefault(r[feld], []).append(r)
        return out

    @cached_property
    def kontakte(self):
        return self._nach("SELECT * FROM contacts")

    @cached_property
    def auftraege(self):
        return self._nach("SELECT * FROM jobs")

    @cached_property
    def kategorien(self):
        return self._nach("SELECT * FROM categories")

    @cached_property
    def dokumente(self):
        return self._nach("SELECT * FROM documents")

    @cached_property
    def vorlagen(self):
        return self._nach("SELECT id, name FROM templates")

    @cached_property
    def kalk(self):
        return self._nach("SELECT id, name FROM calculations")

    @cached_property
    def kalk_auftrag(self):
        return self._nach("SELECT job_id, calc_id FROM calc_jobs", "job_id")

    @cached_property
    def summen(self):
        return {r["id"]: r["s"] for r in self.db.q(
            "SELECT d.id, COALESCE(d.summe_fix, (SELECT ROUND(SUM(zeile(menge,preis)),2) FROM document_items WHERE document_id=d.id), 0) s "
            "FROM documents d")}

    @cached_property
    def positionen(self):
        return self._gruppe("SELECT document_id, beschreibung, menge, preis FROM document_items ORDER BY pos, id", "document_id")

    @cached_property
    def mahnungen(self):
        return self._gruppe("SELECT * FROM reminders ORDER BY datum, id", "document_id")

    @cached_property
    def zahlungen(self):
        return self._gruppe("SELECT p.document_id, p.betrag, b.* FROM payments p JOIN bookings b ON b.id=p.booking_id ORDER BY b.datum",
                            "document_id")

    @cached_property
    def belege(self):
        return self._gruppe("SELECT booking_id, original_name FROM attachments ORDER BY id", "booking_id")

    @cached_property
    def buchungen(self):
        return self._nach("SELECT * FROM bookings")

    @cached_property
    def dok_kontakt(self):
        return self._gruppe("SELECT * FROM documents WHERE typ='Rechnung' AND status NOT IN ('Entwurf','Storniert') ORDER BY datum", "contact_id")

    @cached_property
    def auf_kontakt(self):
        return self._gruppe("SELECT * FROM jobs ORDER BY datum", "contact_id")

    @cached_property
    def dok_auftrag(self):
        return self._gruppe("SELECT * FROM documents ORDER BY datum, id", "job_id")

    @cached_property
    def zeiten(self):
        return {r["job_id"]: r["s"] for r in self.db.q("SELECT job_id, SUM(sekunden) s FROM time_entries GROUP BY job_id")}

    @cached_property
    def verkauft(self):
        """Produktname → [Anzahl, Umsatz] aus allen gültigen Rechnungen."""
        out = {}
        for d in self.dokumente.values():
            if d["typ"] == "Rechnung" and d["status"] not in ("Entwurf", "Storniert"):
                for p in self.positionen.get(d["id"], []):
                    x = out.setdefault(_t(p["beschreibung"]).lower(), [0, 0.0])
                    x[0] += 1
                    x[1] += round((p["menge"] or 0) * (p["preis"] or 0), 2)
        return out

    @cached_property
    def _summe_auftrag(self):
        return {}

    def auftrag_summe(self, jid):
        if jid not in self._summe_auftrag:
            self._summe_auftrag[jid] = self.db.job_summary(jid)
        return self._summe_auftrag[jid]

    def name(self, cid):
        return self.db.contact_label(self.kontakte[cid]) if cid in self.kontakte else ""

    def k(self, cid, feld):
        return _t(self.kontakte[cid][feld]) if cid in self.kontakte else ""

    def a(self, jid, feld):
        return self.auftraege[jid][feld] if jid in self.auftraege else None

    def nummer(self, did):
        return (self.dokumente[did]["nummer"] or "Entwurf") if did in self.dokumente else ""

    def offen(self, d):
        return max(self.db.doc_open_amount(d["id"]), 0.0) if d["typ"] == "Rechnung" and \
            self.db.effective_status(d) in ("Offen", "Überfällig") else 0


def _extra(j):
    try:
        x = json.loads(j["extra"] or "{}")
        return x if isinstance(x, dict) else {}
    except (ValueError, TypeError):
        return {}


def _verspaetet(d, w):
    if w.db.effective_status(d) != "Überfällig" or not d["faellig"]:
        return ""
    n = -_tage(d["faellig"], w.heute)
    return (f"{n} Tag{'e' if n != 1 else ''}", n, True) if n > 0 else ""


def _packliste(j):
    try:
        n = [x for x in json.loads(j["packliste"] or "[]")]
    except (ValueError, TypeError):
        return ""
    return _n(len(n))


def _bis(iso, w):
    if not iso:
        return ""
    n = _tage(iso, w.heute)
    return ("heute" if n == 0 else f"in {n} Tag{'en' if n != 1 else ''}" if n > 0 else f"vor {-n} Tag{'en' if n != -1 else ''}", n, True)


def _stunden(sek):
    return (f"{sek / 3600:.1f}".replace(".", ",") + " h", sek, True) if sek else ""


WT = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _wtag(iso):
    if not iso:
        return ""
    n = date.fromisoformat(iso[:10]).weekday()
    return WT[n], n, False


def _datei(p, feld):
    from pathlib import Path
    f = Path(p)
    try:
        st = f.stat()
    except OSError:
        return ""
    if feld == "ordner":
        return f.parent.name
    if feld == "pfad":
        return str(f)
    z = getattr(st, "st_birthtime", st.st_ctime)
    return datetime.fromtimestamp(z).strftime("%d.%m.%Y %H:%M"), z, False


# Liste → (Tabelle in der Datenbank, [(Schlüssel, Überschrift, Wert aus Datensatz und Nachschlagewerten)])
LISTEN = {
    "rechnungen": ("documents", [
        ("liefer", "Lieferdatum", lambda d, w: _d(d["lieferdatum"])),
        ("betreff", "Betreff", lambda d, w: _t(d["betreff"])),
        ("kdnr", "Kundennummer", lambda d, w: _t(d["kundennummer"]) or w.k(d["contact_id"], "kundennummer")),
        ("adresse", "Adresse", lambda d, w: ", ".join(x.strip() for x in (d["empfaenger"] or "").split("\n")[1:] if x.strip())),
        ("email", "E-Mail", lambda d, w: w.k(d["contact_id"], "email")),
        ("tel", "Telefon", lambda d, w: w.k(d["contact_id"], "telefon")),
        ("offen", "Noch offen", lambda d, w: _g(w.offen(d))),
        ("versp", "Überfällig seit", _verspaetet),
        ("bezmit", "Bezahlt mit", lambda d, w: ", ".join(dict.fromkeys(w.db.zahlungsart_text(b) for b in w.zahlungen.get(d["id"], [])))),
        ("erlassen", "Erlassen", lambda d, w: _g(d["erlassen"])),
        ("mahn", "Erinnerungen", lambda d, w: _n(len(w.mahnungen.get(d["id"], [])))),
        ("mahnd", "Letzte Erinnerung", lambda d, w: _d(w.mahnungen[d["id"]][-1]["datum"]) if d["id"] in w.mahnungen else ""),
        ("pos", "Positionen", lambda d, w: ", ".join(_t(p["beschreibung"]) for p in w.positionen.get(d["id"], []))),
        ("npos", "Anzahl Positionen", lambda d, w: _n(len(w.positionen.get(d["id"], [])))),
        ("termin", "Termin des Auftrags", lambda d, w: _d(w.a(d["job_id"], "datum"))),
        ("ort", "Ort des Auftrags", lambda d, w: _t(w.a(d["job_id"], "ort"))),
        ("art", "Rechnungsart", lambda d, w: {"anzahlung": "Anzahlung", "schluss": "Schlussrechnung"}.get(d["rechnungsart"] or "",
                                                                                                   _t(d["rechnungsart"]))),
        ("angebot", "Aus Angebot", lambda d, w: w.nummer(d["aus_angebot"])),
        ("korr", "Korrektur zu", lambda d, w: w.nummer(d["korrektur_von"])),
        ("vorlage", "Vorlage", lambda d, w: _t(w.vorlagen[d["vorlage_id"]]["name"]) if d["vorlage_id"] in w.vorlagen else ""),
        ("kalk", "Kalkulation", lambda d, w: _t(w.kalk[d["kalk_id"]]["name"]) if d["kalk_id"] in w.kalk else ""),
        ("anrede", "Anrede", lambda d, w: _t(d["anrede"])),
        ("einl", "Einleitung", lambda d, w: _t(d["einleitung"])),
        ("schluss", "Schlusstext", lambda d, w: _t(d["schluss"])),
        ("import", "Importiert", lambda d, w: _ja(d["importiert"])),
    ]),
    "buchungen": ("bookings", [
        ("leist", "Leistungsdatum", lambda b, w: _d(b["leistungsdatum"])),
        ("stjahr", "Steuerjahr", lambda b, w: _n(int(b["steuerjahr"] or b["datum"][:4]))),
        ("art", "Art", lambda b, w: "Einnahme" if b["art"] == "E" else "Ausgabe"),
        ("kz", "Kennzahl E1a", lambda b, w: _t(w.kategorien[b["kategorie_id"]]["kz"]) if b["kategorie_id"] in w.kategorien else ""),
        ("privant", "Privatanteil", lambda b, w: (f"{b['privatanteil']:g} %".replace(".", ","), b["privatanteil"], True) if b["privatanteil"] else ""),
        ("steuer", "Steuerlich", lambda b, w: _g(b["betrag"] if b["art"] == "E" else w.db.steuerlich(b))),
        ("belegn", "Belegnamen", lambda b, w: ", ".join(_t(a["original_name"]) for a in w.belege.get(b["id"], []))),
        ("fix", "Fixkosten", lambda b, w: _ja(b["fixkosten"])),
        ("privat", "Privat", lambda b, w: _ja(b["privat"])),
        ("email", "E-Mail des Kontakts", lambda b, w: w.k(b["contact_id"], "email")),
        ("adresse", "Adresse des Kontakts", lambda b, w: _adr(w.kontakte.get(b["contact_id"]))),
        ("termin", "Termin des Auftrags", lambda b, w: _d(w.a(b["job_id"], "datum"))),
        ("gut", "Gutschrift zu", lambda b, w: _t(w.buchungen[b["gutschrift_zu"]]["beschreibung"]) if b["gutschrift_zu"] in w.buchungen else ""),
        ("wtag", "Wochentag", lambda b, w: _wtag(b["datum"])),
        ("bankref", "Bankreferenz", lambda b, w: _t(b["bank_ref"])),
        ("erfasst", "Erfasst am", lambda b, w: _d((b["created"] or "")[:10])),
    ]),
    "auftraege": ("jobs", [
        ("zeit", "Uhrzeit", lambda j, w: _t(j["zeit"])),
        ("wtag", "Wochentag", lambda j, w: _wtag(j["datum"])),
        ("bis", "Zeit bis zum Termin", lambda j, w: _bis(j["datum"], w)),
        ("art", "Art", lambda j, w: _t(j["art"])),
        ("ap", "Ansprechpartner", lambda j, w: _t(j["ansprechpartner"])),
        ("tel", "Telefon vor Ort", lambda j, w: _t(j["telefon"])),
        ("ktel", "Telefon des Kunden", lambda j, w: w.k(j["contact_id"], "telefon")),
        ("email", "E-Mail des Kunden", lambda j, w: w.k(j["contact_id"], "email")),
        ("adresse", "Adresse des Kunden", lambda j, w: _adr(w.kontakte.get(j["contact_id"]))),
        ("verr", "Verrechnet", lambda j, w: _g(w.auftrag_summe(j["id"])["verrechnet"])),
        ("offen", "Noch offen", lambda j, w: _g(w.auftrag_summe(j["id"])["offen"])),
        ("angebot", "Angebotssumme", lambda j, w: _g(w.auftrag_summe(j["id"])["angebot"])),
        ("ein", "Einnahmen", lambda j, w: _g(w.auftrag_summe(j["id"])["einnahmen"])),
        ("aus", "Ausgaben", lambda j, w: _g(w.auftrag_summe(j["id"])["ausgaben"])),
        ("fahrt", "Fahrtkosten", lambda j, w: _g(w.auftrag_summe(j["id"])["fahrten"])),
        ("std", "Arbeitszeit", lambda j, w: _stunden(w.zeiten.get(j["id"]))),
        ("renr", "Rechnungsnummern", lambda j, w: ", ".join(d["nummer"] for d in w.dok_auftrag.get(j["id"], []) if d["typ"] == "Rechnung" and d["nummer"])),
        ("kalk", "Kalkulation", lambda j, w: _t(w.kalk[w.kalk_auftrag[j["id"]]["calc_id"]]["name"])
         if j["id"] in w.kalk_auftrag and w.kalk_auftrag[j["id"]]["calc_id"] in w.kalk else ""),
        ("anz", "Anzahlung erhalten", lambda j, w: _ja(j["anzahlung"])),
        ("bilder", "Bilder", lambda j, w: _n(j["bilder"])),
        ("galerie", "Galerie", lambda j, w: _t(j["galerie"])),
        ("pack", "Packlisten", lambda j, w: _packliste(j)),
        ("aufbau", "Aufbau", lambda j, w: _t(_extra(j).get("aufbau"))),
        ("ende", "Ende", lambda j, w: _t(_extra(j).get("ende"))),
        ("abbau", "Abbau", lambda j, w: _t(_extra(j).get("abbau"))),
        ("notiz", "Notiz", lambda j, w: _t(j["notiz"])),
        ("privat", "Privat", lambda j, w: _ja(j["privat"])),
        ("erstellt", "Erstellt am", lambda j, w: _d((j["erstellt"] or "")[:10])),
    ]),
    "kontakte": ("contacts", [
        ("firma", "Firma", lambda c, w: _t(c["firma"])),
        ("name", "Name", lambda c, w: _t(c["name"])),
        ("anrede", "Anrede", lambda c, w: _t(c["anrede"])),
        ("rf", "Rechtsform", lambda c, w: _t(c["rechtsform"])),
        ("str", "Straße", lambda c, w: _t(c["strasse"])),
        ("plz", "PLZ", lambda c, w: _t(c["plz"])),
        ("ort", "Ort", lambda c, w: _t(c["ort"])),
        ("land", "Land", lambda c, w: _t(c["land"])),
        ("umsatz", "Umsatz gesamt", lambda c, w: _g(sum(w.summen.get(d["id"], 0) for d in w.dok_kontakt.get(c["id"], [])))),
        ("offen", "Noch offen", lambda c, w: _g(sum(w.offen(d) for d in w.dok_kontakt.get(c["id"], [])))),
        ("nre", "Anzahl Rechnungen", lambda c, w: _n(len(w.dok_kontakt.get(c["id"], [])))),
        ("lre", "Letzte Rechnung", lambda c, w: _d(w.dok_kontakt[c["id"]][-1]["datum"]) if c["id"] in w.dok_kontakt else ""),
        ("nauf", "Anzahl Aufträge", lambda c, w: _n(len(w.auf_kontakt.get(c["id"], [])))),
        ("lauf", "Letzter Auftrag", lambda c, w: _d(w.auf_kontakt[c["id"]][-1]["datum"]) if c["id"] in w.auf_kontakt else ""),
        ("ziel", "Zahlungsziel", lambda c, w: (f"{c['zahlungsziel']} Tage", c["zahlungsziel"], True) if c["zahlungsziel"] else ""),
        ("uid", "UID-Nummer", lambda c, w: _t(c["uid"])),
        ("stnr", "Steuernummer", lambda c, w: _t(c["steuernummer"])),
        ("gisa", "GISA-Zahl", lambda c, w: _t(c["gisa"])),
        ("iban", "IBAN", lambda c, w: _t(c["iban"])),
        ("bic", "BIC", lambda c, w: _t(c["bic"])),
        ("bank", "Bank", lambda c, w: _t(c["bank"])),
        ("privat", "Privat", lambda c, w: _ja(c["privat"])),
    ]),
    "fahrten": ("trips", [
        ("auftrag", "Auftrag", lambda t, w: _t(w.a(t["job_id"], "titel"))),
        ("rechnung", "Rechnung", lambda t, w: w.nummer(t["rechnung_id"])),
        ("einfach", "km einfach", lambda t, w: (f"{t['km'] or 0:.1f}".replace(".", ","), t["km"] or 0, True)),
        ("hz", "Hin und zurück", lambda t, w: _ja(t["hin_zurueck"])),
        ("wtag", "Wochentag", lambda t, w: _wtag(t["datum"])),
        ("adresse", "Adresse des Kunden", lambda t, w: _adr(w.kontakte.get(t["contact_id"]))),
        ("privat", "Privat", lambda t, w: _ja(t["privat"])),
    ]),
    "produkte": ("products", [
        ("grund", "Grundpreis", lambda p, w: _g(p["grund"])),
        ("inkl", "Im Grundpreis enthalten", lambda p, w: (f"{p['inkl']:g} {p['einheit']}".replace(".", ","), p["inkl"], True)
         if p["grund"] and p["inkl"] else ""),
        ("anz", "In Rechnungen verwendet", lambda p, w: _n(w.verkauft.get(_t(p["name"]).lower(), [0, 0])[0])),
        ("ums", "Umsatz gesamt", lambda p, w: _g(w.verkauft.get(_t(p["name"]).lower(), [0, 0])[1])),
    ]),
    "equipment": ("equipment", [
        ("ordner", "Ordner", lambda e, w: _t(e["gruppe"]).replace("/", " / ")),
        ("nd", "Nutzungsdauer", lambda e, w: (f"{e['nutzungsdauer']} Jahre", e["nutzungsdauer"], True) if e["nutzungsdauer"] else ""),
        ("haendler", "Gekauft bei", lambda e, w: w.name(w.buchungen[e["booking_id"]]["contact_id"]) if e["booking_id"] in w.buchungen else ""),
        ("zahl", "Bezahlt mit", lambda e, w: w.db.zahlungsart_text(w.buchungen[e["booking_id"]]) if e["booking_id"] in w.buchungen else ""),
        ("garn", "Garantie-Notiz", lambda e, w: _t(e["garantie_notiz"])),
        ("weg", "Ausgeschieden am", lambda e, w: _d(e["ausgeschieden_am"])),
        ("vk", "Verkaufspreis", lambda e, w: _g(e["verkaufspreis"])),
    ]),
    "dateien": (None, [
        ("ordner", "Ordner", lambda p, w: _datei(p, "ordner")),
        ("erstellt", "Erstellt", lambda p, w: _datei(p, "erstellt")),
        ("pfad", "Speicherort", lambda p, w: _datei(p, "pfad")),
    ]),
}


def _s():
    return QSettings("Quittly", "Quittly")


def _liste(v):
    return [str(x) for x in ([v] if isinstance(v, str) else v or [])]


class Spalten:
    """Hängt an einer Tabelle (t._sp) und kennt ihre festen und zusätzlichen Spalten."""

    def __init__(self, t, name, db, neu, ende=(), namen=None):
        self.t, self.name, self.db, self.neu, self.namen = t, name, db, neu, namen or {}
        self.baum = isinstance(t, QTreeWidget)
        self.kopf = t.header() if self.baum else t.horizontalHeader()
        self.n = t.columnCount()                         # feste Spalten; danach kommen die zusätzlichen
        self.tab, self.extra = LISTEN[name]
        self.ende = [str(x) for x in ende]               # diese festen Spalten bleiben normalerweise ganz rechts
        self._laeuft = True
        t.setColumnCount(self.n + len(self.extra))
        for i, (_k, titel, _f) in enumerate(self.extra):
            if self.baum:
                t.headerItem().setText(self.n + i, titel)
            else:
                from PySide6.QtWidgets import QTableWidgetItem
                t.setHorizontalHeaderItem(self.n + i, QTableWidgetItem(titel))
        t._sp = self
        self.kopf.setSectionsMovable(True)
        self.anwenden()
        self.kopf.sectionMoved.connect(self._gezogen)

    # -- Kennungen: feste Spalten „0“, „1“ …, zusätzliche mit ihrem Schlüssel
    def ids(self):
        return [str(i) for i in range(self.n)] + [k for k, _t2, _f in self.extra]

    def titel(self, i):
        if i in self.namen:
            return self.namen[i]
        if self.baum:
            return self.t.headerItem().text(i)
        it = self.t.horizontalHeaderItem(i)
        return it.text() if it else ""

    def _weg(self, was):
        return f"tabelle/{self._key()}/{was}"

    def _key(self):
        from .tablekit import table_key
        return "liste_" + self.name if self.baum else table_key(self.t)

    def standard(self):
        """(sichtbar, Reihenfolge), wie Quittly ausgeliefert wird."""
        fest = [str(i) for i in range(self.n)]
        return set(fest), [i for i in fest if i not in self.ende] + [k for k, _t2, _f in self.extra] + self.ende

    def stand(self):
        s, alle = _s(), self.ids()
        sichtbar, folge = self.standard()
        sichtbar -= set(_liste(s.value(self._weg("versteckt"))))
        sichtbar |= {k for k in _liste(s.value(self._weg("extra"))) if k in alle}
        eigene = [k for k in _liste(s.value(self._weg("reihenfolge"))) if k in alle]
        if eigene:
            folge = eigene + [k for k in folge if k not in eigene]
        return sichtbar or {"0"}, folge

    def setzen(self, sichtbar, folge):
        s = _s()
        st, stf = self.standard()
        s.setValue(self._weg("versteckt"), [i for i in map(str, range(self.n)) if i not in sichtbar])
        s.setValue(self._weg("extra"), [k for k, _t2, _f in self.extra if k in sichtbar])
        if folge == stf:
            s.remove(self._weg("reihenfolge"))
        else:
            s.setValue(self._weg("reihenfolge"), list(folge))
        s.remove(f"breite/{self.t.objectName()}")
        self.anwenden()
        alle = self.ids()
        c = self.kopf.sortIndicatorSection()
        if not self.baum and 0 <= c < len(alle) and alle[c] not in sichtbar:       # nie nach etwas Unsichtbarem sortieren
            self.t.sortItems(next(alle.index(k) for k in folge if k in sichtbar), Qt.AscendingOrder)
        self.neu()

    def anwenden(self):
        sichtbar, folge = self.stand()
        alle = self.ids()
        self._laeuft = True
        for i, k in enumerate(alle):
            if self.t.isColumnHidden(i) != (k not in sichtbar):
                self.t.setColumnHidden(i, k not in sichtbar)
        for ziel, k in enumerate(folge):
            von = self.kopf.visualIndex(alle.index(k))
            if von != ziel:
                self.kopf.moveSection(von, ziel)
        self._laeuft = False

    def _gezogen(self, *_):
        if self._laeuft:
            return
        alle = self.ids()
        _s().setValue(self._weg("reihenfolge"), [alle[self.kopf.logicalIndex(v)] for v in range(self.kopf.count())])

    # -- Befüllen
    def _aktiv(self):
        return [(self.n + i, f) for i, (_k, _t2, f) in enumerate(self.extra) if not self.t.isColumnHidden(self.n + i)]

    def _daten(self):
        return {r["id"]: r for r in self.db().q(f"SELECT * FROM {self.tab}")} if self.tab else None

    def fuellen(self):
        """Sichtbare Zusatzspalten für alle Zeilen eintragen (Tabellen, wird von „Filling“ aufgerufen)."""
        aktiv = self._aktiv()
        if not aktiv:
            return
        from .tablekit import SORT
        t, w, daten = self.t, Werte(self.db()), self._daten()
        for r in range(t.rowCount()):
            erste = t.item(r, 0)
            rid = erste.data(Qt.UserRole) if erste else None
            if rid is None or t.columnSpan(r, 0) > 1:
                continue
            rec = rid if daten is None else daten.get(rid)
            if rec is None:
                continue
            for c, f in aktiv:
                v = f(rec, w)
                text, sort, rechts = v if isinstance(v, tuple) else (v, None, False)
                it = type(erste)(text or "")
                it.setFlags(erste.flags() & ~Qt.ItemIsEditable)
                it.setTextAlignment((Qt.AlignRight if rechts else Qt.AlignLeft) | Qt.AlignVCenter)
                if sort is not None:
                    it.setData(SORT, sort)
                if erste.background().style() != Qt.NoBrush:
                    it.setBackground(erste.background())
                if erste.font().strikeOut():                # storniert
                    it.setFont(erste.font())
                    it.setForeground(erste.foreground())
                if hasattr(erste, "OBEN"):
                    it.setData(erste.OBEN, erste.data(erste.OBEN))
                if len(text or "") > 40:
                    it.setToolTip(text)
                t.setItem(r, c, it)

    def fuellen_baum(self, rolle, grau):
        aktiv = self._aktiv()
        if not aktiv:
            return
        w, daten = Werte(self.db()), self._daten()

        def lauf(it):
            rec = daten.get(it.data(0, rolle))
            if rec is not None:
                for c, f in aktiv:
                    v = f(rec, w)
                    text, _sort, rechts = v if isinstance(v, tuple) else (v, None, False)
                    it.setText(c, text or "")
                    it.setTextAlignment(c, (Qt.AlignRight if rechts else Qt.AlignLeft) | Qt.AlignVCenter)
                    if rec["ausgeschieden_am"]:
                        it.setForeground(c, QColor(grau))
            for i in range(it.childCount()):
                lauf(it.child(i))
        for i in range(self.t.topLevelItemCount()):
            lauf(self.t.topLevelItem(i))

    def fenster(self):
        SpaltenDialog(self).exec()


def einrichten(t, name, main, neu, bar=None, vor=None, ende=(), namen=None):
    """Zusatzspalten an eine Liste hängen und den Knopf „Spalten“ links neben das Suchfeld setzen."""
    sp = Spalten(t, name, lambda: main.db, neu, ende, namen)
    if bar is not None:
        b = QToolButton()
        b.setObjectName("spaltenKnopf")
        b.setText("Spalten")
        b.setIcon(icon("spalten", "#374151", 16))
        b.setIconSize(QSize(16, 16))
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip("Auswählen, was diese Liste zeigt und in welcher Reihenfolge")
        b.clicked.connect(lambda *_: sp.fenster())
        bar.insertWidget(bar.indexOf(vor), b)
        sp.knopf = b
    return sp


class SpaltenDialog(QDialog):
    def __init__(self, sp):
        super().__init__(sp.t.window())
        from .dialogs import DialogHeader, dialog_footer
        self.sp = sp
        self.setWindowTitle("Spalten auswählen")
        self.resize(460, 640)
        v = QVBoxLayout(self)
        v.addWidget(DialogHeader("spalten", "#0f766e", "Spalten auswählen",
                                 "Angehakt = sichtbar. Ziehen ändert die Reihenfolge."))
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Suchen, z. B. Lieferdatum …")
        search_icon(self.suche)
        self.suche.setClearButtonEnabled(True)
        self.suche.textChanged.connect(self._filter)
        v.addWidget(self.suche)
        self.l = QListWidget()
        self.l.setDragDropMode(QAbstractItemView.InternalMove)
        self.l.setDefaultDropAction(Qt.MoveAction)
        v.addWidget(self.l, 1)
        z = QHBoxLayout()
        self.auf, self.ab = QPushButton("Nach oben"), QPushButton("Nach unten")
        self.auf.clicked.connect(lambda *_: self._schieben(-1))
        self.ab.clicked.connect(lambda *_: self._schieben(1))
        self.zahl = QLabel()
        self.zahl.setObjectName("hint")
        for x in (self.auf, self.ab):
            x.setAutoDefault(False)
            z.addWidget(x)
        z.addStretch()
        z.addWidget(self.zahl)
        v.addLayout(z)
        from .rechtsklick import aus_knoepfen
        aus_knoepfen(self.l, self.auf, self.ab)
        std = QPushButton("Standard")
        std.setToolTip("So, wie die Liste am Anfang war")
        std.setAutoDefault(False)
        std.clicked.connect(lambda *_: self._zeigen(*sp.standard()))
        self.l.itemChanged.connect(self._zaehlen)
        v.addWidget(dialog_footer([std], "Übernehmen", self.speichern, "Abbrechen", self.reject))
        self._zeigen(*sp.stand())

    def _zeigen(self, sichtbar, folge):
        self.l.blockSignals(True)
        self.l.clear()
        alle = self.sp.ids()
        for k in folge:
            it = QListWidgetItem(self.sp.titel(alle.index(k)) or "(ohne Überschrift)")
            it.setData(Qt.UserRole, k)
            it.setFlags((it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled) & ~Qt.ItemIsDropEnabled)
            it.setCheckState(Qt.Checked if k in sichtbar else Qt.Unchecked)
            if self.sp.baum and k == "0":                     # trägt die Ordner: immer da und immer vorne
                it.setFlags(Qt.ItemIsEnabled)
                it.setToolTip("Diese Spalte trägt die Ordner und bleibt immer vorne.")
            self.l.addItem(it)
        self.l.blockSignals(False)
        self._filter()
        self._zaehlen()

    def _filter(self, *_):
        q = self.suche.text().strip().lower()
        for i in range(self.l.count()):
            self.l.item(i).setHidden(q not in self.l.item(i).text().lower())
        self.l.setDragEnabled(not q)
        self.auf.setEnabled(not q)
        self.ab.setEnabled(not q)

    def _zaehlen(self, *_):
        n = len(self.auswahl()[0])
        self.zahl.setText(f"{n} von {self.l.count()} sichtbar")

    def _schieben(self, d):
        r = self.l.currentRow()
        z, unten = r + d, 1 if self.sp.baum else 0
        if r < unten or not unten <= z < self.l.count():
            return
        it = self.l.takeItem(r)
        self.l.insertItem(z, it)
        self.l.setCurrentRow(z)

    def auswahl(self):
        its = [self.l.item(i) for i in range(self.l.count())]
        folge = [x.data(Qt.UserRole) for x in its]
        if self.sp.baum and "0" in folge:
            folge.remove("0")
            folge.insert(0, "0")
        return {x.data(Qt.UserRole) for x in its if x.checkState() == Qt.Checked}, folge

    def speichern(self):
        sichtbar, folge = self.auswahl()
        if not sichtbar:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "Keine Spalte gewählt", "Bitte mindestens eine Spalte anhaken.")
            return
        self.accept()
        self.sp.setzen(sichtbar, folge)
