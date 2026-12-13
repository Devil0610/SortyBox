"""Animierter Sorty mit Sprechblase. Alles ist Pixel-Art aus pixelart.py; ohne Bewegung (Bewegung reduzieren) bleibt er ein Standbild."""
from __future__ import annotations

import random

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ..i18n import tr
from . import pixelart
from .appearance import pil_to_pixmap

SCALE = 3
PAD = 3 * SCALE            # Platz fuer Huepfen nach oben
TIPS = 6                   # sorty_tip_1 ... sorty_tip_6

# Bildfolgen (Ausdruck, Versatz nach oben in Pixel-Einheiten). Takt: 140 ms.
IDLE = [("idle", 0)] * 18 + [("blink", 0), ("idle", 0)] * 1 + [("idle", 0)] * 10 + [("blink", 0), ("idle", 0), ("blink", 0)]
WORK = [("scan", 0), ("scan", 1), ("scan_l", 0), ("scan_l", 1)]
HAPPY = [("happy", 0), ("happy", 2), ("happy", 3), ("happy", 2), ("happy", 0), ("happy", 2), ("happy", 3), ("happy", 2)] + [("happy", 0)] * 24
STILL = {"sad": [("sad", 0)], "sleep": [("sleep", 0)]}


class MascotWidget(QWidget):
    """Sorty plus Sprechblase. set_mode: idle | work | happy | sad | sleep."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.pic = QLabel()
        self.pic.setAccessibleName("")
        self.pic.setFixedSize(20 * SCALE + 8, 20 * SCALE + PAD + 8)
        self.pic.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)
        self.bubble = QLabel()
        self.bubble.setObjectName("bubble")
        self.bubble.setWordWrap(True)
        self.bubble.setMaximumWidth(380)
        self.bubble.setMinimumWidth(220)
        self.bubble.setAccessibleName(tr("sorty_bubble_name"))
        self.bubble.hide()
        lay.addWidget(self.pic)
        # Die Blase wird vom Hauptfenster in die Kopfzeile gesetzt (rechts neben den Titel), damit sie genug Platz hat
        self.mode = "idle"
        self.reduced = False
        self.tips_on = True
        self._cache: dict[tuple[str, int], QPixmap] = {}
        self._i = 0
        self._tip_n = 0
        self._tip_clock = 0
        self.timer = QTimer(self)
        self.timer.setInterval(140)
        self.timer.timeout.connect(self._tick)
        self._seq = IDLE
        self.set_mode("idle")
        self.timer.start()

    # -- Einstellungen
    def set_reduced(self, reduced: bool):
        self.reduced = reduced
        self._show_frame()

    def set_tips(self, on: bool):
        self.tips_on = on
        if not on:
            self.bubble.hide()

    def set_mode(self, mode: str):
        self.mode = mode
        self._seq = {"idle": IDLE, "work": WORK, "happy": HAPPY}.get(mode) or STILL.get(mode, IDLE)
        self._i = 0
        self._show_frame()
        text = {"work": tr("sorty_work"), "happy": tr("sorty_done"), "sad": tr("sorty_sad"), "sleep": tr("sorty_sleep")}.get(mode, "")
        self._say(text)
        if mode == "idle":
            self._tip_clock = 0

    # -- Bubble
    def _say(self, text: str):
        if text and self.tips_on:
            self.bubble.setText(text)
            self.bubble.show()
        else:
            self.bubble.hide()

    def _next_tip(self):
        self._tip_n = (self._tip_n + 1) % TIPS if self._tip_n else random.randint(1, TIPS)
        self._say(tr(f"sorty_tip_{self._tip_n or 1}"))

    # -- Bilder
    def _frame(self, expr: str, lift: int) -> QPixmap:
        k = (expr, lift)
        pm = self._cache.get(k)
        if pm is None:
            body = pil_to_pixmap(pixelart.mascot_image(expr, SCALE))
            pm = QPixmap(self.pic.width(), self.pic.height())
            pm.fill(Qt.transparent)
            from PySide6.QtGui import QPainter
            p = QPainter(pm)
            p.drawPixmap((pm.width() - body.width()) // 2, pm.height() - body.height() - 4 - lift * SCALE, body)
            p.end()
            self._cache[k] = pm
        return pm

    def _show_frame(self):
        seq = self._seq
        expr, lift = seq[self._i % len(seq)]
        if self.reduced:
            expr, lift = {"work": ("scan", 0), "happy": ("happy", 0), "idle": ("idle", 0)}.get(self.mode, (expr, 0))
        self.pic.setPixmap(self._frame(expr, lift))

    def _tick(self):
        if self.reduced or not self.isVisible():
            return
        self._i += 1
        if self.mode in ("happy",) and self._i >= len(self._seq):
            self.set_mode("idle")
            return
        self._show_frame()
        if self.mode == "idle":
            self._tip_clock += 1
            if self._tip_clock >= 180:           # ca. alle 25 Sekunden ein Tipp, dann wieder ruhig
                self._tip_clock = 0
                if self.bubble.isHidden():
                    self._next_tip()
                else:
                    self.bubble.hide()
