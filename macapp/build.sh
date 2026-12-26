#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build the Onsaemiro Mac app: a native AppKit window around the Base's Mac pages
# (Review, Spaces, Context, Activity, Ask, Report) that also owns oMLX's lifecycle:
# starting it with the Onsaemiro model on launch, warming that model, and stopping
# the oMLX server on quit. The Base service itself stays under launchd so the phone
# can still reach it; the app kickstarts it if it is not answering.
#
# Usage:
#   sh build.sh [--install]      # --install copies Onsaemiro.app to /Applications
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
PROTOTYPE="$ROOT/prototype"
BUILD="$HERE/build"
DIST="$HERE/dist"
APP="$DIST/Onsaemiro.app"
INSTALL=0
if [ "${1:-}" = "--install" ]; then INSTALL=1; fi

if ! command -v swiftc >/dev/null 2>&1; then
    echo "swiftc not found. Install the Xcode Command Line Tools: xcode-select --install" >&2
    exit 1
fi

rm -rf "$BUILD" "$APP"
mkdir -p "$BUILD" "$APP/Contents/MacOS" "$APP/Contents/Resources"

# App icon from the phone app icon.
SRC="$PROTOTYPE/onsaemiro/pages/app/icon-512.png"
ICONSET="$BUILD/AppIcon.iconset"
mkdir -p "$ICONSET"
make_icon() {
    mkdir -p "$ICONSET"
    sips -z "$2" "$2" "$SRC" --out "$ICONSET/$1" >/dev/null
}
make_icon icon_16x16.png 16
make_icon icon_16x16@2x.png 32
make_icon icon_32x32.png 32
make_icon icon_32x32@2x.png 64
make_icon icon_128x128.png 128
make_icon icon_128x128@2x.png 256
make_icon icon_256x256.png 256
make_icon icon_256x256@2x.png 512
make_icon icon_512x512.png 512
make_icon icon_512x512@2x.png 1024
iconutil -c icns "$ICONSET" -o "$BUILD/AppIcon.icns"
cp "$BUILD/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"

# Embedded Tailscale tunnel helper (Go + tailscale.com/tsnet, userspace).
if ! command -v go >/dev/null 2>&1; then
    echo "go not found. Install it with: brew install go" >&2
    exit 1
fi
echo "Building onsaemiro-tunnel…"
(cd "$HERE/tunnel" && go build -o "$BUILD/onsaemiro-tunnel" .)
cp "$BUILD/onsaemiro-tunnel" "$APP/Contents/Resources/onsaemiro-tunnel"

# This checkout's path is compiled into the app (config, certs, repo location).
cat > "$BUILD/GeneratedPaths.swift" <<EOF
enum OnsaemiroPaths {
    static let prototypeDir = "$PROTOTYPE"
}
EOF

cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Onsaemiro</string>
  <key>CFBundleDisplayName</key><string>Onsaemiro</string>
  <key>CFBundleIdentifier</key><string>com.onsaemiro.mac</string>
  <key>CFBundleExecutable</key><string>Onsaemiro</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>Onsaemiro records voice Captures for your private Library.</string>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key><true/>
  </dict>
</dict>
</plist>
EOF

swiftc -O -swift-version 5 \
    -framework AppKit -framework WebKit -framework Security -framework Carbon -framework AVFoundation -framework CoreImage \
    -o "$APP/Contents/MacOS/Onsaemiro" \
    "$HERE/Sources/main.swift" \
    "$HERE/Sources/Services.swift" \
    "$HERE/Sources/AppDelegate.swift" \
    "$HERE/Sources/Tunnel.swift" \
    "$HERE/Sources/QuickSwitcher.swift" \
    "$HERE/Sources/ConnectPhoneWindowController.swift" \
    "$BUILD/GeneratedPaths.swift"

codesign --force --deep --sign - "$APP" >/dev/null
echo "Built: $APP"

if [ "$INSTALL" = 1 ]; then
    rm -rf "/Applications/Onsaemiro.app"
    cp -R "$APP" "/Applications/Onsaemiro.app"
    echo "Installed: /Applications/Onsaemiro.app"
fi
