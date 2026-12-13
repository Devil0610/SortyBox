"""Pruefsummen."""
from __future__ import annotations

import hashlib
import threading

from .safety import lp

CHUNK = 1024 * 1024


class Cancelled(Exception):
    """Vorgang wurde vom Nutzer abgebrochen."""


def sha256_file(path: str, cancel: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(lp(path), "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def head_tail_hash(path: str, size: int) -> str:
    """Schneller Vorfilter fuer Duplikate: Anfang + Ende + Groesse. Gleicher Hash heisst NICHT gleiche Datei."""
    h = hashlib.sha256()
    h.update(str(size).encode())
    with open(lp(path), "rb") as f:
        h.update(f.read(65536))
        if size > 131072:
            f.seek(-65536, 2)
            h.update(f.read(65536))
    return h.hexdigest()
