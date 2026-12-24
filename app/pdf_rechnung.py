"""Rechnungs-/Angebots-PDF im Layout der bisherigen sevdesk-Rechnung (A4, Schrift Jost)."""
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPageLayout,
                           QPageSize, QPainter, QPdfWriter, QPen)

from .core import eur, iso_to_de, summe, zeile

ASSETS = Path(__file__).parent / "assets"
BLACK = QColor("#000000")
GREY = QColor("#6b7280")
DARK = QColor("#1f2937")
SERIF = "Georgia"

# Gestaltungs-Stile der Vorlagen („klassisch“ = bisheriges sevdesk-Layout, unverändert)
STILE = [("klassisch", "Klassisch (wie sevdesk)"), ("modern", "Modern"), ("minimal", "Minimal"),
         ("elegant", "Elegant"), ("kraeftig", "Kräftig (Farbbalken)"), ("kompakt", "Kompakt")]


def _mix(c, t, other="#ffffff"):
    a, b = QColor(c), QColor(other)
    return QColor(round(a.red() * t + b.red() * (1 - t)), round(a.green() * t + b.green() * (1 - t)),
                  round(a.blue() * t + b.blue() * (1 - t)))
RES = 1200
FAMILY = "Jost"


def load_fonts():
    global FAMILY
    for f in (ASSETS / "fonts").glob("*.ttf"):
        fid = QFontDatabase.addApplicationFont(str(f))
        fams = QFontDatabase.applicationFontFamilies(fid)
        if fams:
            FAMILY = fams[0]


def mm(v):
    return v * RES / 25.4


def menge_fmt(v):
    return eur(v, zeichen=False)


def geld(v):
    return eur(v, zeichen=False) + " EUR"


SOFORT = "Der Rechnungsbetrag ist sofort nach Erhalt ohne Abzüge fällig."


def payment_text(tpl, datum, faellig):
    """Zahlungsabsätze laut Vorlage (durch Leerzeilen getrennt). Ohne Fälligkeitsdatum heißt es „sofort fällig“."""
    import re
    from datetime import date
    bed = (tpl.get("zahlungsbedingungen") or "").replace("\\n", "\n").strip()
    hin = (tpl.get("zahlungshinweis") or "").replace("\\n", "\n").strip()
    tage = None
    if faellig and datum:
        try:
            tage = (date.fromisoformat(faellig[:10]) - date.fromisoformat(datum[:10])).days
        except ValueError:
            pass
    if not faellig or (tage is not None and tage <= 0):
        if "{tage}" in bed or "{faellig}" in bed:
            vorne = "Zahlungsbedingungen: " if bed.lower().startswith("zahlungsbedingungen:") else ""
            bed = vorne + SOFORT
    if not faellig:                                # Sätze mit dem Datum weglassen, der Rest bleibt
        zeilen = []
        for z in hin.split("\n"):
            if "{faellig}" in z:
                z = " ".join(x for x in re.split(r"(?<=[.!?])\s+", z) if "{faellig}" not in x)
            if z.strip():
                zeilen.append(z)
        hin = "\n".join(zeilen)
    datum_de = iso_to_de(faellig) if faellig else ""
    out = [t.replace("{tage}", str(max(tage if tage is not None else int(tpl.get("tage") or 0), 0)))
           .replace("{faellig}", datum_de) for t in (bed, hin)]
    return "\n\n".join(t for t in out if t.strip())


def _gesamt(doc, items):
    """Rechnungssumme. Vor 0.18 fertiggestellte Rechnungen behalten ihre damalige Summe (summe_fix)."""
    try:
        if doc["summe_fix"] is not None:
            return doc["summe_fix"]
    except (KeyError, IndexError, TypeError):
        pass
    return summe(items)


class _Layout:
    BOTTOM = 258.0      # unterhalb davon beginnt der Fußbereich
    TOP_NEXT = 30.0     # Startposition auf Folgeseiten

    def __init__(self, db, doc, items, writer, painter=None):
        self.db, self.doc, self.items = db, doc, items
        self.w = writer
        self.p = painter
        self.page = 1
        self.pages = 1
        self.own = db.own_contact()
        self.is_re = doc["typ"] == "Rechnung"
        keys = doc.keys() if hasattr(doc, "keys") else []
        self.tpl = doc["_tpl"] if "_tpl" in keys else db.template(doc["vorlage_id"] if "vorlage_id" in keys else None,
                                                                    doc["typ"])
        ak = (self.tpl.get("akzent") or "#E74011").strip()
        if ak.lower() == "programm":
            from . import theme
            ak = theme.accent()
        self.accent = QColor(ak) if QColor(ak).isValid() else QColor("#E74011")
        self.stil = (self.tpl.get("stil") or "klassisch").lower()
        if self.stil not in dict(STILE):
            self.stil = "klassisch"
        self.tint = _mix(self.accent, 0.10)
        self.cols = (145.0, 170.0)   # rechte Kanten Menge / Einzelpreis (werden in render() berechnet)

    # ---------------------------------------------------------- Zeichnen
    def font(self, size, bold=False, spacing=0.0, family=None):
        f = QFont(family or FAMILY)
        f.setPointSizeF(size)
        f.setBold(bold)
        if spacing:
            f.setLetterSpacing(QFont.PercentageSpacing, 100 + spacing)
        f.setHintingPreference(QFont.PreferNoHinting)
        return f

    def width(self, s, size, bold=False, spacing=0.0, family=None):
        return QFontMetricsF(self.font(size, bold, spacing, family), self.w).horizontalAdvance(s) * 25.4 / RES

    def wrap(self, s, size, width_mm, bold=False):
        """Bricht Text in Zeilen um (Wortgrenzen, notfalls nach Bindestrich)."""
        out = []
        for para in (s or "").split("\n"):
            words = para.replace("-", "-\u0000").split(" ")
            tokens = []
            for w in words:
                parts = w.split("\u0000")
                tokens.extend([(pp, i == len(parts) - 1) for i, pp in enumerate(parts)])
            line = ""
            for tok, space_after in tokens:
                cand = line + tok
                if line and self.width(cand.rstrip(), size, bold) > width_mm:
                    out.append(line.rstrip())
                    line = tok
                else:
                    line = cand
                if space_after:
                    line += " "
            out.append(line.rstrip())
        return out

    def text(self, x, y, s, size, bold=False, color=BLACK, align="left", spacing=0.0, family=None):
        if not self.p:
            return
        self.p.setFont(self.font(size, bold, spacing, family))
        vor = self.doc["nummer_vorschau"] if self.doc and "nummer_vorschau" in self.doc.keys() else None
        if vor and vor in s:                       # voraussichtliche Nummer (nur Vorschau): grau
            color = QColor("#9ca3af")
        self.p.setPen(color)
        if align == "right":
            r = QRectF(mm(x - 150), mm(y), mm(150), mm(20))
            self.p.drawText(r, Qt.AlignRight | Qt.AlignTop, s)
        elif align == "center":
            r = QRectF(mm(x - 100), mm(y), mm(200), mm(20))
            self.p.drawText(r, Qt.AlignHCenter | Qt.AlignTop, s)
        else:
            r = QRectF(mm(x), mm(y), mm(190), mm(20))
            self.p.drawText(r, Qt.AlignLeft | Qt.AlignTop, s)

    def hline(self, x0, x1, y, width=0.2, color=QColor("#000000")):
        if not self.p:
            return
        self.p.setPen(QPen(color, mm(width)))
        self.p.drawLine(mm(x0), mm(y), mm(x1), mm(y))

    def rect(self, x, y, w, h, color, radius=0.0, border=None):
        if not self.p:
            return
        self.p.save()
        self.p.setRenderHint(QPainter.Antialiasing)
        self.p.setPen(QPen(border, mm(0.25)) if border else Qt.NoPen)
        self.p.setBrush(color if color else Qt.NoBrush)
        if radius:
            self.p.drawRoundedRect(QRectF(mm(x), mm(y), mm(w), mm(h)), mm(radius), mm(radius))
        else:
            self.p.drawRect(QRectF(mm(x), mm(y), mm(w), mm(h)))
        self.p.restore()

    def logo(self, right=None, left=None, cx=None, y_mid=23.8, max_h=14.0):
        if not self.p:
            return
        logo_path = self.db.resolve(self.tpl.get("logo_pfad")) or self.db.resolve(self.db.setting("logo_pfad"))
        img = QImage(str(logo_path)) if logo_path else QImage()
        if img.isNull():
            return
        w = float(self.tpl.get("logo_breite") or 17.6)
        h = w * img.height() / img.width()
        if h > max_h:
            h = max_h
            w = h * img.width() / img.height()
        x = (right - w) if right is not None else (left if left is not None else cx - w / 2)
        self.p.drawImage(QRectF(mm(x), mm(y_mid - h / 2), mm(w), mm(h)), img)

    def doc_word(self):
        return self.tpl.get("titel") or ("Rechnung" if self.is_re else "Angebot")

    # ---------------------------------------------------------- Seiten
    def gesamt(self):
        return _gesamt(self.doc, self.items)

    def new_page(self):
        self.footer()
        if self.p:
            self.w.newPage()
        self.page += 1

    def _owner_label(self):
        try:
            rf = (self.own["rechtsform"] or "").strip()
        except (IndexError, KeyError):
            rf = ""
        if rf in ("GmbH", "FlexCo", "GmbH & Co KG", "AG"):
            return "Geschäftsführung:"
        if rf == "Verein":
            return "Obmann/Obfrau:"
        return "Inhaber/-in:"

    def footer(self):
        if self.stil != "klassisch":
            return self.footer_styled()
        o = self.own
        name = self.db.firm_name(o) or o["name"]
        cols = [
            [name, o["strasse"], f"{o['plz']} {o['ort']}".strip(), o["land"]],
            [f"Tel.: {o['telefon']}" if o["telefon"] else "", f"E-Mail: {o['email']}" if o["email"] else ""],
            ([f"USt.-ID: {o['uid']}"] if o["uid"] else []) +
            [f"Steuer-Nr.: {o['steuernummer']}" if o["steuernummer"] else "", self._owner_label(), o["name"]]
            + ([f"GISA-Zahl: {o['gisa']}"] if o["gisa"] else []),
            [f"Bank: {o['bank']}" if o["bank"] else "", f"IBAN: {o['iban']}" if o["iban"] else "",
             f"BIC: {o['bic']}" if o["bic"] else ""],
        ]
        for i, col in enumerate(cols):
            lines = []
            for l in col:
                if l:
                    lines += self.wrap(l, 7.5, 40.5)
            x = 20 + 43 * i
            for j, l in enumerate(lines):
                self.text(x, 283.4 - 3.87 * (len(lines) - 1 - j), l, 7.5, color=self.accent)
        self.text(202.1, 285.3, f"{self.page}/{self.pages}", 8.5, align="right")

    def fold_marks(self):
        self.hline(0, 4, 106.9, 0.4)
        self.hline(0, 7, 150.5, 0.4)
        self.hline(0, 4, 212.0, 0.4)

    def ensure(self, y, need, table_header=False):
        if y + need <= self.BOTTOM:
            return y
        self.new_page()
        y = self.TOP_NEXT
        if table_header:
            y = self.table_header(y)
        return y

    def table_header(self, y):
        if self.stil != "klassisch":
            return self.table_header_styled(y)
        self.text(20, y, "Beschreibung", 10)
        self.text(self.cols[0], y, "Menge", 10, align="right")
        self.text(self.cols[1], y, "Einzelpreis", 10, align="right")
        self.text(195.0, y, "Gesamtpreis", 10, align="right")
        self.hline(20, 195, y + 6.9)
        return y + 10.7

    # ---------------------------------------------------------- Inhalt
    def render(self):
        self.render_head()
        return self.render_body()

    def render_head(self, meta=None):
        if self.stil != "klassisch":
            return self.render_head_styled(meta)
        d, o = self.doc, self.own
        # Logo
        if self.p:
            logo_path = self.db.resolve(self.tpl.get("logo_pfad")) or self.db.resolve(self.db.setting("logo_pfad"))
            img = QImage(str(logo_path)) if logo_path else QImage()
            if not img.isNull():
                w = float(self.tpl.get("logo_breite") or 17.6)
                h = w * img.height() / img.width()
                if h > 14:
                    h = 14
                    w = h * img.width() / img.height()
                self.p.drawImage(QRectF(mm(191.6 - w), mm(23.8 - h / 2), mm(w), mm(h)), img)
        self.fold_marks()

        # Absenderzeile
        x = 21.0
        parts = [self.db.firm_name(o) or o["name"], o["strasse"], f"{o['plz']} {o['ort']}".strip()]
        parts = [pp for pp in parts if pp]
        for i, part in enumerate(parts):
            self.text(x, 48.0, part, 7.5)
            x += self.width(part, 7.5)
            if i < len(parts) - 1:
                x += 3.2
                self.text(x, 48.0, "/", 7.5)
                x += self.width("/", 7.5) + 3.2

        # Empfänger
        for i, line in enumerate((d["empfaenger"] or "").split("\n")[:7]):
            self.text(21.0, 56.9 + 4.93 * i, line, 10)

        # Meta-Block rechts
        nummer = d["nummer"] or "ENTWURF"
        if meta is not None:
            pass
        elif self.is_re:
            meta = [("Rechnungs-Nr.", nummer), ("Rechnungsdatum", iso_to_de(d["datum"])),
                    ("Lieferdatum", iso_to_de(d["lieferdatum"]))]
        else:
            meta = [("Angebots-Nr.", nummer), ("Angebotsdatum", iso_to_de(d["datum"])),
                    ("Gültig bis", iso_to_de(d["faellig"]))]
        meta = meta + [("Ihre Kundennummer", d["kundennummer"] or ""), ("Ihr Ansprechpartner", o["name"])]
        row = 0
        for label, val in meta:
            if not val:
                continue
            self.text(125.3, 48.7 + 5.22 * row, label, 7.5)
            self.text(160.7, 48.7 + 5.22 * row, val, 7.5)
            row += 1

    def render_body(self):
        d, o = self.doc, self.own
        nummer = d["nummer"] or "ENTWURF"
        # Titel, Anrede, Einleitung
        if self.stil == "klassisch":
            titel = f"{self.tpl.get('titel') or ('Rechnung' if self.is_re else 'Angebot')} Nr. " + nummer
            if d["betreff"]:
                titel += f" – {d['betreff']}"
            self.text(20.0, 105.6, titel, 14, spacing=8.2)
        else:
            self.title_styled(nummer, d["betreff"])
        y = 123.1
        if d["anrede"]:
            self.text(20.0, y, d["anrede"], 10)
            y += 8.8
        last = y - 5.3
        for line in self.wrap(d["einleitung"], 10, 175):
            self.text(20.0, y, line, 10)
            last = y
            y += 5.3
        y = max(last + 11.0, 140.0)

        # Spaltenbreiten an die längsten Beträge anpassen (sonst überlappen große Zahlen)
        def mtxt(it):
            if (it["einheit"] or "").lower() == "pauschal":
                return "pauschal"
            return menge_fmt(it["menge"]) + (f" {it['einheit']}" if it["einheit"] else "")
        w_ges = max([self.width("Gesamtpreis", 10)] + [self.width(geld(zeile(it["menge"], it["preis"])), 10) for it in self.items])
        w_ein = max([self.width("Einzelpreis", 10)] + [self.width(geld(it["preis"]), 10) for it in self.items])
        ein_r = 195.0 - max(w_ges, 18.6) - 6.4
        men_r = ein_r - max(w_ein, 16.3) - 8.2
        w_men = max([self.width("Menge", 10)] + [self.width(mtxt(it), 10) for it in self.items])
        self.cols = (men_r, ein_r)
        self.desc_w = max(men_r - w_men - 6 - 28.0, 50.0)

        # Positionen
        y = self.table_header(y)
        for i, it in enumerate(self.items):
            title_lines = self.wrap(it["beschreibung"], 10, self.desc_w)
            det_lines = self.wrap(it["details"], 10, self.desc_w) if it["details"] else []
            need = 4.6 * (len(title_lines) + len(det_lines))
            y = self.ensure(y, need + 4, table_header=True)
            if self.stil != "klassisch":
                self.row_bg(i, y, need)
            self.text(20.0, y, f"{i + 1}.", 10)
            if (it["einheit"] or "").lower() == "pauschal":
                self.text(self.cols[0] + 0.1, y, "pauschal", 10, align="right")
                self.text(self.cols[1] + 0.1, y, geld(it["preis"]), 10, align="right")
                self.text(195.1, y, geld(zeile(it["menge"], it["preis"])), 10, align="right")
            else:
                einheit = f" {it['einheit']}" if it["einheit"] else ""
                self.text(self.cols[0] + 0.1, y, menge_fmt(it["menge"]) + einheit, 10, align="right")
                self.text(self.cols[1] + 0.1, y, geld(it["preis"]), 10, align="right")
                self.text(195.1, y, geld(zeile(it["menge"], it["preis"])), 10, align="right")
            yy = y
            for l in title_lines + det_lines:
                self.text(28.0, yy, l, 10)
                yy += 4.6
            y = yy + 4.0
        y = y - 4.0 - 4.6 + 8.8   # Abstand letzte Zeile → Linie wie im Original
        total = self.gesamt()

        # Summenblock
        if self.stil != "klassisch":
            y = self.totals_styled(y, total)
            return self.closing(y)
        note_lines = self.wrap(self.tpl.get("kleinunternehmer_text") or "", 10, 104)
        y = self.ensure(y, 4.3 + 5.3 * (len(note_lines) + 2))
        self.hline(20, 195, y)
        y += 4.3
        self.text(20.0, y, "Gesamtbetrag netto", 10)
        self.text(195.1, y, geld(total), 10, align="right")
        for l in note_lines:
            y += 5.3
            self.text(20.0, y, l, 10)
        y += 5.3
        self.text(20.0, y, "Gesamtbetrag brutto", 10)
        self.text(195.1, y, geld(total), 10, bold=True, align="right")

        # Schluss
        y += 13.3
        return self.closing(y)

    def closing(self, y):
        d, o = self.doc, self.own
        paras = []
        if self.is_re:
            eigen = d["zahlungstext"] if "zahlungstext" in d.keys() else None
            text = eigen if eigen is not None else payment_text(self.tpl, d["datum"], d["faellig"])
            paras += [p for p in text.split("\n\n") if p.strip()]
        if d["schluss"]:
            paras.append(d["schluss"].replace("{gueltig}", iso_to_de(d["faellig"])))
        paras.append((self.tpl.get("gruss") or "Mit freundlichen Grüßen") + "\n" + o["name"])
        width, qr_until = 175, None
        if self.qr_wanted():
            img = epc_qr_image(self.db, self.doc, self.items)
            if img is not None:
                y = self.ensure(y, 36)
                size = 26.0
                if self.p is not None:
                    self.p.drawImage(QRectF(mm(169.0), mm(y), mm(size), mm(size)), img)
                for i, l in enumerate(("Mit der Banking-App", "scannen & bezahlen")):
                    self.text(182.0, y + size + 1.2 + i * 3.6, l, 7, color=GREY, align="center")
                width, qr_until = 143, y + size + 9
        for para in paras:
            lines = self.wrap(para.replace("\\n", "\n"), 10, width if qr_until and y < qr_until else 175)
            y = self.ensure(y, 5.3 * len(lines))
            for l in lines:
                self.text(20.0, y, l, 10)
                y += 5.3
            y += 3.5
        if qr_until:
            y = max(y, qr_until)
        self.footer()
        return self.page

    def qr_wanted(self):
        return self.is_re and str(self.tpl.get("qr_code") or "") in ("1", "True", "true")

    # ================================================================ Gestaltungs-Stile
    def render_head_styled(self, meta=None):
        d, o, st, a = self.doc, self.own, self.stil, self.accent
        name = self.db.firm_name(o) or o["name"]
        word = self.doc_word()
        if st == "modern":
            self.logo(right=195.0, y_mid=22.0)
            self.text(20.0, 15.0, name, 13, bold=True, color=a)
            self.text(20.0, 21.5, " · ".join(x for x in (o["strasse"], f"{o['plz']} {o['ort']}".strip(),
                                                          o["email"]) if x), 8, color=GREY)
            self.rect(20.0, 32.0, 175.0, 0.6, a)
        elif st == "minimal":
            self.logo(left=20.0, y_mid=20.0, max_h=12.0)
            yy = 14.0
            for l in [name, o["strasse"], f"{o['plz']} {o['ort']}".strip(), o["email"], o["telefon"]]:
                if l:
                    self.text(195.0, yy, l, 8, bold=(l == name), color=DARK if l == name else GREY, align="right")
                    yy += 3.9
        elif st == "elegant":
            self.logo(cx=105.0, y_mid=17.0, max_h=13.0)
            self.text(105.0, 27.0, name.upper(), 10, color=a, align="center", spacing=25, family=SERIF)
            self.hline(70, 140, 34.0, 0.25, a)
            self.hline(70, 140, 34.9, 0.25, a)
        elif st == "kraeftig":
            self.rect(0, 0, 210, 17.0, a)
            self.text(20.0, 5.6, name, 12, bold=True, color=QColor("white"))
            self.text(195.0, 5.6, word.upper(), 12, bold=True, color=QColor("white"), align="right", spacing=20)
            self.logo(right=195.0, y_mid=29.0, max_h=13.0)
        elif st == "kompakt":
            self.logo(left=20.0, y_mid=22.0, max_h=15.0)
            yy = 13.5
            for i, l in enumerate([name, o["strasse"], f"{o['plz']} {o['ort']}".strip(),
                                   f"Tel. {o['telefon']}" if o["telefon"] else "", o["email"]]):
                if l:
                    self.text(195.0, yy, l, 9 if i == 0 else 8, bold=(i == 0), color=DARK if i == 0 else GREY,
                              align="right")
                    yy += 4.1 if i == 0 else 3.8
        self.fold_marks()
        # Absenderzeile (Fensterkuvert) und Empfänger – Position wie im Standard
        parts = [pp for pp in [name, o["strasse"], f"{o['plz']} {o['ort']}".strip()] if pp]
        self.text(21.0, 48.0, "  ·  ".join(parts), 7, color=GREY)
        self.hline(21.0, 21.0 + min(85.0, self.width("  ·  ".join(parts), 7)), 52.2, 0.15, QColor("#c4c9d1"))
        for i, line in enumerate((d["empfaenger"] or "").split("\n")[:7]):
            self.text(21.0, 56.9 + 4.93 * i, line, 10, bold=(i == 0 and st in ("modern", "kompakt")))
        nummer = d["nummer"] or "ENTWURF"
        if meta is None:
            if self.is_re:
                meta = [("Rechnungs-Nr.", nummer), ("Rechnungsdatum", iso_to_de(d["datum"])),
                        ("Lieferdatum", iso_to_de(d["lieferdatum"]))]
            else:
                meta = [("Angebots-Nr.", nummer), ("Angebotsdatum", iso_to_de(d["datum"])),
                        ("Gültig bis", iso_to_de(d["faellig"]))]
            meta = meta + [("Kundennummer", d["kundennummer"] or ""), ("Ansprechpartner", o["name"])]
        rows = [(l, v) for l, v in meta if v]
        if st in ("modern", "kompakt", "kraeftig"):
            top = 47.0
            if st == "kompakt":
                self.rect(125.0, top - 2.5, 70.0, 5.6 * len(rows) + 3.5, QColor("#f6f7f9"), 2.0)
            for i, (l, v) in enumerate(rows):
                self.text(128.0 if st == "kompakt" else 125.3, top + 5.6 * i, l, 7.5, color=GREY)
                self.text(192.0 if st == "kompakt" else 195.0, top + 5.6 * i, v, 8, bold=True, color=DARK,
                          align="right")
        elif st == "elegant":
            for i, (l, v) in enumerate(rows):
                self.text(125.3, 48.0 + 5.6 * i, l.upper(), 6.8, color=a, spacing=12)
                self.text(195.0, 47.6 + 5.6 * i, v, 8.5, color=DARK, align="right", family=SERIF)
        else:   # minimal
            for i, (l, v) in enumerate(rows):
                self.text(125.3, 48.0 + 5.4 * i, l, 7.5, color=GREY)
                self.text(195.0, 48.0 + 5.4 * i, v, 7.5, color=DARK, align="right")

    def title_styled(self, nummer, betreff):
        st, a = self.stil, self.accent
        word = self.doc_word()
        sub = f"Nr. {nummer}" + (f"  ·  {betreff}" if betreff else "")
        if st == "modern":
            self.text(20.0, 99.0, word, 22, bold=True, color=a)
            self.text(20.0, 110.0, sub, 10, color=GREY)
        elif st == "minimal":
            self.text(20.0, 98.5, word, 24, color=DARK)
            self.text(20.0, 110.5, sub, 9.5, color=GREY)
        elif st == "elegant":
            self.text(105.0, 100.0, word.upper(), 17, color=a, align="center", spacing=30, family=SERIF)
            self.text(105.0, 110.0, sub, 9.5, color=GREY, align="center", family=SERIF)
        elif st == "kraeftig":
            self.text(20.0, 100.0, f"{word} {nummer}", 17, bold=True, color=DARK)
            self.rect(20.0, 110.0, 22.0, 1.3, a)
            if betreff:
                self.text(46.0, 108.6, betreff, 9.5, color=GREY)
        elif st == "kompakt":
            t = f"{word} Nr. {nummer}"
            w = self.width(t, 11.5, True) + 10
            self.rect(20.0, 100.0, w, 9.5, a, 4.75)
            self.text(25.0, 101.6, t, 11.5, bold=True, color=QColor("white"))
            if betreff:
                self.text(20.0 + w + 5, 102.2, betreff, 10, color=GREY)

    def table_header_styled(self, y):
        st, a = self.stil, self.accent
        labels = [(20.0, "Beschreibung", "left"), (self.cols[0], "Menge", "right"),
                  (self.cols[1], "Einzelpreis", "right"), (195.0, "Gesamtpreis", "right")]
        if st in ("modern", "kraeftig", "kompakt"):
            bg = {"modern": self.tint, "kraeftig": a, "kompakt": QColor("#f3f4f6")}[st]
            fg = {"modern": a, "kraeftig": QColor("white"), "kompakt": DARK}[st]
            self.rect(18.0, y - 2.4, 179.0, 8.6, bg, 1.8 if st != "kraeftig" else 0)
            for x, l, al in labels:
                xx = x - 1.5 if al == "right" else x + 1.0
                self.text(xx, y, l, 9, bold=True, color=fg, align=al)
            return y + 11.0
        if st == "elegant":
            self.hline(20, 195, y - 2.6, 0.25, a)
            for x, l, al in labels:
                self.text(x, y - 0.6, l.upper(), 7.2, color=a, align=al, spacing=14)
            self.hline(20, 195, y + 4.6, 0.25, a)
            return y + 10.0
        # minimal
        for x, l, al in labels:
            self.text(x, y, l, 8.5, color=GREY, align=al)
        self.hline(20, 195, y + 5.6, 0.15, QColor("#d1d5db"))
        return y + 9.6

    def row_bg(self, i, y, need):
        st = self.stil
        if st == "kraeftig" and i % 2 == 1:
            self.rect(18.0, y - 1.8, 179.0, need + 3.2, QColor("#f5f6f8"))
        elif st in ("modern", "kompakt") and i > 0:
            self.hline(20, 195, y - 2.0, 0.12, QColor("#e5e7eb"))

    def totals_styled(self, y, total):
        st, a = self.stil, self.accent
        note = self.tpl.get("kleinunternehmer_text") or ""
        y = self.ensure(y, 34)
        x0 = 112.0
        if st == "kraeftig":
            self.text(x0, y, "Gesamtbetrag netto", 9.5, color=GREY)
            self.text(195.1, y, geld(total), 9.5, align="right")
            y += 7.0
            self.rect(x0 - 3, y - 2.6, 195.0 - x0 + 5, 10.5, a)
            self.text(x0, y, "Gesamtbetrag", 11, bold=True, color=QColor("white"))
            self.text(195.1, y, geld(total), 11, bold=True, color=QColor("white"), align="right")
            y += 12.0
        elif st == "modern":
            self.hline(x0, 195, y, 0.2, QColor("#d1d5db"))
            y += 3.5
            self.text(x0, y, "Gesamtbetrag netto", 9.5, color=GREY)
            self.text(195.1, y, geld(total), 9.5, align="right")
            y += 7.0
            self.rect(x0 - 3, y - 2.6, 195.0 - x0 + 5, 10.5, a, 2.5)
            self.text(x0, y, "Gesamtbetrag", 11, bold=True, color=QColor("white"))
            self.text(195.1, y, geld(total), 11, bold=True, color=QColor("white"), align="right")
            y += 12.0
        elif st == "kompakt":
            self.rect(x0 - 3, y - 2.0, 195.0 - x0 + 5, 17.5, QColor("#f6f7f9"), 2.0, border=QColor("#e5e7eb"))
            self.text(x0, y, "Gesamtbetrag netto", 9.5, color=GREY)
            self.text(194.0, y, geld(total), 9.5, align="right")
            y += 7.0
            self.text(x0, y, "Gesamtbetrag", 11, bold=True)
            self.text(194.0, y, geld(total), 11, bold=True, color=a, align="right")
            y += 12.5
        elif st == "elegant":
            self.text(x0, y, "Gesamtbetrag netto", 9.5, color=GREY, family=SERIF)
            self.text(195.1, y, geld(total), 9.5, align="right", family=SERIF)
            y += 6.5
            self.hline(x0, 195, y, 0.25, a)
            self.hline(x0, 195, y + 0.9, 0.25, a)
            y += 3.2
            self.text(x0, y, "GESAMTBETRAG", 9, color=a, spacing=14)
            self.text(195.1, y - 0.6, geld(total), 12, bold=True, align="right", family=SERIF)
            y += 11.0
        else:   # minimal
            self.text(x0, y, "Netto", 9.5, color=GREY)
            self.text(195.1, y, geld(total), 9.5, align="right")
            y += 6.0
            self.hline(x0, 195, y, 0.15, QColor("#d1d5db"))
            y += 2.8
            self.text(x0, y, "Gesamt", 12, color=DARK)
            self.text(195.1, y, geld(total), 12, bold=True, align="right")
            y += 10.5
        for l in self.wrap(note, 8.5, 175):
            y = self.ensure(y, 4.5)
            self.text(20.0, y, l, 8.5, color=GREY)
            y += 4.4
        return y + 2.0

    def footer_styled(self):
        o, st, a = self.own, self.stil, self.accent
        name = self.db.firm_name(o) or o["name"]
        l1 = [name, o["strasse"], f"{o['plz']} {o['ort']}".strip(),
              f"Tel. {o['telefon']}" if o["telefon"] else "", o["email"]]
        l2 = [f"{o['bank']}" if o["bank"] else "", f"IBAN {o['iban']}" if o["iban"] else "",
              f"BIC {o['bic']}" if o["bic"] else "", f"USt-ID {o['uid']}" if o["uid"] else "",
              f"Steuer-Nr. {o['steuernummer']}" if o["steuernummer"] else ""]
        line1 = "  ·  ".join(x for x in l1 if x)
        line2 = "  ·  ".join(x for x in l2 if x)
        page = f"Seite {self.page}/{self.pages}"
        if st in ("minimal", "elegant"):
            fam = SERIF if st == "elegant" else None
            if st == "elegant":
                self.hline(70, 140, 276.0, 0.25, a)
            else:
                self.hline(20, 195, 276.0, 0.15, QColor("#d1d5db"))
            self.text(105.0, 279.0, line1, 7.2, color=GREY, align="center", family=fam)
            self.text(105.0, 282.9, line2, 7.2, color=GREY, align="center", family=fam)
            self.text(105.0, 288.0, page, 7, color=QColor("#9ca3af"), align="center")
            return
        # spaltenweise (modern, kräftig, kompakt)
        cols = [
            [name, o["strasse"], f"{o['plz']} {o['ort']}".strip()],
            [f"Tel. {o['telefon']}" if o["telefon"] else "", o["email"]],
            [f"Bank: {o['bank']}" if o["bank"] else "", f"IBAN: {o['iban']}" if o["iban"] else "",
             f"BIC: {o['bic']}" if o["bic"] else ""],
            [f"USt-ID: {o['uid']}" if o["uid"] else "", f"Steuer-Nr.: {o['steuernummer']}" if o["steuernummer"] else "",
             f"GISA: {o['gisa']}" if o["gisa"] else ""],
        ]
        base = 270.0 if st == "kraeftig" else 274.0
        line_c = a if st == "modern" else QColor("#e5e7eb")
        self.hline(20, 195, base - 2.5, 0.3 if st == "modern" else 0.15, line_c)
        for i, col in enumerate(cols):
            lines = []
            for l in col:
                if l:
                    lines += self.wrap(l, 7, 41.0)
            for j, l in enumerate(lines):
                self.text(20 + 44 * i, base + 3.6 * j, l, 7, bold=(i == 0 and j == 0), color=DARK if j == 0 and i == 0
                          else GREY)
        if st == "kraeftig":
            self.rect(0, 287.0, 210, 10.0, a)
            self.text(195.0, 289.6, page, 7.5, color=QColor("white"), align="right")
            self.text(20.0, 289.6, o["email"] or name, 7.5, color=QColor("white"))
        else:
            self.text(195.0, 287.5, page, 7, color=QColor("#9ca3af"), align="right")



def _writer(target):
    w = QPdfWriter(target)
    w.setResolution(RES)
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    w.setCreator("Quittly")
    return w


def add_watermark(pdf_path, text="ENTWURF"):
    """Schräges, hellgraues Wasserzeichen auf jede Seite (für Entwürfe, die man trotzdem verschickt)."""
    from pypdf import PdfReader, PdfWriter
    from PySide6.QtGui import QColor, QFont
    wm = Path(str(pdf_path) + ".wm.pdf")
    w = _writer(str(wm))
    p = QPainter(w)
    f = QFont("Arial")
    f.setPixelSize(int(w.width() * 0.16))
    f.setBold(True)
    p.setFont(f)
    c = QColor(150, 150, 150, 70)
    p.setPen(c)
    p.translate(w.width() / 2, w.height() / 2)
    p.rotate(-35)
    fm = p.fontMetrics()
    p.drawText(-fm.horizontalAdvance(text) // 2, fm.ascent() // 2, text)
    p.end()
    stamp = PdfReader(str(wm)).pages[0]
    rd = PdfReader(str(pdf_path))
    wr = PdfWriter()
    for pg in rd.pages:
        pg.merge_page(stamp)
        wr.add_page(pg)
    tmp = Path(str(pdf_path) + ".tmp")
    with open(tmp, "wb") as fh:
        wr.write(fh)
    tmp.replace(pdf_path)
    wm.unlink(missing_ok=True)


def _layout_art(db, doc, mahnung=False):
    """Normale Gestaltung oder freie Vorlage?"""
    keys = doc.keys() if hasattr(doc, "keys") else []
    tpl = doc["_tpl"] if "_tpl" in keys else db.template(doc["vorlage_id"] if "vorlage_id" in keys else None, doc["typ"])
    if (tpl.get("stil") or "") == "frei":
        from . import freilayout as F
        if F.lesen(tpl):
            return F.FreiMahnung if mahnung else F.Frei
    return _ReminderLayout if mahnung else _Layout


def render_pdf(db, doc, items, out_path, watermark=False, boxen=None):
    """doc/items dürfen Datenbank-Zeilen oder einfache dicts sein. boxen (dict) bekommt bei freien Vorlagen den Platz der Elemente."""
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    art = _layout_art(db, doc)
    pages = art(db, doc, items, _writer(buf)).render()      # Durchlauf 1: Seiten zählen
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w = _writer(str(out_path))
    w.setTitle(("Rechnung Nr. " if doc["typ"] == "Rechnung" else "Angebot Nr. ") + (doc["nummer"] or "Entwurf"))
    w.setAuthor(db.own_contact()["name"])
    p = QPainter(w)
    lay = art(db, doc, items, w, p)
    lay.pages = pages
    lay.render()
    p.end()
    if boxen is not None:
        boxen.update(getattr(lay, "boxen", {}))
    # Vertrag / AGB ans Angebot hängen (Einstellungen → Buchhaltung & Texte)
    agb = (db.setting("agb_text") or "").strip()
    if doc["typ"] == "Angebot" and agb and db.setting("agb_angebot", "1") == "1":
        try:
            extra = out_path.with_name(out_path.stem + "_AGB_tmp.pdf")
            render_text_pdf(db, db.setting("agb_titel") or "Allgemeine Geschäftsbedingungen", agb_blocks(agb), extra,
                            typ="Angebot")
            append_pdf(out_path, extra)
            extra.unlink(missing_ok=True)
        except Exception:
            pass
    if watermark:
        try:
            add_watermark(out_path)
        except Exception:  # noqa: BLE001
            pass
    return out_path


def render_document_pdf(db, doc_id, out_path, watermark=None):
    doc = db.one("SELECT * FROM documents WHERE id=?", (doc_id,))
    if watermark is None:
        watermark = not doc["nummer"]
    return render_pdf(db, doc, db.document_items(doc_id), out_path, watermark)


class _ReminderLayout(_Layout):
    """Zahlungserinnerung / Mahnung im selben Layout wie die Rechnung."""

    def __init__(self, db, doc, items, writer, painter=None, rem=None):
        super().__init__(db, doc, items, writer, painter)
        self.rem = rem

    def render(self):
        d, rem, db = self.doc, self.rem, self.db
        stufe = rem["stufe"]
        titel = db.setting(f"mahnung_titel_{stufe}", "Zahlungserinnerung")
        self.render_head(meta=[("Rechnungs-Nr.", d["nummer"]), ("Rechnungsdatum", iso_to_de(d["datum"])),
                               (f"{titel} vom", iso_to_de(rem["datum"]))])
        self.text(20.0, 105.6, f"{titel} – Rechnung {d['nummer']}", 14, spacing=8.2)
        y = 123.1
        self.text(20.0, y, self.tpl.get("anrede") or "Sehr geehrte Damen und Herren,", 10)
        y += 8.8
        return self.inhalt(y, self._absatz, 20.0, 195.0)

    def _absatz(self, text, y):
        for l in self.wrap(text, 10, 175):
            self.text(20.0, y, l, 10)
            y += 5.3
        return y

    def inhalt(self, y, absatz, x0, x1):
        """Text, Beträge und Schluss der Mahnung – auch für freie Vorlagen (freilayout.py)."""
        d, rem, db = self.doc, self.rem, self.db
        text = db.setting(f"mahnung_text_{rem['stufe']}").replace("{nummer}", d["nummer"]).replace(
            "{datum}", iso_to_de(d["datum"])).replace("{frist}", iso_to_de(rem["frist"]))
        y = absatz(text.replace("\\n", "\n"), y) + 8
        total = self.gesamt()
        try:
            paid = db.doc_paid(self.doc["id"]) if hasattr(db, "doc_paid") else 0.0
        except Exception:  # noqa: BLE001
            paid = 0.0
        rows = [("Gesamtbetrag der Rechnung", total), ("Bereits geleistete Zahlung", -paid)]
        if rem["gebuehr"]:
            rows.append(("Mahnspesen", rem["gebuehr"]))
        for label, v in rows:
            self.text(x0 + 8, y, label, 10)
            self.text(x1 + 0.1, y, geld(v), 10, align="right")
            y += 5.6
        self.hline(x0 + 8, x1, y + 0.5)
        y += 2.5
        self.text(x0 + 8, y, "Offener Betrag", 10, bold=True)
        self.text(x1 + 0.1, y, geld(total - paid + (rem["gebuehr"] or 0)), 10, bold=True, align="right")
        y += 14
        for para in (db.setting("mahnung_schluss"),
                     (self.tpl.get("gruss") or "Mit freundlichen Grüßen") + "\n" + self.own["name"]):
            y = absatz(para, y) + 3.5
        if type(self) is _ReminderLayout:
            self.footer()
        return self.page


def render_reminder_pdf(db, rem_id, out_path):
    rem = db.one("SELECT * FROM reminders WHERE id=?", (rem_id,))
    doc = db.one("SELECT * FROM documents WHERE id=?", (rem["document_id"],))
    items = db.document_items(doc["id"])
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    art = _layout_art(db, doc, mahnung=True)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    pages = art(db, doc, items, _writer(buf), None, rem).render()
    w = _writer(str(out_path))
    p = QPainter(w)
    lay = art(db, doc, items, w, p, rem)
    lay.pages = pages
    lay.render()
    p.end()
    return out_path


# ---------------------------------------------------------------- Einfache Textseiten (AGB, Ablaufplan)
def _accent_for(db, typ="Rechnung"):
    try:
        ak = (db.template(None, typ).get("akzent") or "#E74011").strip()
    except Exception:
        ak = "#E74011"
    if ak.lower() == "programm":
        from . import theme
        ak = theme.accent()
    return QColor(ak) if QColor(ak).isValid() else QColor("#E74011")


def render_text_pdf(db, title, blocks, out_path, subtitle="", typ="Rechnung"):
    """blocks: ('h', text) Überschrift · ('p', text) Absatz · ('table', [Spaltenbreiten mm], [[Zellen] …], Kopf)."""
    load_fonts()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w = _writer(str(out_path))
    w.setTitle(title)
    own = db.own_contact()
    w.setAuthor(own["name"] or "")
    p = QPainter(w)
    accent = _accent_for(db, typ)
    L, R, TOP, BOTTOM = 20.0, 190.0, 22.0, 275.0
    state = {"y": TOP, "page": 1}

    def font(size, bold=False):
        f = QFont(FAMILY)
        f.setPointSizeF(size)
        f.setBold(bold)
        p.setFont(f)
        return QFontMetricsF(f, w)

    def wrap(text, size, width, bold=False):
        fm = font(size, bold)
        lines = []
        for para in (text or "").split("\n"):
            cur = ""
            for word in para.split(" "):
                t = (cur + " " + word).strip()
                if fm.horizontalAdvance(t) <= mm(width) or not cur:
                    cur = t
                else:
                    lines.append(cur)
                    cur = word
            lines.append(cur)
        return lines

    def footer():
        font(7)
        p.setPen(QColor("#9ca3af"))
        firm = db.setting("firmenname") or own["firma"] or own["name"] or ""
        p.drawText(QRectF(mm(L), mm(286), mm(R - L), mm(5)), Qt.AlignLeft, f"{firm} · {title}")
        p.drawText(QRectF(mm(L), mm(286), mm(R - L), mm(5)), Qt.AlignRight, f"Seite {state['page']}")

    def need(h):
        if state["y"] + h > BOTTOM:
            footer()
            w.newPage()
            state["page"] += 1
            state["y"] = TOP

    def line(x, y, text, size, bold=False, color=DARK, width=None, align=Qt.AlignLeft):
        font(size, bold)
        p.setPen(color)
        p.drawText(QRectF(mm(x), mm(y), mm(width or (R - x)), mm(size * 0.6)), align | Qt.AlignVCenter, text)

    # Kopf
    p.fillRect(QRectF(0, 0, mm(210), mm(4)), accent)
    line(L, state["y"], title, 20, True)
    state["y"] += 12
    if subtitle:
        line(L, state["y"], subtitle, 9.5, color=GREY)
        state["y"] += 9
    state["y"] += 2
    for b in blocks:
        kind = b[0]
        if kind == "h":
            need(12)
            state["y"] += 3
            line(L, state["y"], b[1], 11.5, True, accent)
            state["y"] += 8
        elif kind == "p":
            for ln in wrap(b[1], 9.5, R - L):
                need(5)
                line(L, state["y"], ln, 9.5)
                state["y"] += 4.8
            state["y"] += 2
        elif kind == "table":
            widths, rows, head = b[1], b[2], (b[3] if len(b) > 3 else None)
            xs = [L]
            for wd in widths[:-1]:
                xs.append(xs[-1] + wd)
            if head:
                need(8)
                p.fillRect(QRectF(mm(L), mm(state["y"] - 1), mm(R - L), mm(7)), _mix(accent, 0.12))
                for x, wd, t in zip(xs, widths, head):
                    line(x + 2, state["y"] + 0.4, t, 8.5, True, width=wd - 3)
                state["y"] += 8
            for row in rows:
                cells = [wrap(t, 9.5, wd - 4, bold=(i == 1)) for i, (t, wd) in enumerate(zip(row, widths))]
                h = max(len(c) for c in cells) * 4.8 + 2.5
                need(h)
                for i, (x, wd, c) in enumerate(zip(xs, widths, cells)):
                    for k, ln in enumerate(c):
                        line(x + 2, state["y"] + k * 4.8, ln, 9.5, bold=(i == 1),
                             color=GREY if i == 2 else DARK, width=wd - 3)
                state["y"] += h
                p.setPen(QPen(QColor("#e5e7eb"), mm(0.2)))
                p.drawLine(int(mm(L)), int(mm(state["y"] - 1.5)), int(mm(R)), int(mm(state["y"] - 1.5)))
            state["y"] += 3
        elif kind == "images":                 # Fotos, zwei pro Zeile
            from PySide6.QtGui import QImage
            cw, gap = (R - L - 6) / 2, 6
            col, row_h = 0, 0
            for path in b[1]:
                img = QImage(str(path))
                if img.isNull():
                    continue
                img = img.scaled(1400, 1400, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                h = min(cw * img.height() / max(img.width(), 1), 70)
                wd = h * img.width() / max(img.height(), 1)
                if col == 0:
                    need(h + 4)
                x = L + col * (cw + gap) + (cw - wd) / 2
                p.drawImage(QRectF(mm(x), mm(state["y"]), mm(wd), mm(h)), img)
                row_h = max(row_h, h)
                col += 1
                if col == 2:
                    state["y"] += row_h + 4
                    col, row_h = 0, 0
            if col:
                state["y"] += row_h + 4
    footer()
    p.end()
    return out_path


def append_pdf(main_pdf, extra_pdf):
    """Seiten von extra_pdf hinten an main_pdf anhängen (z. B. AGB ans Angebot)."""
    from pypdf import PdfReader, PdfWriter
    wr = PdfWriter()
    for f in (main_pdf, extra_pdf):
        for pg in PdfReader(str(f)).pages:
            wr.add_page(pg)
    tmp = Path(str(main_pdf) + ".tmp")
    with open(tmp, "wb") as fh:
        wr.write(fh)
    tmp.replace(main_pdf)


def agb_blocks(text):
    """AGB-Text in Blöcke: Zeilen, die mit '#' beginnen oder kurz und fett gemeint sind, werden Überschriften."""
    blocks = []
    for para in [x.strip() for x in (text or "").replace("\r", "").split("\n\n") if x.strip()]:
        first, _, rest = para.partition("\n")
        if first.startswith("#"):
            blocks.append(("h", first.lstrip("# ").strip()))
            if rest.strip():
                blocks.append(("p", rest.strip()))
        else:
            blocks.append(("p", para))
    return blocks


def epc_qr_payload(db, doc, items):
    """EPC-QR („Zahlen mit Code“/GiroCode) nach EPC069-12, Version 002."""
    o = db.own_contact()
    iban = (o["iban"] or "").replace(" ", "").upper()
    total = _gesamt(doc, items)
    if not iban or total <= 0 or total > 999999999.99:
        return None
    name = (db.firm_name(o) or o["name"] or "")[:70]
    bic = (o["bic"] or "").replace(" ", "").upper()
    zweck = f"Rechnung {doc['nummer']}" if doc["nummer"] else "Rechnung"
    return "\n".join(["BCD", "002", "1", "SCT", bic, name, iban, f"EUR{total:.2f}", "", "", zweck[:140], ""])


def epc_qr_image(db, doc, items):
    payload = epc_qr_payload(db, doc, items)
    if not payload:
        return None
    try:
        import io
        import segno
        buf = io.BytesIO()
        segno.make(payload, error="m", micro=False).save(buf, kind="png", scale=10, border=2)
        img = QImage()
        img.loadFromData(buf.getvalue(), "PNG")
        return img if not img.isNull() else None
    except Exception:
        return None
