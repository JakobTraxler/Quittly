"""Farbschema (Akzentfarbe) von Quittly.

Alles, was im Programm orange ist (Knöpfe, Auswahl, Icons, Überschriften-Balken, Standard-Programm-Icon),
wird aus EINER Akzentfarbe abgeleitet. Gespeichert in der config.json (Schlüssel „akzent“).
"""
from PySide6.QtGui import QColor

BASE = "#E74011"            # Original-Orange – im Code/Stylesheet als Platzhalter verwendet

SCHEMES = [
    ("Orange", "#E74011"),
    ("Blau", "#2563EB"),
    ("Grün", "#16A34A"),
    ("Petrol", "#0F766E"),
    ("Violett", "#7C3AED"),
    ("Rot", "#DC2626"),
    ("Pink", "#DB2777"),
    ("Bernstein", "#D97706"),
    ("Graphit", "#374151"),
]

_accent = BASE
_dark = False

# Hell → Dunkel (Oberfläche). Akzent-Töne werden extra berechnet.
DARK_MAP = {
    "#f5f3ff": "#2a2440", "#4c1d95": "#ddd6fe", "#faf9ff": "#232231", "#5b21b6": "#c4b5fd",
    "#bbf7d0": "#1f4d33", "#f0fdf4": "#16281e", "#f8fbff": "#1c2432", "#f8fafc": "#1b1e25", "#93c5fd": "#3b5b8f",
    "#cbd5e1": "#3a404c", "#eff6ff": "#1a2538", "#bfdbfe": "#2c3d5c", "#1e3a8a": "#bfdbfe",
    "#f6f7f9": "#15171c",                     # Fensterhintergrund
    "#ffffff": "#1e2128", "#fff": "#1e2128",  # Flächen (Karten, Felder, Knöpfe)
    "#fafafa": "#23262e", "#fafbfc": "#23262e", "#f9fafb": "#262a32", "#f5f6f8": "#2a2e37",
    "#f3f4f6": "#2a2e37", "#f1f2f4": "#2a2e37", "#eef0f3": "#2c303a",
    "#eceef2": "#323742", "#e8eaee": "#343944", "#e5e7eb": "#363b46", "#dfe2e7": "#3b404c",
    "#d6d9de": "#4a505c", "#d3d7dd": "#4a505c", "#d1d5db": "#4a505c", "#c9cdd4": "#565c69",
    "#c4c9d1": "#565c69", "#c0c4cc": "#6b7280",
    "#aab0b9": "#6b7280", "#a3a8b1": "#6b7280", "#9ca3af": "#8b93a1",
    "#6b7280": "#a0a8b6", "#4b5563": "#c2c8d2", "#374151": "#d1d5db", "#1f2937": "#e5e7eb",
    "#111827": "#f3f4f6",
    "#fffbeb": "#2d2716", "#fde68a": "#5c4b1c", "#92400e": "#fcd34d", "#fcd34d": "#fcd34d",
    "#ecfdf5": "#12312a", "#fef2f2": "#3a1d20", "#fecaca": "#5b2a2d", "#fee2e2": "#3f2124",
    "#fef3c7": "#3a3016", "#d1fae5": "#173a2e", "#dbeafe": "#1b2b47", "#1e40af": "#93c5fd", "#e0e7ff": "#232a4a",
    "#fed7aa": "#45301a", "#a7f3d0": "#1c4a3a", "#cffafe": "#16383f", "#fbcfe8": "#43223a",
    "#e9d5ff": "#33254a", "#fff7ed": "#3a2a19", "#fdba74": "#7c4a1d", "#fff4ef": "#2f231e",
    "#8a8a8a": "#3a3e47",
}


def set_accent(hex_color):
    global _accent
    c = QColor(hex_color or BASE)
    _accent = c.name().upper() if c.isValid() else BASE


def accent():
    return _accent


def set_dark(on):
    global _dark
    _dark = bool(on)


def dark():
    return _dark


def surface():
    return "#1e2128" if _dark else "#ffffff"


def d(color):
    """Farbe für die aktuelle Darstellung: im Darkmode bekannte helle Töne → dunkle Entsprechung,
    unbekannte Pastelltöne werden abgedunkelt."""
    if not _dark or not isinstance(color, str) or not color.startswith("#"):
        return color
    key = color.lower()
    if key in DARK_MAP:
        return DARK_MAP[key]
    c = QColor(color)
    if c.isValid() and c.lightness() > 200:          # Pastell → dunkle Tönung
        return mix(color, 0.22, "#1e2128")
    return color


def mix(color, t, other="#ffffff"):
    """Mischt color mit other (Anteil t von color)."""
    a, b = QColor(color), QColor(other)
    return QColor(round(a.red() * t + b.red() * (1 - t)),
                  round(a.green() * t + b.green() * (1 - t)),
                  round(a.blue() * t + b.blue() * (1 - t))).name()


def darker(color, f=0.88):
    return mix(color, f, "#000000")


def palette():
    a = accent()
    if _dark:
        base = "#1e2128"
        return {
            "#E74011": a,
            "#cf3a0f": mix(a, 0.85, "#ffffff"),
            "#c2410c": mix(a, 0.55, "#ffffff"),
            "#fff1ea": mix(a, 0.20, base),
            "#ffe8dc": mix(a, 0.28, base),
            "#ffe1d3": mix(a, 0.34, base),
            "#fbd5c7": mix(a, 0.45, base),
        }
    return {
        "#E74011": a,                 # Akzent
        "#cf3a0f": darker(a, 0.89),   # Hover primär
        "#c2410c": darker(a, 0.8),    # dunkle Schrift auf hellem Akzent
        "#fff1ea": mix(a, 0.08),      # sehr heller Hintergrund
        "#ffe8dc": mix(a, 0.14),      # Auswahl
        "#ffe1d3": mix(a, 0.18),      # gedrückt
        "#fbd5c7": mix(a, 0.26),      # heller Rahmen
    }


def css(style):
    """Ersetzt die Orange-Töne durch das gewählte Schema – und im Darkmode alle hellen Töne (in einem Durchgang)."""
    import re
    acc = {k.lower(): v for k, v in palette().items()}

    def sub(m):
        h = m.group(0).lower()
        if h in acc:
            return acc[h]
        return DARK_MAP.get(h, m.group(0)) if _dark else m.group(0)
    style = re.sub(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", sub, style)
    if _dark:
        style = re.sub(r"background:\s*white", "background: #1e2128", style)
        style = style.replace("rgba(255,255,255,0.18)", "rgba(255,255,255,0.12)")
    return style


def c(color):
    """Für Farben im Code: Orange → Akzent; im Darkmode helle Töne → dunkel."""
    if not isinstance(color, str):
        return color
    p = palette()
    if color in p or color.lower() in {k.lower() for k in p}:
        return next(v for k, v in p.items() if k.lower() == color.lower())
    return d(color)


def app_pixmap(size=256):
    """Programm-Icon (Q mit €-Strichen) in der Farbe des Farbschemas – in jeder Größe dieselbe Zeichnung."""
    from pathlib import Path
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QLinearGradient, QPainter, QPixmap
    assets = Path(__file__).parent / "assets"
    zeichen = QPixmap(str(assets / "zeichen.png"))
    if zeichen.isNull():
        return QPixmap(str(assets / "icon.png"))
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.setPen(Qt.NoPen)
    a = QColor(accent())
    h, s_, v, _ = a.getHsv()
    # derselbe Verlauf wie beim Original: oben links heller und etwas wärmer, unten rechts die satte Farbe
    hell = QColor.fromHsv((h + 14) % 360 if h >= 0 else 0, int(s_ * 0.88), min(255, int(v * 1.1) + 10))
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, hell)
    g.setColorAt(1, a)
    p.setBrush(g)
    r = size * 0.2266
    p.drawRoundedRect(QRectF(0, 0, size, size), r, r)
    p.drawPixmap(0, 0, zeichen.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.end()
    return pm


def app_icon():
    from PySide6.QtGui import QIcon
    ic = QIcon()
    for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        ic.addPixmap(app_pixmap(s))
    return ic


def wordmark():
    """Schriftzug „Quittly“ – „ly“ in der Akzentfarbe, lesbar auch bei sehr hellen eigenen Farben."""
    a = QColor(accent())
    if not _dark and a.lightness() > 165:
        a = QColor(darker(accent(), 0.62))
    elif _dark and a.lightness() < 110:
        a = QColor(mix(accent(), 0.55))
    return f"<span style='color:{'#f3f4f6' if _dark else '#111827'}'>Quitt</span><span style='color:{a.name()}'>ly</span>"
