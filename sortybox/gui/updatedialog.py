"""Update-Dialog: suchen, herunterladen, Summe pruefen, installieren. Alles nur nach Klick des Nutzers."""
from __future__ import annotations

import os
import tempfile
import threading

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QHBoxLayout, QProgressBar, QTextBrowser, QVBoxLayout

from .. import __version__
from ..core import updater as U
from ..i18n import tr
from .settings import save_settings
from .state import AppState
from .widgets import a11y, button, label


class _Bus(QObject):
    checked = Signal(object)          # UpdateInfo | None
    progress = Signal(int, int)
    downloaded = Signal(str)
    failed = Signal(str)


def error_text(e: U.UpdateError) -> str:
    try:
        return tr(e.key, **e.args_)
    except Exception:
        return str(e)


class UpdateDialog(QDialog):
    def __init__(self, state: AppState, parent=None, info: U.UpdateInfo | None = None, fetch=None):
        super().__init__(parent)
        self.state = state
        self._fetch = fetch
        self.info = info
        self._cancel = threading.Event()
        self._bus = _Bus()
        self._bus.checked.connect(self._on_checked)
        self._bus.progress.connect(self._on_progress)
        self._bus.downloaded.connect(self._on_downloaded)
        self._bus.failed.connect(self._on_failed)
        self.setWindowTitle(tr("upd_title"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        self.status = label(tr("upd_checking"))
        self.status.setAccessibleName(tr("upd_title"))
        lay.addWidget(self.status)
        self.notes = QTextBrowser()
        self.notes.setAccessibleName(tr("upd_notes"))
        self.notes.setMaximumHeight(160)
        self.notes.hide()
        lay.addWidget(self.notes)
        self.bar = QProgressBar()
        self.bar.setAccessibleName(tr("upd_title"))
        self.bar.hide()
        lay.addWidget(self.bar)
        self.warn = label("", "muted")
        lay.addWidget(self.warn)
        self.auto = QCheckBox(tr("upd_auto_opt"))
        a11y(self.auto, tr("upd_auto_opt"), tr("upd_auto_desc"))
        self.auto.setChecked(state.settings.update_check == "auto")
        self.auto.toggled.connect(self._auto_changed)
        lay.addWidget(self.auto)
        row = QHBoxLayout()
        self.b_install = button(tr("upd_install_now"), "primary")
        self.b_page = button(tr("upd_open_page"))
        self.b_close = button(tr("upd_close"))
        for b in (self.b_install, self.b_page):
            b.hide()
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.b_close)
        lay.addLayout(row)
        self.b_install.clicked.connect(self._install)
        self.b_page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(U.RELEASES_PAGE)))
        self.b_close.clicked.connect(self.reject)
        if info is not None:
            self._on_checked(info)
        else:
            threading.Thread(target=self._check, daemon=True).start()

    def _auto_changed(self, on: bool):
        self.state.settings.update_check = "auto" if on else "off"
        save_settings(self.state.settings, self.state.cfg)

    def _check(self):
        try:
            self._bus.checked.emit(U.check(__version__, self._fetch))
        except U.UpdateError as e:
            self._bus.failed.emit(error_text(e))

    def _on_checked(self, info):
        self.info = info
        if info is None:
            self.status.setText(tr("upd_uptodate", version=__version__))
            return
        self.status.setText(tr("upd_available_text", version=info.version, current=__version__))
        if info.notes:
            self.notes.setPlainText(info.notes)
            self.notes.show()
        self.b_page.show()
        if info.asset_url and info.sha256 and U.can_install_inplace():
            self.b_install.show()
            self.warn.setText(tr("upd_unsigned"))
        else:
            self.warn.setText(tr("upd_manual"))

    def _install(self):
        if self.state.running:
            self.status.setText(tr("upd_busy"))
            return
        self.b_install.setEnabled(False)
        self.b_close.setText(tr("upd_cancel"))
        self.b_close.clicked.disconnect()
        self.b_close.clicked.connect(self._cancel_download)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.status.setText(tr("upd_downloading", done=0, total=round((self.info.size or 0) / 1e6, 1)))
        dest = os.path.join(tempfile.gettempdir(), "sortybox-update")

        def work():
            try:
                path = U.download(self.info, dest, lambda d, t: self._bus.progress.emit(d, t), self._cancel)
                self._bus.downloaded.emit(path)
            except U.UpdateError as e:
                self._bus.failed.emit(error_text(e))
        threading.Thread(target=work, daemon=True).start()

    def _cancel_download(self):
        self._cancel.set()

    def _on_progress(self, done: int, total: int):
        if total:
            self.bar.setRange(0, total)
            self.bar.setValue(min(done, total))
        self.status.setText(tr("upd_downloading", done=round(done / 1e6, 1), total=round(total / 1e6, 1)))

    def _on_downloaded(self, path: str):
        self.bar.hide()
        self.status.setText(tr("upd_ready"))
        try:
            U.start_installer(path)
        except (U.UpdateError, OSError) as e:
            self._on_failed(error_text(e) if isinstance(e, U.UpdateError) else str(e))
            return
        self.accept()
        QApplication.quit()

    def _on_failed(self, text: str):
        self.bar.hide()
        self.status.setText("⚠ " + text)
        self.b_install.setEnabled(True)
        self.b_close.setText(tr("upd_close"))
        try:
            self.b_close.clicked.disconnect()
        except RuntimeError:
            pass
        self.b_close.clicked.connect(self.reject)

    def done(self, r):
        self._cancel.set()
        super().done(r)
