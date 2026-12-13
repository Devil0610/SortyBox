"""Bestandsliste: Dateien der gewaehlten Ordner erfassen, filtern, als Staende speichern und vergleichen.

Grundsaetze (wie im Rest von SortyBox):
- Es wird nichts veraendert: nur lesen (stat, Metadaten, optional Pruefsumme).
- Ein unbekannter Wert passt nie zufaellig auf einen Filter.
- "Ort" ist offline: Koordinaten bzw. ein grobes Raster, keine Ortsnamen.
- Verschoben/umbenannt wird nur gemeldet, wenn die Zuordnung eindeutig ist (1 geloescht <-> 1 neu mit gleichem Fingerabdruck).
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import threading
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterator

from .. import paths
from .hashing import Cancelled, head_tail_hash, sha256_file
from .meta import enrich
from .models import CATEGORIES
from .safety import is_within, key, lp
from .scanner import scan

SNAP_VERSION = 1
HASH_MODES = ("none", "fast", "full")
DATE_FIELDS = ("capture", "mtime", "created")

# Spalten der Liste: (Schluessel, Typ). Beschriftungen stehen in den Sprachdateien (inv_col_<Schluessel>).
COLUMNS: list[tuple[str, str]] = [
    ("rel_path", "text"), ("name", "text"), ("ext", "text"), ("category", "text"), ("size", "int"),
    ("mtime_date", "date"), ("mtime_time", "time"), ("created_date", "date"), ("created_time", "time"),
    ("capture_date", "date"), ("capture_time", "time"), ("year", "int"), ("month", "int"), ("date_source", "text"),
    ("camera", "text"), ("gps_lat", "float"), ("gps_lon", "float"), ("ort", "text"),
    ("artist", "text"), ("album", "text"), ("title", "text"), ("duration", "float"),
    ("width", "int"), ("height", "int"), ("fingerprint", "text"), ("root", "text"), ("path", "text"),
]
COLUMN_KEYS = [c for c, _ in COLUMNS]
COLUMN_TYPES = dict(COLUMNS)


# ------------------------------------------------------------------ Erfassen
def _fmt_ts(ns: int | None) -> tuple[str, str] | tuple[None, None]:
    """Epoche (ns) -> (Datum, Uhrzeit) in Ortszeit. Ungueltige Werte (negativ, riesig) -> leer."""
    if ns is None:
        return None, None
    try:
        d = datetime.fromtimestamp(ns / 1e9)
    except (OverflowError, OSError, ValueError):
        return None, None
    if d.year < 1971 or d.year > 2200:     # 1970-01-01 steht fuer "nie gesetzt"
        return None, None
    return d.strftime("%Y-%m-%d"), d.strftime("%H:%M:%S")


def _created_ns(st: os.stat_result) -> int | None:
    """Erstellungszeit nur dort, wo das System sie wirklich kennt (Windows, macOS). Linux: unbekannt, nie ctime."""
    bt = getattr(st, "st_birthtime_ns", None)
    if bt is None:
        bt_s = getattr(st, "st_birthtime", None)
        bt = int(bt_s * 1e9) if bt_s else None
    if bt is None and sys.platform == "win32":
        bt = st.st_ctime_ns
    return bt or None


def _row_for(rec, st: os.stat_result, hash_mode: str, cancel: threading.Event | None) -> dict[str, Any]:
    m = rec.meta
    md, mt = _fmt_ts(st.st_mtime_ns)
    cd, ct = _fmt_ts(_created_ns(st))
    src = m.get("date_source")
    cap_d = cap_t = None
    if m.get("date") and src == "exif":
        cap_d, cap_t = m.get("date"), m.get("time")
    elif m.get("date") and src == "tag" and m.get("time"):       # Video: creation_time; Musik hat nur ein Jahr, kein Datum
        cap_d, cap_t = m.get("date"), m.get("time")
    year = month = None
    if cap_d:
        year, month = int(cap_d[:4]), int(cap_d[5:7])
    elif m.get("song_year"):
        year = int(m["song_year"])
    fp = ""
    if hash_mode != "none":
        try:
            if hash_mode == "full":
                fp = sha256_file(rec.path, cancel=cancel)
            else:
                fp = head_tail_hash(rec.path, rec.size)
        except Cancelled:
            raise
        except OSError:
            fp = ""
    rel = os.path.relpath(rec.path, rec.root)
    return {
        "rel_path": rel, "name": rec.name, "ext": rec.ext, "category": rec.category, "size": rec.size,
        "mtime_date": md, "mtime_time": mt, "created_date": cd, "created_time": ct,
        "capture_date": cap_d, "capture_time": cap_t, "year": year, "month": month, "date_source": src if cap_d else None,
        "camera": m.get("camera"), "gps_lat": m.get("gps_lat"), "gps_lon": m.get("gps_lon"), "ort": m.get("ort"),
        "artist": m.get("artist_full") or m.get("artist"), "album": m.get("album"), "title": m.get("title") if rec.category == "music" else None,
        "duration": round(m["duration"], 2) if isinstance(m.get("duration"), (int, float)) else None,
        "width": m.get("width"), "height": m.get("height"), "fingerprint": fp,
        "root": rec.root, "path": rec.path,
        "mtime_ns": st.st_mtime_ns,            # nur fuer den Vergleich, kein Anzeige-Feld
    }


def collect(roots: list[str], hash_mode: str = "fast", read_meta: bool = True,
            progress: Callable[[str, int, int, str], None] | None = None,
            cancel: threading.Event | None = None) -> tuple[list[dict[str, Any]], list[dict]]:
    """Erfasst alle Dateien der Ordner (rekursiv). Gibt (Zeilen, Hinweise) zurueck. Aendert nichts."""
    if hash_mode not in HASH_MODES:
        raise ValueError(f"unknown hash mode: {hash_mode!r}")
    roots = [os.path.abspath(r) for r in roots]
    # verschachtelte Ordner nur einmal
    ks = sorted({key(r): r for r in roots}.items(), key=lambda kv: len(kv[0]))
    keep: list[str] = []
    for k, r in ks:
        if not any(is_within(k, key(x)) or k == key(x) for x in keep):
            keep.append(r)
    keep = [r for r in keep]
    issues: list[dict] = []
    for r in keep:
        if not os.path.isdir(lp(r)):
            issues.append({"key": "cfg_source_missing", "args": {"path": r}})
    keep = [r for r in keep if os.path.isdir(lp(r))]
    recs, sc_issues = scan(keep, set(CATEGORIES), None, include_other=True, cancel=cancel,
                           progress=lambda n, p: progress and progress("scan", n, 0, p))
    issues += sc_issues
    rows: list[dict[str, Any]] = []
    total = len(recs)
    for i, rec in enumerate(recs):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        try:
            st = os.stat(lp(rec.path), follow_symlinks=False)
            rec.size, rec.mtime = st.st_size, st.st_mtime
            if read_meta and rec.category != "other":
                enrich(rec, set())
            rows.append(_row_for(rec, st, hash_mode, cancel))
        except Cancelled:
            raise
        except OSError as e:
            issues.append({"key": "issue_unreadable_file", "args": {"path": rec.path, "error": str(e)}})
        if progress and (i % 50 == 0 or i == total - 1):
            progress("read", i + 1, total, rec.path)
    return rows, issues


# ------------------------------------------------------------------ Filter
@dataclass
class InvFilter:
    date_field: str = "mtime"                # capture | mtime | created
    date_from: str = ""                      # YYYY-MM-DD, leer = offen
    date_to: str = ""
    time_from: str = ""                      # HH:MM[:SS]
    time_to: str = ""
    years: list[int] = field(default_factory=list)
    include_unknown_date: bool = False       # Zeilen ohne dieses Datum trotz Datumsfilter zeigen
    categories: list[str] = field(default_factory=list)
    exts: list[str] = field(default_factory=list)
    name_contains: str = ""
    path_contains: str = ""
    place: str = "any"                       # any | known | unknown
    size_min_kb: float | None = None
    size_max_kb: float | None = None

    def active(self) -> bool:
        return self != InvFilter()


def _norm_time(t: str) -> str:
    t = t.strip()
    if not t:
        return ""
    parts = t.split(":")
    if len(parts) == 2:
        parts.append("00")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError("inv_bad_time")
    h, m, s = (int(p) for p in parts)
    if not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60):
        raise ValueError("inv_bad_time")
    return f"{h:02d}:{m:02d}:{s:02d}"


def _norm_date(d: str) -> str:
    d = d.strip()
    if not d:
        return ""
    try:
        return date.fromisoformat(d).isoformat()
    except ValueError:
        raise ValueError("inv_bad_date")


def validate_filter(f: InvFilter) -> list[str]:
    """Gibt Fehlerschluessel zurueck (leer = gueltig)."""
    errs = []
    if f.date_field not in DATE_FIELDS:
        errs.append("inv_bad_field")
    for v, bad in ((f.date_from, "inv_bad_date"), (f.date_to, "inv_bad_date")):
        try:
            _norm_date(v)
        except ValueError:
            errs.append(bad)
    for v in (f.time_from, f.time_to):
        try:
            _norm_time(v)
        except ValueError:
            errs.append("inv_bad_time")
    if f.date_from and f.date_to and not errs and _norm_date(f.date_from) > _norm_date(f.date_to):
        errs.append("inv_range_reversed")
    if f.time_from and f.time_to and "inv_bad_time" not in errs and _norm_time(f.time_from) > _norm_time(f.time_to):
        errs.append("inv_range_reversed")
    if f.place not in ("any", "known", "unknown"):
        errs.append("inv_bad_place")
    return list(dict.fromkeys(errs))


def _date_of(row: dict, fld: str) -> tuple[str | None, str | None]:
    return {"capture": (row.get("capture_date"), row.get("capture_time")),
            "mtime": (row.get("mtime_date"), row.get("mtime_time")),
            "created": (row.get("created_date"), row.get("created_time"))}[fld]


def matches(row: dict, f: InvFilter) -> bool:
    d, t = _date_of(row, f.date_field)
    df, dt_ = _norm_date(f.date_from), _norm_date(f.date_to)
    tf, tt = _norm_time(f.time_from), _norm_time(f.time_to)
    uses_date = bool(df or dt_ or tf or tt or f.years)
    if uses_date:
        if not d:
            if not f.include_unknown_date:
                return False
        else:
            if df and d < df:
                return False
            if dt_ and d > dt_:
                return False
            if f.years and int(d[:4]) not in f.years:
                return False
            if tf or tt:
                if not t:
                    if not f.include_unknown_date:
                        return False
                else:
                    if tf and t < tf:
                        return False
                    if tt and t > tt:
                        return False
    if f.categories and row.get("category") not in f.categories:
        return False
    if f.exts:
        ex = {e.lower() if e.startswith(".") else "." + e.lower() for e in f.exts}
        if (row.get("ext") or "") not in ex:
            return False
    if f.name_contains and f.name_contains.casefold() not in (row.get("name") or "").casefold():
        return False
    if f.path_contains and f.path_contains.casefold() not in (row.get("rel_path") or "").casefold():
        return False
    if f.place != "any":
        known = row.get("gps_lat") is not None and row.get("gps_lon") is not None
        if (f.place == "known") != known:
            return False
    kb = (row.get("size") or 0) / 1024
    if f.size_min_kb is not None and kb < f.size_min_kb:
        return False
    if f.size_max_kb is not None and kb > f.size_max_kb:
        return False
    return True


def apply_filter(rows: list[dict], f: InvFilter) -> list[dict]:
    errs = validate_filter(f)
    if errs:
        raise ValueError(errs[0])
    if not f.active():
        return list(rows)
    return [r for r in rows if matches(r, f)]


def sort_rows(rows: list[dict], column: str = "rel_path", descending: bool = False) -> list[dict]:
    """Sortiert; unbekannte Werte stehen immer am Ende (auch absteigend)."""
    if column not in COLUMN_TYPES:
        raise ValueError(column)
    known = [r for r in rows if r.get(column) not in (None, "")]
    unknown = [r for r in rows if r.get(column) in (None, "")]
    typ = COLUMN_TYPES[column]
    if typ in ("int", "float"):
        kf = lambda r: (float(r[column]), key(r.get("rel_path") or ""))
    elif typ in ("date", "time"):
        kf = lambda r: (str(r[column]), key(r.get("rel_path") or ""))
    else:
        kf = lambda r: (str(r[column]).casefold(), str(r[column]), key(r.get("rel_path") or ""))
    known.sort(key=kf, reverse=descending)
    unknown.sort(key=lambda r: key(r.get("rel_path") or ""))
    return known + unknown


# ------------------------------------------------------------------ Staende speichern
def snapshots_dir() -> Path:
    p = paths.data_dir() / "snapshots"
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class SnapshotInfo:
    id: str
    created: str
    roots: list[str]
    count: int
    hash_mode: str
    label: str = ""
    path: str = ""


def save_snapshot(rows: list[dict], roots: list[str], hash_mode: str, label: str = "") -> SnapshotInfo:
    """Speichert den Stand als JSON-Zeilen (Kopfzeile + eine Zeile je Datei). Atomar. Gibt die Info zurueck."""
    now = datetime.now()
    sid = now.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
    info = SnapshotInfo(id=sid, created=now.isoformat(timespec="seconds"), roots=[os.path.abspath(r) for r in roots],
                        count=len(rows), hash_mode=hash_mode, label=label)
    target = snapshots_dir() / f"{sid}.jsonl"
    tmp = target.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"sortybox_snapshot": SNAP_VERSION, **{k: v for k, v in asdict(info).items() if k != "path"}},
                           ensure_ascii=True) + "\n")
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=True) + "\n")      # ensure_ascii: ueberlebt auch kaputte Namen (Surrogate)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
    info.path = str(target)
    return info


def _read_header(p: Path) -> SnapshotInfo | None:
    try:
        with open(p, encoding="utf-8") as f:
            h = json.loads(f.readline())
        if h.get("sortybox_snapshot") != SNAP_VERSION:
            return None
        return SnapshotInfo(id=h["id"], created=h["created"], roots=list(h["roots"]), count=int(h["count"]),
                            hash_mode=h.get("hash_mode", "none"), label=h.get("label", ""), path=str(p))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def list_snapshots() -> list[SnapshotInfo]:
    """Neueste zuerst."""
    out = [i for i in (_read_header(p) for p in snapshots_dir().glob("*.jsonl")) if i]
    out.sort(key=lambda i: i.created + i.id, reverse=True)
    return out


def load_snapshot(path_or_id: str) -> tuple[SnapshotInfo, list[dict]]:
    p = Path(path_or_id)
    if not p.exists():
        p = snapshots_dir() / f"{path_or_id}.jsonl"
    info = _read_header(p)
    if info is None:
        raise ValueError("inv_bad_snapshot")
    rows: list[dict] = []
    with open(p, encoding="utf-8") as f:
        f.readline()
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    raise ValueError("inv_snapshot_incomplete")
    if len(rows) != info.count:
        raise ValueError("inv_snapshot_incomplete")
    return info, rows


# ------------------------------------------------------------------ Vergleich
CHANGE_TYPES = ("new", "deleted", "modified", "moved", "renamed")


@dataclass
class DiffResult:
    changes: list[dict[str, Any]]
    summary: dict[str, int]
    root_changed: bool = False
    hash_basis: str = "size+mtime"      # "hash" wenn beide Staende Pruefsummen gleicher Art haben
    ambiguous: int = 0


def _diff_key(row: dict, ignore_root: bool, root_key: str) -> str:
    rel = row["rel_path"]
    return rel if ignore_root else root_key + "\0" + rel


def diff(old_info: SnapshotInfo, old_rows: list[dict], new_info: SnapshotInfo, new_rows: list[dict]) -> DiffResult:
    """Vergleicht zwei Staende. Schluessel: Pfad relativ zum Ordner, exakt (Gross-/Kleinschreibung zaehlt)."""
    single_diff_root = len(old_info.roots) == 1 and len(new_info.roots) == 1 and key(old_info.roots[0]) != key(new_info.roots[0])
    use_hash = old_info.hash_mode == new_info.hash_mode and old_info.hash_mode != "none"

    def idx(rows, ignore):
        d: dict[str, dict] = {}
        for r in rows:
            d[_diff_key(r, ignore, key(r.get("root") or ""))] = r
        return d

    o, n = idx(old_rows, single_diff_root), idx(new_rows, single_diff_root)

    def sig(r: dict) -> str:
        if use_hash and r.get("fingerprint"):
            return "h:" + r["fingerprint"]
        return f"s:{r.get('size')}:{r.get('mtime_ns')}"

    changes: list[dict] = []
    gone = {k: r for k, r in o.items() if k not in n}
    new = {k: r for k, r in n.items() if k not in o}
    # geaendert
    modified_keys: set[str] = set()
    for k, r_new in n.items():
        r_old = o.get(k)
        if r_old is None:
            continue
        details = []
        if r_old.get("size") != r_new.get("size"):
            details.append("size")
        if r_old.get("mtime_ns") != r_new.get("mtime_ns"):
            details.append("mtime")
        if use_hash and r_old.get("fingerprint") and r_new.get("fingerprint") and r_old["fingerprint"] != r_new["fingerprint"]:
            details.append("content")
        if details:
            changes.append(_chg("modified", r_old, r_new, details))
            modified_keys.add(k)
    # verschoben/umbenannt: nur eindeutige 1:1-Zuordnung
    by_sig_old: dict[str, list[str]] = {}
    by_sig_new: dict[str, list[str]] = {}
    for k, r in gone.items():
        by_sig_old.setdefault(sig(r), []).append(k)
    for k, r in new.items():
        by_sig_new.setdefault(sig(r), []).append(k)
    moved_old: set[str] = set()
    moved_new: set[str] = set()
    ambiguous = 0
    for s, ks_old in by_sig_old.items():
        ks_new = by_sig_new.get(s)
        if not ks_new:
            continue
        # leere Dateien (alle gleich) und Mehrfachtreffer sind nie eindeutig
        if len(ks_old) == 1 and len(ks_new) == 1 and (gone[ks_old[0]].get("size") or 0) > 0:
            ko, kn = ks_old[0], ks_new[0]
            ro, rn = gone[ko], new[kn]
            same_dir = os.path.dirname(ro["rel_path"]) == os.path.dirname(rn["rel_path"]) and (single_diff_root or key(ro.get("root") or "") == key(rn.get("root") or ""))
            changes.append(_chg("renamed" if same_dir else "moved", ro, rn, [], basis="hash" if s.startswith("h:") else "size+mtime"))
            moved_old.add(ko)
            moved_new.add(kn)
        else:
            ambiguous += len(ks_old)
    for k, r in gone.items():
        if k not in moved_old:
            changes.append(_chg("deleted", r, None, []))
    for k, r in new.items():
        if k not in moved_new:
            changes.append(_chg("new", None, r, []))
    order = {t: i for i, t in enumerate(("new", "deleted", "modified", "moved", "renamed"))}
    changes.sort(key=lambda c: (order[c["type"]], key(c.get("rel_path") or c.get("old_rel_path") or "")))
    summary = {t: 0 for t in CHANGE_TYPES}
    for c in changes:
        summary[c["type"]] += 1
    summary["unchanged"] = sum(1 for k in n if k in o) - len(modified_keys)
    return DiffResult(changes=changes, summary=summary, root_changed=single_diff_root,
                      hash_basis="hash" if use_hash else "size+mtime", ambiguous=ambiguous)


def _chg(kind: str, old: dict | None, new: dict | None, details: list[str], basis: str = "") -> dict[str, Any]:
    ref = new or old or {}
    return {
        "type": kind,
        "rel_path": (new or {}).get("rel_path") or (old or {}).get("rel_path"),
        "old_rel_path": (old or {}).get("rel_path") if kind in ("moved", "renamed") else None,
        "name": ref.get("name"), "category": ref.get("category"), "root": ref.get("root"),
        "size_old": (old or {}).get("size"), "size_new": (new or {}).get("size"),
        "mtime_old": _join(old, "mtime"), "mtime_new": _join(new, "mtime"),
        "details": ",".join(details), "basis": basis,
    }


def _join(r: dict | None, prefix: str) -> str | None:
    if not r or not r.get(f"{prefix}_date"):
        return None
    return f"{r[prefix + '_date']} {r.get(prefix + '_time') or ''}".strip()
