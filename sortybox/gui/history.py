"""Verlauf: fruehere Laeufe ansehen, zurueckholen, Muelleimer oeffnen oder (nach zwei Abfragen) leeren."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QMessageBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core import trash, verify
from ..core.journal import RunStore, list_runs
from ..i18n import tr, tr_msg
from . import flows
from .state import AppState
from .widgets import Banner, a11y, button, label


class HistoryPage(QWidget):
    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        lay = QVBoxLayout(self)
        lay.addWidget(label(tr("history_title"), "h1"))
        lay.addWidget(Banner(tr("history_hint"), "ℹ"))
        self.all = QCheckBox(tr("history_show_all"))
        a11y(self.all, tr("history_show_all"))
        lay.addWidget(self.all)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([tr("hist_col_date"), tr("hist_col_mode"), tr("hist_col_status"), tr("hist_col_done"),
                                              tr("hist_col_failed"), tr("hist_col_trash")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        a11y(self.table, tr("history_table_name"), tr("history_table_desc"))
        lay.addWidget(self.table, 1)
        self.info = label("")
        lay.addWidget(self.info)
        row = QHBoxLayout()
        self.b_report = button(tr("btn_report"))
        self.b_undo = button(tr("btn_undo"), desc=tr("btn_undo_desc"))
        self.b_open = button(tr("btn_open_trash"))
        self.b_delete = button(tr("btn_delete_trash"), "danger", tr("btn_delete_trash_desc"))
        for b in (self.b_report, self.b_undo, self.b_open, self.b_delete):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.runs: list[dict] = []
        self.all.toggled.connect(self.reload)
        self.table.itemSelectionChanged.connect(self._sel)
        self.b_report.clicked.connect(self._report)
        self.b_undo.clicked.connect(self._undo)
        self.b_open.clicked.connect(lambda: self._with_store(lambda s: flows.open_trash(s, self)))
        self.b_delete.clicked.connect(lambda: self._with_store(lambda s: flows.final_delete_flow(s, self, on_done=self.reload)))
        self.reload()

    def showEvent(self, e):
        super().showEvent(e)
        self.reload()

    def reload(self, *_):
        runs = [r for r in list_runs() if r.get("status") not in (None, "planned")]
        if not self.all.isChecked():
            runs = runs[: self.state.settings.history_count]
        self.runs = runs
        self.table.setRowCount(len(runs))
        for i, r in enumerate(runs):
            ts = r.get("created") or 0
            vals = [time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else r["run_id"], tr("mode_" + r.get("mode", "move")),
                    tr("runstatus_" + r.get("status", "unknown")) + (" · " + tr("undone_note") if r.get("undo_status") == "complete" else ""),
                    str(r.get("done", "")), str(r.get("failed", "")),
                    tr("trash_deleted_note") if r.get("trash_deleted_at") else ""]
            for c, v in enumerate(vals):
                self.table.setItem(i, c, QTableWidgetItem(v))
        self.info.setText(tr("history_none") if not runs else "")
        self._sel()

    def _current(self) -> RunStore | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        return RunStore(self.runs[rows[0].row()]["run_id"])

    def _sel(self):
        has = self._current() is not None
        for b in (self.b_report, self.b_undo, self.b_open, self.b_delete):
            b.setEnabled(has)

    def _with_store(self, fn):
        s = self._current()
        if s:
            fn(s)

    def _report(self):
        s = self._current()
        if not s:
            return
        rep = flows._run_blocking(self, tr("deep_running"), lambda prog, cancel, pause: verify.verify_run(s, s.load_plan(), deep=False))
        if not rep:
            return
        c = rep["counts"]
        txt = (tr("report_all_ok") if rep["all_ok"] else tr("report_problems", n=len(rep["problems"]))) + "\n" + \
            tr("report_counts", planned=c["planned"], done=c["done"], ok=c["ok"], failed=c["failed"])
        if rep["problems"]:
            txt += "\n\n" + "\n".join("⚠ " + tr_msg(p) for p in rep["problems"][:15])
        QMessageBox.information(self, tr("btn_report"), txt)

    def _undo(self):
        s = self._current()
        if s:
            flows.undo_flow(s, self, on_done=self.reload)
