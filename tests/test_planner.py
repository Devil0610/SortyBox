from pathlib import Path

import pytest
from PIL import Image, ImageDraw

import factory as F
from conftest import make_config
from sortybox.core import executor, journal, plan_ops, planner
from sortybox.core.hashing import Cancelled


def pattern(path: Path, size=(320, 240), seed=1):
    import random
    rnd = random.Random(seed)
    im = Image.new("RGB", size, (rnd.randint(0, 255),) * 3)
    d = ImageDraw.Draw(im)
    for _ in range(12):
        x0, y0 = rnd.randint(0, size[0] - 40), rnd.randint(0, size[1] - 40)
        d.rectangle([x0, y0, x0 + rnd.randint(20, 120), y0 + rnd.randint(20, 120)], fill=tuple(rnd.randint(0, 255) for _ in range(3)))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def run(plan):
    store = journal.RunStore(plan.run_id)
    store.create(plan)
    return store, executor.execute(plan, store)


# ------------------------------------------------------------ Bilder
def test_image_meta_and_templates(work):
    src, dest = work / "in", work / "out"
    F.make_image(src / "kamera.jpg", seed=1, exif={"make": "Canon", "model": "Canon EOS 80D", "date": "2021:12:24 18:00:00", "gps": (54.5, 9.6)})
    F.make_image(src / "Screenshot 2022.png", seed=2, fmt="PNG")
    F.make_image(src / "zufall.jpg", seed=3)
    cfg = make_config([src], {"images": dest})
    cfg.categories["images"].folder_template = "{Jahr}/{Typ}/{Kamera}/{Ort}"
    plan = planner.build_plan(cfg)
    got = {Path(i.src).name: Path(i.dst).relative_to(dest).parent.as_posix() for i in plan.items}
    assert got["kamera.jpg"] == "2021/Fotos/Canon EOS 80D/54.5N_9.6E"
    assert got["Screenshot 2022.png"].split("/")[1] == "Screenshots"
    assert got["zufall.jpg"].split("/")[1] == "Downloads"


def test_quality_junk_blur_dark_small(work):
    src, dest = work / "in", work / "out"
    F.make_image(src / "scharf.jpg", seed=1)
    F.make_image(src / "unscharf.jpg", seed=1, blur=6)
    F.make_image(src / "dunkel.jpg", seed=2, dark=True)
    F.make_image(src / "winzig.jpg", size=(30, 30), seed=3)
    F.write(src / "kaputt.jpg", b"das ist kein bild" * 100)
    F.write(src / "leer.png", b"")
    cfg = make_config([src], {"images": dest})
    j = cfg.categories["images"].junk
    j.update(small_image_px=100, blurry_below=60.0, dark_below=40.0)
    plan = planner.build_plan(cfg)
    act = {Path(i.src).name: (i.action, i.reason) for i in plan.items}
    assert act["scharf.jpg"][0] == "move"
    assert act["unscharf.jpg"] == ("trash", "junk_blurry")
    assert act["dunkel.jpg"] == ("trash", "junk_dark")
    assert act["winzig.jpg"] == ("trash", "junk_small_image")
    assert act["kaputt.jpg"] == ("trash", "junk_broken")
    assert act["leer.png"] == ("trash", "junk_broken")


def test_unreadable_but_unsupported_formats_are_never_junk(work):
    src, dest = work / "in", work / "out"
    F.write(src / "foto.heic", b"fakeheic" * 50)  # Pillow kann HEIC evtl. nicht lesen -> trotzdem kein Muell
    F.write(src / "roh.cr2", b"raw" * 50)
    plan = planner.build_plan(make_config([src], {"images": dest}))
    assert {i.action for i in plan.items} == {"move"}


def test_dest_inside_source_not_rescanned(work):
    src = work / "in"
    F.make_image(src / "a.jpg", seed=1, exif={"date": "2020:01:01 00:00:00"})
    cfg = make_config([src], {"images": src / "Sortiert"})
    p1 = planner.build_plan(cfg)
    run(p1)
    p2 = planner.build_plan(cfg)
    assert p2.items == []  # alles ist schon sortiert und liegt im ausgeschlossenen Zielordner


def test_already_in_place_is_skipped(work):
    src = work / "in"
    F.make_image(src / "2020" / "01" / "a.jpg", seed=1, exif={"date": "2020:01:15 10:00:00"})
    cfg = make_config([src], {"images": src})
    cfg.categories["images"].folder_template = "{Jahr}/{Monat}"
    plan = planner.build_plan(cfg)
    assert plan.items[0].action == "skip" and plan.items[0].reason == "already_sorted"


def test_name_collisions_never_overwrite(work):
    src, dest = work / "in", work / "out"
    F.make_image(src / "a" / "foto.jpg", seed=1, exif={"date": "2020:05:05 10:00:00"})
    F.make_image(src / "b" / "foto.jpg", seed=2, exif={"date": "2020:05:20 10:00:00"})
    F.make_image(dest / "2020" / "05" / "foto.jpg", seed=9)  # existiert schon im Ziel
    before = F.all_hashes(src, dest)
    plan = planner.build_plan(make_config([src], {"images": dest}))
    dsts = {Path(i.dst).name for i in plan.items}
    assert dsts == {"foto (2).jpg", "foto (3).jpg"}
    run(plan)
    assert F.all_hashes(src, dest) == before and len(list((dest / "2020" / "05").iterdir())) == 3


# ------------------------------------------------------------ Musik
def test_music_layout_va_alias_and_no_mtime_year(work):
    src, dest = work / "in", work / "out"
    F.make_mp3(src / "1.mp3", artist="Beatles", title="Help!", album="Help!", year="1965", freq=300)
    F.make_mp3(src / "2.mp3", artist="Beatles", title="Yesterday", album="Help!", year="1965", freq=310)
    F.make_mp3(src / "3.mp3", artist="A", title="Hit1", album="Sampler X", year="1999", albumartist="Various Artists", freq=320)
    F.make_mp3(src / "4.mp3", artist="B", title="Hit2", album="Sampler X", year="2003", albumartist="Various Artists", freq=330)
    F.make_mp3(src / "5.mp3", title="Ohne Interpret", freq=340)
    aliases = {"beatles": "The Beatles"}
    plan = planner.build_plan(make_config([src], {"music": dest}), aliases=aliases)
    rel = {Path(i.src).name: Path(i.dst).relative_to(dest).as_posix() for i in plan.items}
    assert rel["1.mp3"] == "1965/The Beatles/Help!/The Beatles - Help!.mp3"
    assert rel["2.mp3"].startswith("1965/The Beatles/Help!/")
    assert rel["3.mp3"] == "2003/Verschiedene Interpreten/Sampler X/Verschiedene Interpreten - Hit1.mp3"
    assert rel["4.mp3"].startswith("2003/Verschiedene Interpreten/Sampler X/")
    assert rel["5.mp3"].startswith("Unbekanntes Jahr/Unbekannter Interpret/")  # niemals das Datei-Datum als Songjahr


def test_music_remix_stays_in_title(work):
    src, dest = work / "in", work / "out"
    F.make_mp3(src / "x.mp3", artist="DJ X", title="Song (Club Remix)", album="Singles", year="2010")
    plan = planner.build_plan(make_config([src], {"music": dest}))
    assert plan.items[0].dst.endswith("DJ X - Song (Club Remix).mp3")


def test_musicbrainz_year_only_exact_title(work):
    from sortybox.core.musicbrainz import YearLookup
    src, dest = work / "in", work / "out"
    F.make_mp3(src / "x.mp3", artist="DJ X", title="Song (Club Remix)", album="")
    calls = []

    def fetch(url):
        calls.append(url)
        return {"recordings": [{"title": "Song", "first-release-date": "1999-01-01"},          # Original: darf NICHT zaehlen
                               {"title": "Song (Club Remix)", "first-release-date": "2004-05-06"}]}
    cfg = make_config([src], {"music": dest})
    cfg.categories["music"].use_musicbrainz = True
    plan = planner.build_plan(cfg, mb=YearLookup(fetch=fetch, sleep=0))
    assert "/2004/" in plan.items[0].dst.replace("\\", "/") and len(calls) == 1


def test_musicbrainz_offline_does_not_crash(work):
    from sortybox.core.musicbrainz import YearLookup
    src, dest = work / "in", work / "out"
    F.make_mp3(src / "x.mp3", artist="DJ X", title="Song")

    def boom(url):
        raise OSError("offline")
    cfg = make_config([src], {"music": dest})
    cfg.categories["music"].use_musicbrainz = True
    plan = planner.build_plan(cfg, mb=YearLookup(fetch=boom, sleep=0))
    assert plan.items[0].action == "move" and "Unbekanntes Jahr" in plan.items[0].dst


# ------------------------------------------------------------ Video / Formulare / Installer / Dateien
def test_video_forms_installers_files(work):
    src, dest = work / "in", work / "out"
    F.make_video(src / "Serie.S02E05.mkv", creation_time="2020-03-04T10:00:00Z")
    F.make_video(src / "IMG_0001.mp4")
    F.make_pdf(src / "antrag.pdf", fillable=True)
    F.make_pdf(src / "brief.pdf")
    F.write(src / "Firefox Setup 120.0.1.exe", b"MZ" + b"0" * 200)
    F.write(src / "tool_1.5.deb", b"deb")
    F.write(src / "backup.zip", b"PK")
    F.write(src / "musik.xyz", b"?")
    cfg = make_config([src], {c: work / "out" / c for c in ("video", "forms", "installers", "files")})
    cfg.categories["files"].files_exts = ["zip", ".rar"]
    cfg.categories["files"].files_all = False
    plan = planner.build_plan(cfg)
    rel = {Path(i.src).name: i.dst.replace("\\", "/").split("/out/")[1] for i in plan.items}
    assert rel["Serie.S02E05.mkv"] == "video/2020/Serien/Serie.S02E05.mkv"
    assert rel["IMG_0001.mp4"].startswith("video/") and "/Eigene Aufnahmen/" in rel["IMG_0001.mp4"]
    assert rel["antrag.pdf"] == "forms/Formulare (ausfüllbar)/" + rel["antrag.pdf"].split("/", 2)[2]
    assert "/Dokumente/" in rel["brief.pdf"]
    assert rel["Firefox Setup 120.0.1.exe"].startswith("installers/Firefox/") or rel["Firefox Setup 120.0.1.exe"].startswith("installers/Firefox Setup")
    assert rel["tool_1.5.deb"] == "installers/tool/tool_1.5.deb"
    assert rel["backup.zip"] == "files/ZIP/backup.zip"
    assert "musik.xyz" not in rel  # nicht gewaehlte Endung bleibt unberuehrt


def test_installers_are_never_executed(work, monkeypatch):
    import subprocess
    src, dest = work / "in", work / "out"
    F.write(src / "setup.exe", b"MZ" * 100)
    calls = []
    orig = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(a) or orig(*a, **k))
    planner.build_plan(make_config([src], {"installers": dest}))
    assert not any("setup.exe" in str(c) and "ffprobe" not in str(c) for c in calls)


def test_copy_mode_leaves_originals_and_junk_not_copied(work):
    src, dest = work / "in", work / "out"
    F.make_image(src / "a.jpg", seed=1, exif={"date": "2020:01:01 00:00:00"})
    F.write(src / "leer.jpg", b"")
    before = F.all_hashes(src)
    plan = planner.build_plan(make_config([src], {"images": dest}, mode="copy"))
    assert {(Path(i.src).name, i.action) for i in plan.items} == {("a.jpg", "copy"), ("leer.jpg", "skip")}
    store, res = run(plan)
    assert res.failed == 0
    assert F.all_hashes(src) == before and (dest / "2020" / "01" / "a.jpg").exists()
    assert not (src / "Mülleimer").exists()


def test_cancel_during_scan(work):
    import threading
    src = work / "in"
    for i in range(5):
        F.make_image(src / f"{i}.jpg", seed=i, size=(40, 40))
    ev = threading.Event()
    ev.set()
    with pytest.raises(Cancelled):
        planner.build_plan(make_config([src], {"images": work / "o"}), cancel=ev)
