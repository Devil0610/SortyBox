"""Ganze Ordner erkennen (Spieleordner, Bilderordner, Videoordner, Album-Ordner, ...). Liest nur, aendert nichts.

Ein Ordner gilt als Einheit, wenn mindestens `min_share` Prozent seiner Dateien (alle Unterordner mitgezaehlt) zu einer
Art gehoeren. Spieleordner werden an typischen Dateien erkannt (z. B. steam_api.dll, UnityPlayer.dll). Von oben nach
unten: passt ein Ordner, wird er als Ganzes genommen; sonst wird in seinen Unterordnern weitergesucht (bis `max_depth`)."""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from typing import Callable

from .categories import _BY_EXT, ext_of
from .config import FolderConfig
from .hashing import Cancelled
from .safety import PART_SUFFIX, SKIP_DIR_NAMES, SKIP_FILE_NAMES, TRASH_MARKER, is_within, key, lp, norm

# Dateien, die fast sicher ein Spiel verraten (klein geschrieben)
GAME_FILES = {
    "steam_api.dll", "steam_api64.dll", "steam_appid.txt", "unityplayer.dll", "gameassembly.dll", "globalgamemanagers",
    "unitycrashhandler32.exe", "unitycrashhandler64.exe", "eossdk-win64-shipping.dll", "eossdk-win32-shipping.dll",
    "galaxy.dll", "galaxy64.dll", "galaxyclient.dll", "openvr_api.dll", "libcef.dll_game", "uninstall_game.exe",
    "godot.windows.opt.64.exe", "ue4prereqsetup_x64.exe", "ue4prereqsetup_x86.exe", "unrealcefsubprocess.exe",
}
GAME_PREFIXES = ("goggame-", "appmanifest_")
# Dateiendungen, die nur zusammen mit einer .exe als Spiel zaehlen
GAME_EXTS = {".pak", ".vpk", ".bsa", ".ba2", ".pck", ".uasset", ".umap", ".unity3d", ".assets", ".xnb", ".rgss3a", ".rpgmvp", ".wad"}
MARKER_DEPTH = 2        # Spiel-Dateien duerfen bis zu 2 Ebenen unter dem Ordner liegen (z. B. Binaries/Win64)


@dataclass
class Unit:
    path: str
    root: str
    kind: str
    n_files: int = 0
    share: float = 0.0
    size: int = 0
    files: list[tuple[str, int, float]] = field(default_factory=list)   # (Pfad, Groesse, mtime)
    empty_dirs: list[str] = field(default_factory=list)                 # leere Unterordner (relativ)


@dataclass
class _Stat:
    path: str
    total: int = 0
    counts: dict = field(default_factory=dict)
    exe: int = 0
    md_strong: int = 99          # kleinste Tiefe, in der eine eindeutige Spieldatei liegt
    md_weak: int = 99            # ... eine schwache (nur mit .exe)
    children: list = field(default_factory=list)

    def game_here(self) -> bool:
        return self.md_strong <= MARKER_DEPTH or (self.md_weak <= MARKER_DEPTH and self.exe > 0)


def kind_of_ext(ext: str) -> str | None:
    c = _BY_EXT.get(ext.lower())
    return c if c in ("images", "music", "video", "forms", "installers") else None


def _skip_dir(name: str) -> bool:
    return name.lower() in SKIP_DIR_NAMES


def _skip_file(name: str) -> bool:
    ln = name.lower()
    return ln in SKIP_FILE_NAMES or ln.endswith(PART_SUFFIX)


def find_units(roots: list[str], fc: FolderConfig, kinds: list[str], exclude_dirs: list[str] | None = None,
               progress: Callable[[int, str], None] | None = None,
               cancel: threading.Event | None = None) -> tuple[list[Unit], list[dict]]:
    """Gibt (Einheiten, Hinweise) zurueck. Nichts wird veraendert."""
    issues: list[dict] = []
    excl = [key(x) for x in (exclude_dirs or [])]
    kinds = list(kinds)
    seen_dirs = 0

    def excluded(p: str) -> bool:
        k = key(p)
        return any(k == e or is_within(k, e) for e in excl)

    stats: dict[str, _Stat] = {}

    def build(d: str) -> _Stat | None:
        nonlocal seen_dirs
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        st = _Stat(path=d)
        try:
            entries = list(os.scandir(lp(d)))
        except OSError as e:
            issues.append({"key": "issue_unreadable_dir", "args": {"path": d, "error": str(e)}})
            return None
        if any(e.name == TRASH_MARKER for e in entries):
            return None
        seen_dirs += 1
        if progress and seen_dirs % 100 == 0:
            progress(seen_dirs, d)
        for e in entries:
            p = os.path.join(d, e.name)
            try:
                if e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False):
                    if _skip_dir(e.name) or excluded(p):
                        continue
                    c = build(p)
                    if c is not None:
                        st.children.append(c)
                        st.total += c.total
                        st.exe += c.exe
                        for k, v in c.counts.items():
                            st.counts[k] = st.counts.get(k, 0) + v
                        st.md_strong = min(st.md_strong, c.md_strong + 1)
                        st.md_weak = min(st.md_weak, c.md_weak + 1)
                    continue
                if not e.is_file(follow_symlinks=False) or _skip_file(e.name):
                    continue
            except OSError:
                continue
            st.total += 1
            ln = e.name.lower()
            ext = ext_of(e.name)
            k = kind_of_ext(ext)
            if k:
                st.counts[k] = st.counts.get(k, 0) + 1
            if ext in (".exe", ".msi"):
                st.exe += 1
            if ln in GAME_FILES or ln.startswith(GAME_PREFIXES):
                st.md_strong = 0
            if ext in GAME_EXTS:
                st.md_weak = 0
        stats[key(d)] = st
        return st

    def classify(st: _Stat) -> tuple[str | None, float]:
        if "games" in kinds and st.game_here():
            if sum(1 for c in st.children if c.game_here()) >= 2:
                return None, 0.0          # ein Ordner mit mehreren Spielen ist kein Spiel, sondern eine Sammlung
            return "games", 100.0
        if st.total < max(1, int(fc.min_files)):
            return None, 0.0
        best, best_share = None, 0.0
        for k in kinds:
            if k == "games":
                continue
            share = 100.0 * st.counts.get(k, 0) / st.total
            if share >= fc.min_share and share > best_share:
                best, best_share = k, share
        return best, best_share

    units: list[Unit] = []

    def visit(st: _Stat, depth: int, root: str) -> None:
        kind, share = classify(st)
        if kind:
            units.append(Unit(path=st.path, root=root, kind=kind, n_files=st.total, share=round(share, 1)))
            return
        if depth < int(fc.max_depth):
            for c in sorted(st.children, key=lambda x: key(x.path)):
                visit(c, depth + 1, root)

    for root in roots:
        top = build(root)
        if top is None:
            continue
        for c in sorted(top.children, key=lambda x: key(x.path)):
            visit(c, 1, root)
    for u in units:
        _list_files(u, excluded, issues, cancel)
    units.sort(key=lambda u: key(u.path))
    return units, issues


def _list_files(u: Unit, excluded: Callable[[str], bool], issues: list[dict], cancel: threading.Event | None) -> None:
    stack = [u.path]
    while stack:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        d = stack.pop()
        try:
            entries = list(os.scandir(lp(d)))
        except OSError as e:
            issues.append({"key": "issue_unreadable_dir", "args": {"path": d, "error": str(e)}})
            continue
        if any(e.name == TRASH_MARKER for e in entries):
            continue
        if not entries and d != u.path:
            u.empty_dirs.append(os.path.relpath(d, u.path))
        for e in entries:
            p = os.path.join(d, e.name)
            try:
                if e.is_symlink():
                    issues.append({"key": "issue_symlink", "args": {"path": p}})
                    continue
                if e.is_dir(follow_symlinks=False):
                    if not _skip_dir(e.name) and not excluded(p):
                        stack.append(p)
                    continue
                if not e.is_file(follow_symlinks=False) or _skip_file(e.name):
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError as ex:
                issues.append({"key": "issue_unreadable_file", "args": {"path": p, "error": str(ex)}})
                continue
            u.files.append((p, st.st_size, st.st_mtime))
            u.size += st.st_size
    u.files.sort(key=lambda t: key(t[0]))
    u.empty_dirs.sort()
    u.n_files = len(u.files)
