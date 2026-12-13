"""Pruefbericht nach jedem Lauf: stimmt wirklich alles? Nichts darf verloren gehen."""
from __future__ import annotations

import os
import time

from .hashing import sha256_file
from .journal import RunStore
from .models import Plan
from .safety import lp


def verify_run(store: RunStore, plan: Plan | None = None, deep: bool = False) -> dict:
    plan = plan or store.load_plan()
    state = store.state()
    undone = store.state(undo=True)
    trash_emptied = bool(store.meta().get("trash_deleted_at"))
    problems: list[dict] = []
    counts = {"planned": 0, "done": 0, "failed": 0, "missing_entry": 0, "ok": 0}
    for seq, it in enumerate(plan.items):
        if not (it.selected and it.action in ("move", "copy", "trash")):
            continue
        counts["planned"] += 1
        e = state.get(seq)
        if e is None:
            counts["missing_entry"] += 1
            problems.append({"key": "vr_not_processed", "args": {"path": it.src}})
            continue
        if e.get("status") == "failed":
            counts["failed"] += 1
            problems.append({"key": "vr_failed", "args": {"path": it.src, "error": e.get("error", ""), "detail": e.get("detail", "")}})
            continue
        if e.get("status") != "done":
            counts["failed"] += 1
            problems.append({"key": "vr_unfinished", "args": {"path": it.src}})
            continue
        counts["done"] += 1
        if undone.get(seq, {}).get("status") == "done":
            counts["ok"] += 1  # inzwischen zurueckgeholt, das ist in Ordnung
            continue
        dst, src = e.get("dst") or it.dst, e.get("src") or it.src
        if it.action == "trash" and trash_emptied and not os.path.lexists(lp(dst)) and not os.path.lexists(lp(src)):
            counts["ok"] += 1  # bewusst endgueltig geloescht (nach Test-Hinweis und zwei Abfragen)
            continue
        ok = True
        if not os.path.isfile(lp(dst)):
            problems.append({"key": "vr_dst_missing", "args": {"path": dst}})
            ok = False
        else:
            if os.path.getsize(lp(dst)) != e.get("size", it.size):
                problems.append({"key": "vr_size_differs", "args": {"path": dst}})
                ok = False
            elif deep and e.get("sha256"):
                if sha256_file(dst) != e["sha256"]:
                    problems.append({"key": "vr_hash_differs", "args": {"path": dst}})
                    ok = False
        if it.action in ("move", "trash") and os.path.lexists(lp(src)):
            problems.append({"key": "vr_src_still_there", "args": {"path": src}})
            ok = False
        if it.action == "copy" and not os.path.isfile(lp(src)):
            problems.append({"key": "vr_src_gone_after_copy", "args": {"path": src}})
            ok = False
        if ok:
            counts["ok"] += 1
    rep = {"run_id": plan.run_id, "checked_at": time.time(), "deep": deep, "counts": counts,
           "problems": problems, "all_ok": not problems and counts["ok"] == counts["planned"]}
    try:
        import json
        tmp = store.report_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(rep, ensure_ascii=False), "utf-8")
        tmp.replace(store.report_file)
    except OSError:
        pass
    return rep
