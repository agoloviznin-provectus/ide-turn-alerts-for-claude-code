# Backlog

Status: 5 Dec 2026, after 0.5.0 (Linux support, PR #6). Ordered by value. Each item names its "done when", so it can become a spec or an issue.

Why this order: a market check on 5 Dec 2026 (sources at the end). Where people run Claude Code, the alert "Claude finished / needs you" is missing in the editor extension panel (VS Code and its forks), in JetBrains IDEs, on Windows and WSL, and in most terminals that are not iTerm2, Ghostty, kitty or Warp. Anthropic closed the Windows notification requests as "not planned". The most upvoted issues about this in `anthropics/claude-code` are about the VS Code panel (#8985, #57230, #29928).

## Now: finish 0.5.0 (Linux)

1. **Cursor and Antigravity on Linux, live. Done 5 Dec 2026** (Cursor 3.33 `.deb`, Antigravity IDE 2.9 Snap, GNOME 50; the next-prompt removal was checked in VS Code only). Found while preparing: Cursor 3.x runs as `/usr/share/cursor/grokbuild` (fixed: `grokbuild` maps to Cursor), and Antigravity 1.23 on Linux registers `antigravity://`, not `antigravity-ide://` (fixed: on Linux the scheme comes from the editor's `resources/app/product.json`, checked against `LINUX_SCHEMES`). Done when: in both editors, from the Claude Code panel, a long turn gives a notification, a click opens the session, the next prompt removes it, and the GNOME extension recognises the window (no notification while it is in front).
2. **macOS check of 0.5.x. Done 5 Dec 2026** (macOS 27.3, plugin 0.5.1 from the clone, CCNotify 1.5, VS Code 2.1.337 extension, Claude Code in Auto mode). Steps: [macos-check-handover.md](macos-check-handover.md). 70 unit tests pass on the Mac. Results of the checks in the handover:

   | # | Check | Result | How it was checked |
   | --- | --- | --- | --- |
   | 1 | Turn of 10 s or more, another app in front | Pass | Live in the VS Code panel: `Claude finished (26s)` through CCNotify, about 3 s after the turn |
   | 2 | Click on the banner | Pass | Live: VS Code came to the front and opened that session's tab. With two windows open (session in window A, window B last active) the click brought window A forward and left B unchanged, so the `windowId` routing works |
   | 3 | Editor in front | Pass | Live: no banner |
   | 4 | Turn shorter than 10 s | Pass | Live: no banner |
   | 5 | `Claude needs you` | Pass, hook only | The hook was driven with a permission event; Auto mode gives no real prompt in the panel |
   | 6 | The next prompt removes the banner | Pass | Live: `remove` right after the prompt, twice |
   | 7 | Dropped alert does not block the next one (`undo_dedupe`) | Pass, hook only | The installed hook was driven with two turns 3.9 s apart |
   | 8 | Prompt within the 3 s delay drops the alert (0.5.1) | Pass, hook only | The installed hook was driven; a control turn without a new prompt gave the banner |

   Not checked: a real permission prompt (needs a manual-permission session), iTerm2 and the desktop app (they alert on their own).
3. **Antigravity scheme on macOS. Done 5 Dec 2026, no code change.** Antigravity IDE 2.9.0 on macOS (bundle id `com.google.antigravity-ide`) registers only `antigravity-ide://` (`Info.plist` and `product.json`); macOS has no handler for `antigravity://` (LaunchServices: none). `EDITORS` and CCNotify's `allowedSchemes` already use `antigravity-ide`, so they match. Not checked: a banner click into Antigravity on a Mac (the hook sets the right link; the live click was done on Linux only), and older Antigravity 1.x builds on macOS.

4. **Review findings in 0.5.0 code. Done 5 Dec 2026** (see the outcome at the end of review-handover.md). Two possible bugs (dedupe is recorded before the "are you looking" check; a possible race around `SIGUSR1` in `deliver_dbus`) and a few README and test fixes, in [review-handover.md](review-handover.md). Done when: each point there is fixed or marked as not a problem.
5. **Second review of the merged 0.5.0 code. Done 5 Dec 2026** (0.5.1): an editor updated while it runs (`/proc/<pid>/exe` ends in ` (deleted)`) is still recognised; an editor started for a click is not killed after 10 s; a signal after a click no longer loses it; the next prompt also closes notifications of an older plugin version; a prompt sent within the 3 s delay drops the alert; a click on a notification without a link opens nothing. Each has a test that fails without the fix.

## Next

Handovers: [windows-handover.md](windows-handover.md) (Windows machine), [mac-open-items-handover.md](mac-open-items-handover.md) (what waits for the Mac).

### 1. Windows: the VS Code panel and terminals

The largest group: Windows is the main work OS of about half of professional developers, WSL of about 17% (Stack Overflow 2025). Nothing alerts there today. Plan: [windows-spec.md](windows-spec.md), handover: [windows-handover.md](windows-handover.md). Extend the spec to plain Claude Code in Windows Terminal (banner; click focuses the terminal window if it can be done).

Done when: the acceptance criteria of `windows-spec.md` pass on Windows 11, with VS Code and one terminal.

### 2. JetBrains IDEs

The JetBrains plugin (more than 5 million downloads) runs `claude` in the IDE's terminal, which gets no alert. The plugin's hooks run there as usual, so the work is: tell the surface (the JetBrains terminal sets `TERMINAL_EMULATOR=JetBrains-JediTerm`; unverified for all versions), the "are you looking" check (the IDE is the app in front: macOS bundle ids `com.jetbrains.*`, Linux window class `jetbrains-*`), and a click that brings that IDE project window to the front (macOS: activate the app; Linux: the GNOME extension, see item 6; a JetBrains URL scheme is not checked yet).

Done when: in IntelliJ IDEA and PyCharm on macOS and Linux, a long turn in the IDE terminal gives a notification, none while the IDE is in front, and a click brings the right project window forward. Watch `anthropics/claude-code#101164` (an official JetBrains chat panel); if it ships, it may bring its own alerts.

### 3. WSL

Hooks run in Linux, but the notification must show on Windows. Build on the Windows item: from WSL, post through Windows (for example `powershell.exe` interop) and open the session link on the Windows side. Done when: Claude Code in WSL, used from VS Code (Remote WSL) on Windows, gives a Windows notification and a click opens the session.

### 4. Linux terminals and KDE

- Plain terminals (gnome-terminal, Konsole, WezTerm, Alacritty, the VS Code integrated terminal) get a banner without a click today. A click could bring the terminal window to the front.
- KDE Plasma: the D-Bus notification part should work as is (not checked). "Are you looking" and window focus need a KDE way (KWin scripting over D-Bus).

Done when: on GNOME a click focuses the terminal that runs the session; on KDE Plasma 6 the notification, click and removal are checked live.

## Improvements to what exists

5. **Remove `Claude needs you` right after the answer**, not at the end of the turn. Find the hook event that follows the answer to a question or a permission (for example `PostToolUse` for `AskUserQuestion`, or the newer Notification types `agent_needs_input` / `agent_completed`; check the hooks docs first). Done when: after you answer, the banner is gone within a few seconds.
6. **"Are you looking" per window, not per app.** Today another window of the same editor in front also silences the alert. On macOS the front window title (Accessibility permission) or on GNOME the extension could tell whether the front editor window holds the session's folder. On GNOME this means the extension also returns the title of editor windows (still nothing for other apps). The same extension method could activate a window by process id, for the clicks in items 2 and 4.
7. **Publish the GNOME extension on extensions.gnome.org.** Then it installs from a dialog without logging out, and GNOME version updates reach users without a plugin update. Done when: the extension is approved, and setup offers that install path.
8. **Learn from similar projects.** `777genius/agent-notifications` (cross-platform, click to focus, updated Dec 2026) is the closest. Check its approach to Windows, JetBrains and window focus before building items 1, 2 and 4.

## Later or on request

- **Remote SSH and dev containers** (VS Code Remote, JetBrains Gateway): the notification has to reach the local machine, for example through a terminal escape sequence (`terminalSequence` in a hook) or the local side of the editor. Real need, but harder; Ghostty, kitty and iTerm2 over SSH already work.
- **Progress and ETA for long tasks** (from the README "Planned" list).
- Neovim, Emacs, Zed: niche, and Zed terminal threads already alert with `terminal_bell`.
- **Phone push (an optional second channel).** Today everything stays on the workstation: the plugin posts only a desktop notification, nothing goes to a phone. Anthropic's Remote Control already sends official push for sessions started with it, and ntfy/Telegram hook projects exist, so this is not the first thing to build. If wanted: an opt-in `IDE_TURN_ALERTS_PHONE` setting that also sends `Claude finished` / `Claude needs you` to an ntfy topic (or a Telegram bot), only when you are away (no input for N minutes, or the screen is locked), so it does not ping the phone while you sit at the desk. Done when: with the setting on and the screen locked, a long turn and a question both reach the phone within seconds, and nothing is sent while you are at the machine. Check first: what Remote Control push already covers, so the plugin does not duplicate it.

## Not planned

Hosts that already alert on their own, where the plugin stays silent: iTerm2, Ghostty, kitty, Warp, the Claude desktop app, Orca, cmux.

## Sources (checked 5 Dec 2026)

- Claude Code docs: terminal notifications <https://code.claude.com/docs/en/terminal-config>, `preferredNotifChannel` <https://code.claude.com/docs/en/settings-reference#preferrednotifchannel>, Notification hook <https://code.claude.com/docs/en/hooks#notification>, VS Code <https://code.claude.com/docs/en/vs-code>, JetBrains <https://code.claude.com/docs/en/jetbrains>, desktop app <https://code.claude.com/docs/en/desktop>, Remote Control push <https://code.claude.com/docs/en/remote-control#mobile-push-notifications>
- Issues in `anthropics/claude-code`: #8985, #57230, #29928 (VS Code panel), #6091 (IDE alerts), #1288 (sound), #67220 and #60220 (Windows, closed "not planned"), #95593 and #107473 (desktop app on Windows), #101164 (JetBrains chat panel)
- Surveys: Stack Overflow 2025 <https://survey.stackoverflow.co/2025/technology>, Stack Overflow 2026 <https://survey.stackoverflow.co/2026/ai>, JetBrains 2026 <https://blog.jetbrains.com/research/2026/08/18/ai-coding-agent-adoption-2026/>
- JetBrains plugin data: <https://plugins.jetbrains.com/api/plugins/27310>
- Similar projects on GitHub: PeonPing/peon-ping, 777genius/agent-notifications, mylee04/code-notify, dazuiba/CCNotify, soulee-dev/claude-code-notify-powershell
