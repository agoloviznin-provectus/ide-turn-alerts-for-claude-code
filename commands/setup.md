---
description: Check this Mac or Linux desktop for ide-turn-alerts (on a Mac, install the CCNotify banner app; on GNOME with Wayland, a small GNOME Shell extension) and post a test notification
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/ccnotify/setup.sh")
---

# ide-turn-alerts setup

Run this command with the Bash tool, with a timeout of 300000 ms (the first build and the macOS permission question can take a few minutes). On Linux it runs `linux/setup.sh`, which builds nothing; on GNOME with Wayland it installs a small GNOME Shell extension for this user, which starts after the next login:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/ccnotify/setup.sh"
```

Then tell the user the result in one or two short lines, in the user's language:

- The last line starts with `READY`: setup is done; give the one next step from that line.
- The last line starts with `NOT READY`: give the reason and the exact next step from that line. Do not try other fixes.

If macOS shows a question about notifications for "Claude Code Notify" while the command runs, tell the user to click **Allow**. Lines that start with `note` are hints for the user; mention them briefly. If a `note` line says to log out and back in, say so clearly: that step is needed once for the GNOME extension.
