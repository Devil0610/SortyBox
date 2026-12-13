"""Zielordner-Schablonen mit Platzhaltern, z. B. {Jahr}\\{Monat}\\{Kamera}."""
from __future__ import annotations

import os
import re

from .models import FileRec
from .safety import safe_component


class TemplateError(ValueError):
    def __init__(self, key: str, **args):
        super().__init__(key)
        self.key = key
        self.args_ = args


PLACEHOLDERS: dict[str, list[str]] = {
    "images": ["Jahr", "Monat", "Datum", "Kamera", "Ort", "Typ", "Name"],
    "music": ["Jahr", "Songjahr", "Interpret", "Album", "Titel", "Nr", "Name"],
    "video": ["Jahr", "Monat", "Datum", "Aufloesung", "Format", "Typ", "Serie", "Staffel", "Name"],
    "forms": ["Typ", "Jahr", "Monat", "Endung", "Name"],
    "installers": ["Programm", "Hersteller", "Version", "Plattform", "Endung", "Name"],
    "files": ["Endung", "Jahr", "Monat", "Name"],
}

DEFAULT_FOLDER = {
    "images": "{Jahr}/{Monat}", "music": "{Jahr}/{Interpret}/{Album}", "video": "{Jahr}/{Typ}",
    "forms": "{Typ}/{Jahr}", "installers": "{Programm}", "files": "{Endung}",
}
DEFAULT_NAME = {
    "images": "{Name}", "music": "{Interpret} - {Titel}", "video": "{Name}",
    "forms": "{Name}", "installers": "{Name}", "files": "{Name}",
}

LABELS = {
    "de": {"unknown": "Unbekannt", "unknown_artist": "Unbekannter Interpret", "unknown_album": "Unbekanntes Album",
           "unknown_year": "Unbekanntes Jahr", "unknown_camera": "Unbekannte Kamera", "unknown_place": "Ohne Ort",
           "va": "Verschiedene Interpreten", "single": "Einzeltitel",
           "img_photo": "Fotos", "img_screenshot": "Screenshots", "img_download": "Downloads", "img_raw": "RAW", "img_other": "Sonstige",
           "vid_series": "Serien", "vid_movie": "Filme", "vid_own": "Eigene Aufnahmen", "vid_other": "Sonstige",
           "frm_fillable": "Formulare (ausfüllbar)", "frm_template": "Vorlagen", "frm_form_name": "Formulare", "frm_document": "Dokumente",
           "no_series": "Ohne Serie"},
    "en": {"unknown": "Unknown", "unknown_artist": "Unknown Artist", "unknown_album": "Unknown Album",
           "unknown_year": "Unknown Year", "unknown_camera": "Unknown Camera", "unknown_place": "No Location",
           "va": "Various Artists", "single": "Singles",
           "img_photo": "Photos", "img_screenshot": "Screenshots", "img_download": "Downloads", "img_raw": "RAW", "img_other": "Other",
           "vid_series": "Series", "vid_movie": "Movies", "vid_own": "Own Recordings", "vid_other": "Other",
           "frm_fillable": "Forms (fillable)", "frm_template": "Templates", "frm_form_name": "Forms", "frm_document": "Documents",
           "no_series": "No Series"},
}

_PH = re.compile(r"\{([^{}]*)\}")


def validate_template(cat: str, tpl: str, kind: str = "folder") -> None:
    """Wirft TemplateError, wenn die Schablone unbrauchbar oder unsicher ist."""
    if kind == "name" and not tpl.strip():
        raise TemplateError("tpl_empty")
    stripped = _PH.sub("", tpl)
    if "{" in stripped or "}" in stripped:
        raise TemplateError("tpl_braces", tpl=tpl)
    for name in _PH.findall(tpl):
        if name not in PLACEHOLDERS[cat]:
            raise TemplateError("tpl_unknown_placeholder", name=name)
    if kind == "name":
        if "/" in tpl or "\\" in tpl:
            raise TemplateError("tpl_name_has_sep")
        if not _PH.search(tpl):
            raise TemplateError("tpl_name_no_placeholder")
        return
    if tpl.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", tpl):
        raise TemplateError("tpl_absolute")
    for part in re.split(r"[\\/]", tpl):
        if part.strip() in (".", "..") or part.strip().strip(".") == "" and part.strip():
            raise TemplateError("tpl_dotdot")


def values_for(rec: FileRec, lang: str = "de") -> dict[str, str]:
    L = LABELS.get(lang, LABELS["de"])
    m = rec.meta
    y = m.get("year")
    mo = m.get("month")
    v: dict[str, str] = {
        "Jahr": str(m["v_year"]) if m.get("v_year") else (str(y) if y else L["unknown_year"]),
        "Monat": f"{int(mo):02d}" if mo else L["unknown"],
        "Datum": m.get("date") or L["unknown"],
        "Endung": rec.ext.lstrip(".").upper() or L["unknown"],
        "Name": rec.stem,
    }
    c = rec.category
    if c == "images":
        v["Kamera"] = m.get("camera") or L["unknown_camera"]
        v["Ort"] = m.get("ort") or L["unknown_place"]
        v["Typ"] = L.get("img_" + str(m.get("image_type") or "other"), L["img_other"])
    elif c == "music":
        v["Interpret"] = m.get("v_artist") or m.get("artist") or L["unknown_artist"]
        v["Album"] = m.get("album") or (L["single"] if m.get("artist") else L["unknown_album"])
        v["Titel"] = m.get("title") or rec.stem
        sy = m.get("song_year")
        v["Songjahr"] = str(sy) if sy else L["unknown_year"]
        v["Nr"] = f"{int(m['track']):02d}" if m.get("track") else ""
    elif c == "video":
        v["Aufloesung"] = m.get("resolution_class") or L["unknown"]
        v["Format"] = rec.ext.lstrip(".").upper()
        v["Typ"] = L.get("vid_" + str(m.get("video_type") or "other"), L["vid_other"])
        v["Serie"] = m.get("series") or L["no_series"]
        v["Staffel"] = f"S{int(m['season']):02d}" if m.get("season") else L["unknown"]
    elif c == "forms":
        v["Typ"] = L.get("frm_" + str(m.get("form_type") or "document"), L["frm_document"])
    elif c == "installers":
        v["Programm"] = m.get("program") or L["unknown"]
        v["Hersteller"] = m.get("vendor") or L["unknown"]
        v["Version"] = m.get("version") or L["unknown"]
        v["Plattform"] = m.get("platform") or L["unknown"]
    return v


def _fill(tpl: str, values: dict[str, str]) -> str:
    return _PH.sub(lambda mo: safe_component(values.get(mo.group(1), ""), fallback="") if values.get(mo.group(1)) else "", tpl)


def render(rec: FileRec, folder_tpl: str, name_tpl: str, lang: str = "de") -> tuple[list[str], str]:
    """Gibt (Ordnerteile, Dateiname inkl. Endung) zurueck. Alle Teile sind sicher (keine Trenner, kein '..')."""
    cat = rec.category
    validate_template(cat, folder_tpl, "folder")
    validate_template(cat, name_tpl, "name")
    vals = values_for(rec, lang)
    parts: list[str] = []
    for seg in re.split(r"[\\/]", folder_tpl):
        if not seg.strip():
            continue
        filled = _fill(seg, vals)
        parts.append(safe_component(filled, fallback=LABELS.get(lang, LABELS["de"])["unknown"]))
    if name_tpl.strip() == "{Name}":
        return parts, rec.name  # Originalname bleibt unveraendert (auch Gross-/Kleinschreibung der Endung)
    name = _fill(name_tpl, vals)
    name = re.sub(r"\s+-\s*$|^\s*-\s+", "", name).strip()  # leere Platzhalter hinterlassen keine losen Trenner
    if not name or set(name) <= {" ", "-", "_", "."}:
        name = rec.stem
    name = safe_component(name, fallback=rec.stem or "Datei")
    return parts, name + os.path.splitext(rec.name)[1]
