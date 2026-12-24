"""Freie Vorlagen: jedes Element (Text, Fläche, Linie, Bild, Logo, QR, Rechnungsdaten, Tabelle, Summe …) hat Platz, Größe, Schrift und
Farbe. Das Layout liegt als Liste in der Vorlage (tpl["layout"]), Maße in mm ab der linken oberen Ecke einer A4-Seite.
Tabelle → Summe → Steuerhinweis → Schluss fließen untereinander und bei Bedarf auf weitere Seiten."""
import copy
import json
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QLinearGradient, QPainter, QPen, QPolygonF

from .core import iso_to_de, zeile
from .pdf_rechnung import (RES, _Layout, _ReminderLayout, epc_qr_image, geld, menge_fmt, mm, payment_text)

FLUSS = ("tabelle", "summe", "hinweis", "schluss")
ARTEN = {"text": "Text", "flaeche": "Farbfläche", "linie": "Linie", "logo": "Logo", "bild": "Bild", "qr": "QR-Code zum Bezahlen",
         "daten": "Rechnungsdaten", "tabelle": "Positionen", "summe": "Gesamtbetrag", "hinweis": "Steuerhinweis", "schluss": "Zahlung & Gruß"}
PLATZHALTER = [("{firma}", "Firmenname"), ("{name}", "Dein Name"), ("{strasse}", "Straße"), ("{plz} {ort}", "PLZ und Ort"), ("{land}", "Land"),
               ("{absender}", "Absenderzeile fürs Fensterkuvert"), ("{tel}", "Telefon"), ("{email}", "E-Mail"), ("{web}", "Website"),
               ("{bank}", "Bank"), ("{iban}", "IBAN"), ("{bic}", "BIC"), ("{uid}", "UID-Nummer"), ("{steuernr}", "Steuernummer"),
               ("{gisa}", "GISA-Zahl"), ("{empfaenger}", "Kunde mit Adresse"), ("{titel}", "Rechnung / Angebot"), ("{nummer}", "Nummer"),
               ("{datum}", "Datum"), ("{lieferdatum}", "Lieferdatum"), ("{faellig}", "Fällig / gültig bis"), ("{kundennr}", "Kundennummer"),
               ("{betreff}", "Betreff"), ("{anrede}", "Anrede"), ("{einleitung}", "Einleitung"), ("{seite}", "Seite"), ("{seiten}", "Seiten gesamt")]
SPALTEN = [("pos", "Pos."), ("beschreibung", "Beschreibung"), ("menge", "Menge"), ("einzelpreis", "Einzelpreis"), ("gesamt", "Gesamtpreis")]
STD = {
    "text": dict(text="Text", w=60, size=10, fett=False, kursiv=False, unter=False, schrift="", farbe="#000000", ausr="links", sperr=0, zeile=1.35, dreh=0, seite="erste"),
    "flaeche": dict(w=60, h=20, farbe="akzent", farbe2="", verlauf="unten", rund=0, punkte=None, seite="erste"),
    "linie": dict(w=60, h=0, dicke=0.3, farbe="akzent", strich=False, seite="erste"),
    "logo": dict(w=30, h=16, seite="erste"), "bild": dict(w=40, h=30, pfad="", seite="erste"), "qr": dict(w=26, text="Scannen & bezahlen"),
    "daten": dict(w=70, size=8, schrift="", farbe="#6b7280", wert_farbe="#1f2937", wert_fett=True, wert_ausr="rechts", abstand=5.4,
                  spalte=35, felder=["nummer", "datum", "lieferdatum", "kundennr"], titel={}),
    "tabelle": dict(x=20, w=175, size=10, schrift="", kopf_farbe="", kopf_text="#000000", kopf_fett=False, kopf_size=10, linie="#000000",
                    farbe="#000000", dicke=0.2, trenn_dicke=0.12, zebra="", trenner="", ausr={}, spalten=["pos", "beschreibung", "menge", "einzelpreis", "gesamt"], titel={}),
    "summe": dict(x=112, w=83, size=11, schrift="", balken="akzent", farbe="#ffffff", netto=True, netto_farbe="#000000", titel="Gesamtbetrag", abstand=3),
    "hinweis": dict(x=20, w=175, size=8.5, schrift="", farbe="#6b7280", abstand=4),
    "schluss": dict(x=20, w=175, size=10, schrift="", farbe="#000000", abstand=6)}
FELD = {"nummer": ("Rechnungs-Nr.", "Angebots-Nr."), "datum": ("Rechnungsdatum", "Angebotsdatum"), "lieferdatum": ("Lieferdatum", ""),
        "faellig": ("Fällig am", "Gültig bis"), "kundennr": ("Kundennummer",) * 2, "name": ("Ansprechpartner",) * 2, "betreff": ("Betreff",) * 2}


def neu(t, **k):
    e = dict(STD[t], t=t, x=20, y=20)
    e.update(STD[t])
    e.update(k)
    return copy.deepcopy(e)


def lesen(tpl):
    """Layout einer Vorlage als geprüfte Liste. Kaputte oder unbekannte Einträge fallen weg."""
    roh = tpl.get("layout") or "[]"
    try:
        l_ = json.loads(roh) if isinstance(roh, str) else roh
    except ValueError:
        l_ = []
    out = []
    for e in l_ if isinstance(l_, list) else []:
        if isinstance(e, dict) and e.get("t") in STD:
            out.append(neu(e["t"], **{k: v for k, v in e.items() if k != "t"}))
    return out


def pflicht(layout):
    """Was fehlt für eine gültige Rechnung (§ 11 UStG)?"""
    alles = " ".join(str(e.get("text") or "") for e in layout if e["t"] == "text")
    felder = {f for e in layout if e["t"] == "daten" for f in e["felder"]}
    arten = {e["t"] for e in layout}
    out = []
    if "{nummer}" not in alles and "nummer" not in felder:
        out.append("Rechnungsnummer")
    if "{datum}" not in alles and "datum" not in felder:
        out.append("Rechnungsdatum")
    if "{lieferdatum}" not in alles and "lieferdatum" not in felder:
        out.append("Lieferdatum")
    if "{empfaenger}" not in alles:
        out.append("Name und Adresse des Kunden")
    if not ("{absender}" in alles or (("{firma}" in alles or "{name}" in alles) and "{strasse}" in alles and "{ort}" in alles)):
        out.append("dein Name mit Adresse")
    for t, n in (("tabelle", "Positionen"), ("summe", "Gesamtbetrag"), ("hinweis", "Steuerhinweis (Kleinunternehmer)")):
        if t not in arten:
            out.append(n)
    return out


class Frei(_Layout):
    """Zeichnet eine freie Vorlage. boxen: wo jedes Element auf Seite 1 gelandet ist (für den Editor)."""

    def __init__(self, db, doc, items, writer, painter=None):
        super().__init__(db, doc, items, writer, painter)
        self.el = lesen(self.tpl)
        self.boxen = {}
        self.ersatz = {}
        unten = [e["y"] for e in self.el if e.get("seite") == "alle" and e["t"] not in FLUSS and e["y"] > 200]
        oben = [e["y"] + self.hoehe(e) for e in self.el if e.get("seite") == "alle" and e["t"] not in FLUSS and e["y"] <= 100]
        self.BOTTOM = min(min(unten, default=284) - 4, 284)
        self.TOP_NEXT = min(max(max(oben, default=0) + 8, 20), 110)

    # -- Werkzeug
    def farbe(self, f, sonst="#000000"):
        if f == "akzent":
            return QColor(self.accent)
        c = QColor(f or sonst)
        return c if c.isValid() else QColor(sonst)

    def schrift(self, e, size=None, fett=None):
        f = self.font(size or e.get("size") or 10, e.get("fett", False) if fett is None else fett, e.get("sperr") or 0, e.get("schrift") or None)
        f.setItalic(bool(e.get("kursiv")))
        f.setUnderline(bool(e.get("unter")))
        return f

    def breite(self, s, f):
        return QFontMetricsF(f, self.w).horizontalAdvance(s) * 25.4 / RES

    def umbruch(self, s, f, w):
        out = []
        for absatz in (s or "").split("\n"):
            z = ""
            for wort in re.split(r"(?<=[ \-/])", absatz):
                if z and self.breite((z + wort).rstrip(), f) > w:
                    out.append(z.rstrip())
                    z = ""
                while self.breite(wort.rstrip(), f) > w and len(wort) > 1:        # sehr langes Wort
                    n = len(wort)
                    while n > 1 and self.breite(wort[:n], f) > w:
                        n -= 1
                    out.append(wort[:n])
                    wort = wort[n:]
                z += wort
            out.append(z.rstrip())
        return out

    def schreib(self, x, y, w, s, f, farbe, ausr="links"):
        if not self.p or not s:
            return
        vor = self.doc["nummer_vorschau"] if self.doc and "nummer_vorschau" in self.doc.keys() else None
        self.p.setFont(f)
        self.p.setPen(QColor("#9ca3af") if vor and vor in s else farbe)
        a = {"rechts": Qt.AlignRight, "mitte": Qt.AlignHCenter}.get(ausr, Qt.AlignLeft)
        self.p.drawText(QRectF(mm(x), mm(y), mm(max(w, 1)), mm(40)), a | Qt.AlignTop | Qt.TextSingleLine | Qt.TextDontClip, s)

    def werte(self):
        d, o = self.doc, self.own
        k = o.keys()
        g = lambda f: (o[f] or "") if f in k else ""
        firma = self.db.firm_name(o) or g("name")
        ort = f"{g('plz')} {g('ort')}".strip()
        v = dict(firma=firma, name=g("name"), strasse=g("strasse"), plz=g("plz"), ort=g("ort"), land=g("land"), tel=g("telefon"),
                 email=g("email"), web=g("web") or g("website"), bank=g("bank"), iban=g("iban"), bic=g("bic"), uid=g("uid"),
                 steuernr=g("steuernummer"), gisa=g("gisa"), absender=" · ".join(x for x in (firma, g("strasse"), ort) if x),
                 empfaenger=d["empfaenger"] or "", titel=self.doc_word(), nummer=d["nummer"] or "ENTWURF", datum=iso_to_de(d["datum"]),
                 lieferdatum=iso_to_de(d["lieferdatum"]) if self.is_re else "", faellig=iso_to_de(d["faellig"]) if d["faellig"] else "",
                 kundennr=d["kundennummer"] or "", betreff=d["betreff"] or "", anrede=d["anrede"] or "",
                 einleitung=(d["einleitung"] or "").replace("\\n", "\n"), seite=str(self.page), seiten=str(self.pages))
        v.update(self.ersatz)
        return v

    def fuellen(self, text):
        """Platzhalter ersetzen. Eine Zeile oder ein durch · getrenntes Stück, dessen Angaben alle fehlen, fällt weg."""
        v = self._v = getattr(self, "_v", None) if getattr(self, "_vs", None) == self.page else self.werte()
        self._vs = self.page
        rx = re.compile(r"\{(\w+)\}")

        def stueck(s):
            n = [x for x in rx.findall(s) if x in v]
            if n and not any(v[x] for x in n):
                return None
            return rx.sub(lambda m: v.get(m.group(1), m.group(0)), s)
        out = []
        for z in (text or "").split("\n"):
            teile = re.split(r"(\s+[·|]\s+)", z)
            if len(teile) > 1:
                da = [(stueck(t), teile[i - 1] if i else "") for i, t in enumerate(teile) if i % 2 == 0]
                da = [(s, t) for s, t in da if s is not None]
                if da or not rx.search(z):
                    out.append("".join((t if i else "") + s for i, (s, t) in enumerate(da)))
            else:
                s = stueck(z)
                if s is not None:
                    out.append(s)
        return "\n".join(out)

    def zeilenhoehe(self, e, size=None):
        return (size or e["size"]) * 0.3528 * (e.get("zeile") or 1.35) * 1.06

    def hoehe(self, e):
        if e["t"] == "text":
            z = self.fuellen(e["text"]).split("\n") if e.get("dreh") else self.umbruch(self.fuellen(e["text"]), self.schrift(e), e["w"])
            return len(z) * self.zeilenhoehe(e)
        if e["t"] == "daten":
            return len(self.datenzeilen(e)) * e["abstand"]
        if e["t"] == "qr":
            return e["w"] + (4 if e.get("text") else 0)
        return e.get("h") or 0

    def datenzeilen(self, e):
        v, out = self.werte(), []
        for f in e["felder"]:
            if v.get(f):
                std = FELD.get(f, (f, f))[0 if self.is_re else 1]
                eigen = (e.get("titel") or {}).get(f)
                if not self.is_re and eigen and "echnung" in eigen:
                    eigen = None
                out.append((eigen or std, v[f]))
        return out

    # -- Elemente mit festem Platz
    def fest(self):
        for i, e in enumerate(self.el):
            if e["t"] in FLUSS:
                continue
            s = e.get("seite") or "erste"
            if self.page > 1 and s != "alle":
                continue
            self.zeichne(i, e)

    def zeichne(self, i, e):
        t, x, y, w = e["t"], e["x"], e["y"], e["w"]
        h = self.hoehe(e)
        if t == "text":
            f, lh = self.schrift(e), self.zeilenhoehe(e)
            dreh = int(e.get("dreh") or 0)
            if dreh and self.p:                             # 90 = von unten nach oben, 270 = von oben nach unten
                self.p.save()
                self.p.translate(*((mm(x), mm(y + w)) if dreh == 90 else (mm(x + h), mm(y))))
                self.p.rotate(-90 if dreh == 90 else 90)
            for n, z in enumerate(self.fuellen(e["text"]).split("\n") if dreh else self.umbruch(self.fuellen(e["text"]), f, w)):
                self.schreib(0 if dreh else x, n * lh if dreh else y + n * lh, w, z, f, self.farbe(e["farbe"]), e["ausr"])
            if dreh and self.p:
                self.p.restore()
            if dreh:
                w, h = h, w
        elif t == "flaeche" and self.p:
            self.p.save()
            self.p.setRenderHint(QPainter.Antialiasing)
            self.p.setPen(Qt.NoPen)
            self.p.setBrush(self.farbe(e["farbe"]))
            if e.get("farbe2"):
                g = QLinearGradient(mm(x), mm(y), mm(x + (w if e["verlauf"] == "rechts" else 0)), mm(y + (0 if e["verlauf"] == "rechts" else h)))
                g.setColorAt(0, self.farbe(e["farbe"]))
                g.setColorAt(1, self.farbe(e["farbe2"]))
                self.p.setBrush(g)
            if e.get("punkte"):
                self.p.drawPolygon(QPolygonF([QPointF(mm(x + a * w), mm(y + b * h)) for a, b in e["punkte"]]))
            else:
                self.p.drawRoundedRect(QRectF(mm(x), mm(y), mm(w), mm(h)), mm(e["rund"]), mm(e["rund"]))
            self.p.restore()
        elif t == "linie" and self.p:
            self.p.save()
            self.p.setRenderHint(QPainter.Antialiasing)
            self.p.setPen(QPen(self.farbe(e["farbe"]), mm(e["dicke"]), Qt.DashLine if e.get("strich") else Qt.SolidLine))
            self.p.drawLine(QPointF(mm(x), mm(y)), QPointF(mm(x + w), mm(y + h)))
            self.p.restore()
        elif t in ("logo", "bild") and self.p:
            pfad = (self.db.resolve(self.tpl.get("logo_pfad")) or self.db.resolve(self.db.setting("logo_pfad"))) if t == "logo" \
                else self.db.resolve(e["pfad"])
            img = QImage(str(pfad)) if pfad else QImage()
            if not img.isNull():
                s = min(w / img.width(), h / img.height())
                b, hh = img.width() * s, img.height() * s
                xx = x + (w - b) * (0 if x + w / 2 < 75 else 1 if x + w / 2 > 135 else 0.5)     # am Rand bündig
                self.p.setRenderHint(QPainter.SmoothPixmapTransform)
                self.p.drawImage(QRectF(mm(xx), mm(y + (h - hh) / 2), mm(b), mm(hh)), img)
        elif t == "qr":
            img = epc_qr_image(self.db, self.doc, self.items) if self.is_re else None
            if img is not None and self.p:
                self.p.drawImage(QRectF(mm(x), mm(y), mm(w), mm(w)), img)
                if e.get("text"):
                    self.schreib(x - 10, y + w + 0.6, w + 20, e["text"], self.font(7), QColor("#6b7280"), "mitte")
        elif t == "daten":
            f, fw = self.schrift(e), self.schrift(e, fett=e["wert_fett"])
            for n, (l_, v) in enumerate(self.datenzeilen(e)):
                self.schreib(x, y + n * e["abstand"], w, l_, f, self.farbe(e["farbe"]))
                sp = min(e["spalte"], w - 5)
                self.schreib(x + sp, y + n * e["abstand"], w - sp, v, fw, self.farbe(e["wert_farbe"]), e["wert_ausr"])
        if self.page == 1:
            self.boxen[i] = (x, y, w, max(h, 1.0))

    def new_page(self):
        if self.p:
            self.w.newPage()
        self.page += 1
        self.fest()

    def erstes(self, t):
        return next(((i, e) for i, e in enumerate(self.el) if e["t"] == t), (None, None))

    def platz(self, y, h):
        if y + h <= self.BOTTOM:
            return y
        self.new_page()
        return self.TOP_NEXT

    def anfang(self):
        """Wo die Tabelle beginnt – rutscht nach unten, wenn Einleitung oder Adresse darüber länger ist."""
        _i, tab = self.erstes("tabelle")
        y = tab["y"] if tab else 120
        for e in self.el:
            if e["t"] in ("text", "daten") and e["y"] < y and (e.get("seite") or "erste") == "erste" or \
                    e["t"] in ("text", "daten") and e["y"] < y - 5:
                u = e["y"] + self.hoehe(e)
                if u + 3 > y and e["y"] < self.BOTTOM - 40:
                    y = u + 4
        return y

    # -- Ablauf
    def render(self):
        self.fest()
        if str(self.tpl.get("falzmarken", "1")) != "0":
            self.fold_marks()
        y = self.anfang()
        i, e = self.erstes("tabelle")
        if e:
            y = self.tabelle(i, e, y)
        for t, fn in (("summe", self.summe), ("hinweis", self.hinweis), ("schluss", self.schluss)):
            i, e = self.erstes(t)
            if e:
                y = fn(i, e, y + e["abstand"])
        return self.page

    def spalten(self, e):
        f = self.schrift(e)
        kf = self.schrift(e, e["kopf_size"], e["kopf_fett"])
        namen = dict(SPALTEN)
        titel = lambda k: (e.get("titel") or {}).get(k) or namen[k]
        sp = [k for k in e["spalten"] if k in namen] or ["beschreibung", "gesamt"]
        b = {}
        for k in sp:
            if k == "beschreibung":
                continue
            inh = [self.zelle(k, n, it) for n, it in enumerate(self.items)] or [""]
            b[k] = max([self.breite(titel(k), kf)] + [self.breite(s, f) for s in inh]) + (3 if k == "pos" else 6)
        rand = 2.0 if e["kopf_farbe"] or e["zebra"] else 0.0
        frei = max(e["w"] - 2 * rand - sum(b.values()), 30)
        x, out = e["x"] + rand, []
        for k in sp:
            w = b.get(k, frei)
            a = (e.get("ausr") or {}).get(k) or ("links" if k in ("pos", "beschreibung") else "rechts")
            out.append((k, titel(k), x, w, a))
            x += w
        return out

    @staticmethod
    def zelle(k, n, it):
        paus = (it["einheit"] or "").lower() == "pauschal"
        return {"pos": f"{n + 1}.", "menge": "pauschal" if paus else menge_fmt(it["menge"]) + (f" {it['einheit']}" if it["einheit"] else ""),
                "einzelpreis": geld(it["preis"]), "gesamt": geld(zeile(it["menge"], it["preis"]))}.get(k, "")

    def tabkopf(self, e, sp, y):
        f, lh = self.schrift(e, e["kopf_size"], e["kopf_fett"]), self.zeilenhoehe(dict(e, zeile=1.35), e["kopf_size"])
        h = lh + (4 if e["kopf_farbe"] else 2.4)
        if e["kopf_farbe"]:
            self.rect(e["x"], y, e["w"], h, self.farbe(e["kopf_farbe"]))
        for _k, t, x, w, a in sp:
            self.schreib(x, y + (h - lh) / 2 if e["kopf_farbe"] else y, w, t, f, self.farbe(e["kopf_text"]), a)
        if e["linie"]:
            self.hline(e["x"], e["x"] + e["w"], y + h, e["dicke"], self.farbe(e["linie"]))
        return y + h + 2.5

    def tabelle(self, i, e, y):
        sp, f, lh = self.spalten(e), self.schrift(e), self.zeilenhoehe(dict(e, zeile=1.3))
        y0 = y = self.platz(y, 25)
        y = self.tabkopf(e, sp, y)
        bw = next((w for k, _t, _x, w, _a in sp if k == "beschreibung"), 60) - 2
        for n, it in enumerate(self.items):
            t = self.umbruch(it["beschreibung"], f, bw) + (self.umbruch(it["details"], f, bw) if it["details"] else [])
            teil = 0
            while teil < len(t) or teil == 0:                 # sehr lange Beschreibungen dürfen über Seiten gehen
                rest = len(t) - teil
                if y + min(rest, 40) * lh + 2 > self.BOTTOM and (y > self.TOP_NEXT + 25 or self.page == 1):
                    self.new_page()
                    y = self.tabkopf(e, sp, self.TOP_NEXT)
                m = max(min(rest, int((self.BOTTOM - y - 2) / lh)), 1)
                if e["zebra"] and n % 2:
                    self.rect(e["x"], y - 1.4, e["w"], m * lh + 2.6, self.farbe(e["zebra"]))
                elif e["trenner"] and n and not teil:
                    self.hline(e["x"], e["x"] + e["w"], y - 1.8, e["trenn_dicke"], self.farbe(e["trenner"]))
                for k, _t, x, w, a in sp:
                    if k == "beschreibung":
                        for j, z in enumerate(t[teil:teil + m]):
                            self.schreib(x, y + j * lh, w, z, f, self.farbe(e["farbe"]), a)
                    elif not teil:
                        self.schreib(x, y, w, self.zelle(k, n, it), f, self.farbe(e["farbe"]), a)
                y += m * lh + 3.6
                teil += m
        if e["linie"]:
            self.hline(e["x"], e["x"] + e["w"], y - 1, e["dicke"], self.farbe(e["linie"]))
        if self.page == 1 or i not in self.boxen:
            self.boxen[i] = (e["x"], y0, e["w"], max((y if self.page == 1 else self.BOTTOM) - y0, 5))
        return y

    def summe(self, i, e, y):
        x, w, s = e["x"], e["w"], e["size"]
        lh = self.zeilenhoehe(dict(zeile=1.35), s)
        y = self.platz(y, lh * (2.6 if e["netto"] else 1.3) + 5)
        y0, total = y, self.gesamt()
        if e["netto"]:
            f = self.schrift(e, max(s - 1.5, 7), False)
            self.schreib(x, y, w, "Gesamtbetrag netto", f, QColor("#6b7280") if e["netto_farbe"] == "#000000" else self.farbe(e["netto_farbe"]))
            self.schreib(x, y, w, geld(total), f, self.farbe(e["netto_farbe"]), "rechts")
            y += lh + 2.4
        f = self.schrift(e, s, True)
        if e["balken"]:
            self.rect(x - 3, y - 1, w + 3 + min(3, 207 - x - w), lh + 4, self.farbe(e["balken"]))
            y += 1
        self.schreib(x, y, w, e["titel"] or "Gesamtbetrag", f, self.farbe(e["farbe"]))
        self.schreib(x, y, w, geld(total), f, self.farbe(e["farbe"]), "rechts")
        y += lh + (4 if e["balken"] else 2)
        if self.page == 1:
            self.boxen[i] = (x, y0, w, y - y0)
        return y

    def absatz(self, e, text, y, w=None):
        f, lh = self.schrift(e), self.zeilenhoehe(dict(e, zeile=1.45))
        z = self.umbruch(text, f, w or e["w"])
        if len(z) * lh < 60:
            y = self.platz(y, len(z) * lh)
        for t in z:
            y = self.platz(y, lh)
            self.schreib(e["x"], y, w or e["w"], t, f, self.farbe(e["farbe"]))
            y += lh
        return y

    def hinweis(self, i, e, y):
        t = (self.tpl.get("kleinunternehmer_text") or "").replace("\\n", "\n")
        if not t.strip():
            return y - e["abstand"]
        s = self.page
        e_ = self.absatz(e, t, y)
        if self.page == s == 1:
            self.boxen[i] = (e["x"], y, e["w"], e_ - y)
        return e_

    def absaetze(self):
        d = self.doc
        out = []
        if self.is_re:
            eigen = d["zahlungstext"] if "zahlungstext" in d.keys() else None
            t = eigen if eigen is not None else payment_text(self.tpl, d["datum"], d["faellig"])
            out += [p for p in t.split("\n\n") if p.strip()]
        if d["schluss"]:
            out.append(d["schluss"].replace("{gueltig}", iso_to_de(d["faellig"])))
        out.append((self.tpl.get("gruss") or "Mit freundlichen Grüßen") + "\n" + (self.own["name"] or ""))
        return [p.replace("\\n", "\n") for p in out]

    def schluss(self, i, e, y):
        y0, s = y, self.page
        qr = None
        if self.qr_wanted() and not self.erstes("qr")[1]:                # Haken „QR-Code“, aber kein eigenes QR-Element
            img = epc_qr_image(self.db, self.doc, self.items)
            if img is not None:
                y = self.platz(y, 32)
                xr = e["x"] + e["w"] - 26
                if self.p:
                    self.p.drawImage(QRectF(mm(xr), mm(y), mm(26), mm(26)), img)
                self.schreib(xr - 10, y + 26.6, 46, "Scannen & bezahlen", self.font(7), QColor("#6b7280"), "mitte")
                qr = (self.page, y + 31)
        for p in self.absaetze():
            y = self.absatz(e, p, y, e["w"] - 32 if qr and qr[0] == self.page and y < qr[1] else None) + 3
        if qr and qr[0] == self.page:
            y = max(y, qr[1])
        if s == 1:
            self.boxen[i] = (e["x"], y0, e["w"], max((y if self.page == 1 else self.BOTTOM) - y0, 5))
        return y


class FreiMahnung(Frei):
    """Zahlungserinnerung im Kleid der freien Vorlage."""

    def __init__(self, db, doc, items, writer, painter=None, rem=None):
        super().__init__(db, doc, items, writer, painter)
        self.rem = rem
        self.ersatz = dict(titel=db.setting(f"mahnung_titel_{rem['stufe']}", "Zahlungserinnerung"), anrede="", einleitung="", betreff="")

        for e in self.el:                    # „Zahlungserinnerung“ ist länger als „Rechnung“ – Schrift passend verkleinern
            if e["t"] == "text" and "{titel}" in e["text"]:
                n = e["text"].count("\n") + 1
                while e["size"] > 6 and len(self.umbruch(self.fuellen(e["text"]), self.schrift(e), e["w"])) > n:
                    e["size"] -= 0.5

    def render(self):
        self.fest()
        y = self.anfang()
        _i, e = self.erstes("schluss")
        e = e or neu("schluss")
        return _ReminderLayout.inhalt(self, y, lambda t, y: self.absatz(e, t, y), e["x"], e["x"] + e["w"])


# ------------------------------------------------------------------ Ausgangspunkte
def aus_stil(tpl):
    """Mitgelieferte Gestaltung als freies Layout nachgebaut – Startpunkt für eigene Änderungen."""
    st = (tpl.get("stil") or "klassisch").lower()
    a, g, dk = "akzent", "#6b7280", "#1f2937"
    b = float(tpl.get("logo_breite") or 17.6)
    n = neu
    kopf = [n("text", y=48, x=21, w=88, text="{absender}", size=7, farbe=g), n("text", x=21, y=56.5, w=85, text="{empfaenger}", size=10)]
    d_ = dict(x=125.3, y=47, w=69.7)
    fuss4 = lambda c, y: [
        n("text", x=20, y=y, w=41, size=7, farbe=c, seite="alle", text="{firma}\n{strasse}\n{plz} {ort}\n{land}"),
        n("text", x=64, y=y, w=41, size=7, farbe=c, seite="alle", text="Tel.: {tel}\n{email}\n{web}"),
        n("text", x=108, y=y, w=41, size=7, farbe=c, seite="alle", text="Bank: {bank}\nIBAN: {iban}\nBIC: {bic}"),
        n("text", x=152, y=y, w=43, size=7, farbe=c, seite="alle", text="UID: {uid}\nSteuer-Nr.: {steuernr}\nGISA: {gisa}")]
    seite = lambda y, c="#9ca3af", au="rechts": n("text", x=95 if au == "rechts" else 55, y=y, w=100, size=7, farbe=c, ausr=au, seite="alle",
                                                   text="Seite {seite}/{seiten}")
    ein = [n("text", x=20, y=122, w=175, text="{anrede}\n\n{einleitung}", size=10)]
    if st == "modern":
        return [n("logo", x=195 - b - 10, y=14, w=b + 10, h=15), n("text", x=20, y=15, w=110, text="{firma}", size=13, fett=True, farbe=a),
                n("text", x=20, y=21.8, w=110, size=8, farbe=g, text="{strasse} · {plz} {ort} · {email}"), n("flaeche", x=20, y=32, w=175, h=0.6),
                *kopf, n("daten", **d_), n("text", x=20, y=98, w=120, text="{titel}", size=22, fett=True, farbe=a),
                n("text", x=20, y=110, w=175, text="Nr. {nummer} · {betreff}", farbe=g), *ein,
                n("tabelle", x=18, w=179, y=145, kopf_farbe="#fdece7" if (tpl.get("akzent") or "").upper() == "#E74011" else "#f3f4f6", kopf_text=a,
                  kopf_fett=True, kopf_size=9, linie="", trenner="#e5e7eb"), n("summe"), n("hinweis"), n("schluss"),
                n("linie", x=20, y=271, w=175, seite="alle"), *fuss4(g, 273), seite(289)]
    if st == "minimal":
        return [n("logo", x=20, y=13, w=b + 14, h=13), n("text", x=115, y=14, w=80, size=8, farbe=g, ausr="rechts",
                                                          text="{firma}\n{strasse}\n{plz} {ort}\n{email}\n{tel}"),
                *kopf, n("daten", **dict(d_, size=7.5, wert_fett=False)), n("text", x=20, y=98, w=150, text="{titel}", size=24, farbe=dk),
                n("text", x=20, y=110.5, w=175, text="Nr. {nummer} · {betreff}", size=9.5, farbe=g), *ein,
                n("tabelle", y=145, kopf_text=g, kopf_size=8.5, linie="#d1d5db"), n("summe", balken="", farbe="#000000", titel="Gesamt", size=12),
                n("hinweis"), n("schluss"), n("linie", x=20, y=274, w=175, dicke=0.15, farbe="#d1d5db", seite="alle"),
                n("text", x=20, y=277, w=175, size=7.2, farbe=g, ausr="mitte", seite="alle",
                  text="{firma} · {strasse} · {plz} {ort} · {email}\n{bank} · IBAN {iban} · BIC {bic} · UID {uid} · Steuer-Nr. {steuernr}"),
                seite(287, au="mitte")]
    if st == "elegant":
        s = dict(schrift="Georgia")
        return [n("logo", x=90, y=9, w=30, h=14), n("text", x=40, y=26.5, w=130, text="{firma}", size=11, farbe=a, ausr="mitte", sperr=20, **s),
                n("linie", x=70, y=34, w=70, dicke=0.25), n("linie", x=70, y=34.9, w=70, dicke=0.25), *kopf,
                n("daten", **dict(d_, farbe=a, wert_fett=False)), n("text", x=20, y=99, w=170, text="{titel}", size=18, farbe=a, ausr="mitte", sperr=20, **s),
                n("text", x=20, y=109.5, w=170, text="Nr. {nummer} · {betreff}", size=9.5, farbe=g, ausr="mitte", **s), *ein,
                n("linie", x=20, y=143.6, w=175, dicke=0.25), n("tabelle", y=145, kopf_text=a, kopf_size=8, linie=a),
                n("summe", balken="", farbe="#000000", size=12, **s), n("hinweis"), n("schluss"), n("linie", x=70, y=274, w=70, dicke=0.25, seite="alle"),
                n("text", x=20, y=277, w=170, size=7.2, farbe=g, ausr="mitte", seite="alle",
                  text="{firma} · {strasse} · {plz} {ort} · {email}\n{bank} · IBAN {iban} · BIC {bic} · UID {uid} · Steuer-Nr. {steuernr}", **s),
                seite(287, au="mitte")]
    if st == "kraeftig":
        return [n("flaeche", x=0, y=0, w=210, h=17), n("text", x=20, y=5.4, w=110, text="{firma}", size=12, fett=True, farbe="#ffffff"),
                n("text", x=95, y=5.4, w=100, text="{titel}", size=12, fett=True, farbe="#ffffff", ausr="rechts", sperr=15),
                n("logo", x=195 - b - 10, y=22, w=b + 10, h=14), *kopf, n("daten", **d_),
                n("text", x=20, y=99.5, w=175, text="{titel} {nummer}", size=17, fett=True, farbe=dk), n("flaeche", x=20, y=110, w=22, h=1.3),
                n("text", x=46, y=108.4, w=140, text="{betreff}", size=9.5, farbe=g), *ein,
                n("tabelle", x=18, w=179, y=145, kopf_farbe=a, kopf_text="#ffffff", kopf_fett=True, kopf_size=9, linie="", zebra="#f5f6f8"),
                n("summe"), n("hinweis"), n("schluss"), *fuss4(g, 268), n("flaeche", x=0, y=287, w=210, h=10, seite="alle"),
                n("text", x=20, y=290, w=90, text="{email}", size=7.5, farbe="#ffffff", seite="alle"), seite(290, "#ffffff")]
    if st == "kompakt":
        return [n("logo", x=20, y=14, w=b + 14, h=16), n("text", x=115, y=13.5, w=80, size=8.5, farbe=g, ausr="rechts",
                                                          text="{firma}\n{strasse}\n{plz} {ort}\nTel. {tel}\n{email}"),
                *kopf, n("flaeche", x=125, y=44.5, w=70, h=26, farbe="#f6f7f9", rund=2), n("daten", **dict(d_, x=128, w=64)),
                n("flaeche", x=20, y=100, w=80, h=9.5, rund=4.7), n("text", x=25, y=101.8, w=73, text="{titel} Nr. {nummer}", size=11.5, fett=True,
                                                                     farbe="#ffffff"), n("text", x=105, y=102, w=90, text="{betreff}", farbe=g), *ein,
                n("tabelle", x=18, w=179, y=145, kopf_farbe="#f3f4f6", kopf_text=dk, kopf_fett=True, kopf_size=9, linie="", trenner="#e5e7eb"),
                n("summe", balken="#f6f7f9", farbe=a), n("hinweis"), n("schluss"), n("linie", x=20, y=271, w=175, dicke=0.15, farbe="#e5e7eb", seite="alle"),
                *fuss4(g, 273), seite(289)]
    return [n("logo", x=191.6 - b - 10, y=16.8, w=b + 10, h=14), *kopf, n("daten", **dict(d_, y=48.7, size=7.5, farbe="#000000", wert_farbe="#000000",
                                                                                  wert_fett=False, wert_ausr="links", felder=["nummer", "datum", "lieferdatum",
                                                                                                                             "kundennr", "name"])),
            n("text", x=20, y=105.6, w=175, text="{titel} Nr. {nummer} · {betreff}", size=14, sperr=8), *ein, n("tabelle", y=145),
            n("summe", x=20, w=175, balken="", farbe="#000000", size=10), n("hinweis", size=10, farbe="#000000"), n("schluss"),
            *[dict(e, farbe=a, size=7.5) for e in fuss4(a, 268)], seite(286, "#000000")]


def leer():
    """Leeres Blatt mit dem Nötigsten."""
    n = neu
    return [n("logo", x=160, y=15, w=35, h=18), n("text", x=20, y=15, w=100, text="{firma}\n{strasse}\n{plz} {ort}", size=9),
            n("text", x=21, y=56.5, w=85, text="{empfaenger}"), n("daten", x=125, y=47), n("text", x=20, y=100, w=175, text="{titel}", size=18, fett=True),
            n("text", x=20, y=120, w=175, text="{anrede}\n\n{einleitung}"), n("tabelle", y=145), n("summe"), n("hinweis"), n("schluss"),
            n("text", x=20, y=280, w=175, size=7, farbe="#6b7280", ausr="mitte", seite="alle", text="IBAN {iban} · BIC {bic} · {email} · Seite {seite}/{seiten}")]
