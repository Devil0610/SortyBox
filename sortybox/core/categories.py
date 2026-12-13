"""Zuordnung Dateiendung -> Kategorie."""
from __future__ import annotations

import os

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic", ".heif", ".svg"}
RAW_EXT = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf", ".srw", ".pef"}
MUSIC_EXT = {".mp3", ".flac", ".m4a", ".ogg", ".wma", ".wav", ".aac", ".opus"}
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpg", ".mpeg", ".ts", ".3gp"}
FORM_EXT = {".pdf", ".doc", ".docx", ".dot", ".dotx", ".xls", ".xlsx", ".xlt", ".xltx", ".ppt", ".pptx",
            ".odt", ".ods", ".odp", ".ott", ".rtf", ".txt", ".csv"}
INSTALLER_EXT = {".exe", ".msi", ".dmg", ".pkg", ".deb", ".rpm", ".appimage"}

# Die Pillow-Formate, bei denen "kaputt" sicher erkannt werden kann
PIL_CHECKABLE = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp"}

PLATFORM_OF = {".exe": "Windows", ".msi": "Windows", ".dmg": "macOS", ".pkg": "macOS",
               ".deb": "Linux", ".rpm": "Linux", ".appimage": "Linux"}

_BY_EXT: dict[str, str] = {}
for _e in IMAGE_EXT | RAW_EXT:
    _BY_EXT[_e] = "images"
for _e in MUSIC_EXT:
    _BY_EXT[_e] = "music"
for _e in VIDEO_EXT:
    _BY_EXT[_e] = "video"
for _e in FORM_EXT:
    _BY_EXT[_e] = "forms"
for _e in INSTALLER_EXT:
    _BY_EXT[_e] = "installers"


def ext_of(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def category_of(ext: str, files_exts: set[str] | None = None) -> str | None:
    """Kategorie einer Endung. Die Kategorie 'files' gilt nur fuer vom Nutzer gewaehlte Endungen,
    die nicht schon zu einer anderen Kategorie gehoeren."""
    ext = ext.lower()
    c = _BY_EXT.get(ext)
    if c:
        return c
    if files_exts and ext in files_exts:
        return "files"
    return None


def normalize_ext_list(text: str | list[str]) -> list[str]:
    """'zip, .7z rar' -> ['.zip', '.7z', '.rar']"""
    if isinstance(text, str):
        parts = [p for p in text.replace(";", ",").replace(" ", ",").split(",")]
    else:
        parts = list(text)
    out: list[str] = []
    for p in parts:
        p = p.strip().lower()
        if not p or p in (".", "*", "*.*"):
            continue
        p = p.lstrip("*")
        if not p.startswith("."):
            p = "." + p
        if all(ch.isalnum() or ch in "._-+" for ch in p[1:]) and len(p) > 1 and p not in out:
            out.append(p)
    return out
