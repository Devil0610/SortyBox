# PyInstaller-Spezifikation. Aufruf:  pyinstaller packaging/sortybox.spec --noconfirm
import sys
from pathlib import Path
root = Path(SPECPATH).parent
datas = [(str(root / "sortybox" / "locales"), "sortybox/locales"),
         (str(root / "sortybox" / "profiles"), "sortybox/profiles"),
         (str(root / "sortybox" / "data"), "sortybox/data")]
icon = str(root / "assets" / ("sortybox.ico" if sys.platform.startswith("win") else "sortybox.icns" if sys.platform == "darwin" else "sortybox.png"))
a = Analysis([str(root / "packaging" / "run_sortybox.py")], pathex=[str(root)], datas=datas,
             hiddenimports=["PIL.Image", "mutagen", "pefile", "pypdf", "openpyxl", "openpyxl.cell._writer"],
             excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="SortyBox", icon=icon, console=False, upx=False)
if sys.platform == "darwin":
    app = BUNDLE(exe, name="SortyBox.app", icon=icon, bundle_identifier="org.sortybox.app",
                 info_plist={"CFBundleShortVersionString": "1.3.0", "NSHighResolutionCapable": True})
