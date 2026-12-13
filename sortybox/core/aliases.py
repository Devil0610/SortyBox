"""Alias-Liste: falsche Schreibweisen von Interpreten -> richtige Schreibweise (CSV: falsch;richtig)."""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

from .. import paths
from .meta import norm_alias


def parse_aliases(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip().lstrip("﻿")
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(";")]
        if len(parts) >= 2 and parts[0] and parts[1]:
            out[norm_alias(parts[0])] = parts[1]
    return out


def default_file() -> Path:
    return paths.package_dir() / "data" / "aliases_default.csv"


def load_aliases() -> dict[str, str]:
    f = paths.aliases_file()
    if not f.exists():
        try:
            shutil.copyfile(default_file(), f)
        except OSError:
            return parse_aliases(default_file().read_text("utf-8", "replace")) if default_file().exists() else {}
    try:
        return parse_aliases(f.read_text("utf-8-sig", "replace"))
    except OSError:
        return {}


def load_alias_rows() -> list[tuple[str, str]]:
    """Fuer die Bearbeitung in der Oberflaeche: (falsch, richtig) in Dateireihenfolge."""
    load_aliases()
    rows: list[tuple[str, str]] = []
    try:
        for line in paths.aliases_file().read_text("utf-8-sig", "replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            p = [x.strip() for x in line.split(";")]
            if len(p) >= 2 and p[0] and p[1]:
                rows.append((p[0], p[1]))
    except OSError:
        pass
    return rows


def save_alias_rows(rows: list[tuple[str, str]]) -> None:
    f = paths.aliases_file()
    tmp = f.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write("# falsche Schreibweise;richtige Schreibweise\n")
        w = csv.writer(fh, delimiter=";", lineterminator="\n")
        for a, b in rows:
            a, b = a.strip().replace(";", ","), b.strip().replace(";", ",")
            if a and b:
                w.writerow([a, b])
    tmp.replace(f)
