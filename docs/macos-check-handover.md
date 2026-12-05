# macOS check of 0.5.x: handover for Claude Code

For Claude Code on the author's Mac. Read this file first. The goal is to confirm that macOS still works after the Linux work (PR #6, merged into main as 0.5.0; 0.5.1 adds Linux review fixes). Nothing is to be built; this is a check, plus fixes if something broke.

Written 5 Dec 2026.

## Why

PR #6 changed shared code in `hooks/turn_alert.py`: the shortest alerting turn is now 10 s (was 30 s), alerts dropped because you are looking no longer suppress the next one (`undo_dedupe`), the delivery step resolves the editor window earlier, and (0.5.1) an alert is dropped when the next prompt came within the 3 s delay. The unit tests pass on Linux (70 in 0.5.1), but macOS delivery (the CCNotify banner app) was not run after these changes.

## Step 0: get the latest 0.5.x

```text
/plugin marketplace update ide-turn-alerts
/plugin update ide-turn-alerts@ide-turn-alerts
```

Restart Claude Code. Check `claude plugin list` shows 0.5.1 or newer. If the author works from a clone of the repo, `git pull` on `main` and run `python3 -m unittest discover -s tests` first (expect 70 tests, OK).

## Step 1: setup

Run `/ide-turn-alerts:setup`. It builds the CCNotify app (needs Xcode Command Line Tools) and asks for the notification permission. Expect `READY`.

## Step 2: the checks (the author drives the editor, you read the logs)

Do these in the Claude Code panel of VS Code, Cursor or Antigravity, whichever the author uses. Never touch the author's own working panel without asking.

| # | Do | Expect |
| --- | --- | --- |
| 1 | Send a prompt that takes longer than 10 s (for example `run sleep 20`), then switch to another app before it ends | A `Claude finished (20s)` banner with the project folder, about 3 s after the end |
| 2 | Click the banner | The editor comes to the front and the session tab opens in the window that holds it |
| 3 | Same prompt, but keep the editor in front | No banner |
| 4 | A turn shorter than 10 s with another app in front | No banner |
| 5 | A prompt that asks a permission or a question, other app in front | A `Claude needs you` banner |
| 6 | Send the next prompt | The old banner disappears |
| 7 | Let a turn end while the editor is in front (no banner), then right after, a second turn ends with another app in front | The second banner appears (this is the `undo_dedupe` fix) |

Useful: `IDE_TURN_ALERTS_MIN_S=10` is the default; the hook writes state in `~/.cache/ide-turn-alerts/` (one `<session>.json` per session under `turns/`).

## Step 3: report

Give the author a table: check number, pass or fail, and for a fail the hook output or the CCNotify log. If something fails, find out whether it is new (compare with `git stash`-free checkout of tag or commit `4b0257e`, the last main before the Linux work) and fix it in a branch with a test that fails without the fix. Commit as the author, end messages with the attribution line the session gives you, push to a branch, and open a PR. Do not push to main.

## Known and not in scope

- Windows, Linux and JetBrains work is separate (see `docs/backlog.md`).
- "Are you looking" checks the app in front, not the window (known limit).
