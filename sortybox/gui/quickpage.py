"""Schnell sortieren: Ordner waehlen, eine Option, Vorschau, fertig."""
from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QGroupBox, QHBoxLayout, QRadioButton, QStackedWidget, QVBoxLayout, QWidget

from ..core.config import Config, validate_config
from ..core.models import SUBFOLDER_NAMES
from ..core.quick import quick_config
from ..i18n import tr, tr_msg
from .planview import PlanView
from .runview import RunView
from .state import AppState
from .widgets import DirEdit, a11y, button, label, with_info


class QuickPage(QWidget):
    """Eigene, fertige Einstellung. Die Einstellungen des Nutzers werden vorher gesichert und danach zurueckgegeben."""
    backToForm = Signal()

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self._backup: dict | None = None
        root = QVBoxLayout(self)
        self.top = QHBoxLayout()
        self.b_back = button(tr("quick_back"))
        self.b_back.hide()
        self.top.addWidget(self.b_back)
        self.top.addStretch(1)
        root.addLayout(self.top)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        form = QWidget()
        f = QVBoxLayout(form)
        f.addWidget(label(tr("quick_title"), "h1"))
        f.addWidget(with_info(label(tr("quick_intro"), "muted"), tr("quick_info")))
        g = QGroupBox(tr("quick_source"))
        gl = QVBoxLayout(g)
        self.source = DirEdit("quick_source_name")
        gl.addWidget(self.source)
        f.addWidget(g)
        g = QGroupBox(tr("quick_detail"))
        gl = QVBoxLayout(g)
        self.d_type = QRadioButton(tr("quick_detail_type"))
        self.d_year = QRadioButton(tr("quick_detail_type_year"))
        a11y(self.d_type, tr("quick_detail_type"), tr("quick_detail_type_desc"))
        a11y(self.d_year, tr("quick_detail_type_year"), tr("quick_detail_type_year_desc"))
        grp = QButtonGroup(self)
        for rb, k in ((self.d_type, "quick_detail_type_desc"), (self.d_year, "quick_detail_type_year_desc")):
            grp.addButton(rb)
            gl.addWidget(with_info(rb, tr(k)))
            rb.toggled.connect(self._refresh)
        self.d_type.setChecked(True)
        f.addWidget(g)
        g = QGroupBox(tr("grp_mode"))
        gl = QVBoxLayout(g)
        self.whole = QCheckBox(tr("quick_whole_opt"))
        self.whole.setChecked(True)
        a11y(self.whole, tr("quick_whole_opt"), tr("quick_whole_desc"))
        self.copy = QCheckBox(tr("quick_copy_opt"))
        a11y(self.copy, tr("quick_copy_opt"), tr("quick_copy_desc"))
        gl.addWidget(with_info(self.whole, tr("quick_whole_desc")))
        gl.addWidget(with_info(self.copy, tr("quick_copy_desc")))
        f.addWidget(g)
        self.result = label("", "muted")
        f.addWidget(self.result)
        f.addWidget(label(tr("quick_keeps_settings"), "muted"))
        self.msg = label("", "danger")
        f.addWidget(self.msg)
        self.b_go = button(tr("quick_preview_btn"), "primary")
        f.addWidget(self.b_go)
        f.addStretch(1)

        self.plan_view = PlanView(state)
        self.run_view = RunView(state)
        for w in (form, self.plan_view, self.run_view):
            self.stack.addWidget(w)
        self.b_go.clicked.connect(self._go)
        self.b_back.clicked.connect(self._back)
        self.plan_view.proceed.connect(self._to_run)
        self.run_view.newRun.connect(self._back)
        self.source.changed.connect(self._refresh)
        self.whole.toggled.connect(self._refresh)
        self._refresh()

    # -- Anzeige
    def _refresh(self, *_):
        if not hasattr(self, "result"):
            return
        names = [SUBFOLDER_NAMES[k] for k in ("images", "music", "video", "forms", "installers", "files")]
        if self.whole.isChecked():
            names.append(SUBFOLDER_NAMES["games"])
        base = self.source.text() or "…"
        sep = " › " if self.d_year.isChecked() else ""
        self.result.setText(tr("quick_result") + "  " + ",  ".join(n + (sep + "2024" if sep else "") for n in names) + f"   ({base})")

    def config(self) -> Config:
        return quick_config(self.source.text(), "copy" if self.copy.isChecked() else "move",
                            "type_year" if self.d_year.isChecked() else "type", self.whole.isChecked(), self.state.settings.effective_lang())

    # -- Ablauf
    def _apply(self, new: Config):
        cfg = self.state.cfg
        if self._backup is None:
            self._backup = cfg.to_dict()
            self.state.quick_active = True
        for k, v in vars(new).items():
            setattr(cfg, k, v)

    def _restore(self):
        if self._backup is not None:
            old = Config.from_dict(self._backup)
            for k, v in vars(old).items():
                setattr(self.state.cfg, k, v)
            self._backup = None
            self.state.quick_active = False
            self.state.configChanged.emit()

    def _go(self):
        self.msg.setText("")
        if not self.source.text():
            self.msg.setText("⚠ " + tr("quick_need_source"))
            return
        new = self.config()
        errs = [e for e in validate_config(new) if e["key"] != "cfg_root_needs_confirm"]
        if errs:
            self.msg.setText("\n".join("⚠ " + tr_msg(e) for e in errs[:6]))
            return
        self._apply(new)
        self.stack.setCurrentIndex(1)
        self.b_back.show()
        self.plan_view.start()

    def _to_run(self):
        self.stack.setCurrentIndex(2)
        self.run_view.refresh()

    def _back(self):
        if self.state.running:
            return
        self.state.plan = None
        self.run_view.reset()
        self.plan_view.set_plan(None)
        self._restore()
        self.stack.setCurrentIndex(0)
        self.b_back.hide()
        self.backToForm.emit()
