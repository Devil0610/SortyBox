"""Seiten: Allgemein (Quellen, Modus, Muelleimer), Einfuehrung, Hilfe."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QRadioButton, QScrollArea,
                               QSpinBox, QTextBrowser, QVBoxLayout, QWidget, QFrame)

from ..core.models import CATEGORIES, FOLDER_KINDS
from ..i18n import tr
from . import pixelart
from .appearance import pil_to_pixmap
from .state import AppState
from .widgets import DirEdit, InfoButton, PathList, a11y, button, label, with_info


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
        g = QGroupBox(tr("grp_what"))
        gl = QVBoxLayout(g)
        gl.addWidget(label(tr("what_hint"), "muted"))
        self.sort_files = QCheckBox(tr("opt_sort_files"))
        a11y(self.sort_files, tr("opt_sort_files"), tr("opt_sort_files_desc"))
        self.sort_folders = QCheckBox(tr("opt_sort_folders"))
        a11y(self.sort_folders, tr("opt_sort_folders"), tr("opt_sort_folders_desc"))
        gl.addWidget(with_info(self.sort_files, tr("opt_sort_files_desc")))
        gl.addWidget(with_info(self.sort_folders, tr("opt_sort_folders_desc")))
        for cb in (self.sort_files, self.sort_folders):
            cb.toggled.connect(self._store)
        lay.addWidget(g)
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
        # Ganze Ordner
        self.folder_group = QGroupBox(tr("grp_folders"))
        gl = QVBoxLayout(self.folder_group)
        gl.addWidget(with_info(label(tr("folders_hint"), "muted"), tr("info_folders")))
        self.kind_boxes: dict[str, QCheckBox] = {}
        for k in FOLDER_KINDS:
            cb = QCheckBox(f"{tr('fkind_' + k)} – {tr('fkind_' + k + '_desc')}")
            a11y(cb, tr("fkind_" + k), tr("fkind_" + k + "_desc"))
            cb.toggled.connect(self._store)
            self.kind_boxes[k] = cb
            gl.addWidget(cb)
        form = QFormLayout()
        self.share = QSpinBox(); self.share.setRange(1, 100); self.share.setSuffix(" %")
        self.min_files = QSpinBox(); self.min_files.setRange(1, 100000)
        self.depth = QSpinBox(); self.depth.setRange(1, 50)
        for w, k in ((self.share, "fld_share"), (self.min_files, "fld_files"), (self.depth, "fld_depth")):
            a11y(w, tr(k), tr(k + "_desc"))
            w.valueChanged.connect(self._store)
            form.addRow(tr(k) + ":", with_info(w, tr(k + "_desc")))
        gl.addLayout(form)
        self.cleanup = QCheckBox(tr("fld_cleanup_opt"))
        a11y(self.cleanup, tr("fld_cleanup_opt"), tr("fld_cleanup_desc"))
        self.cleanup.toggled.connect(self._store)
        gl.addWidget(with_info(self.cleanup, tr("fld_cleanup_desc")))
        lay.addWidget(self.folder_group)
        # Wohin
        g = QGroupBox(tr("grp_layout"))
        gl = QVBoxLayout(g)
        self.layout_group = QButtonGroup(self)
        self.lay_custom = QRadioButton(tr("layout_custom_opt"))
        self.lay_inplace = QRadioButton(tr("layout_inplace_opt"))
        a11y(self.lay_custom, tr("layout_custom_opt"), tr("layout_custom_desc"))
        a11y(self.lay_inplace, tr("layout_inplace_opt"), tr("layout_inplace_desc"))
        for rb, key in ((self.lay_custom, "layout_custom_desc"), (self.lay_inplace, "layout_inplace_desc")):
            self.layout_group.addButton(rb)
            gl.addWidget(with_info(rb, tr(key) + ("" if rb is self.lay_custom else " " + tr("info_layout"))))
            rb.toggled.connect(self._store)
        self.layout_hint = label("", "muted")
        gl.addWidget(self.layout_hint)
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
        self.sort_files.setChecked(cfg.sort_files)
        self.sort_folders.setChecked(cfg.sort_folders)
        for k, cb in self.kind_boxes.items():
            cb.setChecked(k in cfg.folder.kinds)
        self.share.setValue(int(cfg.folder.min_share))
        self.min_files.setValue(int(cfg.folder.min_files))
        self.depth.setValue(int(cfg.folder.max_depth))
        self.cleanup.setChecked(cfg.folder.cleanup_empty)
        (self.lay_inplace if cfg.layout == "in_source" else self.lay_custom).setChecked(True)
        self._refresh_enabled()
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
        cfg.sort_files = self.sort_files.isChecked()
        cfg.sort_folders = self.sort_folders.isChecked()
        cfg.folder.kinds = [k for k, cb in self.kind_boxes.items() if cb.isChecked()]
        cfg.folder.min_share = self.share.value()
        cfg.folder.min_files = self.min_files.value()
        cfg.folder.max_depth = self.depth.value()
        cfg.folder.cleanup_empty = self.cleanup.isChecked()
        cfg.layout = "in_source" if self.lay_inplace.isChecked() else "custom"
        cfg.sources = self.sources.paths()
        self._refresh_enabled()
        cfg.mode = "copy" if self.mode_copy.isChecked() else "move"
        cfg.trash_mode = "central" if self.trash_central.isChecked() else "local"
        cfg.trash_central = self.central_dir.text()
        self.central_dir.setEnabled(cfg.trash_mode == "central")
        cfg.verify_mode = "fast" if self.v_fast.isChecked() else "full"
        cfg.deep_check = self.deep.isChecked()
        self.state.configChanged.emit()

    def _refresh_enabled(self):
        on = self.sort_folders.isChecked()
        self.folder_group.setEnabled(on)
        for cb in self.cat_boxes.values():
            cb.setEnabled(self.sort_files.isChecked())
        if self.lay_inplace.isChecked():
            names = ", ".join(tr("cat_" + k) for k in ("images", "video", "music", "forms", "installers", "files", "games"))
            src = self.state.cfg.sources[0] if self.state.cfg.sources else tr("layout_inplace_names")
            self.layout_hint.setText(tr("layout_inplace_names") + " " + names + (f"  ({src})" if self.state.cfg.sources else ""))
        else:
            self.layout_hint.setText("")

    def showEvent(self, e):
        super().showEvent(e)
        self.load()


class FolderDestPanel(QScrollArea):
    """Zielordner je Ordnerart (nur bei eigenen Zielordnern und ganzen Ordnern)."""

    changed = Signal()

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.addWidget(label(tr("fld_dests"), "h2"))
        lay.addWidget(label(tr("folders_hint"), "muted"))
        self.edits: dict[str, DirEdit] = {}
        for k in FOLDER_KINDS:
            lay.addWidget(label(tr("fkind_" + k), "h3"))
            e = DirEdit("fld_dest_name")
            e.edit.setAccessibleName(tr("fld_dest_name", kind=tr("fkind_" + k)))
            e.edit.setPlaceholderText(tr("fkind_" + k + "_desc"))
            e.changed.connect(self._store)
            self.edits[k] = e
            lay.addWidget(e)
        lay.addStretch(1)
        self._loading = False

    def load(self):
        self._loading = True
        cfg = self.state.cfg
        for k, e in self.edits.items():
            e.setText(cfg.folder.dests.get(k, "") or (cfg.categories[k].dest_root if k in cfg.categories else ""))
            e.setEnabled(k in cfg.folder.kinds)
        self._loading = False

    def _store(self, *_):
        if self._loading:
            return
        for k, e in self.edits.items():
            self.state.cfg.folder.dests[k] = e.text()
        self.state.configChanged.emit()

    def showEvent(self, e):
        super().showEvent(e)
        self.load()


CONTACT_MAIL = "timdetlefsen23@gmail.com"
PROJECT_URL = "https://github.com/Devil0610/SortyBox"


class AboutDialog(QDialog):
    """Version, Autor, Kontakt. Sorty stellt sich vor."""

    def __init__(self, parent=None, state=None):
        super().__init__(parent)
        from .. import __version__
        self.state = state
        self.setWindowTitle(tr("about_title"))
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        pic = QLabel()
        pic.setAlignment(Qt.AlignCenter)
        pic.setPixmap(pil_to_pixmap(pixelart.mascot_image("happy", 10)))
        pic.setAccessibleName("")
        lay.addWidget(pic)
        t = label("SortyBox", "h1")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        v = label(tr("about_version", version=__version__), "muted")
        v.setAlignment(Qt.AlignCenter)
        lay.addWidget(v)
        body = QTextBrowser()
        body.setOpenExternalLinks(True)
        body.setAccessibleName(tr("about_title"))
        body.setHtml(
            f"<p align='center'><b>{tr('about_made_for')}</b><br>{tr('about_author')}</p>"
            f"<p align='center'>{tr('about_license')}</p>"
            f"<p align='center'>{tr('about_contact')}: <a href='mailto:{CONTACT_MAIL}'>{CONTACT_MAIL}</a><br>"
            f"{tr('about_site')}: <a href='{PROJECT_URL}'>{PROJECT_URL}</a></p>")
        body.setMinimumHeight(190)
        lay.addWidget(body)
        if state is not None:
            bu = button(tr("upd_button"))
            bu.clicked.connect(self._update)
            lay.addWidget(bu)
        b = button(tr("about_close"), "primary")
        b.clicked.connect(self.accept)
        lay.addWidget(b)

    def _update(self):
        from .updatedialog import UpdateDialog
        UpdateDialog(self.state, self).exec()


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
