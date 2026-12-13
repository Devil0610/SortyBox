"""Erzeugt die Bilder fuer den Windows-Installer (Sorty auf Landesblau/Weiss/Rot). Aufruf: python tools/make_installer_art.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image, ImageDraw  # noqa: E402

from sortybox.gui import pixelart  # noqa: E402

BLUE, RED, WHITE, LIGHT = (11, 61, 145), (163, 20, 31), (255, 255, 255), (238, 242, 248)
OUT = ROOT / "packaging" / "art"


def sorty(expr: str, px: int) -> Image.Image:
    return pixelart.mascot_image(expr, 1).resize((px, px), Image.NEAREST)


def large(scale: int) -> Image.Image:
    w, h = 164 * scale, 314 * scale
    im = Image.new("RGB", (w, h), BLUE)
    d = ImageDraw.Draw(im)
    d.rectangle([0, int(h * 0.74), w, int(h * 0.77)], fill=WHITE)
    d.rectangle([0, int(h * 0.77), w, h], fill=RED)
    s = sorty("happy", 120 * scale)
    # weisse Karte hinter Sorty, damit er sich klar abhebt
    cx, cy = w // 2, int(h * 0.36)
    r = 70 * scale
    d.rounded_rectangle([cx - r, cy - r, cx + r, cy + r], radius=14 * scale, fill=LIGHT)
    im.paste(s, (cx - s.width // 2, cy - s.height // 2), s)
    return im


def small(scale: int) -> Image.Image:
    sz = 55 * scale
    im = Image.new("RGB", (sz, sz), BLUE)
    s = sorty("happy", int(sz * 0.86))
    im.paste(s, ((sz - s.width) // 2, (sz - s.height) // 2), s)
    return im


def tip(expr: str, px: int) -> Image.Image:
    im = Image.new("RGB", (px, px), WHITE)
    s = sorty(expr, px)
    im.paste(s, (0, 0), s)
    return im


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    large(1).save(OUT / "wizard_164.bmp"); large(2).save(OUT / "wizard_328.bmp")
    small(1).save(OUT / "small_55.bmp"); small(2).save(OUT / "small_110.bmp")
    tip("happy", 120).save(OUT / "sorty_welcome.bmp")
    print("ok", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
