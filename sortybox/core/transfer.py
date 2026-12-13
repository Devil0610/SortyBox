"""Eine Datei sicher verschieben/kopieren: nie ueberschreiben, Original erst loeschen, wenn die Kopie nachweislich stimmt."""
from __future__ import annotations

import hashlib
import os
import shutil
import stat
import threading

from .hashing import CHUNK, Cancelled, sha256_file
from .safety import PART_SUFFIX, lp


class TransferError(Exception):
    def __init__(self, key: str, detail: str = ""):
        super().__init__(f"{key}: {detail}")
        self.key = key
        self.detail = detail


def nearest_existing(p: str) -> str:
    p = os.path.abspath(p)
    while p and not os.path.exists(lp(p)):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return p


def same_device(a: str, b_dir: str) -> bool:
    try:
        return os.stat(lp(a)).st_dev == os.stat(lp(nearest_existing(b_dir))).st_dev
    except OSError:
        return False


def _publish_no_overwrite(src: str, dst: str) -> str:
    """Legt dst an, ohne je etwas zu ueberschreiben. Gibt 'link' oder 'rename' zurueck. src bleibt bestehen bei 'link'."""
    try:
        os.link(lp(src), lp(dst))
        return "link"
    except FileExistsError:
        raise
    except OSError:
        pass
    if os.path.lexists(lp(dst)):
        raise FileExistsError(dst)
    os.rename(lp(src), lp(dst))
    return "rename"


def transfer(src: str, dst: str, kind: str, verify: bool = True, cancel: threading.Event | None = None,
             fault: str | None = None) -> dict:
    """kind: move | copy | trash. Gibt {'size','sha256','method'} zurueck.
    'fault' dient nur Tests (Fehler gezielt einbauen)."""
    sst = os.stat(lp(src))
    if not stat.S_ISREG(sst.st_mode) or os.path.islink(lp(src)):
        raise TransferError("err_not_file", src)
    if os.path.lexists(lp(dst)):
        raise TransferError("err_exists", dst)
    ddir = os.path.dirname(dst)
    os.makedirs(lp(ddir), exist_ok=True)
    move = kind in ("move", "trash")
    if move and same_device(src, ddir):
        sha = sha256_file(src, cancel) if verify else None
        try:
            method = _publish_no_overwrite(src, dst)
        except FileExistsError:
            raise TransferError("err_exists", dst)
        except OSError as e:
            raise TransferError("err_os", str(e))
        try:
            if os.stat(lp(dst)).st_size != sst.st_size:
                raise TransferError("err_integrity", "size")
            if sha is not None and sha256_file(dst, cancel) != sha:
                raise TransferError("err_integrity", "hash")
            if fault == "after_publish_mismatch":
                raise TransferError("err_integrity", "fault")
        except (TransferError, Cancelled, OSError) as e:
            if method == "link":
                try:
                    os.unlink(lp(dst))   # nur die neu angelegte zweite Bezeichnung; das Original bleibt unberuehrt
                except OSError:
                    pass
            if isinstance(e, OSError):
                raise TransferError("err_os", str(e))
            raise
        if method == "link":
            try:
                os.unlink(lp(src))
            except OSError as e:
                try:
                    os.unlink(lp(dst))
                except OSError:
                    pass
                raise TransferError("err_os", f"original not removable: {e}")
        return {"size": sst.st_size, "sha256": sha, "method": method}
    # Kopieren (auch fuer Verschieben ueber Laufwerksgrenzen)
    tmp = dst + PART_SUFFIX
    if os.path.lexists(lp(tmp)):
        os.unlink(lp(tmp))  # Rest eines frueheren, abgebrochenen Laufs (unsere eigene Temp-Datei)
    h = hashlib.sha256()
    written = 0
    try:
        with open(lp(src), "rb") as fi, open(lp(tmp), "xb") as fo:
            while True:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                b = fi.read(CHUNK)
                if not b:
                    break
                h.update(b)
                fo.write(b)
                written += len(b)
            fo.flush()
            os.fsync(fo.fileno())
        try:
            shutil.copystat(lp(src), lp(tmp))
        except OSError:
            pass
        s2 = os.stat(lp(src))
        if s2.st_size != sst.st_size or s2.st_mtime_ns != sst.st_mtime_ns or written != sst.st_size:
            raise TransferError("err_changed", "source changed during copy")
        if os.stat(lp(tmp)).st_size != sst.st_size:
            raise TransferError("err_integrity", "size")
        if verify or move:
            if sha256_file(tmp, cancel) != h.hexdigest():
                raise TransferError("err_integrity", "hash")
        if fault == "after_copy_mismatch":
            raise TransferError("err_integrity", "fault")
        try:
            method = _publish_no_overwrite(tmp, dst)
        except FileExistsError:
            raise TransferError("err_exists", dst)
        if method == "link":
            os.unlink(lp(tmp))
    except BaseException:
        try:
            if os.path.lexists(lp(tmp)):
                os.unlink(lp(tmp))
        except OSError:
            pass
        raise
    if move:
        try:
            os.unlink(lp(src))
        except OSError as e:
            raise TransferError("err_partial", f"copy exists, original not removable: {e}")
    return {"size": sst.st_size, "sha256": h.hexdigest(), "method": "copy"}
