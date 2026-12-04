# Linux support: spec

Status: draft, 4 Dec 2026. Not started. Build it on a Linux desktop with Claude Code, so each step can be checked live.

## Goal

Give Linux users of the Claude Code extension panel (VS Code, Cursor, Antigravity) the same alerts as on macOS: a desktop notification when Claude finishes a long turn or needs an answer, and a click that opens that session.

## What works today

The hook already has a Linux branch, covered by unit tests only, never checked live:

- `notify-send` posts the banner (`hooks/turn_alert.py`, `banner_jobs`). It finds the session bus at `/run/user/<uid>/bus` when `DBUS_SESSION_BUS_ADDRESS` is not set.
- "Are you looking?": on X11, `xdotool getactivewindow getwindowname` and a word of the title ("Visual Studio Code"). On Wayland, or without `xdotool`, the answer is "unknown" and the banner is shown.
- The window id for the click link comes from `lsof` on the extension host, the same as on macOS.

Missing: a click does nothing, a new banner does not replace the old one, the next prompt does not remove it, the editor is always taken as VS Code, and there is no setup command for Linux.

## Acceptance criteria

Checked live on Ubuntu 24.04 with GNOME, in a Wayland session and in an X11 session, with the VS Code panel. Cursor and Antigravity when they are installed on that machine.

1. A turn of 30 s or more, with the editor not in front 3 s later: one notification, `Claude finished (<duration>)` and the folder name.
2. The editor that runs the session is in front: no notification (X11). On Wayland, where this cannot be told, the notification is shown, and the README says so.
3. A click on the notification opens the editor with that session.
4. A new notification for the same session replaces the old one. The next prompt in that session removes it.
5. A permission prompt or a question gives `Claude needs you`.
6. `IDE_TURN_ALERTS_BODY=on` adds the reply text; it is off by default.
7. The hook returns in under 300 ms. No process stays after the notification is closed or after the time limit (below).
8. `/ide-turn-alerts:setup` on Linux checks the machine, posts a test notification and prints `READY` or `NOT READY` with the next step.
9. macOS behaviour and all existing tests stay unchanged.

## Out of scope for the first version

- KDE, Xfce and other desktops: they should work through the same D-Bus interface, but are checked only if a tester has one.
- WSL (it is Windows; see `docs/windows-spec.md`), Remote SSH and dev containers: the notification would show on the wrong machine.
- Claude Code in a terminal: banner without a click, as on macOS.

## Design

Stay with Python 3.9+ standard library only, plus `notify-send`, `gdbus` and `xdg-open`, which most desktop distributions have.

| Part | Linux today | Linux target |
| --- | --- | --- |
| Banner | `notify-send --app-name=ide-turn-alerts -- <title> <body>` | The same, plus `--print-id` to get the notification id and `--replace-id <id>` to replace the last one **(unverified: needs libnotify 0.8 or newer; Ubuntu 24.04 has it)** |
| Click | none | `notify-send --action=default=Open --wait` in the detached child; when it prints `default`, run `xdg-open <session link>`. **(unverified: GNOME sends the default action on a click on the body)** |
| Time limit | none | The child waits at most 10 minutes (`IDE_TURN_ALERTS_WAIT_S`), then exits; the notification stays without a click action. This keeps the rule "nothing keeps running in the background" |
| Remove | not possible | `gdbus call --session --dest org.freedesktop.Notifications --object-path /org/freedesktop/Notifications --method org.freedesktop.Notifications.CloseNotification <id>`, with the id saved in `<sid>.shown` |
| Editor | always VS Code | Name of the executable of the extension host's parent process (`/proc/<pid>/exe`: `code`, `cursor`, `antigravity`), mapped to the URL scheme as `EDITORS` does today **(unverified: names of the Cursor and Antigravity executables on Linux)** |
| "Are you looking?" | X11 title via `xdotool` | Keep it, with a title word per editor (`Cursor`, `Antigravity`). Wayland: "unknown", show the banner |
| Window id | `lsof` on the extension host | Read `/proc/<pid>/fd` links instead (no `lsof` needed); the log path is `~/.config/<Editor>/logs/<start>/window<N>/exthost` |
| Click target | none | `<scheme>://anthropic.claude-code/open?session=<id>&windowId=<n>`, opened by `xdg-open` through the editor's `x-scheme-handler` **(unverified: the .deb and the Snap of VS Code both register `vscode://`)** |
| State | `~/.cache/ide-turn-alerts`, private fallback in the temp folder | Unchanged |
| Setup | none | `linux/setup.sh`: checks `notify-send` (and its version), `gdbus`, `xdg-open`, the session bus, `xdotool` on X11 (optional), then posts a test notification. `commands/setup.md` runs the script for the OS |

The URL is opened only for the schemes in `EDITORS`, the same rule as CCNotify on macOS.

## Files

- `hooks/turn_alert.py`: Linux branches in `banner_jobs`, `clear_job`, `editor`, `present`, `vscode_window_id`, and the wait for the click in `deliver`.
- `linux/setup.sh` (new) and `commands/setup.md`: pick the setup script by OS.
- `tests/test_turn_alert.py`: Linux cases with `IDE_TURN_ALERTS_PLATFORM=linux` and fake `notify-send`, `gdbus`, `xdg-open`, `xdotool` on the test PATH and in `IDE_TURN_ALERTS_SYSTEM_DIRS`.
- `README.md`: Linux rows in the status table, requirements, "What it touches" for Linux, Wayland note, privacy note ("Show notification content on the lock screen" in GNOME).

## Verification

1. Unit tests pass on macOS and on Linux (`python3 -m unittest discover -s tests`).
2. `claude plugin validate .` passes.
3. Live checks for each acceptance criterion on Ubuntu 24.04 (Wayland and X11), written into the README status table.

## Risks

- Notification servers differ (GNOME Shell, KDE Plasma, dunst, mako): actions, replace and close may behave differently. The first version claims only GNOME.
- On Wayland the hook cannot tell if you are looking, so you may get a banner while the editor is in front.
- A waiting child process for each banner, up to the time limit. Many sessions at once mean many small processes.
- VS Code as a Snap or Flatpak may not give the extension host's real executable name or may sandbox `xdg-open`.

## Open questions

- Who tests on Linux, and on which distribution and desktop?
- Is a click on the banner body enough, or is an "Open" button needed on servers that do not support the default action?
- Is Wayland "are you looking" worth a desktop-specific way later (for example a GNOME Shell D-Bus call), or is "always show" acceptable?
