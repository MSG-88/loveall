#!/usr/bin/env bash
# Builds portable LoveAll-1.0.0-x86_64.AppImage on Linux (CI or local)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="1.0.0"
APPDIR="$ROOT/dist/LoveAll.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/icons/hicolor/scalable/apps"

cp "$ROOT/dist/LoveAll" "$APPDIR/usr/bin/loveall"
chmod +x "$APPDIR/usr/bin/loveall"
cp "$ROOT/packaging/assets/loveall.svg" "$APPDIR/loveall.svg"
cp "$ROOT/packaging/assets/loveall.svg" "$APPDIR/.DirIcon"
cp "$ROOT/packaging/assets/loveall.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/loveall.svg"

cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/loveall" "$@"
EOF
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/loveall.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=LoveAll
Exec=loveall
Icon=loveall
Categories=Network;AudioVideo;
Terminal=false
EOF

APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 appimagetool --no-appstream "$APPDIR" "$ROOT/dist/LoveAll-${VERSION}-x86_64.AppImage"
