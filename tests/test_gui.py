import os, time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from conftest import make_config
import factory as F
from sortybox.core import planner, undo
from test_planner import run


def pump(app, cond, timeout=60):
    t = time.time()
    while time.time() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def gui(tmp_path):
    from sortybox.gui.app import make_app
    app, state, win = make_app([])
    win.show()
    yield app, state, win
    win.close()


def build_data(tmp_path):
    src = tmp_path / "src"
    for i in range(4):
        F.make_image(src / f"a{i}.jpg", seed=i + 1, exif={"date": "2021:05:0%d 10:00:00" % (i + 1)} if False else None)
    F.make_image(src / "dup.jpg", seed=1)  # exakt wie a0? andere Pixel - nur Dateiname
    F.write(src / "same1.bin", b"hello" * 500)
    F.write(src / "same2.bin", b"hello" * 500)
    F.write(src / "junk.txt", b"x")
    return src


def test_a11y_and_themes(gui):
    app, state, win = gui
    from sortybox.gui.themes import PALETTES
    for t in ("light", "dark", "contrast", "auto"):
        state.settings.theme = t
        state.settingsChanged.emit()
        app.processEvents()
    state.settings.font_scale = 150
    state.settings.readable_font = True
    state.settingsChanged.emit()
    win.open_a11y()
    app.processEvents()
    assert win._a11y.isVisible()
    assert win.b_a11y.accessibleName()
    assert not win.b_a11y.icon().isNull()
    state.settings.lang = "en"
    state.settingsChanged.emit()
    app.processEvents()
    assert "Accessibility" in win.b_a11y.text()
    state.settings.lang = "de"
    state.settingsChanged.emit()
    app.processEvents()
    assert "Barrierefreiheit" in win.b_a11y.text()


def test_every_widget_has_accessible_name(gui):
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit, QSlider, QSpinBox, QCheckBox
    app, state, win = gui
    bad = []
    for w in win.findChildren(QWidget_types()):
        if isinstance(w, (QAbstractButton, QComboBox, QSlider, QSpinBox)) and not (w.accessibleName() or getattr(w, "text", lambda: "")() or ""):
            if w.objectName() in ("qt_spinbox_lineedit", "qt_tableview_cornerbutton") or w.parent() is None:
                continue
            bad.append((type(w).__name__, w.objectName()))
    assert not bad, bad[:10]


def QWidget_types():
    from PySide6.QtWidgets import QWidget
    return QWidget


def test_wizard_end_to_end(gui, tmp_path, monkeypatch):
    app, state, win = gui
    from sortybox.gui import flows, widgets
    src = build_data(tmp_path)
    before = F.all_hashes(src)
    st = state.cfg
    st.sources = [str(src)]
    for c in st.categories:
        st.categories[c].enabled = c in ("images", "files")
    st.categories["files"].files_exts = ["bin", "txt"]
    st.categories["files"].files_all = False
    st.categories["images"].dest_root = str(tmp_path / "out_img")
    st.categories["files"].dest_root = str(tmp_path / "out_files")
    win.nav.setCurrentRow(1)
    w = win.wizard
    w.general.load()
    w.go(1)
    w._next()  # -> Plan
    assert pump(app, lambda: state.plan is not None, 60)
    plan = state.plan
    assert plan.stats()["total"] >= 7
    # Weiter nur wenn keine Fehler
    assert not [i for i in plan.issues if i.get("level") == "error"]
    pv = w.plan_view
    pv.b_next.click()
    app.processEvents()
    rv = w.run_view
    assert w.stack.currentIndex() == 3
    # Doppelte bestaetigen
    for g in plan.groups:
        g.confirmed = True
    from sortybox.core import plan_ops
    plan_ops.apply_groups(plan)
    rv.refresh()
    rv.b_start.click()
    assert pump(app, lambda: state.last_report is not None, 60)
    assert state.last_report["all_ok"], state.last_report["problems"]
    after = F.all_hashes(src, *[Path(c.dest_root) for c in st.categories.values() if c.dest_root])
    # kein Inhalt geht verloren
    for h, n in before.items():
        assert after.get(h, 0) >= 1
    # Rueckgaengig
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    rv.b_undo.click()
    app.processEvents()
    assert F.all_hashes(src) == before


def test_delete_needs_two_confirmations(gui, tmp_path, monkeypatch):
    app, state, win = gui
    from sortybox.core import executor, journal, planner, plan_ops, trash
    from sortybox.gui import flows, widgets
    src = tmp_path / "src"
    F.write(src / "same1.bin", b"hello" * 500)
    F.write(src / "same2.bin", b"hello" * 500)
    F.write(src / "keep.bin", b"other" * 500)
    cfg = make_config([src], {"files": tmp_path / "out"})
    cfg.categories["files"].files_exts = ["bin"]
    cfg.categories["files"].files_all = False
    plan = planner.build_plan(cfg)
    for g in plan.groups:
        g.confirmed = True
    plan_ops.apply_groups(plan)
    store = journal.RunStore(plan.run_id)
    store.create(plan)
    executor.execute(plan, store)
    sm = trash.summary(store)
    assert sm.files, "ein Duplikat muss im Muelleimer liegen"
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Ok))
    calls = []

    def fake_exec(self):
        calls.append(self.windowTitle())
        time.sleep(0.7)
        return QDialog.DialogCode.Accepted if answers.pop(0) else QDialog.DialogCode.Rejected
    monkeypatch.setattr(widgets.CountdownDialog, "exec", fake_exec)
    # 1) Abbruch bei erster Frage -> nichts geloescht
    answers = [False]
    assert flows.final_delete_flow(store, None, wait=1, auto_skip_wait=True) is None
    assert all(os.path.exists(p) for p, _ in sm.files)
    # 2) Abbruch bei zweiter Frage -> nichts geloescht
    answers = [True, False]
    assert flows.final_delete_flow(store, None, wait=1, auto_skip_wait=True) is None
    assert len(calls) == 3 and all(os.path.exists(p) for p, _ in sm.files)
    # 3) Beide bestaetigt -> geloescht, aber nur Muelleimer-Dateien
    answers = [True, True]
    res = flows.final_delete_flow(store, None, wait=1, auto_skip_wait=True)
    assert res and res["deleted"] == len(sm.files)
    assert not any(os.path.exists(p) for p, _ in sm.files)
    assert (src / "keep.bin").exists() or any((tmp_path / "out").rglob("keep.bin"))


def test_inventory_page_end_to_end(gui, tmp_path):
    from sortybox.core import inventory as inv
    app, state, win = gui
    src = tmp_path / "src"
    for i, n in enumerate(["a.txt", "b.txt", "=evil.txt", "Ärger ß.bin"]):
        F.write(src / n, f"x{i}".encode() * 10, mtime=1_600_000_000 + i * 86400)
    out = tmp_path / "out"
    out.mkdir()
    win.nav.setCurrentRow(3)
    pg = win.inventory
    assert win.stack.currentWidget() is pg
    pg.roots.set_paths([str(src)])
    pg.read_meta.setChecked(False)
    pg.auto_save.setChecked(True)
    pg.out_dir.setText(str(out))
    before = {p.name: p.stat().st_mtime_ns for p in src.iterdir()}
    pg.b_scan.click()
    assert pump(app, lambda: not pg._busy and len(pg.rows) == 4)
    assert before == {p.name: p.stat().st_mtime_ns for p in src.iterdir()}
    assert pg.model.rowCount() == 4 and "4" in pg.count_lbl.text()
    pg.name_c.setText("b.t")
    pg.apply_filter()
    assert pg.model.rowCount() == 1
    pg.name_c.setText("")
    pg.d_from.setText("31.12.2020")
    pg.apply_filter()
    assert pg.filter_err.text() and pg.model.rowCount() == 1       # ungueltig: alter Stand bleibt, Fehler sichtbar
    pg.reset_filter()
    assert pg.model.rowCount() == 4 and not pg.filter_err.text()
    # zweiter Stand mit Aenderungen, dann vergleichen
    (src / "a.txt").unlink()
    F.write(src / "neu.txt", b"neu")
    pg.b_scan.click()
    assert pump(app, lambda: not pg._busy and any(r["name"] == "neu.txt" for r in pg.rows))
    assert pg.snap_box.count() == 1
    pg.b_compare.click()
    assert pump(app, lambda: pg.diff_res is not None)
    assert pg.diff_res.summary["new"] == 1 and pg.diff_res.summary["deleted"] == 1 and pg.ch_model.rowCount() == 2
    for fmt in ("xlsx", "ods", "csv"):
        pg.fmt_btns[fmt].setChecked(True)
        pg.b_export.click()
        assert pump(app, lambda: not pg._busy and pg.last_files and pg.last_files[0].endswith("." + fmt)), pg.out_msg.text()
    pg.b_export_changes.click()
    assert pump(app, lambda: not pg._busy)
    assert len(list(out.iterdir())) >= 4 and not list(src.glob("*.xlsx"))
    # Ausgabe in den erfassten Ordner wird abgelehnt
    pg.out_dir.setText(str(src))
    pg.b_export.click()
    pump(app, lambda: not pg._busy and pg.out_msg.text().startswith("⚠"), 8)
    assert pg.out_msg.text().startswith("⚠"), (pg.out_msg.text(), pg.status.text())
    assert not [p for p in src.iterdir() if p.suffix in (".xlsx", ".ods", ".csv")]
    assert state.settings.inv_roots == [str(src)]


def test_general_panel_folder_and_layout_options(gui):
    app, state, win = gui
    pg = win.wizard.general
    pg.load()
    pg.sort_folders.setChecked(True)
    pg.kind_boxes["games"].setChecked(True)
    pg.kind_boxes["music"].setChecked(False)
    pg.lay_inplace.setChecked(True)
    pg.share.setValue(70); pg.depth.setValue(2); pg.cleanup.setChecked(False)
    cfg = state.cfg
    assert cfg.sort_folders and cfg.layout == "in_source"
    assert "games" in cfg.folder.kinds and "music" not in cfg.folder.kinds
    assert cfg.folder.min_share == 70 and cfg.folder.max_depth == 2 and cfg.folder.cleanup_empty is False
    assert pg.folder_group.isEnabled()
    pg.sort_folders.setChecked(False)
    assert not pg.folder_group.isEnabled()


def test_category_panel_files_all_and_inplace_dest(gui, tmp_path):
    from sortybox.gui.widgets import CategoryPanel
    app, state, win = gui
    cfg = state.cfg
    cfg.sources = [str(tmp_path / "q")]
    cfg.layout = "in_source"
    cfg.categories["files"].dest_root = "KEEP"
    p = CategoryPanel("files", cfg, advanced=True)
    p.load()
    assert not p.dest.isEnabled() and p.dest.text().endswith("Dateien")
    p.files_all.setChecked(False)
    assert cfg.categories["files"].files_all is False and p.exts.isEnabled()
    p.files_all.setChecked(True)
    assert cfg.categories["files"].files_all is True and not p.exts.isEnabled()
    assert cfg.categories["files"].dest_root == "KEEP"       # berechneter Pfad wird nicht gespeichert


def test_about_dialog_and_info_button(gui):
    from sortybox.gui.pages import AboutDialog, CONTACT_MAIL
    from sortybox.gui.widgets import InfoButton
    app, state, win = gui
    d = AboutDialog(win)
    assert CONTACT_MAIL in d.findChildren(__import__("PySide6.QtWidgets", fromlist=["QTextBrowser"]).QTextBrowser)[0].toPlainText()
    ib = InfoButton("Erklärung")
    assert ib.accessibleName() and ib.accessibleDescription() == "Erklärung" and ib.focusPolicy() == Qt.StrongFocus
    win.wizard.general.load()
    infos = win.wizard.general.findChildren(InfoButton)
    assert len(infos) >= 8


def test_quick_page_flow_restores_user_settings(gui, tmp_path):
    app, state, win = gui
    src = tmp_path / "q"
    F.write(src / "a.pdf", b"x"); F.write(src / "b.bin", b"y")
    state.cfg.mode = "copy"; state.cfg.sources = ["KEEP"]
    q = win.quick
    q.source.setText(str(src))
    q.b_go.click()
    assert state.cfg.layout == "in_source" and state.cfg.sources == [str(src)] and state.cfg.mode == "move"
    assert pump(app, lambda: state.plan is not None, 30)
    assert {os.path.basename(i.dst) for i in state.plan.items} == {"a.pdf", "b.bin"}
    assert q.stack.currentIndex() == 1
    q.b_back.click()
    assert state.cfg.sources == ["KEEP"] and state.cfg.mode == "copy" and state.cfg.layout == "custom"


def test_quick_page_needs_source(gui):
    app, state, win = gui
    win.quick.source.setText("")
    win.quick.b_go.click()
    assert win.quick.msg.text() and win.quick.stack.currentIndex() == 0


def test_update_dialog_with_fake_fetch(gui):
    import json
    from sortybox.gui.updatedialog import UpdateDialog
    app, state, win = gui
    data = json.dumps({"tag_name": "v99.0.0", "body": "Neu", "assets": []}).encode()
    d = UpdateDialog(state, win, fetch=lambda u: data)
    assert pump(app, lambda: d.info is not None, 10)
    assert "99.0.0" in d.status.text() and not d.b_page.isHidden() and d.b_install.isHidden()   # kein Paket: nur Download-Seite
    d.auto.setChecked(True)
    assert state.settings.update_check == "auto"
    d.auto.setChecked(False)
    assert state.settings.update_check == "off"
    d2 = UpdateDialog(state, win, fetch=lambda u: json.dumps({"tag_name": "v0.0.1", "assets": []}).encode())
    assert pump(app, lambda: "0.0.1" not in d2.status.text() and "neuesten" in d2.status.text() or "up to date" in d2.status.text(), 10)


def test_startup_check_stays_offline_when_off(gui):
    app, state, win = gui
    state.settings.update_check = "off"
    calls = []
    win.startup_update_check(fetch=lambda u: calls.append(u))
    app.processEvents()
    assert calls == [] and win.b_update.isHidden()


def test_mascot_animates_and_respects_reduced_motion(gui):
    from sortybox.gui.mascot import MascotWidget
    app, state, win = gui
    m = MascotWidget()
    m.show()
    frames = set()
    for i in range(40):
        m._tick()
        frames.add(m.pic.pixmap().toImage().bits().tobytes() if hasattr(m.pic.pixmap().toImage().bits(), "tobytes") else i)
    m.set_mode("work")
    assert m.mode == "work" and not m.bubble.isHidden()
    a = m.pic.pixmap().toImage()
    m._tick()
    b = m.pic.pixmap().toImage()
    assert a != b                                    # beim Arbeiten bewegt er sich
    m.set_reduced(True)
    i0 = m._i
    for _ in range(10):
        m._tick()
    assert m._i == i0                                # Bewegung reduzieren: Standbild
    m.set_tips(False)
    assert m.bubble.isHidden()
    m.set_mode("happy")
    assert m.bubble.isHidden()


def test_happy_returns_to_idle(gui):
    from sortybox.gui.mascot import MascotWidget
    app, state, win = gui
    m = MascotWidget(); m.show(); m.set_mode("happy")
    for _ in range(60):
        m._tick()
    assert m.mode == "idle"


def test_quick_never_persists_as_user_config(gui, tmp_path):
    from sortybox.gui.settings import load_settings
    app, state, win = gui
    state.cfg.sources = ["MEINE"]
    state.save()
    src = tmp_path / "q"; F.write(src / "a.bin", b"x")
    win.quick.source.setText(str(src)); win.quick.b_go.click()
    state.configChanged.emit(); state.settingsChanged.emit()
    win.close()                                           # Fenster zu waehrend der Schnellsortierung
    assert load_settings().config["sources"] == ["MEINE"]


def test_undo_restores_empty_subfolders_of_units(work):
    from test_folders import inplace_cfg, make_tree, rels
    src = work / "in"; make_tree(src)
    store, res = run(planner.build_plan(inplace_cfg(src, sort_folders=True)))
    assert (src / "Spiele" / "Spiel" / "leer").is_dir()
    undo.undo_run(store)
    assert (src / "Spiel" / "leer").is_dir() and not (src / "Spiele" / "Spiel").exists()
