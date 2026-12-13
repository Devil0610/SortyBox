"""Sprachumschaltung (Deutsch/Englisch). Texte liegen in sortybox/locales/<sprache>.json - die Community kann weitere ergaenzen."""
from __future__ import annotations

import json
from pathlib import Path

from . import paths

_STRINGS: dict[str, dict[str, str]] = {}
_lang = "de"
FALLBACK = "en"


def available() -> list[str]:
    d = paths.package_dir() / "locales"
    return sorted(p.stem for p in d.glob("*.json"))


def _load(lang: str) -> dict[str, str]:
    if lang not in _STRINGS:
        f = paths.package_dir() / "locales" / f"{lang}.json"
        try:
            _STRINGS[lang] = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            _STRINGS[lang] = {}
    return _STRINGS[lang]


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in available() else "de"


def language() -> str:
    return _lang


def tr(key: str, **kw) -> str:
    s = _load(_lang).get(key)
    if s is None:
        s = _load(FALLBACK).get(key)
    if s is None:
        return key
    try:
        return s.format(**kw) if kw else s
    except (KeyError, IndexError, ValueError):
        return s


def tr_msg(item: dict, prefix: str = "") -> str:
    """Uebersetzt eine Kern-Meldung {'key':..., 'args':{...}} (Fehler, Hinweise, Gruende)."""
    args = dict(item.get("args") or {})
    return tr(prefix + item["key"], **args)
