"""Plan-Vorschau: was wuerde passieren? Nichts wird veraendert, bis 'Ausfuehren' gedrueckt wird."""
from __future__ import annotations

import csv
import os

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QTableView, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core import plan_ops, planner
from ..core.config import ConfigError, validate_config
from ..core.models import PLAN_KINDS, Plan
from ..i18n import language, tr, tr_msg
from .runner import TaskRunner
from .state import AppState
from .widgets import Banner, a11y, button, label

ACTION_GLYPH = {"move": "➜", "copy": "⧉", "trash": "✖", "skip": "—"}


def reason_text(it) -> str:
    return tr("reason_" + it.reason, **{k: (os.path.basename(v) if k == "keeper" else v) for k, v in it.reason_args.items()}) if it.reason else ""


class PlanModel(QAbstractTableModel):
    COLS = ("col_use", "col_action", "col_category", "col_source", "col_dest", "col_reason")

    def __init__(self):
        super().__init__()
        self.plan: Plan | None = None
        self.idx: list[int] = []
        self.f_text, self.f_action, self.f_cat = "", "", ""

    def set_plan(self, plan: Plan | None):
        self.beginResetModel()
        self.plan = plan
        self._refilter()
        self.endResetModel()

    def set_filter(self, text: str, action: str, cat: str):
        self.beginResetModel()
        self.f_text, self.f_action, self.f_cat = text.casefold(), action, cat
        self._refilter()
        self.endResetModel()

    def _refilter(self):
        self.idx = []
        if not self.plan:
            return
        for i, it in enumerate(self.plan.items):
            if self.f_action and it.action != self.f_action:
                continue
            if self.f_cat and it.category != self.f_cat:
                continue
            if self.f_text and self.f_text not in it.src.casefold() and self.f_text not in it.dst.casefold():
                continue
            self.idx.append(i)

    def refresh(self):
        self.beginResetModel()
        self._refilter()
        self.endResetModel()

    def item_at(self, row: int):
        return self.plan.items[self.idx[row]]

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.idx)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.COLS)

    def headerData(self, s, o, role=Qt.DisplayRole):
        if o == Qt.Horizontal and role == Qt.DisplayRole:
            return tr(self.COLS[s])
        return None

    def flags(self, ix):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if ix.column() == 0 and self.item_at(ix.row()).action != "skip":
            f |= Qt.ItemIsUserCheckable
        return f

    def data(self, ix, role=Qt.DisplayRole):
        it = self.item_at(ix.row())
        c = ix.column()
        if role == Qt.CheckStateRole and c == 0:
            if it.action == "skip":
                return None
            return Qt.Checked if it.selected else Qt.Unchecked
        if role == Qt.DisplayRole:
            if c == 1:
                return f"{ACTION_GLYPH[it.action]} {tr('act_' + it.action)}"
            if c == 2:
                return tr("cat_" + it.category)
            if c == 3:
                return it.src
            if c == 4:
                return it.dst
            if c == 5:
                return reason_text(it)
        if role == Qt.ToolTipRole and c in (3, 4):
            return it.src if c == 3 else it.dst
        if role == Qt.AccessibleTextRole:
            return f"{tr('act_' + it.action)}: {os.path.basename(it.src)}. {reason_text(it)}"
        return None

    def setData(self, ix, value, role=Qt.EditRole):
        if role == Qt.CheckStateRole and ix.column() == 0:
            it = self.item_at(ix.row())
            it.selected = (value == Qt.Checked or value == Qt.Checked.value or value == 2)
            self.dataChanged.emit(ix, ix)
            return True
        return False


class PlanView(QWidget):
    planReady = Signal()
    proceed = Signal()

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.runner = TaskRunner(self)
        self.runner.progress.connect(self._on_progress)
        self.runner.finished.connect(self._on_plan)
        self.runner.failed.connect(self._on_fail)
        self.runner.cancelled.connect(self._on_cancel)
        lay = QVBoxLayout(self)
        # Kopf
        top = QHBoxLayout()
        self.b_make = button(tr("btn_make_plan"), "primary", tr("btn_make_plan_desc"))
        self.b_cancel = button(tr("btn_cancel_scan"))
        self.b_cancel.setEnabled(False)
        top.addWidget(self.b_make)
        top.addWidget(self.b_cancel)
        top.addStretch(1)
        lay.addLayout(top)
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        a11y(self.progress, tr("progress_name"))
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        self.status = label("", "h2")
        self.status.setAccessibleName(tr("status_name"))
        lay.addWidget(self.status)
        self.errors = label("", "danger")
        lay.addWidget(self.errors)
        self.notice = Banner(tr("plan_nothing_yet"), "ℹ")
        lay.addWidget(self.notice)
        # Duplikate
        self.dup_box = QGroupBox(tr("grp_dups_plan"))
        dl = QVBoxLayout(self.dup_box)
        dl.addWidget(label(tr("dups_plan_hint"), "muted"))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("col_confirmed"), tr("col_kind"), tr("col_category"), tr("col_count"), tr("col_keep")])
        self.tree.setRootIsDecorated(True)
        self.tree.setMinimumHeight(120)
        a11y(self.tree, tr("dups_tree_name"), tr("dups_tree_desc"))
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tree.header().setStretchLastSection(True)
        dl.addWidget(self.tree)
        row = QHBoxLayout()
        self.b_keep = button(tr("btn_keep_this"), desc=tr("btn_keep_this_desc"))
        self.b_toggle = button(tr("btn_toggle_group"), desc=tr("btn_toggle_group_desc"))
        self.b_all = button(tr("btn_confirm_all"), desc=tr("btn_confirm_all_desc"))
        self.b_none = button(tr("btn_unconfirm_all"))
        for b in (self.b_keep, self.b_toggle, self.b_all, self.b_none):
            row.addWidget(b)
        row.addStretch(1)
        dl.addLayout(row)
        lay.addWidget(self.dup_box)
        # Tabelle + Details
        frow = QHBoxLayout()
        self.f_text = QLineEdit()
        self.f_text.setPlaceholderText(tr("filter_text"))
        a11y(self.f_text, tr("filter_text"))
        self.f_action = QComboBox()
        self.f_action.addItem(tr("filter_all_actions"), "")
        for a in ("move", "copy", "trash", "skip"):
            self.f_action.addItem(tr("act_" + a), a)
        a11y(self.f_action, tr("filter_action"))
        self.f_cat = QComboBox()
        self.f_cat.addItem(tr("filter_all_cats"), "")
        for c in PLAN_KINDS:
            self.f_cat.addItem(tr("cat_" + c), c)
        a11y(self.f_cat, tr("filter_cat"))
        self.b_on = button(tr("btn_check_shown"), desc=tr("btn_check_shown_desc"))
        self.b_off = button(tr("btn_uncheck_shown"))
        for w in (self.f_text, self.f_action, self.f_cat):
            frow.addWidget(w, 1)
        frow.addWidget(self.b_on)
        frow.addWidget(self.b_off)
        lay.addLayout(frow)
        split = QSplitter(Qt.Horizontal)
        self.model = PlanModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 60)
        self.table.setColumnWidth(1, 120)
        self.table.setColumnWidth(2, 100)
        self.table.setColumnWidth(3, 300)
        self.table.setColumnWidth(4, 300)
        self.table.setWordWrap(False)
        self.table.setMinimumHeight(200)
        a11y(self.table, tr("table_name"), tr("table_desc"))
        split.addWidget(self.table)
        det = QWidget()
        dv = QVBoxLayout(det)
        self.thumb = QLabel()
        self.thumb.setMinimumSize(220, 160)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setAccessibleName(tr("thumb_name"))
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        a11y(self.detail, tr("detail_name"))
        dv.addWidget(self.thumb)
        dv.addWidget(self.detail, 1)
        split.addWidget(det)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)
        bot = QHBoxLayout()
        self.b_issues = button(tr("btn_show_issues"))
        self.b_csv = button(tr("btn_export_csv"), desc=tr("btn_export_csv_desc"))
        self.b_next = button(tr("btn_to_run"), "primary", tr("btn_to_run_desc"))
        bot.addWidget(self.b_issues)
        bot.addWidget(self.b_csv)
        bot.addStretch(1)
        bot.addWidget(self.b_next)
        lay.addLayout(bot)
        # Verbindungen
        self.b_make.clicked.connect(self.start)
        self.b_cancel.clicked.connect(self.runner.request_cancel)
        self.f_text.textChanged.connect(self._filter)
        self.f_action.currentIndexChanged.connect(self._filter)
        self.f_cat.currentIndexChanged.connect(self._filter)
        self.b_on.clicked.connect(lambda: self._check_shown(True))
        self.b_off.clicked.connect(lambda: self._check_shown(False))
        self.table.selectionModel().currentRowChanged.connect(self._select_row)
        self.b_keep.clicked.connect(self._keep_this)
        self.b_toggle.clicked.connect(self._toggle_group)
        self.b_all.clicked.connect(lambda: self._confirm_all(True))
        self.b_none.clicked.connect(lambda: self._confirm_all(False))
        self.tree.itemChanged.connect(self._tree_changed)
        self.b_csv.clicked.connect(self._export_csv)
        self.b_issues.clicked.connect(self._show_issues)
        self.b_next.clicked.connect(self._go)
        self._building_tree = False
        self.state.planChanged.connect(self.sync)
        self.set_plan(None)

    # -- Planen
    def start(self):
        self.state.cfg.confirmed_roots = list(getattr(self.state.cfg, "confirmed_roots", []))
        errs = validate_config(self.state.cfg)
        fixable = [e for e in errs if e["key"] == "cfg_root_needs_confirm"]
        if fixable and len(fixable) == len(errs):
            r = QMessageBox.warning(self, tr("app_title"), tr("root_confirm_text", path=fixable[0]["args"]["path"]),
                                    QMessageBox.Cancel | QMessageBox.Yes, QMessageBox.Cancel)
            if r != QMessageBox.Yes:
                return
            self.state.cfg.confirmed_roots = [e["args"]["path"] for e in fixable]
            errs = validate_config(self.state.cfg)
        if errs:
            self.errors.setText("⚠ " + "\n⚠ ".join(tr_msg(e) for e in errs))
            self.set_plan(None, keep_errors=True)
            return
        self.errors.setText("")
        cfg = self.state.cfg
        self.b_make.setEnabled(False)
        self.b_cancel.setEnabled(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status.setText(tr("stage_scan"))
        self.runner.start(lambda prog, cancel, pause: planner.build_plan(cfg, progress=prog, cancel=cancel))

    def _on_progress(self, stage: str, a: int, b: int, d: str):
        txt = tr("stage_" + stage) if stage in ("scan", "folders", "meta", "dups", "musicbrainz", "done") else stage
        if b > 0:
            self.progress.setRange(0, b)
            self.progress.setValue(min(a, b))
            self.status.setText(f"{txt}: {a} / {b}")
        else:
            self.progress.setRange(0, 0)
            self.status.setText(f"{txt}: {a}")

    def _end_busy(self):
        self.b_make.setEnabled(True)
        self.b_cancel.setEnabled(False)
        self.progress.setVisible(False)

    def _on_plan(self, plan: Plan):
        self._end_busy()
        self.set_plan(plan)
        self.state.planChanged.emit()
        self.planReady.emit()

    def sync(self):
        """Wenn eine andere Ansicht (Assistent/Profi) einen Plan erstellt hat, hier dasselbe zeigen."""
        if self.model.plan is not self.state.plan:
            self.set_plan(self.state.plan)
            self.state.planChanged.disconnect(self.sync) if False else None

    def _on_fail(self, e: BaseException):
        self._end_busy()
        if isinstance(e, ConfigError):
            self.errors.setText("⚠ " + "\n⚠ ".join(tr_msg(x) for x in e.errors))
        else:
            self.errors.setText("⚠ " + f"{type(e).__name__}: {e}")
        self.status.setText(tr("plan_failed"))

    def _on_cancel(self):
        self._end_busy()
        self.status.setText(tr("plan_cancelled"))

    # -- Anzeige
    def set_plan(self, plan: Plan | None, keep_errors: bool = False):
        self.state.plan = plan
        self.state.store = None
        self.state.last_report = None
        if not keep_errors:
            self.errors.setText("")
        self.model.set_plan(plan)
        self._fill_tree()
        self.detail.setPlainText("")
        self.thumb.clear()
        has = plan is not None
        self.dup_box.setVisible(has and bool(plan.groups))
        for w in (self.b_csv, self.b_next, self.b_issues, self.b_on, self.b_off):
            w.setEnabled(has)
        if not has:
            self.status.setText(tr("plan_nothing_yet") if not keep_errors else "")
            self.notice.set_text(tr("plan_nothing_yet"))
            return
        self._summary()

    def _summary(self):
        plan = self.state.plan
        if not plan:
            return
        st = plan.stats()
        errs = [i for i in plan.issues if i.get("level") == "error"]
        warns = [i for i in plan.issues if i.get("level") != "error"]
        self.status.setText(tr("plan_summary", total=st["total"], move=st["move"], copy=st["copy"], trash=st["trash"], skip=st["skip"],
                               groups=len(plan.groups), confirmed=sum(1 for g in plan.groups if g.confirmed)))
        msg = tr("plan_notice_ok") if not errs else tr("plan_notice_errors", n=len(errs))
        if warns:
            msg += " " + tr("plan_notice_warnings", n=len(warns))
        self.notice.set_text(msg)
        self.b_next.setEnabled(not errs)
        if errs:
            self.errors.setText("⚠ " + "\n⚠ ".join(tr_msg(e) for e in errs[:8]))
        else:
            self.errors.setText("")

    def _revalidate(self):
        plan = self.state.plan
        if not plan:
            return
        keep = [i for i in plan.issues if i.get("level") != "error"]
        plan.issues = keep + [dict(e, level="error") for e in plan_ops.validate_plan(plan)]
        self._summary()

    def _filter(self):
        self.model.set_filter(self.f_text.text(), self.f_action.currentData() or "", self.f_cat.currentData() or "")

    def _check_shown(self, on: bool):
        for r in range(self.model.rowCount()):
            it = self.model.item_at(r)
            if it.action != "skip":
                it.selected = on
        self.model.refresh()
        self._revalidate()

    def _select_row(self, cur: QModelIndex, prev: QModelIndex):
        if not cur.isValid():
            return
        it = self.model.item_at(cur.row())
        lines = [f"{tr('col_source')}: {it.src}", f"{tr('col_dest')}: {it.dst or '—'}", f"{tr('col_action')}: {tr('act_' + it.action)}",
                 f"{tr('col_reason')}: {reason_text(it)}", f"{tr('col_size')}: {it.size / 1024:.1f} KB"]
        for k, v in it.meta_view.items():
            lines.append(f"{tr('meta_' + k)}: {v}")
        self.detail.setPlainText("\n".join(lines))
        self.thumb.clear()
        if it.category == "images" and it.size < 60 * 1024 * 1024:
            try:
                from PIL import Image
                from ..core.safety import lp
                with Image.open(lp(it.src)) as im:
                    if im.format == "JPEG":
                        im.draft("RGB", (480, 360))
                    im = im.convert("RGBA")
                    im.thumbnail((320, 240))
                    q = QImage(im.tobytes("raw", "RGBA"), im.width, im.height, QImage.Format_RGBA8888).copy()
                self.thumb.setPixmap(QPixmap.fromImage(q))
            except Exception:
                self.thumb.setText(tr("thumb_none"))
        else:
            self.thumb.setText(tr("thumb_none"))

    # -- Duplikate
    def _fill_tree(self):
        self._building_tree = True
        self.tree.clear()
        plan = self.state.plan
        if plan:
            for g in plan.groups:
                top = QTreeWidgetItem([("" if True else ""), tr("kind_" + g.kind), tr("cat_" + g.category), str(len(g.members)),
                                       os.path.basename(g.keeper)])
                top.setFlags(top.flags() | Qt.ItemIsUserCheckable)
                top.setCheckState(0, Qt.Checked if g.confirmed else Qt.Unchecked)
                top.setData(0, Qt.UserRole, g.id)
                top.setData(0, Qt.AccessibleTextRole, tr("group_a11y", kind=tr("kind_" + g.kind), n=len(g.members), keep=os.path.basename(g.keeper)))
                for m in g.members:
                    ch = QTreeWidgetItem(["", "★" if m == g.keeper else "", "", "", m])
                    ch.setData(0, Qt.UserRole + 1, m)
                    top.addChild(ch)
                self.tree.addTopLevelItem(top)
        self._building_tree = False

    def _tree_changed(self, item: QTreeWidgetItem, col: int):
        if self._building_tree or col != 0 or item.parent() is not None:
            return
        gid = item.data(0, Qt.UserRole)
        plan_ops.confirm_group(self.state.plan, gid, item.checkState(0) == Qt.Checked)
        self.model.refresh()
        self._revalidate()

    def _group_of_current(self):
        it = self.tree.currentItem()
        if it is None:
            return None, None
        return (it if it.parent() is None else it.parent()), it

    def _keep_this(self):
        top, it = self._group_of_current()
        if top is None or it.parent() is None:
            QMessageBox.information(self, tr("app_title"), tr("keep_pick_file"))
            return
        gid, path = top.data(0, Qt.UserRole), it.data(0, Qt.UserRole + 1)
        plan_ops.set_keeper(self.state.plan, gid, path)
        open_ = top.isExpanded()
        self._fill_tree()
        for i in range(self.tree.topLevelItemCount()):
            t = self.tree.topLevelItem(i)
            if t.data(0, Qt.UserRole) == gid:
                t.setExpanded(open_)
                self.tree.setCurrentItem(t)
        self.model.refresh()
        self._revalidate()

    def _toggle_group(self):
        top, _ = self._group_of_current()
        if top is not None:
            top.setCheckState(0, Qt.Unchecked if top.checkState(0) == Qt.Checked else Qt.Checked)

    def _confirm_all(self, on: bool):
        if on and self.state.plan and self.state.plan.groups:
            r = QMessageBox.question(self, tr("app_title"), tr("confirm_all_text", n=len(self.state.plan.groups)),
                                     QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if r != QMessageBox.Yes:
                return
        plan_ops.confirm_all(self.state.plan, on)
        self._fill_tree()
        self.model.refresh()
        self._revalidate()

    # -- Sonstiges
    def _export_csv(self):
        plan = self.state.plan
        if not plan:
            return
        f, _ = QFileDialog.getSaveFileName(self, tr("btn_export_csv"), "sortybox-plan.csv", "CSV (*.csv)")
        if not f:
            return
        try:
            with open(f, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(["action", "selected", "category", "source", "destination", "reason", "size"])
                for it in plan.items:
                    w.writerow([it.action, int(it.selected), it.category, it.src, it.dst, reason_text(it), it.size])
        except OSError as e:
            QMessageBox.warning(self, tr("app_title"), str(e))

    def _show_issues(self):
        plan = self.state.plan
        if not plan:
            return
        txt = "\n".join(("⚠ " if i.get("level") == "error" else "ℹ ") + tr_msg(i) for i in plan.issues) or tr("no_issues")
        QMessageBox.information(self, tr("btn_show_issues"), txt[:6000])

    def _go(self):
        if self.state.plan and not [i for i in self.state.plan.issues if i.get("level") == "error"]:
            self.proceed.emit()
