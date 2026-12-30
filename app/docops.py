"""Aktionen rund um Rechnungen/Angebote: festschreiben, bezahlt, exportieren, per E-Mail senden."""
import json
import re
import shutil
import sys
import tempfile
from email.message import EmailMessage
from pathlib import Path

from .core import eur, heute_iso, iso_to_de
from .pdf_rechnung import render_document_pdf


def datei_name(nummer):
    """Nummer als Dateiname (RE/2026/001 → RE-2026-001)."""
    return re.sub(r'[\\/:*?"<>|]+', "-", nummer or "")


def pdf_target(db, d):
    folder = "Rechnungen" if d["typ"] == "Rechnung" else "Angebote"
    year = (d["datum"] or heute_iso())[:4]
    return db.data_dir / folder / year / f"{datei_name(d['nummer'])}.pdf"


def finalize(db, did):
    """Nummer vergeben, PDF ablegen. Gibt die aktualisierte Zeile zurück."""
    d = db.one("SELECT * FROM documents WHERE id=?", (did,))
    if d["nummer"]:
        return d
    nummer = db.next_number(d["typ"], (d["datum"] or heute_iso())[:4])
    db.run("UPDATE documents SET nummer=? WHERE id=?", (nummer, did))
    d = db.one("SELECT * FROM documents WHERE id=?", (did,))
    path = pdf_target(db, d)
    render_document_pdf(db, did, path)
    new_status = "Offen" if d["typ"] == "Rechnung" else "Gesendet"
    db.run("UPDATE documents SET pdf_pfad=?, status=CASE WHEN status='Entwurf' THEN ? ELSE status END WHERE id=?",
           (path.relative_to(db.data_dir).as_posix(), new_status, did))
    if db.doc_paid(did):                        # korrigierte Rechnung, die schon (teilweise) bezahlt ist
        db.refresh_payment_status(did)
    elif d["bezahlt_ohne_buchung"]:
        db.run("UPDATE documents SET status='Bezahlt', bezahlt_am=? WHERE id=?", (heute_iso(), did))
    return db.one("SELECT * FROM documents WHERE id=?", (did,))


def rerender_final(db, did):
    """Festgeschriebenes Dokument wurde nachträglich geändert: alte PDF als …_v1.pdf (v2 …) aufheben, neue erstellen."""
    d = db.one("SELECT * FROM documents WHERE id=?", (did,))
    if not d or not d["nummer"]:
        return None
    if d["pdf_pfad"]:
        old = db.data_dir / d["pdf_pfad"]
        if old.exists():
            n = 1
            while old.with_name(f"{old.stem}_v{n}.pdf").exists():
                n += 1
            old.rename(old.with_name(f"{old.stem}_v{n}.pdf"))
    path = pdf_target(db, d)
    render_document_pdf(db, did, path, watermark=False)
    db.run("UPDATE documents SET pdf_pfad=? WHERE id=?", (path.relative_to(db.data_dir).as_posix(), did))
    return path


def pdf_file(db, d):
    """Pfad zum gespeicherten PDF (wird neu erzeugt, falls es fehlt)."""
    if d["pdf_pfad"]:
        f = db.data_dir / d["pdf_pfad"]
        if f.exists():
            return f
    if d["nummer"]:
        f = pdf_target(db, d)
        render_document_pdf(db, d["id"], f)
        db.run("UPDATE documents SET pdf_pfad=? WHERE id=?", (f.relative_to(db.data_dir).as_posix(), d["id"]))
        return f
    name = re.sub(r'[\\/:*?"<>|]+', " ", (d["betreff"] or "").strip())[:50].strip()
    f = Path(tempfile.gettempdir()) / "Quittly" / f"Entwurf {d['typ']}{(' ' + name) if name else ''}.pdf"
    render_document_pdf(db, d["id"], f, watermark=True)
    return f


def mark_paid(db, d, datum, zahlungsart="Bank"):
    total = db.document_total(d["id"])
    if total < 0:      # Stornorechnung: Geld wurde zurücküberwiesen
        art = "A"
        k = db.one("SELECT id FROM categories WHERE art='A' AND name LIKE 'Storno%' LIMIT 1")
        kat = k["id"] if k else db.unassigned_category("A")
    else:
        art = "E"
        kat = db.one("SELECT id FROM categories WHERE art='E' ORDER BY sort, id LIMIT 1")["id"]
    kunde = (d["empfaenger"] or "").split("\n")[0]
    rest = db.doc_open_amount(d["id"]) if hasattr(db, "doc_open_amount") else abs(total)
    if rest <= 0.005:
        rest = abs(total)
    bid = db.save_booking(dict(art=art, datum=datum, betrag=rest,
                               beschreibung=f"Rechnung {d['nummer']} – {kunde}", kategorie_id=kat,
                               contact_id=d["contact_id"], zahlungsart=zahlungsart, privatanteil=0, notiz="",
                               invoice_id=d["id"], bank_ref=None))
    if d["pdf_pfad"]:
        db.link_attachment(bid, d["pdf_pfad"], Path(d["pdf_pfad"]).name)
    db.run("UPDATE documents SET status='Bezahlt', bezahlt_am=? WHERE id=?", (datum, d["id"]))


def export_copy(db, d, target):
    shutil.copy2(pdf_file(db, d), target)
    return target


# ---------------------------------------------------------------- Anlässe für E-Mails
ANLAESSE = [("angebot", "Angebot"), ("rechnung", "Rechnung"), ("mahnung", "Zahlungserinnerung"), ("termin", "Terminbestätigung"),
            ("galerie", "Galerie ist fertig"), ("danke", "Dankeschön"), ("frei", "Freie Mail")]
PFLICHT = {"angebot": ("{nummer}", "{betrag}", "{faellig}"), "rechnung": ("{nummer}", "{betrag}", "{faellig}"),
           "termin": ("{termin}", "{uhrzeit}", "{ort}"), "galerie": ("{galerie}", "{passwort}")}      # muss im Vorschlag der KI vorkommen


def kopie_adresse(db):
    return (db.setting("mail_kopie_an", "") or db.own_contact()["email"] or "").strip()


def kopie(db):
    """Adresse für die Blindkopie, wenn „Kopie an mich“ eingeschaltet ist."""
    return kopie_adresse(db) if db.setting("mail_kopie", "0") == "1" else ""


def anlass_fehlt(k, job):
    if job is None:
        return "nur aus einem Auftrag"
    if k == "termin" and not job["datum"]:
        return "der Auftrag hat kein Datum"
    if k == "galerie" and not (job["galerie"] or "").strip():
        return "noch kein Galerie-Link"
    return ""


def _extra(job):
    import json
    try:
        return json.loads(job["extra"] or "{}") or {}
    except (ValueError, TypeError, IndexError, KeyError):
        return {}


def anlass_werte(db, d=None, c=None, job=None, reminder=False):
    """Alles, was Quittly selbst einsetzt: Namen, Beträge, Termine und Links."""
    if d:
        return mail_values(db, d, reminder)
    v = _namen(db, c, (c["name"] if c else "") or "")
    if job is not None:
        v.update({"{auftrag}": job["titel"] or "", "{termin}": iso_to_de(job["datum"]) if job["datum"] else "", "{uhrzeit}": (job["zeit"] or "").strip(),
                  "{ort}": (job["ort"] or "").strip(), "{galerie}": (job["galerie"] or "").strip(),
                  "{passwort}": str(_extra(job).get("galerie_pw") or "").strip()})
    return v


def anlass_info(d, job):
    """Worum es geht, für die KI (ohne Beträge und Nummern)."""
    if d:
        return (d["betreff"] or "").strip()
    return " ".join(x for x in ((job["titel"] or "") if job is not None else "", f"({job['art']})" if job is not None and job["art"] else "") if x)


def anlass_text(db, k, w, d=None):
    """Betreff und Text aus der Vorlage. Zeilen, deren Angabe fehlt (Uhrzeit, Ort, Passwort), fallen weg."""
    t = (db.setting(f"mail_text_{k}") or "").replace("\\n", "\n")
    if d and not d["faellig"]:
        t = _ohne_datum(t)
    t = "\n".join(z for z in t.split("\n") if not any(p in z and not w.get(p) for p in ("{uhrzeit}", "{ort}", "{passwort}", "{termin}", "{galerie}")))
    return betreff_text(db.setting(f"mail_betreff_{k}"), w), _replace(t, w).replace("Hallo ,", "Hallo,")


def mail_ton(db, c):
    """(„sie“/„du“/„ihr“, „kurz“/„normal“/„herzlich“) – pro Kunde gemerkt."""
    t = str(db.setting(f"mail_ton_{c['id']}", "") if c else "") or db.setting("mail_ton", "") or "sie,normal"
    a, _, b = t.partition(",")
    return a, b or "normal"


def set_mail_ton(db, c, du, ton):
    db.set_setting(f"mail_ton_{c['id']}" if c else "mail_ton", f"{du},{ton}")


def mail_rahmen(db, c, w, text, du, ton):
    """Anrede und Gruß setzt Quittly, die KI schreibt nur die Sätze dazwischen."""
    vor = w.get("{kunde_vorname}", "") if c is None or c["name"] else ""
    if du == "sie":
        anrede, gruss = w["{anrede}"], "Mit freundlichen Grüßen" if ton != "herzlich" else "Herzliche Grüße"
    else:
        anrede, gruss = f"Hallo {vor}," if vor else "Hallo,", "Liebe Grüße"
    unten = [gruss] + list(dict.fromkeys(x for x in (w["{name}"], w["{firma}"] if du == "sie" else "") if x))
    return f"{anrede}\n\n{text.strip()}\n\n" + "\n".join(unten)


def customer_email(db, d):
    if d["contact_id"]:
        c = db.one("SELECT email FROM contacts WHERE id=?", (d["contact_id"],))
        if c:
            return c["email"] or ""
    return ""


MAIL_PLATZHALTER = [("{anrede}", "Anrede (je nach Kunde, siehe oben)"), ("{kunde}", "Name des Kunden"),
                    ("{kunde_vorname}", "Vorname des Kunden"), ("{nummer}", "Rechnungs-/Angebotsnummer"),
                    ("{betrag}", "Gesamtbetrag"), ("{datum}", "Datum des Dokuments"),
                    ("{faellig}", "fällig am / gültig bis"), ("{betreff}", "Betreff des Dokuments"),
                    ("{auftrag}", "Name des Auftrags (fällt weg, wenn keiner verknüpft ist)"),
                    ("{name}", "dein Name"), ("{firma}", "dein Firmenname")]
_TITEL = ("dr.", "mag.", "ing.", "di", "dipl.-ing.", "prof.", "bsc", "msc", "ba", "ma", "herr", "frau")


def _customer(db, d):
    return db.one("SELECT * FROM contacts WHERE id=?", (d["contact_id"],)) if d["contact_id"] else None


def mail_values(db, d, reminder=False):
    c = _customer(db, d)
    person = (c["name"] if c else "") or ""
    if not c:
        first = (d["empfaenger"] or "").split("\n")[0].strip()
        person = first if first and not re.search(r"GmbH|KG|OG|e\.U\.|AG|Verein", first) else ""
    vals = _namen(db, c, person)
    vals.update({"{nummer}": d["nummer"] or "", "{betrag}": eur(db.document_total(d["id"])),
                 "{datum}": iso_to_de(d["datum"]) if d["datum"] else "",
                 "{faellig}": iso_to_de(d["faellig"]) if d["faellig"] else "",
                 "{betreff}": d["betreff"] or "",
                 "{auftrag}": ((db.job(d["job_id"]) or {"titel": ""})["titel"] or "").strip() if d["job_id"] else "",
                 "{dokument}": ("die Rechnung" if d["typ"] == "Rechnung" else "das Angebot")})
    return vals


def _namen(db, c, person):
    own = db.own_contact()
    words = [w for w in person.replace(",", " ").split() if w.lower().strip(".") + "." not in _TITEL
             and w.lower() not in _TITEL]
    vorname = words[0] if words else ""
    kunde = person or ((c["firma"] if c else "") or "")
    anrede_tpl = db.setting("mail_anrede_person") if person else db.setting("mail_anrede_firma")
    vals = {"{kunde}": kunde, "{kunde_vorname}": vorname or kunde,
            "{name}": own["name"] or "", "{firma}": db.setting("firmenname") or own["firma"] or own["name"] or ""}
    vals["{anrede}"] = _replace(anrede_tpl, vals)
    return vals


def betreff_text(tpl, vals):
    """Betreff aus der Vorlage. Fehlt eine Angabe (z. B. kein Auftrag), bleibt kein loser Strich stehen."""
    tpl = tpl or ""
    for k in ("{auftrag}", "{betreff}", "{firma}", "{nummer}"):
        if k in tpl and not vals.get(k):
            tpl = re.sub(r"\s*[–|:,-]\s*" + re.escape(k), "", tpl).replace(k, "")
    b = re.sub(r"\s+", " ", _replace(tpl, vals)).strip()
    return re.sub(r"^[–\s]+|\s+–$", "", b)


def _replace(text, vals):
    text = (text or "").replace("\\n", "\n")
    for k, v in vals.items():
        text = text.replace(k, v)
    return text


def mail_kind(d, reminder=False):
    return "mahnung" if reminder else ("rechnung" if d["typ"] == "Rechnung" else "angebot")


def _ohne_datum(text):
    """Ohne Fälligkeitsdatum: „bis {faellig}“ → „sofort nach Erhalt“."""
    text = re.sub(r"\b(spätestens\s+)?bis\s+(spätestens\s+)?(zum\s+)?\{faellig\}", "sofort nach Erhalt", text or "")
    return text.replace("{faellig}", "sofort")


def mail_texts(db, d, reminder=False):
    kind = mail_kind(d, reminder)
    vals = mail_values(db, d, reminder)
    text = db.setting(f"mail_text_{kind}") or db.setting("mail_text")
    if not d["faellig"]:
        text = _ohne_datum(text)
    return betreff_text(db.setting(f"mail_betreff_{kind}"), vals), _replace(text, vals)


def mail_edit_first(db, d, reminder=False):
    """Soll das E-Mail-Fenster in Quittly vor dem Senden erscheinen?"""
    return db.setting(f"mail_bearbeiten_{mail_kind(d, reminder)}", "0") == "1"


def send_mail(db, d, attachment=None, reminder=False, to=None, betreff=None, text=None, weg=None, bcc=None):
    """Öffnet einen fertigen E-Mail-Entwurf mit PDF im Anhang. Gibt eine Beschreibung zurück."""
    f = Path(attachment) if attachment else pdf_file(db, d)
    to = customer_email(db, d) if to is None else to
    b0, t0 = mail_texts(db, d, reminder)
    betreff = b0 if betreff is None else betreff
    text = t0 if text is None else text
    return open_mail(to, betreff, text, f, d["nummer"] or "Entwurf", weg, bcc=kopie(db) if bcc is None else bcc)


def mail_weg():
    """„programm“ (Outlook, Apple Mail …) oder „browser“ (Webmail rechts in Quittly) – gilt für diesen Computer."""
    from PySide6.QtCore import QSettings
    return "browser" if QSettings("Quittly", "Quittly").value("mail/weg", "programm") == "browser" else "programm"


def set_mail_weg(weg):
    from PySide6.QtCore import QSettings
    QSettings("Quittly", "Quittly").setValue("mail/weg", weg)


def open_mail(to, betreff, text, attachment=None, name="Quittly", weg=None, bcc=""):
    """Der eine Weg für alle E-Mails aus Quittly (Rechnungen, Kontakte, Galerie, Fragebogen, Auftragsmappe):
    Entwurf in Outlook → Apple Mail → Standard-Mailprogramm oder im Browser rechts in Quittly (weg „browser“).
    Gibt den Namen des Programms zurück."""
    to = to or ""
    f = Path(attachment) if attachment else None
    if (weg or mail_weg()) == "browser":
        from . import mailpanel
        from .kundenakte import main_window
        main = main_window()
        if main is not None:
            return "Browser" if mailpanel.compose(main, to, betreff, text, f, bcc) else "abgebrochen"
    if sys.platform == "win32":             # klassisches Outlook (falls installiert)
        try:
            import win32com.client  # pywin32
            m = win32com.client.Dispatch("Outlook.Application").CreateItem(0)
            m.To, m.Subject, m.Body = to, betreff, text
            if bcc:
                m.BCC = bcc
            if f:
                m.Attachments.Add(str(f))
            m.Display()
            return "Outlook"
        except Exception:
            pass
    if sys.platform == "darwin":            # Entwurf direkt in Apple Mail
        try:
            import subprocess

            def q(x):
                return '"' + (x or "").replace("\\", "\\\\").replace('"', '\\"') + '"'
            body = f"{q(text)} & return & return" if f else q(text)
            script = (f'tell application "Mail"\n  set m to make new outgoing message with properties '
                      f'{{subject:{q(betreff)}, content:{body}, visible:true}}\n'
                      + (f'  tell m to make new to recipient at end of to recipients with properties '
                         f'{{address:{q(to)}}}\n' if to else "")
                      + (f'  tell m to make new bcc recipient at end of bcc recipients with properties '
                         f'{{address:{q(bcc)}}}\n' if bcc else "")
                      + (f'  tell content of m to make new attachment with properties {{file name:(POSIX file '
                         f'{q(str(f))}) as alias}} at after the last paragraph\n' if f else "")
                      + '  activate\nend tell')
            subprocess.run(["osascript", "-e", script], check=True, timeout=30)
            return "Apple Mail"
        except Exception:
            pass
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    if not f:
        from urllib.parse import quote
        QDesktopServices.openUrl(QUrl(f"mailto:{quote(to)}?subject={quote(betreff)}&body={quote(text)}" + (f"&bcc={quote(bcc)}" if bcc else "")))
        return "Mailprogramm"
    msg = EmailMessage()                    # mit Anhang: Entwurf als .eml
    msg["To"] = to
    if bcc:
        msg["Bcc"] = bcc
    msg["Subject"] = betreff
    msg["X-Unsent"] = "1"
    msg.set_content(text)
    msg.add_attachment(f.read_bytes(), maintype="application", subtype="pdf", filename=f.name)
    eml = Path(tempfile.gettempdir()) / f"{name}.eml"
    eml.write_bytes(bytes(msg))
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(eml)))
    return "Mailprogramm"


def contact_mail(db, c, parent=None, job=None, art="frei"):
    """E-Mail-Fenster für einen Kontakt (oder einen Auftrag). Gibt den Weg zurück, „“ = abgebrochen."""
    from .mailfenster import MailFenster
    f = MailFenster(db, parent, art, contact=c, job=job)
    return f.weg if f.exec() else ""


# ---------------------------------------------------------------- Mahnungen
def create_reminder(db, d, frist_tage=7, gebuehr=0.0):
    """Nächste Mahnstufe (1 = Zahlungserinnerung, 2 = 1. Mahnung, 3 = 2. Mahnung) anlegen + PDF erzeugen."""
    from datetime import date, timedelta
    from .pdf_rechnung import render_reminder_pdf
    prev = db.one("SELECT MAX(stufe) s FROM reminders WHERE document_id=?", (d["id"],))["s"] or 0
    stufe = min(prev + 1, 3)
    heute = date.today()
    rid = db.run("INSERT INTO reminders(document_id, stufe, datum, frist, gebuehr) VALUES(?,?,?,?,?)",
                 (d["id"], stufe, heute.isoformat(), (heute + timedelta(days=frist_tage)).isoformat(), gebuehr))
    year = (d["datum"] or heute.isoformat())[:4]
    path = db.data_dir / "Rechnungen" / year / "Mahnungen" / f"{datei_name(d['nummer'])}-M{stufe}.pdf"
    render_reminder_pdf(db, rid, path)
    db.run("UPDATE reminders SET pdf_pfad=? WHERE id=?", (path.relative_to(db.data_dir).as_posix(), rid))
    return rid, path


# ---------------------------------------------------------------- Aufträge: Ablaufplan & Fragebogen
def render_ablauf_pdf(db, jid):
    """Ablaufplan eines Auftrags als PDF (für Kunde, Location, Team)."""
    from .pdf_rechnung import render_text_pdf
    j = db.job(jid)
    ex = db.job_extra(j)
    c = db.one("SELECT * FROM contacts WHERE id=?", (j["contact_id"],)) if j["contact_id"] else None
    sub = " · ".join(x for x in (db.contact_label(c) if c else "", iso_to_de(j["datum"]) if j["datum"] else "",
                                 j["ort"] or "") if x)
    blocks = []
    zeiten = [(l, ex.get(k) or (j["zeit"] if k == "beginn" else "")) for l, k in
              (("Aufbau ab", "aufbau"), ("Beginn", "beginn"), ("Ende", "ende"), ("Abbau bis", "abbau"))]
    zeiten = [f"{l}: {v}" for l, v in zeiten if v]
    if zeiten:
        blocks.append(("p", "   ·   ".join(zeiten)))
    rows = [[a.get("zeit", ""), a.get("punkt", ""), a.get("notiz", "")] for a in ex.get("ablauf") or []]
    if rows:
        blocks.append(("h", "Ablauf"))
        blocks.append(("table", [24.0, 70.0, 76.0], rows, ["Uhrzeit", "Programmpunkt", "Notiz"]))
    dj = db.branche() == "DJ"
    wl = (("Eröffnungstanz / Einzug", "eroeffnung"), ("Must-play", "must"), ("Do-not-play", "dont")) if dj else \
        (("Besonderer Moment", "eroeffnung"), ("Unbedingt festhalten", "must"), ("Bitte nicht", "dont"))
    wishes = [(l, ex.get(k)) for l, k in wl + (("Weitere Wünsche", "wuensche"),) if ex.get(k)]
    if wishes:
        blocks.append(("h", "Wünsche"))
        for l, v in wishes:
            blocks.append(("p", f"{l}:\n{v}"))
    loc = [(l, ex.get(k)) for l, k in (("Ansprechpartner vor Ort", None), ("Kontakt Location", "loc_kontakt"),
                                        ("Strom", "loc_strom"), ("Zufahrt / Ladezone", "loc_ladezone"),
                                        ("Lautstärke", "loc_laerm"), ("Sperrstunde", "loc_sperrstunde"),
                                        ("Sonstiges", "loc_notiz")) if k]
    ap = " ".join(x for x in (j["ansprechpartner"], j["telefon"]) if x)
    if ap:
        loc.insert(0, ("Ansprechpartner vor Ort", ap))
    loc = [(l, v) for l, v in loc if v]
    if loc:
        blocks.append(("h", "Location & Kontakte"))
        blocks.append(("table", [50.0, 120.0], [[l, v] for l, v in loc]))
    if not blocks:
        blocks.append(("p", "Noch kein Ablauf eingetragen."))
    name = re.sub(r'[\\/:*?"<>|]+', "", j["titel"] or "Auftrag").strip() or "Auftrag"
    out = db.data_dir / "Aufträge" / f"Ablaufplan {name}.pdf"
    return render_text_pdf(db, f"Ablaufplan – {j['titel'] or 'Auftrag'}", blocks, out, sub)


def fragebogen_text(db, j, c):
    from .core import FRAGEBOGEN
    own = db.own_contact()
    raw = db.setting("fragebogen_fragen", "")
    fragen = [x.strip() for x in raw.splitlines() if x.strip()] if raw.strip() else FRAGEBOGEN[db.branche()]
    vor = ""
    if c and c["name"]:
        vor = c["name"].split()[0]
    anrede = f"Hallo {vor}," if vor else "Hallo,"
    datum = f" am {iso_to_de(j['datum'])}" if j["datum"] else ""
    text = (f"{anrede}\n\ndamit bei „{j['titel'] or 'eurem Termin'}“{datum} alles perfekt passt, habe ich ein paar "
            f"Fragen. Schreib die Antworten einfach direkt unter die Fragen und schick mir die Mail zurück:\n\n"
            + "\n\n".join(f"{i + 1}. {q}\n" for i, q in enumerate(fragen))
            + f"\n\nDanke dir und liebe Grüße\n{own['name'] or ''}")
    firm = db.setting("firmenname") or own["firma"] or own["name"] or ""
    return f"Ein paar Fragen zu „{j['titel'] or 'deinem Termin'}“" + (f" – {firm}" if firm else ""), text


def share_file(path, parent=None):
    """Windows-„Teilen“-Fenster (WhatsApp, Smartphone-Link, Mail …). Gibt False zurück, wenn nicht verfügbar."""
    if sys.platform != "win32":
        return False
    import subprocess
    p = str(Path(path)).replace("'", "''")
    ps = ("Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
          "$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime];"
          "$shell=New-Object -ComObject Shell.Application;"
          f"$f=$shell.Namespace((Split-Path '{p}')).ParseName((Split-Path '{p}' -Leaf));"
          "$f.InvokeVerb('Windows.ModernShare')")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- Auftragsmappe
MAPPE_TEILE = [("allgemein", "Allgemein (Kunde, Termin, Zeiten, Ort, Ansprechpartner)", True),
               ("ablauf", "Ablaufplan", True), ("wuensche", "Wünsche", True),
               ("location", "Location && Technik (inkl. Verleihliste)", True),
               ("fotos", "Fotos der Location", False),
               ("packliste", "Packliste zum Abhaken", True),
               ("dokumente", "Angebote && Rechnungen (Übersicht)", False),
               ("auswertung", "Auswertung (Umsatz, Kosten, Gewinn)", False), ("notizen", "Notizen", False)]


def render_job_folder(db, jid, teile):
    """Alles zum Auftrag als ein PDF – zum Ausdrucken oder fürs Handy."""
    from .pdf_rechnung import render_text_pdf
    j = db.job(jid)
    ex = db.job_extra(j)
    c = db.one("SELECT * FROM contacts WHERE id=?", (j["contact_id"],)) if j["contact_id"] else None
    blocks = []
    if "allgemein" in teile:
        rows = [["Kunde", db.contact_label(c) if c else ""],
                ["Telefon / E-Mail", " · ".join(x for x in ((c["telefon"] if c else ""), (c["email"] if c else "")) if x)],
                ["Art", j["art"] or ""], ["Datum", iso_to_de(j["datum"]) if j["datum"] else "noch offen"],
                ["Zeiten", "   ".join(f"{l} {v}" for l, v in (("Aufbau", ex.get("aufbau")), ("Beginn", j["zeit"]),
                                                               ("Ende", ex.get("ende")), ("Abbau", ex.get("abbau"))) if v)],
                ["Ort", j["ort"] or ""],
                ["Ansprechpartner vor Ort", " ".join(x for x in (j["ansprechpartner"], j["telefon"]) if x)],
                ["Status", j["status"] or ""],
                ["Liefertermin", iso_to_de(j["liefertermin"]) if j["liefertermin"] else ""]]
        fv = ex.get("felder") or {}
        for key, label, art in db.branche_felder():
            v = fv.get(key)
            if v not in (None, "", 0, 0.0):
                rows.append([label, (f"{v:g}" if isinstance(v, float) else str(v))])
        blocks += [("h", "Allgemein"), ("table", [50.0, 120.0], [r for r in rows if r[1]])]
    if "ablauf" in teile and ex.get("ablauf"):
        blocks += [("h", "Ablaufplan"), ("table", [24.0, 70.0, 76.0],
                                         [[a.get("zeit", ""), a.get("punkt", ""), a.get("notiz", "")]
                                          for a in ex["ablauf"]], ["Uhrzeit", "Programmpunkt", "Notiz"])]
    if "wuensche" in teile:
        dj = db.branche() == "DJ"
        wl = (("Eröffnungstanz / Einzug", "eroeffnung"), ("Must-play", "must"), ("Do-not-play", "dont")) if dj else \
            (("Besonderer Moment", "eroeffnung"), ("Unbedingt festhalten", "must"), ("Bitte nicht", "dont"))
        w = [(l, ex.get(k)) for l, k in wl + (("Weitere Wünsche", "wuensche"),) if ex.get(k)]
        if w:
            blocks.append(("h", "Wünsche"))
            for l, v in w:
                blocks.append(("p", f"{l}:\n{v}"))
    if "location" in teile:
        loc = [(l, ex.get(k)) for l, k in (("Kontakt Location", "loc_kontakt"), ("Strom", "loc_strom"),
                                            ("Zufahrt / Ladezone", "loc_ladezone"), ("Lautstärke", "loc_laerm"),
                                            ("Sperrstunde", "loc_sperrstunde"), ("Sonstiges", "loc_notiz")) if ex.get(k)]
        if loc:
            blocks += [("h", "Location"), ("table", [50.0, 120.0], [[l, v] for l, v in loc])]
        vl = [v for v in ex.get("verleih") or [] if v.get("gegenstand")]
        if vl:
            blocks += [("h", "Verleih / zugemietete Technik"),
                       ("table", [12.0, 60.0, 46.0, 26.0, 26.0],
                        [["[x]" if v.get("done") else "[  ]", v["gegenstand"], v.get("verleiher", ""),
                          v.get("abholung", ""), v.get("rueckgabe", "")] for v in vl],
                        ["", "Gegenstand", "Verleiher", "Abholung", "Rückgabe"])]
    if "fotos" in teile:
        fotos = [db.data_dir / r for r in ex.get("loc_fotos") or [] if (db.data_dir / r).exists()]
        if fotos:
            blocks += [("h", f"Fotos der Location ({len(fotos)})"), ("images", fotos)]
    if "packliste" in teile:
        try:
            pack = json.loads(j["packliste"] or "[]")
        except ValueError:
            pack = []
        if pack:
            blocks += [("h", f"Packliste ({len(pack)})"),
                       ("table", [12.0, 158.0], [["[x]" if p.get("done") else "[  ]", p.get("text", "")]
                                                 for p in pack])]
    if "dokumente" in teile:
        docs = db.job_documents(jid)
        if docs:
            blocks += [("h", "Angebote & Rechnungen"),
                       ("table", [30.0, 40.0, 30.0, 35.0, 35.0],
                        [[d["typ"], d["nummer"] or "Entwurf", iso_to_de(d["datum"]), eur(db.document_total(d["id"])),
                          db.effective_status(d)] for d in docs], ["Typ", "Nummer", "Datum", "Betrag", "Status"])]
    if "auswertung" in teile:
        s = db.job_summary(jid)
        blocks += [("h", "Auswertung"), ("table", [110.0, 60.0],
                                         [["Angeboten", eur(s["angebot"])], ["Einnahmen", eur(s["einnahmen"])],
                                          ["Ausgaben", eur(s["ausgaben"])], ["Fahrtkosten", eur(s["fahrten"])],
                                          ["Noch offen", eur(s["offen"])], ["Gewinn", eur(s["gewinn"])]])]
    if "notizen" in teile and (j["notiz"] or "").strip():
        blocks += [("h", "Notizen"), ("p", j["notiz"])]
    if not blocks:
        blocks.append(("p", "Für diesen Auftrag sind in den gewählten Bereichen noch keine Angaben vorhanden."))
    name = re.sub(r'[\\/:*?"<>|]+', "", j["titel"] or "Auftrag").strip() or "Auftrag"
    out = db.data_dir / "Auftragsmappen" / f"Auftragsmappe {name}.pdf"
    sub = " · ".join(x for x in (db.contact_label(c) if c else "", iso_to_de(j["datum"]) if j["datum"] else "",
                                 j["ort"] or "") if x)
    return render_text_pdf(db, f"Auftragsmappe – {j['titel'] or 'Auftrag'}", blocks, out, sub)
