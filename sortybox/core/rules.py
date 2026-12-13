"""Regel-Baukasten ("Wenn ... dann ...") als einfache, teilbare JSON-Daten. Unbekannte Werte treffen nie zu."""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass, asdict
from typing import Any

from .models import FileRec


class RuleError(ValueError):
    def __init__(self, key: str, **args: Any):
        super().__init__(key)
        self.key = key
        self.args_ = args


# Feld -> (Typ, Kategorien oder None=alle)
FIELDS: dict[str, tuple[str, set[str] | None]] = {
    "size_kb": ("num", None), "age_days": ("num", None), "ext": ("str", None), "name": ("str", None),
    "filename": ("str", None), "path": ("str", None), "broken": ("bool", None),
    "year": ("num", None),
    "width": ("num", {"images", "video"}), "height": ("num", {"images", "video"}),
    "megapixels": ("num", {"images"}), "blur_score": ("num", {"images"}), "brightness": ("num", {"images"}),
    "image_type": ("str", {"images"}), "camera": ("str", {"images"}), "has_exif": ("bool", {"images"}),
    "duration": ("num", {"music", "video"}), "bitrate": ("num", {"music"}), "lossless": ("bool", {"music"}),
    "artist": ("str", {"music"}), "album": ("str", {"music"}), "title": ("str", {"music"}),
    "tags_missing": ("bool", {"music"}),
    "resolution_class": ("str", {"video"}), "codec": ("str", {"video"}), "video_type": ("str", {"video"}),
    "form_type": ("str", {"forms"}),
    "program": ("str", {"installers"}), "vendor": ("str", {"installers"}), "version": ("str", {"installers"}),
    "platform": ("str", {"installers"}),
}
OPS = {
    "num": ["<", "<=", ">", ">=", "==", "!=", "is_unknown", "is_known"],
    "str": ["contains", "not_contains", "equals", "not_equals", "startswith", "endswith", "in", "glob", "is_unknown", "is_known"],
    "bool": ["is_true", "is_false", "is_unknown", "is_known"],
}
ACTIONS = ("trash", "skip")


def field_value(rec: FileRec, name: str) -> Any:
    if name == "size_kb":
        return rec.size / 1024
    if name == "ext":
        return rec.ext.lstrip(".")
    if name == "name":
        return rec.stem
    if name == "filename":
        return rec.name
    if name == "path":
        return rec.path
    if name == "broken":
        return rec.broken
    return rec.meta.get(name)


def validate_condition(c: dict) -> None:
    f, op = c.get("field"), c.get("op")
    if f not in FIELDS:
        raise RuleError("rule_bad_field", field=str(f))
    typ = FIELDS[f][0]
    if op not in OPS[typ]:
        raise RuleError("rule_bad_op", field=f, op=str(op))
    if op in ("is_unknown", "is_known", "is_true", "is_false"):
        return
    v = c.get("value")
    if v is None or (isinstance(v, str) and not v.strip()):
        raise RuleError("rule_missing_value", field=f)
    if typ == "num":
        try:
            float(str(v).replace(",", "."))
        except ValueError:
            raise RuleError("rule_not_a_number", field=f, value=str(v))


def validate_rule(r: dict) -> None:
    if not isinstance(r, dict):
        raise RuleError("rule_bad_format")
    if r.get("action") not in ACTIONS:
        raise RuleError("rule_bad_action", action=str(r.get("action")))
    if r.get("match", "all") not in ("all", "any"):
        raise RuleError("rule_bad_match")
    conds = r.get("conditions")
    if not isinstance(conds, list) or not conds:
        raise RuleError("rule_no_conditions", name=str(r.get("name", "")))
    for c in conds:
        if not isinstance(c, dict):
            raise RuleError("rule_bad_format")
        validate_condition(c)


def eval_condition(c: dict, rec: FileRec) -> bool:
    f, op, v = c["field"], c["op"], c.get("value")
    val = field_value(rec, f)
    if op == "is_unknown":
        return val is None
    if op == "is_known":
        return val is not None
    if val is None:
        return False  # unbekannt trifft nie zu: im Zweifel bleibt die Datei unberuehrt
    typ = FIELDS[f][0]
    if typ == "bool":
        return bool(val) is (op == "is_true")
    if typ == "num":
        a, b = float(val), float(str(v).replace(",", "."))
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b, "!=": a != b}[op]
    s, t = str(val).casefold(), str(v).casefold()
    if op == "contains":
        return t in s
    if op == "not_contains":
        return t not in s
    if op == "equals":
        return s == t
    if op == "not_equals":
        return s != t
    if op == "startswith":
        return s.startswith(t)
    if op == "endswith":
        return s.endswith(t)
    if op == "in":
        return s in [x.strip() for x in t.split(",") if x.strip()]
    if op == "glob":
        return fnmatch.fnmatchcase(s, t)
    return False


def rule_applies(r: dict, rec: FileRec) -> bool:
    if not r.get("enabled", True):
        return False
    cats = r.get("categories") or ["*"]
    if "*" not in cats and rec.category not in cats:
        return False
    results = [eval_condition(c, rec) for c in r["conditions"]]
    return all(results) if r.get("match", "all") == "all" else any(results)


def evaluate(rules: list[dict], rec: FileRec) -> tuple[str, dict] | None:
    """Gibt ('skip'|'trash', Regel) zurueck. 'skip' (nicht anfassen) hat immer Vorrang vor 'trash'."""
    hit_trash = None
    for r in rules:
        if rule_applies(r, rec):
            if r["action"] == "skip":
                return "skip", r
            if hit_trash is None:
                hit_trash = r
    return ("trash", hit_trash) if hit_trash else None


def fields_needed(rules: list[dict]) -> set[str]:
    """Welche aufwendigen Messungen die Regeln brauchen."""
    need: set[str] = set()
    for r in rules:
        for c in r.get("conditions", []):
            if c.get("field") in ("blur_score", "brightness"):
                need.add("quality")
    return need


@dataclass
class JunkOptions:
    """Die Schalter der Oberflaeche; werden zu ganz normalen Regeln."""
    broken: bool = True               # 0-Byte-Dateien und nachweislich kaputte Dateien
    small_image_px: int = 0           # Bilder, deren kurze Kante kleiner ist (0 = aus)
    small_image_kb: int = 0
    short_audio_s: int = 0
    short_video_s: int = 0
    blurry_below: float = 0.0         # blur_score darunter = unscharf (0 = aus)
    dark_below: float = 0.0           # brightness darunter = zu dunkel (0 = aus)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "JunkOptions":
        base = JunkOptions()
        for k, v in (d or {}).items():
            if hasattr(base, k):
                setattr(base, k, type(getattr(base, k))(v))
        return base

    def to_rules(self) -> list[dict]:
        out: list[dict] = []

        def add(key: str, cats: list[str], conds: list[dict], match: str = "all"):
            out.append({"name": key, "reason_key": key, "enabled": True, "categories": cats, "match": match,
                        "conditions": conds, "action": "trash", "builtin": True})
        if self.broken:
            add("junk_broken", ["*"], [{"field": "broken", "op": "is_true"}])
        if self.small_image_px > 0:
            add("junk_small_image", ["images"], [{"field": "width", "op": "<", "value": self.small_image_px},
                                                  {"field": "height", "op": "<", "value": self.small_image_px}], "any")
        if self.small_image_kb > 0:
            add("junk_small_file", ["images"], [{"field": "size_kb", "op": "<", "value": self.small_image_kb}])
        if self.short_audio_s > 0:
            add("junk_short_audio", ["music"], [{"field": "duration", "op": "<", "value": self.short_audio_s}])
        if self.short_video_s > 0:
            add("junk_short_video", ["video"], [{"field": "duration", "op": "<", "value": self.short_video_s}])
        if self.blurry_below > 0:
            add("junk_blurry", ["images"], [{"field": "blur_score", "op": "<", "value": self.blurry_below}])
        if self.dark_below > 0:
            add("junk_dark", ["images"], [{"field": "brightness", "op": "<", "value": self.dark_below}])
        return out
