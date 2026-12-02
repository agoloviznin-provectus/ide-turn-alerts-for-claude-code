# Windows support: spec

Status: draft, 2 Dec 2026. Not started. Build it on a Windows machine with Claude Code, so each step can be checked live.

## Goal

Give Windows users of the Claude Code extension panel (VS Code, Cursor, Antigravity) the same alerts as on macOS: a Windows notification when Claude finishes a long turn or needs an answer, and a click that opens that session.

## Acceptance criteria

Checked live on Windows 11 with the VS Code panel. Cursor and Antigravity when they are installed on that machine.

1. A turn of 30 s or more, with the editor not in front 3 s later: one notification, `Claude finished (<duration>)`, with the folder and the first line of the reply.
2. The editor that runs the session is in front: no notification.
3. A click opens the editor with that session.
4. A new notification for the same session replaces the old one. The next prompt in that session removes it.
5. A permission prompt or a question gives `Claude needs you`.
6. `IDE_TURN_ALERTS_BODY=off` leaves the reply text out.
7. No console window flashes. The hook returns in under 300 ms.
8. `/ide-turn-alerts:setup` on Windows checks the machine, posts a test notification and prints `READY` or `NOT READY` with the next step.
9. macOS behaviour and all existing tests stay unchanged.

## Out of scope for the first version

- The `windowId` in the click link. Without it, the editor opens the session in its last active window. Add it in a second step (see open questions).
- Windows 10. Add it only if the notification code works there without changes.
- Claude Code in a terminal (Windows Terminal, PowerShell).

## Design

Stay with Python 3.9+ standard library only, plus PowerShell, which every Windows 10 and 11 machine has.

| Part | macOS today | Windows |
| --- | --- | --- |
| Hook start | `python3 -I ...` in `hooks/hooks.json` | `python3` often does not exist on Windows; try `py -3`, then `python` **(unverified: which shell Claude Code uses for hook commands on Windows)** |
| Editor | `__CFBundleIdentifier` | Name of the process with id `VSCODE_PID` (`Code.exe`, `Cursor.exe`, the Antigravity exe), read with `ctypes` (`OpenProcess`, `QueryFullProcessImageNameW`). Map it to the URL scheme, as `EDITORS` does today |
| "Are you looking?" | `lsappinfo` front app | `ctypes`: `GetForegroundWindow` → `GetWindowThreadProcessId` → exe name; compare with the editor's exe |
| Notification | CCNotify, then terminal-notifier, then osascript | PowerShell with the WinRT toast API (`Windows.UI.Notifications`), toast XML with `activationType="protocol"` and `launch="<scheme>://anthropic.claude-code/open?session=<id>"` **(unverified: protocol activation works without a registered COM activator)** |
| Replace and remove | CCNotify `--id`, `remove` | Toast `Tag` = `turn-<session>`, `Group` = `ide-turn-alerts`; remove with `ToastNotificationManager.History.Remove(tag, group, appId)` |
| App identity | CCNotify bundle id | An AppUserModelID (AUMID). Setup creates a Start menu shortcut with that AUMID, so notifications show under the plugin's name **(unverified: needed, or the PowerShell AUMID is enough)** |
| Detached delivery | `Popen(start_new_session=True)` | `Popen(creationflags=DETACHED_PROCESS \| CREATE_NEW_PROCESS_GROUP \| CREATE_NO_WINDOW)` |
| State | `~/.cache/ide-turn-alerts` | `%LOCALAPPDATA%\ide-turn-alerts` |
| Setup | `ccnotify/setup.sh` | `windows/setup.ps1` (or a Python script): checks Windows version and Python, creates the AUMID shortcut, posts a test notification. `commands/setup.md` picks the script by OS |

PowerShell runs as `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command ...`, with the toast text passed through environment variables, not pasted into the command, so quotes in a reply cannot break it.

## Files

- `hooks/turn_alert.py`: Windows branches in editor detection, `present`, `banner_jobs`, `clear_job`, `state_root` and the detached start.
- `hooks/hooks.json`: hook command that finds Python on Windows and macOS.
- `windows/toast.ps1` (or a PowerShell string in the hook) and `windows/setup.ps1`.
- `commands/setup.md`: run the right setup script for the OS.
- `tests/test_turn_alert.py`: Windows cases with `IDE_TURN_ALERTS_PLATFORM=win32` and a fake `powershell` on `PATH`, as the macOS tests fake `lsappinfo`.
- `README.md`: Windows rows in the status table, requirements, privacy notes for Windows ("Show notifications on the lock screen").

## Verification

1. Unit tests pass on macOS and on Windows (`python -m unittest discover -s tests`).
2. `claude plugin validate .` passes.
3. Live checks for each acceptance criterion, written into the README status table.

## Risks

- Company policy may block PowerShell scripts or toasts. Setup should say so in one `NOT READY` line.
- Windows Focus assist hides notifications. Troubleshooting must name it.
- Antivirus may flag a detached Python process that starts PowerShell. Check on a Provectus Windows laptop.

## Open questions

- Who tests on Windows, and on which machine?
- `windowId` on Windows: VS Code logs are under `%APPDATA%\Code\logs\<start>\window<N>\exthost`. `lsof` does not exist, so the window must be found another way, for example from the extension host's process id in the log folder names **(unverified)**.
- Is Windows 10 needed?
