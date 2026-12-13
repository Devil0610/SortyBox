"""Update-Pruefung ueber GitHub-Releases. Nur auf Wunsch des Nutzers. Qt-frei, mit austauschbarem Abruf fuer Tests.

Sicherheit: nur HTTPS, nur bekannte GitHub-Hosts, Groessenlimit, und der Download wird gegen die SHA-256-Summe aus dem Release
geprueft. Fehlt die Summe oder passt sie nicht, wird nichts installiert."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable

REPO = "Devil0610/SortyBox"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
ALLOWED_HOSTS = ("api.github.com", "github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
MAX_BYTES = 600 * 1024 * 1024
TIMEOUT = 20
SUMS_NAME = "SHA256SUMS.txt"


class UpdateError(Exception):
    def __init__(self, key: str, **args):
        super().__init__(key)
        self.key = key
        self.args_ = args


@dataclass
class UpdateInfo:
    version: str
    tag: str
    notes: str
    page: str
    asset_name: str = ""          # leer = fuer dieses System gibt es kein direkt installierbares Paket
    asset_url: str = ""
    sha256: str = ""
    size: int = 0


def parse_version(s: str) -> tuple[int, ...]:
    m = re.match(r"^\s*v?(\d+(?:\.\d+){0,3})", str(s))
    if not m:
        raise UpdateError("upd_bad_version", version=str(s)[:40])
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(remote: str, local: str) -> bool:
    a, b = parse_version(remote), parse_version(local)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def platform_asset_pattern(platform: str | None = None) -> re.Pattern | None:
    p = platform or sys.platform
    if p.startswith("win"):
        return re.compile(r"^SortyBox-Setup-[\d.]+\.exe$")
    if p.startswith("linux"):
        return re.compile(r"^SortyBox-[\d.]+.*\.AppImage$|^SortyBox.*\.AppImage$")
    if p == "darwin":
        return re.compile(r"^SortyBox.*\.dmg$")
    return None


def safe_url(url: str) -> str:
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or (u.hostname or "").lower() not in ALLOWED_HOSTS:
        raise UpdateError("upd_bad_url")
    return url


def _default_fetch(url: str) -> bytes:
    safe_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "SortyBox-Updater", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:       # noqa: S310 (https und Host vorher geprueft)
            return r.read(2_000_000)
    except Exception as e:                                             # Netz, Zeitueberschreitung, HTTP 404 ...
        raise UpdateError("upd_network", error=str(e)[:200])


def parse_sums(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if m:
            out[m.group(2).strip()] = m.group(1).lower()
    return out


def check(local_version: str, fetch: Callable[[str], bytes] | None = None, platform: str | None = None) -> UpdateInfo | None:
    """None = auf dem neuesten Stand. Wirft UpdateError bei Netz- oder Formatfehlern."""
    fetch = fetch or _default_fetch
    try:
        data = json.loads(fetch(API_LATEST).decode("utf-8"))
        tag = str(data["tag_name"])
    except UpdateError:
        raise
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise UpdateError("upd_bad_answer")
    if data.get("draft") or data.get("prerelease"):
        return None
    if not is_newer(tag, local_version):
        return None
    info = UpdateInfo(version=".".join(str(x) for x in parse_version(tag)), tag=tag, notes=str(data.get("body") or "")[:4000],
                      page=RELEASES_PAGE)
    pat = platform_asset_pattern(platform)
    assets = [a for a in data.get("assets", []) if isinstance(a, dict)]
    chosen = next((a for a in assets if pat and pat.match(str(a.get("name", "")))), None)
    if chosen:
        try:
            info.asset_url = safe_url(str(chosen["browser_download_url"]))
            info.asset_name = os.path.basename(str(chosen["name"]))
            info.size = int(chosen.get("size") or 0)
        except (KeyError, ValueError, UpdateError):
            info.asset_name = info.asset_url = ""
    sums = next((a for a in assets if a.get("name") == SUMS_NAME), None)
    if sums and info.asset_name:
        try:
            info.sha256 = parse_sums(fetch(safe_url(str(sums["browser_download_url"]))).decode("utf-8", "replace")).get(info.asset_name, "")
        except (UpdateError, KeyError):
            info.sha256 = ""
    return info


def download(info: UpdateInfo, dest_dir: str, progress: Callable[[int, int], None] | None = None,
             cancel: threading.Event | None = None, opener: Callable | None = None) -> str:
    """Laedt das Paket und prueft die Summe. Gibt den Dateipfad zurueck."""
    if not info.asset_url or not info.asset_name:
        raise UpdateError("upd_no_package")
    if not re.fullmatch(r"[0-9a-f]{64}", info.sha256 or ""):
        raise UpdateError("upd_no_checksum")
    safe_url(info.asset_url)
    if info.size > MAX_BYTES:
        raise UpdateError("upd_too_big")
    os.makedirs(dest_dir, exist_ok=True)
    target = os.path.join(dest_dir, os.path.basename(info.asset_name))
    part = target + ".part"
    h = hashlib.sha256()
    total = 0
    req = urllib.request.Request(info.asset_url, headers={"User-Agent": "SortyBox-Updater"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as r, open(part, "wb") as out:
            final = getattr(r, "geturl", lambda: info.asset_url)()
            safe_url(final)                                       # auch nach Weiterleitungen nur erlaubte Hosts
            while True:
                if cancel is not None and cancel.is_set():
                    raise UpdateError("upd_cancelled")
                chunk = r.read(1024 * 256)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_BYTES:
                    raise UpdateError("upd_too_big")
                h.update(chunk)
                out.write(chunk)
                if progress:
                    progress(total, info.size)
    except UpdateError:
        _rm(part)
        raise
    except Exception as e:
        _rm(part)
        raise UpdateError("upd_network", error=str(e)[:200])
    if h.hexdigest() != info.sha256:
        _rm(part)
        raise UpdateError("upd_checksum_mismatch")
    os.replace(part, target)
    return target


def _rm(p: str) -> None:
    try:
        os.remove(p)
    except OSError:
        pass


def can_install_inplace() -> bool:
    """Nur das installierte Windows-Programm (PyInstaller) aktualisiert sich selbst."""
    return sys.platform.startswith("win") and bool(getattr(sys, "frozen", False))


def start_installer(path: str) -> None:
    """Startet den Inno-Setup-Installer leise und unabhaengig vom Programm. Danach muss SortyBox sich beenden."""
    if not can_install_inplace():
        raise UpdateError("upd_manual")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"],
                     creationflags=flags, close_fds=True)
