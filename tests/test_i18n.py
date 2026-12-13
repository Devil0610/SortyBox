import json, re, string
from pathlib import Path

from sortybox import paths
from sortybox.core import rules as R, templates as T
from sortybox.core.models import CATEGORIES

ROOT = Path(__file__).resolve().parent.parent / "sortybox"


def load(l):
    return json.loads((ROOT / "locales" / f"{l}.json").read_text("utf-8"))


def used_static():
    keys = set()
    for f in ROOT.rglob("*.py"):
        s = f.read_text("utf-8")
        for m in re.finditer(r'\b(?:tr|tr_msg)\(\s*f?"([a-z0-9_<>=!]+)"', s):
            keys.add(m.group(1))
        for m in re.finditer(r'(?:raise \w+Error|err|TransferError|DeleteRefused)\(\s*"([a-z_0-9]+)"', s):
            keys.add(m.group(1))
        for m in re.finditer(r'"key": "([a-z_0-9]+)"', s):
            keys.add(m.group(1))
        for m in re.finditer(r'"(err_[a-z_]+)"', s):
            keys.add(m.group(1))
    for f in ROOT.rglob("*.py"):
        for m in re.finditer(r'"(col_[a-z]+)"', f.read_text("utf-8")):
            keys.add(m.group(1))
    return {k for k in keys if not k.endswith("_")}


def dynamic():
    k = set()
    for c in CATEGORIES:
        k |= {f"cat_{c}", f"cat_short_{c}", f"cat_intro_{c}"}
    k |= {f"act_{a}" for a in ("move", "copy", "trash", "skip")}
    k |= {f"mode_{a}" for a in ("move", "copy")}
    k |= {f"kind_{a}" for a in ("exact", "similar")}
    k |= {f"sim_{a}" for a in ("off", "strict", "normal", "loose")}
    k |= {f"stage_{a}" for a in ("scan", "folders", "meta", "dups", "musicbrainz", "done")}
    k |= {f"theme_{a}" for a in ("auto", "light", "dark", "contrast")} | {f"theme_{a}_desc" for a in ("auto", "light", "dark", "contrast")}
    k |= {f"runstatus_{a}" for a in ("planned", "running", "finished", "finished_with_errors", "cancelled", "unknown")}
    k |= {f"field_{f}" for f in R.FIELDS}
    k |= {f"op_{o}" for ops in R.OPS.values() for o in ops}
    k |= {f"reason_{r}" for r in ("sort_ok", "already_sorted", "rule_skip", "rule_trash", "junk_not_copied", "dup_exact", "dup_similar", "dup_not_copied",
                                  "junk_broken", "junk_small_image", "junk_small_file", "junk_short_audio", "junk_short_video", "junk_blurry", "junk_dark")}
    for key in ("small_image_px", "small_image_kb", "blurry_below", "dark_below", "short_audio_s", "short_video_s"):
        k |= {f"junk_{key}", f"junk_{key}_desc"}
    k |= {f"inv_hash_{a}" for a in ("none", "fast", "full")} | {f"inv_datefield_{a}" for a in ("capture", "mtime", "created")}
    k |= {f"inv_fmt_{a}" for a in ("xlsx", "ods", "csv")} | {f"inv_fmt_{a}_desc" for a in ("xlsx", "ods", "csv")}
    k |= {f"inv_stage_{a}" for a in ("read", "compare", "export", "load")} | {f"cat_{c}" for c in CATEGORIES}
    k |= {f"fkind_{a}" for a in ("images", "music", "video", "forms", "installers", "games")} | {f"fkind_{a}_desc" for a in ("images", "music", "video", "forms", "installers", "games")}
    k |= {f"sorty_tip_{i}" for i in range(1, 7)}
    k |= {"cat_games", "cat_short_games", "stage_folders", "reason_folder_unit"}
    k |= {"unit_px", "unit_kb", "unit_s", "trash_central_name_desc", "dest_name_desc"}
    return k


def test_parity_and_coverage():
    de, en = load("de"), load("en")
    assert set(de) == set(en)
    missing = (used_static() | dynamic()) - set(de)
    assert not missing, sorted(missing)


def test_placeholders_match():
    de, en = load("de"), load("en")
    f = string.Formatter()
    for k in de:
        a = {n for _, n, _, _ in f.parse(de[k]) if n}
        b = {n for _, n, _, _ in f.parse(en[k]) if n}
        assert a == b, (k, a, b)
        assert de[k].strip() and en[k].strip(), k


def test_template_labels_cover_both():
    assert set(T.LABELS["de"]) == set(T.LABELS["en"])
