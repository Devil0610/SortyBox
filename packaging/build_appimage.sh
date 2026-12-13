#!/usr/bin/env bash
# Baut ein Linux-AppImage aus dem PyInstaller-Ergebnis (dist/SortyBox). Aufruf im Projektordner nach pyinstaller.
set -euo pipefail
APPDIR=build/SortyBox.AppDir
rm -rf "$APPDIR"; mkdir -p "$APPDIR/usr/bin"
cp dist/SortyBox "$APPDIR/usr/bin/SortyBox"
cp assets/sortybox.png "$APPDIR/sortybox.png"
cat > "$APPDIR/sortybox.desktop" <<'D'
[Desktop Entry]
Type=Application
Name=SortyBox
Exec=SortyBox
Icon=sortybox
Categories=Utility;FileTools;
D
cat > "$APPDIR/AppRun" <<'R'
#!/bin/sh
exec "$(dirname "$0")/usr/bin/SortyBox" "$@"
R
chmod +x "$APPDIR/AppRun"
[ -f appimagetool ] || { curl -L -o appimagetool https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage; chmod +x appimagetool; }
ARCH=x86_64 ./appimagetool --appimage-extract-and-run "$APPDIR" dist/SortyBox-x86_64.AppImage
