"""Plan nachtraeglich aendern (Duplikat-Gruppen bestaetigen, Behalte-Datei waehlen) und auf Fehler pruefen."""
from __future__ import annotations

import os

from .models import Plan, PlanItem
from .safety import IS_MAC, IS_WIN, is_within, key, lp, protected_reason

ACTIONS = ("move", "copy", "trash", "skip")


def apply_groups(plan: Plan) -> None:
    """Berechnet Aktion/Ziel aller Dateien neu aus dem Grundzustand und dem Stand der Gruppen.
    Unbestaetigte Gruppen aendern nichts: es wird niemand in den Muelleimer gelegt."""
    dead: dict[str, tuple[int, str]] = {}
    for g in plan.groups:
        if not g.confirmed:
            continue
        if g.kind == "exact":
            for m in g.members:
                if m != g.keeper:
                    dead.setdefault(m, (g.id, "dup_exact"))
        else:
            for rep in g.members:
                if rep != g.keeper:
                    for t in g.expands.get(rep, [rep]):
                        dead.setdefault(t, (g.id, "dup_similar"))
    for it in plan.items:
        if it.fixed:
            continue
        hit = dead.get(it.src)
        if hit:
            gid, why = hit
            g = next(x for x in plan.groups if x.id == gid)
            if plan.mode == "copy":
                it.action, it.dst = "skip", ""
                it.reason, it.reason_args = "dup_not_copied", {"keeper": g.keeper}
            else:
                it.action, it.dst = "trash", it.trash_dst
                it.reason, it.reason_args = why, {"keeper": g.keeper}
        else:
            it.action = it.sort_action
            it.dst = it.sort_dst if it.sort_action in ("move", "copy") else ""
            it.reason, it.reason_args = it.sort_reason, dict(it.sort_reason_args)


def set_keeper(plan: Plan, gid: int, path: str) -> None:
    g = next(x for x in plan.groups if x.id == gid)
    if path not in g.members:
        raise ValueError("keeper not in group")
    g.keeper = path
    apply_groups(plan)


def confirm_group(plan: Plan, gid: int, confirmed: bool = True) -> None:
    next(x for x in plan.groups if x.id == gid).confirmed = confirmed
    apply_groups(plan)


def confirm_all(plan: Plan, confirmed: bool = True, kind: str | None = None) -> None:
    for g in plan.groups:
        if kind is None or g.kind == kind:
            g.confirmed = confirmed
    apply_groups(plan)


def validate_plan(plan: Plan, check_disk: bool = True) -> list[dict]:
    """Letzte Sicherheitspruefung. Jede Meldung ist ein Fehler, der das Ausfuehren verhindert."""
    errs: list[dict] = []
    seen_src: set[str] = set()
    seen_dst: dict[str, str] = {}
    by_src = {i.src: i for i in plan.items}
    trash_roots = [key(t) for t in plan.trash_dirs]
    for it in plan.items:
        k = os.path.normcase(os.path.abspath(it.src))   # exakt: Linux kennt A.bin und a.BIN als zwei Dateien
        if k in seen_src:
            errs.append({"key": "plan_dup_src", "args": {"path": it.src}})
        seen_src.add(k)
        if it.action not in ACTIONS:
            errs.append({"key": "plan_bad_action", "args": {"path": it.src}})
            continue
        if it.action == "skip" or not it.selected:
            continue
        if protected_reason(it.src):
            errs.append({"key": "plan_protected", "args": {"path": it.src}})
        if not it.dst:
            errs.append({"key": "plan_no_dst", "args": {"path": it.src}})
            continue
        dk = key(it.dst)
        same = os.path.normcase(os.path.abspath(it.dst)) == k or ((IS_WIN or IS_MAC) and dk == key(it.src))   # Windows/macOS: Gross/Klein = dieselbe Datei
        if same:
            errs.append({"key": "plan_same_path", "args": {"path": it.src}})
        if dk in seen_dst:
            errs.append({"key": "plan_dst_twice", "args": {"path": it.dst, "other": seen_dst[dk]}})
        seen_dst[dk] = it.src
        if protected_reason(it.dst):
            errs.append({"key": "plan_dst_protected", "args": {"path": it.dst}})
        if it.action == "trash" and not any(is_within(it.dst, t) for t in plan.trash_dirs):
            errs.append({"key": "plan_trash_outside", "args": {"path": it.dst}})
        if it.action in ("move", "copy") and any(is_within(it.dst, t) for t in plan.trash_dirs):
            errs.append({"key": "plan_sort_into_trash", "args": {"path": it.dst}})
        if check_disk:
            if os.path.lexists(lp(it.dst)):
                errs.append({"key": "plan_dst_exists", "args": {"path": it.dst}})
            if not os.path.isfile(lp(it.src)) or os.path.islink(lp(it.src)):
                errs.append({"key": "plan_src_missing", "args": {"path": it.src}})
    # Gruppen-Regeln
    def removed(path: str) -> bool:
        it = by_src.get(path)
        return bool(it and it.action == "trash" and it.selected)

    killed_by_similar: set[str] = set()
    for g in plan.groups:
        if g.keeper not in g.members:
            errs.append({"key": "plan_keeper_not_member", "args": {"group": g.id}})
            continue
        if g.kind == "similar" and g.confirmed:
            for rep in g.members:
                if rep != g.keeper:
                    killed_by_similar.update(g.expands.get(rep, [rep]))
    if plan.mode == "move":
        for g in plan.groups:
            if g.keeper not in g.members:
                continue
            if g.kind == "similar":
                for t in g.expands.get(g.keeper, [g.keeper]):
                    if t == g.keeper and removed(t):
                        errs.append({"key": "plan_keeper_removed", "args": {"path": t, "group": g.id}})
            else:
                if all(removed(m) for m in g.members) and not any(m in killed_by_similar for m in g.members):
                    errs.append({"key": "plan_all_removed", "args": {"group": g.id}})
    return errs
