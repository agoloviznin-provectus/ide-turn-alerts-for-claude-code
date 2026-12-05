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

# GNOME on Wayland tells no program which app is in front, so a small GNOME Shell extension (linux/gnome-extension)
# answers the hook: the editor's name, or nothing. Installed for this user only; remove it with
# gnome-extensions uninstall ide-turn-alerts@claude-code-plugins
EXT_UUID="ide-turn-alerts@claude-code-plugins"
NO_EXT="so the notification also shows while you look at the editor"
front_works() {
  python3 -I -c 'import os, sys; sys.path.insert(0, sys.argv[1]); import turn_alert as t; sys.exit(t.front_editor(dict(os.environ)) is None)' "$HERE/../hooks"
}
gnome_extension() {
  case ":${XDG_CURRENT_DESKTOP:-}:" in
    *:GNOME:*) ;;
    *) echo "note  Wayland without GNOME: the hook cannot tell if the editor is in front, $NO_EXT"; return ;;
  esac
  if [ "$(gsettings get org.gnome.shell disable-user-extensions 2>/dev/null)" = "true" ]; then
    echo "note  GNOME Shell extensions are turned off on this computer, $NO_EXT"; return
  fi
  local dest="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$EXT_UUID" changed="" f
  for f in metadata.json extension.js; do
    cmp -s "$HERE/gnome-extension/$f" "$dest/$f" || changed=1
  done
  if [ -n "$changed" ]; then
    mkdir -p "$dest" && cp "$HERE/gnome-extension/metadata.json" "$HERE/gnome-extension/extension.js" "$dest/" || {
      echo "note  could not install the GNOME extension to $dest, $NO_EXT"; return; }
  fi
  if ! gnome-extensions enable "$EXT_UUID" >/dev/null 2>&1; then
    # GNOME finds a new extension only at login: add it to the enabled list now, so it starts at the next login.
    python3 -I - "$EXT_UUID" <<'PY' >/dev/null 2>&1
import ast, subprocess, sys
cur = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], capture_output=True, text=True).stdout
cur = cur.strip().replace("@as ", "")
ids = ast.literal_eval(cur) if cur.startswith("[") else []
if sys.argv[1] not in ids:
    subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(ids + [sys.argv[1]])], check=True)
PY
  fi
  if [ -z "$changed" ] && front_works; then
    echo "ok  GNOME extension $EXT_UUID: no notification while the editor is in front"
  else
    echo "note  installed the GNOME extension $EXT_UUID. Log out and back in once to start it; until then the notification also shows while you look at the editor"
  fi
}

found=""
for scheme in vscode vscode-insiders cursor antigravity antigravity-ide; do
  handler="$(xdg-mime query default "x-scheme-handler/$scheme" 2>/dev/null)"
  if [ -n "$handler" ]; then
    echo "ok  $scheme:// links open with $handler"
    found=1
  fi
done
[ -n "$found" ] || echo "note  no editor is registered for vscode:// links; a click on a notification will not open the session"

case "${XDG_SESSION_TYPE:-}" in
  wayland) gnome_extension ;;
  x11) if command -v xdotool >/dev/null 2>&1; then echo "ok  xdotool (no notification while the editor is in front)"
       else echo "note  install xdotool to skip notifications while the editor is in front (Ubuntu: sudo apt install xdotool)"; fi ;;
esac

echo "READY: reload the editor window (Ctrl+Shift+P > Developer: Reload Window) to start the alerts."
