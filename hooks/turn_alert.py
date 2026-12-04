#!/usr/bin/env python3
"""End-of-turn and needs-you alerts for Claude Code surfaces without a native one (the Claude Code
extension panel in VS Code, Cursor or Antigravity).

Runs as a plugin hook: python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/turn_alert.py" <Event>
Events:
  UserPromptSubmit  records when the turn started and removes this session's last banner.
  Stop              removes this session's last banner, then "Claude finished (<duration>)" after a turn of
                    at least IDE_TURN_ALERTS_MIN_S seconds (30).
  Notification      "Claude needs you" at once, for a permission prompt or a question.
Reads the hook JSON on stdin, prints nothing, always exits 0.

Policy:
- No alert where the host notifies on its own (iTerm2, Ghostty, Kitty, the desktop app),
  unless IDE_TURN_ALERTS_FORCE=1. Headless and SSH runs get no alert.
- A detached child posts the alert IDE_TURN_ALERTS_DELAY_S seconds later (3) and skips it when the user is
  looking at the surface by then (macOS: the front app; Linux X11: the active window title).
- One notification per session, replaced not stacked (id turn-<session>).
- A click opens that session in the editor that runs it (VS Code, Cursor, Antigravity; found by the
  macOS bundle id the editor passes to its child processes): a deep link with the windowId of the
  editor window that holds it (the editor otherwise sends the link to its last active window).
  Elsewhere: the folder.
- IDE_TURN_ALERTS=off turns the hook off. The banner shows the reply text only with IDE_TURN_ALERTS_BODY=on.
  Nothing is read from the transcript.

Channels on macOS: the CCNotify app (see ccnotify/), then terminal-notifier, then osascript
(osascript cannot open the session on click). Linux: notify-send. The hook runs no other command.

Python 3.9+ standard library only.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

APP = "ide-turn-alerts"
NEEDS_YOU = frozenset(("permission_prompt", "agent_needs_input", "elicitation_dialog", "elicitation_url_dialog"))
SID_RE = re.compile(r"[^A-Za-z0-9_-]")
KEEP_S = 7 * 86400          # turn records older than this are pruned
DEDUPE_S = 5.0              # the same kind of alert for one session within this window posts once
MIN_S, DELAY_S = 30.0, 3.0  # defaults for IDE_TURN_ALERTS_MIN_S and IDE_TURN_ALERTS_DELAY_S
BODY_MAX = 120
CMD_TIMEOUT_S = 3
NOTIFY_TIMEOUT_S = 10
WINDOW_RE = re.compile(r"/window(\d+)/exthost/")   # VS Code logs: <logs>/<start>/window<id>/exthost/...
BUNDLE_RE = re.compile(r'bundleID="([^"]+)"')      # in `lsappinfo info -only bundleid` output
# Surfaces where Claude Code or the app already posts its own alert.
NATIVE_ALERT = frozenset(("desktop", "iterm2", "ghostty", "kitty"))
# Editors built on VS Code that run the Claude Code extension: macOS bundle id -> the app's URL scheme.
EDITORS = {
    "com.microsoft.VSCode": "vscode",
    "com.microsoft.VSCodeInsiders": "vscode-insiders",
    "com.todesktop.230313mzl4w4u92": "cursor",
    "com.google.antigravity-ide": "antigravity-ide",
}
VSCODE_SURFACES = ("vscode-panel", "vscode-terminal")
# macOS bundle ids per surface, for the "is the user looking at it" check. For the editor surfaces
# the alert names its editor; this list is the fallback when the editor is unknown.
FRONT_APPS = {
    "vscode-panel": tuple(EDITORS),
    "vscode-terminal": tuple(EDITORS),
    "apple-terminal": ("com.apple.Terminal",),
    "warp": ("dev.warp.Warp-Stable", "dev.warp.Warp"),
}
# Linux (X11): a word of the active window title per surface.
FRONT_TITLES = {"vscode-panel": "Visual Studio Code", "vscode-terminal": "Visual Studio Code"}


def warn(msg):
    sys.stderr.write("%s: %s\n" % (APP, msg))


def out(argv, env, timeout=CMD_TIMEOUT_S):
    """stdout of a short read-only command, or "" when it is missing or fails."""
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


SYSTEM_DIRS = "/usr/bin:/bin:/usr/sbin:/sbin"
SYSTEM_TOOLS = {"lsappinfo", "ps", "lsof", "osascript", "notify-send"}   # part of the OS: never taken from PATH first


def tool(name, env):
    """Full path of a command. OS tools come from the system folders first, so a program with the same
    name earlier in PATH cannot stand in for them; other tools (terminal-notifier, xdotool) come from PATH."""
    system = env.get("IDE_TURN_ALERTS_SYSTEM_DIRS") or SYSTEM_DIRS     # IDE_TURN_ALERTS_SYSTEM_DIRS: test seam
    user = env.get("PATH") or ""
    path = system + os.pathsep + user if name in SYSTEM_TOOLS else user + os.pathsep + system
    return shutil.which(name, path=path)


# ---------------------------------------------------------------- state

def state_root(env):
    """The state folder, or None when there is no safe one (the hook then stays silent).
    Fallback when the home one cannot be created: a per-user folder in the system temp folder. That
    folder is shared with other users, so it is used only if it is a real folder (no symlink), owned by
    this user and closed to others (mode 0700)."""
    root = env.get("IDE_TURN_ALERTS_HOME") or os.path.join(env.get("HOME") or os.path.expanduser("~"), ".cache", APP)
    root = os.path.abspath(os.path.expanduser(root))
    try:
        os.makedirs(os.path.join(root, "turns"), mode=0o700, exist_ok=True)
        return root
    except OSError:
        pass
    uid = os.getuid() if hasattr(os, "getuid") else 0
    root = os.path.join(tempfile.gettempdir(), "%s-%d" % (APP, uid))
    try:
        for d in (root, os.path.join(root, "turns")):   # one by one: makedirs sets the mode only on the last
            os.makedirs(d, mode=0o700, exist_ok=True)
    except OSError:
        return None
    return root if all(private_dir(d, uid) for d in (root, os.path.join(root, "turns"))) else None


def private_dir(path, uid):
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_uid == uid and not st.st_mode & 0o077


def safe_id(value):
    return SID_RE.sub("", str(value or ""))[:64]


def read_rec(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            rec = json.load(f)
        return rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        return {}


def write_rec(path, rec):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(rec, f)
    os.replace(tmp, path)


def prune(turns, now):
    try:
        names = os.listdir(turns)
    except OSError:
        return
    for name in names:
        path = os.path.join(turns, name)
        try:
            if now - os.path.getmtime(path) > KEEP_S:
                os.unlink(path)
        except OSError:
            pass


# ---------------------------------------------------------------- text

def fmt_dur(seconds):
    s = int(round(max(0.0, seconds)))
    if s < 60:
        return "%ds" % s
    m = int(round(s / 60.0))
    if m < 60:
        return "%dm" % m
    h, m = divmod(m, 60)
    return "%dh" % h if m == 0 else "%dh %dm" % (h, m)


def env_float(env, key, default):
    try:
        return float(env.get(key, default))
    except (TypeError, ValueError):
        return default


def first_line(text, limit=BODY_MAX):
    """The first non-empty line, cut at a word boundary with an ellipsis when it is too long."""
    for line in str(text or "").splitlines():
        line = " ".join(line.split())
        if line:
            if len(line) <= limit:
                return line
            cut = line[:limit - 1].rsplit(" ", 1)[0] if " " in line[:limit - 1] else line[:limit - 1]
            return cut.rstrip(" ,;:.") + "…"
    return ""


# ---------------------------------------------------------------- surface and presence

def surface(env):
    ep = env.get("CLAUDE_CODE_ENTRYPOINT", "")
    if ep.startswith("sdk") or env.get("CLAUDE_CODE_SESSION_ATTENDED") == "0":
        return "headless"
    if env.get("SSH_CONNECTION") or env.get("SSH_TTY"):
        return "ssh"
    if ep == "claude-vscode":
        return "vscode-panel"
    if ep.startswith("claude-desktop") or ep == "local-agent":
        return "desktop"
    if env.get("KITTY_WINDOW_ID"):
        return "kitty"
    if env.get("LC_TERMINAL") == "iTerm2":
        return "iterm2"
    term = env.get("TERM_PROGRAM", "")
    return {"iTerm.app": "iterm2", "ghostty": "ghostty", "Apple_Terminal": "apple-terminal",
            "vscode": "vscode-terminal", "WarpTerminal": "warp"}.get(term, "unknown")


def editor(env):
    """The bundle id of the editor that runs this session, when it is one of EDITORS, else None.
    macOS gives every app it starts __CFBundleIdentifier, and the editor's child processes keep it."""
    bid = env.get("__CFBundleIdentifier", "")
    return bid if bid in EDITORS else None


def present(env, sf, platform, apps=None):
    """Is the user looking at this surface? True / False, or None when it cannot be told.
    apps: the bundle ids that count as this surface (default FRONT_APPS[sf])."""
    apps = apps or FRONT_APPS.get(sf)
    if platform == "darwin" and apps:
        exe = tool("lsappinfo", env)
        asn = out([exe, "front"], env).strip() if exe else ""
        m = BUNDLE_RE.search(out([exe, "info", "-only", "bundleid", asn], env)) if asn else None
        return (m.group(1) in apps) if m else None
    if platform.startswith("linux") and sf in FRONT_TITLES:
        exe = tool("xdotool", env)
        if not exe or not env.get("DISPLAY"):
            return None
        title = out([exe, "getactivewindow", "getwindowname"], env)
        return FRONT_TITLES[sf].lower() in title.lower() if title else None
    return None


def vscode_window_id(pid, env, levels=4):
    """The id of the editor window whose extension host started this Claude session, or None.
    The extension host keeps its log files open under .../window<id>/exthost/, so lsof on the
    hook's ancestors (hook -> claude -> extension host) finds the id. macOS and Linux."""
    ps, lsof = tool("ps", env), tool("lsof", env)
    if not ps or not lsof:
        return None
    for _ in range(levels):
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            return None
        if pid <= 1:
            return None
        m = WINDOW_RE.search(out([lsof, "-a", "-p", str(pid), "-Fn"], env))
        if m:
            return m.group(1)
        pid = out([ps, "-o", "ppid=", "-p", str(pid)], env).strip()
    return None


# ---------------------------------------------------------------- channels

def find_ccnotify(env):
    """The CCNotify executable: $IDE_TURN_ALERTS_CCNOTIFY (the app or the binary), else ~/Applications."""
    inner = os.path.join("Contents", "MacOS", "ccnotify")
    custom = (env.get("IDE_TURN_ALERTS_CCNOTIFY") or "").strip()
    home = env.get("HOME") or os.path.expanduser("~")
    candidates = [os.path.join(custom, inner) if custom.endswith(".app") else custom] if custom else []
    candidates.append(os.path.join(home, "Applications", "CCNotify.app", inner))
    return next((exe for exe in candidates if os.access(exe, os.X_OK)), None)


def banner_jobs(alert, env, platform):
    """The OS banner as a list of (name, argv, extra_env), best first; the first that works wins."""
    title, body, group, url = alert["title"], alert["body"], alert["group"], alert.get("url")
    jobs = []
    if platform == "darwin":
        cc = find_ccnotify(env)
        if cc:
            argv = [cc, "post", "--id", group, "--title", title, "--body", body, "--folder", alert["folder"]]
            argv += ["--url", url] if url else []
            argv += ["--app", alert["editor"]] if alert.get("editor") else []
            jobs.append(("CCNotify", argv, {}))
        tn = tool("terminal-notifier", env)
        if tn:
            argv = [tn, "-title", title, "-message", body, "-group", group]
            jobs.append(("terminal-notifier", argv + (["-open", url] if url else []), {}))
        osa = tool("osascript", env)
        if osa:
            jobs.append(("osascript", [osa, "-e", "on run argv", "-e",
                                       "display notification (item 2 of argv) with title (item 1 of argv)",
                                       "-e", "end run", title, body], {}))
    elif platform.startswith("linux"):
        ns = tool("notify-send", env)
        if ns:
            extra = {}
            bus = "/run/user/%d/bus" % (os.getuid() if hasattr(os, "getuid") else -1)
            if not env.get("DBUS_SESSION_BUS_ADDRESS") and os.path.exists(bus):
                extra["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + bus
            jobs.append(("notify-send", [ns, "--app-name=" + APP, "--", title, body], extra))
    return jobs


def clear_job(shown, group, env):
    """The command that removes the banner the channel `shown` posted for `group`, or None."""
    if shown == "CCNotify":
        cc = find_ccnotify(env)
        return [cc, "remove", "--id", group] if cc else None
    if shown == "terminal-notifier":
        tn = tool("terminal-notifier", env)
        return [tn, "-remove", group] if tn else None
    return None                                 # osascript and notify-send banners cannot be removed


def run_job(name, argv, extra, env):
    full = dict(env)
    full.update(extra)
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           env=full, timeout=NOTIFY_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        warn("%s timed out" % name)
        return False
    except OSError as e:
        warn("%s could not run (%s)" % (name, e))
        return False
    if r.returncode != 0:
        warn("%s failed with exit %d: %s" % (name, r.returncode, " ".join(r.stderr.decode("utf-8", "replace").split())[:120]))
        return False
    return True


def post(alert, env, platform):
    """Post the alert by the surface policy. Returns the names of the channels that worked."""
    done = []
    if alert["surface"] not in ("headless", "ssh") or alert.get("force"):
        for name, argv, extra in banner_jobs(alert, env, platform):
            if run_job(name, argv, extra, env):
                done.append(name)
                break
    return done


# ---------------------------------------------------------------- the hook

def decide(event, data, env, now=None):
    """The alert to post for this hook event, or None. Writes the turn record as a side effect."""
    now = time.time() if now is None else now
    if (env.get("IDE_TURN_ALERTS") or "").lower() == "off" or data.get("agent_id"):
        return None
    sid = safe_id(data.get("session_id"))
    if not sid:
        return None
    root = state_root(env)
    if not root:
        warn("no safe state folder; skipped")
        return None
    turns = os.path.join(root, "turns")
    rec_path = os.path.join(turns, sid + ".json")
    if event in ("UserPromptSubmit", "Stop") and not data.get("stop_hook_active"):
        clear(turns, sid, env)
    rec = read_rec(rec_path)
    cwd = str(data.get("cwd") or rec.get("cwd") or os.getcwd())
    folder = os.path.basename(cwd.rstrip("/\\")) or cwd

    if event == "UserPromptSubmit":
        rec.update({"prompt_at": now, "cwd": cwd})
        write_rec(rec_path, rec)
        prune(turns, now)
        return None

    if event == "Notification":
        if data.get("notification_type") not in NEEDS_YOU:
            return None
        kind, title = "needs-you", "Claude needs you"
        body = first_line(data.get("message")) or "waiting for your answer"
    elif event == "Stop":
        if data.get("stop_hook_active"):
            return None
        prompt_at = rec.get("prompt_at")
        if not isinstance(prompt_at, (int, float)):
            return None
        dur = now - float(prompt_at)
        if dur < env_float(env, "IDE_TURN_ALERTS_MIN_S", MIN_S):
            return None
        kind, title = "turn", "Claude finished (%s)" % fmt_dur(dur)
        body = first_line(data.get("last_assistant_message")) or "turn over"
    else:
        return None

    sf = surface(env)
    force = (env.get("IDE_TURN_ALERTS_FORCE") or "") not in ("", "0", "off")
    if sf in NATIVE_ALERT and not force:
        return None                             # the host alerts on its own
    if sf in ("headless", "ssh") and not force:
        return None
    if rec.get("last_kind") == kind and now - float(rec.get("last_at") or 0) < DEDUPE_S:
        return None
    rec.update({"last_kind": kind, "last_at": now, "cwd": cwd})
    write_rec(rec_path, rec)
    ed = editor(env) if sf in VSCODE_SURFACES else None
    scheme = EDITORS.get(ed or "", "vscode")
    url = scheme + "://anthropic.claude-code/open?session=" + sid if sf == "vscode-panel" else None
    body_on = (env.get("IDE_TURN_ALERTS_BODY") or "off").lower() in ("on", "1", "yes")   # off by default
    text = folder + ": " + body if body_on else folder
    return {"kind": kind, "title": title, "body": text, "sid": sid,
            "group": "turn-" + sid, "folder": cwd, "url": url, "surface": sf, "force": force,
            "editor": ed, "ppid": os.getppid() if url else None}


def clear(turns, sid, env):
    """Remove the banner this session showed last, if a channel that can remove it posted it.
    The removal runs detached, so the hook stays fast. The marker file is <sid>.shown."""
    marker = os.path.join(turns, sid + ".shown")
    try:
        with open(marker, encoding="utf-8") as f:
            shown = f.read().strip()
        os.unlink(marker)
    except OSError:
        return
    argv = clear_job(shown, "turn-" + sid, env)
    if argv:
        try:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True, close_fds=True, env=env)
        except OSError as e:
            warn("could not remove the last banner (%s)" % e)


def deliver(alert, env, delay=None):
    """Wait, then post unless the user is looking at the surface by now."""
    delay = env_float(env, "IDE_TURN_ALERTS_DELAY_S", DELAY_S) if delay is None else delay
    if delay > 0:
        time.sleep(delay)
    platform = env.get("IDE_TURN_ALERTS_PLATFORM") or sys.platform     # IDE_TURN_ALERTS_PLATFORM: test seam
    apps = (alert["editor"],) if alert.get("editor") else None
    if not alert.get("force") and present(env, alert["surface"], platform, apps) is True:
        return []
    if alert.get("url") and alert.get("ppid"):
        wid = vscode_window_id(alert["ppid"], env)
        if wid:                                 # route the click to the window that holds the session
            alert["url"] += "&windowId=" + wid
    done = post(alert, env, platform)
    shown = next((d for d in done if d in ("CCNotify", "terminal-notifier")), None)
    sid = safe_id(alert.get("sid"))             # sanitised again here, so the path is safe on its own
    root = state_root(env)
    if shown and sid and root:                  # the next prompt or turn end removes this banner
        try:                                    # O_NOFOLLOW: never write through a planted symlink
            fd = os.open(os.path.join(root, "turns", sid + ".shown"),
                         os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(shown)
        except OSError as e:
            warn("could not record the banner (%s)" % e)
    return done


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ)
    try:
        if "--deliver" in argv:                 # the detached child; the alert comes on stdin, not in argv (ps)
            deliver(json.loads(sys.stdin.read()), env)
            return 0
        data = json.loads(sys.stdin.read() or "{}")
        if not isinstance(data, dict):
            return 0
        event = next((a for a in argv if not a.startswith("--")), None) or data.get("hook_event_name")
        alert = decide(event, data, env)
        if not alert:
            return 0
        if "--sync" in argv:
            deliver(alert, env)
            return 0
        child = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--deliver"],
                                 stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True, close_fds=True, env=env)
        child.stdin.write(json.dumps(alert).encode("utf-8"))   # a few hundred bytes: fits the pipe buffer
        child.stdin.close()
    except Exception as exc:  # the alert is optional; never disturb the turn
        warn("skipped: %s" % type(exc).__name__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
