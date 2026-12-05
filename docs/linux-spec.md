# Linux support: spec

Status: built on branch `feat/linux-support`, 5 Dec 2026. See "Changes from the draft" at the end for what the live checks changed.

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

1. A turn of 10 s or more, with the editor not in front 3 s later: one notification, `Claude finished (<duration>)` and the folder name.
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
| Time limit | none | The child waits at most 10 minutes (`IDE_TURN_ALERTS_WAIT_S`), then exits; the notification stays without a click action. This keeps the rule "nothing keeps running in the background" **(changed: 4 hours, then the poster removes the notification; see below)** |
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

## Changes from the draft (5 Dec 2026, checked live on Ubuntu 26.04, GNOME 50, Wayland only)

- **No `notify-send` for the click.** Ubuntu's AppArmor profile for `notify-send` lets it call only `Notify` and `GetServerInformation`: it reports "Actions are not supported", and `notify-send --wait` never returns and cannot be killed by the user (signals are denied too).
- **No `gdbus` either.** GNOME 50 sends `ActionInvoked`, `ActivationToken` and `NotificationClosed` to the connection that posted the notification. `gdbus call` disconnects at once, and `gdbus monitor` filters by the owner's unique name, so neither sees the click.
- **Instead:** a minimal D-Bus client in `hooks/turn_alert.py` (standard library, `socket`): it posts with `Notify` (action `default`), waits on the same connection for at most `IDE_TURN_ALERTS_WAIT_S` (4 hours; about 17 MB per waiting process), and on a click runs `xdg-open <link>` with `XDG_ACTIVATION_TOKEN` and `DESKTOP_STARTUP_ID` set to the click's token. With the token, VS Code Insiders (native Wayland) comes to the front after a click by hand (checked twice). After a click sent through Mutter's RemoteDesktop (a test tool), GNOME shows "… is ready" instead, so this check needs a person.
- **Remove and replace:** GNOME accepts `CloseNotification` only from the connection that posted the notification; from any other connection it answers `InvalidArgs` (found live: a first version that closed from a new process removed nothing). So every notification has a waiting process, `<sid>.shown` holds `dbus:<its pid>`, and the next prompt, the end of a turn or a new notification for the session sends it `SIGUSR1`, only after `/proc/<pid>/cmdline` shows this hook with `--deliver`. The waiter closes its own notification and exits. After the time limit nobody can remove it any more; it stays in the list.
- **Editor and window:** from `/proc/<pid>/exe` and `/proc/<pid>/fd` of the hook's ancestors (checked live: `/usr/share/code-insiders/code-insiders`, `…/Code - Insiders/logs/<start>/window1/exthost/…`). The deep link `vscode-insiders://anthropic.claude-code/open?session=<id>&windowId=1` focuses the open session tab; a session that is not open gets a new tab.
- **Banner time:** a GNOME banner leaves the screen after a few seconds and stays in the list. `IDE_TURN_ALERTS_STAY` (`all` by default, `needs-you`, `off`) uses the critical level to keep it on screen until a click or the next prompt.
- **Orca** (`CLAUDE_CODE_ENTRYPOINT=orca`) alerts on its own, so the hook stays silent there.
- **Setup:** `ccnotify/setup.sh` runs `linux/setup.sh` on Linux, so `commands/setup.md` keeps one allowed command.
- X11 is not available in GNOME 50; the `xdotool` path is covered by unit tests only. VS Code Insiders 1.150 runs as a native Wayland client there (no X11 windows at all), so XWayland tricks do not help either.
- **"Are you looking" on GNOME Wayland:** GNOME denies `org.gnome.Shell.Introspect` (`GetWindows`, `GetRunningApplications`) and `Shell.Eval` to other programs. A small GNOME Shell extension (`linux/gnome-extension`, GNOME 45+) exports `FrontEditor` on `org.gnome.Shell` and answers only the editor's name (`code`, `code-insiders`, `cursor`, `antigravity`) or `""` for anything else and a locked screen. `linux/setup.sh` installs it for the user; GNOME loads a new extension only at login. Without it the hook shows the notification as before. The editor is matched by app id and window class: new VS Code packages use `com.microsoft.VSCodeInsiders`, older ones `code-insiders`.
- **Turn time:** a turn that waits for your answer to a question counts the waiting time, so `Claude finished` can follow your answer. A background task that wakes Claude starts a new turn (`UserPromptSubmit`).
- **Time limit:** with notifications kept on screen (`IDE_TURN_ALERTS_STAY=all`), a poster that exited after 10 minutes left a banner that nobody could remove and whose click opened nothing. The poster now waits 4 hours and then removes its own notification.
- **A link that opened an empty window (Antigravity IDE 2.x Snap, found live 5 Dec 2026):** the community Snap lists `antigravity-ide://` on its main desktop entry (`Exec=... %F`), so `xdg-open` passed the link as a file name and a new empty window opened on each click. Its `--open-url` command has no desktop entry. The hook now asks `xdg-mime` for the handler, and when that entry has no `--open-url` it runs the editor itself (`<exe> --no-sandbox --open-url <link>`), as VS Code's own handler does. Other editors keep `xdg-open`.
- **Review fixes (0.5.1, 5 Dec 2026):** `/proc/<pid>/exe` of an editor updated while it runs ends in ` (deleted)`; the suffix is removed before the lookup. The editor run for a click is started detached, so an editor that was closed and starts for the click is not killed by the 10 s job timeout. The `SIGUSR1`/`SIGTERM` handler acts once and is turned off once the wait ends, so a signal after a click cannot lose it. The next prompt signals the poster of any installed version of the hook (matched by file name, `--deliver` and the same user), so a plugin update does not leave a notification behind. An alert whose session got a new prompt during the 3 s delay is dropped.
