"""Optionale Jahressuche ueber MusicBrainz (Internet noetig, langsam, abschaltbar). Cache bleibt erhalten."""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from typing import Callable

from .. import paths
from .hashing import Cancelled

MB_URL = "https://musicbrainz.org/ws/2/recording/"
MB_UA = "SortyBox/1.0 (https://github.com/sortybox; Open-Source-Dateisortierer)"
_MIX = ("mix", "edit", "version", "bootleg", "rework", "live", "remaster", "acoustic", "instrumental", "radio", "extended",
        "dub", "cover", "unplugged", "remake", "rmx", "club")


def _norm(s: str) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in s.casefold()).split())


def default_fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": MB_UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 - feste HTTPS-Adresse
        return json.loads(r.read().decode("utf-8"))


class YearLookup:
    def __init__(self, fetch: Callable[[str], dict] | None = None, sleep: float = 1.1,
                 cancel: threading.Event | None = None):
        self.fetch = fetch or default_fetch
        self.sleep = sleep
        self.cancel = cancel
        self.cache_file = paths.cache_dir() / "jahre_cache.json"
        try:
            self.cache: dict[str, int | None] = json.loads(self.cache_file.read_text("utf-8"))
        except (OSError, ValueError):
            self.cache = {}
        self.failures = 0
        self.found = 0

    def save(self) -> None:
        try:
            tmp = self.cache_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.cache, ensure_ascii=False), "utf-8")
            tmp.replace(self.cache_file)
        except OSError:
            pass

    def year(self, artist: str, title: str) -> int | None:
        """Jahr nur, wenn MusicBrainz GENAU diesen Titel (inkl. Mix-Zusatz) kennt - nie das Jahr des Originals."""
        k = f"{_norm(artist)}|{_norm(title)}"
        if k in self.cache:
            return self.cache[k]
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled()
        q = f'recording:"{title}" AND artist:"{artist}"'.replace("\\", " ")
        url = MB_URL + "?" + urllib.parse.urlencode({"query": q, "fmt": "json", "limit": "10"})
        try:
            data = self.fetch(url)
        except Exception:
            self.failures += 1
            return None  # nicht im Cache vermerken: spaeter erneut versuchen
        finally:
            time.sleep(self.sleep)
        years: list[int] = []
        want = _norm(title)
        for rec in data.get("recordings", []):
            if _norm(rec.get("title", "")) != want:
                continue
            d = rec.get("first-release-date") or ""
            if len(d) >= 4 and d[:4].isdigit() and 1900 <= int(d[:4]) <= 2100:
                years.append(int(d[:4]))
        y = min(years) if years else None
        self.cache[k] = y
        if y:
            self.found += 1
        if len(self.cache) % 25 == 0:
            self.save()
        return y
