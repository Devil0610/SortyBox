"""Muelleimer: ansehen und - nur nach Test-Hinweis und zwei Bestaetigungen - endgueltig leeren.

Geloescht werden ausschliesslich Dateien, die im Laufprotokoll als 'in den Muelleimer gelegt' stehen UND innerhalb
der Muelleimer-Ordner dieses Laufs liegen. Alles andere bleibt unangetastet."""
from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass, field

from .journal import RunStore
from .safety import is_within, key, lp


class DeleteRefused(Exception):
    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


@dataclass
class TrashSummary:
    run_id: str
    files: list[tuple[str, int]] = field(default_factory=list)   # (Pfad, Groesse)
    total_size: int = 0
    trash_dirs: list[str] = field(default_factory=list)
    oldest_ts: float | None = None


def _trash_dirs(store: RunStore) -> list[str]:
    plan = store.load_plan()
    dirs = list(plan.trash_dirs)
    # Kopien, die zurueckgenommen wurden, liegen in <Basis>/<Lauf>-rueckgaengig
    for e in store.entries(undo=True):
        t = e.get("to")
        if t:
            for d in plan.trash_dirs:
                alt = os.path.join(os.path.dirname(d), plan.run_id + "-rueckgaengig")
                if is_within(t, alt) and alt not in dirs:
                    dirs.append(alt)
    return dirs


def summary(store: RunStore) -> TrashSummary:
    plan = store.load_plan()
    dirs = _trash_dirs(store)
    state, undone = store.state(), store.state(undo=True)
    s = TrashSummary(run_id=plan.run_id, trash_dirs=dirs)
    paths: dict[str, int] = {}
    ts: list[float] = []
    for seq, e in state.items():
        if e.get("status") != "done" or e.get("kind") != "trash":
            continue
        if undone.get(seq, {}).get("status") == "done":
            continue
        paths[e["dst"]] = e.get("size", 0)
        ts.append(e.get("ts", 0))
    for seq, e in undone.items():
        if e.get("status") == "done" and e.get("to") and plan.items[seq].action == "copy":
            paths[e["to"]] = plan.items[seq].size
            ts.append(e.get("ts", 0))
    for p, sz in sorted(paths.items()):
        if os.path.isfile(lp(p)) and not os.path.islink(lp(p)) and any(is_within(p, d) for d in dirs):
            s.files.append((p, sz))
            s.total_size += sz
    s.oldest_ts = min(ts) if ts else None
    return s


@dataclass
class DeleteTicket:
    run_id: str
    nonce: str
    summary: TrashSummary
    wait: float
    t_begin: float
    stage: int = 0
    t_stage: float = 0.0


def begin_final_delete(store: RunStore, wait: float = 5.0) -> DeleteTicket:
    sm = summary(store)
    if not sm.files:
        raise DeleteRefused("del_nothing")
    now = time.monotonic()
    return DeleteTicket(run_id=sm.run_id, nonce=secrets.token_hex(8), summary=sm, wait=wait, t_begin=now, t_stage=now)


def confirm_stage(ticket: DeleteTicket, stage: int) -> None:
    """Stufe 1 und 2 muessen nacheinander bestaetigt werden; vor jeder Bestaetigung muss 'wait' Sekunden vergangen sein."""
    if stage != ticket.stage + 1 or stage not in (1, 2):
        raise DeleteRefused("del_wrong_order")
    if time.monotonic() - ticket.t_stage < ticket.wait:
        raise DeleteRefused("del_too_fast")
    ticket.stage = stage
    ticket.t_stage = time.monotonic()


def _clean_inside(p: str, d: str) -> bool:
    """p liegt in d, und weder d noch ein Ordner dazwischen ist ein Symlink (sonst koennte ein Link nach aussen fuehren)."""
    if not is_within(p, d):
        return False
    cur = os.path.abspath(os.path.dirname(p))
    top = os.path.abspath(d)
    while True:
        if os.path.islink(lp(cur)):
            return False
        if key(cur) == key(top) or len(cur) <= len(top):
            return True
        nxt = os.path.dirname(cur)
        if nxt == cur:
            return False
        cur = nxt


def final_delete(store: RunStore, ticket: DeleteTicket, progress=None) -> dict:
    if ticket.stage != 2 or ticket.run_id != store.run_id:
        raise DeleteRefused("del_not_confirmed")
    # Stand neu pruefen: nur, was jetzt noch zur Liste gehoert
    sm = summary(store)
    listed = {p for p, _ in ticket.summary.files}
    res = {"deleted": 0, "bytes": 0, "failed": [], "leftover_dirs": [], "not_in_list": 0}
    for n, (p, sz) in enumerate(sm.files, 1):
        if p not in listed:
            res["not_in_list"] += 1  # ist erst nach der Bestaetigung hinzugekommen: nicht anfassen
            continue
        if (not any(_clean_inside(p, d) for d in sm.trash_dirs)
                or os.path.islink(lp(p)) or not os.path.isfile(lp(p))):
            res["failed"].append({"key": "del_refused_path", "args": {"path": p}})
            continue
        try:
            os.unlink(lp(p))
            res["deleted"] += 1
            res["bytes"] += sz
        except OSError as e:
            res["failed"].append({"key": "err_os", "args": {"path": p, "detail": str(e)}})
        if progress:
            progress(n, len(sm.files), p)
    # leere Ordner im Muelleimer dieses Laufs entfernen (nur wirklich leere, nie mit Inhalt)
    for d in sm.trash_dirs:
        for dirpath, dirnames, filenames in os.walk(lp(d), topdown=False):
            try:
                if not os.listdir(dirpath):
                    os.rmdir(dirpath)
            except OSError:
                pass
        if os.path.isdir(lp(d)):
            res["leftover_dirs"].append(d)
    store.set_meta(trash_deleted_at=time.time(), trash_deleted=res["deleted"])
    return res
