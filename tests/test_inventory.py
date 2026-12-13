"""Bestandsliste, Filter, Staende, Vergleich und Ausgabe (Excel/LibreOffice/CSV)."""
import csv
import hashlib
import os
import shutil
import sys
import subprocess
import time
from pathlib import Path

import pytest

import factory as F
from sortybox.core import export as ex
from sortybox.core import inventory as inv

IS_WIN = sys.platform.startswith("win")
CASE_INSENSITIVE = IS_WIN or sys.platform == "darwin"
NASTY = ["Ärger mit ß.bin", "😀 emoji.bin", "  leading.bin", "=HYPERLINK(1).txt", "-5.txt", "@x.txt", "x" * 150 + ".bin", "weird [1] (2).bin",
         "sub/a.bin", "+cmd  doppelt;semi.txt"]
if not IS_WIN:                                           # Windows verbietet diese Zeichen/Namen
    NASTY += ["+cmd  doppelt;semi \"q\".txt", "tab\there.txt", "CON.bin"]
if not CASE_INSENSITIVE:                                 # Windows/macOS unterscheiden Gross-/Kleinschreibung nicht
    NASTY += ["a.BIN", "A.bin"]
T0 = 1_600_000_000


def tree(base: Path, names=NASTY):
    for i, n in enumerate(names):
        F.write(base / n, f"inhalt-{i}".encode() * 20, mtime=T0 + i * 86400)
    return base


def snap_state(base: Path):
    out = {}
    for p in sorted(base.rglob("*")):
        st = p.lstat()
        out[str(p)] = (st.st_mtime_ns, st.st_size, hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "")
    return out


def run(roots, mode="fast", meta=True):
    rows, issues = inv.collect([str(r) for r in roots], mode, meta)
    return rows, issues


def test_collect_is_readonly_and_complete(tmp_path):
    src = tree(tmp_path / "src")
    F.make_image(src / "pic.jpg")
    before = snap_state(src)
    rows, issues = run([src])
    assert snap_state(src) == before                       # nichts veraendert (Inhalt, Groesse, mtime)
    assert len(rows) == len(NASTY) + 1 and not issues
    assert {r["rel_path"].replace(os.sep, "/") for r in rows} >= set(NASTY)     # Gross-/Kleinschreibung bleibt getrennt
    assert all(r["fingerprint"] for r in rows)
    r = next(r for r in rows if r["name"] == "-5.txt")
    assert r["mtime_date"] and r["mtime_time"] and r["year"] is None   # Jahr = Aufnahme-/Songjahr, sonst leer (Änderungsjahr: Filter "Jahre")


def test_collect_modes_and_nested_roots(tmp_path):
    src = tree(tmp_path / "src", ["a.bin", "d/b.bin"])
    rows, _ = run([src, src / "d"])                        # verschachtelte Ordner: nichts doppelt
    assert len(rows) == 2
    rows_none, _ = run([src], "none")
    assert all(not r["fingerprint"] for r in rows_none)
    rows_full, _ = run([src], "full")
    assert all(len(r["fingerprint"]) == 64 for r in rows_full)                  # volles SHA-256
    with pytest.raises(ValueError):
        inv.collect([str(src)], "bogus")


def test_unknown_dates_never_match_by_accident(tmp_path):
    src = tree(tmp_path / "src", ["a.bin", "b.bin"])
    rows, _ = run([src])
    f = inv.InvFilter(date_field="capture", date_from="2000-01-01")
    assert inv.apply_filter(rows, f) == []                 # Aufnahmedatum fehlt -> kein Treffer
    f.include_unknown_date = True
    assert len(inv.apply_filter(rows, f)) == 2             # nur auf ausdruecklichen Wunsch
    assert len(inv.apply_filter(rows, inv.InvFilter(date_field="mtime", years=[2020]))) == 2
    assert inv.apply_filter(rows, inv.InvFilter(date_field="mtime", years=[1999])) == []


def test_filters_dates_times_ext_place(tmp_path):
    src = tmp_path / "src"
    F.write(src / "a.txt", b"1", mtime=time.mktime((2021, 5, 3, 10, 30, 0, 0, 0, -1)))
    F.write(src / "b.txt", b"22", mtime=time.mktime((2021, 5, 4, 23, 0, 0, 0, 0, -1)))
    F.write(src / "c.pdf", b"333", mtime=time.mktime((2019, 1, 1, 8, 0, 0, 0, 0, -1)))
    rows, _ = run([src])
    names = lambda f: sorted(r["name"] for r in inv.apply_filter(rows, f))
    assert names(inv.InvFilter(date_from="2021-05-04")) == ["b.txt"]
    assert names(inv.InvFilter(date_from="2021-05-03", date_to="2021-05-03")) == ["a.txt"]
    assert names(inv.InvFilter(time_from="09:00", time_to="12:00")) == ["a.txt"]
    assert names(inv.InvFilter(exts=[".PDF"])) == ["c.pdf"]
    assert names(inv.InvFilter(years=[2021])) == ["a.txt", "b.txt"]
    assert names(inv.InvFilter(name_contains="B.T")) == ["b.txt"]
    assert names(inv.InvFilter(size_min_kb=0, size_max_kb=0.0015)) == ["a.txt"]
    assert names(inv.InvFilter(place="known")) == []
    assert len(inv.apply_filter(rows, inv.InvFilter(place="unknown"))) == 3
    assert inv.validate_filter(inv.InvFilter(date_from="31.12.2020"))        # ungueltig -> Fehlerschluessel
    assert inv.validate_filter(inv.InvFilter(date_from="2021-05-04", date_to="2021-05-01"))
    assert not inv.validate_filter(inv.InvFilter())


def test_sort_unknown_last(tmp_path):
    src = tree(tmp_path / "src", ["a.bin", "b.bin"])
    rows, _ = run([src])
    asc = inv.sort_rows(rows, "mtime_date")
    desc = inv.sort_rows(rows, "mtime_date", True)
    assert [r["name"] for r in asc] == ["a.bin", "b.bin"] and [r["name"] for r in desc] == ["b.bin", "a.bin"]
    rows[0]["capture_date"] = None
    rows[1]["capture_date"] = "2020-01-01"
    assert inv.sort_rows(rows, "capture_date", True)[-1]["capture_date"] is None


def test_gps_and_capture_time_from_photo(tmp_path):
    F.make_image(tmp_path / "s" / "g.jpg", exif={"gps": (54.52, 9.55), "date": "2021:05:03 10:15:30"})
    F.make_image(tmp_path / "s" / "n.jpg", seed=2)
    rows, _ = run([tmp_path / "s"])
    g = next(r for r in rows if r["name"] == "g.jpg")
    n = next(r for r in rows if r["name"] == "n.jpg")
    assert abs(g["gps_lat"] - 54.52) < 0.01 and abs(g["gps_lon"] - 9.55) < 0.01 and g["ort"]
    assert (g["capture_date"], g["capture_time"], g["year"], g["month"]) == ("2021-05-03", "10:15:30", 2021, 5)
    assert n["gps_lat"] is None and n["capture_date"] is None
    assert [r["name"] for r in inv.apply_filter(rows, inv.InvFilter(place="known"))] == ["g.jpg"]
    assert [r["name"] for r in inv.apply_filter(rows, inv.InvFilter(date_field="capture", years=[2021]))] == ["g.jpg"]


def test_snapshot_roundtrip_and_incomplete(tmp_path):
    src = tree(tmp_path / "src")
    rows, _ = run([src])
    info = inv.save_snapshot(rows, [str(src)], "fast")
    got, rows2 = inv.load_snapshot(info.path)
    assert got.count == len(rows) == len(rows2) and rows2 == rows
    assert [i.id for i in inv.list_snapshots()] == [info.id]
    broken = Path(info.path)
    lines = broken.read_text("utf-8").splitlines()
    broken.write_text("\n".join(lines[:-3]) + "\n", "utf-8")             # abgeschnittene Datei
    with pytest.raises(Exception):
        inv.load_snapshot(info.path)


def _snap(rows, roots, mode="fast"):
    return inv.SnapshotInfo(id="x", created="2026-01-01T00:00:00", roots=[str(r) for r in roots], count=len(rows), hash_mode=mode)


def test_diff_new_deleted_modified_unchanged(tmp_path):
    src = tree(tmp_path / "src", ["keep.bin", "mod.bin", "del.bin"])
    old, _ = run([src])
    oi = _snap(old, [src])
    (src / "del.bin").unlink()
    F.write(src / "mod.bin", b"ganz anderer inhalt " * 9, mtime=T0 + 9999)
    F.write(src / "neu.bin", b"neu", mtime=T0)
    new, _ = run([src])
    d = inv.diff(oi, old, _snap(new, [src]), new)
    kinds = {c["rel_path"]: c["type"] for c in d.changes}
    assert kinds == {"del.bin": "deleted", "mod.bin": "modified", "neu.bin": "new"}
    assert d.summary["unchanged"] == 1 and d.hash_basis == "hash"
    assert "content" in next(c for c in d.changes if c["type"] == "modified")["details"]


def test_diff_rename_move_and_case(tmp_path):
    src = tree(tmp_path / "src", ["a.bin", "b.bin", "c.bin", "Case.bin"])
    old, _ = run([src])
    oi = _snap(old, [src])
    (src / "a.bin").rename(src / "a2.bin")                            # umbenannt
    (src / "sub").mkdir()
    (src / "b.bin").rename(src / "sub" / "b.bin")                     # verschoben
    (src / "Case.bin").rename(src / "case.bin")                       # nur Gross/Klein
    new, _ = run([src])
    d = inv.diff(oi, old, _snap(new, [src]), new)
    kinds = sorted((c["type"], (c["old_rel_path"] or "").replace(os.sep, "/"), c["rel_path"].replace(os.sep, "/")) for c in d.changes)
    assert ("renamed", "a.bin", "a2.bin") in kinds
    assert ("moved", "b.bin", "sub/b.bin") in kinds
    if not CASE_INSENSITIVE:
        assert ("renamed", "Case.bin", "case.bin") in kinds or {("deleted", "", "Case.bin"), ("new", "", "case.bin")} <= set(kinds)
        assert d.summary["unchanged"] == 1


def test_diff_ambiguous_duplicates_stay_deleted_plus_new(tmp_path):
    src = tmp_path / "src"
    for n in ("d1.bin", "d2.bin"):
        F.write(src / n, b"gleich" * 30, mtime=T0)
    old, _ = run([src])
    oi = _snap(old, [src])
    (src / "d1.bin").rename(src / "e1.bin")
    (src / "d2.bin").rename(src / "e2.bin")
    new, _ = run([src])
    d = inv.diff(oi, old, _snap(new, [src]), new)
    assert sorted(c["type"] for c in d.changes) == ["deleted", "deleted", "new", "new"] and d.ambiguous >= 1


def test_diff_empty_files_never_paired(tmp_path):
    src = tmp_path / "src"
    F.write(src / "e1.bin", b"", mtime=T0)
    old, _ = run([src])
    oi = _snap(old, [src])
    (src / "e1.bin").rename(src / "e2.bin")
    new, _ = run([src])
    d = inv.diff(oi, old, _snap(new, [src]), new)
    assert sorted(c["type"] for c in d.changes) == ["deleted", "new"]


def test_diff_root_folder_moved(tmp_path):
    a = tree(tmp_path / "alt", ["x.bin", "s/y.bin"])
    old, _ = run([a])
    oi = _snap(old, [a])
    b = tmp_path / "neu"
    shutil.move(str(a), str(b))
    new, _ = run([b])
    d = inv.diff(oi, old, _snap(new, [b]), new)
    assert d.root_changed and d.summary["unchanged"] == 2 and not d.changes


def test_diff_without_hash_uses_size_mtime(tmp_path):
    src = tree(tmp_path / "src", ["a.bin"])
    old, _ = run([src], "none")
    oi = _snap(old, [src], "none")
    new, _ = run([src], "none")
    d = inv.diff(oi, old, _snap(new, [src], "none"), new)
    assert d.hash_basis != "hash" and d.summary["unchanged"] == 1


# ------------------------------------------------------------------ Ausgabe
def read_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path)
    return {ws.title: [[c.value for c in r] for r in ws.iter_rows()] for ws in wb.worksheets}, wb


def make_sheets(src):
    rows, _ = run([src])
    old = rows[:-1]
    d = inv.diff(_snap(old, [src]), old, _snap(rows, [src]), rows)
    return rows, [ex.list_sheet(rows), ex.changes_sheet(d), ex.summary_sheet(ex.summary_pairs(_snap(rows, [src]), rows, rows, inv.InvFilter(), None, d))]


def test_export_xlsx_roundtrip_and_formula_safety(tmp_path):
    src = tree(tmp_path / "src")
    rows, sheets = make_sheets(src)
    out = tmp_path / "out"
    out.mkdir()
    res = ex.export(sheets, str(out), "Liste", "xlsx", roots=[str(src)])
    data, wb = read_xlsx(res.files[0])
    ws = wb.worksheets[0]
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref
    lst = data[ws.title]
    assert len(lst) == len(NASTY) + 1
    names = {r[1] for r in lst[1:]}
    assert "=HYPERLINK(1).txt" in names and "😀 emoji.bin" in names and "  leading.bin" in names
    for row in ws.iter_rows(min_row=2):
        for c in row:
            assert c.data_type != "f"                               # nie eine Formel
    import datetime
    assert any(isinstance(c.value, datetime.datetime) or isinstance(c.value, datetime.date) for c in ws[2])


def test_export_csv_style_and_bom_and_apostrophe(tmp_path):
    src = tree(tmp_path / "src", ["=evil.txt", "ok;semi.txt"] + ([] if IS_WIN else ['n"q.txt']))
    rows, sheets = make_sheets(src)
    out = tmp_path / "out"
    out.mkdir()
    res = ex.export(sheets[:1], str(out), "L", "csv", roots=[str(src)], csv_style="de")
    raw = Path(res.files[0]).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    got = list(csv.reader(text.splitlines(), delimiter=";"))
    names = {r[1] for r in got[1:]}
    assert "'=evil.txt" in names and "ok;semi.txt" in names and (IS_WIN or 'n"q.txt' in names)
    res2 = ex.export(sheets[:1], str(out), "L", "csv", roots=[str(src)], csv_style="intl")
    assert list(csv.reader(Path(res2.files[0]).read_text("utf-8-sig").splitlines()))[0][1]


def test_export_never_overwrites_and_refuses_source(tmp_path):
    src = tree(tmp_path / "src", ["a.bin"])
    rows, sheets = make_sheets(src)
    out = tmp_path / "out"
    out.mkdir()
    r1 = ex.export(sheets, str(out), "L", "xlsx", roots=[str(src)])
    r2 = ex.export(sheets, str(out), "L", "xlsx", roots=[str(src)])
    assert r1.files != r2.files and all(os.path.exists(f) for f in r1.files + r2.files)
    with pytest.raises(ex.ExportError) as e:
        ex.export(sheets, str(src), "L", "xlsx", roots=[str(src)])
    assert e.value.key == "inv_export_in_source"
    sub = src / "unter"
    sub.mkdir()
    with pytest.raises(ex.ExportError):
        ex.export(sheets, str(sub), "L", "csv", roots=[str(src)])
    with pytest.raises(ex.ExportError):
        ex.export(sheets, str(tmp_path / "gibtsnicht"), "L", "csv")
    with pytest.raises(ex.ExportError):
        ex.export(sheets, str(out), "L", "pdf")


def test_export_control_chars_and_long_text_warn(tmp_path):
    s = ex.Sheet("T", ["a", "b"], ["text", "text"], [["x\x01y\x07", "z" * 40000], [None, "ok"]])
    out = tmp_path / "o"
    out.mkdir()
    res = ex.export([s], str(out), "T", "xlsx")
    keys = {w["key"] for w in res.warnings}
    assert {"inv_warn_chars", "inv_warn_truncated"} <= keys
    data, _ = read_xlsx(res.files[0])
    v = data["T"][1]
    assert "\x01" not in v[0] and len(v[1]) <= ex.MAX_CELL


def test_export_sheet_split_warns(tmp_path, monkeypatch):
    monkeypatch.setattr(ex, "MAX_ROWS", 4)
    s = ex.Sheet("Liste", ["n"], ["int"], [[i] for i in range(10)])
    out = tmp_path / "o"
    out.mkdir()
    res = ex.export([s], str(out), "S", "xlsx")
    data, _ = read_xlsx(res.files[0])
    assert len(data) >= 3 and "inv_warn_split" in {w["key"] for w in res.warnings}
    assert sum(len(v) - 1 for v in data.values()) == 10             # nichts verloren


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice fehlt")
def test_ods_opens_in_libreoffice_and_matches_xlsx(tmp_path):
    src = tree(tmp_path / "src")
    rows, sheets = make_sheets(src)
    out = tmp_path / "out"
    out.mkdir()
    x = ex.export(sheets, str(out), "A", "xlsx", roots=[str(src)]).files[0]
    o = ex.export(sheets, str(out), "B", "ods", roots=[str(src)]).files[0]
    conv = tmp_path / "conv"
    conv.mkdir()
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    subprocess.run([exe, "--headless", "--convert-to", "xlsx", "--outdir", str(conv), o, "-env:UserInstallation=file://" + str(tmp_path / "lo")],
                   check=True, capture_output=True, timeout=180)
    a, _ = read_xlsx(x)
    b, wb = read_xlsx(conv / "B.xlsx")
    assert list(a) == list(b)
    for k in a:
        assert [[str(v) if v is not None else "" for v in r] for r in a[k]] == [[str(v) if v is not None else "" for v in r] for r in b[k]], k
    assert wb.worksheets[0].auto_filter.ref


def test_ods_structure_without_libreoffice(tmp_path):
    import zipfile
    src = tree(tmp_path / "src", ["a.bin", "=b.txt"])
    rows, sheets = make_sheets(src)
    out = tmp_path / "out"
    out.mkdir()
    f = ex.export(sheets, str(out), "B", "ods", roots=[str(src)]).files[0]
    with zipfile.ZipFile(f) as z:
        assert z.namelist()[0] == "mimetype" and z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"application/vnd.oasis.opendocument.spreadsheet"
        import xml.dom.minidom as md
        md.parseString(z.read("content.xml"))
        md.parseString(z.read("META-INF/manifest.xml"))


def test_export_does_not_touch_sources(tmp_path):
    src = tree(tmp_path / "src")
    before = snap_state(src)
    rows, sheets = make_sheets(src)
    out = tmp_path / "out"
    out.mkdir()
    for fmt in ("xlsx", "ods", "csv"):
        ex.export(sheets, str(out), "R", fmt, roots=[str(src)])
    assert snap_state(src) == before


def test_large_tree_stays_fast(tmp_path):
    src = tmp_path / "big"
    src.mkdir()
    for i in range(3000):
        (src / f"d{i % 30}").mkdir(exist_ok=True)
        (src / f"d{i % 30}" / f"f{i}.bin").write_bytes(b"x" * (i % 50 + 1))
    t = time.time()
    rows, _ = inv.collect([str(src)], "fast", False)
    assert len(rows) == 3000 and time.time() - t < 30
    out = tmp_path / "o"
    out.mkdir()
    t = time.time()
    ex.export([ex.list_sheet(rows)], str(out), "B", "xlsx")
    ex.export([ex.list_sheet(rows)], str(out), "B", "ods")
    assert time.time() - t < 30


def test_export_refuses_symlink_into_source(tmp_path):
    src = tree(tmp_path / "src", ["a.txt"])
    link = tmp_path / "link"
    try:
        link.symlink_to(src)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks nicht moeglich")
    with pytest.raises(ex.ExportError) as e:
        ex.export([ex.Sheet("T", ["a"], ["text"], [["x"]])], str(link), "t", "csv", roots=[str(src)])
    assert e.value.key == "inv_export_in_source"


def test_scan_skips_symlinks_and_reports(tmp_path):
    src = tree(tmp_path / "src", ["a.txt"])
    outside = tmp_path / "outside"
    F.write(outside / "geheim.txt", b"s")
    try:
        (src / "sl").symlink_to(outside)
        (src / "sf.txt").symlink_to(outside / "geheim.txt")
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks nicht moeglich")
    rows, issues = run([src])
    assert [r["rel_path"] for r in rows] == ["a.txt"] and {i["key"] for i in issues} == {"issue_symlink"}


def test_dst_and_epoch_timestamps(tmp_path, monkeypatch):
    import calendar
    if not hasattr(time, "tzset"):
        pytest.skip("tzset fehlt")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    try:
        p = F.write(tmp_path / "d" / "d.txt", b"x")
        for t, exp in (((2021, 3, 28, 0, 30, 0), ("2021-03-28", "01:30:00")), ((2021, 3, 28, 1, 30, 0), ("2021-03-28", "03:30:00")),
                       ((2021, 10, 31, 0, 30, 0), ("2021-10-31", "02:30:00"))):
            ts = calendar.timegm(t)
            os.utime(p, (ts, ts))
            r = run([tmp_path / "d"], "none", False)[0][0]
            assert (r["mtime_date"], r["mtime_time"]) == exp
        os.utime(p, (0, 0))                                          # 1970 = "nie gesetzt" -> leer, nie ein falsches Datum
        r = run([tmp_path / "d"], "none", False)[0][0]
        assert r["mtime_date"] is None and r["mtime_ns"] == 0
        assert r["created_date"] is None or sys.platform != "linux"  # Linux: kein Erstelldatum erfinden
    finally:
        monkeypatch.undo()
        time.tzset()


def test_ods_content_is_compressed(tmp_path):
    import zipfile
    s = ex.Sheet("T", ["a"], ["text"], [["gleichgleichgleich" * 5]] * 500)
    f = ex.export([s], str(tmp_path), "c", "ods").files[0]
    with zipfile.ZipFile(f) as z:
        info = z.getinfo("content.xml")
        assert info.compress_type == zipfile.ZIP_DEFLATED and info.compress_size < info.file_size / 3
        assert z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED and z.namelist()[0] == "mimetype"


def test_default_export_dir_avoids_scanned_folders(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from sortybox.gui.inventorypage import default_export_dir
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    assert default_export_dir([]) == str(home / "Documents")
    d = default_export_dir([str(home / "Documents")])      # Dokumente wird gescannt -> anderer Ordner
    assert d != str(home / "Documents") and not d.startswith(str(home / "Documents") + os.sep)
