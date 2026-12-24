"""Belege und Rechnungen lesen und deuten – ohne KI. Digitale PDFs werden direkt gelesen, Fotos und Scans mit der Texterkennung
von Windows bzw. macOS. Ist eine KI eingerichtet (ki.py), deutet sie das Gelesene; Quittly prüft und vergleicht selbst.
Hier wird nie etwas gespeichert: Das Ergebnis sind immer nur Vorschläge."""
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

BILDER = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff", ".bmp"}
BETRAG = r"-?\d{1,3}(?:[.\s'’]\d{3})+[.,]\d{2}|-?\d+[.,]\d{2}"
MONATE = {m: i for i, ms in enumerate((("jänner", "januar", "jan", "january"), ("februar", "feber", "feb", "february"),
          ("märz", "mär", "mar", "march"), ("april", "apr"), ("mai", "may"), ("juni", "jun", "june"), ("juli", "jul", "july"),
          ("august", "aug"), ("september", "sep", "sept"), ("oktober", "okt", "oct", "october"), ("november", "nov"),
          ("dezember", "dez", "dec", "december")), 1) for m in ms}


# ====================================================================== Lesen
class Wort:
    __slots__ = ("t", "x0", "y0", "x1", "y1", "s")

    def __init__(self, t, x0, y0, x1, y1, s=0):
        self.t, self.x0, self.y0, self.x1, self.y1, self.s = t, x0, y0, x1, y1, s


class Gelesen:
    """Ergebnis des Lesens: Wörter mit Position (y nach unten), Zeilen und Text. quelle: pdf | ocr | leer"""

    def __init__(self, pfad, woerter, quelle, fehler=""):
        self.pfad, self.woerter, self.quelle, self.fehler = Path(pfad), woerter, quelle, fehler
        self.weitere = []                                        # weitere Dateien desselben Belegs
        self.streit = set()                                      # Beträge, bei denen zwei Lesungen etwas Verschiedenes ergaben
        for w in woerter:                                        # „FF–2607“: langer Strich in Nummern
            if "–" in w.t and re.search(r"\d", w.t):
                w.t = w.t.replace("–", "-")
        if quelle == "ocr":
            _gerade(woerter)
        self.zeilen = _zeilen(woerter)
        self.weit = ["".join(w.t if not i else ("  " if w.x0 - z[i - 1].x1 > 0.75 * max(w.y1 - w.y0, 1) else " ") + w.t
                             for i, w in enumerate(z)) for z in self.zeilen]        # Spalten bleiben getrennt: „1  420,00“ ist nicht 1420
        self.text = "\n".join(" ".join(w.t for w in z) for z in self.zeilen)


def _gerade(ws):
    """Schief fotografiert? Die Neigung aus benachbarten Wörtern schätzen und herausrechnen."""
    for s in {w.s for w in ws}:
        se = [w for w in ws if w.s == s]
        st = []
        for a in se:
            h = max(a.y1 - a.y0, 1)
            b = min((b for b in se if 0 < b.x0 - a.x1 < 1.2 * h and abs((a.y0 + a.y1 - b.y0 - b.y1) / 2) < 0.6 * h and len(b.t) > 2 and len(a.t) > 2),
                    key=lambda b: b.x0, default=None)
            if b:
                st.append(((b.y1 - a.y1) / max(b.x1 - a.x1, 1), b))
        if len(st) < 8:
            continue
        k = sorted(x[0] for x in st)[len(st) // 2]
        if 0.006 < abs(k) < 0.2:
            for w in se:
                d = k * w.x0
                w.y0, w.y1 = w.y0 - d, w.y1 - d


def _getrennt(ws):
    """„Gesamtbetrag:309,00“ als ein Wort gelesen → zwei Wörter."""
    out = []
    for w in ws:
        m = re.fullmatch(r"([A-Za-zÄÖÜäöüß]{5,}:?|[A-Za-zÄÖÜäöüß.]+:)(\d[\d.,/\-]*(?:€|EUR)?)", w.t)
        if m:
            x = w.x0 + (w.x1 - w.x0) * len(m.group(1)) / len(w.t)
            out += [Wort(m.group(1), w.x0, w.y0, x, w.y1, w.s), Wort(m.group(2), x + 1, w.y0, w.x1, w.y1, w.s)]
        else:
            out.append(w)
    return out


def zusammengelegt(gs):
    """Mehrere Dateien eines Belegs als ein Text: Seite für Seite hintereinander."""
    ws, n = [], 0
    for g in gs:
        for w in g.woerter:
            ws.append(Wort(w.t, w.x0, w.y0, w.x1, w.y1, w.s + n))
        n += max((w.s for w in g.woerter), default=0) + 1
    mit = [g for g in gs if g.woerter]
    out = Gelesen(gs[0].pfad, ws, "pdf" if mit and all(g.quelle == "pdf" for g in mit) else mit[0].quelle if mit else "leer",
                  "" if ws else gs[0].fehler)
    out.weitere = [g.pfad for g in gs[1:]]
    out.streit = set().union(*(g.streit for g in gs))
    return out


def pdf_seiten(pfad):
    if Path(pfad).suffix.lower() != ".pdf":
        return 1
    from pypdf import PdfReader
    try:
        return len(PdfReader(str(pfad)).pages)
    except Exception:  # noqa: BLE001
        return 0


def pdf_teilen(pfad, ordner):
    """Jede Seite als eigenes PDF."""
    from pypdf import PdfReader, PdfWriter
    out = []
    for i, s in enumerate(PdfReader(str(pfad)).pages, 1):
        w = PdfWriter()
        w.add_page(s)
        p = Path(ordner) / f"{Path(pfad).stem}_Seite{i}.pdf"
        with open(p, "wb") as f:
            w.write(f)
        out.append(p)
    return out


def pdf_binden(dateien, ordner):
    """PDFs und Fotos zu einem PDF verbinden."""
    from pypdf import PdfReader, PdfWriter
    from .importer import bild_als_pdf
    w = PdfWriter()
    for i, f in enumerate(dateien):
        f = Path(f)
        if f.suffix.lower() != ".pdf":
            p = Path(ordner) / f"bild{i}.pdf"
            bild_als_pdf(f, p)
            f = p
        for s in PdfReader(str(f)).pages:
            w.add_page(s)
    ziel = Path(ordner) / f"{Path(dateien[0]).stem}.pdf"
    with open(ziel, "wb") as f:
        w.write(f)
    return ziel


def _zeilen(ws):
    out = []
    for w in sorted(ws, key=lambda w: (w.s, (w.y0 + w.y1) / 2, w.x0)):
        m, h = (w.y0 + w.y1) / 2, max(w.y1 - w.y0, 1)
        for z in reversed(out[-4:]):
            v = z[0]
            if v.s == w.s and abs((v.y0 + v.y1) / 2 - m) < 0.55 * min(max(v.y1 - v.y0, 1), h):
                z.append(w)
                break
        else:
            out.append([w])
    for z in out:
        z.sort(key=lambda w: w.x0)
    return out


def pdf_woerter(pfad, seiten=4):
    """Wörter samt Position aus einem digitalen PDF. Leere Liste = eingescannt."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LAParams, LTChar, LTContainer, LTTextLine
    ws = []

    def zeile(l, nr, hoehe):
        buf, x0, y0, x1, y1 = "", 0, 0, 0, 0
        for c in l:
            if isinstance(c, LTChar) and c.get_text().strip():
                if buf and c.x0 - x1 > 0.3 * max(c.size, 1):
                    ws.append(Wort(buf, x0, y0, x1, y1, nr))
                    buf = ""
                if not buf:
                    x0, y0, y1 = c.x0, hoehe - c.y1, hoehe - c.y0
                buf += c.get_text()
                x1, y0, y1 = c.x1, min(y0, hoehe - c.y1), max(y1, hoehe - c.y0)
            elif buf:
                ws.append(Wort(buf, x0, y0, x1, y1, nr))
                buf = ""
        if buf:
            ws.append(Wort(buf, x0, y0, x1, y1, nr))

    def tief(o, nr, hoehe):
        if isinstance(o, LTTextLine):
            zeile(o, nr, hoehe)
        elif isinstance(o, LTContainer):
            for k in o:
                tief(k, nr, hoehe)
    for nr, seite in enumerate(extract_pages(str(pfad), maxpages=seiten, laparams=LAParams(boxes_flow=None))):
        tief(seite, nr, seite.height)
    for w in ws:                    # Sonderzeichen mancher Schriften (Bindestrich/Doppelpunkt für Großbuchstaben)
        w.t = w.t.replace("\ue088", "-").replace("\ue092", ":").replace("\u00ad", "-").replace("\u2011", "-")
        w.t = re.sub(r"[\ue000-\uf8ff]", "", w.t)
    return [w for w in ws if w.t.strip()]


def pdf_bilder(pfad, ordner, seiten=2, breite=1700):
    """PDF-Seiten als PNG (für Texterkennung und KI)."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtPdf import QPdfDocument
    doc = QPdfDocument(None)
    doc.load(str(pfad))
    out = []
    for i in range(min(doc.pageCount(), seiten)):
        g = doc.pagePointSize(i)
        if g.width() <= 0:
            continue
        roh = doc.render(i, QSize(breite, int(breite * g.height() / g.width())))
        img = QImage(roh.size(), QImage.Format_RGB32)
        img.fill(QColor("white"))
        p = QPainter(img)
        p.drawImage(0, 0, roh)
        p.end()
        ziel = Path(ordner) / f"seite{i + 1}.png"
        if img.save(str(ziel)):
            out.append(ziel)
    doc.close()
    return out


def bild_vorbereiten(pfad, ordner, kante=2200):
    """Foto drehen (EXIF), verkleinern und als JPG ablegen."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QImageReader
    pfad = Path(pfad)
    ziel = Path(ordner) / "bild.jpg"
    if pfad.suffix.lower() in (".heic", ".heif"):
        from .handybelege import heic_zu_jpg
        if not heic_zu_jpg(pfad, ziel):
            return None
        img = QImage(str(ziel))
    else:
        r = QImageReader(str(pfad))
        r.setAutoTransform(True)
        r.setDecideFormatFromContent(True)
        img = r.read()
    if img.isNull():
        return None
    if max(img.width(), img.height()) < 1500:             # kleine Bildschirmfotos vergrößern, sonst leidet die Texterkennung
        img = img.scaled(img.width() * 3, img.height() * 3, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    if max(img.width(), img.height()) > kante:
        img = img.scaled(kante, kante, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    if img.hasAlphaChannel():
        from PySide6.QtGui import QColor, QPainter
        w = QImage(img.size(), QImage.Format_RGB32)
        w.fill(QColor("white"))
        p = QPainter(w)
        p.drawImage(0, 0, img)
        p.end()
        img = w
    return ziel if img.save(str(ziel), "JPG", 92) else None


# ---------------------------------------------------------------- Texterkennung des Betriebssystems
_PS = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function W($o,$t){$k=$m.MakeGenericMethod($t).Invoke($null,@($o));$k.Wait(-1)|Out-Null;$k.Result}
$f=W ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:QUITTLY_BILD)) ([Windows.Storage.StorageFile])
$s=W ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$d=W ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
$b=W ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$e=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if($e -eq $null){throw 'keine Sprache'}
$r=W ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
$o=@();foreach($l in $r.Lines){foreach($w in $l.Words){$q=$w.BoundingRect;$o+=,@($w.Text,$q.X,$q.Y,($q.X+$q.Width),($q.Y+$q.Height))}}
ConvertTo-Json -Compress -InputObject @($o)
"""

_JXA = r"""
ObjC.import('Vision');ObjC.import('AppKit');
function run(a){
 var img=$.NSImage.alloc.initWithContentsOfFile(a[0]);var rep=$.NSBitmapImageRep.imageRepWithData(img.TIFFRepresentation);
 var B=rep.pixelsWide,H=rep.pixelsHigh;
 var h=$.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(a[0]),$.NSDictionary.dictionary);
 var r=$.VNRecognizeTextRequest.alloc.init;r.recognitionLevel=0;r.usesLanguageCorrection=false;
 r.recognitionLanguages=$(['de-DE','en-US']);
 h.performRequestsError($([r]),null);var o=[];var n=r.results.count;
 for(var i=0;i<n;i++){var x=r.results.objectAtIndex(i);var c=x.topCandidates(1);if(c.count==0)continue;
  var b=x.boundingBox;o.push([ObjC.unwrap(c.objectAtIndex(0).string),b.origin.x*B,(1-b.origin.y-b.size.height)*H,(b.origin.x+b.size.width)*B,(1-b.origin.y)*H]);}
 return JSON.stringify(o);}
"""


def ocr_moeglich():
    return sys.platform in ("win32", "darwin") or bool(shutil.which("tesseract"))


def ocr(bild, seite=0):
    """Wörter aus einem Bild. Fehler → RuntimeError mit verständlichem Text."""
    env = dict(os.environ, QUITTLY_BILD=str(Path(bild).resolve()))
    try:
        if sys.platform == "win32":
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS],
                               capture_output=True, env=env, timeout=60, creationflags=0x08000000)
            if r.returncode:
                if b"keine Sprache" in r.stderr:
                    raise RuntimeError("Für die Texterkennung fehlt in Windows ein Sprachpaket (Einstellungen → Zeit und Sprache).")
                raise RuntimeError("Die Texterkennung von Windows hat nicht geantwortet.")
            roh = json.loads(r.stdout.decode("utf-8", "replace").strip() or "[]")
        elif sys.platform == "darwin":
            r = subprocess.run(["osascript", "-l", "JavaScript", "-e", _JXA, str(bild)], capture_output=True, timeout=60)
            if r.returncode:
                raise RuntimeError("Die Texterkennung von macOS hat nicht geantwortet.")
            roh = []
            for t, x0, y0, x1, y1 in json.loads(r.stdout.decode("utf-8", "replace") or "[]"):
                teile = t.split()                       # Vision liefert ganze Zeilen – auf Wörter aufteilen
                n, pos = max(len(t), 1), 0
                for w in teile:
                    a = t.index(w, pos)
                    pos = a + len(w)
                    roh.append((w, x0 + (x1 - x0) * a / n, y0, x0 + (x1 - x0) * pos / n, y1))
        elif shutil.which("tesseract"):
            r = subprocess.run(["tesseract", str(bild), "-", "-l", _tess_sprache(), "--psm", "6", "tsv"], capture_output=True, timeout=90)
            roh = []
            for z in r.stdout.decode("utf-8", "replace").splitlines()[1:]:
                s = z.split("\t")
                if len(s) >= 12 and s[11].strip() and float(s[10]) > 20:
                    x, y, b, h = map(int, s[6:10])
                    roh.append((s[11], x, y, x + b, y + h))
        else:
            raise RuntimeError("Auf diesem Computer gibt es keine Texterkennung für Bilder.")
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        raise RuntimeError("Die Texterkennung hat nicht funktioniert.") from e
    return [Wort(str(t), float(a), float(b), float(c), float(d), seite) for t, a, b, c, d in roh if str(t).strip()]


def bild_worte(pfad, ordner, seite=0):
    """Zweimal lesen: das Bild wie es ist und eine bereinigte Fassung (schwarz auf weiß, ohne Linien und Muster). So gehen auch bunte
    Rechnungen, weiße Schrift auf Farbe und Kästchen. → (Wörter, strittige Beträge, zerlegtes Bild)"""
    a = _getrennt(ocr(pfad, seite))
    try:
        from .bildlesen import Bild
        b = Bild(pfad)
        p = Path(ordner) / f"rein{seite}.png"
        b.schrift().save(str(p))
        c = _getrennt(ocr(p, seite))
    except (RuntimeError, OSError, ValueError, KeyError, IndexError):
        return a, set(), None                        # dann zählt die erste Lesung
    gut = lambda ws: sum(1 for w in ws if len(re.findall(r"\w", w.t)) >= 2 and len(re.findall(r"\w", w.t)) >= 0.6 * len(w.t))
    haupt, neben = (a, c) if gut(a) > gut(c) else (c, a)
    streit = set()
    ueber = lambda v, w: min(v.x1, w.x1) - max(v.x0, w.x0) > 0 and min(v.y1, w.y1) - max(v.y0, w.y0) > 0.3 * min(v.y1 - v.y0, w.y1 - w.y0)
    out = [w for w in haupt if re.search(r"\w|[€$&#%+\-/·•|§*]", w.t)]
    for w in neben:
        tr = [v for v in out if ueber(v, w)]
        if not tr:
            if re.search(r"\w{2}|\d", w.t):
                out.append(w)
        elif re.fullmatch(BETRAG, w.t) and not any(v.t == w.t for v in tr):
            for v in tr:
                if re.fullmatch(BETRAG, v.t):
                    streit |= {round(abs(zahl(v.t) or 0), 2), round(abs(zahl(w.t) or 0), 2)}
    return out, streit, b


def _tess_sprache():
    r = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True)
    return "deu" if "\ndeu" in r.stdout else "eng"


def lesen(pfad):
    """PDF oder Bild lesen. Wirft nie – ein Problem steht in .fehler."""
    pfad = Path(pfad)
    tmp = Path(tempfile.mkdtemp(prefix="quittly_lesen_"))
    try:
        if pfad.suffix.lower() == ".pdf":
            try:
                ws = pdf_woerter(pfad)
            except Exception as e:  # noqa: BLE001
                name = type(e).__name__
                return Gelesen(pfad, [], "leer", "Das PDF ist mit einem Passwort geschützt." if "Password" in name or "Encrypt" in name
                               else "Das PDF ist beschädigt und lässt sich nicht lesen.")
            if len(ws) >= 5:
                return Gelesen(pfad, ws, "pdf")
            bilder = pdf_bilder(pfad, tmp)
        elif pfad.suffix.lower() in BILDER:
            b = bild_vorbereiten(pfad, tmp)
            bilder = [b] if b else []
        else:
            return Gelesen(pfad, [], "leer", "Diese Dateiart kann Quittly nicht lesen.")
        if not bilder:
            return Gelesen(pfad, [], "leer", "Das Bild lässt sich nicht öffnen.")
        if not ocr_moeglich():
            return Gelesen(pfad, [], "leer", "Eingescannt – hier gibt es keine Texterkennung.")
        ws, streit = [], set()
        try:
            for i, b in enumerate(bilder):
                w, st, _b = bild_worte(b, tmp, i)
                ws += w
                streit |= st
        except RuntimeError as e:
            return Gelesen(pfad, [], "leer", str(e))
        g = Gelesen(pfad, ws, "ocr", "" if ws else "Kein Text gefunden.")
        g.streit = streit
        return g
    except OSError as e:
        return Gelesen(pfad, [], "leer", f"Datei nicht lesbar ({e.strerror or e}).")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ====================================================================== Deuten
def zahl(s):
    """„1.234,56“, „1,234.56“, „1 234,56 €“ → 1234.56"""
    s = re.sub(r"[^\d.,\-]", "", s or "")
    if not re.search(r"\d", s):
        return None
    k, p = s.rfind(","), s.rfind(".")
    if k > p:
        s = s.replace(".", "").replace(",", ".")
    elif p > k >= 0 or s.count(".") > 1:
        s = s.replace(",", "") if k >= 0 else s.replace(".", "", s.count(".") - 1)
    try:
        return float(s)
    except ValueError:
        return None


def datum(s):
    """Erstes Datum in einem Text als ISO oder None."""
    s = s or ""
    for m in re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b|\b(\d{1,2})[./\-]\s?(\d{1,2})[./\-]\s?(\d{4}|\d{2})\b|"
                         r"\b(\d{1,2})\.?\s*([A-Za-zäÄ]{3,9})\.?,?\s*(\d{4})\b|\b([A-Za-zäÄ]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b", s):
        g = m.groups()
        try:
            if g[0]:
                y, mo, d = int(g[0]), int(g[1]), int(g[2])
            elif g[3]:
                d, mo, y = int(g[3]), int(g[4]), int(g[5])
                if mo > 12 >= d:                # amerikanisch
                    d, mo = mo, d
            else:
                d, w, y = (int(g[6]), g[7], int(g[8])) if g[6] else (int(g[10]), g[9], int(g[11]))
                mo = MONATE.get(w.lower())
                if not mo:
                    continue
            y += 2000 if y < 100 else 0
            v = date(y, mo, d)
            if 2000 <= v.year <= date.today().year + 3:
                return v.isoformat()
        except (ValueError, TypeError):
            continue
    return None


def _norm(s):
    s = (s or "").lower().replace("ß", "ss")
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]", "", s)


_LABEL = {
    "nummer": ("rechnungsnummer", "rechnungsnr", "rechnungnr", "rechnungno", "renr", "honorarnotenr", "honorarnotennummer", "rechnungsno", "fakturanummer", "fakturanr", "invoicenumber",
               "invoiceno", "invoicenr", "belegnummer", "belegnr", "bonnr", "angebotsnummer", "angebotsnr", "angebotnr", "faktura"),
    "kundennummer": ("kundennummer", "kundennr", "ihrekundennummer", "kdnr", "customernumber", "customerno", "customerid"),
    "datum": ("rechnungsdatum", "belegdatum", "ausstellungsdatum", "angebotsdatum", "invoicedate", "dateofissue", "ausgestelltam",
              "datum", "date"),
    "lieferdatum": ("lieferdatum", "leistungsdatum", "leistungszeitraum", "lieferungam"),
    "faellig": ("faelligam", "faelligkeit", "zahlbarbis", "faelligbis", "duedate", "gueltigbis", "zahlbarbiszum"),
    "betrag": ("rechnungsbetrag", "gesamtbetragbrutto", "bruttobetrag", "summebrutto", "gesamtbrutto", "endbetrag", "zuzahlen", "zahlbetrag",
               "zuzahlenderbetrag", "gesamtbetrag", "gesamtsumme", "gesamtpreisbrutto", "amountdue", "grandtotal", "totaldue", "gesamthonorar", "rechnungssumme", "endsumme", "endpreis", "totalbetrag",
               "summetotal", "total", "summe", "gesamt",
               "betrag"),
}
_ALLE = {l: k for k, ls in _LABEL.items() for l in ls}
_ALLE.update({"ansprechpartner": "x", "ihransprechpartner": "x", "uid": "x", "ustid": "x", "uidnummer": "x", "gesamtbetragnetto": "x",
              "summenetto": "x", "nettobetrag": "x", "zwischensumme": "x", "bestellnummer": "x", "auftragsnummer": "x", "betreff": "x",
              "steuernummer": "x", "seite": "x", "beschreibung": "x", "menge": "x", "einzelpreis": "x", "gesamtpreis": "x"})


def _labels(g):
    """Alle Beschriftungen im Text: [(Art, Güte, Zeile, erstes Wort, letztes Wort)] – auch mit kleinen Tippfehlern."""
    out = []
    for zi, z in enumerate(g.zeilen):
        i = 0
        while i < len(z):
            best = None
            for n in (4, 3, 2, 1):
                if i + n > len(z):
                    continue
                roh = "".join(w.t for w in z[i:i + n])
                k = _norm(roh)
                if len(k) < 4 or len(re.sub(r"[^0-9]", "", k)) > 1:
                    continue
                if k in _ALLE:
                    best = (_ALLE[k], 100 - list(_ALLE).index(k) / 100, n)
                    break
                if len(k) >= 8 and k not in ("rechnung", "rechnungen", "honorarnote"):
                    t = difflib.get_close_matches(k, _ALLE, 1, 0.87)
                    if t and best is None:
                        best = (_ALLE[t[0]], 60, n)
            if best:
                out.append((best[0], best[1], zi, i, i + best[2] - 1))
                i += best[2]
            else:
                i += 1
    return out


def _weit(ws):
    return "".join(w.t if not i else ("  " if w.x0 - ws[i - 1].x1 > 0.75 * max(w.y1 - w.y0, 1) else " ") + w.t for i, w in enumerate(ws))


_SPALTEN = re.compile(r"(?i)\b(menge|anzahl|anz|einzelpreis|preis|einzel|bezeichnung|beschreibung|leistung|artikel|pos|position|std|satz|quantity|qty|"
                      r"description|unit|beitrag|honorar|stück|stk)\b")


def _tabkopf(z):
    """Ist die Zeile der Kopf der Positionstabelle? „Betrag“ oder „Gesamt“ darin ist nur eine Spalte."""
    t = " ".join(w.t for w in z)
    return len({m.lower() for m in _SPALTEN.findall(t)}) >= 2 and not re.search(r"\d[.,]\d{2}\b", t)


def _werte(g, art, muster, labels):
    """Werte zu einer Beschriftung: rechts daneben, sonst darunter (Tabelle). [(Güte, Treffer)]"""
    rx = re.compile(muster)
    out = []
    for a, guete, zi, i, j in labels:
        if a != art:
            continue
        z = g.zeilen[zi]
        ende = min([x[3] for x in labels if x[2] == zi and x[3] > j] or [len(z)])
        rechts = _weit(z[j + 1:ende])
        m = rx.search(rechts)
        if m:
            out.append((guete + 1, m.group(0), zi))
            continue
        x0, x1 = z[i].x0, z[j].x1
        nah = [w for dz in (-1, 1) if 0 <= zi + dz < len(g.zeilen) for w in g.zeilen[zi + dz]     # etwas versetzt daneben
               if w.s == z[0].s and w.x0 > x1 and min(w.y1, z[i].y1) - max(w.y0, z[i].y0) > 0.4 * (z[i].y1 - z[i].y0)]
        m = rx.search(" ".join(w.t for w in nah)) if ende == len(z) else None
        if m:
            out.append((guete, m.group(0), zi))
            continue
        links = max([z[x[4]].x1 for x in labels if x[2] == zi and x[4] < i] or [x0 - 60])
        re_ = min([z[x[3]].x0 for x in labels if x[2] == zi and x[3] > j] or [x1 + 160])
        for dz in (1, 2, 3):                          # Wert steht in der Spalte darunter
            if zi + dz >= len(g.zeilen) or g.zeilen[zi + dz][0].s != z[0].s:
                break
            sp = " ".join(w.t for w in g.zeilen[zi + dz] if w.x1 > (links + x0) / 2 and w.x0 < (x1 + re_) / 2)
            m = rx.search(sp)
            if m and not any(x[2] == zi + dz and x[0] == art for x in labels):
                out.append((guete - dz, m.group(0), zi + dz))
                break
    return sorted(out, key=lambda x: -x[0])


def _nummer_ok(s):
    return bool(s) and re.search(r"\d", s) and not datum(s) and not re.fullmatch(BETRAG, s) and len(s) <= 30


def deuten(g, db=None):
    """Regeln statt KI. Ergebnis-Felder siehe leer()."""
    r = leer(g)
    if not g.woerter:
        return r
    lab, t = _labels(g), g.text
    kopf = "\n".join(t.split("\n")[:40]).lower()
    d_muster = r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[./\-]\s?\d{1,2}[./\-]\s?(?:\d{4}|\d{2})\b|\d{1,2}\.?\s*[A-Za-zäÄ]{3,9}\.?,?\s*\d{4}|" \
               r"[A-Za-zäÄ]{3,9}\.?\s+\d{1,2},?\s+\d{4}"
    n_muster = r"(?=[A-Za-z0-9\-/_.#]*\d)[A-Za-z0-9#][A-Za-z0-9\-/_.]{1,29}"
    nr_muster = r"(?:[A-ZÄÖÜ]{1,4} (?=\d))?" + n_muster              # „BK 2026/0455“
    kd = [v for _g, v, _z in _werte(g, "kundennummer", n_muster, lab) if _nummer_ok(v)]
    r["kundennummer"] = kd[0].strip("#.") if kd else ""
    nr = [v.strip("#.") for _g, v, _z in _werte(g, "nummer", nr_muster, lab) if _nummer_ok(v)]
    if not nr:
        for m in re.finditer(r"(?i)\b(?:rechnung|faktura|invoice|angebot|beleg|honorarnote)s?\b[ :.\-|]*(?:nr|no|nummer|#)?\.?[ :#]*(" + n_muster + ")", t):
            if _nummer_ok(m.group(1)):
                nr = [m.group(1).strip("#.")]
                break
    if not nr:                                      # „NR: 0471/26“ oder „Nr. 26-0308“ allein – aber keine Kunden-, Steuer- oder Telefonnummer
        for z_ in g.weit[:30]:
            m = re.search(r"(?:^|\s{2}|[|:·] ?)(?i:nr|no|nummer)\s?[.:]*\s*(" + n_muster + ")", z_)
            if m and _nummer_ok(m.group(1)) and len(m.group(1)) > 2:
                nr = [m.group(1).strip("#.")]
                break
    if not nr:                                      # Überschrift „Rechnung“, die Nummer steht darunter
        st = _stuecke(g)
        for a in st:
            if re.fullmatch(r"(?i)(rechnung|invoice|honorarnote|faktura)( nr\.?| no\.?)?", a[0]):
                h = max(a[4] - a[2], 1)
                b = next((b for b in st if b[5] == a[5] and 0 < b[2] - a[2] < 3 * h and abs(b[1] - a[1]) < 1.5 * h), None)
                if b and re.fullmatch(nr_muster, b[0]) and _nummer_ok(b[0]):
                    nr = [b[0]]
                    break
    if nr and nr[0][-1:] in "/-":                    # Zahl nach dem Schrägstrich steht als eigenes Wort
        m = re.search(re.escape(nr[0]) + r"\s?(\d+)", t)
        nr[0] = nr[0] + m.group(1) if m else nr[0].rstrip("/-")
    nr = [v for v in nr if v != r["kundennummer"]]
    if not nr:                                      # Notlösung: Dateiname, z. B. „Rechnung_27130016.pdf“
        m = re.search(r"(?i)(?:rechnung|invoice|re|an|angebot)[-_ ]*([A-Z0-9][A-Z0-9\-]*\d{3,}[A-Z0-9\-]*)", g.pfad.stem)
        if m:
            nr = [m.group(1)]
    r["nummer"] = re.sub(r"(?i)^(nr|no)\.\s?(?=\w)", "", nr[0]) if nr else ""
    for f in ("datum", "lieferdatum", "faellig"):
        v = [datum(x) for _g, x, _z in _werte(g, f, d_muster, lab)]
        r[f] = next((x for x in v if x), "")
    if not r["faellig"]:
        m = re.search(r"(?i)(?:bis zum|zahlbar bis|fällig am|due)\D{0,12}(" + d_muster + ")", t)
        r["faellig"] = (datum(m.group(1)) or "") if m else ""
    if not r["datum"]:
        r["datum"] = next((x for x in (datum(z) for z in t.split("\n") if not re.search(r"(?i)\bbis\b|fällig|zahlbar|due", z))
                           if x and x <= date.today().isoformat()), "") or ""
    # Betrag: beste Beschriftung, bei gleicher Güte der größere Wert
    b = []
    lab_b = [x for x in lab if x[0] != "betrag" or not _tabkopf(g.zeilen[x[2]])]
    for guete, v, zi in _werte(g, "betrag", BETRAG, lab_b):
        zeile = g.weit[zi].lower()
        if re.search(r"netto|mwst|ust\b|steuer|rabatt|zwischen|gegeben|rückgeld|retour", zeile) and "brutto" not in zeile:
            continue
        x = [zahl(q) for q in re.findall(BETRAG, zeile)]
        b.append((round(guete), max([y for y in x if y is not None] or [zahl(v) or 0], key=abs)))
    if b:
        beste = max(x[0] for x in b)
        r["betrag"] = max((x[1] for x in b if x[0] >= beste - 1), key=abs)
    else:
        w_ = "\n".join(g.weit)
        x = [zahl(v) for v in re.findall(r"(" + BETRAG + r")\s*(?:€|EUR)", w_)] + [zahl(v) for v in re.findall(r"(?:€|EUR)\s*(" + BETRAG + ")", w_)]
        x = [v for v in x if v]
        r["betrag"] = max(x) if x else None
        if x:
            r["unsicher"].append("betrag")
    if re.search(r"\bUSD\b|\$\s?\d[\d.,]*[.,]\d{2}\b|\d[.,]\d{2}\s?\$", t) and not re.search(r"€|EUR", t):
        r["waehrung"] = "USD"
    elif re.search(r"\bCHF\b", t) and not re.search(r"€|EUR", t):
        r["waehrung"] = "CHF"
    if r["betrag"] is not None and "betrag" not in r["unsicher"]:       # steht irgendwo ein größerer Betrag, lieber prüfen lassen
        gr = [abs(zahl(v) or 0) for z_ in g.weit if not re.search(r"(?i)gegeben|bar\b|limit|guthaben|kontostand", z_)
              for v in re.findall(r"(?<![\d.,/])(?:" + BETRAG + r")(?![\d.,/]*\d)", z_) if not datum(z_)]
        if gr and max(gr) > abs(r["betrag"]) + 0.01:
            r["unsicher"].append("betrag")
    if r["betrag"]:
        ok, soll = gegenrechnen(g, abs(r["betrag"]))
        if ok:
            r["unsicher"] = [x for x in r["unsicher"] if x != "betrag"]
        elif soll and g.quelle == "ocr":              # Ziffer verlesen: Die Summe der Positionen ist verlässlicher, aber bitte prüfen
            r["betrag"] = soll if r["betrag"] > 0 else -soll
            r["unsicher"].append("betrag")
        elif ok is False or round(abs(r["betrag"]), 2) in g.streit:
            r["unsicher"].append("betrag")
        r["unsicher"] = list(dict.fromkeys(r["unsicher"]))
    m = re.search(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?\b", t)
    r["iban"] = re.sub(r"\s", "", m.group(0)) if m else ""
    r["iban"] = r["iban"][:{"AT": 20, "DE": 22, "CH": 21, "IT": 27}.get(r["iban"][:2], 34)]
    m = re.search(r"\b(ATU\d{8}|DE\d{9}|IE\d[A-Z0-9]\d{5}[A-Z]{1,2}|LU\d{8}|NL\d{9}B\d{2}|FR[A-Z0-9]{2}\d{9}|IT\d{11})\b", t.replace(" ", ""))
    r["uid"] = m.group(1) if m else ""
    r["reverse_charge"] = bool(re.search(r"(?i)reverse[ -]?charge|übergang der steuerschuld|steuerschuldnerschaft des leistungsempf", t))
    r["name"] = _haendler(g, db)
    # Was ist es?
    if re.search(r"mahnung|zahlungserinnerung|restforderung", kopf):
        r["art"] = "mahnung"
    elif eigene(g, db):
        r["art"] = "angebot" if re.search(r"\bangebot", kopf) and not re.search(r"\brechnung", kopf) else "eigene"
    elif re.search(r"stornorechnung|gutschrift|credit note|erstattung|refund", kopf):
        r["art"] = "gutschrift"
    elif r["betrag"] is not None:
        r["art"] = "beleg"
    r["mehrere"] = _mehrere(g, lab) if r["art"] in ("beleg", "gutschrift") and not g.weitere else 0
    if r["mehrere"]:
        r["unsicher"].append("betrag")
    return r


def gegenrechnen(g, b):
    """Stimmt der Gesamtbetrag mit dem Rest der Rechnung überein? → (True | False | None = nicht prüfbar, besserer Betrag | None)"""
    rx = r"(?<![\d.,/])(?:" + BETRAG + r")(?![\d.,/]*\d)"
    pos, rest, summe_da = [], [], False
    for z, ws in zip(g.weit, g.zeilen):
        v = [abs(zahl(x) or 0) for x in re.findall(rx, z)]
        if not v or datum(z):
            continue
        if re.search(r"(?i)\b(summe|gesamt\w*|total|netto\w*|zwischensumme|subtotal|ust|mwst|vat|\w*steuer|rabatt|skonto|versand|übertrag|\w*betrag|zu zahlen)\b", z):
            summe_da = True
            rest.append((z.lower(), v[-1]))
        elif len(v) >= 2 and not summe_da:
            m = re.search(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(?!\d)(?:[A-Za-zÄÖÜäöü²³.]+\s+)?(?:\$|€)?\s*(?:" + BETRAG + ")", z)
            menge = zahl(m.group(1)) if m else None
            pos.append((v[-1], bool(menge) and abs(menge * v[-2] - v[-1]) < 0.02 or abs(v[-1] - v[-2]) < 0.005))
        elif len(v) >= 2:
            pos.append((v[-1], False))
    gleich = lambda x: abs(x - b) < 0.021
    s = round(sum(p[0] for p in pos), 2)
    steuer = [v for z, v in rest if re.search(r"\b(ust|mwst|vat|umsatzsteuer|steuer)\b", z) and "netto" not in z]
    ab = [v for z, v in rest if re.search(r"rabatt|skonto|gutschein|abzgl|nachlass", z)]
    netto = [v for z, v in rest if re.search(r"netto|zwischensumme|subtotal", z)]
    wege = [x + sum(steuer) - sum(ab) for x in [s] * bool(pos) + netto] + [x + sum(steuer) for x in netto] + [s] * bool(pos)
    if any(gleich(x) for x in wege if x):
        return True, None
    if not pos and not netto:
        return None, None
    if pos and all(p[1] for p in pos) or netto and s and any(abs(s - n) < 0.021 for n in netto):
        kand = [round(x, 2) for x in wege if x]
        gl = str.maketrans("8693712", "0000172"[:7])         # leicht verwechselte Ziffern: 0 8 6 9 3 und 1 7
        gleich_ = lambda p, q: p == q or p.translate(gl) == q.translate(gl)

        def aehnlich(x, y):
            x, y = f"{x:.2f}", f"{y:.2f}"
            if len(x) == len(y):
                return sum(p != q for p, q in zip(x, y)) <= 3 and all(gleich_(p, q) for p, q in zip(x, y))
            lang, kurz = (x, y) if len(x) > len(y) else (y, x)
            return len(lang) == len(kurz) + 1 and any(lang[:i] + lang[i + 1:] == kurz for i in range(2))      # „3503,00“ statt „303,00“
        for x in kand:
            if aehnlich(x, b):
                return False, x
    return False, None


def _mehrere(g, lab):
    """Stehen auf mehreren Seiten eigene Belege? Zeichen dafür: jede Seite hat ihren eigenen Endbetrag und ihr eigenes Datum."""
    treffer = []
    for s in sorted({w.s for w in g.woerter}):
        t = Gelesen(g.pfad, [w for w in g.woerter if w.s == s], g.quelle)
        b = {zahl(v) for _q, v, _z in _werte(t, "betrag", BETRAG, _labels(t))} - {None, 0}
        d = next((x for x in (datum(m) for z in t.text.split("\n") for m in re.findall(r"\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{4}-\d{2}-\d{2}", z)) if x), "")
        if b and d:
            treffer.append((max(b, key=abs), d))
    return len(treffer) if len(treffer) > 1 and len(set(treffer)) > 1 else 0


def leer(g=None):
    return dict(datei=str(g.pfad) if g else "", art="anderes", nummer="", kundennummer="", datum="", lieferdatum="", faellig="", betrag=None,
                waehrung="EUR", name="", empfaenger="", iban="", uid="", reverse_charge=False, positionen=[], kategorie="", text="",
                unsicher=[], fehler=g.fehler if g else "", quelle=g.quelle if g else "", ki=False, mehrere=0,
                volltext=g.text if g else "")


_AN = re.compile(r"(?i)\b(kund\w*|liefer\w*|empfänger|rechnungsadresse|rechnung an|bill(ed)? to|ship(ped)? to|sold to|versand an|besteller|"
                 r"auftraggeber|käufer|z\. ?h(d|\.)|konto(inhaber)?|name)\b[^:]{0,20}:?")


def eigene(g, db):
    """Selbst geschriebene Rechnung? Eigene IBAN, Steuernummer oder UID im Text, sonst eigener Name im Briefkopf."""
    if not db:
        return False
    o = db.own_contact()
    flach = _norm(g.text)
    for f in ("iban", "steuernummer", "uid"):
        v = _norm(o[f] or "")
        if len(v) >= 8 and v in flach:
            return True
    namen = [n for n in (o["firma"], o["name"], db.setting("firmenname")) if n and len(_norm(n)) >= 6]
    if not namen:
        return False
    zeilen = g.text.split("\n")
    hits = [i for i, z in enumerate(zeilen) if any(_norm(n) in _norm(z) for n in namen)
            and not _AN.match(z.strip()) and not (i and _AN.fullmatch(zeilen[i - 1].strip()))]       # „Kunde: …“ ist der Empfänger
    # Als Empfänger steht der eigene Name allein in einer Zeile, darunter die eigene Straße
    strasse = _norm(o["strasse"] or "")
    for i in hits:
        if strasse and i + 2 < len(zeilen) and strasse in _norm(" ".join(zeilen[i + 1:i + 3])) and "/" not in zeilen[i] \
                and "·" not in zeilen[i] and i > 0:
            return False
    return bool(hits) and (hits[0] <= 3 or len(hits) >= 2)


_MARKEN = ("Amazon", "Adobe", "Apple", "Google", "Microsoft", "MediaMarkt", "Thomann", "Hofer", "Billa", "Spar", "OMV", "Shell", "BP", "Eni",
           "IKEA", "Hornbach", "OBI", "Bauhaus", "A1 Telekom", "Magenta", "Drei", "Canva", "Anthropic", "OpenAI", "Dropbox", "Spotify",
           "Fotoprofi", "Calumet", "Foto Wolf", "Libro", "Pagro", "dm", "ÖBB", "Asfinag", "PayPal", "Meta", "sevDesk", "Lidl", "Jet")


_FORM = r"(?:GmbH(?: & Co\.? KG)?|AG|KG|OG|e\.U\.|Ltd\.?|Limited|Inc\.?|S\.à r\.l\.|B\.V\.|SE|ZT)(?![\w])"
_PLZ = re.compile(r"\b(?:A-|D-|CH-|AT-)?\d{4,5} +[A-ZÄÖÜ][a-zäöüß]{2,}")
_KEINNAME = re.compile(r"(?i)^(rech|nung)$|rechnung|invoice|honorarnote|seite\b|page\b|datum|beleg|kunden|nummer|\bnr\b|summe|gesamt|betrag|menge|preis|tel\b|iban|bic\b|uid\b|"
                       r"zahl|umsatz|steuer|danke|sehr geehrte|lieferung|leistung|bezahlt|@|www\.|\d{4}|übertrag|projekt|einsatz|artikel|anbieter|kontakt|bank")


def _stuecke(g):
    """Zeilen an großen Lücken trennen: Spalten nebeneinander gehören nicht zusammen. [(Text, x0, y0, x1, y1, Seite)]"""
    out = []
    for z in g.zeilen:
        teil = []
        for w in z + [None]:
            weit_ = 1.6 if w is None or re.search(r"\w", w.t) and re.search(r"\w", teil[-1].t if teil else "") else 4
            if teil and (w is None or w.x0 - teil[-1].x1 > weit_ * max(w.y1 - w.y0, 1)):
                t = re.sub(r"^[^\w(„\"]+|[\s|·:\-]+$", "", " ".join(v.t for v in teil))
                if re.search(r"\w{2}", t):
                    out.append((t, teil[0].x0, min(v.y0 for v in teil), teil[-1].x1, max(v.y1 for v in teil), teil[0].s))
                teil = []
            if w is not None:
                teil.append(w)
    return out


def _bloecke(st):
    """Anschriften: untereinander stehende Zeilen, die mit Postleitzahl und Ort enden. [[Index, …]]"""
    out = []
    for i, s in enumerate(st):
        if not _PLZ.match(s[0]) or len(s[0]) > 45:
            continue
        b, h = [i], max(s[4] - s[2], 1)
        for k in range(i - 1, -1, -1):
            o, u = st[k], st[b[0]]
            if o[5] != s[5] or u[2] - o[4] > 2.2 * h:
                if o[5] != s[5] or u[2] - o[2] > 6 * h:
                    break
                continue
            if abs(o[1] - s[1]) < 1.2 * h and o[4] <= u[2] + 0.5 * h and len(b) < 6 and not re.search(r"[·|]|\s-\s|,.*,", o[0]):
                b.insert(0, k)
        if len(b) >= 2:
            out.append(b)
    return out


def _aussteller(g, db, nur_kunde=False):
    """Wer hat die Rechnung geschrieben? Hinweise sammeln: Absenderzeile, große Schrift oben, Rechtsform, passende Mail- oder Webadresse.
    Die Anschrift des Kunden scheidet aus."""
    st = [s for s in _stuecke(g) if s[5] == (g.zeilen[0][0].s if g.zeilen else 0)]
    if not st:
        return [] if nur_kunde else ""
    unten = max(s[4] for s in st)
    hoehe = sorted(s[4] - s[2] for s in st)[len(st) // 2]
    ich = []
    if db:
        o = db.own_contact()
        ich = [_norm(n) for n in (o["firma"], o["name"], db.setting("firmenname")) if n and len(_norm(n)) >= 5]
    absender = lambda t: bool(_PLZ.search(t)) and bool(re.search(r"\s[·|:\-–•]\s|, ", t)) and not re.match(r"^\W*(?:A-|D-)?\d{4,5} ", t)
    dom = [_norm(d) for d in re.findall(r"(?:@|www\.)([\w\-]+)(?:\.[\w\-]+)*\.[a-z]{2,}", g.text.lower())] + \
          [_norm(d) for d in re.findall(r"@[\w\-]+\.([\w\-]{4,})\.[a-z]{2,}", g.text.lower())] + \
          [_norm(d) for d in re.findall(r"(?<![\w@.])([a-z][\w\-]{3,})\.(?:at|de|com|net|eu|ch|io|org|example)\b", g.text.lower())]
    dom = [d for d in dom if len(d) >= 4 and d not in ("gmail", "gmx", "outlook", "icloud", "example")]
    kunde, bl = set(), []
    for b in _bloecke(st):                          # Aussteller und Kunde direkt untereinander: nach der ersten Ortszeile trennen
        o_ = [k for k, i in enumerate(b) if _PLZ.search(st[i][0])]
        bl += [b[:o_[0] + 1], b[o_[0] + 1:]] if len(o_) >= 2 and o_[0] + 1 < len(b) else [b]
    for b in bl:
        t = " ".join(st[i][0] for i in b)
        vor = [s for k, s in enumerate(st) if k not in b and abs(s[1] - st[b[0]][1]) < 2 * hoehe and 0 < st[b[0]][2] - s[2] < 5 * hoehe]
        punkte = 5 * any(n in _norm(t) for n in ich) + 3 * bool(re.search(r"(?i)\b(frau|herrn?|fam\.|familie|z\. ?h\.?|kunde|dr\.|mag\.)", t)) + \
            4 * any(absender(s[0]) or re.fullmatch(r"(?i)\W*(an|kunde|bill to|rechnungsadresse|empfänger)\W*", s[0]) for s in vor) - \
            3 * any(d[:6] in _norm(t) for d in dom) + (1 if st[b[0]][1] < 0.45 * max(s[3] for s in st) else 0) + (1 if st[b[0]][2] > 0.13 * unten else 0)
        if punkte < 3 and (not _PLZ.search(t) or st[b[0]][2] < 0.13 * unten and re.search(_FORM, st[b[0]][0])):
            continue                                # nur eine Zeile oder ein Firmenkopf ganz oben ist kein Kunde
        kunde |= {(punkte, tuple(b))}
    kunde = set(max(kunde)[1]) if kunde and max(kunde)[0] >= 2 else set()
    if nur_kunde:
        return [st[i][0] for i in sorted(kunde)]
    best = ("", 0)
    for i, (t, x0, y0, x1, y1, _s) in enumerate(st):
        if i in kunde or any(n in _norm(t) for n in ich) or re.match(r"(?i)(kunde|an|bill to|z\. ?h)\b", t):
            continue
        p = 0
        if absender(t) and y0 < 0.45 * unten:
            t, p = re.split(r"\s[·|:\-–•]\s|, ", t)[0], 5
        m = re.search(r"((?:[A-ZÄÖÜ0-9][\w&.\-/]*[ ]){1,4}" + _FORM + ")", t)
        if m and (y0 < 0.5 * unten or y0 > 0.85 * unten):
            t, p = m.group(1), p + 3
        elif p == 0 and y0 > 0.3 * unten:
            continue
        if re.search(r"@|\w\.(at|de|com|net|eu|ch|io|org|example)\b", t):
            continue
        if len(t) < 3 or not re.search(r"[A-Za-zÄÖÜäöü]{3}", t) or _KEINNAME.search(t) or _PLZ.search(t) or len(t) > 60:
            continue
        if y0 < 0.25 * unten:
            p += min(3.5, 1.4 * max((y1 - y0) / max(hoehe, 1) - 1, 0)) + 1
        n = _norm(t)
        if any(d in n or len(n) >= 5 and n in d or len(d) >= 6 and d[:6] in n for d in dom):
            p += 4
        if re.search(r"(?i)stra(ß|ss)e|gasse|weg\b|platz\b|allee|\d+$", t):
            p -= 4
        if p > best[1] + 0.01:
            best = (re.sub(r"^\W+|[\W_]+$", "", t.strip()) if not re.search(_FORM + "$", t) else t.strip(), p)
    return best[0][:60] if best[1] >= 2.4 else ""


def _haendler(g, db):
    t, z = g.text, g.text.split("\n")
    flach = " " + re.sub(r"[^a-z0-9äöüß]+", " ", t.lower()) + " "
    if db:
        best = ("", 0)
        for c in db.q("SELECT firma, name FROM contacts WHERE typ='Lieferant'"):
            n = (c["firma"] or c["name"] or "").strip()
            k = re.sub(r"[^a-z0-9äöüß]+", " ", n.lower()).strip()
            if len(k) >= 4 and f" {k} " in flach and len(k) > best[1]:
                best = (n, len(k))
        if best[0]:
            return best[0]
    m = re.search(r"(?m)^\s*([A-ZÄÖÜ0-9][\w&.\-]*(?:[ ][\w&.\-]+){0,3}[ ](?:GmbH(?: & Co\.? KG)?|AG|KG|OG|e\.U\.|Ltd\.?|Limited|Inc\.?|S\.à r\.l\.|"
                  r"B\.V\.|SE))(?![\w])", "\n".join(z[:12]) + "\n" + "\n".join(z[-8:]))
    if db:                                          # der eigene Name im Adressfeld ist nie der Händler
        o = db.own_contact()
        ich = [_norm(n) for n in (o["firma"], o["name"], db.setting("firmenname")) if n and len(_norm(n)) >= 5]
        z = [l for l in z if not any(n in _norm(l) for n in ich)]
        if m and any(n in _norm(m.group(1)) or _norm(m.group(1)) in n for n in ich):
            m = None
    kopf = "\n".join(z[:10])
    for b in _MARKEN:
        if re.search(r"(?<![\w])" + re.escape(b) + r"(?![\w])", kopf, 0 if len(b) < 4 else re.I):
            return b
    n = _aussteller(g, db)
    if n:
        return n
    k = [_norm(x) for x in _aussteller(g, db, True)]
    z = [l for l in z if not any(len(x) > 3 and x in _norm(l) for x in k)]
    if m and any(_norm(m.group(1)) in x for x in k):
        m = None
    if m:
        return m.group(1).strip()
    for l in z[:8]:
        l = l.strip()
        if re.search(r"(?i)\b(menge|einzelpreis|gesamtpreis|qty|quantity)\b", l):
            break
        if len(l) >= 3 and re.search(r"[A-Za-zÄÖÜäöü]{3}", l) and not re.search(r"(?i)rechnung|invoice|seite|page|datum|beleg|kundennummer|"
                                                                                r"^\d|\d{4,}|@|www|\w\.(at|de|com|net|eu|ch|io|org|example)\b|\w(gasse|straße|strasse|weg|platz|allee)\b", l):
            return re.sub(r"^[^\w(„\"]+", "", l)[:60]
    return ""


# ====================================================================== Vergleich mit den vorhandenen Daten
def pruefsumme(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def vorhandene_belege(db):
    """{Dateigröße: [(booking_id, Pfad)]} – für „dieser Beleg ist schon da“."""
    out = {}
    for a in db.q("SELECT booking_id, pfad FROM attachments"):
        p = db.data_dir / a["pfad"]
        try:
            out.setdefault(p.stat().st_size, []).append((a["booking_id"], p))
        except OSError:
            pass
    return out


def abgleich(db, r, belege=None):
    """Quittly vergleicht selbst (nie die KI). Liefert dict(vorschlag, buchung, hinweise, kategorie_id, contact_id).
    vorschlag: neu | anhaengen | vorhanden | rechnung | pruefen"""
    from .core import eur, iso_to_de
    out = dict(vorschlag="pruefen", buchung=None, hinweise=[], kategorie_id=None, contact_id=None, treffer=[], gut=[], gut_sicher=False)
    p = Path(r["datei"])
    try:
        for bid, q in (belege if belege is not None else vorhandene_belege(db)).get(p.stat().st_size, []):
            if pruefsumme(p) == pruefsumme(q):
                b = db.one("SELECT * FROM bookings WHERE id=?", (bid,))
                if b:
                    out.update(vorschlag="vorhanden", buchung=bid, datei=True)
                    out["hinweise"].append(f"Diese Datei hängt schon an „{b['beschreibung']}“ vom {iso_to_de(b['datum'])}.")
                    return out
    except OSError:
        pass
    if r["art"] in ("eigene", "angebot"):
        typ = "Angebot" if r["art"] == "angebot" else "Rechnung"
        out["vorschlag"] = "rechnung"
        d = db.one("SELECT * FROM documents WHERE typ=? AND nummer=?", (typ, r["nummer"])) if r["nummer"] else None
        if d:
            out["vorschlag"] = "vorhanden"
            un = []
            s = db.document_total(d["id"])
            if r["betrag"] is not None and abs(abs(s) - abs(r["betrag"])) > 0.01:
                un.append(f"Betrag {eur(r['betrag'])}, in Quittly {eur(s)}")
            if r["datum"] and d["datum"] and r["datum"] != d["datum"][:10]:
                un.append(f"Datum {iso_to_de(r['datum'])}, in Quittly {iso_to_de(d['datum'])}")
            out["hinweise"].append(f"{typ} {r['nummer']} gibt es schon" + (" – aber anders: " + "; ".join(un) if un else "."))
            out["anders"] = bool(un)
        if not r["nummer"]:
            out["hinweise"].append("Rechnungsnummer nicht erkannt.")
        return out
    if r["art"] == "mahnung":
        out["hinweise"].append("Sieht nach einer Mahnung aus.")
        return out
    if r["betrag"] is None:
        out["hinweise"].append(r["fehler"] or "Kein Betrag erkannt.")
        return out
    art = "E" if r["art"] == "gutschrift" else "A"
    # Kontakt und Kategorie wie beim letzten Mal
    nk = _norm(r["name"])
    if nk:
        for c in db.q("SELECT id, firma, name FROM contacts WHERE typ<>'Eigene'"):
            if any(len(_norm(x)) >= 4 and (_norm(x) == nk or (len(nk) >= 6 and _norm(x).startswith(nk))) for x in (c["firma"], c["name"])):
                out["contact_id"] = c["id"]
                break
    text = f"{r['name']} {r['text']}"
    out["kategorie_id"] = db.rule_for(art, text)
    if art == "E":
        out["gut"], out["gut_sicher"] = gutschrift_kaeufe(db, r, r["datum"])
        c = db.one("SELECT id FROM categories WHERE art='E' AND name LIKE 'Storno%'")
        out["kategorie_id"] = out["kategorie_id"] or (c["id"] if c else None)
        if out["gut_sicher"]:
            b = db.one("SELECT beschreibung, datum FROM bookings WHERE id=?", (out["gut"][0],))
            out["hinweise"].append(f"Gehört wahrscheinlich zum Kauf „{b['beschreibung']}“ vom {iso_to_de(b['datum'])}.")
        else:
            out["hinweise"].append("Zu welchem Kauf gehört die Gutschrift? Bitte unten wählen.")
    if not out["kategorie_id"] and nk:
        for b in db.q("SELECT beschreibung, kategorie_id FROM bookings b JOIN categories c ON c.id=b.kategorie_id WHERE b.art=? AND "
                      "c.name<>'Nicht zugeordnet' ORDER BY datum DESC LIMIT 800", (art,)):
            if nk in _norm(b["beschreibung"]) or (len(_norm(b["beschreibung"])) >= 5 and _norm(b["beschreibung"]) in nk):
                out["kategorie_id"] = b["kategorie_id"]
                break
    if not out["kategorie_id"] and r["kategorie"]:
        c = db.one("SELECT id FROM categories WHERE art=? AND name=?", (art, r["kategorie"]))
        out["kategorie_id"] = c["id"] if c else None
    # Gibt es die Buchung schon (z. B. vom Bankimport)?
    treffer = []
    fremd = r["waehrung"] != "EUR"               # am Konto steht ein anderer Betrag: nur Händler, Datum und ungefähre Höhe zählen
    von, bis = (0.4, 2.5) if fremd else (1, 1)
    for b in db.q("SELECT b.*, (SELECT COUNT(*) FROM attachments a WHERE a.booking_id=b.id) n FROM bookings b WHERE art=? AND "
                  "betrag BETWEEN ? AND ?", (art, abs(r["betrag"]) * von - 0.006, abs(r["betrag"]) * bis + 0.006)):
        try:
            tage = (date.fromisoformat(b["datum"][:10]) - date.fromisoformat(r["datum"])).days if r["datum"] else 0
        except ValueError:
            continue
        name = bool(nk) and (nk[:6] in _norm(f"{b['beschreibung']} {b['notiz']}"))
        if fremd and (not name or tage > 12 or b["n"]):
            continue
        if -4 <= tage <= (45 if name else 12):
            treffer.append((name, not b["n"], -abs(tage), b))
    treffer.sort(key=lambda x: x[:3], reverse=True)
    out["treffer"] = [x[3]["id"] for x in treffer]
    if treffer:
        name, ohne, _t, b = treffer[0]
        out["buchung"] = b["id"]
        wo = f"„{b['beschreibung'] or 'ohne Text'}“ vom {iso_to_de(b['datum'])}"
        if ohne:
            out["vorschlag"] = "anhaengen"
            out["hinweise"].append(f"Passt zur Buchung {wo}" + (f" mit {eur(b['betrag'])}. Bitte prüfen." if fremd else "."))
        elif name:
            out["vorschlag"] = "vorhanden"
            out["hinweise"].append(f"Schon gebucht: {wo}, mit Beleg.")
        else:
            out["vorschlag"] = "neu"
            out["hinweise"].append(f"Gleicher Betrag wie {wo} – ist das dieselbe Ausgabe?")
    else:
        out["vorschlag"] = "neu"
    if fremd and not treffer:
        out["hinweise"].append(f"Betrag in {r['waehrung']} – trag den Euro-Betrag vom Konto ein.")
    if r["reverse_charge"] or (r["uid"] and not r["uid"].startswith("ATU")):
        out["hinweise"].append("Firma aus dem EU-Ausland: Reverse Charge prüfen (Steuer-Wiki).")
    if "betrag" in r["unsicher"]:
        out["hinweise"].append("Betrag bitte prüfen.")
    return out


def gutschrift_kaeufe(db, r, tag=""):
    """Käufe, zu denen eine Gutschrift gehören kann, passendste zuerst → ([Buchungs-IDs], ist der erste eindeutig?)"""
    nk, t = _norm(r["name"])[:6], _norm(" ".join(filter(None, (r.get("volltext"), r["nummer"]))))
    out = []
    for b in db.q("SELECT b.id, b.betrag, b.beschreibung, b.notiz FROM bookings b LEFT JOIN categories c ON c.id=b.kategorie_id WHERE "
                  "b.art='A' AND b.datum<=? AND COALESCE(c.name,'') NOT LIKE 'Privat%' AND COALESCE(c.name,'') NOT LIKE 'Storno%' "
                  "ORDER BY b.datum DESC LIMIT 400", (tag or date.today().isoformat(),)):
        m = re.search(r"Rechnung (\S{3,})", b["notiz"] or "")
        nr = bool(m) and len(_norm(m.group(1))) >= 4 and _norm(m.group(1)) in t
        name = len(nk) >= 4 and nk in _norm(f"{b['beschreibung']} {b['notiz']}")
        gross = b["betrag"] + 0.006 >= abs(r["betrag"] or 0)
        out.append(((8 if nr else 0) + (4 if name else 0) + (1 if gross else 0) + (1 if abs(b["betrag"] - abs(r["betrag"] or 0)) < 0.006 else 0),
                    b["id"]))
    out.sort(key=lambda x: -x[0])
    sicher = bool(out) and out[0][0] >= 5 and (len(out) == 1 or out[1][0] < out[0][0])
    return [x[1] for x in out[:60]], sicher


def erkenne(pfad, db):
    """Lesen + deuten ohne KI → (Ergebnis, Gelesen)"""
    g = lesen(pfad)
    return deuten(g, db), g
