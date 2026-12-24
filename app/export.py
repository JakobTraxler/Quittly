"""Exporte: Excel, PDF-Bericht, Belege als ZIP."""
import zipfile
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

from . import theme as T
from .core import eur, iso_to_de


def _contacts(db):
    return {r["id"]: db.contact_label(r) for r in db.contacts()}


def _sheet_equipment(db, wb, eq, year, fill, font):
    """Anlagenverzeichnis (Restwert zum Ende des Jahres)."""
    if not eq:
        return
    money = '#,##0.00 "€"'
    w = wb.create_sheet("Equipment")
    w.append(["Bezeichnung", "Kaufdatum", "Anschaffung", "Nutzungsdauer", f"Abschreibung {year}" if year else "Abschreibung",
              "Restwert", "Verkauft am", "Verkaufspreis", "Seriennummer", "Notiz", "Garantie bis"])
    for c in w[1]:
        c.fill, c.font = fill, font
    for e in eq:
        plan = db.afa_plan(e) if e["booking_id"] else {}
        w.append([e["name"], iso_to_de(e["kaufdatum"]), db.eq_preis(e), e["nutzungsdauer"],
                  plan.get(int(year), 0.0) if year else sum(plan.values()),
                  db.restwert(e, year) if e["booking_id"] else e["preis"],
                  iso_to_de(e["ausgeschieden_am"]) if e["ausgeschieden_am"] else "", e["verkaufspreis"] or None,
                  e["seriennummer"], e["notiz"] or ("nur Inventar, nicht abgesetzt" if not e["booking_id"] else ""),
                  iso_to_de(e["garantie_bis"]) if e["garantie_bis"] else ""])
        for col in (3, 5, 6, 8):
            w.cell(w.max_row, col).number_format = money
    for col, width in zip("ABCDEFGHIJK", (40, 12, 14, 14, 18, 14, 12, 14, 20, 40, 13)):
        w.column_dimensions[col].width = width
    w.freeze_panes = "A2"


def _sheet_trips(db, wb, trips, fill, font):
    if not trips:
        return
    money = '#,##0.00 "€"'
    w = wb.create_sheet("Fahrtenbuch")
    geld = db.km_geld(trips)
    w.append(["Datum", "Zweck", "Von", "Nach", "km gesamt", "€/km", "Betrag"])
    for c in w[1]:
        c.fill, c.font = fill, font
    for t in sorted(trips, key=lambda t: t["datum"]):
        w.append([iso_to_de(t["datum"]), t["zweck"], t["start"], t["ziel"], db.trip_km(t), t["satz"], geld[t["id"]]])
        w.cell(w.max_row, 7).number_format = money
    n = w.max_row
    w.append(["", "Summe", "", "", f"=SUM(E2:E{n})", "", f"=SUM(G2:G{n})"])
    w.cell(w.max_row, 7).number_format = money
    from openpyxl.styles import Font
    for c in w[w.max_row]:
        c.font = Font(bold=True)
    for col, width in zip("ABCDEFG", (12, 40, 30, 30, 12, 8, 14)):
        w.column_dimensions[col].width = width
    w.freeze_panes = "A2"


def export_excel(db, year, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    titel = f"Jahr {year}" if year else "Gesamt"
    s = db.summary(year)
    names = _contacts(db)
    wb = Workbook()
    head_fill = PatternFill("solid", fgColor=T.accent().lstrip("#"))
    head_font = Font(bold=True, color="FFFFFF")
    money = '#,##0.00 "€"'

    ws = wb.active
    ws.title = "Übersicht"
    ws.append([f"Quittly – {titel}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    for label, v in (("Einnahmen", s["einnahmen"]), ("Ausgaben (steuerlich)", s["ausgaben"]),
                     ("Gewinn", s["gewinn"]), ("Offene Rechnungen", s["offen"])):
        ws.append([label, v])
        ws.cell(ws.max_row, 2).number_format = money
    ws.append([])
    ws.append(["Art", "Kategorie", "Kennzahl E1a", "Summe"])
    for c in ws[ws.max_row]:
        c.fill, c.font = head_fill, head_font
    for (art, name, kz), v in sorted(s["per_cat"].items()):
        ws.append(["Einnahme" if art == "E" else "Ausgabe", name, kz, v])
        ws.cell(ws.max_row, 4).number_format = money
    if not year:
        ws.append([])
        ws.append(["Jahr", "Einnahmen", "Ausgaben", "Gewinn"])
        for c in ws[ws.max_row]:
            c.fill, c.font = head_fill, head_font
        for y, (e, a) in sorted(s["per_year"].items()):
            ws.append([y, e, a, e - a])
            for col in (2, 3, 4):
                ws.cell(ws.max_row, col).number_format = money
    ws.append([])
    ws.append(["Hinweis: Kennzahlen vor der Übernahme mit der aktuellen E1a-Ausfüllhilfe abgleichen."])
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 46
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 16

    for art, title in (("E", "Einnahmen"), ("A", "Ausgaben")):
        w = wb.create_sheet(title)
        hdr = ["Datum", "Beschreibung", "Kontakt", "Kategorie", "KZ", "Zahlungsart", "Betrag"]
        if art == "A":
            hdr += ["Privatanteil %", "Steuerlich"]
        hdr += ["Belege", "Notiz"]
        w.append(hdr)
        for c in w[1]:
            c.fill, c.font = head_fill, head_font
        for r in sorted(db.bookings(art=art, year=year), key=lambda r: r["datum"]):
            row = [iso_to_de(r["datum"]), r["beschreibung"], names.get(r["contact_id"], ""),
                   r["kat_name"] or "", r["kat_kz"] or "", db.zahlungsart_text(r), r["betrag"]]
            if art == "A":
                row += [r["privatanteil"] or 0, db.steuerlich(r)]
            row += [", ".join(Path(a["pfad"]).name for a in db.attachments(r["id"])), r["notiz"]]
            w.append(row)
            w.cell(w.max_row, 7).number_format = money
            if art == "A":
                w.cell(w.max_row, 9).number_format = money
        w.append([])
        w.append(["", "Summe", "", "", "", "", f"=SUM(G2:G{w.max_row - 1})"])
        w.cell(w.max_row, 7).number_format = money
        w.cell(w.max_row, 7).font = Font(bold=True)
        if art == "A":
            w.cell(w.max_row, 9).value = f"=SUM(I2:I{w.max_row - 2})"
            w.cell(w.max_row, 9).number_format = money
            w.cell(w.max_row, 9).font = Font(bold=True)
        for i, width in enumerate([12, 40, 28, 34, 8, 12, 14, 14, 14, 40, 40][:len(hdr)], 1):
            w.column_dimensions[get_column_letter(i)].width = width
        w.freeze_panes = "A2"
        for row in w.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(vertical="top")
    _sheet_equipment(db, wb, db.equipment(), year, head_fill, head_font)
    _sheet_trips(db, wb, db.trips(year), head_fill, head_font)
    wb.save(path)


def export_pdf(db, year, path):
    titel = f"Jahr {year}" if year else "Gesamt"
    s = db.summary(year)
    names = _contacts(db)
    own = db.own_contact()
    css = """
    body { font-family: 'Jost'; font-size: 9pt; }
    h1 { color: #E74011; font-size: 16pt; margin: 0; }
    h2 { font-size: 11pt; margin-top: 14px; border-bottom: 1px solid #999; }
    table { border-collapse: collapse; width: 100%; }
    th { background: #E74011; color: white; padding: 3px; text-align: left; }
    td { padding: 2px 3px; border-bottom: 1px solid #ddd; }
    .r { text-align: right; }
    """.replace("#E74011", T.accent())
    h = [f"<html><head><style>{css}</style></head><body>",
         f"<h1>Einnahmen-Ausgaben-Rechnung – {titel}</h1>",
         f"<p>{escape(own['name'])}, {escape(own['strasse'])}, {escape(own['plz'])} {escape(own['ort'])}</p>",
         "<table>"]
    for label, v in (("Einnahmen", s["einnahmen"]), ("Ausgaben (steuerlich)", s["ausgaben"]),
                     ("Gewinn", s["gewinn"])):
        h.append(f"<tr><td><b>{label}</b></td><td class='r'><b>{eur(v)}</b></td></tr>")
    h.append("</table><h2>Nach Kategorien (Kennzahlen E1a)</h2><table>"
             "<tr><th>Art</th><th>Kategorie</th><th>KZ</th><th class='r'>Summe</th></tr>")
    for (art, name, kz), v in sorted(s["per_cat"].items()):
        h.append(f"<tr><td>{'Einnahme' if art == 'E' else 'Ausgabe'}</td><td>{escape(name)}</td>"
                 f"<td>{kz}</td><td class='r'>{eur(v)}</td></tr>")
    h.append("</table>")
    if not year:
        h.append("<h2>Nach Jahren</h2><table><tr><th>Jahr</th><th class='r'>Einnahmen</th>"
                 "<th class='r'>Ausgaben</th><th class='r'>Gewinn</th></tr>")
        for y, (e, a) in sorted(s["per_year"].items()):
            h.append(f"<tr><td>{y}</td><td class='r'>{eur(e)}</td><td class='r'>{eur(a)}</td>"
                     f"<td class='r'>{eur(e - a)}</td></tr>")
        h.append("</table>")
    # Summen je Kennzahl (für die Beilage E1a)
    kz = {}
    for (art, name, k), v in s["per_cat"].items():
        if k and k != "–":
            kz.setdefault((art, k), 0.0)
            kz[(art, k)] += v
    h.append("<h2>Summen je Kennzahl (Beilage E1a)</h2><table><tr><th>Art</th><th>Kennzahl</th>"
             "<th class='r'>Betrag</th></tr>")
    for (art, k), v in sorted(kz.items()):
        h.append(f"<tr><td>{'Einnahmen' if art == 'E' else 'Ausgaben'}</td><td>{k}</td><td class='r'>{eur(v)}</td></tr>")
    h.append("</table>")
    # Anlagenverzeichnis
    eq = [e for e in db.equipment() if e["booking_id"]]
    if eq:
        y = year or 0
        h.append("<h2>Anlagenverzeichnis / Equipment</h2><table><tr><th>Bezeichnung</th><th>Kauf</th>"
                 "<th class='r'>Anschaffung</th><th>Behandlung</th><th class='r'>AfA im Jahr</th>"
                 "<th class='r'>Restwert</th></tr>")
        for e in eq:
            plan = db.afa_plan(e)
            art = "GWG sofort" if db.is_gwg(e) else f"AfA {e['nutzungsdauer']} J."
            afa = plan.get(y, 0) if year else sum(plan.values())
            rw = db.restwert(e, year) if year else db.restwert(e)
            h.append(f"<tr><td>{escape(e['name'])}{' (ausgeschieden)' if e['ausgeschieden_am'] else ''}</td>"
                     f"<td>{iso_to_de(e['kaufdatum'])}</td><td class='r'>{eur(db.eq_preis(e))}</td><td>{art}</td>"
                     f"<td class='r'>{eur(afa)}</td><td class='r'>{eur(rw)}</td></tr>")
        h.append("</table>")
    # Fahrtenbuch
    trips = db.trips(year)
    if trips:
        geld = db.km_geld(trips)
        h.append("<h2>Fahrtenbuch</h2><table><tr><th>Datum</th><th>Zweck</th><th>Strecke</th>"
                 "<th class='r'>km</th><th class='r'>Betrag</th></tr>")
        for t in sorted(trips, key=lambda t: t["datum"]):
            h.append(f"<tr><td>{iso_to_de(t['datum'])}</td><td>{escape(t['zweck'] or '')}</td>"
                     f"<td>{escape(t['start'] or '')} → {escape(t['ziel'] or '')}{' (H+R)' if t['hin_zurueck'] else ''}</td>"
                     f"<td class='r'>{db.trip_km(t):.1f}</td><td class='r'>{eur(geld[t['id']])}</td></tr>")
        h.append(f"<tr><td colspan='3'><b>Summe</b></td><td class='r'><b>{sum(db.trip_km(t) for t in trips):.1f}</b></td>"
                 f"<td class='r'><b>{eur(sum(geld.values()))}</b></td></tr></table>")
    for art, title in (("E", "Einnahmen"), ("A", "Ausgaben")):
        h.append(f"<h2>{title}</h2><table><tr><th>Datum</th><th>Beschreibung</th><th>Kontakt</th>"
                 "<th>Kategorie</th><th class='r'>Betrag</th></tr>")
        for r in sorted(db.bookings(art=art, year=year), key=lambda r: r["datum"]):
            betrag = eur(db.steuerlich(r))
            if art == "A" and r["privatanteil"]:
                betrag += f" ({int(r['privatanteil'])} % privat)"
            h.append(f"<tr><td>{iso_to_de(r['datum'])}</td><td>{escape(r['beschreibung'] or '')}</td>"
                     f"<td>{escape(names.get(r['contact_id'], ''))}</td><td>{escape(r['kat_name'] or '')}</td>"
                     f"<td class='r'>{betrag}</td></tr>")
        h.append("</table>")
    h.append("<p style='color:#777'>Kennzahlen vor der Übernahme mit der aktuellen E1a-Ausfüllhilfe abgleichen.</p>")
    h.append("</body></html>")
    doc = QTextDocument()
    doc.setHtml("".join(h))
    w = QPdfWriter(str(path))
    w.setResolution(300)
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(15, 15, 15, 15)))
    doc.print_(w)


def export_belege_zip(db, year, path, von=None, bis=None):
    """Alle Belege + Rechnungs-PDFs eines Jahres bzw. eines Zeitraums (von/bis)."""
    n, names = 0, set()
    rows = db.period_summary(von, bis)["rows"] if von else db.bookings(year=year)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rows:
            for a in db.attachments(r["id"]):
                f = db.data_dir / a["pfad"]
                if f.exists() and a["pfad"] not in names:
                    z.write(f, a["pfad"])
                    names.add(a["pfad"])
                    n += 1
        for d in db.documents():
            dat = d["datum"] or ""
            if d["pdf_pfad"] and (von <= dat <= bis if von else (not year or dat.startswith(str(year)))):
                f = db.data_dir / d["pdf_pfad"]
                if f.exists() and d["pdf_pfad"] not in names:
                    z.write(f, d["pdf_pfad"])
                    names.add(d["pdf_pfad"])
                    n += 1
    return n


# ====================================================================== Zeitraum, E1a, Steuerberater
E1A_KZ = {
    "9040": "Erlöse (Waren/Leistungen)", "9050": "Erlöse lt. Mitteilung § 109a", "9060": "Anlagenerlöse / Entnahmen",
    "9090": "Übrige Erträge", "9100": "Waren, Roh- und Hilfsstoffe", "9110": "Fremdpersonal und Fremdleistungen",
    "9120": "Personalaufwand (eigenes Personal)", "9130": "Abschreibungen inkl. GWG", "9150": "Instandhaltung Gebäude",
    "9160": "Reise- und Fahrtspesen inkl. Kilometergeld", "9170": "Tatsächliche Kfz-Kosten",
    "9180": "Miet- und Pachtaufwand, Leasing", "9190": "Provisionen an Dritte, Lizenzgebühren",
    "9200": "Werbe- und Repräsentationsaufwand", "9210": "Buchwert abgegangener Anlagen", "9220": "Zinsen und ähnliche Aufwendungen",
    "9225": "Eigene Pflichtversicherungsbeiträge (SVS)", "9230": "Übrige Betriebsausgaben",
}
E1A_REIHENFOLGE = ["9040", "9050", "9060", "9090", "9100", "9110", "9120", "9130", "9150", "9160", "9170", "9180",
                   "9190", "9200", "9210", "9220", "9225", "9230"]


def _de(iso):
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}"


def zeitraum_text(von, bis):
    return f"{_de(von)} – {_de(bis)}"


def export_eur_pdf(db, von, bis, path):
    from .pdf_rechnung import render_text_pdf
    s = db.period_summary(von, bis)
    blocks = [("h", "Ergebnis"),
              ("table", [110.0, 60.0], [["Einnahmen", eur(s["einnahmen"])], ["Ausgaben", eur(s["ausgaben"])],
                                        ["Gewinn / Verlust", eur(s["gewinn"])]])]
    for art, title in (("E", "Einnahmen nach Kategorie"), ("A", "Ausgaben nach Kategorie")):
        rows = sorted([(name, kz, v) for (a, name, kz), v in s["per_cat"].items() if a == art and abs(v) > 0.004],
                      key=lambda x: -x[2])
        if rows:
            blocks += [("h", title), ("table", [100.0, 25.0, 45.0],
                                      [[n, kz or "", eur(v)] for n, kz, v in rows], ["Kategorie", "KZ E1a", "Summe"])]
    names = _contacts(db)
    detail = [[_de(r["datum"]), f"{r['beschreibung']}" + (f" ({names.get(r['contact_id'])})" if names.get(r["contact_id"])
                                                         else ""),
               ("+" if r["art"] == "E" else "−") + eur(r["betrag"])]
              for r in sorted(s["rows"], key=lambda r: r["datum"])]
    if detail:
        blocks += [("h", "Alle Buchungen"), ("table", [24.0, 116.0, 30.0], detail, ["Datum", "Beschreibung", "Betrag"])]
    own = db.own_contact()
    sub = f"{db.firm_name(own) or own['name']} · Zeitraum {zeitraum_text(von, bis)}"
    return render_text_pdf(db, "Einnahmen-Ausgaben-Rechnung", blocks, path, sub)


def export_eur_excel(db, von, bis, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    s = db.period_summary(von, bis)
    names = _contacts(db)
    wb = Workbook()
    fill = PatternFill("solid", fgColor=T.accent().lstrip("#"))
    hf = Font(bold=True, color="FFFFFF")
    money = '#,##0.00 "€"'
    ws = wb.active
    ws.title = "E-A-Rechnung"
    ws.append([f"Einnahmen-Ausgaben-Rechnung {zeitraum_text(von, bis)}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    for label, v in (("Einnahmen", s["einnahmen"]), ("Ausgaben", s["ausgaben"]), ("Gewinn / Verlust", s["gewinn"])):
        ws.append([label, v])
        ws.cell(ws.max_row, 2).number_format = money
    ws.append([])
    ws.append(["Art", "Kategorie", "Kennzahl E1a", "Summe"])
    for c in range(1, 5):
        ws.cell(ws.max_row, c).fill, ws.cell(ws.max_row, c).font = fill, hf
    for (art, name, kz), v in sorted(s["per_cat"].items(), key=lambda x: (x[0][0] != "E", -x[1])):
        if abs(v) > 0.004:
            ws.append(["Einnahme" if art == "E" else "Ausgabe", name, kz, v])
            ws.cell(ws.max_row, 4).number_format = money
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 48
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 16
    w2 = wb.create_sheet("Buchungen")
    w2.append(["Datum", "Art", "Beschreibung", "Kontakt", "Kategorie", "KZ", "Betrag", "Privatanteil %", "Belege",
               "Zahlungsart", "Notiz"])
    for c in range(1, 12):
        w2.cell(1, c).fill, w2.cell(1, c).font = fill, hf
    for r in sorted(s["rows"], key=lambda r: r["datum"]):
        w2.append([_de(r["datum"]), "Einnahme" if r["art"] == "E" else "Ausgabe", r["beschreibung"],
                   names.get(r["contact_id"], ""), r["kat_name"] or "", r["kat_kz"] or "",
                   r["betrag"] if r["art"] == "E" else -r["betrag"], r["privatanteil"] or 0, r["n_belege"],
                   db.zahlungsart_text(r), r["notiz"] or ""])
        w2.cell(w2.max_row, 7).number_format = money
    for col, w in zip("ABCDEFGHIJK", (12, 10, 46, 26, 34, 8, 14, 14, 8, 12, 50)):
        w2.column_dimensions[col].width = w
    w2.freeze_panes = "A2"
    jahr = int(bis[:4])
    _sheet_equipment(db, wb, [e for e in db.equipment() if (e["kaufdatum"] or "") <= bis], jahr, fill, hf)
    _sheet_trips(db, wb, [t for t in db.trips() if von <= t["datum"] <= bis], fill, hf)
    wb.save(path)
    return path


def export_e1a_pdf(db, von, bis, path):
    from .pdf_rechnung import render_text_pdf
    r = db.e1a(von, bis)
    kz, s = r["kz"], r["summary"]
    rows = []
    for k in E1A_REIHENFOLGE + sorted(x for x in kz if x not in E1A_REIHENFOLGE):
        if k in kz and abs(kz[k]) > 0.004 or k == "9040":
            rows.append([f"KZ {k}", E1A_KZ.get(k, ""), eur(kz.get(k, 0.0))])
    blocks = [("p", "Diese Seite hilft beim Ausfüllen der Beilage E1a in FinanzOnline: Trag die Beträge bei den "
                    "jeweiligen Kennzahlen ein. Beträge ohne Vorzeichen eingeben (nur negative Werte mit „-“). "
                    "KZ 9040 ist ein Pflichtfeld – gegebenenfalls „0“ eintragen."),
              ("h", "Kennzahlen"), ("table", [24.0, 106.0, 40.0], rows, ["Kennzahl", "Bezeichnung", "Betrag"]),
              ("h", "Ergebnis"),
              ("table", [130.0, 40.0], [["Summe Betriebseinnahmen", eur(s["einnahmen"])],
                                        ["Summe Betriebsausgaben", eur(s["ausgaben"])],
                                        ["Gewinn / Verlust (vor Gewinnfreibetrag)", eur(s["gewinn"])]])]
    if r["unzugeordnet"]:
        summe = sum(v for _a, v in r["unzugeordnet"])
        blocks.append(("p", f"Achtung: Buchungen über {eur(summe)} haben noch keine Kategorie und sind vorläufig bei "
                            "KZ 9090 (Einnahmen) bzw. 9230 (Ausgaben) eingerechnet. Bitte in Quittly zuordnen."))
    svs = kz.get("9225", 0.0)
    blocks += [("h", "Zum Vergleich: Kleinunternehmerpauschalierung"),
               ("p", "Statt der tatsächlichen Ausgaben kann ein Kleinunternehmer Pauschalen absetzen (45 % der "
                     "Einnahmen, höchstens 24.750 €; bei Dienstleistungsbetrieben 20 %, höchstens 11.000 €) – dazu kommen Sozialversicherungsbeiträge. "
                     "Welcher Satz für dich gilt und ob sich das lohnt, klär bitte mit FinanzOnline-Hilfe, WKO oder "
                     "Steuerberatung."),
               ("table", [130.0, 40.0],
                [["Gewinn bei 20 % Pauschale (Dienstleistung)", eur(s["einnahmen"] - min(s["einnahmen"] * 0.2, 11000) - svs)],
                 ["Gewinn bei 45 % Pauschale", eur(s["einnahmen"] - min(s["einnahmen"] * 0.45, 24750) - svs)],
                 ["Gewinn mit tatsächlichen Ausgaben (oben)", eur(s["gewinn"])]]),
               ("p", "Ausfüllhilfe aus Quittly – ersetzt keine Steuerberatung. Bitte die Werte vor dem Absenden "
                     "prüfen.")]
    own = db.own_contact()
    sub = f"{db.firm_name(own) or own['name']} · Zeitraum {zeitraum_text(von, bis)}"
    return render_text_pdf(db, "Steuererklärung – Beilage E1a", blocks, path, sub)


def export_steuerberater_zip(db, von, bis, path):
    """Alles für die Steuerberatung in einer ZIP: Übersicht (Excel + PDF), E1a-Hilfe, Belege und Rechnungen."""
    import re
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="quittly_stb_"))
    tag = f"{von}_bis_{bis}"
    n = 0
    s = db.period_summary(von, bis)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for fn, f in ((f"Einnahmen-Ausgaben_{tag}.xlsx", export_eur_excel),
                      (f"Einnahmen-Ausgaben_{tag}.pdf", export_eur_pdf),
                      (f"E1a-Ausfuellhilfe_{tag}.pdf", export_e1a_pdf)):
            f(db, von, bis, tmp / fn)
            z.write(tmp / fn, fn)
        for r in sorted(s["rows"], key=lambda r: r["datum"]):
            for i, a in enumerate(db.attachments(r["id"])):
                f = db.data_dir / a["pfad"]
                if not f.exists():
                    continue
                desc = re.sub(r"[^\w\-]+", "_", (r["beschreibung"] or "")[:40]).strip("_")
                betrag = f"{r['betrag']:.2f}".replace(".", ",")
                name = f"{r['datum']}_{'Einnahme' if r['art'] == 'E' else 'Ausgabe'}_{desc}_{betrag}EUR" \
                       f"{'_' + str(i + 1) if i else ''}{f.suffix.lower()}"
                z.write(f, f"Belege/{name}")
                n += 1
        for d in db.documents():
            if d["pdf_pfad"] and von <= (d["datum"] or "") <= bis and d["typ"] == "Rechnung":
                f = db.data_dir / d["pdf_pfad"]
                if f.exists():
                    z.write(f, f"Ausgangsrechnungen/{f.name}")
                    n += 1
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    return n


# ---------------------------------------------------------------- Privatmodus: Steuer-Exporte nie mit Privatem
def _business_only(fn):
    import functools

    @functools.wraps(fn)
    def wrap(db, *a, **k):
        with db.only_business():
            return fn(db, *a, **k)
    return wrap


for _n in ("export_excel", "export_pdf", "export_belege_zip", "export_eur_pdf", "export_eur_excel", "export_e1a_pdf",
           "export_steuerberater_zip"):
    globals()[_n] = _business_only(globals()[_n])
