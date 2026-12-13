"""Seite "Bestandsliste & Vergleich": Ordner erfassen, filtern, Staende speichern, vergleichen, als Excel/LibreOffice/CSV ausgeben."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QProgressBar, QRadioButton, QScrollArea, QTableView, QVBoxLayout, QWidget, QButtonGroup, QDoubleSpinBox)

from ..core import export as ex
from ..core import inventory as inv
from ..i18n import tr, tr_msg
from ..core.safety import is_within
from .flows import fmt_size, open_folder
from .runner import TaskRunner
from .state import AppState
from .widgets import Banner, DirEdit, PathList, a11y, button, label

VIEW_COLS = ["rel_path", "ext", "category", "size", "mtime_date", "mtime_time", "capture_date", "capture_time", "year", "ort"]
CAT_KEYS = ["images", "music", "video", "forms", "installers", "files", "other"]


class SheetModel(QAbstractTableModel):
    """Zeigt ein export.Sheet (Kopfzeile + Zeilen) in einer Tabelle. Zeigt nur an, aendert nichts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sheet = ex.Sheet("", [], [], [])

    def set_sheet(self, sheet: ex.Sheet) -> None:
        self.beginResetModel()
        self.sheet = sheet
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.sheet.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.sheet.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal and section < len(self.sheet.headers):
            return self.sheet.headers[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        v = self.sheet.rows[index.row()][index.column()]
        if role == Qt.DisplayRole:
            if v is None:
                return ""
            typ = self.sheet.types[index.column()]
            return str(v)
        if role == Qt.TextAlignmentRole and self.sheet.types[index.column()] in ("int", "float"):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ToolTipRole:
            return "" if v is None else str(v)
        return None


def _table(name: str, desc: str) -> QTableView:
    t = QTableView()
    a11y(t, name, desc)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    t.horizontalHeader().setStretchLastSection(True)
    t.setMinimumHeight(340)
    return t


def default_export_dir(roots: list[str] | None = None) -> str:
    """Ausgabeordner, der nie in einem erfassten Ordner liegt (sonst wuerde die erste Ausgabe abgelehnt)."""
    from ..core.safety import is_within
    roots = roots or []
    cands = [Path.home() / "Documents", Path.home() / "Dokumente", Path.home() / "Desktop", Path.home() / "Schreibtisch", Path.home()]
    for cand in cands:
        if cand.is_dir() and not any(is_within(str(cand), r) for r in roots):
            return str(cand)
    from .. import paths
    d = paths.data_dir() / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


class InventoryPage(QScrollArea):
    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.runner = TaskRunner(self)
        self.rows: list[dict] = []
        self.info: inv.SnapshotInfo | None = None
        self.shown: list[dict] = []
        self.old: tuple[inv.SnapshotInfo, list[dict]] | None = None
        self.diff_res: inv.DiffResult | None = None
        self.sort_col, self.sort_desc = "rel_path", False
        self.last_files: list[str] = []
        self.flt = inv.InvFilter()
        self._busy = False
        self._loading = True
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.addWidget(label(tr("inv_title"), "h1"))
        lay.addWidget(label(tr("inv_intro"), "muted"))
        lay.addWidget(Banner(tr("inv_privacy"), "ℹ"))

        # ---- Ordner und Erfassen
        g = QGroupBox(tr("inv_grp_scan"))
        gl = QVBoxLayout(g)
        gl.addWidget(label(tr("inv_roots_hint"), "muted"))
        self.roots = PathList()
        gl.addWidget(self.roots)
        row = QHBoxLayout()
        self.b_roots_from_cfg = button(tr("inv_roots_from_wizard"), desc=tr("inv_roots_from_wizard_desc"))
        row.addWidget(self.b_roots_from_cfg)
        row.addStretch(1)
        gl.addLayout(row)
        row = QHBoxLayout()
        self.hash_box = QComboBox()
        for k in inv.HASH_MODES:
            self.hash_box.addItem(tr("inv_hash_" + k), k)
        a11y(self.hash_box, tr("inv_hash_label"), tr("inv_hash_desc"))
        row.addWidget(QLabel(tr("inv_hash_label") + ":"))
        row.addWidget(self.hash_box, 1)
        gl.addLayout(row)
        self.read_meta = QCheckBox(tr("inv_read_meta"))
        a11y(self.read_meta, tr("inv_read_meta"), tr("inv_read_meta_desc"))
        self.auto_save = QCheckBox(tr("inv_auto_save"))
        a11y(self.auto_save, tr("inv_auto_save"), tr("inv_auto_save_desc"))
        gl.addWidget(self.read_meta)
        gl.addWidget(self.auto_save)
        row = QHBoxLayout()
        self.b_scan = button(tr("inv_btn_scan"), "primary", tr("inv_btn_scan_desc"))
        self.b_cancel = button(tr("inv_btn_cancel"), desc=tr("inv_btn_cancel_desc"))
        self.b_cancel.setEnabled(False)
        row.addWidget(self.b_scan)
        row.addWidget(self.b_cancel)
        row.addStretch(1)
        gl.addLayout(row)
        self.progress = QProgressBar()
        a11y(self.progress, tr("progress_name"))
        self.progress.setVisible(False)
        self.status = label("", wrap=True)
        self.status.setAccessibleName(tr("status_name"))
        gl.addWidget(self.progress)
        gl.addWidget(self.status)
        self.issue_lbl = label("", "danger")
        gl.addWidget(self.issue_lbl)
        lay.addWidget(g)

        # ---- Filter
        g = QGroupBox(tr("inv_grp_filter"))
        grid = QGridLayout(g)
        r = 0
        self.date_field = QComboBox()
        for k in inv.DATE_FIELDS:
            self.date_field.addItem(tr("inv_datefield_" + k), k)
        self.date_field.setCurrentIndex(inv.DATE_FIELDS.index("mtime"))
        a11y(self.date_field, tr("inv_f_datefield"), tr("inv_f_datefield_desc"))
        grid.addWidget(QLabel(tr("inv_f_datefield") + ":"), r, 0)
        grid.addWidget(self.date_field, r, 1, 1, 3)
        r += 1
        self.d_from, self.d_to = QLineEdit(), QLineEdit()
        self.t_from, self.t_to = QLineEdit(), QLineEdit()
        for w, n, ph in ((self.d_from, "inv_f_date_from", tr("inv_date_placeholder")),
                         (self.d_to, "inv_f_date_to", tr("inv_date_placeholder")),
                         (self.t_from, "inv_f_time_from", "HH:MM"), (self.t_to, "inv_f_time_to", "HH:MM")):
            w.setPlaceholderText(ph)
            a11y(w, tr(n), tr(n + "_desc"))
        grid.addWidget(QLabel(tr("inv_f_date_from") + ":"), r, 0)
        grid.addWidget(self.d_from, r, 1)
        grid.addWidget(QLabel(tr("inv_f_date_to") + ":"), r, 2)
        grid.addWidget(self.d_to, r, 3)
        r += 1
        grid.addWidget(QLabel(tr("inv_f_time_from") + ":"), r, 0)
        grid.addWidget(self.t_from, r, 1)
        grid.addWidget(QLabel(tr("inv_f_time_to") + ":"), r, 2)
        grid.addWidget(self.t_to, r, 3)
        r += 1
        self.years = QLineEdit()
        self.years.setPlaceholderText("2019, 2020")
        a11y(self.years, tr("inv_f_years"), tr("inv_f_years_desc"))
        grid.addWidget(QLabel(tr("inv_f_years") + ":"), r, 0)
        grid.addWidget(self.years, r, 1, 1, 3)
        r += 1
        self.incl_unknown = QCheckBox(tr("inv_f_unknown"))
        a11y(self.incl_unknown, tr("inv_f_unknown"), tr("inv_f_unknown_desc"))
        grid.addWidget(self.incl_unknown, r, 0, 1, 4)
        r += 1
        self.cat_boxes: dict[str, QCheckBox] = {}
        crow = QHBoxLayout()
        for c in CAT_KEYS:
            cb = QCheckBox(tr("cat_" + c) if c != "other" else tr("inv_cat_other"))
            a11y(cb, cb.text(), tr("inv_f_cat_desc"))
            self.cat_boxes[c] = cb
            crow.addWidget(cb)
        crow.addStretch(1)
        grid.addWidget(QLabel(tr("inv_categories") + ":"), r, 0)
        grid.addLayout(crow, r, 1, 1, 3)
        r += 1
        self.exts = QLineEdit()
        self.exts.setPlaceholderText("jpg, pdf")
        a11y(self.exts, tr("inv_exts"), tr("inv_f_exts_desc"))
        grid.addWidget(QLabel(tr("inv_exts") + ":"), r, 0)
        grid.addWidget(self.exts, r, 1, 1, 3)
        r += 1
        self.name_c, self.path_c = QLineEdit(), QLineEdit()
        a11y(self.name_c, tr("inv_name_contains"), tr("inv_f_text_desc"))
        a11y(self.path_c, tr("inv_path_contains"), tr("inv_f_text_desc"))
        grid.addWidget(QLabel(tr("inv_name_contains") + ":"), r, 0)
        grid.addWidget(self.name_c, r, 1)
        grid.addWidget(QLabel(tr("inv_path_contains") + ":"), r, 2)
        grid.addWidget(self.path_c, r, 3)
        r += 1
        self.place = QComboBox()
        for k, n in (("any", tr("inv_place_any")), ("known", tr("inv_place_known")), ("unknown", tr("inv_place_unknown"))):
            self.place.addItem(n, k)
        a11y(self.place, tr("inv_place"), tr("inv_f_place_desc"))
        grid.addWidget(QLabel(tr("inv_place") + ":"), r, 0)
        grid.addWidget(self.place, r, 1, 1, 3)
        r += 1
        self.size_min, self.size_max = QLineEdit(), QLineEdit()
        a11y(self.size_min, tr("inv_f_size_min"), tr("inv_f_size_desc"))
        a11y(self.size_max, tr("inv_f_size_max"), tr("inv_f_size_desc"))
        grid.addWidget(QLabel(tr("inv_f_size_min") + ":"), r, 0)
        grid.addWidget(self.size_min, r, 1)
        grid.addWidget(QLabel(tr("inv_f_size_max") + ":"), r, 2)
        grid.addWidget(self.size_max, r, 3)
        r += 1
        row = QHBoxLayout()
        self.b_apply = button(tr("inv_btn_apply"), "primary", tr("inv_btn_apply_desc"))
        self.b_reset = button(tr("inv_btn_reset"), desc=tr("inv_btn_reset_desc"))
        row.addWidget(self.b_apply)
        row.addWidget(self.b_reset)
        row.addStretch(1)
        grid.addLayout(row, r, 0, 1, 4)
        r += 1
        self.filter_err = label("", "danger")
        grid.addWidget(self.filter_err, r, 0, 1, 4)
        lay.addWidget(g)

        # ---- Liste
        g = QGroupBox(tr("inv_grp_list"))
        gl = QVBoxLayout(g)
        self.count_lbl = label(tr("inv_none_yet"), wrap=True)
        self.count_lbl.setAccessibleName(tr("inv_count_name"))
        gl.addWidget(self.count_lbl)
        self.model = SheetModel(self)
        self.table = _table(tr("inv_table_name"), tr("inv_table_desc"))
        self.table.setModel(self.model)
        self.table.horizontalHeader().setSectionsClickable(True)
        gl.addWidget(self.table)
        lay.addWidget(g)

        # ---- Vergleich
        g = QGroupBox(tr("inv_grp_compare"))
        gl = QVBoxLayout(g)
        gl.addWidget(label(tr("inv_compare_hint"), "muted"))
        row = QHBoxLayout()
        self.snap_box = QComboBox()
        a11y(self.snap_box, tr("inv_compare_with"), tr("inv_compare_with_desc"))
        self.b_compare = button(tr("inv_btn_compare"), "primary", tr("inv_btn_compare_desc"))
        row.addWidget(QLabel(tr("inv_compare_with") + ":"))
        row.addWidget(self.snap_box, 1)
        row.addWidget(self.b_compare)
        gl.addLayout(row)
        self.cmp_lbl = label("", wrap=True)
        self.cmp_lbl.setAccessibleName(tr("inv_cmp_name"))
        gl.addWidget(self.cmp_lbl)
        self.ch_model = SheetModel(self)
        self.ch_table = _table(tr("inv_changes_name"), tr("inv_changes_desc"))
        self.ch_table.setModel(self.ch_model)
        gl.addWidget(self.ch_table)
        lay.addWidget(g)

        # ---- Ausgabe
        g = QGroupBox(tr("inv_grp_export"))
        gl = QVBoxLayout(g)
        self.fmt_group = QButtonGroup(self)
        self.fmt_btns: dict[str, QRadioButton] = {}
        for k, n in (("xlsx", tr("inv_fmt_xlsx")), ("ods", tr("inv_fmt_ods")), ("csv", tr("inv_fmt_csv"))):
            rb = QRadioButton(n)
            a11y(rb, n, tr("inv_fmt_" + k + "_desc"))
            self.fmt_group.addButton(rb)
            self.fmt_btns[k] = rb
            gl.addWidget(rb)
        self.fmt_btns["xlsx"].setChecked(True)
        row = QHBoxLayout()
        self.csv_style = QComboBox()
        self.csv_style.addItem(tr("inv_csv_de"), "de")
        self.csv_style.addItem(tr("inv_csv_intl"), "intl")
        a11y(self.csv_style, tr("inv_csv_label"), tr("inv_csv_desc"))
        row.addWidget(QLabel(tr("inv_csv_label") + ":"))
        row.addWidget(self.csv_style, 1)
        gl.addLayout(row)
        self.cols_box = QComboBox()
        self.cols_box.addItem(tr("inv_cols_all"), "all")
        self.cols_box.addItem(tr("inv_cols_compact"), "compact")
        a11y(self.cols_box, tr("inv_cols_label"), tr("inv_cols_desc"))
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("inv_cols_label") + ":"))
        row.addWidget(self.cols_box, 1)
        gl.addLayout(row)
        self.out_dir = DirEdit("inv_out_dir")
        gl.addWidget(label(tr("inv_out_hint"), "muted"))
        gl.addWidget(self.out_dir)
        row = QHBoxLayout()
        self.base = QLineEdit()
        a11y(self.base, tr("inv_base_name"), tr("inv_base_name_desc"))
        row.addWidget(QLabel(tr("inv_base_name") + ":"))
        row.addWidget(self.base, 1)
        gl.addLayout(row)
        row = QHBoxLayout()
        self.b_export = button(tr("inv_btn_export"), "primary", tr("inv_btn_export_desc"))
        self.b_export_changes = button(tr("inv_btn_export_changes"), desc=tr("inv_btn_export_changes_desc"))
        self.b_open = button(tr("btn_open_out"), desc=tr("btn_open_out_desc"))
        self.b_open.setEnabled(False)
        row.addWidget(self.b_export)
        row.addWidget(self.b_export_changes)
        row.addWidget(self.b_open)
        row.addStretch(1)
        gl.addLayout(row)
        self.out_msg = label("", wrap=True)
        self.out_msg.setAccessibleName(tr("inv_out_status"))
        gl.addWidget(self.out_msg)
        lay.addWidget(g)
        lay.addStretch(1)

        # ---- Verbindungen
        self.b_scan.clicked.connect(self.start_scan)
        self.b_cancel.clicked.connect(self.runner.request_cancel)
        self.b_roots_from_cfg.clicked.connect(lambda: self.roots.set_paths(list(self.state.cfg.sources)))
        self.b_apply.clicked.connect(self.apply_filter)
        self.b_reset.clicked.connect(self.reset_filter)
        for w in (self.d_from, self.d_to, self.t_from, self.t_to, self.years, self.exts, self.name_c, self.path_c, self.size_min, self.size_max):
            w.returnPressed.connect(self.apply_filter)
        for w in (self.date_field, self.place):
            w.currentIndexChanged.connect(lambda *_: self.apply_filter())
        for cb in list(self.cat_boxes.values()) + [self.incl_unknown]:
            cb.toggled.connect(lambda *_: self.apply_filter())
        self.table.horizontalHeader().sectionClicked.connect(self._header_clicked)
        self.b_compare.clicked.connect(self.start_compare)
        self.b_export.clicked.connect(lambda: self.start_export(False))
        self.b_export_changes.clicked.connect(lambda: self.start_export(True))
        self.b_open.clicked.connect(self._open_out)
        self.runner.progress.connect(self._on_progress)
        self.runner.finished.connect(self._on_done)
        self.runner.failed.connect(self._on_fail)
        self.runner.cancelled.connect(self._on_cancel)
        self.hash_box.currentIndexChanged.connect(lambda *_: self._save_prefs())
        for w in (self.read_meta, self.auto_save):
            w.toggled.connect(lambda *_: self._save_prefs())
        for rb in self.fmt_btns.values():
            rb.toggled.connect(lambda *_: self._save_prefs())
        self.out_dir.changed.connect(self._save_prefs)
        self.roots.changed.connect(self._save_prefs)
        self._load_prefs()
        self._refresh_snapshots()
        self._set_busy(False)

    # ---------------------------------------------------------------- Einstellungen
    def _load_prefs(self):
        s = self.state.settings
        self._loading = True
        self.roots.set_paths(list(s.inv_roots) or list(self.state.cfg.sources))
        i = self.hash_box.findData(s.inv_hash)
        self.hash_box.setCurrentIndex(i if i >= 0 else 1)
        self.read_meta.setChecked(bool(s.inv_read_meta))
        self.auto_save.setChecked(bool(s.inv_auto_save))
        (self.fmt_btns.get(s.inv_fmt) or self.fmt_btns["xlsx"]).setChecked(True)
        self.out_dir.setText(s.inv_export_dir or default_export_dir(self.roots.paths()))
        self.base.setText(tr("inv_default_base"))
        self._loading = False

    def _save_prefs(self):
        if self._loading:
            return
        s = self.state.settings
        s.inv_roots = self.roots.paths()
        s.inv_hash = self.hash_box.currentData()
        s.inv_read_meta = self.read_meta.isChecked()
        s.inv_auto_save = self.auto_save.isChecked()
        s.inv_fmt = self._fmt()
        s.inv_export_dir = self.out_dir.text()

    def _fmt(self) -> str:
        return next((k for k, rb in self.fmt_btns.items() if rb.isChecked()), "xlsx")

    # ---------------------------------------------------------------- Zustand
    def _set_busy(self, busy: bool):
        self._busy = busy
        for w in (self.b_scan, self.b_compare, self.b_export, self.b_export_changes):
            w.setEnabled(not busy)
        self.b_cancel.setEnabled(busy)
        self.b_export.setEnabled(not busy and bool(self.rows))
        self.b_export_changes.setEnabled(not busy and self.diff_res is not None)
        self.b_compare.setEnabled(not busy and bool(self.rows) and self.snap_box.count() > 0)

    def _refresh_snapshots(self):
        cur = self.snap_box.currentData()
        self.snap_box.clear()
        for i in inv.list_snapshots():
            if self.info is not None and i.id == self.info.id:
                continue
            self.snap_box.addItem(tr("inv_snap_item", date=i.created.replace("T", " "), n=i.count, roots=", ".join(os.path.basename(r) or r for r in i.roots)), i.path)
        j = self.snap_box.findData(cur)
        if j >= 0:
            self.snap_box.setCurrentIndex(j)

    # ---------------------------------------------------------------- Erfassen
    def start_scan(self):
        roots = self.roots.paths()
        if not roots:
            self.status.setText("⚠ " + tr("cfg_no_sources"))
            return
        self.issue_lbl.setText("")
        mode, meta, save = self.hash_box.currentData(), self.read_meta.isChecked(), self.auto_save.isChecked()
        self._task = "scan"
        self._set_busy(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status.setText(tr("stage_scan"))

        def work(prog, cancel, pause):
            rows, issues = inv.collect(roots, mode, meta, progress=prog, cancel=cancel)
            if save:
                info = inv.save_snapshot(rows, roots, mode)
            else:
                info = inv.SnapshotInfo(id="", created=datetime.now().isoformat(timespec="seconds"), roots=[os.path.abspath(r) for r in roots],
                                        count=len(rows), hash_mode=mode)
            return info, rows, issues
        self.runner.start(work)

    def _on_progress(self, stage: str, a: int, b: int, d: str):
        txt = tr("stage_scan") if stage == "scan" else tr("inv_stage_read") if stage == "read" else tr("inv_stage_" + stage) if stage in ("compare", "export", "load") else stage
        if b > 0:
            self.progress.setRange(0, b)
            self.progress.setValue(min(a, b))
            self.status.setText(f"{txt}: {a} / {b}")
        else:
            self.progress.setRange(0, 0)
            self.status.setText(f"{txt}: {a}")

    def _on_done(self, res):
        self.progress.setVisible(False)
        task = self._task
        if task == "scan":
            info, rows, issues = res
            self.info, self.rows = info, rows
            self.diff_res, self.old = None, None
            self.ch_model.set_sheet(ex.Sheet("", [], [], []))
            self.cmp_lbl.setText("")
            self.status.setText(tr("inv_scan_done", n=len(rows), size=fmt_size(sum(r.get("size") or 0 for r in rows))) + (" " + tr("inv_saved_note") if info.id else ""))
            skipped = [i for i in issues if i["key"] != "issue_symlink"]
            sym = len(issues) - len(skipped)
            msgs = [tr_msg(i) for i in skipped[:5]]
            if len(skipped) > 5:
                msgs.append(tr("del_more", n=len(skipped) - 5))
            if sym:
                msgs.append(tr("inv_symlinks_skipped", n=sym))
            self.issue_lbl.setText("\n".join("⚠ " + m for m in msgs))
            self._refresh_snapshots()
            if any(is_within(self.out_dir.text(), r) for r in info.roots):      # Ausgabeordner lag in einem erfassten Ordner
                self.out_dir.setText(default_export_dir(info.roots))
                self.out_msg.setText(tr("inv_out_moved", path=self.out_dir.text()))
            self.apply_filter()
        elif task == "compare":
            old_info, old_rows, dres = res
            self.old, self.diff_res = (old_info, old_rows), dres
            self._show_diff()
        elif task == "export":
            self.last_files, warns = res.files, res.warnings
            self.b_open.setEnabled(True)
            msg = tr("inv_export_done", files="\n".join(res.files))
            if warns:
                msg += "\n" + "\n".join("⚠ " + tr_msg(w) for w in warns)
            self.out_msg.setText(msg)
        self._set_busy(False)

    def _on_fail(self, e):
        self.progress.setVisible(False)
        self._set_busy(False)
        if isinstance(e, ex.ExportError):
            self.out_msg.setText("⚠ " + tr(e.key, **e.args_))
        elif isinstance(e, ValueError) and str(e).startswith("inv_"):
            self.status.setText("⚠ " + tr(str(e)))
        else:
            self.status.setText("⚠ " + tr("inv_failed", error=f"{type(e).__name__}: {e}"))

    def _on_cancel(self):
        self.progress.setVisible(False)
        self.status.setText(tr("inv_cancelled"))
        self._set_busy(False)

    # ---------------------------------------------------------------- Filter und Tabelle
    def current_filter(self) -> inv.InvFilter:
        f = inv.InvFilter()
        f.date_field = self.date_field.currentData()
        f.date_from, f.date_to = self.d_from.text().strip(), self.d_to.text().strip()
        f.time_from, f.time_to = self.t_from.text().strip(), self.t_to.text().strip()
        ys = []
        for part in self.years.text().replace(";", ",").split(","):
            part = part.strip()
            if part:
                if not part.isdigit():
                    raise ValueError("inv_bad_years")
                ys.append(int(part))
        f.years = ys
        f.include_unknown_date = self.incl_unknown.isChecked()
        f.categories = [c for c, cb in self.cat_boxes.items() if cb.isChecked()]
        f.exts = [e for e in self.exts.text().replace(";", ",").replace(" ", ",").split(",") if e.strip()]
        f.name_contains, f.path_contains = self.name_c.text().strip(), self.path_c.text().strip()
        f.place = self.place.currentData()
        for edit, attr in ((self.size_min, "size_min_kb"), (self.size_max, "size_max_kb")):
            tx = edit.text().strip().replace(",", ".")
            if tx:
                try:
                    setattr(f, attr, float(tx))
                except ValueError:
                    raise ValueError("inv_bad_size")
        return f

    def apply_filter(self):
        self.filter_err.setText("")
        try:
            f = self.current_filter()
            errs = inv.validate_filter(f)
            if errs:
                raise ValueError(errs[0])
        except ValueError as e:
            self.filter_err.setText("⚠ " + tr(str(e)))
            return
        self.flt = f
        self.shown = inv.apply_filter(self.rows, f)
        self._refresh_table()

    def reset_filter(self):
        for w in (self.d_from, self.d_to, self.t_from, self.t_to, self.years, self.exts, self.name_c, self.path_c, self.size_min, self.size_max):
            w.setText("")
        for cb in list(self.cat_boxes.values()) + [self.incl_unknown]:
            cb.blockSignals(True)
            cb.setChecked(False)
            cb.blockSignals(False)
        self.place.blockSignals(True)
        self.place.setCurrentIndex(0)
        self.place.blockSignals(False)
        self.apply_filter()

    def _refresh_table(self):
        rows = inv.sort_rows(self.shown, self.sort_col, self.sort_desc)
        self.model.set_sheet(ex.list_sheet(rows, VIEW_COLS))
        total = sum(r.get("size") or 0 for r in self.shown)
        self.count_lbl.setText(tr("inv_count", shown=len(self.shown), total=len(self.rows), size=fmt_size(total)))
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(0, min(max(self.table.columnWidth(0), 200), 520))
        self._set_busy(self._busy)

    def _header_clicked(self, section: int):
        if section >= len(VIEW_COLS):
            return
        col = VIEW_COLS[section]
        if col == self.sort_col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_col, self.sort_desc = col, False
        self._refresh_table()

    # ---------------------------------------------------------------- Vergleich
    def start_compare(self):
        path = self.snap_box.currentData()
        if not path or self.info is None:
            self.cmp_lbl.setText("⚠ " + tr("inv_need_snapshot"))
            return
        cur_info, cur_rows = self.info, self.rows
        self._task = "compare"
        self._set_busy(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status.setText(tr("inv_stage_compare"))

        def work(prog, cancel, pause):
            old_info, old_rows = inv.load_snapshot(path)
            return old_info, old_rows, inv.diff(old_info, old_rows, cur_info, cur_rows)
        self.runner.start(work)

    def _show_diff(self):
        res, (old_info, _) = self.diff_res, self.old
        s = res.summary
        txt = tr("inv_cmp_summary", date=old_info.created.replace("T", " "), new=s["new"], deleted=s["deleted"], modified=s["modified"],
                 moved=s["moved"], renamed=s["renamed"], unchanged=s["unchanged"])
        if res.ambiguous:
            txt += "\n" + tr("inv_cmp_ambiguous", n=res.ambiguous)
        if res.root_changed:
            txt += "\n" + tr("inv_note_root_changed")
        if res.hash_basis != "hash":
            txt += "\n" + tr("inv_cmp_no_hash")
        self.cmp_lbl.setText(txt)
        self.ch_model.set_sheet(ex.changes_sheet(res))
        self.ch_table.resizeColumnsToContents()
        self.status.setText(tr("inv_cmp_done"))

    # ---------------------------------------------------------------- Ausgabe
    def start_export(self, only_changes: bool):
        if self.info is None:
            return
        if only_changes and self.diff_res is None:
            self.out_msg.setText("⚠ " + tr("inv_need_compare"))
            return
        fmt, style = self._fmt(), self.csv_style.currentData()
        cols = None if self.cols_box.currentData() == "all" else ["rel_path", "name", "ext", "category", "size", "mtime_date", "mtime_time",
                                                                 "capture_date", "capture_time", "year", "ort", "gps_lat", "gps_lon"]
        out_dir, base = self.out_dir.text(), self.base.text().strip() or tr("inv_default_base")
        info, rows_all, shown, flt = self.info, self.rows, list(self.shown), getattr(self, "flt", inv.InvFilter())
        old, res = self.old, self.diff_res
        roots = info.roots
        self._task = "export"
        self._set_busy(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status.setText(tr("inv_stage_export"))

        def work(prog, cancel, pause):
            sheets = []
            if not only_changes:
                rows = inv.sort_rows(shown, self.sort_col, self.sort_desc)
                sheets.append(ex.list_sheet(rows, cols))
            if res is not None:
                sheets.append(ex.changes_sheet(res))
            sheets.append(ex.summary_sheet(ex.summary_pairs(info, rows_all, shown, flt, old[0] if old else None, res)))
            name = base + (("_" + tr("inv_sheet_changes")) if only_changes and fmt != "csv" else "")
            return ex.export(sheets, out_dir, name, fmt, roots=roots, csv_style=style)
        self.runner.start(work)

    def _open_out(self):
        if self.last_files:
            open_folder(os.path.dirname(self.last_files[0]))
