"""Pixel-Art: Maskottchen 'Sorty' (eine Pappkiste mit Gesicht), Logo und App-Icon. Reines Pillow, keine Bilddateien noetig."""
from __future__ import annotations

from PIL import Image

W = H = 20
PAL = {"o": (59, 42, 26, 255), "b": (200, 134, 60, 255), "l": (232, 170, 90, 255), "d": (160, 98, 40, 255),
       "t": (245, 214, 122, 255), "w": (255, 255, 255, 255), "k": (30, 22, 16, 255), "p": (240, 130, 130, 255),
       "r": (176, 40, 40, 255), "s": (255, 236, 130, 255), "g": (110, 200, 140, 255), "u": (120, 170, 255, 255)}


def _canvas() -> list[list[str]]:
    return [["." for _ in range(W)] for _ in range(H)]


def _rect(c, x0, y0, x1, y1, ch):
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            c[y][x] = ch


def _box() -> list[list[str]]:
    c = _canvas()
    _rect(c, 2, 7, 17, 18, "o")          # Koerper (Rand)
    _rect(c, 3, 8, 16, 17, "b")
    _rect(c, 15, 8, 16, 17, "d")         # Schatten rechts
    _rect(c, 3, 17, 16, 17, "d")
    _rect(c, 1, 3, 18, 7, "o")           # Deckel (Rand)
    _rect(c, 2, 4, 17, 6, "l")
    _rect(c, 9, 4, 10, 8, "t")           # Klebeband
    _rect(c, 9, 7, 10, 10, "t")
    return c


def _put(c, pts, ch):
    for x, y in pts:
        c[y][x] = ch


def _eyes_open(c, dx=0, dy=0):
    for ex in (5, 12):
        _rect(c, ex, 11, ex + 2, 13, "w")
        _rect(c, ex + 1 + dx, 12 + dy, ex + 1 + dx, 13 + dy, "k")


def face(expr: str) -> list[list[str]]:
    c = _box()
    if expr == "idle":
        _eyes_open(c)
        _put(c, [(7, 15), (12, 15)], "r"); _rect(c, 8, 16, 11, 16, "r")
    elif expr == "scan":
        _eyes_open(c, dx=1)
        _rect(c, 9, 15, 10, 16, "r"); c[15][9] = "k"
        _put(c, [(17, 2), (18, 1), (18, 3)], "s")
    elif expr == "happy":
        for ex in (5, 12):
            _put(c, [(ex, 12), (ex + 1, 11), (ex + 2, 12)], "k")
        _rect(c, 7, 14, 12, 14, "r"); _rect(c, 8, 15, 11, 16, "r"); _rect(c, 9, 15, 10, 15, "w")
        _put(c, [(4, 14), (5, 14), (14, 14), (15, 14)], "p")
        _put(c, [(1, 1), (0, 2), (2, 2), (1, 3)], "s"); _put(c, [(18, 0), (17, 1), (19, 1), (18, 2)], "s")
    elif expr == "blink":                      # Augen zu (Blinzeln), sonst wie "idle"
        for ex in (5, 12):
            _rect(c, ex, 12, ex + 2, 12, "k")
        _put(c, [(7, 15), (12, 15)], "r"); _rect(c, 8, 16, 11, 16, "r")
    elif expr == "scan_l":                     # beim Arbeiten nach links schauen
        _eyes_open(c, dx=-1)
        _rect(c, 9, 15, 10, 16, "r"); c[15][10] = "k"
        _put(c, [(2, 1), (1, 2), (1, 4)], "s")
    elif expr == "sad":
        _eyes_open(c, dy=1)
        _put(c, [(5, 10), (6, 10), (7, 9)], "k"); _put(c, [(12, 9), (13, 10), (14, 10)], "k")
        _rect(c, 8, 15, 11, 15, "r"); _put(c, [(7, 16), (12, 16)], "r")
        _put(c, [(4, 14)], "u")
    elif expr == "sleep":
        for ex in (5, 12):
            _rect(c, ex, 12, ex + 2, 12, "k")
        _rect(c, 9, 15, 10, 15, "r")
        _put(c, [(16, 2), (17, 2), (18, 2), (17, 3), (16, 4), (17, 4), (18, 4)], "u")
    else:
        raise ValueError(expr)
    return c


EXPRESSIONS = ("idle", "scan", "happy", "sad", "sleep", "blink", "scan_l")


def mascot_image(expr: str = "idle", scale: int = 1) -> Image.Image:
    c = face(expr)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = im.load()
    for y in range(H):
        for x in range(W):
            ch = c[y][x]
            if ch != ".":
                px[x, y] = PAL[ch]
    if scale != 1:
        im = im.resize((W * scale, H * scale), Image.NEAREST)
    return im


def app_icon_image(size: int = 256) -> Image.Image:
    """Quadratisches Icon: Maskottchen auf hellem Grund mit Rahmen (scharf, ohne Weichzeichnen)."""
    base = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
    px = base.load()
    bg, edge = (246, 241, 231, 255), PAL["o"]
    for y in range(24):
        for x in range(24):
            if 1 <= x <= 22 and 1 <= y <= 22:
                px[x, y] = edge if x in (1, 22) or y in (1, 22) else bg
    base.alpha_composite(mascot_image("happy"), (2, 3))
    return base.resize((size, size), Image.NEAREST)


def save_icons(out_dir) -> list[str]:
    from pathlib import Path
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    made = []
    big = app_icon_image(512)
    big.save(out / "sortybox.png"); made.append("sortybox.png")
    big.save(out / "sortybox.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]); made.append("sortybox.ico")
    try:
        big.save(out / "sortybox.icns"); made.append("sortybox.icns")
    except Exception:
        pass
    for e in EXPRESSIONS:
        mascot_image(e, 8).save(out / f"sorty_{e}.png"); made.append(f"sorty_{e}.png")
    return made
