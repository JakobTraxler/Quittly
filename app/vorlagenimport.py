"""Aus einer vorhandenen Rechnung (PDF, Foto, Bildschirmfoto) eine Vorlage bauen: Farbflächen, Linien, Schriften, Farben und Plätze
werden übernommen; Kundendaten und Beträge nie. Eigene Angaben kommen immer aus Einstellungen → Firma. Klappt ohne KI; ist sie
eingerichtet, hilft sie beim Zuordnen."""
import json
import re
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from . import erkennung as E
from . import freilayout as F

PT = 25.4 / 72


class Teil:
    """Ein Textstück in mm: Text, Platz, Schrift."""

    def __init__(self, t, x, y, w, h, size, schrift="", fett=False, kursiv=False, farbe="#000000"):
        self.t, self.x, self.y, self.w, self.h, self.size = t, x, y, w, h, size
        self.schrift, self.fett, self.kursiv, self.farbe = schrift, fett, kursiv, farbe
        self.x1, self.y1 = x + w, y + h


def _farbe(c):
    """Farbwert aus einem PDF (Grau, RGB, CMYK) → #rrggbb"""
    try:
        if c is None:
            return "#000000"
        if isinstance(c, (int, float)):
            c = (c,)
        c = [max(0.0, min(float(x), 1.0)) for x in c]
        if len(c) == 1:
            c = c * 3
        elif len(c) == 4:
            c = [(1 - c[i]) * (1 - c[3]) for i in range(3)]
        return "#%02x%02x%02x" % tuple(round(x * 255) for x in c[:3]) if len(c) == 3 else "#000000"
    except (TypeError, ValueError):
        return "#000000"


def _hell(f):
    c = QColor(f)
    return (c.red() * 299 + c.green() * 587 + c.blue() * 114) / 1000


# ------------------------------------------------------------------ Lesen
def aus_pdf(pfad):
    """(Teile, Flächen, Linien, Bilder, weitere Seiten?) der ersten Seite"""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LAParams, LTChar, LTContainer, LTCurve, LTImage, LTLine, LTRect, LTTextLine
    seiten = list(extract_pages(str(pfad), maxpages=2, laparams=LAParams(boxes_flow=None)))
    if not seiten:
        raise ValueError("Das PDF hat keine Seite.")
    s = seiten[0]
    fx, fy = 210 / s.width, 297 / s.height
    teile, flaechen, linien, bilder = [], [], [], []

    def box(o):
        return o.x0 * fx, (s.height - o.y1) * fy, (o.x1 - o.x0) * fx, (o.y1 - o.y0) * fy

    def zeile(l_):
        zs, vor, leer = [], None, False
        for c in l_:
            if not c.get_text().strip():              # Leerzeichen
                leer = True
                continue
            if not isinstance(c, LTChar):
                continue
            if vor is not None and c.x0 - vor.x1 > 1.1 * c.size:
                fertig(zs)
                zs = []
            elif vor is not None and (leer or c.x0 - vor.x1 > 0.3 * c.size):
                zs.append(" ")
            zs.append(c)
            vor, leer = c, False
        fertig(zs)

    def fertig(zs):
        cs = [c for c in zs if not isinstance(c, str)]
        if not cs:
            return
        t = "".join(c if isinstance(c, str) else c.get_text() for c in zs)
        t = re.sub(r"[\ue000-\uf8ff]", "", t.replace("\ue088", "-").replace("\ue092", ":")).strip()
        c = max(cs, key=lambda c: sum(1 for d in cs if d.fontname == c.fontname))
        n = c.fontname.split("+")[-1]
        gs = c.graphicstate
        y0, y1 = min(c.y0 for c in cs), max(c.y1 for c in cs)
        size = c.size * 0.88 if (y1 - y0) > 0 else c.size
        teile.append(Teil(t, cs[0].x0 * fx, (s.height - y1) * fy, (cs[-1].x1 - cs[0].x0) * fx, (y1 - y0) * fy, round(min(size, 60), 1),
                          _familie(n), bool(re.search(r"(?i)bold|black|heavy|semib|demi", n)), bool(re.search(r"(?i)ital|obliq", n)),
                          _farbe(getattr(gs, "ncolor", None))))

    def tief(o):
        if isinstance(o, LTTextLine):
            zeile(o)
        elif isinstance(o, LTImage):
            bilder.append(box(o))
        elif isinstance(o, LTLine):
            x, y, w, h = box(o)
            if w > 8 or h > 8:
                linien.append((x, y, w, h, max((o.linewidth or 0.5) * fx, 0.08), _farbe(o.stroking_color)))
        elif isinstance(o, LTCurve):                   # auch LTRect
            x, y, w, h = box(o)
            if o.fill:
                f = _farbe(o.non_stroking_color)
                if h < 0.9 and w > 8 or w < 0.9 and h > 8:
                    linien.append((x, y + h / 2, w, 0, max(h, 0.1), f) if w > h else (x + w / 2, y, 0, h, max(w, 0.1), f))
                elif w * h > 6 and _hell(f) < 253:
                    punkte = None
                    if not isinstance(o, LTRect) and len(o.pts) > 2 and w > 0 and h > 0:
                        punkte = [((px * fx - x) / w, ((s.height - py) * fy - y) / h) for px, py in o.pts]
                        if len(punkte) <= 6 and all(min(a, 1 - a) < 0.02 and min(b, 1 - b) < 0.02 for a, b in punkte):
                            punkte = None
                    flaechen.append((x, y, w, h, f, punkte))
            elif o.stroke and isinstance(o, LTRect) and w > 20 and h > 5:
                f, d = _farbe(o.stroking_color), max((o.linewidth or 0.5) * fx, 0.1)
                linien.extend([(x, y, w, 0, d, f), (x, y + h, w, 0, d, f), (x, y, 0, h, d, f), (x + w, y, 0, h, d, f)])
        elif isinstance(o, LTContainer):
            for k in o:
                tief(k)
    tief(s)
    return teile, flaechen, linien, bilder


_FAM = None


def _familie(n):
    """Schrift aus dem PDF, wenn sie auf diesem Computer installiert ist – sonst eine ähnliche."""
    global _FAM
    if _FAM is None:
        _FAM = {re.sub(r"[^a-z0-9]", "", f.lower()): f for f in QFontDatabase.families()}
    k = re.sub(r"[^a-z0-9]", "", re.split(r"[-,]", n)[0].lower())
    k = re.sub(r"(psmt|mt|ps|regular|bold|italic)$", "", k)
    if k in _FAM:
        return _FAM[k]
    t = [f for a, f in _FAM.items() if len(k) >= 5 and (a.startswith(k) or k.startswith(a) and len(a) >= 5)]
    if t:
        return min(t, key=len)
    if re.search(r"(?i)times|georgia|garamond|serif|roman|cambria|minion|book", n) and not re.search(r"(?i)sans", n):
        return "Georgia"
    return "Arial" if re.search(r"(?i)arial|helvet|liberation|segoe|calibri|verdana|tahoma", n) else ""


def aus_bild(pfad, ordner):
    """Wie aus_pdf, aber für Fotos und Bildschirmfotos: Text über die Texterkennung, Farbflächen aus den Bildpunkten."""
    b = E.bild_vorbereiten(pfad, ordner, 2400)
    if not b:
        raise ValueError("Das Bild lässt sich nicht öffnen.")
    img = QImage(str(b)).convertToFormat(QImage.Format_RGB32)
    B, H = img.width(), img.height()
    fx = 210 / B
    fy = 297 / H if 1.3 < H / B < 1.53 else fx
    bits = memoryview(img.constBits())
    bpl = img.bytesPerLine()

    def px(x, y):
        o = y * bpl + x * 4
        return bits[o + 2], bits[o + 1], bits[o]
    # Farbflächen: Raster 1 mm, zusammenhängende Felder ähnlicher Farbe
    N, M = 210, min(int(H * fy), 297)
    ras = {}
    for j in range(M):
        y = min(int((j + 0.5) / fy), H - 1)
        for i in range(N):
            x = min(int((i + 0.5) / fx), B - 1)
            r, g, bl = px(x, y)
            if not (r > 240 and g > 240 and bl > 240) and not (max(r, g, bl) < 90):
                ras[(i, j)] = (r, g, bl)
    flaechen, linien, weg = [], [], set()
    for start in ras:
        if start in weg:
            continue
        f0 = ras[start]
        grp, offen = [], [start]
        weg.add(start)
        while offen:
            p = offen.pop()
            grp.append(p)
            for q in ((p[0] + 1, p[1]), (p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0], p[1] - 1)):
                if q in ras and q not in weg and sum(abs(a - b_) for a, b_ in zip(ras[q], f0)) < 42:
                    weg.add(q)
                    offen.append(q)
        if len(grp) < 60:
            continue
        xs, ys = [p[0] for p in grp], [p[1] for p in grp]
        x, y, w, h = min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        far = "#%02x%02x%02x" % tuple(sorted(ras[p][k] for p in grp)[len(grp) // (8 if h <= 2 else 2)] for k in range(3))
        zeilen = {}
        for a, c in grp:
            r0 = zeilen.setdefault(c, [a, a])
            r0[0], r0[1] = min(r0[0], a), max(r0[1], a)
        umriss = sum(r1 - r0 + 1 for r0, r1 in zeilen.values())
        if h <= 2 and w > 20:
            linien.append((x, y + h / 2, w, 0, 0.4, far))
        elif umriss < 0.35 * w * h and len(grp) < 0.35 * w * h or len(grp) < 0.4 * umriss:
            continue                                        # Schrift oder Logo, keine Fläche
        elif umriss > 0.93 * w * h:
            flaechen.append((x, y, w, h, far, None))
        else:
            re_ = sorted(zeilen)
            li = [((zeilen[c][0] - x) / w, (c - y + (c == re_[-1])) / h) for c in re_]
            rs = [((zeilen[c][1] + 1 - x) / w, (c - y + (c == re_[-1])) / h) for c in re_]
            flaechen.append((x, y, w, h, far, _glatt(li) + _glatt(rs)[::-1]))
    # Text: normal lesen, dann blasse Schrift (stark verdunkelt) und helle Schrift auf dunklen Flächen (umgekehrt) nachholen
    ws = E.ocr(b)

    def nach(bild, dx=0, dy=0):
        p = Path(ordner) / "nach.png"
        bild.save(str(p))
        for w in E.ocr(p):
            w.x0, w.x1, w.y0, w.y1 = w.x0 + dx, w.x1 + dx, w.y0 + dy, w.y1 + dy
            if re.search(r"\w{2}|\d", w.t) and not any(min(v.x1, w.x1) - max(v.x0, w.x0) > 0 and min(v.y1, w.y1) - max(v.y0, w.y0) > 0 for v in ws):
                ws.append(w)
    for x, y, w, h, far, _p in flaechen:
        if 4 <= h <= 30 and w > 25 and _hell(far) < 175:
            # helle Schrift → schwarz auf weiß: was deutlich heller als die Fläche ist, ist Schrift
            c = img.copy(int(x / fx), int(y / fy), int(w / fx), int(h / fy)).convertToFormat(QImage.Format_Grayscale8)
            nach(_dunkel(c, (_hell(far) + 255) / 2, umgekehrt=True), int(x / fx), int(y / fy))
    grau = img.convertToFormat(QImage.Format_Grayscale8)
    nach(_dunkel(grau))
    teile = []
    for z in E._zeilen(ws):
        stueck = []
        for w in z:
            if stueck and (w.x0 - stueck[-1].x1 > 1.6 * (w.y1 - w.y0) or re.fullmatch(r"(?i)pos\.?|position", stueck[-1].t)):
                teile.append(_teil_bild(stueck, px, fx, fy, B, H))
                stueck = []
            stueck.append(w)
        teile.append(_teil_bild(stueck, px, fx, fy, B, H))
    teile = [t for t in teile if t]
    # Kleine Farbflecken ganz oben sind ein Logo – dort kommt das eigene hin
    bilder = []
    klein = [f for f in flaechen if f[1] < 60 and f[2] < 70 and f[3] < 45]
    if klein:
        flaechen = [f for f in flaechen if f not in klein]
        grund = next((f[4] for f in flaechen if f[0] <= klein[0][0] and f[1] <= klein[0][1] and f[0] + f[2] >= klein[0][0] + klein[0][2]), "#ffffff")
        q = QColor(grund)
        x0, y0 = min(f[0] for f in klein), min(f[1] for f in klein)
        x1, y1 = max(f[0] + f[2] for f in klein), max(f[1] + f[3] for f in klein)

        def belegt(i):
            return 0 <= i < N and any(sum(abs(a - b_) for a, b_ in zip(px(min(int((i + 0.5) / fx), B - 1), min(int((j + 0.5) / fy), H - 1)),
                                                                    (q.red(), q.green(), q.blue()))) > 120 for j in range(int(y0), int(y1)))
        while x0 > 2 and any(belegt(int(x0) - d) for d in range(1, 6)):
            x0 -= 1
        while x1 < 208 and any(belegt(int(x1) + d) for d in range(0, 6)):
            x1 += 1
        bilder.append((x0, y0, x1 - x0, y1 - y0))
        teile = [t for t in teile if not (t.x1 > x0 - 1 and t.x < x1 + 1 and t.y1 > y0 and t.y < y1)]
    qr = next((t for t in teile if re.search(r"(?i)banking|scannen|qr-?code", t.t) and t.y > 100), None)
    if qr:
        x = min(max((qr.x + qr.x1) / 2 - 12, 5), 180)
        bilder.append((x, qr.y - 26, 24, 24))
        teile = [t for t in teile if not (t.x1 > x - 1 and t.x < x + 25 and qr.y - 27 < t.y < qr.y + 8)]
    kanten = [(f[0], f[0] + f[2], y) for f in flaechen for y in (f[1], f[1] + f[3])]
    linien = [l_ for l_ in linien if not any(abs(l_[1] - y) < 1.8 and l_[0] > a - 3 and l_[0] + l_[2] < b_ + 3 for a, b_, y in kanten)]
    return teile, flaechen, linien, bilder


def _dunkel(grau, grenze=205, umgekehrt=False):
    """Alles, was nicht fast weiß ist, schwarz machen – so wird auch hellgraue Schrift lesbar."""
    out = QImage(grau.size(), QImage.Format_Grayscale8)
    tab = bytes(0 if (i < grenze) != umgekehrt else 255 for i in range(256))
    d = bytes(grau.constBits()).translate(tab)
    memoryview(out.bits())[:len(d)] = d
    return out


_MASS = {}


def _teil_bild(ws, px, fx, fy, B, H):
    if not ws:
        return None
    x0, y0, x1, y1 = ws[0].x0, min(w.y0 for w in ws), ws[-1].x1, max(w.y1 for w in ws)
    t = " ".join(w.t for w in ws)
    if x1 <= x0 or not re.search(r"\w", t):
        return None
    r_ = max(2, int((y1 - y0) * 0.2))
    rand = [px(min(max(int(x), 0), B - 1), min(max(int(y), 0), H - 1)) for y in (y0 - r_, y1 + r_) for x in _schritte(x0, x1, 60)]
    g = [sorted(p[i] for p in rand)[len(rand) // 2] for i in range(3)]
    pk = [px(min(int(x), B - 1), min(int(y), H - 1)) for y in _schritte(y0, y1, 16) for x in _schritte(x0, x1, 120)]
    pk.sort(key=lambda p: -sum(abs(p[i] - g[i]) for i in range(3)))
    r = pk[len(pk) // 60]
    if max(r) - min(r) < 40:
        r = (0, 0, 0) if sum(r) < 330 else (255, 255, 255) if sum(r) > 690 and sum(g) < 600 else r
    if "m" not in _MASS:                            # Schriftgröße aus der Breite – genauer als aus der Höhe der Texterkennung
        f = QFont("Arial")
        f.setPixelSize(100)
        _MASS["m"] = QFontMetricsF(f)
    size = (x1 - x0) * fx / max(_MASS["m"].horizontalAdvance(t) / 100, 0.1) / PT
    size = round(max(min(size, (y1 - y0) * fy / PT * 1.7, 60), 5) * 2) / 2
    mitte = (y0 + y1) / 2 * fy
    return Teil(t, x0 * fx, mitte - size * PT * 0.68, (x1 - x0) * fx, size * PT * 1.36, size, "Arial", False, False, "#%02x%02x%02x" % r)


def _schritte(a, b, n):
    return [a + (b - a) * i / n for i in range(n + 1)]


def _glatt(p, tol=0.02):
    """Punkte auf geraden Kanten weglassen (Douglas-Peucker)."""
    if len(p) < 3:
        return p
    (ax, ay), (bx, by) = p[0], p[-1]
    n = max(((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5, 1e-9)
    d, i = max((abs((by - ay) * x - (bx - ax) * y + bx * ay - by * ax) / n, i) for i, (x, y) in enumerate(p[1:-1], 1))
    return _glatt(p[:i + 1], tol)[:-1] + _glatt(p[i:], tol) if d > tol else [p[0], p[-1]]


# ------------------------------------------------------------------ Verstehen
_KOPF = {"pos": r"pos(ition)?\.?|nr\.?|#", "beschreibung": r"beschreibung|bezeichnung|leistung|artikel|description|item|produkt|text",
         "menge": r"menge|anzahl|qty|quantity|stunden|std\.?|einheit", "einzelpreis": r"einzelpreis|e-?preis|preis|unit price|satz|einzel|price|rate",
         "gesamt": r"gesamtpreis|gesamt|betrag|summe|total|amount|netto"}
_MEHR = {"betreff": "betreff", "ansprechpartner": "name", "ihransprechpartner": "name", "rechnungsnr": "nummer"}
_FELDLABEL = {"nummer": "nummer", "kundennummer": "kundennr", "datum": "datum", "lieferdatum": "lieferdatum", "faellig": "faellig"}


def bauen(teile, flaechen, linien, bilder, g, r, db, ki=None):
    """Bausteine → (Layout, Akzentfarbe, Hinweise)"""
    from .importer import _empfaenger
    n = F.neu
    hin, el, weg = [], [], set()
    nah = lambda a, b, t=3: abs(a - b) < t
    # ---- Tabelle finden
    kopf, tabkopf = None, {}
    for t in teile:
        reihe = [x for x in teile if nah((x.y + x.y1) / 2, (t.y + t.y1) / 2, 1.8)]
        art = {}
        for x in reihe:
            for k, rx in _KOPF.items():
                if k not in art and any(re.fullmatch(r"(?i)\s*(" + rx + r")(\s*\(?(€|eur|netto|brutto|ust|mwst|%)\)?)*\s*:?", t_)
                                        for t_ in (x.t, x.t.replace(" ", ""))):
                    art[k] = x
                    break
        if len(art) >= 2 and "beschreibung" in art and len(art) > len(tabkopf):
            kopf, tabkopf = reihe, art
    y_tab = min(x.y for x in kopf) if kopf else 125.0
    y_tabk = max(x.y1 for x in kopf) if kopf else 130.0
    summen = [x for x in teile if x.y > y_tabk and re.match(r"(?i)\s*(gesamt|summe|total|rechnungsbetrag|zu zahlen|endbetrag|brutto)", x.t) and x not in (kopf or [])]
    y_fuss = 262.0
    s = max(summen, key=lambda x: (x.size, x.fett, x.y)) if summen else None
    zwi = [x for x in teile if re.match(r"(?i)\s*(zwischensumme|netto|summe netto|gesamtbetrag netto|total net|mwst|ust|gesamt|summe)", x.t) and x.y > y_tabk]
    y_sum = min([x.y for x in zwi + summen] or [y_tabk + 40])
    y_ende = s.y1 if s else y_sum
    # ---- Fußbereich: unterster zusammenhängender Block
    unten = sorted((x for x in teile if x.y > max(y_ende + 6, 235)), key=lambda x: -x.y1)
    f_unten = [f for f in flaechen if f[1] > 235 and f[2] > 120]
    if unten:
        y_fuss, letzte = unten[0].y, unten[0].y
        for x in unten:
            if letzte - x.y1 > 7:
                break
            y_fuss, letzte = min(y_fuss, x.y), x.y
    if f_unten:
        y_fuss = min(y_fuss, min(f[1] for f in f_unten))
    alle = lambda y: "alle" if y >= y_fuss - 2 else "erste"
    # ---- Flächen und Linien
    def hinter(x, y, ty):
        return next((f for f in flaechen if f[0] - 1 <= x <= f[0] + f[2] + 1 and f[1] - 1 <= (y + ty) / 2 <= f[1] + f[3] + 1 and f[3] < 25), None)
    f_kopf = hinter(tabkopf["beschreibung"].x, y_tab, y_tabk) if tabkopf else None
    f_sum = hinter(s.x, s.y, s.y1) if s else None
    zebra, links_k = "", []
    for f in flaechen:
        x, y, w, h, far, pk = f
        if f is f_kopf or f is f_sum or kopf and h < 25 and y < y_tabk and y + h > y_tab and y_tab - y < 12:
            links_k.append((x, x + w))
            continue
        if y > y_tab - 1 and y + h < y_ende + 3 and y > y_tabk - 2:
            if w > 100:
                zebra = far
            continue
        el.append(n("flaeche", x=round(x, 1), y=round(y, 1), w=round(w, 1), h=round(h, 1), farbe=far, punkte=[(round(a, 3), round(b, 3)) for a, b in pk] if pk else None,
                    seite=alle(y)))
    if len(el) > 60:
        el = sorted(el, key=lambda e: -e["w"] * e["h"])[:60]
        hin.append("sehr viele Zierelemente – nur die größten übernommen")
    tl = [l_ for l_ in linien if y_tab - 6 < l_[1] < y_ende + 2]
    for x, y, w, h, d, far in linien:
        if (x, y, w, h, d, far) not in tl:
            el.append(n("linie", x=round(x, 1), y=round(y, 1), w=round(w, 1), h=round(h, 1), dicke=round(min(max(d, 0.1), 3), 2), farbe=far, seite=alle(y)))
    # ---- Logo, QR
    b_ = sorted((b for b in bilder if b[2] > 6 and b[3] > 4), key=lambda b: -b[2] * b[3])
    logo = next((b for b in b_ if b[1] < 95 and b[2] < 150), None)
    for b in b_:
        if b is logo:
            continue
        if 0.9 < b[2] / b[3] < 1.1 and 15 < b[2] < 60 and b[1] > 90:
            el.append(n("qr", x=round(b[0], 1), y=round(b[1], 1), w=round(b[2], 1)))
        else:
            hin.append("ein Bild im Original wurde nicht übernommen (über „+ Element“ kannst du eines einfügen)")
    if logo:
        el.append(n("logo", x=round(logo[0], 1), y=round(logo[1], 1), w=round(logo[2], 1), h=round(logo[3], 1), seite=alle(logo[1])))
    # ---- Textstücke
    def st(x, **k):
        return dict(size=x.size, schrift=x.schrift, fett=x.fett, kursiv=x.kursiv, farbe=x.farbe, **k)
    if kopf:
        weg |= {id(x) for x in teile if y_tab - 1 <= x.y <= y_ende + 1}
    # Kunde
    adr = (_empfaenger(g, db) or "").split("\n")
    kunde = []
    for z in adr:
        t = next((x for x in teile if z and E._norm(z) and E._norm(z) == E._norm(x.t) and id(x) not in weg), None) or \
            next((x for x in teile if len(E._norm(z)) > 5 and E._norm(z) in E._norm(x.t) and id(x) not in weg), None)
        if t:
            kunde.append(t)
    if len(kunde) < 2:                              # ohne Postleitzahl: der Block links oben mit mindestens drei Zeilen
        for t in sorted((t for t in teile if t.x < 70 and 38 < t.y < min(100, y_tab - 20) and id(t) not in weg and len(t.t) < 45), key=lambda t: t.y):
            if not kunde or nah(t.x, kunde[0].x, 2) and t.y - kunde[-1].y < 8 and nah(t.size, kunde[-1].size, 2.5):
                kunde.append(t)
            elif len(kunde) < 3:
                kunde = [t]
        kunde = kunde if len(kunde) >= 3 else []
    if len(kunde) >= 2:
        k0 = kunde[-1]
        x, y = min(t.x for t in kunde), min(t.y for t in kunde)
        for t in teile:                             # Land unter der Ortszeile gehört dazu
            if nah(t.x, k0.x, 2) and 0 < t.y - k0.y < 8 and re.fullmatch(r"(?i)österreich|austria|deutschland|germany|schweiz|italien", t.t.strip()):
                kunde.append(t)
        weg |= {id(t) for t in kunde}
        el.append(n("text", x=round(x, 1), y=round(y, 1), w=85, text="{empfaenger}", zeile=_abstand(kunde), **st(k0)))
    else:
        el.append(n("text", x=21, y=56.5, w=85, text="{empfaenger}"))
        hin.append("Kundenadresse nicht sicher erkannt – sie steht an der üblichen Stelle fürs Fensterkuvert")
    # Titel
    eng = lambda x: E._norm(x.t)
    tit = [x for x in teile if id(x) not in weg and re.match(r"(rechnung|invoice|angebot|faktura|honorarnote)", eng(x)) and len(x.t) < 60
           and not re.match(r"rechnungs?(nr$|nummer|datum|betrag)", eng(x)) and x.y < y_tab and (x.size >= 9)
           and not (E._ALLE.get(re.sub(r"\d.*", "", eng(x))) and x.size < 11)]
    tt = max(tit, key=lambda x: x.size) if tit else None
    if tt and tt.size >= 9:
        weg.add(id(tt))
        mit = bool(re.search(r"\d", tt.t))
        nr = next((x for x in teile if id(x) not in weg and nah((x.y + x.y1) / 2, (tt.y + tt.y1) / 2, 2) and 0 < x.x - tt.x1 < 12 and re.search(r"\d", x.t)), None)
        if nr:
            weg.add(id(nr))
            mit = True
        re_b = tt.x > 110 and tt.x1 > 170
        gross = tt.t.isupper()
        el.append(n("text", x=round(20 if not re_b and tt.x < 25 else min(tt.x, 100) if re_b else tt.x, 1), y=round(tt.y, 1), w=round((tt.x1 - min(tt.x, 100)) if re_b
                    else max(tt.w + 25, 100), 1), text=("{titel} Nr. {nummer}" if mit else "{titel}"), ausr="rechts" if re_b else "links", **st(tt)))
        if gross:
            hin.append("Der Titel stand in Großbuchstaben – ändern kannst du ihn in der Vorlage unter „Titel im Dokument“")
    # Rechnungsdaten
    meta, wert = [], []
    for x in teile:
        if id(x) in weg or x.y > y_tab:
            continue
        m = re.match(r"\s*([A-Za-zÄÖÜäöü.\- ]{4,28}?)\s*[:.]?\s*((?:\S*\d\S*).*)?$", x.t)
        k = E._ALLE.get(E._norm(m.group(1))) if m else None
        if k in _FELDLABEL:
            meta.append((_FELDLABEL[k], x, m.group(1).strip().rstrip(":"), m.group(2)))
            continue
        m = re.match(r"\s*(Betreff|(?:Ihr )?Ansprechpartner)\s*:?\s*(\S.*)?$", x.t)
        if m:
            meta.append((_MEHR[E._norm(m.group(1))], x, m.group(1), m.group(2)))
    if len(meta) > 2:                               # gleiche Angabe doppelt (z. B. „Rechnung Nr. 1001“ als Überschrift): die abseits stehende weg
        mitte = sorted(m[1].x1 for m in meta)[len(meta) // 2]
        dop = {m[0] for m in meta if sum(1 for q in meta if q[0] == m[0]) > 1}
        for f_ in dop:
            gl = sorted((m for m in meta if m[0] == f_), key=lambda m: abs(m[1].x1 - mitte))
            meta = [m for m in meta if m[0] != f_ or m is gl[0]]
    if meta:
        x0, y0 = min(m[1].x for m in meta), min(m[1].y for m in meta)
        ue = [m for m in meta if nah(m[1].y, meta[0][1].y, 2)]
        quer = len(ue) >= 2 and ue is not None and len({round(m[1].y) for m in meta}) < len(meta)
        for f_, x, lab, v in meta:
            weg.add(id(x))
            if v is None:                         # Wert steht rechts daneben oder darunter
                re_ = [y for y in teile if id(y) not in weg and nah((y.y + y.y1) / 2, (x.y + x.y1) / 2, 2) and 0 < y.x - x.x1 < 60 and (re.search(r"\d", y.t) or f_ in ("name", "betreff"))]
                un = [y for y in teile if id(y) not in weg and 0 < y.y - x.y < 14 and y.x < x.x1 + 8 and y.x1 > x.x - 4 and (quer or re.search(r"\d", y.t))] if quer or f_ not in ("name", "betreff") else []
                w = min(re_, key=lambda y: y.x) if re_ and not quer else min(un, key=lambda y: y.y) if un else None
                if w:
                    weg.add(id(w))
                    wert.append(w)
                    if quer:
                        el.append(n("text", x=round(x.x, 1), y=round(x.y, 1), w=max(round(x.w + 12, 1), 30), text=lab, **st(x)))
                        el.append(n("text", x=round(w.x, 1), y=round(w.y, 1), w=max(round(w.w + 12, 1), 32), text="{%s}" % f_, **st(w)))
        if not quer:
            l0, w0 = meta[0][1], wert[0] if wert else meta[0][1]
            ys = sorted({round(m[1].y, 1) for m in meta})
            ab = min([b - a for a, b in zip(ys, ys[1:]) if b - a > 2] or [5.4])
            x1 = max([w.x1 for w in wert] or [m[1].x1 for m in meta])
            rechts = len(wert) > 1 and max(w.x1 for w in wert) - min(w.x1 for w in wert) < 1 < max(w.x for w in wert) - min(w.x for w in wert)
            sp = min(w.x for w in wert) - x0 if wert else max(m[1].w for m in meta) * 0.6
            felder = list(dict.fromkeys(m[0] for m in meta))
            namen = {m[0]: m[2] for m in meta if len(m[2]) > 3}
            for f_ in ("nummer", "datum", "lieferdatum"):
                if f_ not in felder and not (f_ == "nummer" and any("{nummer}" in str(e.get("text")) for e in el)):
                    felder.append(f_)
            breit = max(x1 - x0, 50) if rechts else max(x1 - x0, sp + 28)
            sp = min(sp, breit - 28)
            el.append(n("daten", x=round(min(x0, 208 - breit), 1), y=round(y0, 1), w=round(breit, 1), size=l0.size, schrift=l0.schrift, farbe=l0.farbe,
                        fett=l0.fett, wert_farbe=w0.farbe, wert_fett=w0.fett, wert_ausr="rechts" if rechts else "links", spalte=round(max(sp, 20), 1),
                        abstand=round(max(min(ab, 12), l0.size * 0.42), 2), felder=felder, titel=namen))
        else:
            da = {m[0] for m in meta}
            fehlt = [f_ for f_ in ("nummer", "datum", "lieferdatum") if f_ not in da and not (f_ == "nummer" and any("{nummer}" in str(e.get("text")) for e in el))]
            if fehlt:
                el.append(n("daten", x=125, y=round(max([y_tab - 14, 60]), 1), w=70, felder=fehlt))
    else:
        el.append(n("daten", x=125, y=47))
        hin.append("Rechnungsnummer und Datum nicht erkannt – sie stehen jetzt rechts oben")
    # Eigene Angaben
    ktx = _eigene(db, r, ki)
    offen, fremd = [], 0
    for x in sorted((x for x in teile if id(x) not in weg), key=lambda x: (x.y, x.x)):
        if re.match(r"(?i)\s*ihre?\b.*(uid|ust)", x.t):
            continue                                       # UID des Kunden
        if y_tab - 1 <= x.y < y_fuss - 2 and x.y > y_ende - 2 or (kopf is None and y_sum - 60 < x.y < y_fuss - 2 and x.y > y_tab):
            continue                                       # Zahlungstext, Gruß: kommt aus der Vorlage
        t = _platzhalter(x.t, ktx, oben=x.y < 60)
        nr = r["nummer"]
        if nr and len(nr) >= 3 and nr in x.t and x.y < y_tab:
            t = "Nr. {nummer} · {betreff}" if re.match(r"(?i)\s*(nr|no|#)", x.t) else "{titel} Nr. {nummer}" if re.search(r"(?i)rechnung", x.t) else "{nummer}"
        if t is None:
            if x.y < y_fuss - 2 and x.y > max([75] + [k.y1 + 8 for k in kunde]) and x.x < 90 and re.search(r"[a-zäöü]{3}.*\s.*[a-zäöü]{3}", x.t):
                offen.append(x)                            # Anrede/Einleitung
            else:
                fremd += 1
            continue
        el.append((x, t))
    el = _gruppen(el, n, st, alle)
    ein = min([x.y for x in offen if x.y < y_tab] or [y_tab - 22])
    if not [x for x in offen if x.y < y_tab]:             # kein Platz im Original: unter den Rechnungsdaten, die Tabelle rutscht nach
        ein = max([ein] + [m[1].y1 + 5 for m in meta if m[1].y < y_tab] + [w_.y1 + 5 for w_ in wert])
    e0 = next((x for x in offen if x.y < y_tab), None)
    el.append(n("text", x=round(e0.x if e0 else 20, 1), y=round(ein, 1), w=175, text="{anrede}\n\n{einleitung}", **(st(e0) if e0 else {})))
    if not any("{firma}" in str(e.get("text")) or "{absender}" in str(e.get("text")) for e in el):
        el.append(n("text", x=round(kunde[0].x, 1) if len(kunde) >= 2 else 21, y=max(round(min(t.y for t in kunde) - 9, 1), 4) if len(kunde) >= 2 else 48, w=88,
                    text="{absender}", size=7, farbe="#6b7280"))
        hin.append("Deine Adresse war nicht erkennbar – ich habe die Absenderzeile über dem Kunden ergänzt")
    if fremd:
        hin.append(f"{fremd} Textstück{'e' if fremd > 1 else ''} ohne klare Zuordnung weggelassen")
    # ---- Tabelle, Summe, Schluss
    links = min([x.x for x in kopf] or [20]) if kopf else 20
    rechts_ = max([x.x1 for x in kopf]) if kopf else 195
    if links_k:
        links, rechts_ = min(a for a, _b in links_k), max(b for _a, b in links_k)
    if kopf:
        k0 = tabkopf["beschreibung"]
        inh = [x for x in teile if y_tabk < x.y < y_sum - 1]
        i0 = next((x for x in inh if len(x.t) > 5 and x.x >= k0.x - 4), k0)
        waag = [l_ for l_ in tl if l_[2] > 60]
        sp = list(tabkopf)
        if "pos" not in sp and any(re.fullmatch(r"1\.?", x.t.strip()) and x.x < k0.x + 4 for x in inh):
            sp.append("pos")
        for k in ("menge", "einzelpreis", "gesamt"):
            if k not in sp:
                sp.append(k)
        sp.sort(key=[k_ for k_, _n in F.SPALTEN].index)
        zwischen = [l_ for l_ in waag if y_tabk + 6 < l_[1] < y_sum - 6]
        el.append(n("tabelle", x=round(links, 1), y=round(max(min(y_tab, f_kopf[1] if f_kopf else y_tab), ein + 12), 1), w=round(max(rechts_ - links, 120), 1), size=min(max(i0.size, 7), 12),
                    schrift=i0.schrift, kopf_size=min(max(k0.size, 6), 12), kopf_fett=k0.fett, kopf_text=k0.farbe if f_kopf or _hell(k0.farbe) < 200 else "#000000",
                    kopf_farbe=f_kopf[4] if f_kopf else "", linie=waag[0][5] if waag else "", trenner=zwischen[0][5] if len(zwischen) > 1 else "", zebra=zebra, spalten=sp,
                    titel=dict({"pos": " "} if "pos" not in tabkopf else {}, **{k: re.sub(r"\s*\((netto|brutto)\)", "", x.t.strip() if not x.t.isupper() else x.t.replace(" ", "")) for k, x in tabkopf.items()
                                                                               if not re.search(r"(?i)ust|mwst|%", x.t)})))
    else:
        el.append(n("tabelle", y=round(min(max(y_tab, 110), 170), 1)))
        hin.append("Die Positionstabelle war nicht erkennbar – ich habe eine schlichte eingesetzt")
    if s:
        rb = [x for x in teile if nah((x.y + x.y1) / 2, (s.y + s.y1) / 2, 2.5) and x.x > s.x + 5]
        x1 = max([x.x1 for x in rb] or [rechts_])
        x0 = min(s.x, x1 - 60)
        el.append(n("summe", x=round(max(x0, 10), 1), w=round(min(x1 - x0, 185), 1), size=min(max(s.size, 8), 20), schrift=s.schrift, balken=f_sum[4] if f_sum else "",
                    farbe=s.farbe if f_sum or _hell(s.farbe) < 200 else "#000000", abstand=4))
    else:
        el.append(n("summe", balken="", farbe="#000000"))
    tx = next((x for x in teile if y_ende + 2 < x.y < y_fuss - 2), None)
    k = dict(schrift=tx.schrift, size=min(max(tx.size, 7), 11)) if tx else {}
    el += [n("hinweis", x=round(max(min(links, 25), 10), 1), **dict(k, size=8.5)), n("schluss", x=round(max(min(links, 25), 10), 1), **k)]
    for e in el:                                    # Schrift muss sich vom Hintergrund abheben
        for sf, hf in (("kopf_text", "kopf_farbe"), ("farbe", "balken")):
            if e["t"] in ("tabelle", "summe") and e.get(sf) and abs(_hell(e[sf]) - (_hell(e[hf]) if e.get(hf) else 255)) < 75:
                e[sf] = "#ffffff" if e.get(hf) and _hell(e[hf]) < 150 else "#000000"
    # Akzentfarbe: kräftigste Farbe der großen Flächen, sonst der Schrift
    kand = [(f[2] * f[3], f[4]) for f in flaechen] + [(x.w * x.h * 0.4, x.farbe) for x in teile] + [(l_[2] * 1.0, l_[5]) for l_ in linien]
    summe_ = {}
    for a, c in kand:
        q = QColor(c)
        if q.hslSaturationF() > 0.22 and 25 < _hell(c) < 215:
            summe_[c] = summe_.get(c, 0) + a
    akz = max(summe_, key=summe_.get) if summe_ else "#1f2937"
    for e in el:
        for f_ in ("farbe", "wert_farbe", "kopf_farbe", "kopf_text", "linie", "balken", "trenner"):
            if e.get(f_) == akz:
                e[f_] = "akzent"
    return el, akz, list(dict.fromkeys(hin))


def _abstand(ts):
    ys = sorted(t.y for t in ts)
    d = [b - a for a, b in zip(ys, ys[1:]) if b - a > 1]
    return round(min(max((sum(d) / len(d)) / (ts[0].size * 0.374), 1.0), 2.2), 2) if d else 1.35


def _eigene(db, r, ki):
    """Was gehört dem Aussteller? Eigene Firmendaten plus das, was auf der Rechnung als Aussteller erkannt wurde."""
    o = db.own_contact()
    v = {}
    for k, f in (("{firma}", db.firm_name(o)), ("{firma}", db.setting("firmenname")), ("{name}", o["name"]), ("{strasse}", o["strasse"]),
                 ("{tel}", o["telefon"]), ("{email}", o["email"]), ("{bank}", o["bank"]), ("{uid}", o["uid"]), ("{steuernr}", o["steuernummer"])):
        if f and len(E._norm(f)) >= 3:
            v.setdefault(E._norm(f), k)
    if r["art"] not in ("eigene", "angebot") and r["name"]:
        v.setdefault(E._norm(r["name"]), "{firma}")
    if ki and ki.get("aussteller"):
        v.setdefault(E._norm(ki["aussteller"]), "{firma}")
    return v


def _platzhalter(t, ktx, oben):
    """Text mit eigenen Angaben → derselbe Text mit Platzhaltern. None = gehört nicht in eine Vorlage."""
    roh = t.strip()
    teile = re.split(r"(\s+[|·•/–]\s+|\s{3,}|,\s+)", roh)
    if len(teile) > 1:
        aus = [_stueck(x, ktx, oben) for x in teile[::2]]
        if any(aus):
            return " · ".join(dict.fromkeys(a for a in aus if a))
    return _stueck(roh, ktx, oben)


def _stueck(t, ktx, oben):
    k = E._norm(t)
    if not k:
        return None
    if k in ktx:
        return ktx[k]
    for a, p in ktx.items():
        if len(a) >= 6 and a in k and len(k) < len(a) + 14:
            v = re.match(r"\s*([A-Za-zÄÖÜäöü.\-]{2,12}\s*:)", t)
            return (v.group(1) + " " if v else "") + p
    m = re.match(r"(?i)^\s*(seite|page)\b", t)
    if m or re.fullmatch(r"\s*\d{1,2}\s*/\s*\d{1,2}\s*", t):
        return "Seite {seite}/{seiten}"
    vor = re.match(r"\s*([A-Za-zÄÖÜäöü.\- ]{2,22}\s*:?)\s*", t)
    v = lambda std: (vor.group(1).strip().rstrip(":") + ": ") if vor and ":" in t[:26] else std
    if re.search(r"\b[A-Z]{2}\d{2}[ \d]{10,}", t):
        return v("IBAN ") + "{iban}"
    if re.search(r"(?i)\b(bic|swift)\b", t):
        return v("BIC ") + "{bic}"
    if re.search(r"[\w.\-]+@[\w\-]+\.\w+", t) or re.match(r"(?i)\s*e-?mail\b", t):
        return (v("") if vor and ":" in t[:12] else "") + "{email}"
    if re.search(r"(?i)\b(www\.|https?://)|^\s*(web|website|internet)\b", t) or re.fullmatch(r"(?i)[a-z0-9\-]{3,}\.(at|de|com|net|eu|ch|io)", t.strip()):
        return (v("") if vor and ":" in t[:12] else "") + "{web}"
    if re.match(r"(?i)\s*(tel|telefon|mobil|phone|fon|handy)\b", t) or re.fullmatch(r"\+?[\d ()/\-]{8,20}", t.strip()):
        return v("Tel. ") + "{tel}"
    if re.search(r"(?i)\b(ust|uid|umsatzsteuer|vat)\b.{0,14}(id|nr|nummer|no|:)?", t) and re.search(r"\d|:", t) and "%" not in t:
        return v("UID ") + "{uid}"
    if re.search(r"(?i)steuer-?\s?(nr|nummer)|st\.?-?nr", t):
        return v("Steuer-Nr. ") + "{steuernr}"
    if re.match(r"(?i)\s*(bank|kreditinstitut|konto)\b", t) or re.search(r"(?i)\b(sparkasse|raiffeisen\w*|volksbank|erste bank|bawag|oberbank)\b", t):
        return v("") + "{bank}"
    if re.match(r"(?i)\s*(gisa|firmenbuch|fn)\b", t):
        return "GISA {gisa}" if re.match(r"(?i)\s*gisa", t) else None
    if re.fullmatch(r"\s*(A-|D-|CH-|AT-)?\d{4,5}\s+[A-ZÄÖÜ][\wäöüß.\- ]+", t):
        return "{plz} {ort}"
    if re.fullmatch(r"\s*[A-ZÄÖÜ][\wäöüß.\- ]+(stra(ß|ss)e|str\.|gasse|weg|platz|allee|ring|kai|promenade)\s*\d+[\w/\- ]*", t) or \
            re.fullmatch(r"(?i)\s*[a-zäöü][\wäöüß.\-]*(str\.?|straße|strasse|gasse|weg|platz)\s*\d+\w?", t):
        return "{strasse}"
    if re.fullmatch(r"(?i)\s*(österreich|austria|deutschland|germany)\s*", t):
        return "{land}"
    if oben and re.search(r"\b(GmbH|KG|OG|e\.U\.|AG|Ltd|UG)\b", t):
        return "{firma}"
    return None


def _gruppen(el, n, st, alle):
    """Untereinander stehende gleiche Textstücke zu einem Element verbinden."""
    fertig = [e for e in el if isinstance(e, dict)]
    roh = [e for e in el if not isinstance(e, dict)]
    grp = []
    for x, t in sorted(roh, key=lambda a: (a[0].y, a[0].x)):
        for g in reversed(grp):
            v = g[-1][0]
            gleich = abs(v.size - x.size) < 1.1 and v.farbe == x.farbe and v.fett == x.fett and v.schrift == x.schrift
            kante = "l" if abs(v.x - x.x) < 1.5 else "r" if abs(v.x1 - x.x1) < 1.5 else "m" if abs(v.x + v.x1 - x.x - x.x1) < 3 else ""
            if gleich and kante and 0 < x.y - v.y < x.size * 0.95 and (len(g) == 1 or kante in g.k):
                g.k = (g.k & {kante} if len(g) > 1 else {kante}) or {kante}
                g.append((x, t))
                break
        else:
            grp.append(_Grp([(x, t)]))
    for g in grp:
        ts = [x for x, _t in g]
        x0, x1 = min(t.x for t in ts), max(t.x1 for t in ts)
        k = next(iter(g.k), "r" if x1 > 180 and x0 > 120 else "m" if abs(x0 + x1 - 210) < 4 and x0 > 25 else "l")
        text = "\n".join(dict.fromkeys(t for _x, t in g))
        if k == "l":
            nachb = min([t.x for t, _q in roh if t not in ts and t.x > x1 and abs(t.y - ts[0].y) < 12] or [205])
            x, w = x0, max(min(nachb - x0 - 2, 90), x1 - x0 + 2)
        elif k == "r":
            w = max(x1 - x0, 60)
            x = x1 - w
        else:
            w = min(max(x1 - x0 + 40, 120), 200)
            x = (x0 + x1 - w) / 2
        fertig.append(n("text", x=round(max(x, 0), 1), y=round(min(t.y for t in ts), 1), w=round(min(w, 210 - max(x, 0)), 1), text=text,
                        ausr={"l": "links", "r": "rechts", "m": "mitte"}[k], zeile=_abstand(ts), seite=alle(ts[0].y), **st(ts[0])))
    return fertig


class _Grp(list):
    def __init__(self, a):
        super().__init__(a)
        self.k = set()


def vorlage_aus(pfad, db, ki=None):
    """(Layout, Akzent, Hinweise, Titel). ki: Rohantwort der KI (dict) oder None. Fehler → ValueError mit Klartext."""
    pfad = Path(pfad)
    g = E.lesen(pfad)
    if g.fehler and not g.woerter:
        raise ValueError(g.fehler)
    tmp = Path(tempfile.mkdtemp(prefix="quittly_vorlage_"))
    try:
        if g.quelle == "pdf":
            b = aus_pdf(pfad)
            ex = []
        else:
            q = E.pdf_bilder(pfad, tmp, 1, 1700)[0] if pfad.suffix.lower() == ".pdf" else pfad
            b = aus_bild(q, tmp)
            ex = ["Aus einem Bild gelesen: Schriftarten lassen sich nicht erkennen, Plätze können leicht abweichen. Mit dem Original-PDF wird es genauer"]
            if not any(q_[1] < 60 for q_ in b[3]):
                ex.append("Ein Logo im Bild wird nicht erkannt – setz es über „+ Element“")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    r = E.deuten(g, db)
    el, akz, hin = bauen(*b, g, r, db, ki)
    m = re.search(r"(?i)\b(honorarnote|faktura)\b", g.text)
    return el, akz, ex + hin, m.group(1).capitalize() if m else ""


# ------------------------------------------------------------------ Fenster: Original und Ergebnis nebeneinander
class VorlageAusRechnung(QDialog):
    def __init__(self, db, typ, tpl, pfad, parent=None):
        super().__init__(parent)
        from . import ki as KI
        from .dialogs import DialogHeader, dialog_footer
        self.db, self.typ, self.pfad = db, typ, Path(pfad)
        self.tmp = Path(tempfile.mkdtemp(prefix="quittly_vorlage_"))
        self.setWindowTitle("Vorlage aus Rechnung")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.resize(1240, 860)
        roh = None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if KI.aktiv():
                try:
                    roh = KI.fragen(E.lesen(pfad), KI.kontext(db))
                except Exception:  # noqa: BLE001 – dann eben ohne KI
                    roh = None
            self.el, akz, self.hinweise, titel = vorlage_aus(pfad, db, roh)
        finally:
            QApplication.restoreOverrideCursor()
        self.tpl = dict(tpl, stil="frei", akzent=akz)
        if titel and typ == "Rechnung":
            self.tpl["titel"] = titel
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 14, 20, 12)
        lay.addWidget(DialogHeader("rechnung", "#7c3aed", "Vorlage aus Rechnung", "Links dein Original, rechts die neue Vorlage mit Beispieldaten"))
        r = QHBoxLayout()
        self.bild = []
        for t in ("Original", "Neue Vorlage"):
            v = QVBoxLayout()
            lb = QLabel(f"<b>{t}</b>")
            v.addWidget(lb)
            b = QLabel()
            b.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
            s = QScrollArea()
            s.setWidgetResizable(True)
            w = QWidget()
            QVBoxLayout(w).addWidget(b)
            s.setWidget(w)
            v.addWidget(s, 1)
            r.addLayout(v, 1)
            self.bild.append(b)
        lay.addLayout(r, 1)
        self.l_hin = QLabel("Bitte ansehen:<br>• " + "<br>• ".join(self.hinweise) if self.hinweise else "Alles erkannt.")
        self.l_hin.setWordWrap(True)
        self.l_hin.setObjectName("infoCard")
        self.l_hin.setMargin(8)
        lay.addWidget(self.l_hin)
        n = QHBoxLayout()
        n.addWidget(QLabel("Name der Vorlage"))
        self.name = QLineEdit("Vorlage aus " + self.pfad.stem[:30])
        n.addWidget(self.name, 1)
        lay.addLayout(n)
        from PySide6.QtWidgets import QPushButton
        b = QPushButton("Im Editor anpassen …")
        b.clicked.connect(self.editor)
        lay.addWidget(dialog_footer([b], "Vorlage speichern", self.speichern, "Abbrechen", self.reject))
        q = E.pdf_bilder(pfad, self.tmp, 1, 1100) if self.pfad.suffix.lower() == ".pdf" else [E.bild_vorbereiten(pfad, self.tmp, 1600)]
        if q and q[0]:
            self.bild[0].setPixmap(QPixmap(str(q[0])).scaledToWidth(560, Qt.SmoothTransformation))
        self.malen()

    def malen(self):
        from .vorlageneditor import seitenbild
        self.bild[1].setPixmap(seitenbild(self.db, self.typ, dict(self.tpl, layout=json.dumps(self.el)), self.tmp, 1100).scaledToWidth(
            560, Qt.SmoothTransformation))

    def editor(self):
        from .vorlageneditor import LayoutEditor
        d = LayoutEditor(self.db, self.typ, self.tpl, self.el, self.name.text(), self)
        if d.exec():
            self.el = d.layout_
            self.tpl["akzent"] = d.tpl["akzent"]
            self.malen()

    def speichern(self):
        f = F.pflicht(self.el) if self.typ == "Rechnung" else []
        if f and QMessageBox.question(self, "Pflichtangaben fehlen", "Auf der Rechnung fehlt: " + ", ".join(f) + ".\n\nTrotzdem speichern?") \
                != QMessageBox.Yes:
            return
        self.tid = self.db.save_template(self.typ, self.name.text().strip() or "Neue Vorlage", dict(self.tpl, layout=json.dumps(self.el)))
        self.accept()

    def done(self, r):
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().done(r)
