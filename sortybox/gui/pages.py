"""Seiten: Allgemein (Quellen, Modus, Muelleimer), Einfuehrung, Hilfe."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QGroupBox, QHBoxLayout, QLabel, QRadioButton, QScrollArea, QTextBrowser,
                               QVBoxLayout, QWidget, QFrame)

from ..core.models import CATEGORIES
from ..i18n import tr
from . import pixelart
from .appearance import pil_to_pixmap
from .state import AppState
from .widgets import DirEdit, PathList, a11y, button, label


class GeneralPanel(QScrollArea):
    """Welche Kategorien, welche Quellordner, Verschieben/Kopieren, Muelleimer, Pruefung."""

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.addWidget(label(tr("gen_intro"), "muted"))
        g = QGroupBox(tr("grp_categories"))
        gl = QVBoxLayout(g)
        self.cat_boxes: dict[str, QCheckBox] = {}
        for c in CATEGORIES:
            cb = QCheckBox(f"{tr('cat_' + c)} – {tr('cat_short_' + c)}")
            a11y(cb, tr("cat_" + c), tr("cat_short_" + c))
            self.cat_boxes[c] = cb
            gl.addWidget(cb)
            cb.toggled.connect(self._store)
        lay.addWidget(g)
        g = QGroupBox(tr("grp_sources"))
        gl = QVBoxLayout(g)
        gl.addWidget(label(tr("sources_hint"), "muted"))
        self.sources = PathList()
        gl.addWidget(self.sources)
        lay.addWidget(g)
        g = QGroupBox(tr("grp_mode"))
        gl = QVBoxLayout(g)
        self.mode_group = QButtonGroup(self)
        self.mode_move = QRadioButton(tr("mode_move_opt"))
        self.mode_copy = QRadioButton(tr("mode_copy_opt"))
        a11y(self.mode_move, tr("mode_move_opt"), tr("mode_move_desc"))
        a11y(self.mode_copy, tr("mode_copy_opt"), tr("mode_copy_desc"))
        for rb in (self.mode_move, self.mode_copy):
            self.mode_group.addButton(rb)
            gl.addWidget(rb)
            rb.toggled.connect(self._store)
        gl.addWidget(label(tr("mode_hint"), "muted"))
        lay.addWidget(g)
        g = QGroupBox(tr("grp_trash"))
        gl = QVBoxLayout(g)
        gl.addWidget(label(tr("trash_hint"), "muted"))
        self.trash_group = QButtonGroup(self)
        self.trash_local = QRadioButton(tr("trash_local_opt"))
        self.trash_central = QRadioButton(tr("trash_central_opt"))
        a11y(self.trash_local, tr("trash_local_opt"), tr("trash_local_desc"))
        a11y(self.trash_central, tr("trash_central_opt"), tr("trash_central_desc"))
        for rb in (self.trash_local, self.trash_central):
            self.trash_group.addButton(rb)
            gl.addWidget(rb)
            rb.toggled.connect(self._store)
        self.central_dir = DirEdit("trash_central_name")
        gl.addWidget(self.central_dir)
        self.central_dir.changed.connect(self._store)
        lay.addWidget(g)
        g = QGroupBox(tr("grp_verify"))
        gl = QVBoxLayout(g)
        self.v_full = QRadioButton(tr("verify_full_opt"))
        self.v_fast = QRadioButton(tr("verify_fast_opt"))
        a11y(self.v_full, tr("verify_full_opt"), tr("verify_full_desc"))
        a11y(self.v_fast, tr("verify_fast_opt"), tr("verify_fast_desc"))
        self.v_group = QButtonGroup(self)
        for rb in (self.v_full, self.v_fast):
            self.v_group.addButton(rb)
            gl.addWidget(rb)
            rb.toggled.connect(self._store)
        self.deep = QCheckBox(tr("deep_check_opt"))
        a11y(self.deep, tr("deep_check_opt"), tr("deep_check_desc"))
        self.deep.toggled.connect(self._store)
        gl.addWidget(self.deep)
        lay.addWidget(g)
        lay.addStretch(1)
        self.sources.changed.connect(self._store)
        self._loading = False

    def load(self):
        cfg = self.state.cfg
        self._loading = True
        for c, cb in self.cat_boxes.items():
            cb.setChecked(cfg.categories[c].enabled)
        self.sources.set_paths(cfg.sources)
        (self.mode_copy if cfg.mode == "copy" else self.mode_move).setChecked(True)
        (self.trash_central if cfg.trash_mode == "central" else self.trash_local).setChecked(True)
        self.central_dir.setText(cfg.trash_central)
        self.central_dir.setEnabled(cfg.trash_mode == "central")
        (self.v_fast if cfg.verify_mode == "fast" else self.v_full).setChecked(True)
        self.deep.setChecked(cfg.deep_check)
        self._loading = False

    def _store(self, *_):
        if self._loading:
            return
        cfg = self.state.cfg
        for c, cb in self.cat_boxes.items():
            cfg.categories[c].enabled = cb.isChecked()
        cfg.sources = self.sources.paths()
        cfg.mode = "copy" if self.mode_copy.isChecked() else "move"
        cfg.trash_mode = "central" if self.trash_central.isChecked() else "local"
        cfg.trash_central = self.central_dir.text()
        self.central_dir.setEnabled(cfg.trash_mode == "central")
        cfg.verify_mode = "fast" if self.v_fast.isChecked() else "full"
        cfg.deep_check = self.deep.isChecked()
        self.state.configChanged.emit()

    def showEvent(self, e):
        super().showEvent(e)
        self.load()


class IntroDialog(QDialog):
    """Kurze Einfuehrung beim ersten Start (ueberspringbar)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("intro_title"))
        self.setMinimumWidth(520)
        self.i = 0
        self.slides = [("happy", "intro_1"), ("scan", "intro_2"), ("sad", "intro_3"), ("happy", "intro_4")]
        lay = QVBoxLayout(self)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setAccessibleName("")
        self.txt = label("")
        self.txt.setMinimumHeight(110)
        lay.addWidget(self.pic)
        lay.addWidget(self.txt)
        row = QHBoxLayout()
        self.b_skip = button(tr("intro_skip"))
        self.b_next = button(tr("intro_next"), "primary")
        row.addWidget(self.b_skip)
        row.addStretch(1)
        row.addWidget(self.b_next)
        lay.addLayout(row)
        self.b_skip.clicked.connect(self.accept)
        self.b_next.clicked.connect(self._next)
        self._show()

    def _show(self):
        expr, key = self.slides[self.i]
        self.pic.setPixmap(pil_to_pixmap(pixelart.mascot_image(expr, 6)))
        self.txt.setText(tr(key))
        self.b_next.setText(tr("intro_done") if self.i == len(self.slides) - 1 else tr("intro_next"))

    def _next(self):
        if self.i >= len(self.slides) - 1:
            self.accept()
            return
        self.i += 1
        self._show()


class HelpPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.addWidget(label(tr("help_title"), "h1"))
        tb = QTextBrowser()
        tb.setOpenExternalLinks(True)
        tb.setHtml(tr("help_html"))
        a11y(tb, tr("help_title"))
        lay.addWidget(tb, 1)
