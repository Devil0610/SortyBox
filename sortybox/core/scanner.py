"""Ordner durchsuchen. Folgt keinen Symlinks, bricht bei Fehlern nie ab."""
from __future__ import annotations

import os
import threading
from typing import Callable

from .categories import category_of, ext_of
from .hashing import Cancelled
from .models import FileRec
from .safety import (PART_SUFFIX, SKIP_DIR_NAMES, SKIP_FILE_NAMES, TRASH_MARKER, is_within, key, lp, norm)


def dedupe_roots(roots: list[str]) -> tuple[list[str], list[dict]]:
    """Entfernt doppelte und ineinander liegende Quellordner (sonst wuerden Dateien doppelt gezaehlt)."""
    issues: list[dict] = []
    normed: list[str] = []
    for r in roots:
        n = norm(r)
        if not any(key(n) == key(x) for x in normed):
            normed.append(n)
    keep: list[str] = []
    for r in normed:
        nested = [o for o in normed if o != r and is_within(r, o)]
        if nested:
            issues.append({"key": "issue_nested_root", "args": {"path": r, "parent": nested[0]}})
            continue
        keep.append(r)
    return keep, issues


def scan(roots: list[str], enabled: set[str], files_exts: set[str] | None = None,
         exclude_dirs: list[str] | None = None,
         include_other: bool = False, files_all: bool = False,
         progress: Callable[[int, str], None] | None = None,
         cancel: threading.Event | None = None) -> tuple[list[FileRec], list[dict]]:
    """Gibt (Dateien, Hinweise) zurueck. Nichts wird veraendert."""
    issues: list[dict] = []
    recs: list[FileRec] = []
    excl = [key(x) for x in (exclude_dirs or [])]
    seen: set[str] = set()
    count = 0

    def excluded(p: str) -> bool:
        k = key(p)
        return any(k == e or is_within(k, e) for e in excl)

    for root in roots:
        stack = [root]
        while stack:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            d = stack.pop()
            try:
                it = list(os.scandir(lp(d)))
            except OSError as e:
                issues.append({"key": "issue_unreadable_dir", "args": {"path": d, "error": str(e)}})
                continue
            if any(e.name == TRASH_MARKER for e in it):
                continue  # ein SortyBox-Muelleimer
            for e in sorted(it, key=lambda x: x.name.lower()):
                p = os.path.join(d, e.name)
                try:
                    if e.is_symlink():
                        issues.append({"key": "issue_symlink", "args": {"path": p}})
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name.lower() in SKIP_DIR_NAMES or excluded(p):
                            continue
                        stack.append(p)
                        continue
                    if not e.is_file(follow_symlinks=False):
                        continue
                except OSError as ex:
                    issues.append({"key": "issue_unreadable_file", "args": {"path": p, "error": str(ex)}})
                    continue
                lname = e.name.lower()
                if lname in SKIP_FILE_NAMES or lname.endswith(PART_SUFFIX):
                    continue
                ext = ext_of(e.name)
                cat = category_of(ext, files_exts)
                if files_all and "files" in enabled and (cat is None or cat not in enabled):
                    cat = "files"          # "Dateien": alles, was keine andere gewaehlte Kategorie beansprucht (auch ohne Endung)
                if cat is None and include_other:
                    cat = "other"          # Bestandsliste: auch Dateien ohne bekannte Kategorie
                if cat is None or (cat not in enabled and cat != "other"):
                    continue
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError as ex:
                    issues.append({"key": "issue_unreadable_file", "args": {"path": p, "error": str(ex)}})
                    continue
                k = os.path.normcase(os.path.abspath(p))   # exakt (Linux unterscheidet A.bin und a.BIN), nur fuer Doppel-Durchsuchen
                if k in seen:
                    continue
                seen.add(k)
                recs.append(FileRec(path=p, root=root, category=cat, size=st.st_size, mtime=st.st_mtime, ext=ext))
                count += 1
                if progress and count % 200 == 0:
                    progress(count, p)
    if progress:
        progress(count, "")
    recs.sort(key=lambda r: key(r.path))
    return recs, issues
