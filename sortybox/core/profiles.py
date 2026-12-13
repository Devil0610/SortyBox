"""Profile: teilbare Regel- und Schablonen-Pakete (JSON). Enthalten NIE Pfade, nur Einstellungen."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .. import paths
from . import rules as R
from . import templates as T
from .categories import normalize_ext_list
from .config import CategoryConfig, default_category
from .models import CATEGORIES

MAX_BYTES = 1_000_000
ALLOWED = {"folder_template", "name_template", "junk", "rules", "dup_exact", "dup_similar", "files_exts", "use_musicbrainz"}


class ProfileError(ValueError):
    def __init__(self, key: str, **args: Any):
        super().__init__(key)
        self.key = key
        self.args_ = args


def validate_profile(doc: Any) -> dict:
    if not isinstance(doc, dict) or doc.get("sortybox_profile") != 1:
        raise ProfileError("prof_bad_format")
    cat = doc.get("category")
    if cat not in CATEGORIES:
        raise ProfileError("prof_bad_category", category=str(cat))
    st = doc.get("settings")
    if not isinstance(st, dict):
        raise ProfileError("prof_bad_format")
    unknown = set(st) - ALLOWED
    if unknown:
        raise ProfileError("prof_unknown_setting", name=", ".join(sorted(unknown)))
    try:
        if "folder_template" in st:
            T.validate_template(cat, str(st["folder_template"]), "folder")
        if "name_template" in st:
            T.validate_template(cat, str(st["name_template"]), "name")
        for r in st.get("rules", []):
            R.validate_rule(r)
    except (T.TemplateError, R.RuleError) as e:
        raise ProfileError(e.key, **e.args_)
    if st.get("dup_similar", "off") not in ("off", "strict", "normal", "loose"):
        raise ProfileError("cfg_bad_similar", cat=cat)
    if "junk" in st and not isinstance(st["junk"], dict):
        raise ProfileError("prof_bad_format")
    return doc


def load_profile_file(path: str | Path) -> dict:
    p = Path(path)
    if p.stat().st_size > MAX_BYTES:
        raise ProfileError("prof_too_big")
    try:
        doc = json.loads(p.read_text("utf-8-sig"))
    except (ValueError, OSError):
        raise ProfileError("prof_bad_format")
    return validate_profile(doc)


def bundled(category: str | None = None) -> list[dict]:
    out = []
    d = paths.profiles_dir()
    for f in sorted(d.glob("*.json")) if d.exists() else []:
        try:
            doc = load_profile_file(f)
        except (ProfileError, OSError):
            continue
        if category is None or doc["category"] == category:
            out.append(doc)
    return out


def apply_profile(cc: CategoryConfig, doc: dict) -> None:
    """Uebernimmt die Einstellungen; Pfade und 'aktiviert' bleiben unberuehrt."""
    validate_profile(doc)
    st = doc["settings"]
    base = default_category(doc["category"])
    for k in ALLOWED:
        if k in st:
            v = st[k]
            if k == "files_exts":
                v = normalize_ext_list(v)
            setattr(cc, k, v)
        elif k == "rules":
            cc.rules = []
    if "junk" in st:
        j = R.JunkOptions().to_dict()
        j.update(st["junk"])
        cc.junk = R.JunkOptions.from_dict(j).to_dict()
    else:
        cc.junk = base.junk


def export_profile(category: str, cc: CategoryConfig, name: str, description: str = "") -> dict:
    return {"sortybox_profile": 1, "category": category, "name": {"de": name, "en": name},
            "description": {"de": description, "en": description},
            "settings": {"folder_template": cc.folder_template, "name_template": cc.name_template, "junk": dict(cc.junk),
                         "rules": [{k: v for k, v in r.items() if k != "builtin"} for r in cc.rules],
                         "dup_exact": cc.dup_exact, "dup_similar": cc.dup_similar, "files_exts": list(cc.files_exts),
                         "use_musicbrainz": cc.use_musicbrainz}}
