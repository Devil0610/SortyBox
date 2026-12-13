"""Plan ausfuehren. Fehler bei einer Datei stoppen nie den ganzen Lauf; Abbrechen/Pausieren/Fortsetzen moeglich."""
from __future__ import annotations

import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from . import plan_ops
from .hashing import Cancelled, sha256_file
from .journal import RunStore
from .models import Plan
from .safety import PART_SUFFIX, TRASH_MARKER, is_within, lp
from .transfer import TransferError, nearest_existing, same_device, transfer

MTIME_TOLERANCE = 2.0  # Sekunden (FAT/exFAT speichern nur auf 2 s genau)


class PlanInvalid(Exception):
    def __init__(self, errors: list[dict]):
        super().__init__("; ".join(e["key"] for e in errors))
        self.errors = errors


@dataclass
class RunResult:
    status: str = "finished"                  # finished | finished_with_errors | cancelled
    done: int = 0
    failed: int = 0
    skipped: int = 0
    bytes_done: int = 0
    errors: list[dict] = field(default_factory=list)


def _selected(plan: Plan) -> list[tuple[int, object]]:
    return [(i, it) for i, it in enumerate(plan.items) if it.selected and it.action in ("move", "copy", "trash")]


def preflight(plan: Plan) -> list[dict]:
    """Platz auf den Ziellaufwerken pruefen (nur, wo wirklich kopiert wird)."""
    need: dict[int, int] = {}
    anchor: dict[int, str] = {}
    for _, it in _selected(plan):
        ddir = os.path.dirname(it.dst)
        if it.action == "copy" or not same_device(it.src, ddir):
            try:
                dev = os.stat(lp(nearest_existing(ddir))).st_dev
            except OSError:
                continue
            need[dev] = need.get(dev, 0) + it.size
            anchor[dev] = nearest_existing(ddir)
    errs: list[dict] = []
    for dev, n in need.items():
        try:
            free = shutil.disk_usage(anchor[dev]).free
        except OSError:
            continue
        if n * 1.01 + 10 * 1024 * 1024 > free:
            errs.append({"key": "err_disk_space", "args": {"path": anchor[dev], "need": n, "free": free}})
    return errs


def _ensure_markers(plan: Plan) -> None:
    """Jeder Muelleimer bekommt eine Markierungsdatei, damit er nie wieder mitsortiert wird."""
    dirs: set[str] = set()
    for _, it in _selected(plan):
        if it.action != "trash":
            continue
        for t in plan.trash_dirs:
            if is_within(it.dst, t):
                dirs.add(os.path.dirname(os.path.dirname(t)))  # <...>/Mülleimer bzw. zentraler Ordner
                break
    for d in dirs:
        os.makedirs(lp(d), exist_ok=True)
        m = os.path.join(d, TRASH_MARKER)
        if not os.path.exists(lp(m)):
            with open(lp(m), "w", encoding="utf-8") as f:
                f.write("SortyBox-Muelleimer. Hier liegt Aussortiertes. Erst testen, dann loeschen.\n")


def _reconcile(plan_item, kind: str, rec: dict, verify: bool) -> tuple[str, dict]:
    """Zustand nach einem Absturz klaeren: ('redo'|'done'|'failed', Daten)."""
    src, dst = plan_item.src, plan_item.dst
    se, de = os.path.lexists(lp(src)), os.path.lexists(lp(dst))
    tmp = dst + PART_SUFFIX
    if os.path.lexists(lp(tmp)):
        try:
            os.unlink(lp(tmp))
        except OSError:
            pass
    if se and not de:
        return "redo", {}
    if de and not se:
        if os.path.getsize(lp(dst)) == plan_item.size:
            return "done", {"size": plan_item.size, "sha256": rec.get("sha256"), "method": "resumed"}
        return "failed", {"error": "err_integrity", "detail": "size after resume"}
    if de and se:
        if os.path.getsize(lp(dst)) != os.path.getsize(lp(src)):
            return "failed", {"error": "err_exists", "detail": "dst exists with other size"}
        if kind == "copy":
            return "done", {"size": plan_item.size, "sha256": rec.get("sha256"), "method": "resumed"}
        if sha256_file(src) == sha256_file(dst):  # Verschieben war fast fertig: nur das Original fehlt noch zu entfernen
            try:
                os.unlink(lp(src))
            except OSError as e:
                return "failed", {"error": "err_partial", "detail": str(e)}
            return "done", {"size": plan_item.size, "sha256": None, "method": "resumed"}
        return "failed", {"error": "err_integrity", "detail": "different content"}
    return "failed", {"error": "err_not_file", "detail": "both missing"}


def _rmdir_empty_tree(top: str) -> int:
    """Entfernt leere Ordner unterhalb von top (und top selbst, wenn dann leer). Dateien werden nie angefasst:
    os.rmdir scheitert bei jedem Ordner, in dem noch etwas liegt."""
    removed = 0
    for cur, dirs, _files in os.walk(lp(top), topdown=False, followlinks=False):
        for d in dirs:
            p = os.path.join(cur, d)
            if os.path.islink(p):
                continue
            try:
                os.rmdir(p)
                removed += 1
            except OSError:
                pass
    try:
        os.rmdir(lp(top))
        removed += 1
    except OSError:
        pass
    return removed


def finish_units(plan: Plan) -> None:
    """Nach dem Uebertragen ganzer Ordner: leere Unterordner im Ziel nachbilden, im Quellordner Leeres aufraeumen."""
    cleanup = bool((plan.config.get("folder") or {}).get("cleanup_empty", True)) and plan.mode == "move"
    for u in plan.units:
        src, dst = u["src"], u["dst"]
        try:
            if os.path.isdir(lp(dst)):
                for rel in u.get("empty", []):
                    os.makedirs(lp(os.path.join(dst, rel)), exist_ok=True)
            if cleanup and os.path.isdir(lp(src)):
                _rmdir_empty_tree(src)
        except OSError:
            pass


def execute(plan: Plan, store: RunStore, progress: Callable[[int, int, int, str], None] | None = None,
            pause: threading.Event | None = None, cancel: threading.Event | None = None,
            resume: bool = False, fault_map: dict[int, str] | None = None) -> RunResult:
    """pause.is_set() heisst: pausiert. cancel.is_set() heisst: abbrechen (laufende Datei wird sauber zurueckgerollt)."""
    errs = plan_ops.validate_plan(plan, check_disk=not resume)
    if resume:
        errs = [e for e in errs if e["key"] not in ("plan_dst_exists", "plan_src_missing")]
    if errs:
        raise PlanInvalid(errs)
    pf = preflight(plan)
    if pf:
        raise PlanInvalid(pf)
    res = RunResult()
    work = _selected(plan)
    total = len(work)
    verify = plan.verify_mode == "full"
    store.set_meta(status="running", total=total)
    if not resume:
        store.save_plan(plan)
    state = store.state() if resume else {}
    _ensure_markers(plan)
    n = 0
    for seq, it in work:
        if cancel is not None and cancel.is_set():
            res.status = "cancelled"
            break
        while pause is not None and pause.is_set():
            if cancel is not None and cancel.is_set():
                break
            time.sleep(0.2)
        if cancel is not None and cancel.is_set():
            res.status = "cancelled"
            break
        n += 1
        prev = state.get(seq)
        if prev and prev.get("status") == "done":
            res.done += 1
            res.bytes_done += it.size
            continue
        if prev and prev.get("status") == "intent":
            verdict, data = _reconcile(it, it.action, prev, verify)
            if verdict == "done":
                store.append({"seq": seq, "status": "done", **data})
                res.done += 1
                res.bytes_done += it.size
                continue
            if verdict == "failed":
                store.append({"seq": seq, "status": "failed", **data})
                res.failed += 1
                res.errors.append({"key": data.get("error", "err_os"), "args": {"path": it.src, "detail": data.get("detail", "")}})
                continue
        # Vorpruefung: hat sich die Datei seit dem Plan geaendert?
        try:
            st = os.stat(lp(it.src))
            if not os.path.isfile(lp(it.src)) or os.path.islink(lp(it.src)):
                raise TransferError("err_not_file", it.src)
            if st.st_size != it.size or abs(st.st_mtime - it.mtime) > MTIME_TOLERANCE:
                raise TransferError("err_changed", "changed since plan")
        except (OSError, TransferError) as e:
            key = e.key if isinstance(e, TransferError) else "err_not_file"
            store.append({"seq": seq, "src": it.src, "dst": it.dst, "kind": it.action, "status": "failed", "error": key})
            res.failed += 1
            res.errors.append({"key": key, "args": {"path": it.src, "detail": str(e)}})
            continue
        store.append({"seq": seq, "src": it.src, "dst": it.dst, "kind": it.action, "size": it.size, "status": "intent"})
        try:
            r = transfer(it.src, it.dst, it.action, verify=verify, cancel=cancel, fault=(fault_map or {}).get(seq))
            store.append({"seq": seq, "status": "done", **r})
            res.done += 1
            res.bytes_done += r["size"]
        except Cancelled:
            store.append({"seq": seq, "status": "cancelled"})
            res.status = "cancelled"
            break
        except TransferError as e:
            store.append({"seq": seq, "status": "failed", "error": e.key, "detail": e.detail})
            res.failed += 1
            res.errors.append({"key": e.key, "args": {"path": it.src, "detail": e.detail}})
        except OSError as e:
            store.append({"seq": seq, "status": "failed", "error": "err_os", "detail": str(e)})
            res.failed += 1
            res.errors.append({"key": "err_os", "args": {"path": it.src, "detail": str(e)}})
        if progress:
            progress(n, total, res.bytes_done, it.src)
    if res.status != "cancelled" and plan.units:
        finish_units(plan)
    res.skipped = sum(1 for it in plan.items if not (it.selected and it.action in ("move", "copy", "trash")))
    if res.status != "cancelled":
        res.status = "finished_with_errors" if res.failed else "finished"
    store.set_meta(status=res.status, done=res.done, failed=res.failed, skipped=res.skipped)
    return res
