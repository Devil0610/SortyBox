"""Hintergrund-Aufgaben: die Oberflaeche friert nie ein; Abbrechen und Pausieren sind jederzeit moeglich."""
from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

from ..core.hashing import Cancelled


class TaskRunner(QObject):
    progress = Signal(str, int, int, str)
    finished = Signal(object)
    failed = Signal(object)
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cancel = threading.Event()
        self.pause = threading.Event()
        self._thread: threading.Thread | None = None

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, fn: Callable[..., Any]) -> None:
        """fn(progress_cb, cancel_event, pause_event) -> Ergebnis"""
        if self.running():
            return
        self.cancel.clear()
        self.pause.clear()

        def prog(stage: str, a: int, b: int, d: str = "") -> None:
            self.progress.emit(stage, int(a), int(b), str(d))

        def target():
            try:
                res = fn(prog, self.cancel, self.pause)
            except Cancelled:
                self.cancelled.emit()
            except BaseException as e:  # noqa: BLE001 - alles an die Oberflaeche melden
                self.failed.emit(e)
            else:
                self.finished.emit(res)
        self._thread = threading.Thread(target=target, daemon=True)
        self._thread.start()

    def request_cancel(self) -> None:
        self.cancel.set()
        self.pause.clear()

    def toggle_pause(self) -> bool:
        if self.pause.is_set():
            self.pause.clear()
        else:
            self.pause.set()
        return self.pause.is_set()
