"""Kleine Symbole fuer das Stylesheet (Haken, Pfeile), passend zur Farbpalette. Werden bei Bedarf als PNG in den Cache geschrieben."""
from __future__ import annotations

from PIL import Image, ImageDraw

from .. import paths


def _hex(c: str) -> tuple[int, int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), 255


def _draw(kind: str, color: str, size: int = 36) -> Image.Image:
    """Zeichnet mit doppelter Aufloesung und verkleinert nicht: die Symbole sind kantig (Pixel-Look), aber klar."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = _hex(color)
    s = size / 18
    if kind == "check":
        d.line([(4 * s, 9.5 * s), (7.5 * s, 13 * s), (14 * s, 5 * s)], fill=col, width=int(2.6 * s), joint="curve")
    elif kind == "dot":
        d.ellipse([5.5 * s, 5.5 * s, 12.5 * s, 12.5 * s], fill=col)
    elif kind == "up":
        d.polygon([(4 * s, 12 * s), (9 * s, 6 * s), (14 * s, 12 * s)], fill=col)
    elif kind == "down":
        d.polygon([(4 * s, 6 * s), (9 * s, 12 * s), (14 * s, 6 * s)], fill=col)
    return im


def ensure_icons(check_color: str, arrow_color: str) -> dict[str, str]:
    """Gibt Dateipfade (mit Schraegstrichen, fuer url() im Stylesheet) zurueck."""
    out = {}
    try:
        d = paths.cache_dir() / "icons"
        d.mkdir(parents=True, exist_ok=True)
        for kind, color in (("check", check_color), ("dot", check_color), ("up", arrow_color), ("down", arrow_color)):
            f = d / f"{kind}_{color.lstrip('#')}.png"
            if not f.exists():
                _draw(kind, color).save(f)
            out[kind] = f.as_posix()
    except OSError:
        pass
    return out
