"""Erzeugt die mitgelieferten Profile (JSON). Aufruf: python tools/make_profiles.py"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "sortybox" / "profiles"
OUT.mkdir(parents=True, exist_ok=True)
JUNK0 = {"broken": True, "small_image_px": 0, "small_image_kb": 0, "short_audio_s": 0, "short_video_s": 0, "blurry_below": 0.0, "dark_below": 0.0}


def j(**kw):
    d = dict(JUNK0)
    d.update(kw)
    return d


P = [
    ("images_year_month", "images", "Nach Jahr und Monat", "By year and month",
     "Fotos nach Aufnahmedatum (Jahr/Monat), Originalnamen bleiben.", "Photos by capture date (year/month), original names stay.",
     {"folder_template": "{Jahr}/{Monat}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("images_camera", "images", "Nach Kamera und Jahr", "By camera and year",
     "Ordner je Kamera/Handy, darin das Jahr.", "One folder per camera/phone, then the year.",
     {"folder_template": "{Kamera}/{Jahr}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("images_type_year", "images", "Nach Typ (Foto/Screenshot/Download)", "By type (photo/screenshot/download)",
     "Trennt Fotos, Screenshots, Downloads und RAW.", "Separates photos, screenshots, downloads and RAW.",
     {"folder_template": "{Typ}/{Jahr}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("images_cleanup", "images", "Aufraeumen: Muell aussortieren", "Clean-up: sort out junk",
     "Jahr/Monat plus Muell: winzige, sehr unscharfe, sehr dunkle Bilder und aehnliche Duplikate (nur Vorschlaege).",
     "Year/month plus junk: tiny, very blurry, very dark images and similar duplicates (suggestions only).",
     {"folder_template": "{Jahr}/{Monat}", "name_template": "{Name}",
      "junk": j(small_image_px=200, small_image_kb=20, blurry_below=15.0, dark_below=25.0), "dup_exact": True, "dup_similar": "strict"}),
    ("music_year_artist_album", "music", "Jahr / Interpret / Album", "Year / artist / album",
     "Wie das Musik-Tool: Jahr, Interpret, Album; Datei: Interpret - Titel.", "Like the music tool: year, artist, album; file: Artist - Title.",
     {"folder_template": "{Jahr}/{Interpret}/{Album}", "name_template": "{Interpret} - {Titel}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("music_artist_album", "music", "Interpret / Album", "Artist / album",
     "Ohne Jahres-Ebene; Dateinamen bleiben.", "No year level; file names stay.",
     {"folder_template": "{Interpret}/{Album}", "name_template": "{Nr} {Titel}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("music_cleanup", "music", "Aufraeumen: kurze Clips und Duplikate", "Clean-up: short clips and duplicates",
     "Titel unter 30 Sekunden und gleiche Songs in anderer Qualitaet (nur Vorschlaege).",
     "Tracks under 30 seconds and the same song in other quality (suggestions only).",
     {"folder_template": "{Jahr}/{Interpret}/{Album}", "name_template": "{Interpret} - {Titel}", "junk": j(short_audio_s=30),
      "dup_exact": True, "dup_similar": "strict"}),
    ("video_type_year", "video", "Nach Typ und Jahr", "By type and year",
     "Serien, Filme, eigene Aufnahmen getrennt.", "Series, movies, own recordings separated.",
     {"folder_template": "{Typ}/{Jahr}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("video_resolution", "video", "Nach Aufloesung", "By resolution",
     "4K, Full HD, HD, SD getrennt (braucht ffprobe).", "4K, Full HD, HD, SD separated (needs ffprobe).",
     {"folder_template": "{Aufloesung}/{Jahr}", "name_template": "{Name}", "junk": j(short_video_s=3), "dup_exact": True, "dup_similar": "off"}),
    ("forms_type_year", "forms", "Nach Typ und Jahr", "By type and year",
     "Ausfuellbare Formulare, Vorlagen und Dokumente getrennt.", "Fillable forms, templates and documents separated.",
     {"folder_template": "{Typ}/{Jahr}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("installers_program", "installers", "Nach Programm", "By program",
     "Ein Ordner je Programm, Installer werden nie ausgefuehrt.", "One folder per program; installers are never executed.",
     {"folder_template": "{Programm}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("installers_platform", "installers", "Nach System und Hersteller", "By system and vendor",
     "Windows/macOS/Linux, dann Hersteller.", "Windows/macOS/Linux, then vendor.",
     {"folder_template": "{Plattform}/{Hersteller}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off"}),
    ("files_by_ext", "files", "Nach Endung", "By extension",
     "Ein Ordner je Dateityp.", "One folder per file type.",
     {"folder_template": "{Endung}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off", "files_exts": [".zip", ".rar", ".7z"]}),
    ("files_by_year", "files", "Nach Jahr und Endung", "By year and extension",
     "Jahr, dann Dateityp.", "Year, then file type.",
     {"folder_template": "{Jahr}/{Endung}", "name_template": "{Name}", "junk": j(), "dup_exact": True, "dup_similar": "off", "files_exts": [".zip", ".rar", ".7z"]}),
]
for pid, cat, nde, nen, dde, den, settings in P:
    doc = {"sortybox_profile": 1, "id": pid, "category": cat, "name": {"de": nde, "en": nen}, "description": {"de": dde, "en": den},
           "settings": settings}
    (OUT / f"{pid}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", "utf-8")
print(len(P), "Profile geschrieben")
