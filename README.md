# ide-turn-alerts for Claude Code

Formerly `turn-alerts`. A Claude Code plugin that shows a desktop notification (macOS or Linux) when Claude finishes a long turn or needs your answer. A click on the banner opens the session that sent it.

It is for the Claude Code extension panel in VS Code, Cursor (now Grok Build) and Antigravity, which has no alert of its own: if you work in another window while Claude runs, you do not see when it stops.

Status: **0.5.1, beta.**

**Updating to 0.5.x:** Linux support is new (0.5.1 fixes a few Linux edge cases found in review). On Linux, run `/ide-turn-alerts:setup` once, then log out and back in if it says so (GNOME extension). macOS: nothing to do. From 0.3 or older on macOS, run `/ide-turn-alerts:setup` once (CCNotify 1.4).

| Where | State |
| --- | --- |
| VS Code, Claude Code extension panel, macOS 27 | Tested live: "Claude finished" banner, click, replace, removal. The "Claude needs you" banner is covered by unit tests only |
| Antigravity, Claude Code extension panel | Tested live (banner, click opens the session in Antigravity) |
| Cursor (the app is now named Grok Build, 3.32.25), Claude Code extension panel | Tested live (banner, click opens the session in Cursor) |
| Claude Code in the editor's terminal or in Terminal.app | Banner; a click opens the project folder, not the session |
| iTerm2, Ghostty, Kitty, the Claude desktop app, Orca | No banner: they alert on their own |
| VS Code Insiders, Claude Code extension panel, Ubuntu 26.04, GNOME 50 (Wayland) | Tested live from the panel: `Claude finished` after a long turn, `Claude needs you` on a question (stays on screen), no notification for a short turn, click (opens the same session tab), `/ide-turn-alerts:setup`. A click by hand brings the window to the front (a click sent by a test tool does not). The next prompt removes the notification, and `Claude needs you` is replaced by `Claude finished` at the end of the turn (checked live from the panel). With the GNOME extension running: no notification while VS Code Insiders is in front, a notification when another app is. Cursor (Grok Build 3.33, `.deb`), Antigravity IDE 2.9 (Snap) and VS Code 1.149 (stable, `.deb`) on the same system, checked live in the same way: no notification while the editor is in front, a banner when another app is, a click opens the editor, the waiting process exits. X11 and other desktops: unit tests only |
| Windows | Not supported yet |

## Planned

The full list, with the reasons for its order: [docs/backlog.md](docs/backlog.md).

- **Windows:** banners and a click that opens the session. Plan: [docs/windows-spec.md](docs/windows-spec.md).
- **Linux:** other desktops (KDE, Xfce), and a check for "are you looking" on Wayland desktops other than GNOME. Spec: [docs/linux-spec.md](docs/linux-spec.md).
- **JetBrains IDEs and WSL:** next after Windows (see the backlog).
- **Other editors or environments:** on request. Please open an issue with the editor, its version and your OS.
- **Progress and ETA for long tasks:** later, as part of this plugin.

## Requirements

macOS:

- macOS 14 or newer.
- Xcode Command Line Tools (`xcode-select --install`). They give `python3` (3.9 or newer, used by the hook) and `swiftc` (used to build the banner app). Without them, macOS asks to install the tools each time the hook runs.

Linux:

- A desktop session with a notification server (GNOME is tested), `python3` 3.9 or newer and `xdg-open` (`xdg-utils`). Nothing is built or installed.
- Optional, so that no notification shows while the editor is in front: on GNOME with Wayland, the GNOME Shell extension that `/ide-turn-alerts:setup` installs (GNOME 45 or newer; it starts after you log out and back in once); on X11, `xdotool`.

## What you get

| When | Banner | Click |
| --- | --- | --- |
| A turn ends after 10 s or more | `Claude finished (2m)` and the project folder | Opens that session in the editor window that holds it |
| Claude asks for a permission or asks you a question | `Claude needs you` and the project folder | The same |

- No banner when you are already looking: 3 s after the turn ends, the hook checks the app in front. If it is the editor that runs the session, nothing is shown. On Linux with Wayland, GNOME tells no program which app is in front, so `/ide-turn-alerts:setup` installs a small GNOME Shell extension that tells the hook only whether an editor is in front (see below). Without it, and on other Wayland desktops, the notification is always shown.
- One banner per session: a new one replaces the old one. Your next prompt in that session, or the end of the next turn, removes it.
- No banner in subagents and in headless runs (`claude -p`).
- The hook reads no transcript and sends nothing off your machine.
- To see the first line of Claude's reply or question in the banner too, set `IDE_TURN_ALERTS_BODY=on` (see [Privacy](#privacy)).

### Known limits

- "Are you looking" checks the app in front, not the window. If another window of the same editor (another project) is in front, no banner is shown for this session either. macOS and Linux.
- `Claude needs you` stays after you answer, until the turn ends or you send the next prompt: the plugin does not watch for the answer itself.
- Linux: notifications that stay on screen use the critical level, so they also show in Do Not Disturb. Set `IDE_TURN_ALERTS_STAY` to `needs-you` or `off` if that is too much (see [Turn it off or tune it](#turn-it-off-or-tune-it)).
- Linux: the GNOME extension lists the GNOME versions it supports. After a new GNOME release (about every six months), GNOME turns it off until the plugin has an update for that version and you run `/ide-turn-alerts:setup` again. Until then the notification shows also while you look at the editor.
- Linux: Antigravity IDE as a Snap registers its link handler without `--open-url`, so `xdg-open` would open an empty window. The hook runs the editor with `--open-url` in that case. The editor asks once whether the Claude Code extension may open the link; answer Open (or tick "Do not ask me again").
- Linux, not checked yet: the Snap and Flatpak builds of VS Code stable (the `.deb` build 1.149 was checked: banner, silent in front, click), Antigravity 1.x, VSCodium and Windsurf, KDE and Xfce, X11 sessions, and GNOME versions other than 50. The code knows these names and paths, but nobody has run them. Please report what you see.
- Linux: a click opens the session, and the next prompt removes the notification, for 4 hours (`IDE_TURN_ALERTS_WAIT_S`). Then the notification is removed.

## Install

1. Install the plugin in Claude Code:

   ```text
   /plugin marketplace add agoloviznin-provectus/ide-turn-alerts-for-claude-code
   /plugin install ide-turn-alerts@ide-turn-alerts
   ```

2. Run the setup command in Claude Code:

   ```text
   /ide-turn-alerts:setup
   ```

   It checks macOS and the Command Line Tools, builds the small banner app CCNotify ("Claude Code Notify") into `~/Applications`, and posts a test banner. It prints `READY` or `NOT READY` with the next step.

3. If setup says notifications are not allowed: in **System Settings › Notifications** (setup opens it), find **Claude Code Notify**, turn on **Allow notifications**, then run `/ide-turn-alerts:setup` again.

4. Reload the editor window (Command Palette → **Developer: Reload Window**) or start a new Claude session.

**Linux (GNOME):** the same two steps work: install the plugin, then run `/ide-turn-alerts:setup`. It checks the desktop notification service, installs the small GNOME Shell extension that tells the hook whether an editor is in front, and posts a test notification. If it says to log out and back in (GNOME loads a new extension only at login), do that once. The macOS-only steps 3 and 4 do not apply.

Without CCNotify, the hook uses `terminal-notifier` if it is installed (Homebrew), then `osascript`. With `osascript`, the banner appears, but a click opens Script Editor, not the session.

## Check that it works

Send Claude a task that takes more than 10 s, then switch to another app at once. When Claude finishes, a banner appears. Click it: the editor comes to the front with that session.

## Privacy

By default the banner shows only `Claude finished (2m)` or `Claude needs you` and the project folder name.

With `IDE_TURN_ALERTS_BODY=on`, it also shows the first line (up to 120 characters) of Claude's reply or question. Anyone who sees your screen sees it, also in a screen share. Keep it off on client work. If you turn it on, in **System Settings › Notifications › Show previews**, choose **When Unlocked**. On GNOME, turn off **Settings › Notifications › Lock Screen Notifications**.

## What it touches

The hooks (`UserPromptSubmit`, `Stop`, `Notification`) run `hooks/turn_alert.py` with your user rights. It uses:

- **Services:** none. No network calls; nothing leaves your machine.
- **Commands (read only):** `lsappinfo` (the app in front), `ps` and `lsof` (the editor window id). Linux: `xdotool` on X11 (the active window title); the editor and its window id come from `/proc`.
- **Commands (banners):** `~/Applications/CCNotify.app` (post and remove), else `terminal-notifier`, else `osascript`. Linux: the hook talks to the desktop notification service (`org.freedesktop.Notifications`) over the session D-Bus itself, and runs `xdg-open` with the session link after a click; `notify-send` only when the session bus cannot be used. One exception: for the Antigravity IDE Snap, whose link handler cannot take a link (it would open an empty window), it runs that editor itself with `--no-sandbox --open-url <session link>`, as VS Code's own handler does. It runs no other command.
- **Processes (Linux):** each notification has one small process that posted it and waits for the click, at most 4 hours (`IDE_TURN_ALERTS_WAIT_S`), about 17 MB of memory each. It exits when the notification is clicked or closed, or when the hook asks it to remove the notification (signal `SIGUSR1`, sent only to a process whose command line is this hook with `--deliver`). When the time is up it removes the notification and exits: GNOME lets only that process remove it, so a notification left behind could never be removed by the next prompt, and a click on it would open nothing.
- **Files:** writes only its state folder: `~/.cache/ide-turn-alerts`, or `IDE_TURN_ALERTS_HOME` if you set it, or, if that cannot be created, `ide-turn-alerts-<user id>` in the system temp folder. The temp folder is used only if it is a real folder owned by you and closed to others (mode 0700); otherwise the hook stays silent. Per session it keeps the turn start time, the project folder path and which banner it showed last; records older than a week are removed. It reads no transcript.
- **Settings:** reads the `IDE_TURN_ALERTS_*` variables, `__CFBundleIdentifier`, and on Linux `DBUS_SESSION_BUS_ADDRESS`, `DISPLAY` and `WAYLAND_DISPLAY`. It changes no Claude Code, macOS or desktop setting.
- **GNOME extension (Linux, Wayland):** the hook calls `FrontEditor` on `org.gnome.Shell` at `/org/gnome/Shell/Extensions/IdeTurnAlerts`. The extension (`linux/gnome-extension`, about 60 lines) answers only `code`, `code-insiders`, `cursor`, `antigravity`, or nothing for any other app and for a locked screen. It never gives other apps or window titles, so no program can use it to watch your windows.

`/ide-turn-alerts:setup` (`ccnotify/setup.sh` and `ccnotify/build.sh`) runs only when you call it. It:

- reads `sw_vers`, and checks `xcode-select`, `xcrun` and `python3`;
- builds CCNotify with `swiftc` in a temporary folder, copies the system sound `Glass.aiff` into it and signs it ad hoc with `codesign`;
- replaces `~/Applications/CCNotify.app` (`rm -rf` on that one path, then a copy);
- posts one test banner; macOS then asks for the notification permission. If notifications are not allowed, it opens **System Settings › Notifications**.

It downloads nothing and adds no login item or background service.

On Linux, `/ide-turn-alerts:setup` runs `linux/setup.sh` instead: it checks `python3`, the session bus (by posting one test notification), `xdg-open` and the `x-scheme-handler` of each editor (`xdg-mime query default`), and on X11 `xdotool`. On GNOME with Wayland it copies the extension to `~/.local/share/gnome-shell/extensions/ide-turn-alerts@claude-code-plugins` and turns it on (`gnome-extensions enable`, or the `enabled-extensions` setting when GNOME has not seen it yet). GNOME loads a new extension only at login, so log out and back in once. It builds nothing and needs no administrator rights.

## Turn it off or tune it

- Turn the plugin off: `/plugin` → `ide-turn-alerts` → **Disable**.
- Settings are environment variables. Put them in the `env` block of `~/.claude/settings.json`, then start a new Claude session. For example:

  ```json
  { "env": { "IDE_TURN_ALERTS_MIN_S": "60" } }
  ```

| Variable | Default | Effect |
| --- | --- | --- |
| `IDE_TURN_ALERTS` | on | `off` turns the hook off |
| `IDE_TURN_ALERTS_BODY` | off | `on` adds the first line of the reply or question to the banner |
| `IDE_TURN_ALERTS_MIN_S` | `10` | Shortest turn, in seconds, that gives a "Claude finished" banner |
| `IDE_TURN_ALERTS_DELAY_S` | `3` | Seconds to wait before the "are you looking" check |
| `IDE_TURN_ALERTS_FORCE` | off | `1` shows the banner even when the editor is in front or the host alerts on its own |
| `IDE_TURN_ALERTS_CCNOTIFY` | `~/Applications/CCNotify.app` | Another path to CCNotify |
| `IDE_TURN_ALERTS_STAY` | `all` | Linux: which notifications stay on screen until you click them or send the next prompt (`all`, `needs-you` or `off`). They use the critical level, which also shows in Do Not Disturb |
| `IDE_TURN_ALERTS_WAIT_S` | `14400` (4 h) | Linux: how long a notification stays and can open the session with a click; then it is removed |

Banner style: in **System Settings › Notifications › Claude Code Notify**, **Persistent** keeps a banner on screen until you click it or the plugin removes it. GNOME has no such setting; use `IDE_TURN_ALERTS_STAY`. A notification that left the screen is still in the list under the clock, and a click there works the same.

## Update or remove

- Update: in a terminal, `claude plugin marketplace update ide-turn-alerts` and `claude plugin update ide-turn-alerts@ide-turn-alerts`, then reload the editor window. Run `/ide-turn-alerts:setup` again when the release notes say CCNotify changed.
- Remove: in a terminal, `claude plugin uninstall ide-turn-alerts@ide-turn-alerts` and `claude plugin marketplace remove ide-turn-alerts`.

Removing the plugin leaves the banner app and its files. To remove them too:

1. Move `~/Applications/CCNotify.app` and `~/.cache/ide-turn-alerts` to the Trash.
2. In **System Settings › Notifications**, find **Claude Code Notify** and turn off **Allow notifications**.

On Linux, remove the state folder `~/.cache/ide-turn-alerts`, and the GNOME extension with `gnome-extensions uninstall ide-turn-alerts@claude-code-plugins`.

## Troubleshooting

- **No banner at all.** Run `/ide-turn-alerts:setup`. Check that the turn took 10 s or more, that the editor was not in front 3 s after it ended, and that Focus or Do Not Disturb is off.
- **The click opens a new empty chat or the wrong editor.** The hook could not find which editor or window holds the session. Please report it with the editor name and version.
- **Two banners for one turn.** Another plugin or hook in your settings also posts a banner on `Stop`. Turn one of them off.
- **Linux: the click opens nothing.** Run `/ide-turn-alerts:setup`; it shows which editors handle `vscode://` links. A notification is removed after 4 hours (`IDE_TURN_ALERTS_WAIT_S`).

## How it works

`hooks/hooks.json` runs `hooks/turn_alert.py` on three Claude Code hook events: `UserPromptSubmit` (records the start time, removes the last banner), `Stop` (end of turn) and `Notification` (permission prompt or question). The script prints nothing, always exits 0 and returns in about 80 ms with about 20 MB of memory. A separate process waits 3 s, checks the app in front, finds the editor window id and posts the banner, then exits. On macOS nothing keeps running in the background. On Linux each banner keeps one small process alive, so it can close its own notification (GNOME lets only the poster do that), until you click, send the next prompt, or 4 hours pass (`IDE_TURN_ALERTS_WAIT_S`).

The editor comes from `__CFBundleIdentifier`, which macOS gives each app and its child processes. On Linux, the hook reads `/proc` of its parent processes up to the extension host: its executable names the editor (`code`, `code-insiders`, `cursor`, `antigravity`), and its open log files under `…/window<n>/exthost/` name the window. The click uses the Claude Code extension link in that editor's URL scheme, for example `vscode://anthropic.claude-code/open?session=<id>&windowId=<n>` or `antigravity-ide://…`. Without `windowId`, the editor sends the link to its last active window, which may be another project.

Permissions: macOS asks only for notifications, for Claude Code Notify. The hook needs no Accessibility, Full Disk Access or screen recording permission. Claude Code runs plugin hooks with your user rights and without permission prompts, so read `hooks/turn_alert.py` before you install.

Linux: GNOME sends the click only to the D-Bus connection that posted the notification, and lets only that connection remove it. So the separate process stays connected: it opens the link with `xdg-open` and the click's activation token, which lets the editor come to the front, or, when the next prompt or a new notification asks for it, removes the notification itself. `notify-send` cannot do this on Ubuntu: its AppArmor profile lets it only post.

Python 3.9+ standard library only.

## License

Apache License 2.0, see [LICENSE](LICENSE).

## Development

```bash
python3 -m unittest discover -s tests -v
claude plugin validate .
```

The tests use fake notifiers and never post a real banner. `tests/test_plugin.py` also checks that no file holds a home path or a personal id.
