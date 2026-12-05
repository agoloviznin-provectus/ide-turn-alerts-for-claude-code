# Windows support: spec

Status: draft, 2 Dec 2026, updated 4 Dec 2026 for 0.4.0 and 5 Dec 2026 (Linux 0.5.x merged and macOS checked, so shared code is stable). Not started. Build it on a Windows machine with Claude Code, so each step can be checked live.

## Goal

Give Windows users of the Claude Code extension panel (VS Code, Cursor, Antigravity) the same alerts as on macOS: a Windows notification when Claude finishes a long turn or needs an answer, and a click that opens that session.

## Acceptance criteria

Checked live on Windows 11 with the VS Code panel. Cursor and Antigravity when they are installed on that machine.

1. A turn of 10 s or more, with the editor not in front 3 s later: one notification, `Claude finished (<duration>)` and the folder name.
2. The editor that runs the session is in front: no notification.
3. A click opens the editor with that session.
4. A new notification for the same session replaces the old one. The next prompt in that session removes it.
5. A permission prompt or a question gives `Claude needs you`.
6. `IDE_TURN_ALERTS_BODY=on` adds the first line of the reply; it is off by default.
7. No console window flashes. The hook returns in under 300 ms.
8. `/ide-turn-alerts:setup` on Windows checks the machine, posts a test notification and prints `READY` or `NOT READY` with the next step.
9. macOS behaviour and all existing tests stay unchanged.

## Out of scope for the first version

- The `windowId` in the click link. Without it, the editor opens the session in its last active window. Add it in a second step (see open questions).
- Windows 10. Add it only if the notification code works there without changes.
- Claude Code in a terminal (Windows Terminal, PowerShell).
- WSL. With VS Code Remote-WSL, Claude Code and the hook run inside Linux and cannot see Windows windows or post a Windows notification. Plan for a second version: detect WSL (`WSL_DISTRO_NAME`) and post the toast through `powershell.exe` interop. The first version is native Windows only: VS Code opened on a Windows folder.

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
| State | `~/.cache/ide-turn-alerts`; fallback `<temp>/ide-turn-alerts-<uid>`, used only if it is a real folder owned by the user with mode 0700 | `%LOCALAPPDATA%\ide-turn-alerts`. The fallback check uses POSIX owner and mode, which mean nothing on Windows (`st_uid` is 0). `%TEMP%` is per user on Windows, so the fallback is `%TEMP%\ide-turn-alerts` without that check, or no fallback (the hook stays silent) |
| OS tools | `tool()` looks in `/usr/bin:/bin:/usr/sbin:/sbin` before `PATH` | Start PowerShell by full path: `%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`, never from `PATH` or the project folder |
| Marker file | `<sid>.shown` written with `O_NOFOLLOW` | `O_NOFOLLOW` does not exist on Windows (the code already uses `getattr(os, "O_NOFOLLOW", 0)`); keep the sanitised `safe_id` file name |
| Setup | `ccnotify/setup.sh` | `windows/setup.ps1` (or a Python script): checks Windows version and Python, creates the AUMID shortcut, posts a test notification. `commands/setup.md` picks the script by OS |

The click link uses only the schemes in `EDITORS`, the same rule as CCNotify's `allowedSchemes` on macOS.

PowerShell runs as `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command ...`, with the toast text passed on stdin, not pasted into the command or put in environment variables: quotes in a reply cannot break it, other users cannot read it, and it also works from WSL, where Windows programs see only the variables listed in `WSLENV`.

## Dev setup on Windows

Working from Claude Code inside WSL: read [windows-handover.md](windows-handover.md) first.

1. Install Git for Windows, Python 3.9 or newer (`winget` or python.org), VS Code with the Claude Code extension, and `gh`. Note which command starts Python (`python3`, `py -3` or `python`): it answers the "Hook start" question above.
2. Before the clone, run `git config --global core.autocrlf input`. The repo's `.gitattributes` keeps all text files with LF line endings anyway.
3. Clone into a plain local folder, for example `C:\Users\<you>\Projects\`. Not in OneDrive, not in the WSL file system.
4. Open the folder in VS Code (not through Remote-WSL), start Claude Code and give it this spec.
5. If the Claude account syncs the library copy (`ide-turn-alerts@synced`, macOS only), disable it while you work, so it does not run next to the copy under test: `claude plugin list`, then disable it **(unverified: library sync works the same way on Windows)**.
6. The git-ignored files (`.private-words`, `.library-owners.json`, `.library-install.md`, `.library-update.md`) are not in the clone and are not needed on Windows. Build the library zip on the Mac, where they live and `scripts/library-zip.sh` (bash) runs.

## Files

- `hooks/turn_alert.py`: Windows branches in editor detection, `present`, `banner_jobs`, `clear_job`, `state_root`, `tool` and the detached start.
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
- WSL in the second version: is `powershell.exe` interop enough, and how does the click reach a VS Code window that runs Remote-WSL?
