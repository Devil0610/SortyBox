import os
import sys
from pathlib import Path

import pytest

import factory as F
from sortybox.core import rules as R
from sortybox.core import templates as T
from sortybox.core.categories import category_of, normalize_ext_list
from sortybox.core.config import Config, default_category, validate_config
from sortybox.core.models import FileRec
from sortybox.core.safety import is_within, protected_reason, safe_component, unique_name, key
from sortybox.core.scanner import dedupe_roots, scan


# ---------------------------------------------------------------- Sicherheit
@pytest.mark.parametrize("raw", ["..", ".", "../../etc/passwd", "a/b\\c", "CON", "nul.txt", "x" * 500, "  ", "...", "a:b*c?", ""])
def test_safe_component_never_dangerous(raw):
    s = safe_component(raw)
    assert s and "/" not in s and "\\" not in s and s not in (".", "..")
    assert not s.endswith((".", " ")) and len(s) <= 120
    assert s.split(".")[0].lower() not in ("con", "nul")


def test_is_within_not_fooled_by_prefix(tmp_path):
    assert is_within(str(tmp_path / "ab"), str(tmp_path / "ab"))
    assert is_within(str(tmp_path / "ab" / "c"), str(tmp_path / "ab"))
    assert not is_within(str(tmp_path / "abc"), str(tmp_path / "ab"))
    assert not is_within(str(tmp_path), str(tmp_path / "ab"))


@pytest.mark.skipif(os.name == "nt", reason="posix")
@pytest.mark.parametrize("p", ["/etc", "/usr/lib", "/bin"] + ([] if sys.platform == "darwin" else ["/proc/1", "/boot"]))
def test_protected_posix(p):
    assert protected_reason(p)


def test_protected_not_for_normal(tmp_path):
    assert protected_reason(str(tmp_path)) is None
    assert protected_reason(str(Path.home() / ".ssh"))


def test_unique_name(tmp_path):
    (tmp_path / "a.jpg").write_bytes(b"1")
    taken = {key(str(tmp_path / "a (2).jpg"))}
    assert unique_name(str(tmp_path), "a.jpg", taken) == "a (3).jpg"
    assert unique_name(str(tmp_path), "b.jpg", set()) == "b.jpg"


# ---------------------------------------------------------------- Kategorien
def test_categories():
    assert category_of(".jpg") == "images" and category_of(".MP3") == "music" and category_of(".exe") == "installers"
    assert category_of(".zip") is None and category_of(".zip", {".zip"}) == "files"
    assert category_of(".jpg", {".jpg"}) == "images"  # 'Dateien' darf andere Kategorien nie uebernehmen
    assert normalize_ext_list("zip, .7z *.RAR  tar.gz ;;") == [".zip", ".7z", ".rar", ".tar.gz"]
    assert normalize_ext_list("../x") == []


# ---------------------------------------------------------------- Regeln
def rec(**kw):
    r = FileRec(path="/x/a.jpg", root="/x", category="images", size=kw.pop("size", 1000), mtime=0, ext=".jpg")
    r.meta.update(kw)
    return r


def test_unknown_never_matches():
    r = rec()  # keine Breite bekannt
    rule = {"name": "klein", "action": "trash", "conditions": [{"field": "width", "op": "<", "value": 100}]}
    assert R.evaluate([rule], r) is None
    assert R.evaluate([{"name": "u", "action": "trash", "conditions": [{"field": "width", "op": "is_unknown"}]}], r)


def test_skip_beats_trash():
    r = rec(width=10)
    trash = {"name": "t", "action": "trash", "conditions": [{"field": "width", "op": "<", "value": 100}]}
    skip = {"name": "s", "action": "skip", "conditions": [{"field": "width", "op": "<", "value": 100}]}
    assert R.evaluate([trash, skip], r)[0] == "skip"
    assert R.evaluate([skip, trash], r)[0] == "skip"


def test_rule_ops_and_validation():
    r = rec(camera="Canon EOS", width=500)
    ok = lambda c: R.eval_condition(c, r)
    assert ok({"field": "camera", "op": "contains", "value": "canon"})
    assert ok({"field": "camera", "op": "startswith", "value": "CANON"})
    assert ok({"field": "camera", "op": "in", "value": "nikon, canon eos"})
    assert ok({"field": "name", "op": "glob", "value": "a*"})
    assert ok({"field": "width", "op": ">=", "value": "500"})
    assert not ok({"field": "width", "op": "<", "value": 500})
    for bad in ({"field": "nope", "op": "<", "value": 1}, {"field": "width", "op": "contains", "value": 1},
                {"field": "width", "op": "<", "value": "abc"}, {"field": "width", "op": "<"}):
        with pytest.raises(R.RuleError):
            R.validate_condition(bad)
    with pytest.raises(R.RuleError):
        R.validate_rule({"action": "delete", "conditions": [{"field": "width", "op": "<", "value": 1}]})
    with pytest.raises(R.RuleError):
        R.validate_rule({"action": "trash", "conditions": []})


def test_junk_options_to_rules():
    j = R.JunkOptions(broken=True, small_image_px=100, blurry_below=20)
    names = [r["reason_key"] for r in j.to_rules()]
    assert names == ["junk_broken", "junk_small_image", "junk_blurry"]
    small = rec(width=50, height=500)
    big = rec(width=500, height=500)
    assert R.evaluate(j.to_rules(), small) is not None  # eine kurze Kante unter 100 genuegt ('any')
    assert R.evaluate(j.to_rules(), big) is None


# ---------------------------------------------------------------- Schablonen
def test_template_validation():
    T.validate_template("images", "{Jahr}/{Monat}")
    for bad in ("{Foo}", "{Jahr", "/abs", "C:\\x", "../{Jahr}", "{Jahr}/..", "a}"):
        with pytest.raises(T.TemplateError):
            T.validate_template("images", bad)
    with pytest.raises(T.TemplateError):
        T.validate_template("images", "{Jahr}/{Name}", "name")  # Pfadtrenner im Dateinamen
    with pytest.raises(T.TemplateError):
        T.validate_template("images", "", "name")
    with pytest.raises(T.TemplateError):
        T.validate_template("images", "Bild", "name")  # ohne Platzhalter: alle Dateien gleich benannt
    with pytest.raises(T.TemplateError):
        T.validate_template("images", "{Interpret}")  # gehoert zu Musik


def test_render_is_always_contained():
    r = rec(camera="../../../etc", year=2020, month=3)
    parts, name = T.render(r, "{Kamera}/{Jahr}", "{Name}")
    assert ".." not in parts and all("/" not in p for p in parts)
    p = os.path.join("/dest", *parts, name)
    assert is_within(p, "/dest")
    parts, name = T.render(rec(), "{Jahr}/{Monat}", "{Name}")
    assert parts[0] == "Unbekanntes Jahr" and parts[1] == "Unbekannt"


def test_render_keeps_original_name():
    r = FileRec(path="/x/Foto.JPG", root="/x", category="images", size=1, mtime=0, ext=".jpg")
    assert T.render(r, "{Jahr}", "{Name}")[1] == "Foto.JPG"


# ---------------------------------------------------------------- Scanner
def test_scanner_skips_symlinks_trash_and_junk(work):
    F.write(work / "a.jpg")
    F.write(work / "Thumbs.db")
    F.write(work / "#recycle" / "x.jpg")
    F.write(work / "Mülleimer" / ".sortybox-trash", b"m")
    F.write(work / "Mülleimer" / "alt.jpg")
    F.write(work / "b.jpg.sortybox-part")
    F.write(work / "doc.txt")
    if hasattr(os, "symlink"):
        os.symlink(work / "a.jpg", work / "link.jpg")
    recs, issues = scan([str(work)], {"images"})
    assert [r.name for r in recs] == ["a.jpg"]
    if hasattr(os, "symlink"):
        assert any(i["key"] == "issue_symlink" for i in issues)


def test_dedupe_nested_roots(work):
    (work / "a" / "b").mkdir(parents=True)
    roots, issues = dedupe_roots([str(work / "a"), str(work / "a" / "b"), str(work / "a")])
    assert roots == [os.path.realpath(work / "a")] and issues


# ---------------------------------------------------------------- Konfiguration
def test_config_validation(work):
    (work / "src").mkdir()
    cfg = Config(sources=[str(work / "src")])
    keys = lambda c: {e["key"] for e in validate_config(c)}
    assert "cfg_no_category" in keys(cfg)
    cc = default_category("images"); cc.enabled = True; cc.dest_root = str(work / "src" / "sortiert")
    cfg.categories["images"] = cc
    assert keys(cfg) == set()  # Ziel in der Quelle ist erlaubt (wird nicht erneut gescannt)
    cc.dest_root = str(work)  # Ziel enthaelt Quelle
    assert "cfg_dest_contains_source" in keys(cfg)
    cc.dest_root = "C:\\Windows\\sortybox" if os.name == "nt" else "/etc/sortybox"
    assert "cfg_dest_protected" in keys(cfg)
    cc.dest_root = str(work / "out")
    cfg.sources = ["C:\\Windows"] if os.name == "nt" else ["/etc"]
    assert "cfg_source_protected" in keys(cfg)
    cfg.sources = [str(work / "gibtsnicht")]
    assert "cfg_source_missing" in keys(cfg)
    cfg.sources = [str(work / "src")]
    cc.folder_template = "{Foo}"
    assert "tpl_unknown_placeholder" in keys(cfg)
    cc.folder_template = "{Jahr}"
    cfg.trash_mode = "central"
    assert "cfg_central_missing" in keys(cfg)
    cfg.trash_central = str(work)  # zentraler Muelleimer enthaelt die Quelle
    assert "cfg_trash_contains_source" in keys(cfg)
    cfg.trash_central = str(work / "muell")
    assert keys(cfg) == set()


def test_filesystem_root_needs_confirmation(work):
    root = os.path.abspath(os.sep)
    cfg = Config(sources=[root])
    cc = default_category("images"); cc.enabled = True; cc.dest_root = str(work / "o")
    cfg.categories["images"] = cc
    ks = {e["key"] for e in validate_config(cfg)}
    assert "cfg_source_protected" in ks or "cfg_root_needs_confirm" in ks


def test_safe_component_hardening():
    from sortybox.core.safety import safe_component
    assert "‮" not in safe_component("‮gpj.exe")
    assert "\x00" not in safe_component("a\x00b") and "/" not in safe_component("a/b")
    assert len(safe_component("😀" * 120).encode()) <= 200
    assert safe_component("CON").lower() != "con"
    assert safe_component("..") not in ("..", ".")
