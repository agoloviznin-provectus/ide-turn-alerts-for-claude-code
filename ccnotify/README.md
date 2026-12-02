# CCNotify

A small native macOS app (about 100 lines of Swift, no window) that posts the ide-turn-alerts banners under its own name, "Claude Code Notify". It is optional: without it, the hook uses `terminal-notifier` if installed, then `osascript`.

What it adds:

- One banner per Claude session: posting again with the same `--id` replaces the previous banner.
- A click, or the **Open** button, opens `--url` (the session link, for example `vscode://anthropic.claude-code/open?session=<id>&windowId=<n>`) or, without a URL, `--folder` in the editor with bundle id `--app` (default VS Code). This works after the app has quit: macOS starts it again for the click.
- `remove --id <id>` removes that banner from Notification Center. The hook uses it on your next prompt.

## Build and install

In Claude Code, run `/ide-turn-alerts:setup`. It checks the Mac, runs `ccnotify/build.sh --install` and posts a test banner. By hand:

```bash
ccnotify/build.sh --install
```

It needs `swiftc` (Xcode Command Line Tools: `xcode-select --install`). The script builds `CCNotify.app` in a temporary folder, signs it ad hoc for this Mac only, copies it to `~/Applications/CCNotify.app`, where the hook looks for it, and removes the temporary folder. macOS then knows one copy of the app, and Notification settings show one "Claude Code Notify" entry.

If a post returns exit 2, allow "Claude Code Notify" in **System Settings › Notifications**. Set its style to **Alerts** if the banner should stay on screen until you act.

## Usage

```bash
~/Applications/CCNotify.app/Contents/MacOS/ccnotify post --id <id> [--title <text>] [--body <text>] [--folder <path>] [--url <url>] [--app <bundle id>] [--sound off]
~/Applications/CCNotify.app/Contents/MacOS/ccnotify remove --id <id>
```

- `--id` is required; `--folder` or `--url` (or both) is required. `--url` wins on click.
- Exit codes: 0 done, 2 notifications not allowed, 3 post failed, 64 bad arguments.

## Limits

- A rebuilt app with a new bundle id is a new app for macOS: allow it again in **System Settings › Notifications**.
- Two "Claude Code Notify" entries in Notification settings come from an older build with another bundle id (for example from the long-task-progress plugin). Allow the one that is off; the other one stays until macOS forgets the deleted app.
- Bundle id `com.provectus.turn-alerts.ccnotify` (the plugin's old name; kept so that macOS keeps the notification permission); macOS 14 or newer.
