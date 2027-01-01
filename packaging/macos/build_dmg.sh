#!/usr/bin/env bash
# Builds native LoveAll.app + compressed LoveAll-1.0.0.dmg on macOS
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="1.0.0"
APP_DIR="$ROOT/dist/LoveAll.app"
rm -rf "$APP_DIR" "$ROOT/dist/LoveAll-${VERSION}.dmg"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

cp "$ROOT/dist/LoveAll" "$APP_DIR/Contents/MacOS/LoveAll"
chmod +x "$APP_DIR/Contents/MacOS/LoveAll"
cp "$ROOT/packaging/assets/loveall.svg" "$APP_DIR/Contents/Resources/loveall.svg"

cat > "$APP_DIR/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>LoveAll</string>
  <key>CFBundleDisplayName</key><string>LoveAll</string>
  <key>CFBundleIdentifier</key><string>app.loveall.desktop</string>
  <key>CFBundleVersion</key><string>${VERSION}</string>
  <key>CFBundleShortVersionString</key><string>${VERSION}</string>
  <key>CFBundleExecutable</key><string>LoveAll</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
</dict>
</plist>
EOF

hdiutil create -volname "LoveAll ${VERSION}" -srcfolder "$APP_DIR" -ov -format UDZO "$ROOT/dist/LoveAll-${VERSION}.dmg"
