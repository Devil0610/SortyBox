"""Ganze Ordner, Dateien ohne Endung, Unterordner im Quellordner."""
import os
from pathlib import Path

import pytest

import factory as F
from conftest import make_config
from test_planner import run
from sortybox.core import planner, undo
from sortybox.core.config import Config, validate_config
from sortybox.core.folders import find_units
from sortybox.core.config import FolderConfig


def inplace_cfg(src, cats=("images", "forms", "video", "files"), **kw):
    cfg = Config(sources=[str(src)], layout="in_source", **kw)
    for c in cats:
        cfg.categories[c].enabled = True
    return cfg


def make_tree(src: Path):
    for i in range(5):
        F.write(src / "Urlaub" / f"p{i}.jpg", b"jpg%d" % i)
    F.write(src / "Urlaub" / "Tag2" / "q.jpg", b"jq")
    F.write(src / "Spiel" / "UnityPlayer.dll", b"u")
    F.write(src / "Spiel" / "data" / "l.assets", b"a")
    F.write(src / "Spiel" / "Spiel.exe", b"e")
    (src / "Spiel" / "leer").mkdir()
    F.write(src / "Rest" / "x.bin", b"b")
    F.write(src / "ohne", b"nix")


def rels(root: Path):
    return sorted(str(p.relative_to(root)).replace(os.sep, "/") for p in root.rglob("*") if p.is_file())


def test_files_without_extension_sorted_when_all(work):
    src = work / "in"
    F.write(src / "ohne", b"nix"); F.write(src / "a.bin", b"b"); F.write(src / "b.zzz", b"c")
    cfg = inplace_cfg(src, cats=("files",))
    plan = planner.build_plan(cfg)
    assert {os.path.basename(i.src) for i in plan.items} == {"ohne", "a.bin", "b.zzz"}
    run(plan)
    assert all((src / "Dateien").rglob("*")) and len([p for p in (src / "Dateien").rglob("*") if p.is_file()]) == 3


def test_files_all_does_not_steal_from_other_categories(work):
    src = work / "in"
    F.write(src / "doc.pdf", b"%PDF-1.4\n"); F.write(src / "ohne", b"nix")
    cfg = inplace_cfg(src, cats=("forms", "files"))
    plan = planner.build_plan(cfg)
    cats = {os.path.basename(i.src): i.category for i in plan.items}
    assert cats["doc.pdf"] == "forms" and cats["ohne"] == "files"


def test_old_config_with_exts_keeps_exts_only(work):
    c = Config.from_dict({"categories": {"files": {"enabled": True, "files_exts": [".zip"]}}})
    assert c.categories["files"].files_all is False
    c2 = Config.from_dict({"categories": {"files": {"enabled": True}}})
    assert c2.categories["files"].files_all is True


def test_inplace_layout_creates_subfolders(work):
    src = work / "in"
    F.write(src / "a.pdf", b"x" * 5); F.write(src / "v.mp4", b"vv")
    cfg = inplace_cfg(src, cats=("forms", "video"))
    assert not [e for e in validate_config(cfg) if e["key"] != "cfg_root_needs_confirm"]
    plan = planner.build_plan(cfg)
    run(plan)
    r = rels(src)
    assert any(x.startswith("Formulare/") for x in r) and any(x.startswith("Videos/") for x in r)


def test_inplace_needs_exactly_one_source(work):
    cfg = inplace_cfg(work / "a")
    cfg.sources.append(str(work / "b"))
    assert any(e["key"] == "cfg_inplace_one_source" for e in validate_config(cfg))


def test_find_units_kinds(work):
    src = work / "in"; make_tree(src)
    units, _ = find_units([str(src)], FolderConfig(), ["images", "games"], [])
    got = {os.path.basename(u.path): u.kind for u in units}
    assert got == {"Urlaub": "images", "Spiel": "games"}
    u = next(u for u in units if u.kind == "games")
    assert u.empty_dirs == ["leer"] and u.n_files == 3


def test_game_collection_is_not_a_game(work):
    src = work / "in"
    for g in ("A", "B"):
        F.write(src / "Games" / g / "UnityPlayer.dll", b"u" + g.encode()); F.write(src / "Games" / g / "x.exe", b"e")
    units, _ = find_units([str(src)], FolderConfig(), ["games"], [])
    assert sorted(os.path.basename(u.path) for u in units) == ["A", "B"]


def test_units_planned_and_moved_whole(work):
    src = work / "in"; make_tree(src)
    cfg = inplace_cfg(src, sort_folders=True)
    plan = planner.build_plan(cfg)
    assert {u["kind"] for u in plan.units} == {"images", "games"}
    unit_items = [i for i in plan.items if i.reason == "folder_unit"]
    assert len(unit_items) == 9 and all(i.fixed for i in unit_items)
    store, res = run(plan)
    assert res.failed == 0
    r = rels(src)
    assert "Spiele/Spiel/data/l.assets" in r and "Bilder/Urlaub/Tag2/q.jpg" in r
    assert (src / "Spiele" / "Spiel" / "leer").is_dir()          # leerer Ordner bleibt erhalten
    assert not (src / "Spiel").exists() and not (src / "Urlaub").exists()   # leere Quell-Huelle aufgeraeumt
    assert "Dateien/BIN/x.bin" in r and "Dateien/Unbekannt/ohne" in r


def test_cleanup_off_keeps_empty_shells(work):
    src = work / "in"; make_tree(src)
    cfg = inplace_cfg(src, sort_folders=True)
    cfg.folder.cleanup_empty = False
    run(planner.build_plan(cfg))
    assert (src / "Urlaub").is_dir() and not any((src / "Urlaub").rglob("*.jpg"))


def test_cleanup_never_removes_non_empty_dirs(work):
    src = work / "in"; make_tree(src)
    plan = planner.build_plan(inplace_cfg(src, sort_folders=True))
    F.write(src / "Urlaub" / "neu_dazugekommen.txt", b"wichtig")     # erscheint nach der Planung
    run(plan)
    assert (src / "Urlaub" / "neu_dazugekommen.txt").read_bytes() == b"wichtig"


def test_copy_mode_leaves_source_untouched(work):
    src = work / "in"; make_tree(src)
    before = rels(src)
    cfg = inplace_cfg(src, sort_folders=True, mode="copy")
    run(planner.build_plan(cfg))
    assert all(p in rels(src) for p in before)


def test_existing_target_folder_not_merged(work):
    src = work / "in"; make_tree(src)
    F.write(src / "Bilder" / "Urlaub" / "alt.jpg", b"alt")
    run(planner.build_plan(inplace_cfg(src, sort_folders=True)))
    assert (src / "Bilder" / "Urlaub" / "alt.jpg").read_bytes() == b"alt"
    assert (src / "Bilder" / "Urlaub (2)" / "p0.jpg").exists()


def test_only_folders_no_files(work):
    src = work / "in"; make_tree(src)
    cfg = inplace_cfg(src, cats=(), sort_folders=True, sort_files=False)
    cfg.folder.kinds = ["games"]
    plan = planner.build_plan(cfg)
    assert {os.path.basename(i.src) for i in plan.items} == {"UnityPlayer.dll", "l.assets", "Spiel.exe"}


def test_undo_restores_folders(work):
    src = work / "in"; make_tree(src)
    before = rels(src)
    store, res = run(planner.build_plan(inplace_cfg(src, sort_folders=True)))
    undo.undo_run(store)
    assert sorted(p for p in rels(src) if not p.startswith(("Mülleimer",))) == before


def test_custom_layout_folder_dests(work):
    src, out = work / "in", work / "games"
    make_tree(src)
    cfg = Config(sources=[str(src)], sort_files=False, sort_folders=True)
    cfg.folder.kinds = ["games"]
    cfg.folder.dests = {"games": str(out)}
    assert not [e for e in validate_config(cfg) if e["key"] != "cfg_root_needs_confirm"]
    run(planner.build_plan(cfg))
    assert (out / "Spiel" / "UnityPlayer.dll").exists()


def test_validate_folder_values(work):
    cfg = inplace_cfg(work / "a", sort_folders=True)
    cfg.folder.min_share = 0; cfg.folder.min_files = 0; cfg.folder.max_depth = 0
    keys = {e["key"] for e in validate_config(cfg)}
    assert {"cfg_bad_folder_share", "cfg_bad_folder_files", "cfg_bad_folder_depth"} <= keys
    cfg2 = Config(sources=[str(work / "a")], sort_files=False, sort_folders=True)
    cfg2.folder.kinds = []
    assert any(e["key"] == "cfg_no_category" for e in validate_config(cfg2))


def test_home_folder_is_refused_as_source(work):
    from sortybox.core.quick import quick_config
    home = os.path.expanduser("~")
    assert any(e["key"] == "cfg_source_is_home" for e in validate_config(quick_config(home)))
    assert not any(e["key"] == "cfg_source_is_home" for e in validate_config(quick_config(str(work))))


def test_quick_config_is_filterless_and_keeps_names(work):
    from sortybox.core.quick import quick_config
    cfg = quick_config(str(work), detail="type_year")
    for c, cc in cfg.categories.items():
        assert cc.name_template == "{Name}" and not cc.rules and cc.dup_exact is False and cc.dup_similar == "off" and cc.junk["broken"] is False
    with pytest.raises(ValueError):
        quick_config(str(work), detail="nope")
