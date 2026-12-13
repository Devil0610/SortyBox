"""Einen Lauf rueckgaengig machen: alles zurueck an den Ursprungsort. Nichts wird geloescht oder ueberschrieben."""
from __future__ import annotations

import os
import threading

from .config import Config, trash_base
from .hashing import Cancelled
from .journal import RunStore
from .models import TRASH_CATEGORY_DIR, Plan
from .safety import key, lp, unique_name
from .transfer import TransferError, transfer


def _copy_undo_target(plan: Plan, cfg: Config, src: str, root: str, cat: str, dst: str) -> str:
    """Kopien, die zurueckgenommen werden, wandern in den Muelleimer (Ordner <Lauf>-rueckgaengig)."""
    base = trash_base(cfg, root, cat)
    rel = os.path.basename(dst)
    return os.path.join(base, plan.run_id + "-rueckgaengig", rel)


def _restore_unit_shells(plan: Plan) -> None:
    """Ganze Ordner: leere Unterordner am alten Platz wieder anlegen, leere Huellen am Ziel entfernen (nur rmdir, nie Inhalt)."""
    from .executor import _rmdir_empty_tree
    for u in plan.units:
        src, dst = u["src"], u["dst"]
        try:
            if os.path.isdir(lp(src)):
                for rel in u.get("empty", []):
                    os.makedirs(lp(os.path.join(src, rel)), exist_ok=True)
            if os.path.isdir(lp(dst)):
                _rmdir_empty_tree(dst)
        except OSError:
            pass


def undo_run(store: RunStore, cancel: threading.Event | None = None, progress=None) -> dict:
    plan = store.load_plan()
    cfg = Config.from_dict(plan.config)
    state = store.state()
    already = store.state(undo=True)
    items = plan.items
    result = {"restored": 0, "skipped": 0, "conflicts": [], "failed": [], "modified": []}
    todo = [s for s in sorted(state, reverse=True) if state[s].get("status") == "done"]
    taken: set[str] = set()
    for n, seq in enumerate(todo, 1):
        if cancel is not None and cancel.is_set():
            result["cancelled"] = True
            break
        if already.get(seq, {}).get("status") == "done":
            result["skipped"] += 1
            continue
        e, it = state[seq], items[seq]
        kind = e.get("kind") or it.action
        cur, orig = e["dst"], e["src"]
        if not os.path.isfile(lp(cur)):
            result["failed"].append({"key": "undo_missing", "args": {"path": cur}})
            store.append({"seq": seq, "status": "failed", "error": "undo_missing"}, undo=True)
            continue
        verify = plan.verify_mode == "full"
        try:
            if kind == "copy":
                target = _copy_undo_target(plan, cfg, orig, it.root, it.category, cur)
                d, fn = os.path.split(target)
                target = os.path.join(d, unique_name(d, fn, taken))
                taken.add(key(target))
                transfer(cur, target, "trash", verify=verify, cancel=cancel)
                store.append({"seq": seq, "status": "done", "from": cur, "to": target}, undo=True)
            else:
                if os.path.lexists(lp(orig)):
                    result["conflicts"].append({"key": "undo_conflict", "args": {"path": orig}})
                    store.append({"seq": seq, "status": "failed", "error": "undo_conflict"}, undo=True)
                    continue
                if e.get("sha256") and verify:
                    from .hashing import sha256_file
                    if sha256_file(cur) != e["sha256"]:
                        result["modified"].append({"key": "undo_modified", "args": {"path": cur}})
                transfer(cur, orig, "move", verify=verify, cancel=cancel)
                store.append({"seq": seq, "status": "done", "from": cur, "to": orig}, undo=True)
            result["restored"] += 1
        except Cancelled:
            result["cancelled"] = True
            break
        except (TransferError, OSError) as ex:
            k = ex.key if isinstance(ex, TransferError) else "err_os"
            result["failed"].append({"key": k, "args": {"path": cur, "detail": str(ex)}})
            store.append({"seq": seq, "status": "failed", "error": k, "detail": str(ex)}, undo=True)
        if progress:
            progress(n, len(todo), cur)
    if not result.get("cancelled") and plan.units:
        _restore_unit_shells(plan)
    left = sum(1 for s in todo if store.state(undo=True).get(s, {}).get("status") != "done")
    store.set_meta(undo_status="complete" if left == 0 else "partial", undone_at=__import__("time").time())
    return result
