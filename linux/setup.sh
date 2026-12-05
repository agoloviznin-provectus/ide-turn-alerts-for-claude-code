#!/bin/bash
# Checks what ide-turn-alerts needs on this Linux desktop, then posts a test notification.
# Run by the /ide-turn-alerts:setup command (through ccnotify/setup.sh); safe to run again. Prints one line per check.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
HOOK="$HERE/../hooks/turn_alert.py"

stop() { echo "NOT READY: $1"; exit 1; }

[ "$(uname -s)" = "Linux" ] || stop "this script is for Linux."

if [ -n "${WSL_DISTRO_NAME:-}" ] || grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null; then
  stop "this is WSL. ide-turn-alerts does not support Windows yet."
fi
if [ -n "${SSH_CONNECTION:-}${SSH_TTY:-}" ]; then
  stop "this session runs over SSH, so notifications would show on the remote machine. Use the editor on your own desktop."
fi

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
  stop "python3 3.9 or newer is missing. Install it with your package manager (Ubuntu: sudo apt install python3)."
fi
echo "ok  $(python3 --version 2>&1)"

# Posts over the session bus, the same way the hook does.
if ! result="$(python3 -I "$HOOK" --selftest 2>&1)"; then
  stop "no desktop notification could be posted (${result#failed: }). Run this from the editor on your desktop session, not from a container or a remote shell."
fi
echo "ok  test notification $result"

XDG_OPEN="$(PATH="/usr/bin:/bin:$PATH" command -v xdg-open)"
[ -n "$XDG_OPEN" ] || stop "xdg-open is missing, so a click cannot open the session. Install it (Ubuntu: sudo apt install xdg-utils), then run /ide-turn-alerts:setup again."
echo "ok  xdg-open"

found=""
for scheme in vscode vscode-insiders cursor antigravity-ide; do
  handler="$(xdg-mime query default "x-scheme-handler/$scheme" 2>/dev/null)"
  if [ -n "$handler" ]; then
    echo "ok  $scheme:// links open with $handler"
    found=1
  fi
done
[ -n "$found" ] || echo "note  no editor is registered for vscode:// links; a click on a notification will not open the session"

case "${XDG_SESSION_TYPE:-}" in
  wayland) echo "note  Wayland: the hook cannot tell if the editor is in front, so the notification also shows while you look at it" ;;
  x11) if command -v xdotool >/dev/null 2>&1; then echo "ok  xdotool (no notification while the editor is in front)"
       else echo "note  install xdotool to skip notifications while the editor is in front (Ubuntu: sudo apt install xdotool)"; fi ;;
esac

echo "READY: reload the editor window (Ctrl+Shift+P > Developer: Reload Window) to start the alerts."
