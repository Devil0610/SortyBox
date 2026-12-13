import pytest

from sortybox.gui import themes as T

pytest.importorskip("PySide6")


@pytest.mark.parametrize("name", ["light", "dark", "contrast"])
def test_palette_contrast(name):
    p = T.PALETTES[name]
    need = 7.0 if name == "contrast" else 4.5
    for desc, fg, bg in T.text_pairs(p):
        assert T.contrast(fg, bg) >= need, (name, desc, round(T.contrast(fg, bg), 2))
    for desc, fg, bg in T.non_text_pairs(p):
        assert T.contrast(fg, bg) >= 3.0, (name, desc, round(T.contrast(fg, bg), 2))


def test_interactive_widgets_are_keyboard_reachable_and_named():
    import os
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QSpinBox, QSlider, QLineEdit, QTreeWidget, QListWidget, QTableView, QCheckBox
    from sortybox.gui.app import make_app
    app, state, win = make_app([])
    win.show()
    app.processEvents()
    win.wizard.go(1)
    win.pro.tabs.setCurrentIndex(0)
    problems = []
    for w in win.findChildren(QAbstractButton) + win.findChildren(QComboBox) + win.findChildren(QSlider) + win.findChildren(QTreeWidget) + win.findChildren(QListWidget) + win.findChildren(QTableView):
        if w.focusPolicy() == Qt.NoFocus and not w.objectName().startswith("qt_"):
            problems.append(("nofocus", type(w).__name__, w.objectName()))
        name = w.accessibleName() or (w.text() if isinstance(w, QAbstractButton) else "")
        if not name and not w.objectName().startswith("qt_") and w.parent() is not None:
            problems.append(("noname", type(w).__name__, w.objectName(), w.toolTip()))
    win.close()
    assert not problems, problems[:15]


def test_inventory_page_inputs_are_named_and_reachable():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLineEdit, QCheckBox, QRadioButton
    from sortybox.gui.app import make_app
    app, state, win = make_app([])
    win.show()
    win.nav.setCurrentRow(2)
    app.processEvents()
    bad = []
    for w in win.inventory.findChildren(QLineEdit) + win.inventory.findChildren(QCheckBox) + win.inventory.findChildren(QRadioButton):
        if w.objectName().startswith("qt_"):
            continue
        if w.focusPolicy() == Qt.NoFocus:
            bad.append(("nofocus", type(w).__name__, w.objectName()))
        if not (w.accessibleName() or getattr(w, "text", lambda: "")()):
            bad.append(("noname", type(w).__name__, w.placeholderText() if isinstance(w, QLineEdit) else ""))
    win.close()
    assert not bad, bad
