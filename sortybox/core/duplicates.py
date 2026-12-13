"""Duplikate finden. Exakt = Byte fuer Byte gleich (SHA-256). Aehnlich = Bild-Fingerabdruck / Musik-Titel.

Wichtig: Es werden nur Gruppen gebildet. Was davon in den Muelleimer wandert, entscheidet erst die Bestaetigung."""
from __future__ import annotations

import re
import threading
from collections import defaultdict
from typing import Callable

from .hashing import Cancelled, head_tail_hash, sha256_file
from .models import FileRec
from .safety import key

SIMILAR_LEVELS = {"strict": 2, "normal": 5, "loose": 10}  # erlaubter Hamming-Abstand bei Bildern


def exact_groups(recs: list[FileRec], cancel: threading.Event | None = None,
                 progress: Callable[[int, int], None] | None = None) -> list[list[FileRec]]:
    """Gruppen von mindestens zwei Dateien mit identischem Inhalt (je Kategorie)."""
    by_size: dict[tuple[str, int], list[FileRec]] = defaultdict(list)
    for r in recs:
        if r.size > 0:
            by_size[(r.category, r.size)].append(r)
    cands = [g for g in by_size.values() if len(g) > 1]
    total = sum(len(g) for g in cands)
    done = 0
    out: list[list[FileRec]] = []
    for g in cands:
        by_quick: dict[str, list[FileRec]] = defaultdict(list)
        for r in g:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            try:
                by_quick[head_tail_hash(r.path, r.size)].append(r)
            except OSError:
                pass
        for q in by_quick.values():
            if len(q) < 2:
                continue
            by_full: dict[str, list[FileRec]] = defaultdict(list)
            for r in q:
                try:
                    by_full[sha256_file(r.path, cancel)].append(r)
                except OSError:
                    pass
                done += 1
                if progress:
                    progress(done, total)
            for fg in by_full.values():
                if len(fg) > 1:
                    out.append(sorted(fg, key=lambda r: key(r.path)))
    out.sort(key=lambda g: key(g[0].path))
    return out


def pick_keeper(group: list[FileRec]) -> FileRec:
    """Vorschlag, welche Kopie bleibt: aelteste Datei, dann kuerzester Pfad, dann alphabetisch (deterministisch)."""
    return sorted(group, key=lambda r: (r.mtime, len(r.path), key(r.path)))[0]


def pick_keeper_similar(group: list[FileRec]) -> FileRec:
    """Aehnliche Dateien: beste Qualitaet zuerst (Bildpunkte / Bitrate), dann wie bei exakten Duplikaten."""
    def q(r: FileRec):
        if r.category == "images":
            return -((r.meta.get("width") or 0) * (r.meta.get("height") or 0))
        if r.category == "music":
            return (0 if r.meta.get("lossless") else 1, -(r.meta.get("bitrate") or 0))
        return 0
    return sorted(group, key=lambda r: (q(r), -r.size, r.mtime, len(r.path), key(r.path)))[0]


def _hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def similar_image_groups(recs: list[FileRec], max_dist: int) -> list[list[FileRec]]:
    """Gruppiert Bilder mit aehnlichem Fingerabdruck (dHash). Vollstaendig: nutzt das Schubfachprinzip
    (Hash in max_dist+1 Teile; wer hoechstens max_dist Bits abweicht, teilt mindestens einen Teil exakt)."""
    items = [r for r in recs if r.category == "images" and r.meta.get("dhash") is not None]
    if len(items) < 2:
        return []
    parts = max_dist + 1
    bounds = [round(i * 64 / parts) for i in range(parts + 1)]
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for idx, r in enumerate(items):
        h = r.meta["dhash"]
        for p in range(parts):
            lo, hi = bounds[p], bounds[p + 1]
            buckets[(p, (h >> lo) & ((1 << (hi - lo)) - 1))].append(idx)
    parent = list(range(len(items)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    seen: set[tuple[int, int]] = set()
    for lst in buckets.values():
        if len(lst) < 2:
            continue
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                a, b = lst[i], lst[j]
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                ra, rb = items[a], items[b]
                if _hamming(ra.meta["dhash"], rb.meta["dhash"]) > max_dist:
                    continue
                wa, ha, wb, hb = ra.meta.get("width"), ra.meta.get("height"), rb.meta.get("width"), rb.meta.get("height")
                if wa and ha and wb and hb and abs(wa / ha - wb / hb) > 0.05 * (wa / ha):
                    continue  # anderes Seitenverhaeltnis = nicht dasselbe Bild
                parent[find(a)] = find(b)
    groups: dict[int, list[FileRec]] = defaultdict(list)
    for i, r in enumerate(items):
        groups[find(i)].append(r)
    return [sorted(g, key=lambda r: key(r.path)) for g in groups.values() if len(g) > 1]


def _norm_text(s: str) -> str:
    s = re.sub(r"[^\w]+", " ", s.casefold())
    return re.sub(r"\s+", " ", s).strip()


def similar_music_groups(recs: list[FileRec], max_seconds: float) -> list[list[FileRec]]:
    """Gleicher Interpret + gleicher Titel (inkl. Mix-Zusatz!) + Laenge innerhalb von max_seconds."""
    by_key: dict[tuple[str, str], list[FileRec]] = defaultdict(list)
    for r in recs:
        if r.category != "music":
            continue
        a, t = r.meta.get("artist"), r.meta.get("title")
        if not a or not t or r.meta.get("duration") is None:
            continue  # ohne sichere Angaben nie als "aehnlich" werten
        by_key[(_norm_text(a), _norm_text(t))].append(r)
    out: list[list[FileRec]] = []
    for g in by_key.values():
        if len(g) < 2:
            continue
        g = sorted(g, key=lambda r: r.meta["duration"])
        cur = [g[0]]
        for r in g[1:]:
            if r.meta["duration"] - cur[-1].meta["duration"] <= max_seconds:
                cur.append(r)
            else:
                if len(cur) > 1:
                    out.append(cur)
                cur = [r]
        if len(cur) > 1:
            out.append(cur)
    return [sorted(g, key=lambda r: key(r.path)) for g in out]


MUSIC_SECONDS = {"strict": 1.0, "normal": 2.0, "loose": 4.0}
