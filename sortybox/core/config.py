"""Einstellungen eines Sortierlaufs + Pruefung (Fehler werden VOR dem Scannen gemeldet)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from typing import Any

from . import rules as R
from . import templates as T
from .categories import normalize_ext_list
from .models import CATEGORIES, FOLDER_KINDS, SUBFOLDER_NAMES
from .safety import TRASH_NAME, is_fs_root, is_within, key, norm, protected_reason


class ConfigError(Exception):
    def __init__(self, errors: list[dict]):
        super().__init__("; ".join(e["key"] for e in errors))
        self.errors = errors


@dataclass
class CategoryConfig:
    enabled: bool = False
    dest_root: str = ""
    folder_template: str = ""
    name_template: str = ""
    junk: dict = field(default_factory=dict)
    rules: list = field(default_factory=list)
    dup_exact: bool = True
    dup_similar: str = "off"          # off | strict | normal | loose
    files_exts: list = field(default_factory=list)
    files_all: bool = True            # nur Kategorie "Dateien": alle uebrigen Dateien, keine Endung noetig
    use_musicbrainz: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict, cat: str) -> "CategoryConfig":
        c = default_category(cat)
        for k, v in (d or {}).items():
            if hasattr(c, k):
                setattr(c, k, v)
        if d and "files_all" not in d and d.get("files_exts"):
            c.files_all = False           # alte Einstellung mit gewaehlten Endungen bleibt so
        return c


def default_category(cat: str) -> CategoryConfig:
    return CategoryConfig(enabled=False, folder_template=T.DEFAULT_FOLDER[cat], name_template=T.DEFAULT_NAME[cat],
                          junk=R.JunkOptions().to_dict())


@dataclass
class FolderConfig:
    """Einstellungen fuer das Sortieren GANZER Ordner (Spieleordner, Bilderordner, ...)."""
    kinds: list = field(default_factory=lambda: list(FOLDER_KINDS))   # welche Ordnerarten erkannt werden
    dests: dict = field(default_factory=dict)                          # Ordnerart -> Zielordner (eigene Zielordner)
    min_share: int = 80               # Prozent der Dateien, die zur Art passen muessen
    min_files: int = 3                # so viele Dateien muss ein Ordner mindestens enthalten
    max_depth: int = 3                # 1 = nur direkte Unterordner, mehr = auch tiefer suchen
    cleanup_empty: bool = True        # nach dem Verschieben die leeren Ordner im Quellordner entfernen

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "FolderConfig":
        f = FolderConfig()
        for k, v in (d or {}).items():
            if hasattr(f, k):
                setattr(f, k, v)
        return f


@dataclass
class Config:
    sources: list = field(default_factory=list)
    categories: dict = field(default_factory=dict)       # Kategorie -> CategoryConfig
    mode: str = "move"                                   # move | copy
    trash_mode: str = "local"                            # local | central
    trash_central: str = ""
    verify_mode: str = "full"                            # full | fast
    deep_check: bool = False
    lang: str = "de"
    confirmed_roots: list = field(default_factory=list)  # Laufwerks-Wurzeln, die der Nutzer bestaetigt hat
    sort_files: bool = True                              # einzelne Dateien sortieren
    sort_folders: bool = False                           # ganze Ordner sortieren
    layout: str = "custom"                               # custom (eigene Zielordner) | in_source (Unterordner im Quellordner)
    folder: FolderConfig = field(default_factory=FolderConfig)

    def __post_init__(self):
        for c in CATEGORIES:
            self.categories.setdefault(c, default_category(c))

    def enabled_categories(self) -> list[str]:
        """Angehakte Dateikategorien (unabhaengig davon, ob Dateien einzeln sortiert werden)."""
        return [c for c in CATEGORIES if self.categories[c].enabled]

    def active_categories(self) -> list[str]:
        """Dateikategorien, die im Lauf wirklich einzeln sortiert werden."""
        return self.enabled_categories() if self.sort_files else []

    def active_folder_kinds(self) -> list[str]:
        return [k for k in FOLDER_KINDS if k in self.folder.kinds] if self.sort_folders else []

    def to_dict(self) -> dict:
        d = asdict(self)
        d["categories"] = {k: v.to_dict() for k, v in self.categories.items()}
        d["folder"] = self.folder.to_dict()
        return d

    @staticmethod
    def from_dict(d: dict) -> "Config":
        cfg = Config()
        for k, v in (d or {}).items():
            if k == "categories":
                for cat, cd in v.items():
                    if cat in CATEGORIES:
                        cfg.categories[cat] = CategoryConfig.from_dict(cd, cat)
            elif k == "folder":
                cfg.folder = FolderConfig.from_dict(v)
            elif hasattr(cfg, k):
                setattr(cfg, k, v)
        return cfg


def rules_of(cc: CategoryConfig, cat: str) -> list[dict]:
    """Eingebaute Muell-Schalter + eigene Regeln (eigene gelten nur fuer diese Kategorie, falls nicht anders gesetzt)."""
    out = R.JunkOptions.from_dict(cc.junk).to_rules()
    for r in cc.rules:
        r = dict(r)
        if not r.get("categories") or r.get("categories") == ["*"]:
            r["categories"] = [cat]
        out.append(r)
    return out


def trash_base(config: Config, root: str, cat: str) -> str:
    from .models import TRASH_CATEGORY_DIR
    if config.trash_mode == "central":
        return os.path.join(config.trash_central, TRASH_CATEGORY_DIR[cat])
    return os.path.join(root, TRASH_NAME, TRASH_CATEGORY_DIR[cat])


def first_source(config: Config) -> str:
    for s in config.sources:
        if s and str(s).strip():
            return norm(s)
    return ""


def dest_for(config: Config, kind: str) -> str:
    """Zielordner bei 'in den Quellordner sortieren': <Quellordner>/<Bilder|Videos|...>."""
    src = first_source(config)
    return os.path.join(src, SUBFOLDER_NAMES[kind]) if src else ""


def file_dest(config: Config, cat: str) -> str:
    """Zielordner einer Dateikategorie (Datei-Sortierung)."""
    if config.layout == "in_source":
        return dest_for(config, cat)
    return config.categories[cat].dest_root


def folder_dest(config: Config, kind: str) -> str:
    """Zielordner einer Ordnerart: eigener Eintrag, sonst der der gleichnamigen Dateikategorie."""
    if config.layout == "in_source":
        return dest_for(config, kind)
    return config.folder.dests.get(kind, "") or (config.categories[kind].dest_root if kind in config.categories else "")


def validate_config(config: Config) -> list[dict]:
    """Gibt eine Liste von Fehlern zurueck ({'key','args'}); leer = in Ordnung."""
    errs: list[dict] = []

    def err(key: str, **args: Any):
        errs.append({"key": key, "args": args})

    if config.mode not in ("move", "copy"):
        err("cfg_bad_mode")
    if config.trash_mode not in ("local", "central"):
        err("cfg_bad_trash_mode")
    if config.verify_mode not in ("full", "fast"):
        err("cfg_bad_verify")
    if config.layout not in ("custom", "in_source"):
        err("cfg_bad_layout")
    fc = config.folder
    if not config.active_categories() and not (config.sort_folders and config.active_folder_kinds()):
        err("cfg_no_category")
    if config.sort_folders:
        if not 1 <= int(fc.min_share) <= 100:
            err("cfg_bad_folder_share")
        if int(fc.min_files) < 1:
            err("cfg_bad_folder_files")
        if not 1 <= int(fc.max_depth) <= 50:
            err("cfg_bad_folder_depth")
    if not config.sources:
        err("cfg_no_sources")
    sources = []
    for s in config.sources:
        if not s or not str(s).strip():
            continue
        p = norm(s)
        if not os.path.isdir(p):
            err("cfg_source_missing", path=s)
            continue
        why = protected_reason(p)
        if why:
            err("cfg_source_protected", path=p, why=why)
            continue
        if is_fs_root(p) and not any(norm(c) == p for c in config.confirmed_roots):
            err("cfg_root_needs_confirm", path=p)
        sources.append(p)
    central = ""
    if config.trash_mode == "central":
        if not config.trash_central.strip():
            err("cfg_central_missing")
        else:
            central = norm(config.trash_central)
            if protected_reason(central):
                err("cfg_trash_protected", path=central)
            for s in sources:
                if is_within(s, central):
                    err("cfg_trash_contains_source", path=central, source=s)
    def check_dest(raw: str, missing_key: str, **margs: Any) -> None:
        if not raw.strip():
            err(missing_key, **margs)
            return
        d = norm(raw)
        if protected_reason(d):
            err("cfg_dest_protected", path=d)
        if is_fs_root(d):
            err("cfg_dest_is_root", path=d)
        for s_ in sources:
            if is_within(s_, d) and key(s_) != key(d):  # Ziel == Quelle (an Ort und Stelle sortieren) ist erlaubt
                err("cfg_dest_contains_source", path=d, source=s_)
        if central and (is_within(d, central) or is_within(central, d)):
            err("cfg_dest_trash_overlap", path=d)
        for s_ in sources:
            if is_within(d, os.path.join(s_, TRASH_NAME)):
                err("cfg_dest_in_trash", path=d)

    try:
        home = norm(os.path.expanduser("~"))
        if any(str(s_).strip() and key(norm(s_)) == key(home) for s_ in config.sources):
            err("cfg_source_is_home")           # den ganzen Benutzerordner zu sortieren ist fast immer ein Versehen
    except (OSError, ValueError):
        pass
    if config.layout == "in_source" and len(sources) != 1:
        err("cfg_inplace_one_source")
    else:
        for cat in config.active_categories():
            check_dest(file_dest(config, cat), "cfg_no_dest", cat=cat)
        for kind in config.active_folder_kinds():
            check_dest(folder_dest(config, kind), "cfg_no_dest", cat=kind)
    for cat in config.active_categories():
        cc = config.categories[cat]
        try:
            T.validate_template(cat, cc.folder_template, "folder")
            T.validate_template(cat, cc.name_template, "name")
        except T.TemplateError as e:
            err(e.key, cat=cat, **e.args_)
        if cc.dup_similar not in ("off", "strict", "normal", "loose"):
            err("cfg_bad_similar", cat=cat)
        if cat == "files" and not cc.files_all and not normalize_ext_list(cc.files_exts):
            err("cfg_files_no_ext")
        for r in cc.rules:
            try:
                R.validate_rule(r)
            except R.RuleError as e:
                err(e.key, cat=cat, **e.args_)
    return errs
