"""Gemeinsamer Zustand der Oberflaeche."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ..core.config import Config
from ..core.journal import RunStore
from ..core.models import Plan
from .settings import UiSettings


class AppState(QObject):
    planChanged = Signal()
    configChanged = Signal()
    runFinished = Signal(str)       # run_id
    settingsChanged = Signal()

    def __init__(self, settings: UiSettings, cfg: Config):
        super().__init__()
        self.settings = settings
        self.cfg = cfg
        self.plan: Plan | None = None
        self.store: RunStore | None = None
        self.last_result = None
        self.last_report: dict | None = None
        self.running = False
        self.quick_active = False      # Schnellsortierung steckt gerade in cfg: nie als Nutzer-Einstellung speichern

    def save(self) -> None:
        from .settings import save_settings
        save_settings(self.settings, None if self.quick_active else self.cfg)
