"""Wiederverwendbare Bausteine: Pfadlisten, Kategorie-Einstellungen, Regel-Baukasten, Bestaetigungsdialog mit Wartezeit."""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QScrollArea, QSpinBox, QToolButton, QToolTip, QVBoxLayout, QWidget)

from ..core import profiles as P
from ..core import rules as R
from ..core import templates as T
from ..core.categories import normalize_ext_list
from ..core.config import CategoryConfig, Config, file_dest
from ..core.models import FileRec
from ..i18n import language, tr


def label(text: str = "", name: str = "", wrap: bool = True) -> QLabel:
    l = QLabel(text)
    l.setWordWrap(wrap)
    if name:
        l.setObjectName(name)
    l.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    return l


def a11y(w: QWidget, name: str, desc: str = "") -> QWidget:
    w.setAccessibleName(name)
    if desc:
        w.setAccessibleDescription(desc)
        w.setToolTip(desc)
    return w


class InfoButton(QToolButton):
    """Kleines (i) neben einer Einstellung. Klick oder Enter zeigt die Erklaerung, auch fuer Screenreader lesbar."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._text = text
        self.setText("ⓘ")
        self.setObjectName("info")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAutoRaise(True)
        a11y(self, tr("info_btn_name"), text)
        self.setToolTip(text)
        self.clicked.connect(self._show)

    def _show(self):
        QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()), self._text, self, self.rect(), 20000)


def with_info(w: QWidget, text: str) -> QWidget:
    """Legt ein (i) rechts neben das Widget."""
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(w, 1)
    h.addWidget(InfoButton(text), 0, Qt.AlignTop)
    return box


def button(text: str, name: str = "", desc: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    a11y(b, text.replace("&", ""), desc)
    return b


class Banner(QFrame):
    """Auffaellige Hinweisleiste (z. B. 'Erst testen, dann loeschen')."""

    def __init__(self, text: str = "", icon: str = "⚠", parent=None):
        super().__init__(parent)
        self.setObjectName("banner")
        lay = QHBoxLayout(self)
        self.icon = QLabel(icon)
        self.icon.setStyleSheet("font-size: 24px; background: transparent;")
        self.icon.setAccessibleName("")
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setAccessibleName(tr("a11y_notice"))
        lay.addWidget(self.icon)
        lay.addWidget(self.text, 1)

    def set_text(self, t: str) -> None:
        self.text.setText(t)


# ------------------------------------------------------------------ Pfade
class DropList(QListWidget):
    pathsDropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        dirs = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile() and os.path.isdir(u.toLocalFile())]
        if dirs:
            self.pathsDropped.emit(dirs)
            e.acceptProposedAction()


class PathList(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.list = DropList()
        a11y(self.list, tr("src_list_name"), tr("src_list_desc"))
        self.list.setMinimumHeight(90)
        self.list.pathsDropped.connect(self.add_paths)
        row = QHBoxLayout()
        self.b_add = button(tr("btn_add_folder"), desc=tr("btn_add_folder_desc"))
        self.b_rm = button(tr("btn_remove_folder"), desc=tr("btn_remove_folder_desc"))
        row.addWidget(self.b_add)
        row.addWidget(self.b_rm)
        row.addStretch(1)
        lay.addWidget(self.list)
        lay.addLayout(row)
        self.b_add.clicked.connect(self._pick)
        self.b_rm.clicked.connect(self._remove)

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, tr("dlg_pick_source"))
        if d:
            self.add_paths([d])

    def add_paths(self, ps: list[str]):
        have = {self.list.item(i).text() for i in range(self.list.count())}
        for p in ps:
            p = os.path.normpath(p)
            if p not in have:
                self.list.addItem(p)
                have.add(p)
        self.changed.emit()

    def _remove(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self.changed.emit()

    def paths(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]

    def set_paths(self, ps: list[str]):
        self.list.clear()
        for p in ps:
            self.list.addItem(p)


class DirEdit(QWidget):
    changed = Signal()

    def __init__(self, title_key: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        a11y(self.edit, tr(title_key), tr(title_key + "_desc"))
        self.btn = button(tr("btn_browse"), desc=tr("btn_browse_desc"))
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.btn)
        self._title = tr(title_key)
        self.btn.clicked.connect(self._pick)
        self.edit.textChanged.connect(lambda *_: self.changed.emit())

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, self._title, self.edit.text() or "")
        if d:
            self.edit.setText(os.path.normpath(d))

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, t: str):
        self.edit.setText(t)


# ------------------------------------------------------------------ Regel-Baukasten
class RulesEditor(QWidget):
    changed = Signal()

    def __init__(self, cat: str, parent=None):
        super().__init__(parent)
        self.cat = cat
        self.rules: list[dict] = []
        self._cur = -1
        self._loading = False
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        self.lst = QListWidget()
        a11y(self.lst, tr("rules_list_name"), tr("rules_list_desc"))
        self.lst.setMinimumWidth(190)
        self.b_new = button(tr("rule_new"))
        self.b_del = button(tr("rule_delete"))
        left.addWidget(self.lst, 1)
        left.addWidget(self.b_new)
        left.addWidget(self.b_del)
        root.addLayout(left, 1)
        right = QVBoxLayout()
        form = QFormLayout()
        self.name = QLineEdit()
        a11y(self.name, tr("rule_name"))
        self.enabled = QCheckBox(tr("rule_enabled"))
        self.match = QComboBox()
        self.match.addItem(tr("rule_match_all"), "all")
        self.match.addItem(tr("rule_match_any"), "any")
        a11y(self.match, tr("rule_match"))
        self.action = QComboBox()
        self.action.addItem(tr("rule_action_trash"), "trash")
        self.action.addItem(tr("rule_action_skip"), "skip")
        a11y(self.action, tr("rule_action"), tr("rule_action_desc"))
        form.addRow(tr("rule_name") + ":", self.name)
        form.addRow("", self.enabled)
        form.addRow(tr("rule_match") + ":", self.match)
        form.addRow(tr("rule_action") + ":", self.action)
        right.addLayout(form)
        self.cond_box = QVBoxLayout()
        right.addWidget(label(tr("rule_conditions"), "h2"))
        right.addLayout(self.cond_box)
        self.b_cond = button(tr("rule_add_condition"))
        right.addWidget(self.b_cond)
        self.msg = label("", "danger")
        right.addWidget(self.msg)
        right.addStretch(1)
        root.addLayout(right, 3)
        self.cond_rows: list[dict] = []
        self.lst.currentRowChanged.connect(self._select)
        self.b_new.clicked.connect(self._new)
        self.b_del.clicked.connect(self._delete)
        self.b_cond.clicked.connect(lambda: self._add_cond_row({"field": self._fields()[0], "op": "<", "value": ""}) or self._commit())
        for w in (self.name,):
            w.textEdited.connect(lambda *_: self._commit())
        for w in (self.enabled,):
            w.toggled.connect(lambda *_: self._commit())
        for w in (self.match, self.action):
            w.currentIndexChanged.connect(lambda *_: self._commit())

    def _fields(self) -> list[str]:
        return [f for f, (t, cats) in R.FIELDS.items() if cats is None or self.cat in cats]

    # -- Daten
    def set_rules(self, rules: list[dict]):
        self.rules = [dict(r) for r in rules]
        self._refresh_list()
        if self.rules:
            self.lst.setCurrentRow(0)
        else:
            self._clear_form()

    def get_rules(self) -> list[dict]:
        return [dict(r) for r in self.rules]

    def _refresh_list(self):
        self._loading = True
        self.lst.clear()
        for r in self.rules:
            it = QListWidgetItem(("✓ " if r.get("enabled", True) else "✗ ") + (r.get("name") or tr("rule_unnamed")))
            self.lst.addItem(it)
        self._loading = False

    def _clear_form(self):
        self._cur = -1
        self._loading = True
        self.name.setText("")
        self._clear_conds()
        self._loading = False
        for w in (self.name, self.enabled, self.match, self.action, self.b_cond, self.b_del):
            w.setEnabled(False)

    def _clear_conds(self):
        for row in self.cond_rows:
            row["w"].setParent(None)
            row["w"].deleteLater()
        self.cond_rows = []

    def _select(self, i: int):
        if self._loading:
            return
        if i < 0 or i >= len(self.rules):
            self._clear_form()
            return
        for w in (self.name, self.enabled, self.match, self.action, self.b_cond, self.b_del):
            w.setEnabled(True)
        self._cur = i
        r = self.rules[i]
        self._loading = True
        self.name.setText(r.get("name", ""))
        self.enabled.setChecked(r.get("enabled", True))
        self.match.setCurrentIndex(self.match.findData(r.get("match", "all")))
        self.action.setCurrentIndex(self.action.findData(r.get("action", "trash")))
        self._clear_conds()
        for c in r.get("conditions", []):
            self._add_cond_row(c)
        self._loading = False
        self._validate()

    def _new(self):
        f = self._fields()[0]
        self.rules.append({"name": tr("rule_unnamed"), "enabled": True, "match": "all", "action": "trash",
                           "categories": [self.cat], "conditions": [{"field": f, "op": "<", "value": "1"}]})
        self._refresh_list()
        self.lst.setCurrentRow(len(self.rules) - 1)
        self.changed.emit()

    def _delete(self):
        if 0 <= self._cur < len(self.rules):
            del self.rules[self._cur]
            self._refresh_list()
            if self.rules:
                self.lst.setCurrentRow(min(self._cur, len(self.rules) - 1))
            else:
                self._clear_form()
            self.changed.emit()

    def _add_cond_row(self, c: dict):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        fcb, ocb, val, rm = QComboBox(), QComboBox(), QLineEdit(), button(tr("rule_remove_condition"))
        a11y(fcb, tr("rule_field")); a11y(ocb, tr("rule_op")); a11y(val, tr("rule_value"))
        for f in self._fields():
            fcb.addItem(tr("field_" + f), f)
        idx = fcb.findData(c.get("field"))
        fcb.setCurrentIndex(max(0, idx))

        def fill_ops():
            ocb.blockSignals(True)
            cur = ocb.currentData() or c.get("op")
            ocb.clear()
            typ = R.FIELDS[fcb.currentData()][0]
            for o in R.OPS[typ]:
                ocb.addItem(tr("op_" + o), o)
            j = ocb.findData(cur)
            ocb.setCurrentIndex(j if j >= 0 else 0)
            ocb.blockSignals(False)
            val.setVisible(ocb.currentData() not in ("is_unknown", "is_known", "is_true", "is_false"))
        fill_ops()
        j = ocb.findData(c.get("op"))
        if j >= 0:
            ocb.setCurrentIndex(j)
        val.setText(str(c.get("value", "")))
        val.setVisible(ocb.currentData() not in ("is_unknown", "is_known", "is_true", "is_false"))
        h.addWidget(fcb, 2); h.addWidget(ocb, 2); h.addWidget(val, 2); h.addWidget(rm)
        self.cond_box.addWidget(w)
        row = {"w": w, "f": fcb, "o": ocb, "v": val}
        self.cond_rows.append(row)
        fcb.currentIndexChanged.connect(lambda *_: (fill_ops(), self._commit()))
        ocb.currentIndexChanged.connect(lambda *_: (val.setVisible(ocb.currentData() not in ("is_unknown", "is_known", "is_true", "is_false")), self._commit()))
        val.textEdited.connect(lambda *_: self._commit())
        rm.clicked.connect(lambda: self._remove_cond(row))

    def _remove_cond(self, row: dict):
        if len(self.cond_rows) <= 1:
            return  # eine Regel ohne Bedingung waere gefaehrlich (wuerde alles treffen)
        self.cond_rows.remove(row)
        row["w"].setParent(None)
        row["w"].deleteLater()
        self._commit()

    def _commit(self):
        if self._loading or not (0 <= self._cur < len(self.rules)):
            return
        conds = []
        for row in self.cond_rows:
            c = {"field": row["f"].currentData(), "op": row["o"].currentData()}
            if row["v"].isVisible() or row["v"].text():
                if c["op"] not in ("is_unknown", "is_known", "is_true", "is_false"):
                    c["value"] = row["v"].text().strip()
            conds.append(c)
        r = self.rules[self._cur]
        r.update({"name": self.name.text(), "enabled": self.enabled.isChecked(), "match": self.match.currentData(),
                  "action": self.action.currentData(), "conditions": conds, "categories": [self.cat]})
        it = self.lst.item(self._cur)
        if it:
            it.setText(("✓ " if r["enabled"] else "✗ ") + (r["name"] or tr("rule_unnamed")))
        self._validate()
        self.changed.emit()

    def _validate(self):
        if not (0 <= self._cur < len(self.rules)):
            return
        try:
            R.validate_rule(self.rules[self._cur])
            self.msg.setText("")
        except R.RuleError as e:
            self.msg.setText("⚠ " + tr(e.key, **e.args_))


# ------------------------------------------------------------------ Kategorie-Einstellungen
SAMPLE = {
    "images": ("IMG_1234.jpg", {"year": 2021, "month": 7, "date": "2021-07-04", "camera": "Canon EOS 80D", "ort": "54.5N_9.6E", "image_type": "photo"}),
    "music": ("track01.mp3", {"year": 1965, "song_year": 1965, "artist": "The Beatles", "album": "Help!", "title": "Yesterday", "track": 13}),
    "video": ("Urlaub.mp4", {"year": 2022, "month": 8, "date": "2022-08-14", "resolution_class": "Full HD", "video_type": "own"}),
    "forms": ("Antrag.pdf", {"year": 2023, "month": 3, "form_type": "fillable"}),
    "installers": ("Firefox Setup 120.0.exe", {"year": 2024, "month": 1, "program": "Firefox", "vendor": "Mozilla", "version": "120.0", "platform": "Windows"}),
    "files": ("Backup.zip", {"year": 2020, "month": 5}),
}


def sample_rec(cat: str) -> FileRec:
    name, meta = SAMPLE[cat]
    r = FileRec(path=os.path.join("Quelle", name), root="Quelle", category=cat, size=1, mtime=0, ext=os.path.splitext(name)[1].lower())
    r.meta = dict(meta)
    return r


class CategoryPanel(QScrollArea):
    changed = Signal()

    def __init__(self, cat: str, cfg: Config, advanced: bool, parent=None):
        super().__init__(parent)
        self.cat, self.cfg, self.advanced = cat, cfg, advanced
        self._loading = False
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        self.enabled = QCheckBox(tr("cat_enable", cat=tr("cat_" + cat)))
        f = self.enabled.font(); f.setBold(True); self.enabled.setFont(f)
        a11y(self.enabled, tr("cat_enable", cat=tr("cat_" + cat)), tr("cat_enable_desc"))
        lay.addWidget(self.enabled)
        lay.addWidget(label(tr("cat_intro_" + cat), "muted"))
        # Ziel
        g = QGroupBox(tr("grp_dest"))
        gl = QVBoxLayout(g)
        self.dest = DirEdit("dest_name")
        gl.addWidget(label(tr("dest_hint"), "muted"))
        gl.addWidget(self.dest)
        lay.addWidget(g)
        # Profil
        g = QGroupBox(tr("grp_profile"))
        gl = QHBoxLayout(g)
        self.profile = QComboBox()
        a11y(self.profile, tr("profile_name"), tr("profile_desc"))
        self.profile.addItem(tr("profile_choose"), None)
        for doc in P.bundled(cat):
            nm = doc["name"].get(language()) or doc["name"].get("de") or doc["name"].get("en") or doc.get("id", "?")
            self.profile.addItem(nm, doc)
        self.b_apply = button(tr("profile_apply"), desc=tr("profile_apply_desc"))
        gl.addWidget(self.profile, 1)
        gl.addWidget(self.b_apply)
        if advanced:
            self.b_imp = button(tr("profile_import"))
            self.b_exp = button(tr("profile_export"))
            gl.addWidget(self.b_imp)
            gl.addWidget(self.b_exp)
            self.b_imp.clicked.connect(self._import)
            self.b_exp.clicked.connect(self._export)
        lay.addWidget(g)
        self.profile_desc = label("", "muted")
        lay.addWidget(self.profile_desc)
        self.profile.currentIndexChanged.connect(self._profile_hint)
        self.b_apply.clicked.connect(self._apply_profile)
        # Muell
        g = QGroupBox(tr("grp_junk"))
        gl = QVBoxLayout(g)
        gl.addWidget(label(tr("junk_hint"), "muted"))
        self.j_broken = QCheckBox(tr("junk_broken_opt"))
        a11y(self.j_broken, tr("junk_broken_opt"), tr("junk_broken_desc"))
        gl.addWidget(self.j_broken)
        self.num: dict[str, tuple[QCheckBox, QDoubleSpinBox]] = {}

        def numopt(key: str, lo: float, hi: float, default: float, unit_key: str, dec=0):
            row = QHBoxLayout()
            cb = QCheckBox(tr("junk_" + key))
            sp = QDoubleSpinBox()
            sp.setDecimals(dec); sp.setRange(lo, hi); sp.setValue(default)
            sp.setSuffix(" " + tr(unit_key) if unit_key else "")
            a11y(cb, tr("junk_" + key), tr("junk_" + key + "_desc"))
            a11y(sp, tr("junk_" + key) + " " + tr("value_word"))
            row.addWidget(cb); row.addWidget(sp); row.addStretch(1)
            gl.addLayout(row)
            self.num[key] = (cb, sp)
            cb.toggled.connect(lambda *_: self._changed())
            sp.valueChanged.connect(lambda *_: self._changed())
        if cat == "images":
            numopt("small_image_px", 16, 4000, 200, "unit_px")
            numopt("small_image_kb", 1, 100000, 20, "unit_kb")
            numopt("blurry_below", 1, 1000, 15, "", 1)
            numopt("dark_below", 1, 254, 25, "", 0)
        if cat == "music":
            numopt("short_audio_s", 1, 3600, 30, "unit_s")
        if cat == "video":
            numopt("short_video_s", 1, 3600, 3, "unit_s")
        lay.addWidget(g)
        # Duplikate
        g = QGroupBox(tr("grp_dups"))
        gl = QVBoxLayout(g)
        gl.addWidget(label(tr("dups_hint"), "muted"))
        self.dup_exact = QCheckBox(tr("dup_exact"))
        a11y(self.dup_exact, tr("dup_exact"), tr("dup_exact_desc"))
        gl.addWidget(self.dup_exact)
        self.dup_similar = QComboBox()
        for k in ("off", "strict", "normal", "loose"):
            self.dup_similar.addItem(tr("sim_" + k), k)
        a11y(self.dup_similar, tr("dup_similar"), tr("dup_similar_desc"))
        if cat in ("images", "music"):
            row = QHBoxLayout()
            row.addWidget(QLabel(tr("dup_similar") + ":"))
            row.addWidget(self.dup_similar, 1)
            gl.addLayout(row)
        else:
            self.dup_similar.hide()
        lay.addWidget(g)
        # Endungen (Dateien)
        self.exts = QLineEdit()
        self.files_all = QCheckBox(tr("files_all_opt"))
        a11y(self.files_all, tr("files_all_opt"), tr("files_all_desc"))
        if cat == "files":
            g = QGroupBox(tr("grp_exts"))
            gl = QVBoxLayout(g)
            gl.addWidget(with_info(self.files_all, tr("info_files_all")))
            gl.addWidget(label(tr("exts_hint"), "muted"))
            a11y(self.exts, tr("exts_name"), tr("exts_desc"))
            self.exts.setPlaceholderText(".zip, .rar, .7z")
            gl.addWidget(self.exts)
            lay.addWidget(g)
        # Erweiterte Bereiche
        self.ftpl = QLineEdit()
        self.ntpl = QLineEdit()
        self.preview = label("", "muted")
        self.tpl_err = label("", "danger")
        self.rules_ed = RulesEditor(cat)
        self.mb = QCheckBox(tr("use_mb"))
        if advanced:
            g = QGroupBox(tr("grp_template"))
            gl = QVBoxLayout(g)
            gl.addWidget(label(tr("tpl_hint"), "muted"))
            form = QFormLayout()
            a11y(self.ftpl, tr("tpl_folder"), tr("tpl_folder_desc"))
            a11y(self.ntpl, tr("tpl_name"), tr("tpl_name_desc"))
            form.addRow(tr("tpl_folder") + ":", self.ftpl)
            form.addRow(tr("tpl_name") + ":", self.ntpl)
            gl.addLayout(form)
            chips = QHBoxLayout()
            chips.addWidget(QLabel(tr("tpl_insert") + ":"))
            for ph in T.PLACEHOLDERS[cat]:
                b = button("{" + ph + "}", desc=tr("tpl_chip_desc", name=ph))
                b.clicked.connect(lambda _=False, p=ph: self._insert(p))
                chips.addWidget(b)
            chips.addStretch(1)
            gl.addLayout(chips)
            gl.addWidget(self.preview)
            gl.addWidget(self.tpl_err)
            lay.addWidget(g)
            g = QGroupBox(tr("grp_rules"))
            gl = QVBoxLayout(g)
            gl.addWidget(label(tr("rules_hint"), "muted"))
            gl.addWidget(self.rules_ed)
            lay.addWidget(g)
            if cat == "music":
                g = QGroupBox(tr("grp_online"))
                gl = QVBoxLayout(g)
                a11y(self.mb, tr("use_mb"), tr("use_mb_desc"))
                gl.addWidget(label(tr("use_mb_desc"), "muted"))
                gl.addWidget(self.mb)
                lay.addWidget(g)
            self.ftpl.textChanged.connect(lambda *_: self._tpl_changed())
            self.ntpl.textChanged.connect(lambda *_: self._tpl_changed())
            self.rules_ed.changed.connect(self._changed)
            self.mb.toggled.connect(lambda *_: self._changed())
            self._focus_field = self.ftpl
        lay.addStretch(1)
        for w in (self.enabled, self.j_broken, self.dup_exact):
            w.toggled.connect(lambda *_: self._changed())
        self.dup_similar.currentIndexChanged.connect(lambda *_: self._changed())
        self.dest.changed.connect(self._changed)
        self.exts.textChanged.connect(lambda *_: self._changed())
        self.files_all.toggled.connect(self._files_all_toggled)

    # -- Interaktion
    def _insert(self, ph: str):
        w = self.focusWidget() if self.focusWidget() in (self.ftpl, self.ntpl) else self._focus_field
        w.insert("{" + ph + "}")
        w.setFocus()

    def _profile_hint(self):
        doc = self.profile.currentData()
        self.profile_desc.setText((doc["description"].get(language()) or doc["description"].get("de") or "") if doc else "")

    def _apply_profile(self):
        doc = self.profile.currentData()
        if not doc:
            return
        cc = self.cfg.categories[self.cat]
        try:
            P.apply_profile(cc, doc)
        except P.ProfileError as e:
            QMessageBox.warning(self, tr("app_title"), tr(e.key, **e.args_))
            return
        self.load()
        self.changed.emit()

    def _import(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("profile_import"), "", "SortyBox-Profil (*.json)")
        if not f:
            return
        try:
            doc = P.load_profile_file(f)
            if doc["category"] != self.cat:
                raise P.ProfileError("prof_wrong_category", category=tr("cat_" + doc["category"]))
            P.apply_profile(self.cfg.categories[self.cat], doc)
        except (P.ProfileError, OSError) as e:
            QMessageBox.warning(self, tr("app_title"), tr(getattr(e, "key", "prof_bad_format"), **getattr(e, "args_", {})))
            return
        self.load()
        self.changed.emit()

    def _export(self):
        import json
        self.store()
        f, _ = QFileDialog.getSaveFileName(self, tr("profile_export"), f"sortybox-{self.cat}.json", "SortyBox-Profil (*.json)")
        if not f:
            return
        doc = P.export_profile(self.cat, self.cfg.categories[self.cat], os.path.splitext(os.path.basename(f))[0])
        try:
            with open(f, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=2)
        except OSError as e:
            QMessageBox.warning(self, tr("app_title"), str(e))

    def _tpl_changed(self):
        try:
            T.validate_template(self.cat, self.ftpl.text(), "folder")
            T.validate_template(self.cat, self.ntpl.text(), "name")
            parts, fname = T.render(sample_rec(self.cat), self.ftpl.text(), self.ntpl.text(), language())
            self.preview.setText(tr("tpl_example") + " " + os.path.join(tr("tpl_dest_word"), *parts, fname))
            self.tpl_err.setText("")
        except T.TemplateError as e:
            self.tpl_err.setText("⚠ " + tr(e.key, **e.args_))
            self.preview.setText("")
        self._changed()

    def _files_all_toggled(self, on: bool):
        self.exts.setEnabled(not on)
        self._changed()

    def _changed(self):
        if not self._loading:
            self.store()
            self.changed.emit()

    # -- Daten
    def load(self):
        cc = self.cfg.categories[self.cat]
        self._loading = True
        self.enabled.setChecked(cc.enabled)
        inplace = self.cfg.layout == "in_source"
        self.dest.setText(file_dest(self.cfg, self.cat) if inplace else cc.dest_root)
        self.dest.setEnabled(not inplace)
        j = R.JunkOptions.from_dict(cc.junk)
        self.j_broken.setChecked(j.broken)
        for key, (cb, sp) in self.num.items():
            v = float(getattr(j, key))
            cb.setChecked(v > 0)
            if v > 0:
                sp.setValue(v)
        self.dup_exact.setChecked(cc.dup_exact)
        self.dup_similar.setCurrentIndex(max(0, self.dup_similar.findData(cc.dup_similar)))
        self.exts.setText(", ".join(cc.files_exts))
        self.files_all.setChecked(cc.files_all)
        self.exts.setEnabled(not cc.files_all)
        if self.advanced:
            self.ftpl.setText(cc.folder_template)
            self.ntpl.setText(cc.name_template)
            self.rules_ed.set_rules(cc.rules)
            self.mb.setChecked(cc.use_musicbrainz)
            self._tpl_changed_nostore()
        self._loading = False

    def _tpl_changed_nostore(self):
        self._loading = True
        self._tpl_changed()

    def store(self):
        cc = self.cfg.categories[self.cat]
        cc.enabled = self.enabled.isChecked()
        if self.cfg.layout != "in_source":
            cc.dest_root = self.dest.text()
        j = R.JunkOptions.from_dict(cc.junk)
        j.broken = self.j_broken.isChecked()
        for key, (cb, sp) in self.num.items():
            val = sp.value() if cb.isChecked() else 0
            setattr(j, key, type(getattr(j, key))(val))
        cc.junk = j.to_dict()
        cc.dup_exact = self.dup_exact.isChecked()
        cc.dup_similar = self.dup_similar.currentData() or "off"
        if self.cat == "files":
            cc.files_exts = normalize_ext_list(self.exts.text())
            cc.files_all = self.files_all.isChecked()
        if self.advanced:
            cc.folder_template = self.ftpl.text()
            cc.name_template = self.ntpl.text()
            cc.rules = self.rules_ed.get_rules()
            cc.use_musicbrainz = self.mb.isChecked()

    def showEvent(self, e):
        super().showEvent(e)
        self.load()


# ------------------------------------------------------------------ Bestaetigungsdialog mit Wartezeit
class CountdownDialog(QDialog):
    """Zwei solcher Dialoge stehen vor dem endgueltigen Loeschen. Abbrechen ist immer die Standardauswahl."""

    def __init__(self, title: str, text: str, confirm_text: str, seconds: int = 5, danger: bool = True, details: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(520)
        self._left = seconds
        self._confirm_text = confirm_text
        lay = QVBoxLayout(self)
        t = label(text)
        t.setAccessibleName(title)
        lay.addWidget(t)
        if details:
            from PySide6.QtWidgets import QPlainTextEdit
            d = QPlainTextEdit(details)
            d.setReadOnly(True)
            d.setMinimumHeight(140)
            a11y(d, tr("del_details_name"))
            lay.addWidget(d)
        row = QHBoxLayout()
        self.cancel = button(tr("btn_cancel"), "primary")
        self.ok = button("", "danger" if danger else "")
        row.addStretch(1)
        row.addWidget(self.cancel)
        row.addWidget(self.ok)
        lay.addLayout(row)
        self.cancel.setDefault(True)
        self.cancel.setFocus()
        self.cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self.accept)
        self.ok.setEnabled(seconds <= 0)
        self._tick_label()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        if seconds > 0:
            self._timer.start()

    def _tick_label(self):
        self.ok.setText(f"{self._confirm_text} ({self._left})" if self._left > 0 else self._confirm_text)
        self.ok.setAccessibleName(self.ok.text())

    def _tick(self):
        self._left -= 1
        self._tick_label()
        if self._left <= 0:
            self._timer.stop()
            self.ok.setEnabled(True)

    def skip_wait(self):  # nur fuer Tests
        self._left = 0
        self._tick_label()
        self._timer.stop()
        self.ok.setEnabled(True)
