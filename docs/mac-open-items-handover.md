# Open items that stay on the Mac: handover

For Claude Code on the author's Mac. Written 5 Dec 2026, `main` at `7061750` (plugin 0.5.1). The author works on Windows next (see [windows-handover.md](windows-handover.md)); these items need the Mac, so they wait here.

## 1. Banner log branch (not released)

- Local branch `feat/banner-log`, commit `25a6d1b`, **not pushed**. It adds a JSON-lines banner log (`~/Library/Logs/CCNotify/banners.log`, no message text, rotates at 1 MB) to CCNotify 1.5 and to the hook (macOS only), with two tests, README sections, and version 0.6.0.
- The author said: no releases and no pushes for now. Main is 0.5.1, so choose the version again before any release (0.5.2 or 0.6.0).
- Next step: ask the author whether to push the branch and open a PR. Then rebase on `main` (Windows work may change `hooks/turn_alert.py` and `plugin.json`; expect conflicts there, keep both sides).
- Sharing to the Provectus library and the marketplace are separate steps, each needs the author's yes (zip is built on the Mac, `scripts/library-zip.sh`).

## 2. The stray Script Editor banner. Closed 5 Dec 2026, not this plugin

Found with an `eslogger` trap: the banner "ctk test run" comes from the cowork-testing-kit driver (`ctk-ax`). Before it brings Claude to the front, it warns with `osascript display notification` and a sound. macOS shows `osascript` banners as Script Editor notifications, so a click opens Script Editor. This is by design in that kit; the author decided to keep it (close the banner, do not click it). ide-turn-alerts did not use its `osascript` fallback during the hunt.

Clean-up: stop the trap in iTerm (Ctrl+C) and turn off Full Disk Access for iTerm.

## 3. Not checked live

- A real permission prompt (`Claude needs you` was driven from the hook only; needs a session in manual-permission mode).
- A banner click into Antigravity on a Mac (the link is right; the live click was done on Linux only), and Antigravity 1.x on macOS.

## 4. Machine state to clean up

- Plugin `ide-turn-alerts@ide-turn-alerts` 0.5.1 runs from the local clone; `ide-turn-alerts@synced` 0.4.0 is disabled. Keep one on only. CCNotify 1.5 (with the log) is installed; `/ide-turn-alerts:setup` reinstalls the released app.
- Test folder `ita-check` is in VS Code Trusted Folders (remove it on the Workspace Trust page) and has one stray session.
- Remote branch `docs/backlog-macos-antigravity` can be deleted.

## 5. Later, in this order

1. Windows (author's machine, own handover).
2. JetBrains (needs macOS and Linux checks; backlog "Next", item 2).
3. Progress and ETA (README "Planned"; the paused `long-task-progress` plugin has the earlier work).
