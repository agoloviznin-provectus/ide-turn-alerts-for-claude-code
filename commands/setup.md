---
description: Check this Mac for ide-turn-alerts and install the CCNotify banner app
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/ccnotify/setup.sh")
---

# ide-turn-alerts setup

Run this command with the Bash tool, with a timeout of 300000 ms (the first build and the macOS permission question can take a few minutes):

```bash
bash "${CLAUDE_PLUGIN_ROOT}/ccnotify/setup.sh"
```

Then tell the user the result in one or two short lines, in the user's language:

- The last line starts with `READY`: setup is done; give the one next step from that line.
- The last line starts with `NOT READY`: give the reason and the exact next step from that line. Do not try other fixes.

If macOS shows a question about notifications for "Claude Code Notify" while the command runs, tell the user to click **Allow**.
