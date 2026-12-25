"""Gemeinsame Datei-Vorschau mit Zoom (Strg + / Strg − / Strg+Mausrad, Knöpfe − / + / Einpassen).

Unterstützt: PDF, Bilder (JPG, PNG, TIFF, WebP, BMP, GIF, HEIC falls vom System unterstützt), RAW-Dateien
(eingebettetes Vorschaubild: CR2, CR3, NEF, ARW, RAF, ORF, RW2, DNG, PEF, SRW), Excel (xlsx/xlsm), CSV,
Word (docx), PowerPoint (pptx, Text), OpenDocument-Text (odt), Text/Markdown/JSON/XML, Videos (Abspielen).
Der Zoom wird pro Bereich (key) gemerkt."""
import csv
import html
import os
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSettings, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QScrollArea, QStackedWidget, QTextBrowser,
                               QVBoxLayout, QWidget)

from .icons import push

BILD = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp", ".gif", ".heic", ".heif", ".avif", ".jfif"}
RAW = {".cr2", ".cr3", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".raf", ".orf", ".rw2", ".dng", ".pef", ".srw",
       ".3fr", ".iiq", ".x3f", ".erf", ".kdc", ".mos", ".mrw", ".rwl"}
TABELLE = {".xlsx", ".xlsm", ".csv", ".tsv"}
WORD = {".docx", ".odt"}
FOLIEN = {".pptx"}
TEXT = {".txt", ".md", ".log", ".json", ".xml", ".ini", ".cfg", ".yaml", ".yml", ".html", ".htm", ".py", ".bat",
        ".sh", ".csv"}
VIDEO = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".mts", ".wmv"}
AUDIO = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}

MAX_ROWS = 300
MAX_COLS = 40
ZOOMS = [0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 6.0, 8.0]


# ---------------------------------------------------------------- RAW: eingebettetes JPEG
def raw_preview(path, max_bytes=120 * 1024 * 1024):
    """Größtes eingebettetes JPEG aus einer RAW-Datei holen (alle gängigen Kameras betten eines ein).
    Kein Entwickeln der Rohdaten nötig → schnell und ohne Zusatzbibliotheken."""
    try:
        size = os.path.getsize(path)
        if size > max_bytes:
            return QImage()
        data = Path(path).read_bytes()
    except OSError:
        return QImage()
    best, best_px = None, 0
    pos, n = 0, 0
    while n < 60:
        i = data.find(b"\xff\xd8\xff", pos)
        if i < 0:
            break
        n += 1
        pos = i + 3
        ba = QByteArray(data[i:i + 64 * 1024])          # Kopf reicht für die Größe
        buf = QBuffer()
        buf.setData(ba)
        buf.open(QIODevice.ReadOnly)
        r = QImageReader(buf, b"jpg")
        sz = r.size()
        if sz.isValid() and sz.width() * sz.height() > best_px and sz.width() < 20000:
            best, best_px = i, sz.width() * sz.height()
    if best is None:
        return QImage()
    # bis zum passenden Ende lesen (Qt hört beim EOI-Marker selbst auf)
    img = QImage()
    img.loadFromData(QByteArray(data[best:]), "JPG")
    if img.isNull():
        return img
    # Ausrichtung aus EXIF der RAW-Datei (TIFF-Orientation-Tag 0x0112) – grob, reicht für die Vorschau
    o = _tiff_orientation(data[:65536])
    if o in (3, 6, 8):
        from PySide6.QtGui import QTransform
        img = img.transformed(QTransform().rotate({3: 180, 6: 90, 8: 270}[o]))
    return img


def _tiff_orientation(head):
    try:
        if head[:2] == b"II":
            bo = "little"
        elif head[:2] == b"MM":
            bo = "big"
        else:
            return 1
        off = int.from_bytes(head[4:8], bo)
        cnt = int.from_bytes(head[off:off + 2], bo)
        for k in range(cnt):
            e = off + 2 + 12 * k
            if int.from_bytes(head[e:e + 2], bo) == 0x0112:
                return int.from_bytes(head[e + 8:e + 10], bo)
    except Exception:  # noqa: BLE001
        pass
    return 1


# ---------------------------------------------------------------- Office → HTML
def _css():
    from . import theme as T
    line = T.d("#e5e7eb")
    head = T.d("#f3f4f6")
    return (f"<style>table{{border-collapse:collapse}} td,th{{border:1px solid {line};padding:3px 6px;"
            f"white-space:nowrap}} th{{background:{head};font-weight:600}} h1{{font-size:20px}} "
            f"h2{{font-size:17px}} h3{{font-size:15px}} .muted{{color:#888}}</style>")


def xlsx_html(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = [_css()]
    try:
        for ws in wb.worksheets[:8]:
            out.append(f"<h3>{html.escape(ws.title)}</h3><table>")
            rows = 0
            for row in ws.iter_rows(values_only=True):
                if rows >= MAX_ROWS:
                    out.append(f"<tr><td colspan='{MAX_COLS}' class='muted'>… weitere Zeilen</td></tr>")
                    break
                cells = list(row[:MAX_COLS])
                while cells and cells[-1] in (None, ""):
                    cells.pop()
                if not cells and rows == 0:
                    continue
                tag = "th" if rows == 0 else "td"
                out.append("<tr>" + "".join(f"<{tag}>{html.escape(_fmt(c))}</{tag}>" for c in cells) + "</tr>")
                rows += 1
            out.append("</table>")
        if len(wb.worksheets) > 8:
            out.append(f"<p class='muted'>… und {len(wb.worksheets) - 8} weitere Blätter</p>")
    finally:
        wb.close()
    return "".join(out)


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if v != int(v) else str(int(v))
    if hasattr(v, "strftime"):
        return v.strftime("%d.%m.%Y") if not getattr(v, "hour", 0) else v.strftime("%d.%m.%Y %H:%M")
    return str(v)


def csv_html(path):
    raw = Path(path).read_bytes()[:2_000_000]
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=";,\t|")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if text.count(";") > text.count(",") else ","
    out = [_css(), "<table>"]
    for i, row in enumerate(csv.reader(text.splitlines(), dialect)):
        if i >= MAX_ROWS:
            out.append("<tr><td class='muted'>… weitere Zeilen</td></tr>")
            break
        tag = "th" if i == 0 else "td"
        out.append("<tr>" + "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in row[:MAX_COLS]) + "</tr>")
    out.append("</table>")
    return "".join(out)


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_html(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(f"{W}body")
    out = [_css()]

    def para(p):
        style = p.find(f"{W}pPr/{W}pStyle")
        sname = (style.get(f"{W}val") if style is not None else "") or ""
        parts = []
        for r in p.iter(f"{W}r"):
            t = "".join((x.text or "") if x.tag == f"{W}t" else ("\t" if x.tag == f"{W}tab" else
                        "<br>" if x.tag == f"{W}br" else "") for x in r)
            t = html.escape(t).replace("&lt;br&gt;", "<br>")
            rpr = r.find(f"{W}rPr")
            if rpr is not None:
                if rpr.find(f"{W}b") is not None:
                    t = f"<b>{t}</b>"
                if rpr.find(f"{W}i") is not None:
                    t = f"<i>{t}</i>"
                if rpr.find(f"{W}u") is not None:
                    t = f"<u>{t}</u>"
            parts.append(t)
        txt = "".join(parts)
        m = re.search(r"(?:Heading|berschrift)\s*(\d)", sname, re.I)
        if m:
            lvl = min(int(m.group(1)), 4)
            return f"<h{lvl}>{txt}</h{lvl}>"
        if sname.lower().startswith("title") or sname.lower() == "titel":
            return f"<h1>{txt}</h1>"
        if p.find(f"{W}pPr/{W}numPr") is not None:
            return f"<div>• {txt}</div>"
        return f"<p style='margin:4px 0'>{txt or '&nbsp;'}</p>"

    for el in list(body if body is not None else []):
        if el.tag == f"{W}p":
            out.append(para(el))
        elif el.tag == f"{W}tbl":
            out.append("<table>")
            for tr in el.iter(f"{W}tr"):
                out.append("<tr>" + "".join(
                    "<td>" + "".join(para(p) for p in tc.iter(f"{W}p")) + "</td>" for tc in tr.iter(f"{W}tc"))
                    + "</tr>")
            out.append("</table>")
    return "".join(out)


def odt_html(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("content.xml"))
    ns = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    out = [_css()]
    for el in root.iter():
        if el.tag == f"{ns}h":
            out.append(f"<h2>{html.escape(''.join(el.itertext()))}</h2>")
        elif el.tag == f"{ns}p":
            out.append(f"<p style='margin:4px 0'>{html.escape(''.join(el.itertext())) or '&nbsp;'}</p>")
    return "".join(out)


def pptx_html(path):
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    out = [_css()]
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.findall(r"\d+", n)[-1]))
        for i, n in enumerate(slides, 1):
            root = ET.fromstring(z.read(n))
            out.append(f"<h3>Folie {i}</h3>")
            for p in root.iter(f"{A}p"):
                t = "".join(x.text or "" for x in p.iter(f"{A}t")).strip()
                if t:
                    out.append(f"<div>{html.escape(t)}</div>")
    return "".join(out)


def text_html(path):
    raw = Path(path).read_bytes()[:1_000_000]
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            t = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return f"<pre style='font-family:Consolas,Menlo,monospace;white-space:pre-wrap'>{html.escape(t)}</pre>"


def human(b):
    for unit in ("B", "KB", "MB", "GB"):
        if b < 1024 or unit == "GB":
            return f"{b:.0f} {unit}" if unit in ("B", "KB") else f"{b:.1f} {unit}".replace(".", ",")
        b /= 1024


# ---------------------------------------------------------------- Widget
class _ImageView(QScrollArea):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setAlignment(Qt.AlignCenter)
        self.setFrameShape(QScrollArea.NoFrame)
        self.lbl = QLabel()
        self.lbl.setAlignment(Qt.AlignCenter)
        self.setWidget(self.lbl)
        self.setWidgetResizable(False)
        self.img = None
        self._drag = None

    def set_image(self, img):
        self.img = img
        self.render()

    def render(self):
        if self.img is None or self.img.isNull():
            self.lbl.clear()
            return
        z = self.owner.zoom
        vp = self.viewport().size()
        if z is None:          # einpassen (nie über 100 %)
            s = self.img.size().scaled(QSize(max(vp.width() - 4, 50), max(vp.height() - 4, 50)), Qt.KeepAspectRatio)
            if s.width() > self.img.width():
                s = self.img.size()
        else:
            s = QSize(max(1, int(self.img.width() * z)), max(1, int(self.img.height() * z)))
        pm = QPixmap.fromImage(self.img.scaled(s, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.lbl.setPixmap(pm)
        self.lbl.resize(pm.size())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.owner.zoom is None:
            self.render()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.owner.zoom_step(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
            return
        super().wheelEvent(e)

    # mit der Maus verschieben, wenn vergrößert
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = (e.position().toPoint(), self.horizontalScrollBar().value(), self.verticalScrollBar().value())
            self.setCursor(Qt.ClosedHandCursor)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag:
            p, h, v = self._drag
            d = e.position().toPoint() - p
            self.horizontalScrollBar().setValue(h - d.x())
            self.verticalScrollBar().setValue(v - d.y())
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.unsetCursor()
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.owner.on_double:
            self.owner.on_double()
        super().mouseDoubleClickEvent(e)


class _Text(QTextBrowser):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setOpenExternalLinks(True)
        self.base = self.font().pointSizeF() or 10

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.owner.zoom_step(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
            return
        super().wheelEvent(e)


class ZoomBar(QWidget):
    """− 100 % + Einpassen"""

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.minus = QPushButton("−")
        self.plus = QPushButton("+")
        self.fit = QPushButton("Einpassen")
        for b in (self.minus, self.plus):
            b.setFixedWidth(32)
            b.setStyleSheet("padding-left: 0; padding-right: 0")
        self.minus.setToolTip("Verkleinern (Strg −)")
        self.plus.setToolTip("Vergrößern (Strg +)")
        self.fit.setToolTip("An Fenster anpassen (Strg 0)")
        self.lbl = QLabel("")
        self.lbl.setMinimumWidth(44)
        self.lbl.setAlignment(Qt.AlignCenter)
        self.lbl.setObjectName("hint")
        self.minus.clicked.connect(lambda: owner.zoom_step(-1))
        self.plus.clicked.connect(lambda: owner.zoom_step(1))
        self.fit.clicked.connect(owner.zoom_fit)
        h.addStretch()
        for w in (self.minus, self.lbl, self.plus, self.fit):
            h.addWidget(w)

    def update_label(self, z):
        self.lbl.setText("Einpassen" if z is None else f"{round(z * 100)} %")
        self.fit.setEnabled(z is not None)


def _install_shortcuts(widget, owner):
    from .hotkeys import get
    pairs = [(get("zoom_in"), lambda: owner.zoom_step(1)), ("Ctrl+=", lambda: owner.zoom_step(1)),
             (get("zoom_out"), lambda: owner.zoom_step(-1)), (get("zoom_fit"), owner.zoom_fit)]
    owner._shortcuts = []
    for seq, fn in pairs:
        if not seq:
            continue
        sc = QShortcut(QKeySequence(seq), widget)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(fn)
        owner._shortcuts.append(sc)


class PdfZoom:
    """Zoom für einen vorhandenen QPdfView (Rechnungs-Editor, Vorlagen …)."""

    def __init__(self, view, key, host=None):
        self.view, self.key = view, key
        self.zoom = _load_zoom(key)
        self.bar = ZoomBar(self)
        _install_shortcuts(host or view, self)
        self.apply()
        _wheel(view, self)
        view.setContextMenuPolicy(Qt.CustomContextMenu)
        view.customContextMenuRequested.connect(self._menue)

    def _menue(self, pos):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self.view)
        m.addAction("Vergrößern", lambda: self.zoom_step(1))
        m.addAction("Verkleinern", lambda: self.zoom_step(-1))
        m.addAction("Einpassen", self.zoom_fit)
        m.exec(self.view.viewport().mapToGlobal(pos))

    def zoom_step(self, d):
        self.zoom = _next_zoom(self.zoom if self.zoom is not None else _pdf_fit_factor(self.view), d)
        self.apply()

    def zoom_fit(self):
        self.zoom = None
        self.apply()

    def apply(self):
        from PySide6.QtPdfWidgets import QPdfView
        if self.zoom is None:
            self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        else:
            self.view.setZoomMode(QPdfView.ZoomMode.Custom)
            self.view.setZoomFactor(self.zoom)
        self.bar.update_label(self.zoom)
        _save_zoom(self.key, self.zoom)


def _wheel(view, owner):
    from PySide6.QtCore import QObject, QEvent

    class F(QObject):
        def eventFilter(self, o, e):
            if e.type() == QEvent.Wheel and e.modifiers() & Qt.ControlModifier:
                owner.zoom_step(1 if e.angleDelta().y() > 0 else -1)
                return True
            return False
    f = F(view)
    view.viewport().installEventFilter(f)
    owner._wheel_filter = f


def _pdf_fit_factor(view):
    try:
        z = view.zoomFactor()
        return z if z > 0 else 1.0
    except Exception:  # noqa: BLE001
        return 1.0


def _next_zoom(cur, d):
    cur = cur or 1.0
    if d > 0:
        return next((z for z in ZOOMS if z > cur + 0.001), ZOOMS[-1])
    return next((z for z in reversed(ZOOMS) if z < cur - 0.001), ZOOMS[0])


def _load_zoom(key):
    v = QSettings("Quittly", "Quittly").value(f"vorschau/zoom/{key}", "") if key else ""
    try:
        return float(v) if v not in ("", None, "fit") else None
    except (TypeError, ValueError):
        return None


def _save_zoom(key, z):
    if key:
        QSettings("Quittly", "Quittly").setValue(f"vorschau/zoom/{key}", "fit" if z is None else z)


class FilePreview(QWidget):
    """Vorschau für fast alle Dateitypen, mit Zoom. show_file(pfad) / show_pdf / show_image / show_html / clear."""

    def __init__(self, key="", parent=None, empty_text="Datei anklicken für die Vorschau", toolbar=True):
        super().__init__(parent)
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
        self.key = key
        self.zoom = _load_zoom(key)
        self.on_double = None
        self._video = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.bar = ZoomBar(self)
        lay.addWidget(self.bar)
        self.bar.setVisible(toolbar)
        self.stack = QStackedWidget()
        self.empty = QLabel(empty_text)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("hint")
        self.empty.setWordWrap(True)
        self.image = _ImageView(self)
        self.pdfdoc = QPdfDocument(self)
        self.pdfview = QPdfView()
        self.pdfview.setDocument(self.pdfdoc)
        self.pdfview.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # sonst blendet Qt den Balken endlos ein und aus
        self.pdfview.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdfview.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        _wheel(self.pdfview, self)
        self.text = _Text(self)
        self.card = QLabel()
        self.card.setObjectName("infoCard")
        self.card.setWordWrap(True)
        self.card.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.card.setMargin(14)
        self.card.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        self.card.setOpenExternalLinks(True)
        self.video_box = QWidget()
        QVBoxLayout(self.video_box).setContentsMargins(0, 0, 0, 0)
        for w in (self.empty, self.image, self.pdfview, self.text, self.card, self.video_box):
            self.stack.addWidget(w)
        lay.addWidget(self.stack, 1)
        _install_shortcuts(self, self)
        self.bar.update_label(self.zoom)
        self._refresh_bar()

    # ------------------------------------------------------------ Zoom
    def zoom_step(self, d):
        cur = self.zoom
        if cur is None:
            w = self.stack.currentWidget()
            if w is self.image and self.image.img is not None and not self.image.img.isNull():
                cur = self.image.lbl.width() / max(self.image.img.width(), 1)
            elif w is self.pdfview:
                cur = _pdf_fit_factor(self.pdfview)
            else:
                cur = 1.0
        self.zoom = _next_zoom(cur, d)
        self._apply()

    def zoom_fit(self):
        self.zoom = None
        self._apply()

    def _apply(self):
        from PySide6.QtPdfWidgets import QPdfView
        w = self.stack.currentWidget()
        if w is self.image:
            self.image.render()
        elif w is self.pdfview:
            if self.zoom is None:
                self.pdfview.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            else:
                self.pdfview.setZoomMode(QPdfView.ZoomMode.Custom)
                self.pdfview.setZoomFactor(self.zoom)
        elif w is self.text:
            f = self.text.font()
            f.setPointSizeF(max(5.0, self.text.base * (self.zoom or 1.0)))
            self.text.document().setDefaultFont(f)
        self.bar.update_label(self.zoom)
        _save_zoom(self.key, self.zoom)

    def _refresh_bar(self):
        w = self.stack.currentWidget()
        self.bar.setEnabled(w in (self.image, self.pdfview, self.text))

    def _show(self, w):
        self._stop_video()
        self.stack.setCurrentWidget(w)
        self._apply()
        self._refresh_bar()

    # ------------------------------------------------------------ Inhalte
    def clear(self, text=None):
        self.release()
        if text is not None:
            self.empty.setText(text)
        self._show(self.empty)

    def release(self):
        """Dateien freigeben (Windows/OneDrive dürfen sie dann umbenennen/verschieben)."""
        self._stop_video()
        self.pdfdoc.close()
        self.image.img = None
        self.image.lbl.clear()

    def show_message(self, text):
        self.release()
        self.empty.setText(text)
        self._show(self.empty)

    def show_pdf(self, path):
        from .imaging import load_pdf_copy
        self.release()
        load_pdf_copy(self.pdfdoc, path, self)
        self._show(self.pdfview)

    def show_image(self, img):
        self.release()
        if isinstance(img, (str, Path)):
            r = QImageReader(str(img))
            r.setAutoTransform(True)
            sz = r.size()
            if sz.isValid() and sz.width() * sz.height() > 60_000_000:      # Riesenbilder verkleinert laden
                r.setScaledSize(sz.scaled(QSize(6000, 6000), Qt.KeepAspectRatio))
            img = r.read()
        if img.isNull():
            return False
        self.image.set_image(img)
        self._show(self.image)
        return True

    def show_html(self, content, card=False):
        self.release()
        if card:
            self.card.setText(content)
            self._show(self.card)
        else:
            self.text.setHtml(content)
            self._show(self.text)

    def show_file(self, path):
        """Liefert eine kurze Beschreibung (für die Bildunterschrift) oder '' bei Fehlern."""
        p = Path(path)
        ext = p.suffix.lower()
        name = p.name
        try:
            size = human(p.stat().st_size)
        except OSError:
            self.show_message("Datei nicht gefunden.")
            return ""
        try:
            if ext == ".pdf":
                self.show_pdf(p)
                return f"{name} · {size}"
            if ext in BILD:
                r = QImageReader(str(p))
                dims = r.size()
                if self.show_image(p):
                    d = f" · {dims.width()} × {dims.height()}" if dims.isValid() else ""
                    return f"{name}{d} · {size}"
                if ext in (".heic", ".heif", ".avif"):
                    self.show_message(f"{name}\n\nHEIC-Bilder kann dieses System nicht anzeigen.\n"
                                      "Doppelklick öffnet die Datei.")
                    return name
            if ext in RAW:
                img = raw_preview(p)
                if not img.isNull():
                    self.show_image(img)
                    return f"{name} · RAW-Vorschau (eingebettetes Bild {img.width()} × {img.height()}) · {size}"
            if ext in (".xlsx", ".xlsm"):
                self.show_html(xlsx_html(p))
                return f"{name} · Excel (vereinfachte Vorschau) · {size}"
            if ext in (".csv", ".tsv"):
                self.show_html(csv_html(p))
                return f"{name} · Tabelle · {size}"
            if ext == ".docx":
                self.show_html(docx_html(p))
                return f"{name} · Word (vereinfachte Vorschau) · {size}"
            if ext == ".odt":
                self.show_html(odt_html(p))
                return f"{name} · Text (vereinfachte Vorschau) · {size}"
            if ext == ".pptx":
                self.show_html(pptx_html(p))
                return f"{name} · PowerPoint (nur Text) · {size}"
            if ext in TEXT:
                self.show_html(text_html(p))
                return f"{name} · {size}"
            if ext in VIDEO | AUDIO:
                if self.show_video(p):
                    return f"{name} · {size}"
        except Exception as e:  # noqa: BLE001
            self.show_message(f"{name}\n\nVorschau nicht möglich ({type(e).__name__}).\nDoppelklick öffnet die Datei.")
            return name
        self.show_message(f"{name}\n{size}\n\nFür diesen Dateityp gibt es keine Vorschau.\n"
                          "Doppelklick öffnet die Datei im Standardprogramm.")
        return name

    # ------------------------------------------------------------ Video
    def show_video(self, path):
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            from PySide6.QtMultimediaWidgets import QVideoWidget
            from PySide6.QtCore import QUrl
        except Exception:  # noqa: BLE001
            return False
        self.release()
        lay = self.video_box.layout()
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        vw = QVideoWidget()
        player = QMediaPlayer(self)
        audio = QAudioOutput(self)
        player.setAudioOutput(audio)
        player.setVideoOutput(vw)
        player.setSource(QUrl.fromLocalFile(str(path)))
        ctl = QHBoxLayout()
        play = push("start", "Abspielen")
        play.clicked.connect(lambda: (player.pause(), play.setText("Abspielen"))
                             if player.playbackState() == QMediaPlayer.PlayingState
                             else (player.play(), play.setText("Pause")))
        ctl.addWidget(play)
        ctl.addStretch()
        lay.addWidget(vw, 1)
        lay.addLayout(ctl)
        self._video = (player, audio)
        self.stack.setCurrentWidget(self.video_box)
        self._refresh_bar()
        return True

    def _stop_video(self):
        if self._video:
            try:
                self._video[0].stop()
                self._video[0].setSource(__import__("PySide6.QtCore", fromlist=["QUrl"]).QUrl())
            except Exception:  # noqa: BLE001
                pass
            self._video = None

    def mouseDoubleClickEvent(self, e):
        if self.on_double:
            self.on_double()
        super().mouseDoubleClickEvent(e)
