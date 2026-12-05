# Product description draft for `/awos:product`

Written 5 Dec 2026. Paste the text in the block as the argument of `/awos:product` (run it on Opus). Not yet confirmed by the author: the "Who" and "Success" parts. "Free plugin" and "consulting team" are unverified (see `LICENSE` and the author's decision on release).

```text
/awos:product

Product: ide-turn-alerts for Claude Code, a free plugin (beta, version 0.5.1) that shows a desktop notification when Claude Code finishes a long turn or needs the user's answer. A click on the notification opens that exact session.

Problem: the Claude Code panel in VS Code, Cursor and Antigravity has no alert of its own. A developer who works in another window while Claude runs does not see when it stops, so Claude waits idle. The most upvoted related requests in the Claude Code issue tracker are about this (#8985, #57230, #29928). Anthropic closed the Windows notification requests as "not planned". Plain terminals other than iTerm2, Ghostty and kitty have the same gap.

Who: developers who use Claude Code inside an editor extension or a plain terminal, and who switch to other work during long turns. First users: the author's colleagues in a consulting team; later, any Claude Code user through the Provectus skill library and a public marketplace (unverified: public release is not decided).

What it does today:
- macOS and Linux (GNOME tested): a banner "Claude finished (2m)" after a turn of 10 s or more, and "Claude needs you" on a permission or question.
- No banner when the user already looks at the editor that runs the session.
- One banner per session; the next prompt removes it; a click opens the session in the right editor window.
- Nothing leaves the machine; the hook reads no transcript; the reply text is off by default.

Where it must work next, in this order: Windows (VS Code panel and terminals), JetBrains IDEs, WSL, other Linux desktops and terminals. Later: progress and ETA for long tasks.

Success (to confirm with the author): the alert works on macOS, Linux and Windows without manual setup beyond one setup command; no false alerts while the user looks at the editor; no private data in the repository or on the network. Adoption numbers are not set yet.

Not in scope: hosts that already alert on their own (iTerm2, Ghostty, kitty, Warp, the Claude desktop app, Orca); phone push (an optional idea, not planned); Neovim, Emacs, Zed.

Constraints: Python 3.9+ standard library only, plus one small native helper per OS (a Swift app on macOS, a GNOME Shell extension on Linux, PowerShell on Windows). Every OS tool is called by full path; the private state folder is not shared.
```

Sources: `README.md` (state table, features, limits), `docs/backlog.md` (order, issue numbers, market check).
