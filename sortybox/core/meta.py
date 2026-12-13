"""Metadaten lesen (nie ausfuehren, nie veraendern). Unbekanntes bleibt None - und None gilt nie als Muell."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from typing import Any

from .categories import PIL_CHECKABLE, PLATFORM_OF, RAW_EXT
from .models import FileRec
from .safety import lp

YEAR_OK = re.compile(r"(19[4-9]\d|20[0-3]\d)")
VA_TAGS = {"various artists", "various", "va", "verschiedene interpreten", "v.a.", "sampler"}
JUNK_ARTIST = {"", "<unbekannt>", "<unknown>", "track", "titel", "spur", "unknown", "unknown artist", "unbekannt",
               "unbekannter interpret", "artist", "n/a", "-"}
SCREENSHOT_RE = re.compile(r"screen\s?shot|bildschirmfoto|screenshot|screen[\s_-]?capture|snip", re.I)
CAMERA_NAME_RE = re.compile(r"^(img|dsc|dscn|dscf|pxl|mvimg|vid|mov|p\d{7}|gopr|gh\d|dji|wp_|\d{8}[_-]\d{6})", re.I)
FORM_WORDS = re.compile(r"formular|antrag|vordruck|anmeldung|anmeldeformular|\bform\b|application|vorlage|template|einwilligung|erkl[aä]rung",
                        re.I)
SERIES_RE = re.compile(r"[sS](\d{1,2})[\s._-]*[eE](\d{1,3})|(?<!\d)(\d{1,2})x(\d{2})(?!\d)")
FILM_YEAR_RE = re.compile(r"[\(\[\. _-](19[2-9]\d|20[0-3]\d)[\)\]\. _-]")
VERSION_RE = re.compile(r"(?<![A-Za-z0-9.])v?(\d+(?:[._]\d+){1,3})(?![A-Za-z0-9])", re.I)
SETUP_WORDS = re.compile(r"[\s._-]*(setup|installer|install|portable|x64|x86|win64|win32|amd64|arm64|64bit|32bit|"
                         r"universal|offline|online|full|stable|release)\b", re.I)


def _year(v: Any) -> int | None:
    if v is None:
        return None
    m = YEAR_OK.search(str(v))
    return int(m.group(1)) if m else None


def _date_from_mtime(rec: FileRec) -> None:
    d = datetime.fromtimestamp(rec.mtime)
    rec.meta.setdefault("year", d.year)
    rec.meta.setdefault("month", d.month)
    rec.meta.setdefault("date", d.strftime("%Y-%m-%d"))
    rec.meta.setdefault("date_source", "mtime")


def _set_date(rec: FileRec, dt: datetime, source: str) -> None:
    rec.meta["year"], rec.meta["month"] = dt.year, dt.month
    rec.meta["date"] = dt.strftime("%Y-%m-%d")
    rec.meta["time"] = dt.strftime("%H:%M:%S")      # EXIF: Ortszeit der Kamera ohne Zeitzone; Video-Tag: UTC
    rec.meta["date_source"] = source


def enrich(rec: FileRec, need: set[str] | None = None, aliases: dict[str, str] | None = None) -> FileRec:
    """Liest Metadaten in rec.meta. Fehler fuehren nie zum Abbruch."""
    need = need or set()
    rec.meta.setdefault("age_days", max(0, int((datetime.now().timestamp() - rec.mtime) // 86400)))
    rec.meta["size_kb"] = rec.size / 1024
    if rec.size == 0:
        rec.broken, rec.broken_reason = True, "empty"
    try:
        fn = {"images": _images, "music": _music, "video": _video, "forms": _forms,
              "installers": _installers}.get(rec.category)
        if fn:
            fn(rec, need, aliases or {})
    except Exception as e:  # Metadaten sind nie wichtiger als die Datei
        rec.meta["meta_error"] = f"{type(e).__name__}: {e}"
    if rec.category != "music":  # bei Musik waere das Datei-Datum ein falsches Songjahr
        _date_from_mtime(rec)
    return rec


# ------------------------------------------------------------------ Bilder
def _ratio(v: Any) -> float:
    try:
        return float(v)
    except Exception:
        n, d = v
        return float(n) / float(d)


def _gps(exif) -> tuple[float, float] | None:
    try:
        g = exif.get_ifd(0x8825)
        if not g or 2 not in g or 4 not in g:
            return None
        def conv(t, ref):
            deg = _ratio(t[0]) + _ratio(t[1]) / 60 + _ratio(t[2]) / 3600
            return -deg if ref in ("S", "W") else deg
        lat, lon = conv(g[2], g.get(1, "N")), conv(g[4], g.get(3, "E"))
        if abs(lat) > 90 or abs(lon) > 180 or (lat == 0 and lon == 0):
            return None
        return lat, lon
    except Exception:
        return None


def place_label(lat: float, lon: float) -> str:
    return f"{abs(lat):.1f}{'N' if lat >= 0 else 'S'}_{abs(lon):.1f}{'E' if lon >= 0 else 'W'}"


def _images(rec: FileRec, need: set[str], aliases) -> None:
    from PIL import Image, ImageFilter, ImageStat, UnidentifiedImageError
    m = rec.meta
    name = rec.name
    m["has_exif"] = False
    if rec.ext in RAW_EXT:
        m["image_type"] = "raw"
    if rec.ext == ".svg" or rec.size == 0:
        m.setdefault("image_type", "other")
        return
    checkable = rec.ext in PIL_CHECKABLE
    try:
        with Image.open(lp(rec.path)) as im:
            m["width"], m["height"] = im.size
            m["megapixels"] = im.size[0] * im.size[1] / 1e6
            exif = im.getexif()
            if exif:
                m["has_exif"] = True
                sub = exif.get_ifd(0x8769)
                raw_dt = sub.get(36867) or sub.get(36868) or exif.get(306)
                if raw_dt:
                    try:
                        dt = datetime.strptime(str(raw_dt).strip()[:19], "%Y:%m:%d %H:%M:%S")
                        if 1990 <= dt.year <= 2100:
                            _set_date(rec, dt, "exif")
                    except ValueError:
                        pass
                make, model = str(exif.get(271) or "").strip("\x00 "), str(exif.get(272) or "").strip("\x00 ")
                if model and make and model.lower().startswith(make.lower()):
                    cam = model
                else:
                    cam = f"{make} {model}".strip()
                if cam:
                    m["camera"] = cam
                gps = _gps(exif)
                if gps:
                    m["ort"] = place_label(*gps)
                    m["gps_lat"], m["gps_lon"] = round(gps[0], 6), round(gps[1], 6)
        if checkable:
            with Image.open(lp(rec.path)) as im:
                im.verify()
            if "deep" in need:
                with Image.open(lp(rec.path)) as im:
                    im.load()
        if need & {"quality", "dhash"}:
            with Image.open(lp(rec.path)) as im:
                if im.format == "JPEG":
                    im.draft("L", (1024, 1024))
                g = im.convert("L")
            if "quality" in need:
                t = g.copy()
                t.thumbnail((512, 512))
                lap = t.filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), scale=1, offset=128))
                m["blur_score"] = float(ImageStat.Stat(lap).var[0])
                m["brightness"] = float(ImageStat.Stat(t).mean[0])
            if "dhash" in need:
                s = g.resize((9, 8), Image.LANCZOS)
                px = list(s.get_flattened_data() if hasattr(s, "get_flattened_data") else s.getdata())
                bits = 0
                for r in range(8):
                    for c in range(8):
                        bits = (bits << 1) | (1 if px[r * 9 + c] > px[r * 9 + c + 1] else 0)
                m["dhash"] = bits
    except UnidentifiedImageError as e:
        if checkable:
            rec.broken, rec.broken_reason = True, "unreadable"
        m["meta_error"] = f"{type(e).__name__}"
    except (SyntaxError, OSError, ValueError) as e:
        if checkable:
            rec.broken, rec.broken_reason = True, "corrupt"
        m["meta_error"] = f"{type(e).__name__}: {e}"
    # Typ
    if "image_type" not in m:
        if SCREENSHOT_RE.search(name):
            m["image_type"] = "screenshot"
        elif m.get("camera") or ("exif" == m.get("date_source")):
            m["image_type"] = "photo"
        elif rec.ext in (".png", ".bmp") and not m.get("has_exif"):
            m["image_type"] = "screenshot" if CAMERA_NAME_RE.match(name) is None and _screen_size(m) else "download"
        else:
            m["image_type"] = "download"


_SCREEN_SIZES = {(1920, 1080), (2560, 1440), (3840, 2160), (1366, 768), (1280, 720), (1536, 864), (1440, 900), (2880, 1800),
                 (2560, 1600), (1680, 1050), (1600, 900), (3440, 1440), (2048, 1152), (1280, 800), (1024, 768)}


def _screen_size(m: dict) -> bool:
    w, h = m.get("width"), m.get("height")
    return (w, h) in _SCREEN_SIZES or (h, w) in _SCREEN_SIZES


# ------------------------------------------------------------------ Musik
def _first(tags, *names) -> str | None:
    if not tags:
        return None
    for n in names:
        try:
            v = tags.get(n)
        except Exception:
            v = None
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            v = v[0] if v else None
        if v is not None:
            s = str(getattr(v, "text", v) if not isinstance(v, str) else v)
            s = s.strip("\x00 \t\r\n")
            if s:
                return s
    return None


def norm_alias(s: str) -> str:
    return re.sub(r"\s+", " ", s.casefold()).strip()


def primary_artist(a: str) -> str:
    return re.split(r"\s*(?:;|/ |\bfeat\.?\s|\bft\.?\s|\bfeaturing\b|\x00)\s*", a, maxsplit=1, flags=re.I)[0].strip() or a


def _music(rec: FileRec, need: set[str], aliases: dict[str, str]) -> None:
    import mutagen
    m = rec.meta
    f = None
    try:
        f = mutagen.File(lp(rec.path), easy=True)
    except mutagen.MutagenError as e:
        if rec.ext in (".mp3", ".flac", ".ogg", ".opus", ".wav", ".m4a"):
            rec.broken, rec.broken_reason = True, "unreadable"
        m["meta_error"] = type(e).__name__
    except Exception as e:
        m["meta_error"] = f"{type(e).__name__}: {e}"
    if f is None and not rec.broken and rec.ext in (".mp3", ".flac", ".ogg", ".opus", ".wav", ".m4a") and rec.size > 0:
        rec.broken, rec.broken_reason = True, "unreadable"
    tags = getattr(f, "tags", None) if f is not None else None
    info = getattr(f, "info", None) if f is not None else None
    if info is not None:
        m["duration"] = float(getattr(info, "length", 0) or 0) or None
        br = getattr(info, "bitrate", None)
        m["bitrate"] = int(br) // 1000 if br else None
        m["lossless"] = rec.ext in (".flac", ".wav") or getattr(info, "codec", "") == "alac"
    artist = _first(tags, "artist", "Author", "author")
    albumartist = _first(tags, "albumartist", "WM/AlbumArtist")
    album = _first(tags, "album", "WM/AlbumTitle")
    title = _first(tags, "title", "Title")
    year = _year(_first(tags, "originaldate", "date", "WM/Year", "year"))
    track = _first(tags, "tracknumber", "WM/TrackNumber")
    comp = _first(tags, "compilation")
    stem = rec.stem
    # Dateiname als Rueckfall: "01 - Interpret - Titel" oder "Interpret - Titel"
    nm = re.match(r"^(?:\d{1,3}[\s._-]+)?(.+?)\s+-\s+(.+)$", stem)
    if (not artist or artist.casefold() in JUNK_ARTIST) and nm:
        artist = nm.group(1).strip()
        title = title or nm.group(2).strip()
        m["artist_from"] = "filename"
    title = title or (nm.group(2).strip() if nm else stem)
    artist_ok = bool(artist) and artist.casefold() not in JUNK_ARTIST
    is_va = (albumartist or "").casefold() in VA_TAGS or comp == "1" or (artist or "").casefold() in VA_TAGS
    if artist_ok and not is_va:
        pa = primary_artist(artist)
        pa = aliases.get(norm_alias(pa), pa)
    else:
        pa = None
    if track:
        mt = re.match(r"\d+", track)
        m["track"] = int(mt.group(0)) if mt else None
    m.update({"artist": pa, "artist_full": artist if artist_ok else None, "albumartist": albumartist,
              "album": album, "title": title, "song_year": year, "is_va": is_va,
              "tags_missing": not (artist_ok and album)})
    if year:
        m["year"], m["date_source"] = year, "tag"
        m["month"], m["date"] = 1, f"{year}-01-01"


# ------------------------------------------------------------------ Video
_FFPROBE = None


def ffprobe_path() -> str | None:
    global _FFPROBE
    if _FFPROBE is None:
        _FFPROBE = os.environ.get("SORTYBOX_FFPROBE") or shutil.which("ffprobe") or ""
    return _FFPROBE or None


def _video(rec: FileRec, need: set[str], aliases) -> None:
    m = rec.meta
    name = rec.stem
    fp = ffprobe_path()
    if fp:
        try:
            out = subprocess.run([fp, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "--", lp(rec.path)],
                                 capture_output=True, timeout=30, check=False)
            if out.returncode == 0 and out.stdout:
                j = json.loads(out.stdout.decode("utf-8", "replace"))
                fmt = j.get("format", {})
                try:
                    m["duration"] = float(fmt.get("duration")) if fmt.get("duration") else None
                except ValueError:
                    pass
                for s in j.get("streams", []):
                    if s.get("codec_type") == "video":
                        m["width"], m["height"] = int(s.get("width") or 0) or None, int(s.get("height") or 0) or None
                        m["codec"] = s.get("codec_name")
                        break
                ct = (fmt.get("tags") or {}).get("creation_time")
                if ct:
                    try:
                        dt = datetime.fromisoformat(ct.replace("Z", "+00:00")).replace(tzinfo=None)
                        if 1990 <= dt.year <= 2100:
                            _set_date(rec, dt, "tag")
                    except ValueError:
                        pass
            elif rec.size > 0:
                m["meta_error"] = "ffprobe"
        except (subprocess.SubprocessError, OSError, ValueError) as e:
            m["meta_error"] = f"{type(e).__name__}"
    h = m.get("height")
    w = m.get("width")
    if h and w:
        top = max(h, w * 9 // 16) if w else h
        m["resolution_class"] = "4K" if top >= 2000 or w >= 3800 else ("1440p" if top >= 1400 else ("Full HD" if top >= 1000 else ("HD" if top >= 700 else "SD")))
    m["format"] = rec.ext.lstrip(".")
    sm = SERIES_RE.search(name)
    if sm:
        season = sm.group(1) or sm.group(3)
        m["video_type"], m["season"] = "series", int(season)
        title = SERIES_RE.split(name)[0]
        m["series"] = re.sub(r"[\s._-]+", " ", title).strip() or None
    elif CAMERA_NAME_RE.match(rec.name):
        m["video_type"] = "own"
    elif FILM_YEAR_RE.search(" " + name + " "):
        m["video_type"] = "movie"
    else:
        m["video_type"] = "other"


# ------------------------------------------------------------------ Formulare/Dokumente
def _forms(rec: FileRec, need: set[str], aliases) -> None:
    m = rec.meta
    ftype = "document"
    if rec.ext in (".dot", ".dotx", ".xlt", ".xltx", ".ott"):
        ftype = "template"
    elif rec.ext == ".pdf" and rec.size < 80 * 1024 * 1024:
        try:
            from pypdf import PdfReader
            with open(lp(rec.path), "rb") as fh:
                r = PdfReader(fh)
                if r.is_encrypted:
                    m["encrypted"] = True
                else:
                    fields = r.get_fields()
                    if fields:
                        ftype = "fillable"
                    m["pages"] = len(r.pages)
        except Exception as e:
            m["meta_error"] = type(e).__name__
    if ftype == "document" and FORM_WORDS.search(rec.stem):
        ftype = "form_name"
    m["form_type"] = ftype
    m["is_form"] = ftype != "document"


# ------------------------------------------------------------------ Installer
def _installers(rec: FileRec, need: set[str], aliases) -> None:
    m = rec.meta
    m["platform"] = PLATFORM_OF.get(rec.ext, "Unbekannt")
    program = vendor = version = None
    if rec.ext in (".exe", ".msi") and rec.size > 0:
        try:
            import pefile
            pe = pefile.PE(lp(rec.path), fast_load=True)
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
            for fi in getattr(pe, "FileInfo", []) or []:
                for e in fi:
                    if getattr(e, "Key", b"") == b"StringFileInfo":
                        for st in e.StringTable:
                            d = {k.decode("utf-8", "replace"): v.decode("utf-8", "replace") for k, v in st.entries.items()}
                            program = program or d.get("ProductName") or d.get("FileDescription")
                            vendor = vendor or d.get("CompanyName")
                            version = version or d.get("ProductVersion") or d.get("FileVersion")
            pe.close()
        except Exception:
            pass  # keine Version -> Dateiname
    stem = rec.stem
    if not version:
        vm = VERSION_RE.search(stem)
        if vm:
            version = vm.group(1).replace("_", ".")
    if not program:
        p = VERSION_RE.sub(" ", stem)
        p = SETUP_WORDS.sub(" ", p)
        p = re.sub(r"[\s._-]+", " ", p).strip()
        program = p or None
    m["program"] = (program or "").strip() or None
    m["vendor"] = (vendor or "").strip() or None
    m["version"] = (version or "").strip() or None
