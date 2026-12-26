#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Makes the Base service start at login on the Mac, and starts it now.
# Run from the prototype folder: sh scripts/install-mac-agent.sh
# Undo: launchctl bootout gui/$(id -u)/com.onsaemiro.base
#       rm ~/Library/LaunchAgents/com.onsaemiro.base.plist
set -eu

HERE="$(cd "$(dirname "$0")/.." && pwd)"
PY="$HERE/.venv/bin/python"
PLIST="$HOME/Library/LaunchAgents/com.onsaemiro.base.plist"
LABEL="com.onsaemiro.base"

[ -x "$PY" ] || { echo "No $PY: make the virtual environment first (runbook step 2)."; exit 1; }
[ -f "$HERE/onsaemiro.yaml" ] || { echo "No $HERE/onsaemiro.yaml: write the configuration first (runbook step 3)."; exit 1; }

mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>WorkingDirectory</key><string>$HERE</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>-m</string><string>onsaemiro</string>
    <string>onsaemiro.yaml</string>
    <string>--log</string><string>onsaemiro.log</string>
  </array>
  <key>RunAtLoad</key><true/>
  <!-- Restarts the service if it stops, e.g. when the home address is missing at login. -->
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
</dict>
</plist>
EOF

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Installed $PLIST. Log: $HERE/onsaemiro.log"
echo "Check: curl http://127.0.0.1:8765/api/health"
