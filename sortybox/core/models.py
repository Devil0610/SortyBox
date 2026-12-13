"""Datenmodelle (sprachneutral: Gruende sind Schluessel, die die Oberflaeche uebersetzt)."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

CATEGORIES = ("images", "music", "video", "forms", "installers", "files")

# Feste (deutsche) Ordnernamen fuer den Muelleimer, unabhaengig von der Oberflaechensprache
TRASH_CATEGORY_DIR = {
    "images": "Bilder", "music": "Musik", "video": "Videos",
    "forms": "Formulare", "installers": "Installer", "files": "Dateien", "games": "Spiele",
}

PLAN_KINDS = CATEGORIES + ("games",)   # alles, was in einem Plan als Kategorie vorkommen kann

# Ordnerarten, die als Ganzes einsortiert werden koennen (Spiele gibt es nur als Ordner)
FOLDER_KINDS = ("images", "music", "video", "forms", "installers", "games")
# Standard-Unterordner im Quellordner ("in den Ordner selbst sortieren")
SUBFOLDER_NAMES = dict(TRASH_CATEGORY_DIR)


@dataclass
class FileRec:
    path: str
    root: str            # Quellordner, unter dem die Datei gefunden wurde
    category: str
    size: int
    mtime: float
    ext: str             # klein, mit Punkt
    meta: dict[str, Any] = field(default_factory=dict)
    broken: bool = False
    broken_reason: str = ""

    @property
    def name(self) -> str:
        import os
        return os.path.basename(self.path)

    @property
    def stem(self) -> str:
        import os
        return os.path.splitext(os.path.basename(self.path))[0]


@dataclass
class PlanItem:
    action: str            # aktuell: move | copy | trash | skip
    src: str
    dst: str               # aktuelles Ziel; leer bei skip
    category: str
    root: str
    reason: str            # Schluessel (aktueller Grund)
    reason_args: dict[str, Any] = field(default_factory=dict)
    size: int = 0
    mtime: float = 0.0
    selected: bool = True
    # Grundzustand (ohne Duplikat-Bestaetigung) und Ziele
    sort_action: str = "skip"       # move | copy | skip | trash
    sort_dst: str = ""
    trash_dst: str = ""
    sort_reason: str = ""
    sort_reason_args: dict[str, Any] = field(default_factory=dict)
    fixed: bool = False             # durch Regel entschieden (Muell/uebergehen), nicht durch Duplikat-Gruppen
    groups: list[int] = field(default_factory=list)
    meta_view: dict[str, Any] = field(default_factory=dict)   # nur zur Anzeige (Jahr, Kamera, ...)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "PlanItem":
        return PlanItem(**d)


@dataclass
class DupGroup:
    id: int
    kind: str                # exact | similar
    category: str
    members: list[str]       # Quellpfade (bei 'similar': Stellvertreter je exakter Gruppe)
    keeper: str              # Vorschlag bzw. Wahl
    confirmed: bool = False  # erst nach Bestaetigung wandern die uebrigen in den Muelleimer
    expands: dict[str, list[str]] = field(default_factory=dict)  # Stellvertreter -> alle exakten Zwillinge (inkl. ihm selbst)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "DupGroup":
        return DupGroup(**d)


@dataclass
class Plan:
    run_id: str
    mode: str                          # move | copy
    items: list[PlanItem] = field(default_factory=list)
    groups: list[DupGroup] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)   # {"key":..., "args":{...}}
    trash_dirs: list[str] = field(default_factory=list)
    units: list[dict[str, Any]] = field(default_factory=list)   # als Ganzes sortierte Ordner: {src, dst, kind, empty}
    verify_mode: str = "full"
    config: dict[str, Any] = field(default_factory=dict)
    created: float = 0.0

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id, "mode": self.mode, "verify_mode": self.verify_mode,
            "items": [i.to_dict() for i in self.items], "groups": [g.to_dict() for g in self.groups],
            "issues": self.issues, "trash_dirs": self.trash_dirs, "units": self.units, "config": self.config, "created": self.created,
        }

    @staticmethod
    def from_dict(d: dict) -> "Plan":
        return Plan(
            run_id=d["run_id"], mode=d["mode"], verify_mode=d.get("verify_mode", "full"),
            items=[PlanItem.from_dict(i) for i in d["items"]], groups=[DupGroup.from_dict(g) for g in d["groups"]],
            issues=d.get("issues", []), trash_dirs=d.get("trash_dirs", []), units=d.get("units", []), config=d.get("config", {}),
            created=d.get("created", 0.0),
        )

    def stats(self) -> dict[str, int]:
        s = {"move": 0, "copy": 0, "trash": 0, "skip": 0, "selected": 0, "total": len(self.items)}
        for i in self.items:
            s[i.action] = s.get(i.action, 0) + 1
            if i.selected and i.action != "skip":
                s["selected"] += 1
        return s
