"""Programm-Einstellungen (Aussehen, Sprache, zuletzt benutzte Konfiguration)."""
from __future__ import annotations

import json
import locale
from dataclasses import dataclass, field, asdict

from .. import paths
from ..core.config import Config


@dataclass
class UiSettings:
    lang: str = "auto"                 # auto | de | en
    theme: str = "auto"                # auto | light | dark | contrast
    font_scale: int = 100              # Prozent
    readable_font: bool = False
    roomy: bool = False
    reduce_motion: bool = False
    sorty_tips: bool = True
    thick_focus: bool = True
    history_count: int = 3
    welcome_done: bool = False
    update_check: str = "unset"        # unset | auto | off
    inv_roots: list = field(default_factory=list)
    inv_hash: str = "fast"
    inv_read_meta: bool = True
    inv_auto_save: bool = True
    inv_fmt: str = "xlsx"
    inv_export_dir: str = ""
    config: dict = field(default_factory=dict)

    def effective_lang(self) -> str:
        if self.lang in ("de", "en"):
            return self.lang
        try:
            loc = (locale.getlocale()[0] or locale.getdefaultlocale()[0] or "") if hasattr(locale, "getdefaultlocale") else ""
        except Exception:
            loc = ""
        return "de" if str(loc).lower().startswith("de") else "en"


def load_settings() -> UiSettings:
    s = UiSettings()
    try:
        d = json.loads(paths.settings_file().read_text("utf-8"))
        for k, v in d.items():
            if hasattr(s, k):
                setattr(s, k, v)
    except (OSError, ValueError):
        pass
    s.font_scale = max(80, min(220, int(s.font_scale)))
    s.history_count = max(1, min(50, int(s.history_count)))
    return s


def save_settings(s: UiSettings, cfg: Config | None = None) -> None:
    if cfg is not None:
        d = cfg.to_dict()
        d["confirmed_roots"] = []   # Laufwerks-Bestaetigungen gelten nie dauerhaft
        s.config = d
    try:
        f = paths.settings_file()
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(s), ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(f)
    except OSError:
        pass


def load_config(s: UiSettings) -> Config:
    try:
        return Config.from_dict(s.config) if s.config else Config()
    except Exception:
        return Config()
