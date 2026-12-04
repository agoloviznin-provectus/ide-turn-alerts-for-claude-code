# ide-turn-alerts for Claude Code

Formerly `turn-alerts`. A Claude Code plugin that shows a macOS banner when Claude finishes a long turn or needs your answer. A click on the banner opens the session that sent it.

It is for the Claude Code extension panel in VS Code, Cursor (now Grok Build) and Antigravity, which has no alert of its own: if you work in another window while Claude runs, you do not see when it stops.

Status: **0.4.0, beta.**

**Updating to 0.4.0:** the banner app CCNotify changed (1.4: a click opens only editor session links). Run `/ide-turn-alerts:setup` once after the update.

| Where | State |
| --- | --- |
| VS Code, Claude Code extension panel, macOS 27 | Tested live: "Claude finished" banner, click, replace, removal. The "Claude needs you" banner is covered by unit tests only |
| Antigravity, Claude Code extension panel | Tested live (banner, click opens the session in Antigravity) |
| Cursor (the app is now named Grok Build, 3.32.25), Claude Code extension panel | Tested live (banner, click opens the session in Cursor) |
| Claude Code in the editor's terminal or in Terminal.app | Banner; a click opens the project folder, not the session |
| iTerm2, Ghostty, Kitty, the Claude desktop app | No banner: they alert on their own |
| Linux (`notify-send`) | Unit tests only |
| Windows | Not supported yet |

## Planned

- **Windows:** banners and a click that opens the session. Plan: [docs/windows-spec.md](docs/windows-spec.md).
- **Linux:** a click that opens the session, replace and remove, the right editor, a setup command. Plan: [docs/linux-spec.md](docs/linux-spec.md).
- **Other editors or environments:** on request. Please open an issue with the editor, its version and your OS.
- **Progress and ETA for long tasks:** later, as part of this plugin.

## Requirements

- macOS 14 or newer.
- Xcode Command Line Tools (`xcode-select --install`). They give `python3` (3.9 or newer, used by the hook) and `swiftc` (used to build the banner app). Without them, macOS asks to install the tools each time the hook runs.

## What you get

| When | Banner | Click |
| --- | --- | --- |
| A turn ends after 30 s or more | `Claude finished (2m)` and the project folder | Opens that session in the editor window that holds it |
| Claude asks for a permission or asks you a question | `Claude needs you` and the project folder | The same |

- No banner when you are already looking: 3 s after the turn ends, the hook checks the app in front. If it is the editor that runs the session, nothing is shown.
- One banner per session: a new one replaces the old one. Your next prompt in that session, or the end of the next turn, removes it.
- No banner in subagents and in headless runs (`claude -p`).
- The hook reads no transcript and sends nothing off your machine.
- To see the first line of Claude's reply or question in the banner too, set `IDE_TURN_ALERTS_BODY=on` (see [Privacy](#privacy)).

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

Without CCNotify, the hook uses `terminal-notifier` if it is installed (Homebrew), then `osascript`. With `osascript`, the banner appears, but a click opens Script Editor, not the session.

## Check that it works

Send Claude a task that takes more than 30 s, then switch to another app at once. When Claude finishes, a banner appears. Click it: the editor comes to the front with that session.

## Privacy

By default the banner shows only `Claude finished (2m)` or `Claude needs you` and the project folder name.

With `IDE_TURN_ALERTS_BODY=on`, it also shows the first line (up to 120 characters) of Claude's reply or question. Anyone who sees your screen sees it, also in a screen share. Keep it off on client work. If you turn it on, in **System Settings › Notifications › Show previews**, choose **When Unlocked**.

## What it touches

The hooks (`UserPromptSubmit`, `Stop`, `Notification`) run `hooks/turn_alert.py` with your user rights. It uses:

- **Services:** none. No network calls; nothing leaves your machine.
- **Commands (read only):** `lsappinfo` (the app in front), `ps` and `lsof` (the editor window id).
- **Commands (banners):** `~/Applications/CCNotify.app` (post and remove), else `terminal-notifier`, else `osascript`; `notify-send` on Linux. It runs no other command.
- **Files:** writes only its state folder: `~/.cache/ide-turn-alerts`, or `IDE_TURN_ALERTS_HOME` if you set it, or, if that cannot be created, `ide-turn-alerts-<user id>` in the system temp folder. The temp folder is used only if it is a real folder owned by you and closed to others (mode 0700); otherwise the hook stays silent. Per session it keeps the turn start time, the project folder path and which banner it showed last; records older than a week are removed. It reads no transcript.
- **Settings:** reads the `IDE_TURN_ALERTS_*` variables and `__CFBundleIdentifier`. It changes no Claude Code or macOS setting.

`/ide-turn-alerts:setup` (`ccnotify/setup.sh` and `ccnotify/build.sh`) runs only when you call it. It:

- reads `sw_vers`, and checks `xcode-select`, `xcrun` and `python3`;
- builds CCNotify with `swiftc` in a temporary folder, copies the system sound `Glass.aiff` into it and signs it ad hoc with `codesign`;
- replaces `~/Applications/CCNotify.app` (`rm -rf` on that one path, then a copy);
- posts one test banner; macOS then asks for the notification permission. If notifications are not allowed, it opens **System Settings › Notifications**.

It downloads nothing and adds no login item or background service.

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
| `IDE_TURN_ALERTS_MIN_S` | `30` | Shortest turn, in seconds, that gives a "Claude finished" banner |
| `IDE_TURN_ALERTS_DELAY_S` | `3` | Seconds to wait before the "are you looking" check |
| `IDE_TURN_ALERTS_FORCE` | off | `1` shows the banner even when the editor is in front or the host alerts on its own |
| `IDE_TURN_ALERTS_CCNOTIFY` | `~/Applications/CCNotify.app` | Another path to CCNotify |

Banner style: in **System Settings › Notifications › Claude Code Notify**, **Persistent** keeps a banner on screen until you click it or the plugin removes it.

## Update or remove

- Update: in a terminal, `claude plugin marketplace update ide-turn-alerts` and `claude plugin update ide-turn-alerts@ide-turn-alerts`, then reload the editor window. Run `/ide-turn-alerts:setup` again when the release notes say CCNotify changed.
- Remove: in a terminal, `claude plugin uninstall ide-turn-alerts@ide-turn-alerts` and `claude plugin marketplace remove ide-turn-alerts`.

Removing the plugin leaves the banner app and its files. To remove them too:

1. Move `~/Applications/CCNotify.app` and `~/.cache/ide-turn-alerts` to the Trash.
2. In **System Settings › Notifications**, find **Claude Code Notify** and turn off **Allow notifications**.

## Troubleshooting

- **No banner at all.** Run `/ide-turn-alerts:setup`. Check that the turn took 30 s or more, that the editor was not in front 3 s after it ended, and that Focus or Do Not Disturb is off.
- **The click opens a new empty chat or the wrong editor.** The hook could not find which editor or window holds the session. Please report it with the editor name and version.
- **Two banners for one turn.** Another plugin or hook in your settings also posts a banner on `Stop`. Turn one of them off.

## How it works

`hooks/hooks.json` runs `hooks/turn_alert.py` on three Claude Code hook events: `UserPromptSubmit` (records the start time, removes the last banner), `Stop` (end of turn) and `Notification` (permission prompt or question). The script prints nothing, always exits 0 and returns in about 80 ms with about 20 MB of memory. A separate process waits 3 s, checks the app in front, finds the editor window id and posts the banner, then exits. Nothing keeps running in the background.

The editor comes from `__CFBundleIdentifier`, which macOS gives each app and its child processes. The click uses the Claude Code extension link in that editor's URL scheme, for example `vscode://anthropic.claude-code/open?session=<id>&windowId=<n>` or `antigravity-ide://…`. Without `windowId`, the editor sends the link to its last active window, which may be another project.

Permissions: macOS asks only for notifications, for Claude Code Notify. The hook needs no Accessibility, Full Disk Access or screen recording permission. Claude Code runs plugin hooks with your user rights and without permission prompts, so read `hooks/turn_alert.py` before you install.

Python 3.9+ standard library only.

## License

Apache License 2.0, see [LICENSE](LICENSE).

## Development

```bash
python3 -m unittest discover -s tests -v
claude plugin validate .
```

The tests use fake notifiers and never post a real banner. `tests/test_plugin.py` also checks that no file holds a home path or a personal id.
