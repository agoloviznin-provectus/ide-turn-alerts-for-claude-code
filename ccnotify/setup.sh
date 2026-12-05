#!/bin/bash
# Checks what ide-turn-alerts needs on this Mac, builds and installs CCNotify, then posts a test banner.
# On Linux it runs linux/setup.sh instead.
# Run by the /ide-turn-alerts:setup command; safe to run again. Prints one line per check.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CC="$HOME/Applications/CCNotify.app/Contents/MacOS/ccnotify"

stop() { echo "NOT READY: $1"; exit 1; }

case "$(uname -s)" in
  Darwin) ;;
  Linux) exec bash "$HERE/../linux/setup.sh" ;;
  *) stop "ide-turn-alerts supports macOS and Linux only." ;;
esac

ver="$(sw_vers -productVersion)"
if [ "${ver%%.*}" -lt 14 ]; then
  stop "macOS $ver. CCNotify needs macOS 14 or newer. On this Mac, use terminal-notifier instead: brew install terminal-notifier"
fi
echo "ok  macOS $ver"

if ! xcode-select -p >/dev/null 2>&1 || ! xcrun --find swiftc >/dev/null 2>&1; then
  stop "Xcode Command Line Tools are missing. Run: xcode-select --install, wait for it to finish, then run /ide-turn-alerts:setup again."
fi
echo "ok  Xcode Command Line Tools"

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
  stop "python3 3.9 or newer is missing. It comes with the Xcode Command Line Tools: run xcode-select --install."
fi
echo "ok  $(python3 --version 2>&1)"

if ! bash "$HERE/build.sh" --install >/dev/null 2>&1; then
  stop "CCNotify did not build. Run this to see the error: bash \"$HERE/build.sh\" --install"
fi
echo "ok  CCNotify installed in ~/Applications"

# The first post asks macOS for the notification permission; this call waits until it is answered.
"$CC" post --id setup --title "ide-turn-alerts is ready" \
  --body "Click to open the notification settings" \
  --url "x-apple.systempreferences:com.apple.Notifications-Settings.extension" --sound off
case $? in
  0) echo "ok  test banner posted. If you do not see it, allow \"Claude Code Notify\" in System Settings > Notifications." ;;
  2) open "x-apple.systempreferences:com.apple.Notifications-Settings.extension" 2>/dev/null
     stop "notifications are not allowed yet. In System Settings > Notifications (opened now), find \"Claude Code Notify\", turn on Allow notifications, then run /ide-turn-alerts:setup again." ;;
  *) stop "the test banner failed. Run /ide-turn-alerts:setup again; if it fails twice, report it with your macOS version." ;;
esac
echo "READY: reload the editor window (Command Palette > Developer: Reload Window) to start the alerts."
