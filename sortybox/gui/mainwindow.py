"""Hauptfenster: Kopfzeile mit Maskottchen und Barrierefreiheits-Symbol, Navigation, Assistent und Profi-Reiter."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                               QStackedWidget, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from .. import __version__, i18n
from ..core.models import CATEGORIES
from ..i18n import tr
from . import pixelart
from .a11ypanel import A11yPanel
from .aliaspage import AliasPage
from .appearance import a11y_icon, apply_appearance, pil_to_pixmap
from .history import HistoryPage
from .inventorypage import InventoryPage
from .mascot import MascotWidget
from .quickpage import QuickPage
from .pages import AboutDialog, FolderDestPanel, GeneralPanel, HelpPage, IntroDialog
from .planview import PlanView
from .runview import RunView
from .settings import UiSettings, load_config, save_settings
from .state import AppState
from .widgets import CategoryPanel, a11y, button, label


class Wizard(QWidget):
    """Assistent fuer Einsteiger: 1 Auswahl -> 2 Einstellungen -> 3 Vorschau -> 4 Ausfuehren."""

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        lay = QVBoxLayout(self)
        self.steps_lbl = label("", "h2", wrap=False)
        self.steps_lbl.setAccessibleName(tr("wizard_step_name"))
        lay.addWidget(self.steps_lbl)
        self.stack = QStackedWidget()
        self.general = GeneralPanel(state)
        self.tabs = QTabWidget()
        self.panels: dict[str, CategoryPanel] = {}
        self.no_cat = label(tr("wizard_no_category"), "danger")
        step2 = QWidget()
        s2 = QVBoxLayout(step2)
        s2.addWidget(self.no_cat)
        s2.addWidget(self.tabs, 1)
        self.plan_view = PlanView(state)
        self.run_view = RunView(state)
        for w in (self.general, step2, self.plan_view, self.run_view):
            self.stack.addWidget(w)
        lay.addWidget(self.stack, 1)
        self.msg = label("", "danger")
        lay.addWidget(self.msg)
        row = QHBoxLayout()
        self.b_back = button(tr("btn_back"))
        self.b_next = button(tr("btn_next"), "primary")
        row.addWidget(self.b_back)
        row.addStretch(1)
        row.addWidget(self.b_next)
        lay.addLayout(row)
        self.b_back.clicked.connect(lambda: self.go(self.stack.currentIndex() - 1))
        self.b_next.clicked.connect(self._next)
        self.plan_view.proceed.connect(lambda: self.go(3))
        self.run_view.newRun.connect(self._new_run)
        self.go(0)

    def _titles(self) -> list[str]:
        return [tr("step_1"), tr("step_2"), tr("step_3"), tr("step_4")]

    def go(self, i: int):
        i = max(0, min(3, i))
        self.msg.setText("")
        if i == 1:
            self._build_tabs()
        self.stack.setCurrentIndex(i)
        t = self._titles()
        self.steps_lbl.setText("  ›  ".join(f"[{n + 1}] {x}" if n == i else f"{n + 1}. {x}" for n, x in enumerate(t)))
        self.steps_lbl.setAccessibleDescription(tr("wizard_step_now", n=i + 1, title=t[i]))
        self.b_back.setEnabled(i > 0 and not self.state.running)
        self.b_next.setVisible(i < 3)
        self.b_next.setText(tr("btn_make_plan_next") if i == 1 else tr("btn_next"))
        if i == 2:
            self.b_next.setVisible(False)
        if i == 3:
            self.run_view.refresh()

    def _build_tabs(self):
        cfg = self.state.cfg
        cur = self.tabs.currentIndex()
        self.tabs.clear()
        self.panels = {}
        for c in cfg.active_categories():
            if True:
                p = CategoryPanel(c, cfg, advanced=False)
                p.changed.connect(self.state.configChanged.emit)
                self.panels[c] = p
                self.tabs.addTab(p, tr("cat_" + c))
        if cfg.sort_folders and cfg.folder.kinds and cfg.layout == "custom":
            self.fdest = FolderDestPanel(self.state)
            self.tabs.addTab(self.fdest, tr("grp_folders"))
        self.no_cat.setVisible(not self.tabs.count())
        self.tabs.setVisible(bool(self.tabs.count()))
        if 0 <= cur < self.tabs.count():
            self.tabs.setCurrentIndex(cur)

    def _next(self):
        i = self.stack.currentIndex()
        cfg = self.state.cfg
        if i == 0:
            if not (cfg.active_categories() or cfg.active_folder_kinds()):
                self.msg.setText("⚠ " + tr("cfg_no_category"))
                return
            if not cfg.sources:
                self.msg.setText("⚠ " + tr("cfg_no_sources"))
                return
            self.go(1)
        elif i == 1:
            if not (cfg.active_categories() or cfg.active_folder_kinds()):
                self.msg.setText("⚠ " + tr("cfg_no_category"))
                return
            from ..core.config import validate_config
            from ..i18n import tr_msg
            errs = [e for e in validate_config(cfg) if e["key"] != "cfg_root_needs_confirm"]
            if errs:
                self.msg.setText("\n".join("⚠ " + tr_msg(e) for e in errs[:6]))
                return
            self.go(2)
            self.plan_view.start()

    def _new_run(self):
        self.state.plan = None
        self.run_view.reset()
        self.plan_view.set_plan(None)
        self.go(0)


class ProTabs(QWidget):
    """Reiter fuer Profis: Allgemein, je Kategorie alle Optionen, Plan, Ausfuehren."""

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        self.general = GeneralPanel(state)
        self.tabs.addTab(self.general, tr("tab_general"))
        self.panels: dict[str, CategoryPanel] = {}
        for c in CATEGORIES:
            p = CategoryPanel(c, state.cfg, advanced=True)
            p.changed.connect(state.configChanged.emit)
            self.panels[c] = p
            self.tabs.addTab(p, tr("cat_" + c))
        self.folder_dests = FolderDestPanel(state)
        self.tabs.addTab(self.folder_dests, tr("grp_folders"))
        self.plan_view = PlanView(state)
        self.run_view = RunView(state)
        self.tabs.addTab(self.plan_view, tr("tab_plan"))
        self.tabs.addTab(self.run_view, tr("tab_run"))
        self.plan_view.proceed.connect(lambda: self.tabs.setCurrentWidget(self.run_view))
        self.run_view.newRun.connect(self._new_run)

    def _new_run(self):
        self.state.plan = None
        self.run_view.reset()
        self.plan_view.set_plan(None)
        self.tabs.setCurrentIndex(0)


class MainWindow(QMainWindow):
    PAGES = ("nav_quick", "nav_wizard", "nav_pro", "nav_inventory", "nav_history", "nav_aliases", "nav_help")

    def __init__(self, state: AppState):
        super().__init__()
        self.state = state
        self._a11y: A11yPanel | None = None
        self.setWindowTitle(tr("app_title"))
        self.resize(1180, 820)
        self._build()
        state.settingsChanged.connect(self._settings_changed)
        self._lang = i18n.language()
        for n, key in enumerate(("Ctrl+1", "Ctrl+2", "Ctrl+3", "Ctrl+4", "Ctrl+5", "Ctrl+6", "Ctrl+7")):
            QShortcut(QKeySequence(key), self, activated=lambda n=n: self.nav.setCurrentRow(n))
        QShortcut(QKeySequence("F8"), self, activated=self.open_a11y)
        QShortcut(QKeySequence("F1"), self, activated=lambda: self.nav.setCurrentRow(6))

    # -- Aufbau
    def _build(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QFrame()
        header.setObjectName("header")
        h = QHBoxLayout(header)
        self.mascot = MascotWidget()
        self.mascot.set_reduced(self.state.settings.reduce_motion)
        self.mascot.set_tips(self.state.settings.sorty_tips)
        self.mascot.set_mode("idle")
        self._expr = "idle"
        title = QVBoxLayout()
        t = QLabel("SortyBox")
        t.setObjectName("h1")
        t.setAccessibleName(tr("app_title"))
        sub = QLabel(tr("app_subtitle"))
        sub.setObjectName("muted")
        title.addWidget(t)
        title.addWidget(sub)
        h.addWidget(self.mascot)
        h.addLayout(title)
        h.addStretch(1)
        h.addWidget(self.mascot.bubble)
        self.b_a11y = QToolButton()
        self.b_a11y.setObjectName("a11y")
        self.b_a11y.setText(" " + tr("a11y_button"))
        self.b_a11y.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.b_a11y.setIconSize(self.b_a11y.iconSize() * 1.4)
        self.b_a11y.setAccessibleName(tr("a11y_button"))
        self.b_a11y.setAccessibleDescription(tr("a11y_button_desc"))
        self.b_a11y.setToolTip(tr("a11y_button_desc") + " (F8)")
        self.b_a11y.setShortcut(QKeySequence("Alt+B"))
        self.b_a11y.clicked.connect(self.open_a11y)
        self.b_about = QToolButton()
        self.b_about.setObjectName("about")
        self.b_about.setText(tr("about_button"))
        self.b_about.setAccessibleName(tr("about_title"))
        self.b_about.setAccessibleDescription(tr("about_button_desc"))
        self.b_about.setToolTip(tr("about_button_desc"))
        self.b_about.clicked.connect(lambda: AboutDialog(self, self.state).exec())
        self.b_update = QToolButton()
        self.b_update.setObjectName("about")
        self.b_update.setAccessibleName(tr("upd_title"))
        self.b_update.setAccessibleDescription(tr("upd_button"))
        self.b_update.hide()
        self.b_update.clicked.connect(self._open_update)
        h.addWidget(self.b_update)
        h.addWidget(self.b_about)
        h.addWidget(self.b_a11y)
        root.addWidget(header)
        body = QHBoxLayout()
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setTextElideMode(Qt.ElideNone)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        a11y(self.nav, tr("nav_name"), tr("nav_desc"))
        for k in self.PAGES:
            self.nav.addItem(QListWidgetItem(tr(k)))
        self.stack = QStackedWidget()
        self.quick = QuickPage(self.state)
        self.wizard = Wizard(self.state)
        self.pro = ProTabs(self.state)
        self.inventory = InventoryPage(self.state)
        self.history = HistoryPage(self.state)
        self.alias = AliasPage()
        self.help = HelpPage()
        for w in (self.quick, self.wizard, self.pro, self.inventory, self.history, self.alias, self.help):
            self.stack.addWidget(w)
        body.addWidget(self.nav)
        body.addWidget(self.stack, 1)
        wrap = QWidget()
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(10, 10, 10, 10)
        wl.addLayout(body)
        root.addWidget(wrap, 1)
        self.setCentralWidget(central)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        self._fit_nav()
        self.statusBar().showMessage(tr("status_ready", v=__version__))
        for pv in (self.quick.plan_view, self.wizard.plan_view, self.pro.plan_view):
            pv.runner.progress.connect(lambda *_: self._mascot_busy(True))
            pv.runner.finished.connect(lambda *_: self.set_mascot("happy") or self._mascot_busy(False))
            pv.runner.failed.connect(lambda *_: self.set_mascot("sad") or self._mascot_busy(False))
        for rv in (self.quick.run_view, self.wizard.run_view, self.pro.run_view):
            rv.started.connect(lambda: (setattr(self.state, "running", True), self._mascot_busy(True)))
            rv.runner.finished.connect(lambda out: self._run_done(out))
            rv.runner.failed.connect(lambda *_: (setattr(self.state, "running", False), self.set_mascot("sad"), self._mascot_busy(False)))
            rv.runner.cancelled.connect(lambda: (setattr(self.state, "running", False), self.set_mascot("sleep"), self._mascot_busy(False)))
        self.state.configChanged.connect(self._autosave)
        self.refresh_icon()

    # -- Updates (nur mit Zustimmung des Nutzers)
    def startup_update_check(self, fetch=None):
        """Beim Start: einmal fragen, bei 'auto' still nachsehen und nur einen Knopf zeigen, wenn es etwas Neues gibt."""
        import threading
        from PySide6.QtCore import QObject, Signal
        st = self.state.settings
        if st.update_check == "unset":
            box = QMessageBox(QMessageBox.Question, tr("upd_ask_title"), tr("upd_ask_text"), parent=self)
            yes = box.addButton(tr("upd_ask_yes"), QMessageBox.AcceptRole)
            box.addButton(tr("upd_ask_no"), QMessageBox.RejectRole)
            box.exec()
            st.update_check = "auto" if box.clickedButton() is yes else "off"
            self.state.save()
        if st.update_check != "auto":
            return

        class Bus(QObject):
            found = Signal(object)
        self._upd_bus = Bus()
        self._upd_bus.found.connect(self._update_found)

        def work():
            from ..core import updater as U
            try:
                info = U.check(__version__, fetch)
            except U.UpdateError:
                return
            if info is not None:
                self._upd_bus.found.emit(info)
        threading.Thread(target=work, daemon=True).start()

    def _update_found(self, info):
        self._update_info = info
        self.b_update.setText("⬆ " + tr("upd_available", version=info.version))
        self.b_update.show()

    def _open_update(self):
        from .updatedialog import UpdateDialog
        UpdateDialog(self.state, self, info=getattr(self, "_update_info", None)).exec()

    def _run_done(self, out):
        self.state.running = False
        self._mascot_busy(False)
        rep = out[1]
        self.set_mascot("happy" if rep["all_ok"] else "sad")
        self.statusBar().showMessage(tr("status_run_done"))
        self.history.reload()

    # -- Maskottchen
    def set_mascot(self, expr: str):
        self._expr = expr
        self.mascot.set_mode({"idle": "idle", "scan": "work", "happy": "happy", "sad": "sad", "sleep": "sleep"}.get(expr, "idle"))

    def _mascot_busy(self, busy: bool):
        """Waehrend gearbeitet wird, arbeitet auch Sorty. Das Ende setzt set_mascot (happy/sad/sleep)."""
        if busy and self.mascot.mode != "work":
            self.set_mascot("scan")


    # -- Einstellungen
    def refresh_icon(self):
        app = QApplication.instance()
        pal = app.property("sortybox_palette") or "light"
        from .themes import PALETTES
        self.b_a11y.setIcon(a11y_icon(PALETTES[pal].text))

    def _fit_nav(self):
        fm = self.nav.fontMetrics()
        w = max(fm.horizontalAdvance(self.nav.item(i).text()) for i in range(self.nav.count()))
        self.nav.setFixedWidth(min(w + 70, 420))
        for i in range(self.nav.count()):          # feste Zeilenhoehe: sonst ueberlappen Eintraege, wenn das Stylesheet nach dem Anlegen greift
            self.nav.item(i).setSizeHint(QSize(0, fm.height() + 24))

    def open_a11y(self):
        if self._a11y is None:
            self._a11y = A11yPanel(self.state, self)
        self._a11y.load()
        self._a11y.show()
        self._a11y.raise_()
        self._a11y.activateWindow()

    def _settings_changed(self):
        s = self.state.settings
        new_lang = s.effective_lang()
        apply_appearance(QApplication.instance(), s)
        self.mascot.set_reduced(s.reduce_motion)
        self.mascot.set_tips(s.sorty_tips)
        self.state.save()
        if new_lang != self._lang:
            self._lang = new_lang
            i18n.set_language(new_lang)
            self._rebuild()
        self.refresh_icon()
        QTimer.singleShot(0, self._fit_nav)

    def _rebuild(self):
        """Sprache gewechselt: alle Texte neu aufbauen (Einstellungen und Plan bleiben erhalten)."""
        idx = self.nav.currentRow()
        a = self._a11y
        self._a11y = None
        self.setWindowTitle(tr("app_title"))
        self._build()
        self.nav.setCurrentRow(max(0, idx))
        if a is not None:
            a.close()
            self.open_a11y()

    def _autosave(self):
        # Waehrend der Schnellsortierung steckt deren Einstellung in state.cfg: nie als Nutzer-Einstellung speichern
        self.state.save()

    def closeEvent(self, e):
        running = any(v.runner.running() for v in (self.quick.run_view, self.wizard.run_view, self.pro.run_view)) or self.inventory.runner.running()
        if running:
            r = QMessageBox.question(self, tr("app_title"), tr("close_while_running"), QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if r != QMessageBox.Yes:
                e.ignore()
                return
            for v in (self.quick.run_view, self.wizard.run_view, self.pro.run_view):
                v.runner.request_cancel()
            self.inventory.runner.request_cancel()
        self.state.save()
        e.accept()
