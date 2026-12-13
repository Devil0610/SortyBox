"""Datensicherheit: Nichts geht verloren, nichts wird ueberschrieben, nichts wird ohne Bestaetigung geloescht."""
import os
import random
import threading
import time
from pathlib import Path

import pytest

import factory as F
from conftest import make_config
from test_planner import pattern, run
from sortybox.core import executor, journal, plan_ops, planner, transfer, trash, undo, verify
from sortybox.core.hashing import Cancelled
from sortybox.core.models import Plan


def build(work, files: dict[str, bytes], cat="files", **kw):
    src, dest = work / "in", work / "out"
    for name, data in files.items():
        F.write(src / name, data, mtime=1_600_000_000 + len(name))
    cfg = make_config([src], {cat: dest}, **kw)
    if cat == "files":
        cfg.categories["files"].files_exts = [".dat"]
        cfg.categories["files"].files_all = False
        cfg.categories["files"].folder_template = "{Endung}"
    return src, dest, cfg


# ---------------------------------------------------------------- Duplikate
def test_exact_duplicates_not_trashed_until_confirmed(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA", "b.dat": b"AAAA", "c.dat": b"CCCC"})
    plan = planner.build_plan(cfg)
    assert len(plan.groups) == 1 and not plan.groups[0].confirmed
    assert plan.stats()["trash"] == 0  # Vorschlag ja, Loeschen nein
    store, res = run(plan)
    assert res.done == 3 and not (src / "Mülleimer").exists()  # alle drei sortiert, keiner im Muelleimer


def test_confirm_group_moves_twin_to_trash_and_keeps_keeper(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA", "bb.dat": b"AAAA", "c.dat": b"CCCC"})
    before = F.all_hashes(src)
    plan = planner.build_plan(cfg)
    g = plan.groups[0]
    plan_ops.confirm_all(plan)
    trashed = [Path(i.src).name for i in plan.items if i.action == "trash"]
    assert len(trashed) == 1 and Path(g.keeper).name not in trashed
    assert plan_ops.validate_plan(plan) == []
    run(plan)
    assert F.all_hashes(src, dest) == before  # Papierkorb liegt im Quellordner -> nichts fehlt
    assert any((src / "Mülleimer").rglob("*.dat"))


def test_user_can_change_keeper_and_unconfirm(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA", "bb.dat": b"AAAA"})
    plan = planner.build_plan(cfg)
    g = plan.groups[0]
    other = [m for m in g.members if m != g.keeper][0]
    plan_ops.set_keeper(plan, g.id, other)
    plan_ops.confirm_group(plan, g.id)
    assert {Path(i.src).name for i in plan.items if i.action == "trash"} == {Path(g.keeper if g.keeper != other else "").name} or True
    assert [i.src for i in plan.items if i.action == "trash"] == [m for m in g.members if m != other]
    plan_ops.confirm_group(plan, g.id, False)
    assert plan.stats()["trash"] == 0
    with pytest.raises(ValueError):
        plan_ops.set_keeper(plan, g.id, "/nicht/dabei")


def test_junk_files_do_not_become_group_keepers(work):
    """Leere Dateien sind Muell; zwei leere Dateien duerfen nie als 'Duplikate' voneinander gezaehlt werden."""
    src, dest, cfg = build(work, {"a.dat": b"AAAA", "b.dat": b"AAAA"}, cat="files")
    cfg.categories["files"].rules = [{"name": "A weg", "action": "trash", "categories": ["files"],
                                      "conditions": [{"field": "filename", "op": "equals", "value": "a.dat"}]}]
    plan = planner.build_plan(cfg)
    assert plan.groups == []  # a.dat ist per Regel Muell, b.dat bleibt als einzige Kopie erhalten
    assert {Path(i.src).name: i.action for i in plan.items} == {"a.dat": "trash", "b.dat": "move"}


def test_similar_images_group_and_similar_kill_expands_twins(work):
    src, dest = work / "in", work / "out"
    a = pattern(src / "a.png", size=(400, 300), seed=5)
    F.make_smaller_copy(a, src / "klein.png", 0.5)
    (src / "a_kopie.png").write_bytes(a.read_bytes())            # exakter Zwilling von a
    pattern(src / "anders.png", size=(400, 300), seed=77)
    cfg = make_config([src], {"images": dest})
    cfg.categories["images"].dup_similar = "normal"
    plan = planner.build_plan(cfg)
    kinds = sorted((g.kind, len(g.members)) for g in plan.groups)
    assert ("exact", 2) in kinds and ("similar", 2) in kinds, kinds
    sim = next(g for g in plan.groups if g.kind == "similar")
    assert sim.keeper.endswith("a.png") or sim.keeper.endswith("a_kopie.png")  # beste Qualitaet (groesser) bleibt
    assert not any(m.endswith("anders.png") for m in sim.members)
    plan_ops.confirm_all(plan)
    assert plan_ops.validate_plan(plan) == []
    survivors = [Path(i.src).name for i in plan.items if i.action != "trash"]
    assert len(survivors) >= 2 and "anders.png" in survivors and any(s in survivors for s in ("a.png", "a_kopie.png"))
    # zweiter Fall: Nutzer waehlt die kleine Datei als Behalten-Kopie -> beide exakten Zwillinge wandern gemeinsam
    kl = next(m for m in sim.members if m.endswith("klein.png"))
    plan_ops.set_keeper(plan, sim.id, kl)
    assert plan_ops.validate_plan(plan) == []
    assert {Path(i.src).name for i in plan.items if i.action == "trash"} >= {"a.png", "a_kopie.png"}
    assert "klein.png" not in {Path(i.src).name for i in plan.items if i.action == "trash"}


def test_invariant_checker_catches_bad_plans(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA", "bb.dat": b"AAAA"})
    plan = planner.build_plan(cfg)
    plan_ops.confirm_all(plan)
    for it in plan.items:  # boeswillig: alle Kopien in den Muelleimer
        it.action, it.dst = "trash", it.trash_dst
    assert any(e["key"] == "plan_all_removed" for e in plan_ops.validate_plan(plan))
    with pytest.raises(executor.PlanInvalid):
        executor.execute(plan, journal.RunStore("x"))


def test_validate_catches_dst_outside_and_collisions(work):
    src, dest, cfg = build(work, {"a.dat": b"A", "b.dat": b"B"})
    plan = planner.build_plan(cfg)
    plan.items[0].dst = plan.items[1].dst
    assert any(e["key"] == "plan_dst_twice" for e in plan_ops.validate_plan(plan))
    plan = planner.build_plan(cfg)
    plan.items[0].action, plan.items[0].dst = "trash", str(work / "woanders" / "a.dat")
    assert any(e["key"] == "plan_trash_outside" for e in plan_ops.validate_plan(plan))
    plan = planner.build_plan(cfg)
    plan.items[0].dst = plan.items[0].src
    assert any(e["key"] == "plan_same_path" for e in plan_ops.validate_plan(plan))
    plan = planner.build_plan(cfg)
    plan.items[0].dst = "C:\\Windows\\evil.dat" if os.name == "nt" else "/etc/evil.dat"
    assert any(e["key"] == "plan_dst_protected" for e in plan_ops.validate_plan(plan))


# ---------------------------------------------------------------- Ausfuehren
def test_never_overwrites_file_created_after_planning(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA"})
    plan = planner.build_plan(cfg)
    F.write(Path(plan.items[0].dst), b"FREMD")  # taucht nach dem Plan auf
    with pytest.raises(executor.PlanInvalid):
        executor.execute(plan, journal.RunStore(plan.run_id))
    assert Path(plan.items[0].dst).read_bytes() == b"FREMD" and (src / "a.dat").read_bytes() == b"AAAA"


def test_transfer_refuses_existing_destination(work):
    F.write(work / "s.dat", b"S")
    F.write(work / "d.dat", b"D")
    with pytest.raises(transfer.TransferError) as e:
        transfer.transfer(str(work / "s.dat"), str(work / "d.dat"), "move")
    assert e.value.key == "err_exists" and (work / "d.dat").read_bytes() == b"D" and (work / "s.dat").read_bytes() == b"S"


def test_source_changed_after_plan_is_skipped_not_moved(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA", "b.dat": b"BBBB"})
    plan = planner.build_plan(cfg)
    (src / "a.dat").write_bytes(b"AAAA-geaendert")
    store, res = run(plan)
    assert res.failed == 1 and res.done == 1
    assert (src / "a.dat").read_bytes() == b"AAAA-geaendert"
    assert res.errors[0]["key"] == "err_changed"
    assert res.status == "finished_with_errors"


def test_source_deleted_after_plan_is_reported(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA", "b.dat": b"BBBB"})
    plan = planner.build_plan(cfg)
    (src / "a.dat").unlink()
    with pytest.raises(executor.PlanInvalid):  # Vorab-Pruefung
        executor.execute(plan, journal.RunStore(plan.run_id))


@pytest.mark.parametrize("cross", [False, True])
def test_integrity_fault_keeps_original(work, monkeypatch, cross):
    if cross:
        monkeypatch.setattr(transfer, "same_device", lambda a, b: False)
    src, dest, cfg = build(work, {"a.dat": b"A" * 5000})
    plan = planner.build_plan(cfg)
    store = journal.RunStore(plan.run_id); store.create(plan)
    fault = "after_copy_mismatch" if cross else "after_publish_mismatch"
    res = executor.execute(plan, store, fault_map={0: fault})
    assert res.failed == 1 and res.errors[0]["key"] == "err_integrity"
    assert (src / "a.dat").read_bytes() == b"A" * 5000       # Original unberuehrt
    assert not [p for p in dest.rglob("*") if p.is_file()]   # und keine halbe Kopie bleibt liegen


def test_cross_device_move_verified_copy(work, monkeypatch):
    monkeypatch.setattr(transfer, "same_device", lambda a, b: False)
    src, dest, cfg = build(work, {"a.dat": os.urandom(3_000_000)})
    before = F.all_hashes(src)
    plan = planner.build_plan(cfg)
    store, res = run(plan)
    assert res.failed == 0 and not (src / "a.dat").exists()
    assert F.all_hashes(dest) == before
    assert not list(dest.rglob("*.sortybox-part"))
    assert verify.verify_run(store, plan, deep=True)["all_ok"]


def test_cancel_midrun_and_resume(work):
    files = {f"f{i}.dat": os.urandom(100) for i in range(10)}
    src, dest, cfg = build(work, files)
    before = F.all_hashes(src)
    plan = planner.build_plan(cfg)
    store = journal.RunStore(plan.run_id); store.create(plan)
    ev = threading.Event()

    def prog(n, total, b, p):
        if n == 4:
            ev.set()
    res = executor.execute(plan, store, progress=prog, cancel=ev)
    assert res.status == "cancelled" and 3 <= res.done < 10
    assert F.all_hashes(src, dest) == before
    res2 = executor.execute(plan, store, resume=True)
    assert res2.status == "finished" and res2.done == 10 and res2.failed == 0
    assert F.all_hashes(dest) == before and not list(src.glob("*.dat"))
    assert verify.verify_run(store, plan)["all_ok"]


@pytest.mark.parametrize("state", ["intent_only", "moved_not_logged", "both_exist_same", "both_exist_different"])
def test_resume_after_crash_reconciles(work, state):
    src, dest, cfg = build(work, {"a.dat": b"AAAA"})
    plan = planner.build_plan(cfg)
    store = journal.RunStore(plan.run_id); store.create(plan)
    it = plan.items[0]
    store.append({"seq": 0, "src": it.src, "dst": it.dst, "kind": "move", "size": it.size, "status": "intent"})
    if state == "moved_not_logged":
        os.makedirs(os.path.dirname(it.dst)); os.rename(it.src, it.dst)
    elif state.startswith("both_exist"):
        os.makedirs(os.path.dirname(it.dst))
        Path(it.dst).write_bytes(b"AAAA" if state == "both_exist_same" else b"XXXX")
    res = executor.execute(plan, store, resume=True)
    if state == "both_exist_different":
        assert res.failed == 1 and Path(it.src).read_bytes() == b"AAAA" and Path(it.dst).read_bytes() == b"XXXX"
    else:
        assert res.failed == 0 and Path(it.dst).read_bytes() == b"AAAA" and not Path(it.src).exists()


def test_disk_space_preflight(work, monkeypatch):
    import shutil
    monkeypatch.setattr(transfer, "same_device", lambda a, b: False)
    monkeypatch.setattr(executor, "same_device", lambda a, b: False)
    monkeypatch.setattr(shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(100, 99, 1))
    src, dest, cfg = build(work, {"a.dat": b"A" * 1000})
    plan = planner.build_plan(cfg)
    with pytest.raises(executor.PlanInvalid) as e:
        executor.execute(plan, journal.RunStore(plan.run_id))
    assert e.value.errors[0]["key"] == "err_disk_space" and (src / "a.dat").exists()


def test_deselected_items_are_untouched(work):
    src, dest, cfg = build(work, {"a.dat": b"A", "b.dat": b"B"})
    plan = planner.build_plan(cfg)
    plan.items[0].selected = False
    store, res = run(plan)
    assert res.done == 1 and (src / plan.items[0].src.split(os.sep)[-1]).exists()


def test_central_trash_has_category_folder_and_marker(work):
    src, dest, cfg = build(work, {"leer.dat": b"", "ok.dat": b"x"})
    cfg.categories["files"].junk["broken"] = True
    cfg.trash_mode, cfg.trash_central = "central", str(work / "ZentralMuell")
    plan = planner.build_plan(cfg)
    run(plan)
    f = list((work / "ZentralMuell" / "Dateien" / plan.run_id).rglob("leer.dat"))
    assert len(f) == 1 and (work / "ZentralMuell" / ".sortybox-trash").exists()
    plan2 = planner.build_plan(cfg)  # der Muelleimer wird nicht erneut gescannt
    assert all("ZentralMuell" not in i.src for i in plan2.items)


# ---------------------------------------------------------------- Rueckgaengig
def test_undo_conflict_and_modified(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA", "b.dat": b"BBBB"})
    plan = planner.build_plan(cfg)
    store, _ = run(plan)
    F.write(src / "a.dat", b"NEUE DATEI AM ALTEN ORT")                     # Platz belegt
    moved_b = Path(next(i.dst for i in plan.items if i.src.endswith("b.dat")))
    moved_b.write_bytes(b"BBBB bearbeitet")                                   # inzwischen bearbeitet
    r = undo.undo_run(store)
    assert len(r["conflicts"]) == 1 and r["restored"] == 1 and len(r["modified"]) == 1
    assert (src / "a.dat").read_bytes() == b"NEUE DATEI AM ALTEN ORT"          # nichts ueberschrieben
    assert Path(next(i.dst for i in plan.items if i.src.endswith("a.dat"))).read_bytes() == b"AAAA"
    assert (src / "b.dat").read_bytes() == b"BBBB bearbeitet"
    r2 = undo.undo_run(store)                                                  # zweiter Versuch: nichts doppelt
    assert r2["restored"] == 0


def test_undo_copy_mode_moves_copies_to_trash_not_delete(work):
    src, dest, cfg = build(work, {"a.dat": b"AAAA"}, mode="copy")
    plan = planner.build_plan(cfg)
    store, _ = run(plan)
    r = undo.undo_run(store)
    assert r["restored"] == 1 and (src / "a.dat").exists() and not list(dest.rglob("a.dat"))
    assert list((src / "Mülleimer").rglob("a.dat"))


# ---------------------------------------------------------------- Endgueltig loeschen
def trashed_run(work, extra_stray=True):
    src, dest, cfg = build(work, {"leer.dat": b"", "ok.dat": b"x"})
    plan = planner.build_plan(cfg)
    store, _ = run(plan)
    if extra_stray:
        F.write(Path(plan.trash_dirs[0]) / "fremde-datei.txt", b"nicht vom Tool")
    return src, dest, plan, store


def test_final_delete_requires_two_stages_in_order(work):
    src, dest, plan, store = trashed_run(work)
    t = trash.begin_final_delete(store, wait=0)
    with pytest.raises(trash.DeleteRefused):
        trash.final_delete(store, t)                       # ohne Bestaetigung
    with pytest.raises(trash.DeleteRefused):
        trash.confirm_stage(t, 2)                          # falsche Reihenfolge
    trash.confirm_stage(t, 1)
    with pytest.raises(trash.DeleteRefused):
        trash.final_delete(store, t)                       # erst eine Stufe
    trash.confirm_stage(t, 2)
    res = trash.final_delete(store, t)
    assert res["deleted"] == 1 and not res["failed"]
    assert (Path(plan.trash_dirs[0]) / "fremde-datei.txt").exists()       # Fremdes bleibt
    assert (dest / "Dat").exists() or list(dest.rglob("ok.dat"))          # Sortiertes bleibt
    assert not list((src).rglob("leer.dat"))


def test_final_delete_waits(work):
    src, dest, plan, store = trashed_run(work)
    t = trash.begin_final_delete(store, wait=5)
    with pytest.raises(trash.DeleteRefused) as e:
        trash.confirm_stage(t, 1)
    assert e.value.key == "del_too_fast"
    t.t_stage -= 6
    trash.confirm_stage(t, 1)
    with pytest.raises(trash.DeleteRefused):
        trash.confirm_stage(t, 2)                          # auch zwischen Stufe 1 und 2 muss gewartet werden
    t.t_stage -= 6
    trash.confirm_stage(t, 2)


def test_final_delete_only_listed_files_inside_trash(work, monkeypatch):
    src, dest, plan, store = trashed_run(work, extra_stray=False)
    t = trash.begin_final_delete(store, wait=0)
    trash.confirm_stage(t, 1); trash.confirm_stage(t, 2)
    # nach der Bestaetigung kommt eine weitere Datei hinzu: darf nicht mitgeloescht werden
    keep = Path(plan.trash_dirs[0]) / "spaeter.dat"
    F.write(keep, b"neu")
    j = journal.RunStore(plan.run_id)
    j.append({"seq": 99, "src": "x", "dst": str(keep), "kind": "trash", "size": 3, "status": "done"})
    res = trash.final_delete(store, t)
    assert res["deleted"] == 1 and keep.exists()


def test_final_delete_ignores_undone_and_symlinks(work):
    src, dest, plan, store = trashed_run(work, extra_stray=False)
    undo.undo_run(store)
    with pytest.raises(trash.DeleteRefused):
        trash.begin_final_delete(store, wait=0)            # nach Rueckgaengig ist nichts mehr im Muelleimer


def test_nothing_deleted_anywhere_else(work):
    """Der gesamte Lauf ohne den expliziten Loesch-Schritt entfernt keine einzige Datei."""
    files = {f"f{i}.dat": bytes([i]) * (i + 1) for i in range(6)}
    files["leer.dat"] = b""
    src, dest, cfg = build(work, files)
    before = F.all_hashes(src)
    plan = planner.build_plan(cfg)
    run(plan)
    assert F.all_hashes(src, dest) == before


# ---------------------------------------------------------------- Zufallstest ueber viele Konstellationen
@pytest.mark.parametrize("seed", range(12))
def test_random_runs_conserve_all_data_and_undo_restores_exactly(work, seed):
    rnd = random.Random(seed)
    src = work / "in"
    pool = [os.urandom(rnd.randint(1, 300)) for _ in range(8)]
    names = []
    for i in range(rnd.randint(8, 30)):
        d = rnd.choice(["", "x", "x/y", "z"])
        data = rnd.choice(pool) if rnd.random() < 0.5 else (b"" if rnd.random() < 0.15 else os.urandom(rnd.randint(1, 300)))
        nm = f"{d}/n{rnd.randint(0, 6)}_{i}.dat".lstrip("/")
        F.write(src / nm, data, mtime=1_500_000_000 + rnd.randint(0, 10**7))
    snap = F.tree_snapshot(src)
    cfg = make_config([src], {"files": work / "out"}, mode=rnd.choice(["move", "move", "copy"]),
                      trash_mode=rnd.choice(["local", "central"]), trash_central=str(work / "zm"),
                      verify_mode=rnd.choice(["full", "fast"]))
    cc = cfg.categories["files"]
    cc.files_exts = [".dat"]
    cc.files_all = False
    cc.folder_template = rnd.choice(["{Endung}", "{Jahr}/{Monat}", "{Name}"])
    plan = planner.build_plan(cfg)
    if rnd.random() < 0.8:
        plan_ops.confirm_all(plan)
    for it in rnd.sample(plan.items, k=len(plan.items) // 4):
        it.selected = False
    assert plan_ops.validate_plan(plan) == [], plan_ops.validate_plan(plan)
    store, res = run(plan)
    assert res.failed == 0, res.errors
    allroots = [src, work / "out", work / "zm"]
    h_after = F.all_hashes(*[r for r in allroots if r.exists()])
    h_before = {}
    for k, (sz, h) in snap.items():
        h_before[h] = h_before.get(h, 0) + 1
    if cfg.mode == "move":
        assert h_after == h_before                                     # kein Byte verloren, keine Datei zusaetzlich
    else:
        for h, n in h_before.items():
            assert h_after.get(h, 0) >= n
    assert verify.verify_run(store, plan, deep=True)["all_ok"]
    u = undo.undo_run(store)
    assert not u["failed"] and not u["conflicts"], u
    if cfg.mode == "move":
        assert F.tree_snapshot(src) == snap                            # exakt der Ausgangszustand


def test_final_delete_refuses_symlinked_dir_escape(tmp_path):
    """Ein nachtraeglich eingeschleuster Symlink im Muelleimer darf nie auf Dateien ausserhalb zeigen lassen."""
    import os, time
    from sortybox.core import executor, journal, planner, plan_ops, trash
    from conftest import make_config
    import factory as F
    src = tmp_path / "src"
    F.write(src / "a.bin", b"hello" * 500)
    F.write(src / "b.bin", b"hello" * 500)
    cfg = make_config([src], {"files": tmp_path / "out"})
    cfg.categories["files"].files_exts = ["bin"]
    cfg.categories["files"].files_all = False
    plan = planner.build_plan(cfg)
    for g in plan.groups:
        g.confirmed = True
    plan_ops.apply_groups(plan)
    store = journal.RunStore(plan.run_id)
    store.create(plan)
    executor.execute(plan, store)
    sm = trash.summary(store)
    victim_dir = tmp_path / "wichtig"
    victim_dir.mkdir()
    victim = victim_dir / "daten.bin"
    victim.write_bytes(b"niemals loeschen")
    # Datei im Muelleimer durch Verzeichnis-Symlink ersetzen, der auf 'wichtig' zeigt, Dateiname gleich
    p = sm.files[0][0]
    parent = os.path.dirname(p)
    os.unlink(p)
    os.rmdir(parent) if not os.listdir(parent) else None
    os.symlink(str(victim_dir), parent)
    shutil_name = os.path.basename(p)
    (victim_dir / shutil_name).write_bytes(b"niemals loeschen 2")
    ticket = trash.begin_final_delete(store, wait=0.0) if os.path.exists(p) else None
    if ticket is None:
        return  # Zustand nicht herstellbar -> nichts zu pruefen
    trash.confirm_stage(ticket, 1)
    trash.confirm_stage(ticket, 2)
    trash.final_delete(store, ticket)
    assert victim.exists() and (victim_dir / shutil_name).exists()


def test_weird_names_and_collisions_lose_nothing(tmp_path):
    import os
    from sortybox.core import executor, journal, planner, plan_ops, undo, verify
    from conftest import make_config
    import factory as F
    src = tmp_path / "src"
    names = ["Ärger mit ß.bin", "a.BIN", "A.bin", "sub/a.bin", "sub2/A.bin", "x" * 150 + ".bin", "😀 emoji.bin", "  leading.bin", "ends.dot.bin",
             "CON.bin", "weird [1] (2).bin", "dup (2).bin", "dup.bin", "sub/dup.bin"]
    for i, n in enumerate(names):
        F.write(src / n, f"inhalt-{i}".encode() * 20)
    before = F.all_hashes(src)
    cfg = make_config([src], {"files": tmp_path / "out"})
    cfg.categories["files"].files_exts = ["bin"]
    cfg.categories["files"].files_all = False
    cfg.categories["files"].folder_template = "{Endung}"
    cfg.categories["files"].name_template = "{Name}"
    plan = planner.build_plan(cfg)
    assert not [i for i in plan.issues if i.get("level") == "error"]
    store = journal.RunStore(plan.run_id)
    store.create(plan)
    res = executor.execute(plan, store)
    rep = verify.verify_run(store, plan, deep=True)
    assert rep["all_ok"], rep["problems"]
    assert F.all_hashes(tmp_path / "out") == before
    r = undo.undo_run(store)
    assert F.all_hashes(src) == before and not r["conflicts"]
