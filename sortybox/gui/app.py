"""Programmstart."""
from __future__ import annotations

import os
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import APP_NAME, i18n, paths
from . import pixelart
from .appearance import apply_appearance, pil_to_pixmap
from .mainwindow import MainWindow
from .pages import IntroDialog
from .settings import load_config, load_settings, save_settings
from .state import AppState


def make_app(argv: list[str] | None = None) -> tuple[QApplication, AppState, MainWindow]:
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("SortyBox")
    s = load_settings()
    i18n.set_language(s.effective_lang())
    cfg = load_config(s)
    state = AppState(s, cfg)
    state.running = False
    apply_appearance(app, s)
    app.setWindowIcon(QIcon(pil_to_pixmap(pixelart.app_icon_image(128))))
    win = MainWindow(state)
    win.refresh_icon()
    return app, state, win


def selftest() -> int:
    """Prueft, dass Texte, Profile und Oberflaeche im (gebauten) Programm vorhanden sind. Fuer die automatische Pruefung nach dem Bauen."""
    from ..core import profiles
    app, state, win = make_app()
    ok = i18n.tr("app_title") != "app_title" and len(profiles.bundled()) >= 10 and paths.aliases_file().parent.exists()
    for lang in i18n.available():
        i18n.set_language(lang)
        ok = ok and i18n.tr("del2_title") != "del2_title"
    try:                                        # Excel/LibreOffice-Ausgabe muss im gebauten Programm wirklich schreiben koennen
        import tempfile, zipfile
        from ..core import export as ex
        with tempfile.TemporaryDirectory() as td:
            sh = ex.Sheet("T", ["a", "b"], ["text", "date"], [["Ä=", None]])
            for fmt in ("xlsx", "ods", "csv"):
                for f in ex.export([sh], td, "t", fmt).files:
                    ok = ok and os.path.getsize(f) > 0
                    if fmt != "csv":
                        zipfile.ZipFile(f).close()
    except Exception as e:                       # noqa: BLE001
        print("Export-Selftest:", type(e).__name__, e)
        ok = False
    print("SortyBox selftest:", "OK" if ok else "FEHLER", "languages=", i18n.available(), "profiles=", len(profiles.bundled()))
    return 0 if ok else 1


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    app, state, win = make_app()
    win.show()
    if not state.settings.welcome_done:
        IntroDialog(win).exec()
        state.settings.welcome_done = True
        save_settings(state.settings, state.cfg)
    win.startup_update_check()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
