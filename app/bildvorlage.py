"""Rechnungsbild → Bausteine für eine Vorlage: Text mit Schriftart, Größe und Farbe, Farbflächen mit Verlauf und runden Ecken, Linien,
Grafiken als eigene Bilder und gedrehte Schrift. Das Zerlegen selbst macht bildlesen."""
import re
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QPainterPath, QTransform

from . import erkennung as E
from .bildlesen import _abst, _misch

PT = 25.4 / 72
KAND = ["Arial", "Helvetica", "Liberation Sans", "Verdana", "Trebuchet MS", "Century Gothic", "Futura", "Bahnschrift", "Arial Narrow", "Impact",
        "Georgia", "Times New Roman", "Liberation Serif", "Palatino Linotype", "Courier New", "Consolas", "Menlo", "Liberation Mono",
        "Comic Sans MS", "Comic Relief", "Segoe Print", "Chalkboard SE"]


class Flaeche(tuple):
    """(x, y, w, h, Farbe, Punkte) plus Verlauf und runde Ecken"""
    farbe2, verlauf, rund = "", "unten", 0


class Linie(tuple):
    """(x, y, w, h, Dicke, Farbe) plus gestrichelt"""
    strich = False


def hexf(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c)


# ------------------------------------------------------------------ Schriftart
class Schriftwahl:
    """Vergleicht ein Textstück mit den Schriften auf diesem Computer: gleiche Buchstaben zeichnen und Bild auf Bild legen."""

    def __init__(self, schwarz):
        from . import pdf_rechnung as P
        P.load_font() if hasattr(P, "load_font") else None
        da = set(QFontDatabase.families())
        self.kand = [(P.FAMILY, "")] + [(k, k) for k in KAND if k in da]
        self.bild = schwarz                                 # Schrift dunkel auf Weiß
        self._pfad = {}

    def tinte(self, x0, y0, x1, y1):
        """(Ausschnitt genau um die Buchstaben, Rechteck) oder None"""
        r = QRect(int(x0) - 2, int(y0) - 2, int(x1 - x0) + 5, int(y1 - y0) + 5).intersected(self.bild.rect())
        if r.width() < 8 or r.height() < 6:
            return None
        q = self.bild.copy(r)
        d, bpl, w, h = bytes(q.constBits()), q.bytesPerLine(), q.width(), q.height()
        zeilen = [d[j * bpl:j * bpl + w] for j in range(h)]
        ys = [j for j, z in enumerate(zeilen) if min(z) < 110]
        if not ys:
            return None
        sp = bytes(min(z[i] for z in zeilen) for i in range(w))
        xs = [i for i, v in enumerate(sp) if v < 110]
        r2 = QRect(xs[0], ys[0], xs[-1] - xs[0] + 1, ys[-1] - ys[0] + 1)
        return q.copy(r2), r2.translated(r.topLeft())

    def pfad(self, t, fam, fett, kursiv):
        k = (t, fam, fett, kursiv)
        if k not in self._pfad:
            f = QFont(fam)
            f.setPixelSize(100)
            f.setBold(fett)
            f.setItalic(kursiv)
            p = QPainterPath()
            p.addText(QPointF(0, 0), f, t)
            self._pfad[k] = p, p.boundingRect()
        return self._pfad[k]

    def punkte(self, t, ink, fam, fett=False, kursiv=False):
        """(Abweichung, Pixelgröße) – kleiner ist ähnlicher"""
        p, b = self.pfad(t, fam, fett, kursiv)
        w, h = ink.width(), ink.height()
        if b.width() < 1 or b.height() < 1:
            return 9.0, 0
        H = 26
        W = min(max(int(w * H / h), 8), 420)
        q = QImage(W, H, QImage.Format_RGB32)
        q.fill(Qt.white)
        m = QPainter(q)
        m.setRenderHint(QPainter.Antialiasing)
        m.scale(W / b.width(), H / b.height())
        m.translate(-b.left(), -b.top())
        m.fillPath(p, Qt.black)
        m.end()
        o = ink.scaled(W, H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
        d = _misch(q, o, QPainter.CompositionMode_Difference).convertToFormat(QImage.Format_Grayscale8)
        by = bytes(d.constBits())
        from math import log
        self.dichte = 255 - sum(bytes(o.convertToFormat(QImage.Format_Grayscale8).constBits())) / len(by), \
            255 - sum(bytes(q.convertToFormat(QImage.Format_Grayscale8).constBits())) / len(by)     # Schwärze: Vorlage, gezeichnet
        return sum(by) / len(by) / 255 + 0.45 * abs(log((w / h) / (b.width() / b.height()))), 100 * w / b.width()

    def waehle(self, stuecke):
        """stuecke: [(Teil, x0, y0, x1, y1 in Bildpunkten)] → setzt schrift, fett, kursiv und size"""
        art, daten = {}, []
        for t, *b in stuecke:
            n = len(re.findall(r"\w", t.t))
            i = self.tinte(*b) if n >= 3 else None
            if i:
                daten.append((t, i[0], n))
        gross = lambda t: t.size >= 14
        for t, ink, n in sorted(daten, key=lambda d: -d[2]):
            g = ("gross", t) if gross(t) else "klein"
            if g == "klein" and len(art.get(g, [])) >= 26:
                continue
            art.setdefault(g, []).append((t, ink, n))
        self.fam = {}
        for g, li in art.items():
            su = {}
            for t, ink, n in li:
                for fam, name in self.kand:
                    s = min(self.punkte(t.t, ink, fam)[0], self.punkte(t.t, ink, fam, True)[0])
                    su[(fam, name)] = su.get((fam, name), 0) + min(s, 0.6) * min(n, 25)
            self.fam[g] = min(su, key=su.get)
            art[g] = su
        kl = self.fam.get("klein")
        for g in list(self.fam):                            # wenige große Buchstaben: im Zweifel dieselbe Schrift wie der Rest
            if g != "klein" and kl and art[g][kl] < art[g][self.fam[g]] * 1.35:
                self.fam[g] = kl
        for t, ink, n in daten:
            fam, name = self.fam.get(("gross", t) if gross(t) else "klein") or self.fam.get("klein") or self.kand[0]
            v = []
            for fe in (False, True):
                for ku in (False, True):
                    s = self.punkte(t.t, ink, fam, fe, ku)[0]
                    v.append((s + (0.035 if ku else 0), fe, ku, self.dichte))
            ku = min(v)[2]
            n_, f_ = (next(x for x in v if x[1] == fe and x[2] == ku) for fe in (False, True))
            t.fettgrad = (n_[3][0] - n_[3][1]) / max(f_[3][1] - n_[3][1], 4)     # 0 = normal, 1 = fett
            t.schrift, t.kursiv = name, ku
        kl_ = sorted(t.fettgrad for t, _i, n in daten if not gross(t) and n >= 4)
        mitte = kl_[len(kl_) // 2] if len(kl_) >= 6 else 0.0         # die meiste Schrift auf einer Rechnung ist normal
        for t, ink, n in daten:
            t.fett = t.fettgrad - (0 if gross(t) else mitte) > (0.6 if gross(t) else 0.65)
            fam = (self.fam.get(("gross", t) if gross(t) else "klein") or self.fam.get("klein") or self.kand[0])[0]
            t.px = self.punkte(t.t, ink, fam, t.fett, t.kursiv)[1]
        kl = self.fam.get("klein")
        for t, *_b in stuecke:
            if not hasattr(t, "px") and kl:
                t.schrift = kl[1]


# ------------------------------------------------------------------ Lesen
def lesen(pfad, ordner, ablage=None):
    """(Teile, Flächen, Linien, Bilder, Beiwerk) – Beiwerk: papier, foto, grafiken [(x, y, w, h, Datei)], quer"""
    b = E.bild_vorbereiten(pfad, ordner, 2400)
    if not b:
        raise ValueError("Das Bild lässt sich nicht öffnen.")
    ws, _streit, B = E.bild_worte(b, ordner)
    if B is None or not ws:
        raise ValueError("Auf dem Bild war kein Text zu erkennen.")
    ablage = Path(ablage or tempfile.mkdtemp(prefix="quittly_grafik_"))
    fx, fy = B.fx, B.fy
    linien = [] if B.foto else B.linien()
    flaechen, grafiken = ([], []) if B.foto else B.formen(ws)
    # Zahlen- und Buchstabenreste in Grafiken sind kein Text
    drin = lambda w, g: g[0] - 1 < (w.x0 + w.x1) / 2 * fx < g[0] + g[2] + 1 and g[1] - 1 < (w.y0 + w.y1) / 2 * fy < g[1] + g[3] + 1
    ws = [w for w in ws if len(re.findall(r"\w", w.t)) >= 2 or w.t in "€$#&·•|/–" or re.fullmatch(r"\w\.?", w.t) and not any(drin(w, g) for g in grafiken)]
    schwarz = B.schrift()
    teile, gedreht = [], _gedreht(B, schwarz, flaechen, grafiken, ordner)
    for t, kasten in gedreht:
        ws = [w for w in ws if not (kasten[0] <= (w.x0 + w.x1) / 2 <= kasten[2] and kasten[1] <= (w.y0 + w.y1) / 2 <= kasten[3])]
    stuecke = []
    for z in E._zeilen(ws):
        st = []
        for w in z + [None]:
            if w is None or st and (w.x0 - st[-1].x1 > 1.6 * (w.y1 - w.y0) or re.fullmatch(r"(?i)pos\.?|position|nr\.", st[-1].t) and len(st) == 1
                                    and w.x0 - st[-1].x1 > 0.8 * (w.y1 - w.y0) or abs((w.y1 - w.y0) / max(st[-1].y1 - st[-1].y0, 1) - 1) > 1.2):
                t = _stueck(st, B)
                if t:
                    stuecke.append(t)
                st = []
            if w is not None:
                st.append(w)
    wahl = Schriftwahl(schwarz)
    wahl.waehle(stuecke)
    for t, x0, y0, x1, y1 in stuecke:
        if hasattr(t, "px") and 0.5 < t.px * fx / PT / max(t.size, 1) < 2:
            t.size = round(max(t.px * fx / PT, 4.5) * 2) / 2
        m = (y0 + y1) / 2 * fy
        t.h = t.size * PT * 1.36
        t.y, t.y1 = m - t.size * PT * 0.68, m + t.size * PT * 0.68
        teile.append(t)
    # gleiche Schriftgröße für alles, was fast gleich groß ist
    gr = {}
    for t in sorted(teile, key=lambda t: -len(t.t)):
        k = next((k for k in gr if abs(k - t.size) <= max(0.6, 0.07 * k)), None)
        if k is None:
            gr[k := t.size] = 1
        t.size = k
    for t in teile:                                         # einzelne Ziffern sind schwer zu messen: Größe der Nachbarn
        if len(t.t) <= 3:
            na = [q for q in teile if len(q.t) > 3 and abs(q.y + q.y1 - t.y - t.y1) < 5]
            if na:
                t.size = min(na, key=lambda q: abs(q.x - t.x)).size
                m = (t.y + t.y1) / 2
                t.y, t.y1 = m - t.size * PT * 0.68, m + t.size * PT * 0.68
    _farben(teile, B.papier, [f[4] for f in flaechen] + [l_[5] for l_ in linien if l_[4] > 0.9] + _grafikfarben(B, grafiken))
    raus = []
    for x, y, w, h, far, nach, art, rund in flaechen:
        f = Flaeche((x, y, w, h, hexf(far), None))
        f.farbe2, f.verlauf, f.rund = hexf(nach) if nach else "", art or "unten", rund
        raus.append(f)
    li = []
    for x, y, w, h, d, far, strich in linien:
        kante = any(w and (abs(y - f[1]) < 1.3 or abs(y - f[1] - f[3]) < 1.3) and x > f[0] - 3 and x + w < f[0] + f[2] + 3 or
                    h and (abs(x - f[0]) < 1.3 or abs(x - f[0] - f[2]) < 1.3) and y > f[1] - 3 and y + h < f[1] + f[3] + 3 for f in raus
                    if _abst(_rgb(f[4]), far) < 60)
        if not kante:
            l_ = Linie((x, y, w, h, d, hexf(far)))
            l_.strich = strich
            li.append(l_)
    bilder, bi, schriften = [], [], []
    # Schriftzüge, die keine Texterkennung liest (Schreibschrift, Fraktur …): flach, frei stehend, nicht randvoll
    zug = [g for g in grafiken if g[2] / g[3] > 1.9 and 4.5 < g[3] < 27 and 14 < g[2] < 135 and g[0] > 3 and g[0] + g[2] < 207 and g[1] > 3 and g[4] < 0.75
           or g[2] / g[3] > 1.25 and g[3] < 50 and g[0] > 3 and g[0] + g[2] < 207 and g[1] > 3 and _einfarbig(B, g)]
    logo = max((g for g in grafiken if g not in zug and g[1] < 32 and g[2] <= 78 and g[3] <= 62 and g[1] > 2), key=lambda g: g[2] * g[3], default=None) or \
        min((g for g in zug if g[1] < 50), key=lambda g: g[1], default=None)
    qr = next((t for t in teile if re.search(r"(?i)banking|scannen|qr-?code", t.t) and t.y > 100), None)
    for g in sorted(grafiken, key=lambda g: -g[2] * g[3])[:14]:
        x, y, w, h = (round(v, 1) for v in g[:4])
        if g is logo:
            bilder.insert(0, (x, y, w, h))
            continue
        if g in zug:
            schriften.append((x, y, w, h, _tintenfarbe(B, int(x / fx), int(y / fy), int((x + w) / fx), int((y + h) / fy))))
            continue
        if 0.85 < w / h < 1.18 and 14 < w < 60 and y > 90 and g[4] < 0.55 and (qr and abs((qr.x + qr.x1) / 2 - x - w / 2) < 15 or _ist_qr(B, g)):
            bilder.append((x, y, max(w, 20), max(w, 20)))
            continue
        q = B.ausschnitt(x, y, w, h, [_wort(t, k) for t, *k in stuecke if len(re.findall(r"\w", t.t)) >= 3])
        if q.width() > 1100:
            q = q.scaledToWidth(1100, Qt.SmoothTransformation)
        p = ablage / f"grafik{len(bi)}.png"
        if q.save(str(p)):
            bi.append((x, y, w, h, str(p)))
    if logo:                                                # Schrift und Striche im Logo gehören zum fremden Logo
        x, y, w, h = logo[:4]
        teile = [t for t in teile if not (x - 1 < (t.x + t.x1) / 2 < x + w + 1 and y - 1 < (t.y + t.y1) / 2 < y + h + 1)]
    for x, y, w, h, *_r in ([logo] if logo else []) + zug + [g for g in grafiken if g not in zug and g is not logo]:
        li = [l_ for l_ in li if not (x - 2 < l_[0] and l_[0] + l_[2] < x + w + 2 and y - 3 < l_[1] and l_[1] + l_[3] < y + h + 3)]
    for _t, k in gedreht:
        li = [l_ for l_ in li if not (k[0] * fx - 4 < l_[0] and l_[0] + l_[2] < k[2] * fx + 4 and k[1] * fy - 4 < l_[1] and l_[1] + l_[3] < k[3] * fy + 6 and l_[2] < 30)]
    if qr:
        teile = [t for t in teile if t is not qr]
    return teile + [t for t, _k in gedreht], raus, li, bilder, dict(papier=(255, 255, 255) if B.foto else B.papier, foto=B.foto, quer=B.quer, grafiken=bi, schriften=schriften)


class _Kasten:
    def __init__(self, t, x0, y0, x1, y1):
        self.t, self.x0, self.y0, self.x1, self.y1 = t, x0, y0, x1, y1


def _wort(t, k):
    w = _Kasten(t.t, *k)
    w.farbe = _rgb(t.farbe)
    return w


def _rgb(h):
    c = QColor(h)
    return c.red(), c.green(), c.blue()


def _ist_qr(B, g):
    """Viele Wechsel zwischen hell und dunkel, nur zwei Farben"""
    x0, y0, w, h = g[0] / B.fx, g[1] / B.fy, g[2] / B.fx, g[3] / B.fy
    wechsel = []
    for f in (0.3, 0.5, 0.7):
        z = [B.img.pixel(min(int(x0 + w * i / 160), B.B - 1), min(int(y0 + h * f), B.H - 1)) for i in range(160)]
        z = [((c >> 16 & 255) + (c >> 8 & 255) + (c & 255)) > 380 for c in z]
        wechsel.append(sum(1 for a, b in zip(z, z[1:]) if a != b))
    return min(wechsel) >= 12


def _stueck(ws, B):
    from .vorlagenimport import _teil_bild
    while ws and not re.search(r"\w", ws[0].t.replace("_", "")):
        ws = ws[1:]
    while ws and not re.search(r"\w|€", ws[-1].t.replace("_", "")):
        ws = ws[:-1]
    if not ws:
        return None
    if len(ws) > 1 and re.fullmatch(r"[^\w€$#(\"„]+|[@©®&©]|[a-zA-Z0-9]", ws[0].t) and ws[1].x0 - ws[0].x1 > 0.45 * (ws[1].y1 - ws[1].y0) and \
            re.match(r"(?i)(tel|\+?\d{2,}|[\w.\-]+@|www|https?|[a-zäöüß\-]+(str|gasse|weg|platz))", ws[1].t):
        ws = ws[1:]                                         # Symbol vor Adresse, Telefon, Mail
    bits, bpl = memoryview(B.img.constBits()), B.img.bytesPerLine()

    def px(x, y):
        o = y * bpl + x * 4
        return bits[o + 2], bits[o + 1], bits[o]
    t = _teil_bild(ws, px, B.fx, B.fy, B.B, B.H)
    return (t, ws[0].x0, min(w.y0 for w in ws), ws[-1].x1, max(w.y1 for w in ws)) if t else None


def _einfarbig(B, g):
    """Nur eine Farbe auf dem Untergrund: große Buchstaben, kein Bild"""
    gr, fl = B.grund(), []
    for j in range(int(g[1]), int(g[1] + g[3])):
        for i in range(int(g[0]), int(g[0] + g[2])):
            c = B.flach.get((i, j))
            if c and _abst(c, gr.get((0, j), B.papier)) > 90 and _abst(c, B.papier) > 90:
                fl.append(c)
    if len(fl) < 60:
        return False
    m = fl[len(fl) // 2]
    return sum(1 for c in fl if _abst(c, m) < 60) > 0.93 * len(fl) and 0.2 < len(fl) / (g[2] * g[3]) < 0.85


def _grafikfarben(B, grafiken):
    out = []
    for x, y, w, h, *_r in grafiken:
        z = {}
        for j in range(int(y), int(y + h)):
            for i in range(int(x), int(x + w)):
                c = B.flach.get((i, j))
                if c and _abst(c, B.papier) > 90:
                    k = tuple(v >> 4 for v in c)
                    z[k] = z.get(k, []) + [c]
        if z:
            m = max(z.values(), key=len)
            if len(m) > 12:
                out.append(m[len(m) // 2])
    return out


def _farben(teile, papier, kraeftig):
    """Fast gleiche Schriftfarben zu einer machen (Kantenglättung und Bildrauschen). Dünne Schrift wirkt blasser, als sie ist: liegt ihre
    Farbe zwischen Papier und einer kräftigen Farbe der Rechnung, zählt die kräftige."""
    kraeftig = kraeftig + [_rgb(t.farbe) for t in teile if t.size >= 16]
    for t in teile:
        c = _rgb(t.farbe)
        v = [a - b for a, b in zip(c, papier)]
        n = sum(a * a for a in v) ** 0.5
        best = None
        for k in kraeftig:
            u = [a - b for a, b in zip(k, papier)]
            m = sum(a * a for a in u) ** 0.5
            if n > 60 and m > n and n > 0.45 * m and max(k) - min(k) > 40:
                cos = sum(a * b for a, b in zip(u, v)) / (n * m)
                if cos > 0.955 and (best is None or cos > best[0]):
                    best = cos, k
        if best and t.size < 16:
            t.farbe = hexf(best[1])
    ganz = []
    for t in sorted(teile, key=lambda t: -t.w * t.size):
        c = _rgb(t.farbe)
        g = next((g for g in ganz if _abst(g, c) < 70 or max(c) < 95 and max(g) < 95 and _abst(g, c) < 110), None)
        if g is None:
            ganz.append(c)
            g = c
        t.farbe = "#000000" if max(g) < 45 else hexf(g)


def _gedreht(B, schwarz, flaechen, grafiken, ordner):
    """Senkrecht laufende Schrift suchen: hohe schmale Bereiche drehen und noch einmal lesen. → [(Teil, Kasten in Bildpunkten)]"""
    from .vorlagenimport import Teil
    if B.foto:
        return []
    out = []
    d, bpl = bytes(schwarz.constBits()), schwarz.bytesPerLine()

    def tinte(x, y, w):                                     # Schrift in dieser Millimeterzeile?
        if w <= 0 or x < 0 or x + w > 210:
            return False
        a, e_ = int(x / B.fx), int((x + w) / B.fx)
        return any(min(d[j * bpl + a:j * bpl + e_] or b"\xff") < 110 for j in range(int(y / B.fy), min(int((y + 1) / B.fy), schwarz.height()), 2))
    kand = []
    for g in [g for g in grafiken if g[2] < 45 and g[3] > 6]:
        x, y, w, h = g[:4]
        for sinn in (-1, 1):                                # nach oben und unten weiter, solange die Spalte Schrift hat und seitlich frei ist
            luft = 0
            while luft < 5:
                k = (y - 1 - luft) if sinn < 0 else (y + h + luft)
                if not 1 < k < B.M - 2 or tinte(x - 2.5, k, 2) or tinte(x + w + 0.5, k, 2):
                    break
                if tinte(x, k, w):
                    if sinn < 0:
                        y, h = k, h + y - k
                    else:
                        h = k + 1 - y
                    luft = 0
                else:
                    luft += 1
        for q in grafiken:                                  # Unterlängen (g, p) stehen vor: dazugehörige Stücke mitnehmen
            if q[2] < 45 and min(x + w, q[0] + q[2]) - max(x, q[0]) > 0.5 * min(w, q[2]) and q[1] < y + h + 6 and y < q[1] + q[3] + 6:
                x, y, w, h = min(x, q[0]), min(y, q[1]), max(x + w, q[0] + q[2]) - min(x, q[0]), max(y + h, q[1] + q[3]) - min(y, q[1])
        if h > 2.0 * w and h > 22 and w > 4 and not any(abs(k[0] - x) < 6 and k[1] < y + h and y < k[1] + k[3] for k in kand):
            kand.append((x, y, w, h))
    kand += [f[:4] for f in flaechen if f[3] > 2.5 * f[2] and 9 < f[2] < 50 and f[3] > 60]
    for g in kand:
        x0, y0 = max(int((g[0] - 1) / B.fx), 0), max(int((g[1] - 1) / B.fy), 0)
        r = QRect(x0, y0, int((g[2] + 2) / B.fx), int((g[3] + 2) / B.fy)).intersected(schwarz.rect())
        best = None
        for dreh in (90, 270):                              # 90: Schrift läuft nach oben → zum Lesen im Uhrzeigersinn drehen
            q = schwarz.copy(r).transformed(QTransform().rotate(90 if dreh == 90 else -90))
            rand = QImage(q.width() + 80, q.height() + 80, QImage.Format_Grayscale8)
            rand.fill(255)
            m = QPainter(rand)
            m.drawImage(40, 40, q)
            m.end()
            p = Path(ordner) / f"dreh{dreh}.png"
            rand.save(str(p))
            try:
                w = [v for v in E.ocr(p) if len(re.findall(r"[^\W\d_]", v.t)) >= 3 and (v.y1 - v.y0) > 0.16 * q.height()]
            except (RuntimeError, OSError):
                w = []
            n = sum(len(v.t) for v in w) + (6 if any(re.match(r"(?i)rechnung|invoice|angebot|honorar|faktura", v.t) for v in w) else 0)
            if n >= 4 and (best is None or n > best[0]):
                best = n, dreh, w
        if not best:
            continue
        _n, dreh, w = best
        t = " ".join(v.t for v in sorted(w, key=lambda v: v.x0))
        t = "Rechnung" if re.fullmatch(r"(?i)rechnun\w?|\w?echnung", t) else t
        a, e_ = min(v.x0 for v in w) - 40, max(v.x1 for v in w) - 40
        oben, unten = min(v.y0 for v in w) - 40, max(v.y1 for v in w) - 40
        # zurück in Seitenmaße
        if dreh == 90:
            kx0, kx1, ky0, ky1 = r.x() + oben, r.x() + unten, r.bottom() - e_, r.bottom() - a
        else:
            kx0, kx1, ky0, ky1 = r.right() - unten, r.right() - oben, r.y() + a, r.y() + e_
        f = QFont("Arial")
        f.setPixelSize(100)
        size = (ky1 - ky0) * B.fy / max(QFontMetricsF(f).horizontalAdvance(t) / 100, 0.1) / PT
        size = max(min(size, 72), 6)
        c = _tintenfarbe(B, int(kx0), int(ky0), int(kx1), int(ky1))
        teil = Teil(t, kx0 * B.fx, ky0 * B.fy, (kx1 - kx0) * B.fx, (ky1 - ky0) * B.fy, round(size * 2) / 2, "", False, False, c)
        teil.dreh = dreh
        i = Schriftwahl(rand_ := schwarz.copy(r).transformed(QTransform().rotate(90 if dreh == 90 else -90)))
        i.waehle([(teil, a, oben, e_, unten)])
        if hasattr(teil, "px"):
            teil.size = round(max(min(teil.px * B.fy / PT, 90), 6) * 2) / 2
        del rand_
        if g not in [f[:4] for f in flaechen]:
            ky0, ky1 = min(ky0, g[1] / B.fy), max(ky1, (g[1] + g[3]) / B.fy)
        grafiken[:] = [q for q in grafiken if not (q[0] > kx0 * B.fx - 6 and q[0] + q[2] < kx1 * B.fx + 6 and q[1] > ky0 * B.fy - 6
                                                   and q[1] + q[3] < ky1 * B.fy + 6)]
        out.append((teil, (kx0 - 3, ky0 - 3, kx1 + 3, ky1 + 3)))
    return out


def _tintenfarbe(B, x0, y0, x1, y1):
    gr = B.grund()
    best = []
    for j in range(40):
        for i in range(24):
            x, y = min(int(x0 + (x1 - x0) * i / 23), B.B - 1), min(int(y0 + (y1 - y0) * j / 39), B.H - 1)
            c = B.img.pixel(max(x, 0), max(y, 0))
            c = (c >> 16 & 255, c >> 8 & 255, c & 255)
            p = gr.get((min(int(x * B.fx), 209), min(int(y * B.fy), B.M - 1)), B.papier)
            best.append((_abst(c, p), c))
    best.sort(key=lambda a: -a[0])
    k = [c for _d, c in best[:len(best) // 12]]
    return hexf(tuple(sorted(c[q] for c in k)[len(k) // 2] for q in range(3)))
