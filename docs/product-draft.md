# Product description draft for `/awos:product`

Written 5 Dec 2026, revised the same day with the author's decisions (audience, success, scope of 1.0, how old code goes through AWOS). Follows `.awos/templates/product-definition-template.md`, so `/awos:product` can take it almost as is.

## How to use

1. Run on Opus: `/awos:product` and paste the text of the block below as the argument. `/awos:product` writes `context/product/product-definition.md` and asks only about what is still open (marked `[TO SET]`).
2. Then `/awos:architecture` (it reads the code and adopts the current stack) and `/awos:hire`.
3. Then the existing code goes through AWOS, see "Old code through AWOS" at the end.

```text
Product: ide-turn-alerts for Claude Code. Existing product, version 0.5.1 (beta) on macOS and Linux; this definition covers the road to 1.0.

1.1 Vision and purpose
A developer who starts a long task in Claude Code and switches to other work should know the moment Claude finishes or needs an answer, and get back to that exact session in one click. No idle waiting, no checking windows by hand, no data leaving the machine.

Problem today: the Claude Code panel in VS Code, Cursor and Antigravity has no alert of its own. The most upvoted related requests in the Claude Code issue tracker are about this (#8985, #57230, #29928). Anthropic closed the Windows notification requests as "not planned". Plain terminals other than iTerm2, Ghostty and kitty have the same gap.

1.2 Target audience
First: the author's colleagues in a consulting team, who use Claude Code in editor panels on macOS, Linux and Windows, installed through the company's internal skill library. Later: any Claude Code user, through a public marketplace and the public GitHub repository.

1.3 Personas (fictional)
- "Mira, the solution engineer": runs Claude Code in the VS Code panel in five to seven windows, one per client or task. While Claude works for minutes, she writes in Slack or reviews documents. Goal: come back the moment Claude stops, to the right window. Frustration: she finds out ten minutes later that Claude asked a question at minute two.
- "Tomas, the Linux developer": works on Ubuntu with GNOME in Cursor or VS Code, often with a second monitor. Goal: an alert that respects "I am looking at it" and does not spam. Frustration: tools that need manual setup per machine or show alerts while he looks at the editor.
- "Priya, the Windows developer": uses the VS Code panel on Windows 11, sometimes through WSL. Goal: the same alerts her macOS colleagues have. Frustration: nothing alerts on Windows today.

1.4 Success metrics
- Coverage: alerts work on macOS, Linux (GNOME) and Windows 11 in the VS Code, Cursor and Antigravity panels, each checked live on a real machine before release.
- Precision: no alert while the user looks at the editor that runs the session; no missed alert when the user is away; one alert per session at a time.
- Setup: one setup command per machine; after it, alerts work with no manual step (log out and in once on GNOME is accepted).
- Adoption: [TO SET: number of colleagues using it, and by which date].
- Trust: nothing leaves the machine; no private data in the repository; reply text in the alert is off by default.

2.1 Core features
- "Claude finished (2m)" alert after a turn of 10 s or more, with the project folder name.
- "Claude needs you" alert when Claude asks for a permission or a question.
- Silent when the user already looks at the editor that runs the session.
- One alert per session: a new one replaces the old one; the next prompt removes it.
- Click on the alert opens that session in the editor window that holds it.
- One setup command that checks the machine, installs the small native helper if needed, posts a test alert and says READY or NOT READY with the next step.
- Settings by environment variable: turn off, change the minimum turn length, show the first line of the reply.

2.2 User journey
The user installs the plugin from the library and runs the setup command once. They give Claude a task in the editor panel and switch to another app. When the turn ends after 10 s or more, an alert shows within about 3 s. They click it; the editor comes to the front with that session open. They send the next prompt; the alert disappears. If they look at the editor when the turn ends, nothing shows.

3.1 In scope for 1.0
- macOS (14 or newer) and Linux (GNOME on Wayland and X11): as in 0.5.1, plus fixes from live checks.
- Windows 11, native: VS Code panel first, then Cursor and Antigravity; Windows Terminal with an alert (click focuses the terminal if possible).
- The editor panels of VS Code, Cursor and Antigravity; Claude Code in the editor's own terminal with an alert (click opens the folder).
- Release through the internal skill library; public release prepared but not required for 1.0.

3.2 Out of scope (non-goals) for 1.0
- JetBrains IDEs, WSL, KDE and other Linux desktops: next after 1.0.
- Progress and ETA for long tasks: later, in this plugin.
- Phone push: an idea, not planned (Remote Control already pushes for its sessions).
- Hosts that already alert on their own: iTerm2, Ghostty, kitty, Warp, the Claude desktop app, Orca.
- Neovim, Emacs, Zed; remote SSH and dev containers.

Constraints (for architecture, not for this document): Python 3.9+ standard library only, plus one small native helper per OS (a Swift app on macOS, a GNOME Shell extension on Linux, PowerShell on Windows). OS tools by full path, private state folder, reply text passed on stdin.
```

## Old code through AWOS (author's decision, 5 Dec 2026)

AWOS 1.7.0 has no import command for existing code. `/awos:architecture` adopts the existing stack from the code (AWOS README). For the features, we write retro specs and verify them against the code:

1. `/awos:spec` for each existing feature, as it works in 0.5.1. Proposed list:
   - Alert when a long turn ends, and "needs you" (both OSes).
   - "Are you looking" check (macOS front app; GNOME extension; X11).
   - Click opens the session in the right window.
   - One alert per session: replace and remove.
   - Setup command (macOS and Linux).
   - Settings and privacy (turn off, minimum length, reply text, stay on screen).
2. `/awos:verify` on each spec: it checks the acceptance criteria against the code. Gaps become fix tasks or known limits.
3. Then new work as normal specs: Windows first (`docs/windows-spec.md` is the input).

The spec agent reads the code itself (its codebase lane), so each retro spec needs only the topic, for example `/awos:spec Existing feature, 0.5.1: alert when a long turn ends`.

Sources: `README.md` (state table, features, limits), `docs/backlog.md` (order, issue numbers, market check), AWOS 1.7.0 command files in `.awos/commands/`.
