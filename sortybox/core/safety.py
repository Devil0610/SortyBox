"""Sicherheitsregeln: geschuetzte Pfade, Namen saeubern, nie ueberschreiben."""
from __future__ import annotations

import os
import re
import sys
import unicodedata
from pathlib import Path

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

TRASH_NAME = unicodedata.normalize("NFC", "Mülleimer")
TRASH_MARKER = ".sortybox-trash"
PART_SUFFIX = ".sortybox-part"

# Ordner, die nie angefasst werden (NAS/Systemordner), Vergleich in Kleinbuchstaben
SKIP_DIR_NAMES = {"#recycle", "@eadir", "$recycle.bin", "system volume information", ".trashes",
                  ".spotlight-v100", ".fseventsd", ".git", "__macosx"}
SKIP_FILE_NAMES = {".ds_store", "thumbs.db", "desktop.ini", ".localized", "ehthumbs.db"}

_WIN_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_BAD_CH = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def lp(p: str) -> str:
    """Pfad fuer Dateioperationen (Windows: lange Pfade ueber das \\\\?\\-Praefix)."""
    if IS_WIN and len(p) >= 240 and not p.startswith("\\\\?\\"):
        p = os.path.abspath(p)
        if p.startswith("\\\\"):
            return "\\\\?\\UNC\\" + p[2:]
        return "\\\\?\\" + p
    return p


def norm(p: str) -> str:
    """Absoluter, aufgeloester Pfad (ohne Symlinks, ohne ~)."""
    return os.path.realpath(os.path.abspath(os.path.expanduser(p)))


def key(p: str) -> str:
    """Vergleichsschluessel fuer Pfade (gross/klein egal, Unicode normalisiert)."""
    return unicodedata.normalize("NFC", os.path.normcase(os.path.abspath(p))).casefold()


def is_within(child: str, parent: str) -> bool:
    """True, wenn child gleich parent ist oder darin liegt."""
    try:
        c, p = key(child), key(parent)
        return os.path.commonpath([c, p]) == p
    except ValueError:  # verschiedene Laufwerke
        return False


def is_fs_root(p: str) -> bool:
    ap = os.path.abspath(p)
    return os.path.dirname(ap) == ap


def _protected_roots() -> list[str]:
    roots: list[str] = []
    if IS_WIN:
        for env in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData", "AppData", "LocalAppData"):
            v = os.environ.get(env)
            if v:
                roots.append(v)
    elif IS_MAC:
        roots += ["/System", "/Library", "/Applications", "/usr", "/bin", "/sbin", "/private", "/cores", "/etc", "/var", "/dev"]
    else:
        roots += ["/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64", "/libx32", "/proc", "/sbin", "/sys",
                  "/usr", "/var", "/root", "/snap", "/opt"]
    home = Path.home()
    roots += [str(home / n) for n in (".ssh", ".gnupg", ".config", ".local/share/sortybox")]
    return roots


def protected_reason(path: str) -> str | None:
    """Gibt einen Grund (Schluessel) zurueck, wenn der Pfad nie bearbeitet werden darf, sonst None."""
    ap = os.path.abspath(os.path.expanduser(path))
    for r in _protected_roots():
        if is_within(ap, r) or is_within(norm(ap), norm(r)):
            return "prot_system"
    from .. import paths  # lazy: vermeidet Zirkel
    try:
        if is_within(norm(ap), norm(str(paths.data_dir()))):
            return "prot_appdata"
    except OSError:
        pass
    parts = [x.lower() for x in Path(ap).parts]
    if any(x in ("$recycle.bin", "system volume information") for x in parts):
        return "prot_system"
    return None


def safe_component(name: str, fallback: str = "Unbekannt", maxlen: int = 120) -> str:
    """Macht aus beliebigem Text einen sicheren Datei-/Ordnernamen (keine Pfadtrenner, kein '..')."""
    s = unicodedata.normalize("NFC", str(name if name is not None else ""))
    # unsichtbare Steuer-/Formatzeichen (z. B. U+202E, das Dateiendungen vortaeuscht) entfernen
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Cf", "Cc", "Cs", "Co", "Cn") or ch in "\t ")
    s = _BAD_CH.sub("_", s)
    s = re.sub(r"\s+", " ", s).strip().strip(".").strip()
    if not s or set(s) <= {"_", " "}:
        s = fallback
    if s.split(".")[0].lower() in _WIN_RESERVED:
        s = "_" + s
    if len(s) > maxlen:
        s = s[:maxlen].rstrip(" .")
    while len(s.encode("utf-8")) > 200:   # Linux/macOS: max. 255 Byte je Name, Platz fuer Endung/Zaehler lassen
        s = s[:-1].rstrip(" .")
    return s or fallback


def split_ext(filename: str) -> tuple[str, str]:
    stem, ext = os.path.splitext(filename)
    return stem, ext


def unique_name(dirpath: str, filename: str, taken: set[str]) -> str:
    """Gibt einen Dateinamen zurueck, der weder auf der Platte existiert noch in 'taken' (Schluessel) vorkommt."""
    stem, ext = split_ext(filename)
    cand = filename
    n = 1
    while key(os.path.join(dirpath, cand)) in taken or os.path.lexists(lp(os.path.join(dirpath, cand))):
        n += 1
        cand = f"{stem} ({n}){ext}"
        if n > 100000:
            raise RuntimeError("Kein freier Name gefunden")
    return cand
