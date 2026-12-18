"""Bilder (Logo, Programm-Icon) robust einlesen: Format vereinheitlichen, leere Ränder abschneiden."""
from pathlib import Path

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage


class ImageError(Exception):
    pass


def _content_rect(img):
    """Bereich mit sichtbarem Inhalt (transparente bzw. fast weiße Ränder werden ignoriert)."""
    w, h = img.width(), img.height()
    scale = min(1.0, 500.0 / max(w, h))
    small = img.scaled(max(1, int(w * scale)), max(1, int(h * scale)), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    sw, sh = small.width(), small.height()
    has_alpha = small.hasAlphaChannel()
    corner = QColor(small.pixel(0, 0))
    xs, ys = [], []
    for y in range(sh):
        for x in range(sw):
            c = QColor.fromRgba(small.pixel(x, y))
            if has_alpha and c.alpha() < 16:
                continue
            if not has_alpha or c.alpha() > 240:
                # deckender Hintergrund (weiß o. Ä. wie die Ecke) zählt nicht als Inhalt
                if abs(c.red() - corner.red()) + abs(c.green() - corner.green()) + abs(c.blue() - corner.blue()) < 30 \
                        and (not has_alpha or QColor.fromRgba(small.pixel(0, 0)).alpha() > 240):
                    continue
            xs.append(x)
            ys.append(y)
    if not xs:
        return QRect(0, 0, w, h)
    pad = 2
    x0, x1 = max(min(xs) - pad, 0), min(max(xs) + pad, sw - 1)
    y0, y1 = max(min(ys) - pad, 0), min(max(ys) + pad, sh - 1)
    return QRect(int(x0 / scale), int(y0 / scale), int((x1 - x0 + 1) / scale), int((y1 - y0 + 1) / scale)).intersected(
        QRect(0, 0, w, h))


def import_image(src, target_without_suffix, square=False, max_px=1600):
    """Liest src ein, schneidet Ränder ab, speichert als PNG. Gibt den neuen Pfad zurück."""
    img = QImage(str(src))
    if img.isNull():
        raise ImageError(f"„{Path(src).name}“ konnte nicht als Bild gelesen werden. Bitte als PNG oder JPG speichern.")
    img = img.convertToFormat(QImage.Format_ARGB32)
    img = img.copy(_content_rect(img))
    if square:
        side = max(img.width(), img.height())
        sq = QImage(side, side, QImage.Format_ARGB32)
        sq.fill(Qt.transparent)
        from PySide6.QtGui import QPainter
        p = QPainter(sq)
        p.drawImage((side - img.width()) // 2, (side - img.height()) // 2, img)
        p.end()
        img = sq
    if max(img.width(), img.height()) > max_px:
        img = img.scaled(max_px, max_px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    target = Path(str(target_without_suffix) + ".png")
    if not img.save(str(target), "PNG"):
        raise ImageError(f"Bild konnte nicht gespeichert werden: {target}")
    return target


def load_pdf_copy(pdfdoc, path, owner):
    """PDF für die Vorschau aus einer Kopie im Arbeitsspeicher laden.
    So hält Quittly die Datei nicht offen und Windows/OneDrive können sie umbenennen oder verschieben."""
    from pathlib import Path
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    pdfdoc.close()
    old = getattr(owner, "_pdf_buffer", None)
    buf = QBuffer(owner)
    buf.setData(QByteArray(Path(path).read_bytes()))
    buf.open(QIODevice.ReadOnly)
    owner._pdf_buffer = buf
    pdfdoc.load(buf)
    if old is not None:
        old.close()
        old.deleteLater()


def mac_dock_image(src, size=1024):
    """Icon nach Apple-Vorgabe: 1024er-Fläche, Inhalt ca. 824 px mittig, abgerundete Ecken, leichter Schatten.
    Sonst wirkt das Icon im Mac-Dock größer als die anderen Programme."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter, QPainterPath
    img = QImage(src) if not isinstance(src, QImage) else src
    out = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    inner = size * 824 / 1024
    off = (size - inner) / 2
    rect = QRectF(off, off - size * 0.01, inner, inner)
    radius = inner * 0.225
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    body = QPainterPath()
    body.addRoundedRect(rect, radius, radius)
    for i in range(8, 0, -1):           # weicher Schatten nur außen (unter dem Icon)
        sh = QPainterPath()
        g = i * size / 1024 * 2.5
        sh.addRoundedRect(rect.adjusted(-g / 2, -g / 2 + size * 0.014, g / 2, g / 2 + size * 0.014),
                          radius + g / 2, radius + g / 2)
        p.fillPath(sh.subtracted(body), QColor(0, 0, 0, 6))
    if not img.isNull():                # durchsichtigen Rand des Original-Icons abschneiden
        img = img.convertToFormat(QImage.Format_ARGB32)
        w, h = img.width(), img.height()
        xs = [x for x in range(0, w, 2) if any(img.pixelColor(x, y).alpha() > 20 for y in range(0, h, 4))]
        ys = [y for y in range(0, h, 2) if any(img.pixelColor(x, y).alpha() > 20 for x in range(0, w, 4))]
        if xs and ys:
            img = img.copy(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.setClipPath(path)
    if not img.isNull():
        p.drawImage(rect, img.scaled(int(inner), int(inner), Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.end()
    return out
