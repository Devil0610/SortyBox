"""Ausfuehren, Fortschritt, Pruefbericht und der Test-Hinweis."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QGroupBox, QHBoxLayout, QListWidget, QMessageBox, QProgressBar, QVBoxLayout, QWidget)

from ..core import executor, journal, plan_ops, trash, verify
from ..i18n import tr, tr_msg
from . import flows
from .runner import TaskRunner
from .state import AppState
from .widgets import Banner, a11y, button, label


class RunView(QWidget):
    started = Signal()
    finished = Signal(str)
    newRun = Signal()

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.runner = TaskRunner(self)
        self.runner.progress.connect(self._on_progress)
        self.runner.finished.connect(self._on_done)
        self.runner.failed.connect(self._on_fail)
        self.runner.cancelled.connect(lambda: None)
        lay = QVBoxLayout(self)
        self.notice = Banner(tr("test_notice_before"), "⚠")
        lay.addWidget(self.notice)
        self.summary = label("", "h2")
        lay.addWidget(self.summary)
        self.errors = label("", "danger")
        lay.addWidget(self.errors)
        row = QHBoxLayout()
        self.b_start = button(tr("btn_start"), "primary", tr("btn_start_desc"))
        self.b_pause = button(tr("btn_pause"))
        self.b_cancel = button(tr("btn_cancel_run"), desc=tr("btn_cancel_run_desc"))
        row.addWidget(self.b_start)
        row.addWidget(self.b_pause)
        row.addWidget(self.b_cancel)
        row.addStretch(1)
        lay.addLayout(row)
        self.bar = QProgressBar()
        a11y(self.bar, tr("progress_name"))
        lay.addWidget(self.bar)
        self.current = label("")
        self.current.setAccessibleName(tr("current_file_name"))
        lay.addWidget(self.current)
        # Bericht
        self.report_box = QGroupBox(tr("grp_report"))
        rl = QVBoxLayout(self.report_box)
        self.report_status = label("", "h2")
        self.report_status.setAccessibleName(tr("report_status_name"))
        self.report_counts = label("")
        self.problems = QListWidget()
        self.problems.setMaximumHeight(150)
        a11y(self.problems, tr("problems_name"))
        rl.addWidget(self.report_status)
        rl.addWidget(self.report_counts)
        rl.addWidget(self.problems)
        r2 = QHBoxLayout()
        self.b_deep = button(tr("btn_deep_verify"), desc=tr("btn_deep_verify_desc"))
        self.b_open = button(tr("btn_open_trash"))
        self.b_undo = button(tr("btn_undo"), desc=tr("btn_undo_desc"))
        self.b_delete = button(tr("btn_delete_trash"), "danger", tr("btn_delete_trash_desc"))
        for b in (self.b_deep, self.b_open, self.b_undo, self.b_delete):
            r2.addWidget(b)
        r2.addStretch(1)
        rl.addLayout(r2)
        self.b_new = button(tr("btn_new_run"))
        rl.addWidget(self.b_new)
        lay.addWidget(self.report_box)
        lay.addStretch(1)
        self.b_start.clicked.connect(self.start)
        self.b_pause.clicked.connect(self._pause)
        self.b_cancel.clicked.connect(self._cancel)
        self.b_deep.clicked.connect(self._deep)
        self.b_open.clicked.connect(lambda: flows.open_trash(self.state.store, self))
        self.b_undo.clicked.connect(self._undo)
        self.b_delete.clicked.connect(self._delete)
        self.b_new.clicked.connect(self.newRun.emit)
        self.refresh()

    # -- Zustand
    def refresh(self):
        plan = self.state.plan
        running = self.runner.running()
        busy = running or self.state.running
        done = self.state.store is not None and self.state.last_report is not None
        self.report_box.setVisible(done)
        self.b_start.setEnabled(plan is not None and not busy and not done)
        self.b_pause.setEnabled(running)
        self.b_cancel.setEnabled(running)
        self.bar.setVisible(running or done)
        self.notice.set_text(tr("test_notice_after") if done else tr("test_notice_before"))
        if plan is None:
            self.summary.setText(tr("run_no_plan"))
            self.errors.setText("")
            return
        if not done:
            st = plan.stats()
            self.summary.setText(tr("run_summary", move=st["move"], copy=st["copy"], trash=st["trash"], selected=st["selected"]))
            errs = plan_ops.validate_plan(plan, check_disk=True)
            self.errors.setText("⚠ " + "\n⚠ ".join(tr_msg(e) for e in errs[:8]) if errs else "")
            if errs:
                self.b_start.setEnabled(False)

    def showEvent(self, e):
        super().showEvent(e)
        if not self.runner.running():
            self.refresh()

    def reset(self):
        self.state.last_report = None
        self.state.store = None
        self.bar.setValue(0)
        self.current.setText("")
        self.problems.clear()
        self.refresh()

    # -- Lauf
    def start(self):
        plan = self.state.plan
        if plan is None:
            return
        errs = plan_ops.validate_plan(plan, check_disk=True)
        if errs:
            self.errors.setText("⚠ " + "\n⚠ ".join(tr_msg(e) for e in errs[:8]))
            return
        store = journal.RunStore(plan.run_id)
        store.create(plan)
        self.state.store = store
        self.state.last_report = None
        self.bar.setRange(0, max(1, plan.stats()["selected"]))
        self.bar.setValue(0)
        self.b_start.setEnabled(False)
        self.b_pause.setEnabled(True)
        self.b_cancel.setEnabled(True)
        self.bar.setVisible(True)
        self.errors.setText("")
        self.started.emit()

        def job(prog, cancel, pause):
            res = executor.execute(plan, store, progress=lambda a, b, by, p: prog("run", a, b, p), cancel=cancel, pause=pause)
            rep = verify.verify_run(store, plan, deep=False)
            return res, rep
        self.runner.start(job)

    def _on_progress(self, stage: str, a: int, b: int, d: str):
        self.bar.setRange(0, max(1, b))
        self.bar.setValue(a)
        self.current.setText(tr("current_file", file=d[-100:], a=a, b=b))

    def _pause(self):
        paused = self.runner.toggle_pause()
        self.b_pause.setText(tr("btn_resume") if paused else tr("btn_pause"))

    def _cancel(self):
        r = QMessageBox.question(self, tr("app_title"), tr("cancel_run_text"), QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if r == QMessageBox.Yes:
            self.runner.request_cancel()

    def _on_fail(self, e: BaseException):
        self.state.running = False
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        if isinstance(e, executor.PlanInvalid):
            self.errors.setText("⚠ " + "\n⚠ ".join(tr_msg(x) for x in e.errors[:8]))
        else:
            self.errors.setText("⚠ " + f"{type(e).__name__}: {e}")
        self.b_start.setEnabled(True)

    def _on_done(self, out):
        res, rep = out
        self.state.last_result, self.state.last_report = res, rep
        self.state.running = False
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.b_pause.setText(tr("btn_pause"))
        self._show_report(res, rep)
        self.refresh()
        self.finished.emit(self.state.store.run_id)

    def _show_report(self, res, rep):
        c = rep["counts"]
        if res.status == "cancelled":
            self.report_status.setObjectName("warn")
            self.report_status.setText("⚠ " + tr("report_cancelled"))
        elif rep["all_ok"]:
            self.report_status.setObjectName("ok")
            self.report_status.setText("✓ " + tr("report_all_ok"))
        else:
            self.report_status.setObjectName("danger")
            self.report_status.setText("✗ " + tr("report_problems", n=len(rep["problems"])))
        self.report_status.style().unpolish(self.report_status)
        self.report_status.style().polish(self.report_status)
        self.report_counts.setText(tr("report_counts", planned=c["planned"], done=c["done"], ok=c["ok"], failed=c["failed"]))
        self.problems.clear()
        for p in rep["problems"][:500]:
            self.problems.addItem("⚠ " + tr_msg(p))
        self.problems.setVisible(bool(rep["problems"]))
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.current.setText("")

    def _deep(self):
        store, plan = self.state.store, self.state.plan
        if not store:
            return
        res = flows._run_blocking(self, tr("deep_running"), lambda prog, cancel, pause: verify.verify_run(store, plan, deep=True))
        if res is not None:
            self.state.last_report = res
            self._show_report(self.state.last_result, res)

    def _undo(self):
        if self.state.store:
            flows.undo_flow(self.state.store, self, on_done=self._after_change)

    def _delete(self):
        if self.state.store:
            flows.final_delete_flow(self.state.store, self, on_done=self._after_change)

    def _after_change(self):
        if self.state.store and self.state.plan:
            self.state.last_report = verify.verify_run(self.state.store, self.state.plan, deep=False)
            if self.state.last_result:
                self._show_report(self.state.last_result, self.state.last_report)
        self.finished.emit(self.state.store.run_id if self.state.store else "")
