# CCNotify

A small native macOS app (about 100 lines of Swift, no window) that posts the turn-alerts banners under its own name, "Claude Code Notify". It is optional: without it, the hook uses `terminal-notifier` if installed, then `osascript`.

What it adds:

- One banner per Claude session: posting again with the same `--id` replaces the previous banner.
- A click, or the **Open** button, opens `--url` (the session link `vscode://anthropic.claude-code/open?session=<id>&windowId=<n>`) or, without a URL, `--folder` in VS Code. This works after the app has quit: macOS starts it again for the click.

## Build and install

```bash
ccnotify/build.sh --install
```

It needs `swiftc` (Xcode Command Line Tools: `xcode-select --install`). The script builds `CCNotify.app`, signs it ad hoc for this Mac only, and copies it to `~/Applications/CCNotify.app`, where the hook looks for it. The built app is not kept in git.

If a post returns exit 2, allow "Claude Code Notify" in **System Settings › Notifications**. Set its style to **Alerts** if the banner should stay on screen until you act.

## Usage

```bash
~/Applications/CCNotify.app/Contents/MacOS/ccnotify post --id <id> [--title <text>] [--body <text>] [--folder <path>] [--url <url>] [--sound off]
```

- `--id` is required; `--folder` or `--url` (or both) is required. `--url` wins on click.
- Exit codes: 0 posted, 2 notifications not allowed, 3 post failed, 64 bad arguments.

## Limits

- `--folder` opens VS Code from `/Applications/Visual Studio Code.app` only.
- Bundle id `com.provectus.turn-alerts.ccnotify`; macOS 14 or newer.
