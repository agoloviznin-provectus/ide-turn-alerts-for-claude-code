#!/bin/bash
# Builds CCNotify.app in a temporary folder, ad-hoc signs it and installs it to ~/Applications/CCNotify.app
# (where turn_alert.py looks). The build folder is removed afterwards, so macOS sees one copy of the app
# and shows one "Claude Code Notify" entry in Notification settings.
#   ./build.sh --install   build and install
#   ./build.sh             build only, to check that it compiles
# Needs swiftc (Xcode Command Line Tools).
set -euo pipefail
cd "$(dirname "$0")"
BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT
APP="$BUILD/CCNotify.app"

mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O -swift-version 5 main.swift -o "$APP/Contents/MacOS/ccnotify"
cp Info.plist "$APP/Contents/Info.plist"
cp /System/Library/Sounds/Glass.aiff "$APP/Contents/Resources/"
codesign --force -s - "$APP"
echo "Built CCNotify.app"

if [ "${1:-}" = "--install" ]; then
  mkdir -p "$HOME/Applications"
  rm -rf "$HOME/Applications/CCNotify.app"
  cp -R "$APP" "$HOME/Applications/CCNotify.app"
  echo "Installed $HOME/Applications/CCNotify.app"
  echo "If a post returns exit 2, allow 'Claude Code Notify' in System Settings > Notifications."
fi
