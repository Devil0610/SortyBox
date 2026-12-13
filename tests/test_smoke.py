from pathlib import Path

from conftest import make_config
import factory as F

from sortybox.core import executor, journal, plan_ops, planner, trash, undo, verify


def test_end_to_end_images(work):
    src = work / "in"
    dest = work / "out"
    F.make_image(src / "a.jpg", seed=1, exif={"make": "Canon", "model": "EOS 80D", "date": "2019:07:04 12:00:00"})
    F.make_image(src / "sub" / "b.jpg", seed=2)
    F.write(src / "leer.jpg", b"")
    before = F.all_hashes(src)
    cfg = make_config([src], {"images": dest})
    plan = planner.build_plan(cfg)
    st = plan.stats()
    assert st["move"] == 2 and st["trash"] == 1, st
    assert not [i for i in plan.issues if i.get("level") == "error"], plan.issues
    store = journal.RunStore(plan.run_id)
    store.create(plan)
    res = executor.execute(plan, store)
    assert res.failed == 0 and res.done == 3
    assert (dest / "2019" / "07" / "a.jpg").exists()
    rep = verify.verify_run(store, plan)
    assert rep["all_ok"], rep
    assert F.all_hashes(src, dest) == before
    u = undo.undo_run(store)
    assert u["restored"] == 3 and not u["conflicts"] and not u["failed"]
    assert F.all_hashes(src, dest) == before
    assert (src / "a.jpg").exists() and (src / "sub" / "b.jpg").exists() and (src / "leer.jpg").exists()
