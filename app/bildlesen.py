"""Ein Rechnungsbild (Scan, Foto, Bildschirmfoto) in seine Bestandteile zerlegen: Papierfarbe, Farbflächen, Linien, Grafiken und Schrift.
Daraus entsteht auch eine bereinigte Fassung (schwarze Schrift auf Weiß, ohne Linien) – damit liest jede Texterkennung bunte Rechnungen besser.
Nur Qt, keine weiteren Pakete. Maße in mm auf einer A4-Seite, Raster 1 mm."""
import re
from collections import Counter

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QTransform

N = 210


def _abst(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])


def _bytes(g):
    """Graubild → Zeilen als bytes"""
    d, bpl, w = bytes(g.constBits()), g.bytesPerLine(), g.width()
    return [d[y * bpl:y * bpl + w] for y in range(g.height())]


def lut(g, tab):
    out = QImage(g.size(), QImage.Format_Grayscale8)
    d = bytes(g.constBits()).translate(tab)
    memoryview(out.bits())[:len(d)] = d
    return out


def _misch(a, b, art, dx=0, dy=0):
    out = a.copy()
    p = QPainter(out)
    p.setCompositionMode(art)
    p.drawImage(dx, dy, b)
    p.end()
    return out


class Bild:
    def __init__(self, pfad_oder_bild):
        img = pfad_oder_bild if isinstance(pfad_oder_bild, QImage) else QImage(str(pfad_oder_bild))
        self.img = img = img.convertToFormat(QImage.Format_RGB32)
        self.B, self.H = img.width(), img.height()
        self.quer = self.B > self.H * 1.15
        self.fx = 210 / self.B                              # mm je Bildpunkt
        self.fy = 297 / self.H if self.quer or 1.3 < self.H / max(self.B, 1) < 1.53 else self.fx
        self.M = max(min(int(self.H * self.fy + 0.5), 420), 1)
        self._raster()

    # ------------------------------------------------------------ Raster und Papierfarbe
    def _raster(self):
        img, N_, M = self.img, N, self.M
        bits, bpl = memoryview(img.constBits()), img.bytesPerLine()
        sx, sy = self.B / N_, self.H / M
        self.flach = {}                                     # (i, j) → Farbe, wenn die Zelle einfarbig ist
        self.mitte = {}
        for j in range(M):
            ys = [min(int((j + f) * sy), self.H - 1) * bpl for f in (0.15, 0.5, 0.85)]
            for i in range(N_):
                xs = [min(int((i + f) * sx), self.B - 1) * 4 for f in (0.15, 0.5, 0.85)]
                p = [bits[y + x:y + x + 3] for y in ys for x in xs]
                a = [(q[2], q[1], q[0]) for q in p]
                self.mitte[(i, j)] = a[4]
                if all(max(q[k] for q in a) - min(q[k] for q in a) < 26 for k in (0, 1, 2)):
                    self.flach[(i, j)] = a[4]
        z = Counter((r >> 4, g >> 4, b >> 4) for r, g, b in self.flach.values())
        self.foto = False
        if not z:
            self.papier, self.foto, self.muster = (255, 255, 255), True, None
            return
        top = z.most_common(1)[0][0]
        nah = [c for c in self.flach.values() if abs((c[0] >> 4) - top[0]) + abs((c[1] >> 4) - top[1]) + abs((c[2] >> 4) - top[2]) <= 1]
        self.papier = tuple(sorted(c[k] for c in nah)[len(nah) // 2] for k in range(3))
        # Foto vom Tisch: Am Rand ist kaum Papierfarbe und nichts Einfarbiges
        rand = [(i, j) for j in range(M) for i in (1, N_ - 2)] + [(i, j) for i in range(N_) for j in (1, M - 2)]
        farben = Counter(tuple(v >> 5 for v in self.flach[p]) for p in rand if p in self.flach)
        haupt = sum(n for _c, n in farben.most_common(4))
        weit = [p for p in rand if _abst(self.mitte[p], self.papier) > 70]
        bunt = Counter(tuple(v >> 4 for v in self.mitte[p]) for p in weit)
        self.foto = haupt < 0.55 * len(rand) or len(weit) > 0.7 * len(rand) and sum(n for _c, n in bunt.most_common(6)) < 0.6 * len(weit)
        # Gepunktetes oder kariertes Papier: die zweite Farbe des Musters
        mus = Counter(tuple(v >> 3 for v in c) for p, c in self.mitte.items() if p not in self.flach and 24 < _abst(c, self.papier) < 170)
        self.muster = None
        if mus:
            k, n = mus.most_common(1)[0]
            if n > 0.03 * len(self.mitte):
                self.muster = tuple(v * 8 + 4 for v in k)

    def grund(self):
        """Untergrundfarbe je Zelle: große einfarbige Bereiche; Schrift und Muster werden aus der Nachbarschaft gefüllt."""
        if hasattr(self, "_grund"):
            return self._grund
        fl, weg, gruppe = self.flach, set(), {}
        self.gruppen = []
        for s in fl:
            if s in weg:
                continue
            weg.add(s)
            offen, g = [s], []
            while offen:
                p = offen.pop()
                g.append(p)
                f = fl[p]
                for q in ((p[0] + 1, p[1]), (p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0], p[1] - 1)):
                    if q in fl and q not in weg and _abst(fl[q], f) < 26:
                        weg.add(q)
                        offen.append(q)
            if len(g) >= 40:
                self.gruppen.append(g)
                for p in g:
                    gruppe[p] = fl[p]
        gr = dict(gruppe)
        rand = list(gr)
        if not rand:
            gr = {(i, j): self.papier for i in range(N) for j in range(self.M)}
        while rand:                                         # von den Flächen aus nach außen füllen
            neu = []
            for p in rand:
                for q in ((p[0] + 1, p[1]), (p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0], p[1] - 1)):
                    if 0 <= q[0] < N and 0 <= q[1] < self.M and q not in gr:
                        gr[q] = gr[p]
                        neu.append(q)
            rand = neu
        self._grund = gr
        return gr

    def grundbild(self):
        gr = self.grund()
        d = bytearray()
        for j in range(self.M):
            for i in range(N):
                r, g, b = gr[(i, j)]
                d += bytes((b, g, r, 255))
        self._gb = bytes(d)
        q = QImage(self._gb, N, self.M, N * 4, QImage.Format_RGB32)
        return q.scaled(self.B, self.H, Qt.IgnoreAspectRatio, Qt.FastTransformation)

    # ------------------------------------------------------------ Schrift schwarz auf weiß
    def schrift(self, ohne_linien=True):
        """Graubild: Was sich vom Untergrund abhebt, wird dunkel – egal ob helle Schrift auf dunkel oder umgekehrt."""
        if not hasattr(self, "_schrift"):
            d = _misch(self.img, self.grundbild(), QPainter.CompositionMode_Difference)
            # stärkster Farbkanal zählt: gelbe Schrift auf Weiß unterscheidet sich nur im Blau
            k = [d.convertToFormat(QImage.Format_Grayscale8)]
            self._roh = k[0]
            tab = bytes(255 - max(0, min(255, int((i - 26) * 2.2))) for i in range(256))
            self._schrift = lut(k[0], tab)
        out = self._schrift
        if ohne_linien:
            out = out.convertToFormat(QImage.Format_RGB32)
            p = QPainter(out)
            for x, y, w, h, d, _f, _s in self.linien():
                r = max(int((d + 0.5) / self.fx / 2), 2)
                x0, y0 = int(x / self.fx), int(y / self.fy)
                p.fillRect(QRect(x0 - 2, y0 - r, int(w / self.fx) + 4, 2 * r + 1) if h == 0 else
                           QRect(x0 - r, y0 - 2, 2 * r + 1, int(h / self.fy) + 4), Qt.white)
            p.end()
            out = out.convertToFormat(QImage.Format_Grayscale8)
        return out

    # ------------------------------------------------------------ Linien
    def linien(self):
        """[(x, y, w, h, Dicke, Farbe, gestrichelt)] – waagrecht (h=0) und senkrecht (w=0)"""
        if hasattr(self, "_linien"):
            return self._linien
        out = []
        for hoch in (False, True):
            img = self.img.transformed(QTransform().rotate(90)) if hoch else self.img       # senkrecht: Bild drehen, gleich weiter
            f_l, f_q = (self.fy, self.fx) if hoch else (self.fx, self.fy)                   # mm je Punkt längs und quer
            s = max(int(1.7 / f_q), 3)
            a = _misch(img, img, QPainter.CompositionMode_Difference, 0, s)
            b = _misch(img, img, QPainter.CompositionMode_Difference, 0, -s)
            d = _misch(a, b, QPainter.CompositionMode_Darken).convertToFormat(QImage.Format_Grayscale8)
            zeilen = _bytes(lut(d, bytes(49 if i > 15 else 48 for i in range(256))))        # b"1" = hebt sich nach oben und unten ab
            ganz = re.compile(b"1{%d,}" % int(14 / f_l))
            strich = re.compile(b"(?:1{%d,%d}0{%d,%d}){9,}1*" % (max(int(0.5 / f_l), 1), int(5 / f_l), max(int(0.4 / f_l), 1), int(4 / f_l)))
            offen, fertig = [], []
            for y, z in enumerate(zeilen):
                neu = []
                if b"1111111111" in z:
                    t = [(m.start(), m.end(), False) for m in ganz.finditer(z)]
                    t += [(m.start(), m.end(), True) for m in strich.finditer(z) if m.end() - m.start() > 25 / f_l
                          and not any(u[0] < m.end() and u[1] > m.start() for u in t)]
                    for x0, x1, st in t:
                        g = next((g for g in offen if g[4] == st and y - g[3] <= 3 and x0 < g[1] and x1 > g[0]), None)
                        if g:
                            g[0], g[1], g[3] = min(g[0], x0), max(g[1], x1), y
                            g[5].append((x0, x1))
                        else:
                            g = [x0, x1, y, y, st, [(x0, x1)]]
                            offen.append(g)
                        neu.append(g)
                for g in [g for g in offen if y - g[3] > 3]:
                    offen.remove(g)
                    fertig.append(g)
            fertig += offen
            for x0, x1, y0, y1, st, teile in fertig:
                dicke = (y1 - y0 + 1) * f_q
                if dicke > 1.9 or st and dicke > 0.75:
                    continue
                if st:                                       # gestrichelt oder doch eine Textzeile? Darüber und darunter muss es leer sein
                    k = max(int(0.8 / f_q), 2)
                    if any(0 <= y < len(zeilen) and zeilen[y][x0:x1].count(b"1") > 0.04 * (x1 - x0) for y in (y0 - k, y0 - 2 * k, y1 + k, y1 + 2 * k)):
                        continue
                m = (y0 + y1) // 2
                fa = [img.pixel(min(int(x0 + (x1 - x0) * k / 24), img.width() - 1), min(m, img.height() - 1)) for k in range(1, 24)]
                fa = [(c >> 16 & 255, c >> 8 & 255, c & 255) for c in fa]
                fa.sort(key=lambda c: -_abst(c, self.papier))
                c = fa[len(fa) // 4]
                if hoch:                                     # zurückdrehen: x' = H-1-y, y' = x
                    out.append(((img.height() - 1 - m) * 0 + m * self.fx, (img.width() - 1 - x1) * self.fy, 0, (x1 - x0) * self.fy, dicke, c, st))
                else:
                    out.append((x0 * self.fx, m * self.fy, (x1 - x0) * self.fx, 0, dicke, c, st))
        # Senkrechte Striche ohne Anschluss an eine längere waagrechte Linie sind Teile einer Zeichnung oder großer Buchstaben
        senk = [l_ for l_ in out if l_[2] == 0 and l_[3] < 75]
        waag = [l_ for l_ in out if l_[3] == 0 and l_[2] > 45]
        frei = [l_ for l_ in senk if not any(w[0] - 2.5 < l_[0] < w[0] + w[2] + 2.5 and (abs(w[1] - l_[1]) < 2.5 or abs(w[1] - l_[1] - l_[3]) < 2.5) for w in waag)]
        weg = {id(l_) for l_ in frei if sum(1 for q in frei if abs(q[0] - l_[0]) < 30 and q[1] < l_[1] + l_[3] + 15 and l_[1] < q[1] + q[3] + 15) >= 3}
        out = [l_ for l_ in out if id(l_) not in weg]
        self._linien = out
        return out

    # ------------------------------------------------------------ Flächen und Grafiken
    def formen(self, worte):
        """(Flächen, Grafiken): Flächen = Rechtecke (x, y, w, h, Farbe, Farbe unten/rechts oder "", rund), Grafiken = (x, y, w, h)."""
        gr = self.grund()
        P = self.papier
        fremd = lambda c: _abst(c, P) > 20
        flaechen, belegt = [], {}
        for g in sorted(self.gruppen, key=len, reverse=True):
            f0 = [self.flach[p] for p in g]
            med = tuple(sorted(c[k] for c in f0)[len(f0) // 2] for k in range(3))
            if not fremd(med) and max(_abst(c, P) for c in f0) < 60:
                continue
            xs, ys = [p[0] for p in g], [p[1] for p in g]
            x, y, x1, y1 = min(xs), min(ys), max(xs) + 1, max(ys) + 1
            w, h = x1 - x, y1 - y
            ze, sp = {}, {}
            for a, b in g:
                r = ze.setdefault(b, [a, a])
                r[0], r[1] = min(r[0], a), max(r[1], a)
                r = sp.setdefault(a, [b, b])
                r[0], r[1] = min(r[0], b), max(r[1], b)
            voll = min(sum(r[1] - r[0] + 1 for r in ze.values()), sum(r[1] - r[0] + 1 for r in sp.values())) / (w * h)
            if h < 3 or w < 3 or voll < (0.93 if min(w, h) > 12 else 0.84) or len(g) < 0.4 * w * h:
                continue
            ecke = sum(1 for p in ((x, y), (x1 - 1, y), (x, y1 - 1), (x1 - 1, y1 - 1)) if p not in belegt and _abst(gr[p], med) > 60 or _abst(self.mitte[p], med) > 60)
            rund = 0
            if ecke == 4:
                oben = ze.get(y + (0 if h < 12 else 1), [x, x1 - 1])
                rund = min(max(oben[0] - x + 1.5, 1.5), min(w, h) / 2)
            # Verlauf?
            vor, nach, art = med, "", ""
            seiten = {"unten": ([gr[(i, y + 1)] for i in range(x + 1, x1 - 1, 3)], [gr[(i, y1 - 2)] for i in range(x + 1, x1 - 1, 3)]),
                      "rechts": ([gr[(x + 1, j)] for j in range(y + 1, y1 - 1, 2)], [gr[(x1 - 2, j)] for j in range(y + 1, y1 - 1, 2)])}
            for k, (a, b) in seiten.items():
                if a and b:
                    a, b = (tuple(sorted(c[q] for c in s)[len(s) // 2] for q in range(3)) for s in (a, b))
                    if _abst(a, b) > 45 and (not art or _abst(a, b) > _abst(vor, nach)):
                        vor, nach, art = a, b, k
            rand = lambda a, n: 0 if a <= 1 else n if a >= n - 1 else a
            x, y, x1, y1 = rand(x, N), rand(y, self.M), rand(x1, N), rand(y1, self.M)
            flaechen.append((x, y, x1 - x, y1 - y, vor, nach, art, round(rund, 1)))
            for j in range(int(y), int(y1)):
                for i in range(int(x), int(x1)):
                    belegt.setdefault((i, j), med if not nach else None)
        # Rest: Was weder Papier noch Fläche noch Schrift noch Linie ist, gehört zu einer Grafik
        text = set()
        for w in worte:
            if not re.search(r"\w", w.t) or len(w.t) < 3 and (w.y1 - w.y0) * self.fy > 9:
                continue                                     # Balken und Bögen, die als „|“ oder „(“ gelesen wurden
            for j in range(int(w.y0 * self.fy - 0.8), int(w.y1 * self.fy + 1.8)):
                for i in range(int(w.x0 * self.fx - 0.8), int(w.x1 * self.fx + 1.8)):
                    text.add((i, j))
        for x, y, w, h, _d, _f, _s in self.linien():
            for i in range(int(x - 0.6), int(x + w + 1.6)):
                for j in range(int(y - 0.6), int(y + h + 1.6)):
                    if w == 0 or h == 0:
                        text.add((i, j))
        rest = set()
        for p, c in self.mitte.items():
            if p in text:
                continue
            b = belegt.get(p, P)
            if b is None:
                continue
            if p in belegt and p not in self.flach and any((p[0] + a, p[1] + d) not in belegt for a, d in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                continue                                    # Kante einer Fläche
            if _abst(c, b) > 48 or p not in self.flach and p not in belegt and self._ink(p, b):
                rest.add(p)
        grafiken = []
        while rest:
            s = rest.pop()
            offen, g = [s], []
            while offen:
                p = offen.pop()
                g.append(p)
                for a in range(-2, 3):
                    for d in range(-2, 3):
                        q = (p[0] + a, p[1] + d)
                        if q in rest:
                            rest.remove(q)
                            offen.append(q)
            if len(g) < 14:
                continue
            xs, ys = [p[0] for p in g], [p[1] for p in g]
            x, y, w, h = min(xs) - 0.5, min(ys) - 0.5, max(xs) - min(xs) + 2, max(ys) - min(ys) + 2
            if min(w, h) < 5 or any(f[0] - 1.5 <= x and f[1] - 1.5 <= y and f[0] + f[2] + 1.5 >= x + w and f[1] + f[3] + 1.5 >= y + h and min(w, h) < 13 for f in flaechen):
                continue
            solide = sum(1 for p in g if p in self.flach) / len(g)
            grafiken.append([x, y, w, h, solide, len(g)])
        weiter = True
        while weiter:                                       # dicht beieinander = eine Grafik
            weiter = False
            for a in grafiken:
                b = next((b for b in grafiken if b is not a and a[0] - 4 < b[0] + b[2] and b[0] - 4 < a[0] + a[2] and a[1] - 4 < b[1] + b[3]
                          and b[1] - 4 < a[1] + a[3]), None)
                if b:
                    x, y = min(a[0], b[0]), min(a[1], b[1])
                    a[2], a[3] = max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y
                    a[4], a[5] = (a[4] * a[5] + b[4] * b[5]) / (a[5] + b[5]), a[5] + b[5]
                    a[0], a[1] = x, y
                    grafiken.remove(b)
                    weiter = True
                    break
        return flaechen, [g for g in grafiken if g[2] >= 7 and g[3] >= 7]

    def _ink(self, p, b):
        x, y = (p[0] + 0.5) / self.fx, (p[1] + 0.5) / self.fy
        for a in (-0.3, 0, 0.3):
            for d in (-0.3, 0, 0.3):
                c = self.img.pixel(min(max(int(x + a / self.fx), 0), self.B - 1), min(max(int(y + d / self.fy), 0), self.H - 1))
                if _abst((c >> 16 & 255, c >> 8 & 255, c & 255), b) > 70:
                    return True
        return False

    def ausschnitt(self, x, y, w, h, worte):
        """Grafik als Bild mit durchsichtigem Papier; erkannte Schrift darin wird mit dem Untergrund übermalt."""
        r = QRect(int(max(x, 0) / self.fx), int(max(y, 0) / self.fy), int(min(w, 210 - max(x, 0)) / self.fx), int(h / self.fy)).intersected(self.img.rect())
        q = self.img.copy(r)
        p = QPainter(q)
        kaesten = []
        for t in worte:
            k = 0.16 * (t.y1 - t.y0)
            x0, breit = t.x0 - k, t.x1 - t.x0 + 2 * k
            n = max(int(breit * self.fx / 6), 1)            # in kurzen Stücken: neben der Schrift kann ein Farbrand liegen
            kaesten += [(QRect(int(x0 + breit * i / n), int(t.y0 - k), int(breit / n) + 2, int(t.y1 - t.y0 + 2 * k)).intersected(r), getattr(t, "farbe", None))
                        for i in range(n)]
        for b, schrift in kaesten:
            if b.width() > 0 and b.height() > 0:
                c = [self.img.pixel(b.left() + (b.width() - 1) * i // 17, b.top() + (b.height() - 1) * j // 11) for i in range(18) for j in range(12)]
                c = [(v >> 16 & 255, v >> 8 & 255, v & 255) for v in c]
                farben = []                                 # häufigste Farben im Kasten: [Farbe, Anzahl]
                for q_ in c:
                    f = next((f for f in farben if _abst(f[0], q_) < 36), None)
                    if f:
                        f[1] += 1
                    else:
                        farben.append([q_, 1])
                farben.sort(key=lambda f: -f[1])
                m, n = farben[0]
                rest = [f[0] for f in farben[1:] if f[1] > 0.09 * len(c) and not (
                    schrift and (_abst(f[0], schrift) < 120 or _abst(f[0], m) + _abst(f[0], schrift) < 1.2 * _abst(m, schrift)))]
                if n < 0.3 * len(c):
                    continue
                if not rest:
                    p.fillRect(b.translated(-r.topLeft()), QColor(*m))
                    continue
                m_ = QColor(*m)                             # ein Farbrand läuft durch: nur die Schrift ersetzen
                for y in range(b.top(), b.bottom() + 1):
                    for x in range(b.left(), b.right() + 1):
                        v = self.img.pixel(x, y)
                        v = (v >> 16 & 255, v >> 8 & 255, v & 255)
                        if _abst(v, m) > 20 and min(_abst(v, f) for f in rest) > 70:
                            p.fillRect(x - r.x(), y - r.y(), 1, 1, m_)
        p.end()
        leer = QImage(q.size(), QImage.Format_RGB32)
        leer.fill(QColor(*self.papier))
        d = _misch(q, leer, QPainter.CompositionMode_Difference).convertToFormat(QImage.Format_Grayscale8)
        if self.muster:                                     # Punkte im Papier gehören nicht zur Grafik
            leer.fill(QColor(*self.muster))
            d2 = _misch(q, leer, QPainter.CompositionMode_Difference).convertToFormat(QImage.Format_Grayscale8)
            z = [max(0, a - 14) if a < 40 else a for a in range(256)]
            d = _misch(lut(d, bytes(z)).convertToFormat(QImage.Format_RGB32), lut(d2, bytes(z)).convertToFormat(QImage.Format_RGB32),
                       QPainter.CompositionMode_Darken).convertToFormat(QImage.Format_Grayscale8)
        a = lut(d, bytes(max(0, min(255, (i - 9) * 16)) for i in range(256)))
        out = q.convertToFormat(QImage.Format_ARGB32)
        out.setAlphaChannel(a)
        return out
