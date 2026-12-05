# Windows support: handover for Claude Code

For Claude Code working on a Windows machine with the plugin author. Read this file first, then [windows-spec.md](windows-spec.md). The spec says **what** to build; this file says how to start, what to decide first and how to work.

Written 4 Dec 2026, at plugin version 0.4.0. Updated 5 Dec 2026 for 0.5.1 (`main` at `7061750`).

## What changed since 4 Dec (read this first)

- **Linux support is merged** (0.5.0, PR #6) and reviewed (0.5.1, PRs #7 and #8). The hook now has a Linux branch: `surface()`, the delivery step, `undo_dedupe` and a 10 s minimum turn are shared code. Read `docs/linux-spec.md` and the Linux branch of `hooks/turn_alert.py` before you add a Windows branch; copy its shape (platform seam, fake tools in tests).
- **macOS is checked live for 0.5.x** (table in `docs/backlog.md`, "Now" item 2). The shared code did not break it.
- **Tests:** 70 pass (3 skipped on macOS), baseline for your first run.
- **Old text below:** where it says Linux support is "part of the next version", that is done. Windows is the next item in the backlog ("Next", item 1).
- **Branch name:** use `feat/windows-support` (or `feat/wsl-support`), as before. A local macOS branch `feat/banner-log` (banner log, version 0.6.0) is not pushed and not part of this work; expect a version number clash and pick the next free version when you release (ask the author).

## The setup on that machine

The author runs Claude Code **inside WSL** (Linux in Windows). That is where you, the assistant, run. Two things are separate:

- **Where you run:** WSL. You edit files, run git and the tests there, and you can start Windows programs through WSL interop (`powershell.exe`, `py.exe`, `cmd.exe`).
- **Where the plugin under test runs:** wherever the Claude Code panel in VS Code runs its hooks.
  - VS Code opened on a Windows folder (local window): hooks run in **native Windows**. This is the target of the spec, version 1.
  - VS Code opened through Remote-WSL (bottom-left corner shows `WSL: <distro>`): hooks run **in WSL, on Linux**. The spec puts this out of scope for version 1.

Do not mix these two up. A test that passes in WSL says nothing about native Windows, and the reverse.

## Step 0: look at the machine (read only)

Run these in WSL and show the author a short table of the results:

```bash
uname -r; echo "$WSL_DISTRO_NAME"; cat /etc/wsl.conf 2>/dev/null
python3 --version; git --version; claude --version
command -v powershell.exe cmd.exe py.exe code
powershell.exe -NoProfile -Command '$PSVersionTable.PSVersion.ToString(); [Environment]::OSVersion.VersionString'
py.exe -3 --version || cmd.exe /c "python --version"
```

Then ask the author:

1. How do you use the Claude Code panel in VS Code every day: in a local Windows window or in a Remote-WSL window?
2. Is VS Code with the Claude Code extension also installed for native Windows, and is Python installed on Windows (not only in WSL)?
3. Is the library copy `ide-turn-alerts@synced` installed in either place (`claude plugin list` in WSL; the same in a Windows terminal)? If yes, disable it for the work, so it does not run next to the copy under test.

## Step 1: decide the order with the author

Both targets need the same core: a Windows toast posted by PowerShell (WinRT API), with replace, remove and a click link. Build that core first, then the hook branch for the target the author picks.

| Option | What | For whom | Live test |
| --- | --- | --- | --- |
| A. Native Windows first (the spec) | Hook runs on Windows Python; toast through `powershell.exe` | People who open VS Code on Windows folders | The author opens a local VS Code window on a test folder |
| B. WSL first | Hook runs in WSL (`sys.platform` is `linux`); it detects WSL and posts the toast through `powershell.exe` interop instead of `notify-send` | People who work in Remote-WSL, like the author | The author's normal Remote-WSL window |

**Recommendation:** pick the one the author uses every day, because that is the one that gets tested live every day. If it is B, write the WSL part into the spec first (move it from "Out of scope" to the design, with its own acceptance criteria) and get the author's OK before you code.

Things to know for option B **(unverified: check each one live)**:

- Windows programs started from WSL see only the environment variables listed in `WSLENV`. Pass the toast text to PowerShell on **stdin**, not in environment variables or arguments. Stdin is also the library rule for any reply text.
- Start PowerShell by its full path, not from `PATH`. The default is `/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe`, but `/etc/wsl.conf` can change the mount root.
- Detect WSL with `WSL_DISTRO_NAME` or `microsoft` in `/proc/sys/kernel/osrelease`.
- "Are you looking?": the front window is a Windows window (`Code.exe`), not a Linux one. `xdotool` will not see it.
- The click: does `vscode://anthropic.claude-code/open?session=<id>` from a Windows toast reach the Remote-WSL window that runs the session? Test this early. If not, the first version of B has a banner without a working click.
- The window id from `lsof` comes from the Linux side. Check whether the log folder layout of the VS Code server in WSL is the same as on macOS.

## Where to put the repo

- **Option A:** clone into the Windows drive, for example `/mnt/c/Users/<you>/Projects/ide-turn-alerts-for-claude-code`. You work on it from WSL, and Windows Python and VS Code see the same files. Git on `/mnt/c` is slower; that is fine for this repo.
- **Option B:** clone into the WSL home folder, for example `~/projects/ide-turn-alerts-for-claude-code`. Everything runs in Linux.

Clone: `git clone https://github.com/agoloviznin-provectus/ide-turn-alerts-for-claude-code.git`. The repo's `.gitattributes` keeps LF line endings. Set `git config --global core.autocrlf input` anyway.

## How to load the plugin under test

- Claude Code in a terminal (WSL or Windows): `claude --plugin-dir <repo folder>` loads the plugin for that session only.
- The VS Code panel: add the repo folder as a local marketplace (`/plugin marketplace add <repo folder>`) and install `ide-turn-alerts` from it, in the same place the panel runs (Windows for A, WSL for B). Remove it again at the end and tell the author what you removed.
- After a change to the hook, start a new panel session or reload the window.

## Rules

- Python 3.9+ standard library only. PowerShell is the only extra tool on Windows.
- macOS and Linux behaviour do not change. All tests stay green: run `python3 -m unittest discover -s tests` in WSL before the first change (baseline) and after each change. On native Windows, run the same with `py.exe -3` from the repo folder on `/mnt/c` (option A).
- Add tests for each Windows or WSL branch with the existing seams: `IDE_TURN_ALERTS_PLATFORM`, fake tools on the test `PATH` and `IDE_TURN_ALERTS_SYSTEM_DIRS`.
- Keep the 0.4.0 hardening: OS tools by full path, private state folder, no symlink writes, click links only for the schemes in `EDITORS`, reply text off by default and passed on stdin. The spec's table lists how each maps to Windows.
- The README section "What it touches" must list every new command, file and setting. The skill library refuses a plugin with hooks without it.
- No home folder paths, user names or client names in tracked files. `tests/test_plugin.py` checks this.
- Git: work on a branch (`feat/windows-support` or `feat/wsl-support`), Conventional Commits that explain why. Ask the author before every `git push`. Never push to `main`.
- Build the thinnest version that passes the acceptance criteria, one criterion at a time. Stop after each live check and let the author do the click or look at the screen; the author tells you what happened.
- If the same fix fails twice, stop and say so. Do not try a third time.
- Mark what you have not checked live as **(unverified)**.

## Not on this machine

- Sharing to the Provectus skill library: the zip is built on the author's Mac (`scripts/library-zip.sh` needs files that are not in git). Do not try to build or share it here.
- GitHub issues #4 and #5 are not part of this work unless the author says so. Linux support is already merged (see the top of this file).

## When you finish

Write a short note back to the Mac session in the pull request description, or in `docs/windows-status.md` if there is no pull request yet:

- branch and last commit;
- which acceptance criteria passed live, which only in unit tests, which failed;
- what is still unverified, and open questions for the author;
- anything you installed or changed on the machine (plugins, shortcuts, settings), and whether you removed it.
