import hashlib
import io
import json

import pytest

from sortybox.core import updater as U


def rel(tag="v1.3.0", assets=None, **kw):
    d = {"tag_name": tag, "body": "Neu", "draft": False, "prerelease": False, "assets": assets or []}
    d.update(kw)
    return json.dumps(d).encode()


def asset(name, url=None, size=10):
    return {"name": name, "browser_download_url": url or f"https://github.com/Devil0610/SortyBox/releases/download/v1.3.0/{name}", "size": size}


def test_versions():
    assert U.is_newer("v1.3.0", "1.2.0") and U.is_newer("1.10.0", "1.9.9") and U.is_newer("1.2.1", "1.2")
    assert not U.is_newer("v1.2.0", "1.2.0") and not U.is_newer("1.1.9", "1.2.0") and not U.is_newer("1.2", "1.2.0")
    with pytest.raises(U.UpdateError):
        U.parse_version("latest")


def test_check_uptodate_and_newer():
    assert U.check("1.3.0", lambda u: rel("v1.3.0")) is None
    assert U.check("1.2.0", lambda u: rel("v1.3.0", prerelease=True)) is None
    assert U.check("1.2.0", lambda u: rel("v1.3.0", draft=True)) is None
    i = U.check("1.2.0", lambda u: rel("v1.3.0"), platform="win32")
    assert i.version == "1.3.0" and i.asset_name == "" and i.page.startswith("https://github.com/")


def test_check_picks_platform_asset_and_checksum():
    sums = f"{'a' * 64}  SortyBox-Setup-1.3.0.exe\n{'b' * 64} *SortyBox-1.3.0.dmg\n"
    assets = [asset("SortyBox-Setup-1.3.0.exe"), asset("SortyBox-1.3.0.dmg"), asset("SHA256SUMS.txt")]

    def fetch(url):
        return sums.encode() if url.endswith("SHA256SUMS.txt") else rel(assets=assets)
    w = U.check("1.2.0", fetch, platform="win32")
    assert w.asset_name == "SortyBox-Setup-1.3.0.exe" and w.sha256 == "a" * 64
    m = U.check("1.2.0", fetch, platform="darwin")
    assert m.asset_name == "SortyBox-1.3.0.dmg" and m.sha256 == "b" * 64


def test_bad_answer_and_hosts():
    with pytest.raises(U.UpdateError) as e:
        U.check("1.0", lambda u: b"<html>")
    assert e.value.key == "upd_bad_answer"
    with pytest.raises(U.UpdateError):
        U.safe_url("http://github.com/x")
    with pytest.raises(U.UpdateError):
        U.safe_url("https://evil.example.com/x")
    bad = rel(assets=[asset("SortyBox-Setup-1.3.0.exe", "https://evil.example.com/SortyBox-Setup-1.3.0.exe")])
    assert U.check("1.2.0", lambda u: bad, platform="win32").asset_name == ""


class FakeResp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def geturl(self): return "https://objects.githubusercontent.com/x"


def test_download_verifies_checksum(tmp_path):
    data = b"installer" * 1000
    info = U.UpdateInfo("1.3.0", "v1.3.0", "", "p", "SortyBox-Setup-1.3.0.exe", "https://github.com/a/b.exe", hashlib.sha256(data).hexdigest(), len(data))
    p = U.download(info, str(tmp_path), opener=lambda req, timeout: FakeResp(data))
    assert open(p, "rb").read() == data and not list(tmp_path.glob("*.part"))
    info.sha256 = "0" * 64
    with pytest.raises(U.UpdateError) as e:
        U.download(info, str(tmp_path / "x"), opener=lambda req, timeout: FakeResp(data))
    assert e.value.key == "upd_checksum_mismatch" and not list((tmp_path / "x").glob("*"))


def test_download_refuses_without_checksum_or_package(tmp_path):
    info = U.UpdateInfo("1.3.0", "v1.3.0", "", "p", "SortyBox-Setup-1.3.0.exe", "https://github.com/a/b.exe", "", 5)
    with pytest.raises(U.UpdateError) as e:
        U.download(info, str(tmp_path))
    assert e.value.key == "upd_no_checksum"
    with pytest.raises(U.UpdateError) as e2:
        U.download(U.UpdateInfo("1", "v1", "", "p"), str(tmp_path))
    assert e2.value.key == "upd_no_package"


def test_download_refuses_redirect_to_other_host(tmp_path):
    class Evil(FakeResp):
        def geturl(self): return "https://evil.example.com/x"
    data = b"x"
    info = U.UpdateInfo("1.3.0", "v1.3.0", "", "p", "SortyBox-Setup-1.3.0.exe", "https://github.com/a/b.exe", hashlib.sha256(data).hexdigest(), 1)
    with pytest.raises(U.UpdateError):
        U.download(info, str(tmp_path), opener=lambda req, timeout: Evil(data))
    assert not list(tmp_path.glob("*"))
