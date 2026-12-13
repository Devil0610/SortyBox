"""Plan erstellen. Verschiebt NICHTS - liest nur."""
from __future__ import annotations

import os
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Callable

from .. import paths
from . import duplicates as D
from . import plan_ops
from . import rules as R
from . import templates as T
from .aliases import load_aliases
from .categories import category_of, normalize_ext_list
from .config import Config, ConfigError, file_dest, folder_dest, rules_of, trash_base, validate_config
from .hashing import Cancelled
from .meta import enrich, norm_alias
from .models import CATEGORIES, DupGroup, FileRec, Plan, PlanItem
from .folders import find_units
from .musicbrainz import YearLookup
from .safety import is_within, key, lp, norm, safe_component, unique_name
from .scanner import dedupe_roots, scan

Progress = Callable[[str, int, int, str], None]


def new_run_id() -> str:
    base = datetime.now().strftime("%Y%m%d-%H%M%S")
    rid, n = base, 1
    while (paths.runs_dir() / rid).exists():
        n += 1
        rid = f"{base}-{n}"
    return rid


def _view(rec: FileRec) -> dict:
    m = rec.meta
    out = {}
    for k in ("year", "camera", "ort", "image_type", "width", "height", "blur_score", "brightness", "duration", "bitrate",
              "artist", "album", "title", "song_year", "video_type", "resolution_class", "form_type", "program", "version",
              "date_source", "meta_error"):
        v = m.get(k)
        if v is not None:
            out[k] = round(v, 1) if isinstance(v, float) else v
    if rec.broken:
        out["broken"] = rec.broken_reason or True
    return out


def _music_prepass(recs: list[FileRec], lang: str, mb: YearLookup | None, progress: Progress | None,
                   cancel: threading.Event | None) -> None:
    L = T.LABELS.get(lang, T.LABELS["de"])
    if mb is not None:
        todo = [r for r in recs if not r.meta.get("song_year") and r.meta.get("artist") and r.meta.get("title")]
        for i, r in enumerate(todo, 1):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            y = mb.year(r.meta["artist"], r.meta["title"])
            if y:
                r.meta["song_year"], r.meta["year"] = y, y
                r.meta["date_source"] = "musicbrainz"
            if progress:
                progress("musicbrainz", i, len(todo), r.name)
        mb.save()
    albums: dict[tuple[str, str], list[FileRec]] = defaultdict(list)
    for r in recs:
        m = r.meta
        if m.get("is_va"):
            m["v_artist"] = L["va"]
            if m.get("album"):
                albums[("\0va", norm_alias(m["album"]))].append(r)
        elif m.get("artist") and m.get("album"):
            albums[(norm_alias(m["artist"]), norm_alias(m["album"]))].append(r)
    for k, rs in albums.items():
        years = [r.meta["song_year"] for r in rs if r.meta.get("song_year")]
        if not years:
            continue
        if k[0] == "\0va":
            y = max(years)  # Sampler: neuestes Lied bestimmt das Jahr, das Songjahr steht im Dateinamen
        else:
            c = Counter(years)
            top = max(c.values())
            y = max(v for v, n in c.items() if n == top)
        for r in rs:
            r.meta["v_year"] = y


def build_plan(config: Config, progress: Progress | None = None, cancel: threading.Event | None = None,
               mb: YearLookup | None = None, aliases: dict[str, str] | None = None) -> Plan:
    errors = validate_config(config)
    if errors:
        raise ConfigError(errors)
    cfg = config
    lang = cfg.lang
    enabled = set(cfg.active_categories())
    folder_kinds = cfg.active_folder_kinds()
    roots, issues = dedupe_roots([norm(s) for s in cfg.sources if s.strip()])
    issues = [dict(i, level="warn") for i in issues]
    files_exts: set[str] = set()
    files_all = False
    if "files" in enabled:
        fcat = cfg.categories["files"]
        files_all = bool(fcat.files_all)
        if not files_all:
            files_exts = set(normalize_ext_list(fcat.files_exts))
            from .categories import _BY_EXT
            for e in sorted(files_exts & set(_BY_EXT)):
                issues.append({"key": "issue_ext_in_other_category", "args": {"ext": e}, "level": "warn"})
            files_exts -= set(_BY_EXT)
    dest_roots = {c: norm(file_dest(cfg, c)) for c in enabled}
    folder_dests = {k: norm(folder_dest(cfg, k)) for k in folder_kinds}
    # Zielordner innerhalb einer Quelle werden nicht erneut gescannt; ist das Ziel die Quelle selbst, wird an Ort und Stelle sortiert
    exclude = [d for d in list(dest_roots.values()) + list(folder_dests.values()) if not any(key(d) == key(r) for r in roots)]
    if cfg.trash_mode == "central":
        exclude.append(norm(cfg.trash_central))
    run_id = new_run_id()
    plan = Plan(run_id=run_id, mode=cfg.mode, verify_mode=cfg.verify_mode, created=time.time(), config=cfg.to_dict())

    def prog(stage: str, a: int, b: int, d: str = ""):
        if progress:
            progress(stage, a, b, d)

    # ---- Ganze Ordner zuerst: ihre Dateien werden nicht noch einmal einzeln sortiert
    units = []
    if folder_kinds:
        found, fu_issues = find_units(roots, cfg.folder, folder_kinds, exclude, progress=lambda n, p: prog("folders", n, 0, p), cancel=cancel)
        issues += [dict(i, level="warn") for i in fu_issues]
        all_dests = list(folder_dests.values()) + list(dest_roots.values())
        for u in found:
            if u.n_files == 0:
                continue
            if any(is_within(d, u.path) for d in all_dests):
                issues.append({"key": "issue_unit_contains_dest", "args": {"path": u.path}, "level": "warn"})
                continue
            units.append(u)
    unit_paths = [u.path for u in units]

    if enabled:
        recs, sc_issues = scan(roots, enabled, files_exts, exclude + unit_paths, files_all=files_all,
                               progress=lambda n, p: prog("scan", n, 0, p), cancel=cancel)
    else:
        recs, sc_issues = [], []
    issues += [dict(i, level="warn") for i in sc_issues]

    # ---- Metadaten
    need: dict[str, set[str]] = {}
    cat_rules: dict[str, list[dict]] = {}
    for c in enabled:
        cc = cfg.categories[c]
        cat_rules[c] = rules_of(cc, c)
        n = set(R.fields_needed(cat_rules[c]))
        if c == "images" and cc.dup_similar != "off":
            n.add("dhash")
        if cfg.deep_check:
            n.add("deep")
        need[c] = n
    al = aliases if aliases is not None else load_aliases()
    done = 0
    lock = threading.Lock()

    def work(r: FileRec):
        nonlocal done
        if cancel is not None and cancel.is_set():
            return
        enrich(r, need[r.category], al)
        with lock:
            done += 1
            if done % 25 == 0:
                prog("meta", done, len(recs), r.name)
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(work, recs))
    if cancel is not None and cancel.is_set():
        raise Cancelled()
    prog("meta", len(recs), len(recs), "")

    # ---- Regeln
    outcome: dict[str, tuple[str, dict]] = {}
    survivors: list[FileRec] = []
    for r in recs:
        o = R.evaluate(cat_rules[r.category], r)
        if o:
            outcome[r.path] = o
        else:
            survivors.append(r)

    # ---- Musik vorbereiten (Sampler, Albumjahr, optional MusicBrainz)
    music = [r for r in survivors if r.category == "music"]
    if music:
        use_mb = "music" in enabled and cfg.categories["music"].use_musicbrainz
        _music_prepass(music, lang, (mb or YearLookup(cancel=cancel)) if use_mb else None, progress, cancel)

    # ---- Ziele
    taken: set[str] = set()
    root_label: dict[str, str] = {}
    for r in roots:
        lab = safe_component(os.path.basename(r.rstrip("\\/")) or "Laufwerk", "Quelle")
        base, n = lab, 1
        while lab.casefold() in {x.casefold() for x in root_label.values()}:
            n += 1
            lab = f"{base} ({n})"
        root_label[r] = lab
    trash_dirs: list[str] = []

    def trash_dst_for(r: FileRec) -> str:
        base = trash_base(cfg, r.root, r.category)
        run_dir = os.path.join(base, run_id)
        if run_dir not in trash_dirs:
            trash_dirs.append(run_dir)
        rel = os.path.relpath(r.path, r.root)
        d = os.path.join(run_dir, root_label[r.root], rel) if cfg.trash_mode == "central" else os.path.join(run_dir, rel)
        dd, fn = os.path.split(d)
        fn = unique_name(dd, fn, taken)
        out = os.path.join(dd, fn)
        taken.add(key(out))
        return out

    items: dict[str, PlanItem] = {}
    for r in recs:
        it = PlanItem(action="skip", src=r.path, dst="", category=r.category, root=r.root, reason="", size=r.size,
                      mtime=r.mtime, meta_view=_view(r))
        o = outcome.get(r.path)
        if o and o[0] == "skip":
            it.fixed = True
            it.sort_action, it.sort_reason = "skip", "rule_skip"
            it.sort_reason_args = {"rule": o[1].get("name", "")}
        elif o and o[0] == "trash":
            it.fixed = True
            rk = o[1].get("reason_key")
            it.sort_reason = rk if rk else "rule_trash"
            it.sort_reason_args = {"rule": o[1].get("name", "")}
            if cfg.mode == "copy":
                it.sort_action = "skip"
                it.sort_reason, it.sort_reason_args = "junk_not_copied", {"why": rk or o[1].get("name", "")}
            else:
                it.sort_action = "trash"
                it.trash_dst = trash_dst_for(r)
                it.sort_dst = it.trash_dst
        else:
            cc = cfg.categories[r.category]
            parts, fname = T.render(r, cc.folder_template, cc.name_template, lang)
            dd = os.path.join(dest_roots[r.category], *parts)
            cand = os.path.join(dd, fname)
            if key(cand) == key(r.path):
                it.sort_action, it.sort_reason = "skip", "already_sorted"
            else:
                fname = unique_name(dd, fname, taken)
                cand = os.path.join(dd, fname)
                taken.add(key(cand))
                it.sort_action, it.sort_dst, it.sort_reason = cfg.mode, cand, "sort_ok"
                if fname != T.render(r, cc.folder_template, cc.name_template, lang)[1]:
                    it.sort_reason_args = {"renamed": fname}
            if cfg.mode == "move":
                it.trash_dst = trash_dst_for(r)  # nur falls eine Duplikat-Gruppe bestaetigt wird
        it.action = it.sort_action
        it.dst = it.sort_dst if it.sort_action in ("move", "copy", "trash") else ""
        it.reason, it.reason_args = it.sort_reason, dict(it.sort_reason_args)
        items[r.path] = it
    plan.items = [items[r.path] for r in recs]
    # ---- Einheiten (ganze Ordner) als Dateien mit gemeinsamem Zielordner einplanen
    for u in units:
        name = safe_component(os.path.basename(u.path.rstrip("\\/")), "Ordner")
        dest_parent = folder_dests[u.kind]
        dname = unique_name(dest_parent, name, taken)
        dst_dir = os.path.join(dest_parent, dname)
        taken.add(key(dst_dir))
        if key(dst_dir) == key(u.path):
            continue
        for path, size, mtime in u.files:
            rel = os.path.relpath(path, u.path)
            dst = os.path.join(dst_dir, rel)
            taken.add(key(dst))
            plan.items.append(PlanItem(
                action=cfg.mode, src=path, dst=dst, category=u.kind, root=u.root, reason="folder_unit",
                reason_args={"folder": name, "kind": u.kind, "share": u.share}, size=size, mtime=mtime,
                sort_action=cfg.mode, sort_dst=dst, sort_reason="folder_unit",
                sort_reason_args={"folder": name, "kind": u.kind, "share": u.share}, fixed=True,
                meta_view={"folder": name}))
        plan.units.append({"src": u.path, "dst": dst_dir, "kind": u.kind, "empty": list(u.empty_dirs), "files": u.n_files,
                           "renamed": dname if dname != name else ""})
    plan.trash_dirs = [t for t in trash_dirs]
    # Muelleimer-Ziele, die nur "auf Vorrat" berechnet wurden, gehoeren nicht in trash_dirs, solange nichts hineinwandert
    # -> vollstaendige Liste bleibt trotzdem erlaubt (nur Pfade, die innerhalb liegen, sind zulaessig).

    # ---- Duplikate (nur unter Dateien, die nicht schon per Regel entschieden sind)
    gid = 0
    by_path = {r.path: r for r in survivors}
    exact_of: dict[str, list[str]] = {}
    for c in [c for c in CATEGORIES if c in enabled]:
        cc = cfg.categories[c]
        cat_surv = [r for r in survivors if r.category == c and items[r.path].sort_action != "skip"]
        keepers: dict[str, DupGroup] = {}
        if cc.dup_exact:
            for g in D.exact_groups(cat_surv, cancel, lambda a, b: prog("dups", a, b, "")):
                gid += 1
                k = D.pick_keeper(g)
                dg = DupGroup(id=gid, kind="exact", category=c, members=[x.path for x in g], keeper=k.path)
                plan.groups.append(dg)
                for x in g:
                    items[x.path].groups.append(gid)
                    exact_of[x.path] = dg.members
        if cc.dup_similar != "off" and c in ("images", "music"):
            nonkeep = {m for g in plan.groups if g.kind == "exact" and g.category == c for m in g.members if m != g.keeper}
            reps = [r for r in cat_surv if r.path not in nonkeep]
            if c == "images":
                sgs = D.similar_image_groups(reps, D.SIMILAR_LEVELS[cc.dup_similar])
            else:
                sgs = D.similar_music_groups(reps, D.MUSIC_SECONDS[cc.dup_similar])
            for g in sgs:
                gid += 1
                k = D.pick_keeper_similar(g)
                dg = DupGroup(id=gid, kind="similar", category=c, members=[x.path for x in g], keeper=k.path,
                              expands={x.path: list(exact_of.get(x.path, [x.path])) for x in g})
                plan.groups.append(dg)
                for x in g:
                    items[x.path].groups.append(gid)
    plan_ops.apply_groups(plan)
    plan.issues = issues + [dict(e, level="error") for e in plan_ops.validate_plan(plan, check_disk=True)]
    prog("done", len(plan.items), len(plan.items), "")
    return plan
