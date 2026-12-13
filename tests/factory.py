"""Testdaten: echte Mini-Dateien (Bilder, MP3, Video, PDF, EXE-aehnliche Dateien)."""
from __future__ import annotations

import os
import random
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageFilter

FFMPEG = shutil.which("ffmpeg")


def write(path: Path, data: bytes = b"x", mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


def make_image(path: Path, size=(400, 300), seed=1, blur=0.0, dark=False, exif: dict | None = None, fmt=None) -> Path:
    rnd = random.Random(seed)
    im = Image.new("RGB", size)
    px = im.load()
    for x in range(size[0]):
        for y in range(size[1]):
            v = rnd.randint(0, 255)
            px[x, y] = (v // 8, v // 8, v // 8) if dark else (v, (v * 3) % 256, (v * 7) % 256)
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    path.parent.mkdir(parents=True, exist_ok=True)
    kw = {}
    if exif:
        ex = Image.Exif()
        if "make" in exif:
            ex[271] = exif["make"]
        if "model" in exif:
            ex[272] = exif["model"]
        if "date" in exif:
            ex[0x8769] = {36867: exif["date"]}
        if "gps" in exif:
            lat, lon = exif["gps"]
            def dms(v):
                v = abs(v)
                d = int(v)
                m = int((v - d) * 60)
                s = ((v - d) * 60 - m) * 60
                return (float(d), float(m), float(s))
            ex[0x8825] = {1: "N" if lat >= 0 else "S", 2: dms(lat), 3: "E" if lon >= 0 else "W", 4: dms(lon)}
        kw["exif"] = ex
    im.save(path, format=fmt, **kw)
    return path


def make_smaller_copy(src: Path, dst: Path, factor=0.5) -> Path:
    """Gleiches Bild in anderer Groesse (aehnlich, nicht identisch)."""
    with Image.open(src) as im:
        im.resize((int(im.width * factor), int(im.height * factor)), Image.LANCZOS).save(dst)
    return dst


def make_mp3(path: Path, artist="", title="", album="", year="", seconds=2.0, albumartist="", freq=440, compilation=False) -> Path:
    assert FFMPEG, "ffmpeg fehlt"
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}", "-b:a", "64k"]
    for k, v in (("artist", artist), ("title", title), ("album", album), ("date", year), ("album_artist", albumartist)):
        if v:
            cmd += ["-metadata", f"{k}={v}"]
    if compilation:
        cmd += ["-metadata", "compilation=1"]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)
    return path


def make_video(path: Path, seconds=2, size="320x240", creation_time: str | None = None) -> Path:
    assert FFMPEG
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size={size}:rate=10", "-pix_fmt", "yuv420p"]
    if creation_time:
        cmd += ["-metadata", f"creation_time={creation_time}"]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)
    return path


def make_pdf(path: Path, fillable=False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, DictionaryObject, ArrayObject, TextStringObject, NumberObject
    w = PdfWriter()
    page = w.add_blank_page(200, 200)
    if fillable:
        field = DictionaryObject({
            NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject("name"),
            NameObject("/Subtype"): NameObject("/Widget"), NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Rect"): ArrayObject([NumberObject(10), NumberObject(10), NumberObject(100), NumberObject(30)]),
        })
        ref = w._add_object(field)
        page[NameObject("/Annots")] = ArrayObject([ref])
        w._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([ref])})
    with open(path, "wb") as f:
        w.write(f)
    return path


def tree_snapshot(root: Path) -> dict[str, tuple[int, str]]:
    """{relativer Pfad: (Groesse, sha256)} aller Dateien - zum Vergleichen vorher/nachher."""
    import hashlib
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file() and not p.is_symlink() and p.name != ".sortybox-trash":
            out[str(p.relative_to(root))] = (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())
    return out


def all_hashes(*roots: Path) -> dict[str, int]:
    """Multimenge aller Datei-Inhalte (Hash -> Anzahl) ueber mehrere Ordner: Daten duerfen nie verloren gehen."""
    import hashlib
    from collections import Counter
    c: Counter = Counter()
    for r in roots:
        for p in Path(r).rglob("*"):
            if p.is_file() and not p.is_symlink() and not p.name.startswith(".sortybox-trash"):
                c[hashlib.sha256(p.read_bytes()).hexdigest()] += 1
    return dict(c)
