"""Barrierefreiheits-Panel: Farbschema, Schriftgroesse, lesefreundliche Schrift, Abstaende, Bewegung, Sprache."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QGroupBox, QHBoxLayout, QLabel, QRadioButton, QSlider,
                               QSpinBox, QVBoxLayout)

from ..i18n import tr
from .settings import UiSettings
from .state import AppState
from .widgets import a11y, button, label


class A11yPanel(QDialog):
    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.setWindowTitle(tr("a11y_title"))
        self.setMinimumWidth(460)
        self.setModal(False)
        lay = QVBoxLayout(self)
        lay.addWidget(label(tr("a11y_intro"), "muted"))
        g = QGroupBox(tr("a11y_theme"))
        gl = QVBoxLayout(g)
        self.theme_group = QButtonGroup(self)
        self.theme_btns: dict[str, QRadioButton] = {}
        for k in ("auto", "light", "dark", "contrast"):
            rb = QRadioButton(tr("theme_" + k))
            a11y(rb, tr("theme_" + k), tr("theme_" + k + "_desc"))
            self.theme_group.addButton(rb)
            self.theme_btns[k] = rb
            gl.addWidget(rb)
            rb.toggled.connect(lambda on, key=k: on and self._set("theme", key))
        lay.addWidget(g)
        g = QGroupBox(tr("a11y_text"))
        gl = QVBoxLayout(g)
        row = QHBoxLayout()
        self.scale = QSlider(Qt.Horizontal)
        self.scale.setRange(80, 200)
        self.scale.setSingleStep(10)
        self.scale.setPageStep(20)
        self.scale.setTickInterval(20)
        self.scale.setTickPosition(QSlider.TicksBelow)
        a11y(self.scale, tr("a11y_font_size"), tr("a11y_font_size_desc"))
        self.scale_lbl = QLabel("100 %")
        self.scale_lbl.setMinimumWidth(60)
        row.addWidget(QLabel(tr("a11y_font_size") + ":"))
        row.addWidget(self.scale, 1)
        row.addWidget(self.scale_lbl)
        gl.addLayout(row)
        self.readable = QCheckBox(tr("a11y_readable"))
        a11y(self.readable, tr("a11y_readable"), tr("a11y_readable_desc"))
        self.roomy = QCheckBox(tr("a11y_roomy"))
        a11y(self.roomy, tr("a11y_roomy"), tr("a11y_roomy_desc"))
        gl.addWidget(self.readable)
        gl.addWidget(self.roomy)
        lay.addWidget(g)
        g = QGroupBox(tr("a11y_more"))
        gl = QVBoxLayout(g)
        self.motion = QCheckBox(tr("a11y_reduce_motion"))
        a11y(self.motion, tr("a11y_reduce_motion"), tr("a11y_reduce_motion_desc"))
        self.focus = QCheckBox(tr("a11y_thick_focus"))
        a11y(self.focus, tr("a11y_thick_focus"), tr("a11y_thick_focus_desc"))
        self.tips = QCheckBox(tr("a11y_sorty_tips"))
        a11y(self.tips, tr("a11y_sorty_tips"), tr("a11y_sorty_tips_desc"))
        gl.addWidget(self.motion)
        gl.addWidget(self.tips)
        gl.addWidget(self.focus)
        row = QHBoxLayout()
        self.lang = QComboBox()
        for k, name in (("auto", tr("lang_auto")), ("de", "Deutsch"), ("en", "English")):
            self.lang.addItem(name, k)
        a11y(self.lang, tr("a11y_language"), tr("a11y_language_desc"))
        row.addWidget(QLabel(tr("a11y_language") + ":"))
        row.addWidget(self.lang, 1)
        gl.addLayout(row)
        row = QHBoxLayout()
        self.hist = QSpinBox()
        self.hist.setRange(1, 50)
        a11y(self.hist, tr("a11y_history"), tr("a11y_history_desc"))
        row.addWidget(QLabel(tr("a11y_history") + ":"))
        row.addWidget(self.hist)
        row.addStretch(1)
        gl.addLayout(row)
        lay.addWidget(g)
        lay.addWidget(label(tr("a11y_keys"), "muted"))
        row = QHBoxLayout()
        self.b_reset = button(tr("a11y_reset"))
        self.b_close = button(tr("btn_close"), "primary")
        row.addWidget(self.b_reset)
        row.addStretch(1)
        row.addWidget(self.b_close)
        lay.addLayout(row)
        self.scale.valueChanged.connect(self._scale)
        self.readable.toggled.connect(lambda v: self._set("readable_font", v))
        self.roomy.toggled.connect(lambda v: self._set("roomy", v))
        self.motion.toggled.connect(lambda v: self._set("reduce_motion", v))
        self.tips.toggled.connect(lambda v: self._set("sorty_tips", v))
        self.focus.toggled.connect(lambda v: self._set("thick_focus", v))
        self.lang.currentIndexChanged.connect(lambda *_: self._set("lang", self.lang.currentData()))
        self.hist.valueChanged.connect(lambda v: self._set("history_count", v))
        self.b_reset.clicked.connect(self._reset)
        self.b_close.clicked.connect(self.close)
        self._loading = False
        self.load()

    def load(self):
        s = self.state.settings
        self._loading = True
        self.theme_btns.get(s.theme, self.theme_btns["auto"]).setChecked(True)
        self.scale.setValue(s.font_scale)
        self.scale_lbl.setText(f"{s.font_scale} %")
        self.readable.setChecked(s.readable_font)
        self.roomy.setChecked(s.roomy)
        self.motion.setChecked(s.reduce_motion)
        self.tips.setChecked(s.sorty_tips)
        self.focus.setChecked(s.thick_focus)
        self.lang.setCurrentIndex(max(0, self.lang.findData(s.lang)))
        self.hist.setValue(s.history_count)
        self._loading = False

    def _scale(self, v: int):
        v = int(round(v / 10) * 10)
        self.scale_lbl.setText(f"{v} %")
        self._set("font_scale", v)

    def _set(self, key: str, value):
        if self._loading:
            return
        setattr(self.state.settings, key, value)
        self.state.settingsChanged.emit()

    def _reset(self):
        d = UiSettings()
        for k in ("theme", "font_scale", "readable_font", "roomy", "reduce_motion", "sorty_tips", "thick_focus", "lang", "history_count"):
            setattr(self.state.settings, k, getattr(d, k))
        self.load()
        self.state.settingsChanged.emit()
