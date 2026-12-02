# turn-alerts

A Claude Code plugin that shows a macOS banner when Claude finishes a long turn or needs your answer. A click on the banner opens the session that sent it.

It is for the Claude Code panel in VS Code, which has no alert of its own: if you work in another window while Claude runs, you do not see when it stops.

Status: **0.1.0, beta.** Tested on macOS with the VS Code panel. Linux (`notify-send`) is covered by unit tests only. Windows is not supported.

## What you get

| When | Banner | Click |
|---|---|---|
| A turn ends after 30 s or more | `Claude finished (2m)` and the first line of the reply | Opens that session in the VS Code window that holds it |
| Claude asks for a permission or asks you a question | `Claude needs you` and the question | The same |

- No banner when you are already looking: 3 s after the turn ends, the hook checks the app in front. If it is VS Code, nothing is shown.
- One banner per session: a new one replaces the old one, so they do not pile up in Notification Center.
- No banner in subagents, in places that alert on their own (iTerm2, Ghostty, Kitty, the Claude desktop app) and in headless runs (`claude -p`).
- The hook reads no transcript and sends nothing off your machine.

## Install

1. Add the marketplace and install the plugin in Claude Code:

   ```text
   /plugin marketplace add agoloviznin-provectus/turn-alerts
   /plugin install turn-alerts@turn-alerts
   ```

2. Install a notifier that can open the session on click. Pick one:
   - **terminal-notifier** (simplest): `brew install terminal-notifier`
   - **CCNotify** (banner under the name "Claude Code Notify", with an **Open** button): `ccnotify/build.sh --install` from a clone of this repo. It needs Xcode Command Line Tools. See [ccnotify/README.md](ccnotify/README.md).

   Without either one, the banner still appears through `osascript`, but a click opens Script Editor, not the session.

3. Reload the VS Code window (Command Palette → **Developer: Reload Window**) or start a new Claude session.

4. The first banner may ask for permission. Allow notifications for terminal-notifier or "Claude Code Notify" in **System Settings › Notifications**.

Needs `python3` 3.9 or newer (macOS has it with the Command Line Tools).

## Check that it works

Send Claude a task that takes more than 30 s, then switch to another app at once. When Claude finishes, a banner appears. Click it: VS Code comes to the front with that session.

## Turn it off or tune it

- Turn the plugin off: `/plugin` → `turn-alerts` → **Disable**.
- Settings are environment variables. Put them in the `env` block of `~/.claude/settings.json`:

| Variable | Default | Effect |
|---|---|---|
| `TURN_ALERTS` | on | `off` turns the hook off |
| `TURN_ALERTS_MIN_S` | `30` | Shortest turn, in seconds, that gives a "Claude finished" banner |
| `TURN_ALERTS_DELAY_S` | `3` | Seconds to wait before the "are you looking" check |
| `TURN_ALERTS_FORCE` | off | `1` shows the banner even when VS Code is in front or the host alerts on its own |
| `TURN_ALERTS_NOTIFY_CMD` | none | A command to run on every alert, for example a phone push through ntfy. It gets the short text (`Claude finished (2m): my-project`) as its last argument, never the reply text |
| `TURN_ALERTS_CCNOTIFY` | `~/Applications/CCNotify.app` | Another path to CCNotify |

## Troubleshooting

- **No banner at all.** Check that the turn took 30 s or more and that VS Code was not in front 3 s after it ended. Check **System Settings › Notifications** for the notifier and that Focus or Do Not Disturb is off.
- **The click opens a new empty chat.** You have several VS Code windows and the hook could not find which one holds the session (it uses `lsof`). Please report it with your VS Code version.
- **Two banners for one turn.** Another plugin or hook in your settings also posts a banner on `Stop`. Turn one of them off.

## How it works

`hooks/hooks.json` runs `hooks/turn_alert.py` on three Claude Code hook events: `UserPromptSubmit` (records the start time), `Stop` (end of turn) and `Notification` (permission prompt or question). The script prints nothing, always exits 0 and returns in about 50 ms. A separate process waits 3 s, checks the app in front, finds the VS Code window id and posts the banner.

The click uses the Claude Code extension link `vscode://anthropic.claude-code/open?session=<id>&windowId=<n>`. Without `windowId`, VS Code sends the link to the last active window, which may be another project.

Python 3.9+ standard library only.

## Development

```bash
python3 -m unittest discover -s tests -v
claude plugin validate .
```

The tests use fake notifiers and never post a real banner. `tests/test_plugin.py` also checks that no file holds a home path or a personal id.
