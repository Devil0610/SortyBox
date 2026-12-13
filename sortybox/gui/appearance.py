"""Aussehen anwenden: Farbschema, Schriftgroesse, lesefreundliche Schrift, Abstaende."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication

from .settings import UiSettings
from .themes import PALETTES, Palette, build_qss

READABLE_FONTS = ["Atkinson Hyperlegible", "OpenDyslexic", "Lexend", "Verdana", "Segoe UI", "Arial"]
_BASE_PT: float | None = None


def resolve_theme(app: QApplication, s: UiSettings) -> Palette:
    t = s.theme
    if t == "auto":
        try:
            t = "dark" if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
        except Exception:
            t = "light"
    return PALETTES.get(t, PALETTES["light"])


def readable_family() -> str | None:
    have = set(QFontDatabase.families())
    for f in READABLE_FONTS:
        if f in have:
            return f
    return None


def apply_appearance(app: QApplication, s: UiSettings) -> Palette:
    global _BASE_PT
    if _BASE_PT is None:
        _BASE_PT = QFont().pointSizeF() if QFont().pointSizeF() > 0 else 10.0
    pal = resolve_theme(app, s)
    font = QFont(app.font())
    fam = readable_family() if s.readable_font else None
    if fam:
        font.setFamily(fam)
    elif s.readable_font:
        font.setStyleHint(QFont.SansSerif)
    font.setPointSizeF(_BASE_PT * s.font_scale / 100.0)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 0.7 if s.readable_font else 0.0)
    app.setFont(font)
    app.setStyleSheet(build_qss(pal, scale=s.font_scale / 100.0, roomy=s.roomy or s.readable_font, thick_focus=s.thick_focus))
    app.setProperty("sortybox_palette", pal.name)
    return pal


def a11y_icon(color: str, size: int = 32) -> QIcon:
    """Das Symbol fuer Barrierefreiheit: Kreis mit Figur (Arme weit, Beine)."""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    s = size * 2
    pen = QPen(c, s * 0.07)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    m = s * 0.07
    p.drawEllipse(QRectF(m, m, s - 2 * m, s - 2 * m))
    p.setBrush(c)
    p.drawEllipse(QRectF(s * 0.43, s * 0.17, s * 0.14, s * 0.14))      # Kopf
    p.setPen(QPen(c, s * 0.075, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawLine(int(s * 0.25), int(s * 0.38), int(s * 0.75), int(s * 0.38))   # Arme
    p.drawLine(int(s * 0.5), int(s * 0.38), int(s * 0.5), int(s * 0.58))     # Rumpf
    p.drawLine(int(s * 0.5), int(s * 0.58), int(s * 0.36), int(s * 0.8))     # Beine
    p.drawLine(int(s * 0.5), int(s * 0.58), int(s * 0.64), int(s * 0.8))
    p.end()
    return QIcon(pm)


def pil_to_pixmap(im) -> QPixmap:
    im = im.convert("RGBA")
    q = QImage(im.tobytes("raw", "RGBA"), im.width, im.height, QImage.Format_RGBA8888).copy()
    return QPixmap.fromImage(q)
