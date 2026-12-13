"""Speicherorte der App (Einstellungen, Laufprotokolle, Caches)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    """Ordner fuer Einstellungen und Laufprotokolle. Mit SORTYBOX_HOME ueberschreibbar (Tests)."""
    env = os.environ.get("SORTYBOX_HOME")
    if env:
        base = Path(env)
    elif sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "SortyBox"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "SortyBox"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "sortybox"
    base.mkdir(parents=True, exist_ok=True)
    return base


def runs_dir() -> Path:
    p = data_dir() / "runs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def settings_file() -> Path:
    return data_dir() / "settings.json"


def aliases_file() -> Path:
    return data_dir() / "aliases.csv"


def cache_dir() -> Path:
    p = data_dir() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def package_dir() -> Path:
    """Ordner des Pakets (auch im PyInstaller-Bundle)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "sortybox"
    return Path(__file__).resolve().parent


def profiles_dir() -> Path:
    return package_dir() / "profiles"
