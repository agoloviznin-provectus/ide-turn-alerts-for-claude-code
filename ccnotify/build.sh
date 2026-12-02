#!/bin/bash
# Builds CCNotify.app next to this script and ad-hoc signs it.
#   ./build.sh            build only (ccnotify/CCNotify.app, ignored by git)
#   ./build.sh --install  build, then copy to ~/Applications/CCNotify.app (where turn_alert.py looks)
# Needs swiftc (Xcode Command Line Tools).
set -euo pipefail
cd "$(dirname "$0")"
APP=CCNotify.app

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O -swift-version 5 main.swift -o "$APP/Contents/MacOS/ccnotify"
cp Info.plist "$APP/Contents/Info.plist"
cp /System/Library/Sounds/Glass.aiff "$APP/Contents/Resources/"
codesign --force -s - "$APP"
echo "Built $PWD/$APP"

if [ "${1:-}" = "--install" ]; then
  mkdir -p "$HOME/Applications"
  rm -rf "$HOME/Applications/$APP"
  cp -R "$APP" "$HOME/Applications/$APP"
  echo "Installed $HOME/Applications/$APP"
  echo "If a post returns exit 2, allow 'Claude Code Notify' in System Settings > Notifications."
fi
