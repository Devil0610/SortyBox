"""Schnellsortierung: ein Ordner, ohne Filter, alles in Unterordner nach Art. Nichts wird umbenannt, nichts als Muell eingestuft.

Die Schnellsortierung ist nur eine fertige Einstellung (Config). Alles Weitere (Vorschau, Pruefung, Rueckgaengig) ist wie sonst."""
from __future__ import annotations

from . import rules as R
from .config import Config, default_category
from .models import CATEGORIES

DETAILS = ("type", "type_year")
# Bei "Art + Jahr" gibt es je Art genau eine zweite Ebene (Installer haben kein Jahr, dort die Endung).
YEAR_TEMPLATE = {"images": "{Jahr}", "music": "{Jahr}", "video": "{Jahr}", "forms": "{Jahr}", "installers": "{Endung}", "files": "{Jahr}"}


def quick_config(source: str, mode: str = "move", detail: str = "type", whole_folders: bool = True, lang: str = "de") -> Config:
    """Alles im Ordner `source` in Unterordner (Bilder, Musik, Videos, Formulare, Installer, Dateien, Spiele) einsortieren."""
    if detail not in DETAILS:
        raise ValueError(f"unknown detail: {detail}")
    cfg = Config(sources=[source] if source else [], layout="in_source", mode=mode, lang=lang,
                 sort_files=True, sort_folders=bool(whole_folders))
    for c in CATEGORIES:
        cc = default_category(c)
        cc.enabled = True
        cc.folder_template = YEAR_TEMPLATE[c] if detail == "type_year" else ""
        cc.name_template = "{Name}"                       # Dateinamen bleiben, wie sie sind
        cc.junk = R.JunkOptions(broken=False).to_dict()   # kein Filter, nichts wird als Muell eingestuft
        cc.dup_exact = False
        cc.dup_similar = "off"
        cc.rules = []
        cc.use_musicbrainz = False
        cc.files_all = True
        cfg.categories[c] = cc
    return cfg
