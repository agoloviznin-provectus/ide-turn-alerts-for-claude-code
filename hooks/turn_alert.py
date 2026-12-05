#!/usr/bin/env python3
"""End-of-turn and needs-you alerts for Claude Code surfaces without a native one (the Claude Code
extension panel in VS Code, Cursor or Antigravity).

Runs as a plugin hook: python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/turn_alert.py" <Event>
Events:
  UserPromptSubmit  records when the turn started and removes this session's last banner.
  Stop              removes this session's last banner, then "Claude finished (<duration>)" after a turn of
                    at least IDE_TURN_ALERTS_MIN_S seconds (10).
  Notification      "Claude needs you" at once, for a permission prompt or a question.
Reads the hook JSON on stdin, prints nothing, always exits 0.

Policy:
- No alert where the host notifies on its own (iTerm2, Ghostty, Kitty, the desktop app, Orca),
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
import signal
import socket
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
MIN_S, DELAY_S = 10.0, 3.0  # defaults for IDE_TURN_ALERTS_MIN_S and IDE_TURN_ALERTS_DELAY_S
BODY_MAX = 120
CMD_TIMEOUT_S = 3
NOTIFY_TIMEOUT_S = 10
WINDOW_RE = re.compile(r"/window(\d+)/exthost/")   # VS Code logs: <logs>/<start>/window<id>/exthost/...
BUNDLE_RE = re.compile(r'bundleID="([^"]+)"')      # in `lsappinfo info -only bundleid` output
# Surfaces where Claude Code or the app already posts its own alert.
NATIVE_ALERT = frozenset(("desktop", "orca", "iterm2", "ghostty", "kitty"))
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
# Linux: the executable of the editor's extension host -> the editor (its key in EDITORS).
LINUX_EDITORS = {
    "code": "com.microsoft.VSCode",
    "code-insiders": "com.microsoft.VSCodeInsiders",
    "cursor": "com.todesktop.230313mzl4w4u92",
    "grokbuild": "com.todesktop.230313mzl4w4u92",               # Cursor 3.x ("Grok Build"): /usr/share/cursor/grokbuild
    "antigravity": "com.google.antigravity-ide",                 # Antigravity 1.x (.deb)
    "antigravity-ide": "com.google.antigravity-ide",             # Antigravity IDE 2.x (Snap: .../usr/share/antigravity-ide/)
}
# Linux: the URL schemes a click may open. Each editor names its own in resources/app/product.json
# (urlProtocol): Antigravity on Linux registers antigravity://, not antigravity-ide://.
LINUX_SCHEMES = frozenset(EDITORS.values()) | {"antigravity"}
# Linux (X11): a word of the active window title per surface, and per editor when it is known.
FRONT_TITLES = {"vscode-panel": "Visual Studio Code", "vscode-terminal": "Visual Studio Code"}
EDITOR_TITLES = {
    "com.microsoft.VSCode": "Visual Studio Code",
    "com.microsoft.VSCodeInsiders": "Visual Studio Code",
    "com.todesktop.230313mzl4w4u92": "Cursor",
    "com.google.antigravity-ide": "Antigravity",
}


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
SYSTEM_TOOLS = {"lsappinfo", "ps", "lsof", "osascript", "notify-send", "xdg-open", "xdg-mime"}   # part of the OS: never taken from PATH first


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
    if ep == "orca":
        return "orca"
    if env.get("KITTY_WINDOW_ID"):
        return "kitty"
    if env.get("LC_TERMINAL") == "iTerm2":
        return "iterm2"
    term = env.get("TERM_PROGRAM", "")
    return {"iTerm.app": "iterm2", "ghostty": "ghostty", "Apple_Terminal": "apple-terminal",
            "vscode": "vscode-terminal", "WarpTerminal": "warp"}.get(term, "unknown")


def platform_of(env):
    return env.get("IDE_TURN_ALERTS_PLATFORM") or sys.platform     # IDE_TURN_ALERTS_PLATFORM: test seam


def editor(env, pid=None):
    """The key in EDITORS of the editor that runs this session, else None.
    macOS gives every app it starts __CFBundleIdentifier, and the editor's child processes keep it.
    Linux: the executable of the extension host, an ancestor of the hook (pid: the hook's parent)."""
    if platform_of(env).startswith("linux"):
        return linux_host(pid, env)[0] if pid else None
    bid = env.get("__CFBundleIdentifier", "")
    return bid if bid in EDITORS else None


def linux_host(pid, env, levels=4):
    """(editor key, window id) of the extension host among pid and its ancestors, from /proc.
    The extension host keeps its log files open under .../window<id>/exthost/."""
    return _linux_host(pid, env, levels)[:2]


def linux_scheme(pid, env):
    """Linux: the URL scheme the editor of this session registers (urlProtocol in the product.json next
    to its executable), when it is one of LINUX_SCHEMES, else None."""
    exe = _linux_host(pid, env)[2]
    if not exe:
        return None
    try:
        with open(os.path.join(os.path.dirname(exe), "resources", "app", "product.json"), encoding="utf-8") as f:
            scheme = json.load(f).get("urlProtocol")
    except (OSError, ValueError, AttributeError):
        return None
    return scheme if scheme in LINUX_SCHEMES else None


DELETED = " (deleted)"                   # what /proc/<pid>/exe adds after the executable was replaced


def _linux_host(pid, env, levels=4):
    """(editor key, window id, executable path) for linux_host and linux_scheme."""
    proc = env.get("IDE_TURN_ALERTS_PROC") or "/proc"              # IDE_TURN_ALERTS_PROC: test seam
    ed = exe = None
    for _ in range(levels):
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            break
        if pid <= 1:
            break
        base = os.path.join(proc, str(pid))
        try:
            exe = os.readlink(os.path.join(base, "exe"))
            if exe.endswith(DELETED):           # the editor was updated while it runs; the path holds the new one
                exe = exe[:-len(DELETED)]
            ed = LINUX_EDITORS.get(os.path.basename(exe))
        except OSError:
            ed = exe = None
        if ed:
            fds = os.path.join(base, "fd")
            try:
                names = os.listdir(fds)
            except OSError:
                names = []
            for name in names:
                try:
                    m = WINDOW_RE.search(os.readlink(os.path.join(fds, name)))
                except OSError:
                    continue
                if m:
                    return ed, m.group(1), exe
            return ed, None, exe
        try:
            with open(os.path.join(base, "stat"), encoding="utf-8", errors="replace") as f:
                pid = f.read().rsplit(")", 1)[1].split()[1]     # the command name may hold spaces
        except (OSError, IndexError):
            break
    return ed, None, None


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
        if env.get("WAYLAND_DISPLAY"):          # Wayland tells only the GNOME Shell extension which app is in front
            name = front_editor(env)
            return None if name is None else LINUX_EDITORS.get(name) in (apps or FRONT_APPS[sf])
        exe = tool("xdotool", env)
        if not exe or not env.get("DISPLAY"):
            return None
        word = EDITOR_TITLES.get((apps or ("",))[0]) or FRONT_TITLES[sf]
        title = out([exe, "getactivewindow", "getwindowname"], env)
        return word.lower() in title.lower() if title else None
    return None


GNOME_EXT_PATH = "/org/gnome/Shell/Extensions/IdeTurnAlerts"
GNOME_EXT_IFACE = "org.gnome.Shell.Extensions.IdeTurnAlerts"


def front_editor(env):
    """Linux, GNOME on Wayland: the editor in front ("code", "code-insiders", "cursor", "antigravity"), "" for
    any other app or a locked screen, or None when the extension in linux/gnome-extension is not running."""
    try:
        bus = Bus(env, timeout=1.0)
        try:
            name, = bus.call("org.gnome.Shell", GNOME_EXT_PATH, GNOME_EXT_IFACE, "FrontEditor", "", [], "s")
        finally:
            bus.close()
    except (OSError, ValueError, IndexError):
        return None
    return name if isinstance(name, str) else None


def vscode_window_id(pid, env, levels=4):
    """The id of the editor window whose extension host started this Claude session, or None.
    The extension host keeps its log files open under .../window<id>/exthost/, so lsof on the
    hook's ancestors (hook -> claude -> extension host) finds the id. Linux reads /proc instead."""
    if platform_of(env).startswith("linux"):
        return linux_host(pid, env, levels)[1]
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


# ---------------------------------------------------------------- Linux: desktop notifications over D-Bus
# A minimal D-Bus client (standard library only) for org.freedesktop.Notifications. Why not notify-send
# or gdbus: GNOME sends the click (ActionInvoked) and NotificationClosed only to the connection that
# posted the notification, so the poster has to stay connected and listen; and Ubuntu's AppArmor profile
# for notify-send lets it only post (no click, and `notify-send --wait` hangs for good).

NOTIFY_DEST = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
WAIT_S = 14400.0            # default for IDE_TURN_ALERTS_WAIT_S (4 h): how long the poster waits for a click


def _pad(buf, n):
    buf.extend(b"\0" * (-len(buf) % n))


class _Out(object):
    """Marshals D-Bus values (little endian) for the few signatures this hook sends."""
    def __init__(self):
        self.buf = bytearray()

    def put(self, sig, value):
        b = self.buf
        if sig in ("s", "o", "g"):
            raw = value.encode("utf-8")
            if sig == "g":
                b.append(len(raw))
            else:
                _pad(b, 4)
                b.extend(len(raw).to_bytes(4, "little"))
            b.extend(raw + b"\0")
        elif sig == "y":
            b.append(value)
        elif sig in ("u", "i"):
            _pad(b, 4)
            b.extend(int(value).to_bytes(4, "little", signed=(sig == "i")))
        elif sig == "v":                        # value: (signature, value)
            self.put("g", value[0])
            self.put(value[0], value[1])
        elif sig == "as":
            self._array(4, value, lambda item: self.put("s", item))
        elif sig == "a{sv}":
            self._array(8, sorted(value.items()), lambda kv: (_pad(b, 8), self.put("s", kv[0]), self.put("v", kv[1])))
        elif sig == "a(yv)":
            self._array(8, value, lambda kv: (_pad(b, 8), self.put("y", kv[0]), self.put("v", kv[1])))
        else:
            raise ValueError(sig)

    def _array(self, align, items, put_item):
        _pad(self.buf, 4)
        at = len(self.buf)
        self.buf.extend(b"\0\0\0\0")
        _pad(self.buf, align)
        start = len(self.buf)
        for item in items:
            put_item(item)
        self.buf[at:at + 4] = (len(self.buf) - start).to_bytes(4, "little")


class _In(object):
    """Reads the basic types of an incoming message body or header."""
    def __init__(self, data, order):
        self.data, self.pos, self.order = data, 0, order

    def align(self, n):
        self.pos += -self.pos % n

    def get(self, sig):
        d = self.data
        if sig in ("s", "o"):
            self.align(4)
            n = int.from_bytes(d[self.pos:self.pos + 4], self.order)
            v = d[self.pos + 4:self.pos + 4 + n].decode("utf-8", "replace")
            self.pos += 5 + n
            return v
        if sig == "g":
            n = d[self.pos]
            v = d[self.pos + 1:self.pos + 1 + n].decode("ascii", "replace")
            self.pos += 2 + n
            return v
        if sig == "y":
            self.pos += 1
            return d[self.pos - 1]
        if sig in ("u", "i"):
            self.align(4)
            self.pos += 4
            return int.from_bytes(d[self.pos - 4:self.pos], self.order, signed=(sig == "i"))
        if sig == "as":
            end = self.get("u") + self.pos
            items = []
            while self.pos < end:
                items.append(self.get("s"))
            return items
        raise ValueError(sig)


def bus_path(env):
    """The unix socket of the session bus: DBUS_SESSION_BUS_ADDRESS, else /run/user/<uid>/bus."""
    for part in (env.get("DBUS_SESSION_BUS_ADDRESS") or "").split(";"):
        if part.startswith("unix:"):
            opts = dict(kv.split("=", 1) for kv in part[5:].split(",") if "=" in kv)
            if opts.get("path"):
                return opts["path"]
            if opts.get("abstract"):
                return "\0" + opts["abstract"]
    uid = os.getuid() if hasattr(os, "getuid") else -1
    path = "/run/user/%d/bus" % uid
    return path if os.path.exists(path) else None


class Bus(object):
    """One connection to the session bus."""
    def __init__(self, env, timeout=CMD_TIMEOUT_S):
        path = bus_path(env)
        if not path:
            raise OSError("no session bus")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)
        self.rbuf = b""
        self.serial = 0
        self.pending = []                       # signals that came while waiting for a reply
        uid = str(os.getuid()).encode("ascii").hex()
        self.sock.sendall(b"\0AUTH EXTERNAL " + uid.encode("ascii") + b"\r\n")
        if not self._line().startswith(b"OK "):
            raise OSError("D-Bus authentication refused")
        self.sock.sendall(b"BEGIN\r\n")
        self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "Hello", "", [])

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _recv(self, n):
        while len(self.rbuf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise OSError("D-Bus connection closed")
            self.rbuf += chunk
        data, self.rbuf = self.rbuf[:n], self.rbuf[n:]
        return data

    def _line(self):
        while b"\r\n" not in self.rbuf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise OSError("D-Bus connection closed")
            self.rbuf += chunk
        line, self.rbuf = self.rbuf.split(b"\r\n", 1)
        return line

    def send(self, dest, path, iface, member, sig, args):
        """Send a method call; returns its serial."""
        self.serial += 1
        body = _Out()
        for s, a in zip(_split_sig(sig), args):
            body.put(s, a)
        fields = [(1, ("o", path)), (2, ("s", iface)), (3, ("s", member)), (6, ("s", dest))]
        if sig:
            fields.append((8, ("g", sig)))
        head = _Out()
        head.buf.extend(b"l\x01\x00\x01")
        head.buf.extend(len(body.buf).to_bytes(4, "little") + self.serial.to_bytes(4, "little"))
        head.put("a(yv)", fields)
        _pad(head.buf, 8)
        self.sock.sendall(bytes(head.buf + body.buf))
        return self.serial

    def recv(self):
        """The next message as (type, header fields {code: value}, body reader)."""
        fixed = self._recv(16)
        order = "little" if fixed[0:1] == b"l" else "big"
        body_len = int.from_bytes(fixed[4:8], order)
        fields_len = int.from_bytes(fixed[12:16], order)
        rest = self._recv(fields_len + (-(16 + fields_len) % 8) + body_len)
        head = _In(fixed + rest[:fields_len], order)
        head.pos = 16
        fields = {"serial": int.from_bytes(fixed[8:12], order)}
        while head.pos < 16 + fields_len:
            head.align(8)
            code, s = head.get("y"), head.get("g")
            fields[code] = head.get(s)
        return fixed[1], fields, _In(rest[len(rest) - body_len:], order)

    def call(self, dest, path, iface, member, sig, args, reply_sig=""):
        """A method call; returns the reply body values for reply_sig. Signals that come first are kept."""
        serial = self.send(dest, path, iface, member, sig, args)
        while True:
            kind, fields, body = self.recv()
            if fields.get(5) != serial:
                if kind == 4:
                    self.pending.append((fields, body))
                continue
            if kind == 3:
                raise OSError("D-Bus error: %s" % fields.get(4))
            return [body.get(s) for s in _split_sig(reply_sig)]

    def signal(self):
        """The next signal as (member, body reader)."""
        while True:
            if self.pending:
                fields, body = self.pending.pop(0)
            else:
                kind, fields, body = self.recv()
                if kind != 4:
                    continue
            if fields.get(2) == NOTIFY_DEST:
                return fields.get(3), body


def _split_sig(sig):
    """Top-level types of a signature, for the ones this hook sends."""
    out, i = [], 0
    while i < len(sig):
        if sig.startswith("a{sv}", i):
            out.append("a{sv}")
            i += 5
        elif sig.startswith("a(yv)", i):
            out.append("a(yv)")
            i += 5
        elif sig[i] == "a":
            out.append(sig[i:i + 2])
            i += 2
        else:
            out.append(sig[i])
            i += 1
    return out


def markup_escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def dbus_notify(env, title, body, url=None, stay=False):
    """Post a notification. Returns (bus, id); the bus stays open for wait_click.
    stay: critical urgency, which GNOME keeps on screen until it is clicked or closed."""
    bus = Bus(env)
    try:
        bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch", "s",
                 ["type='signal',interface='%s',path='%s'" % (NOTIFY_DEST, NOTIFY_PATH)])
        caps, = bus.call(NOTIFY_DEST, NOTIFY_PATH, NOTIFY_DEST, "GetCapabilities", "", [], "as")
        if "body-markup" in caps:               # the reply text is plain text, not markup
            body = markup_escape(body)
        actions = ["default", "Open"] if url and "actions" in caps else []
        hints = {"urgency": ("y", 2 if stay else 1)}
        nid, = bus.call(NOTIFY_DEST, NOTIFY_PATH, NOTIFY_DEST, "Notify", "susssasa{sv}i",
                        [APP, 0, "", title, body, actions, hints, -1], "u")
    except Exception:
        bus.close()
        raise
    return bus, nid


class CloseRequested(Exception):
    """SIGUSR1 or SIGTERM: the next prompt, the end of the turn or a newer notification wants this one closed."""


def ignore_close():
    for sig in (signal.SIGUSR1, signal.SIGTERM):
        signal.signal(sig, signal.SIG_IGN)


def _close_requested(signum, frame):
    ignore_close()                              # once: a second signal must not interrupt the clean-up
    raise CloseRequested()


def close_notification(bus, nid):
    """Close notification nid on the connection that posted it (GNOME allows no other)."""
    try:
        ignore_close()
        bus.sock.settimeout(CMD_TIMEOUT_S)
        bus.call(NOTIFY_DEST, NOTIFY_PATH, NOTIFY_DEST, "CloseNotification", "u", [nid])
    except (OSError, ValueError, IndexError):
        pass


def wait_click(bus, nid, limit_s):
    """Wait until notification nid is clicked, closed, or the time is up. Returns (clicked, activation token).
    The token (GNOME sends it just before the click) lets the opened editor take the focus on Wayland.
    On SIGUSR1 or SIGTERM, and when the time is up, it closes the notification: GNOME lets only the
    connection that posted a notification close it, so no one else could remove it later (see stop_waiter)."""
    deadline = time.monotonic() + limit_s        # monotonic, like the socket timeout: a suspend pauses both
    token = None
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise CloseRequested()
            bus.sock.settimeout(left)
            member, body = bus.signal()
            if body.get("u") != nid:
                continue
            if member == "ActivationToken":
                token = body.get("s")
            elif member == "ActionInvoked":
                return body.get("s") in ("default", "Open"), token
            elif member == "NotificationClosed":
                return False, None
    except (CloseRequested, socket.timeout):    # asked to remove it, or the time is up
        close_notification(bus, nid)
        return False, None
    except (OSError, ValueError, IndexError):  # timeout, the bus went away, or a message we cannot read
        return False, None
    finally:
        bus.close()


def stop_waiter(pid, env):
    """Ask the process that waits on a notification (pid from <sid>.shown) to close it and exit.
    Only a process of this hook (any installed version: the plugin path holds the version) in --deliver
    mode, of this user, gets the signal, so a reused pid is left alone."""
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            args = f.read().split(b"\0")
        me = os.path.basename(__file__).encode()
        if not any(os.path.basename(a) == me for a in args) or b"--deliver" not in args:
            return False
        if hasattr(os, "getuid") and os.stat("/proc/%d" % pid).st_uid != os.getuid():
            return False
        os.kill(pid, signal.SIGUSR1)
        return True
    except (OSError, ValueError):
        return False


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
            jobs.append(("notify-send", [ns, "--app-name=" + APP, "--", title, markup_escape(body)], extra))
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


def spawn_job(name, argv, extra, env):
    """Start argv detached and do not wait: when the editor is not running, this process is the editor."""
    full = dict(env)
    full.update(extra)
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True, env=full)
    except OSError as e:
        warn("%s failed (%s)" % (name, e))
        return False
    return True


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
    prev = {"kind": rec.get("last_kind"), "at": rec.get("last_at")}
    rec.update({"last_kind": kind, "last_at": now, "cwd": cwd})
    write_rec(rec_path, rec)
    ed = editor(env, os.getppid()) if sf in VSCODE_SURFACES else None
    scheme = EDITORS.get(ed or "", "vscode")
    window = exe = None
    if ed and platform_of(env).startswith("linux"):
        scheme = linux_scheme(os.getppid(), env) or scheme
        # Looked up now: the hook's parent is gone by the time the alert is delivered (a few seconds later).
        _, window, exe = _linux_host(os.getppid(), env)
    url = scheme + "://anthropic.claude-code/open?session=" + sid if sf == "vscode-panel" else None
    body_on = (env.get("IDE_TURN_ALERTS_BODY") or "off").lower() in ("on", "1", "yes")   # off by default
    text = folder + ": " + body if body_on else folder
    return {"kind": kind, "title": title, "body": text, "sid": sid,
            "group": "turn-" + sid, "folder": cwd, "url": url, "surface": sf, "force": force,
            "editor": ed, "ppid": os.getppid() if url else None, "window": window, "exe": exe,
            "at": now, "prev": prev}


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
    if shown.startswith("dbus:"):              # Linux: the process that posted it closes it (see wait_click)
        if shown[5:].isdigit() and int(shown[5:]) > 1:
            stop_waiter(int(shown[5:]), env)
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
    if newer_prompt(alert, env):                # you sent the next prompt while we waited
        return []
    platform = platform_of(env)
    apps = (alert["editor"],) if alert.get("editor") else None
    if not alert.get("force") and present(env, alert["surface"], platform, apps) is True:
        undo_dedupe(alert, env)                 # nothing was shown, so the next alert of this kind may be
        return []
    if alert.get("url") and alert.get("ppid"):
        wid = alert.get("window") or vscode_window_id(alert["ppid"], env)
        if wid:                                 # route the click to the window that holds the session
            alert["url"] += "&windowId=" + wid
        if platform.startswith("linux") and not alert.get("exe"):
            alert["exe"] = _linux_host(alert["ppid"], env)[2]   # for editors whose link handler cannot take a link
    if platform.startswith("linux") and (alert["surface"] not in ("headless", "ssh") or alert.get("force")):
        done = deliver_dbus(alert, env)
        if done is not None:
            return done
    done = post(alert, env, platform)
    shown = next((d for d in done if d in ("CCNotify", "terminal-notifier")), None)
    if shown:
        record_shown(alert, shown, env)
    return done


def newer_prompt(alert, env):
    """Did a prompt of this session start after the alert was decided?"""
    sid = safe_id(alert.get("sid"))
    root = state_root(env)
    if not sid or not root or not isinstance(alert.get("at"), (int, float)):
        return False
    prompt_at = read_rec(os.path.join(root, "turns", sid + ".json")).get("prompt_at")
    return isinstance(prompt_at, (int, float)) and prompt_at > alert["at"]


def undo_dedupe(alert, env):
    """decide() counted this alert as shown; it was dropped, so give the previous values back, unless a
    newer alert has already replaced them."""
    sid = safe_id(alert.get("sid"))
    root = state_root(env)
    prev = alert.get("prev")
    if not sid or not root or not isinstance(prev, dict):
        return
    path = os.path.join(root, "turns", sid + ".json")
    rec = read_rec(path)
    if rec.get("last_at") != alert.get("at"):
        return
    for key, old in (("last_kind", prev.get("kind")), ("last_at", prev.get("at"))):
        if old is None:
            rec.pop(key, None)
        else:
            rec[key] = old
    write_rec(path, rec)


def record_shown(alert, shown, env):
    """Write <sid>.shown, so the next prompt or turn end removes this banner."""
    sid = safe_id(alert.get("sid"))             # sanitised again here, so the path is safe on its own
    root = state_root(env)
    if not sid or not root:
        return
    try:                                        # O_NOFOLLOW: never write through a planted symlink
        fd = os.open(os.path.join(root, "turns", sid + ".shown"),
                     os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(shown)
    except OSError as e:
        warn("could not record the banner (%s)" % e)


def deliver_dbus(alert, env):
    """Linux: post over D-Bus, then wait for a click (at most IDE_TURN_ALERTS_WAIT_S) and open the session.
    None when the session bus cannot be used (the caller falls back to notify-send)."""
    sid = safe_id(alert.get("sid"))
    root = state_root(env)
    if sid and root:                            # one notification per session: close the last one first
        clear(os.path.join(root, "turns"), sid, env)
    url = alert.get("url")
    for sig in (signal.SIGUSR1, signal.SIGTERM):
        signal.signal(sig, _close_requested)
    mode = (env.get("IDE_TURN_ALERTS_STAY") or "all").lower()           # all (default), needs-you, off
    stay = mode == "all" or (mode == "needs-you" and alert.get("kind") == "needs-you")
    try:
        bus, nid = dbus_notify(env, alert["title"], alert["body"], url, stay)
    except (OSError, ValueError, IndexError) as e:
        warn("D-Bus notification failed (%s)" % e)
        return None
    mine = "dbus:%d" % os.getpid()
    try:
        record_shown(alert, mine, env)          # this process waits, and closes it on request
        clicked, token = wait_click(bus, nid, env_float(env, "IDE_TURN_ALERTS_WAIT_S", WAIT_S))
    except CloseRequested:                      # the signal came after the post, before wait_click began
        close_notification(bus, nid)
        bus.close()
        clicked, token = False, None
    finally:
        ignore_close()                          # from here on a signal must not lose the click
        forget_shown(sid, root, mine)           # this pid can be reused once we exit
    if clicked and url:
        open_url(url, token, env, alert.get("exe"))
    return ["dbus"]


def forget_shown(sid, root, mine):
    """Remove <sid>.shown if it still names this process, so a later pid with the same number is never signalled."""
    if not sid or not root:
        return
    marker = os.path.join(root, "turns", sid + ".shown")
    try:
        with open(marker, encoding="utf-8") as f:
            if f.read().strip() != mine:
                return
        os.unlink(marker)
    except OSError:
        pass


def handler_takes_link(scheme, env):
    """Does the desktop entry that handles this URL scheme pass the link with --open-url? VS Code's own
    entries do (code --open-url %U). The community Antigravity Snap lists the scheme on its main entry
    (antigravity-ide %F), so the link arrives as a file name and opens a new empty window. True when it
    cannot be told, so the usual xdg-open path stays the default."""
    mime = tool("xdg-mime", env)
    entry = out([mime, "query", "default", "x-scheme-handler/" + scheme], env).strip() if mime else ""
    if not entry or "/" in entry:
        return True
    home = env.get("HOME") or os.path.expanduser("~")
    dirs = [env.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")]
    dirs += (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    dirs.append("/var/lib/snapd/desktop")
    for d in dirs:
        try:
            with open(os.path.join(d, "applications", entry), encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith("Exec="):
                        return "--open-url" in line
        except OSError:
            continue
    return True


def open_url(url, token, env, exe=None):
    """Open a session link, only for the editor URL schemes (LINUX_SCHEMES). Normally xdg-open does it.
    When the editor's own handler would not take the link (handler_takes_link), run the editor itself
    with --open-url, as VS Code's handler does: the running editor receives the link and opens the session."""
    scheme = url.split("://", 1)[0]
    if scheme not in LINUX_SCHEMES:
        return False
    # The click's activation token lets the editor take the focus: XDG_ACTIVATION_TOKEN for Wayland
    # windows, DESKTOP_STARTUP_ID for X11 (XWayland) windows; GNOME accepts the same token for both.
    extra = {"XDG_ACTIVATION_TOKEN": token, "DESKTOP_STARTUP_ID": token} if token else {}
    if (exe and os.path.isabs(exe) and LINUX_EDITORS.get(os.path.basename(exe)) and os.access(exe, os.X_OK)
            and not handler_takes_link(scheme, env)):
        # Not the extension host's own variables (VSCODE_*, ELECTRON_*): with them the editor starts as a
        # second, separate instance instead of handing the link to the running one.
        clean = {k: v for k, v in env.items() if not k.startswith(("VSCODE_", "ELECTRON_"))}
        return spawn_job("editor", [exe, "--no-sandbox", "--open-url", url], extra, clean)
    xdg = tool("xdg-open", env)
    if not xdg:
        warn("xdg-open is missing; cannot open the session")
        return False
    return run_job("xdg-open", [xdg, url], extra, env)


def selftest(env):
    """Post a test notification over the session bus. Prints one line; exit 0 when it was posted."""
    try:
        bus, nid = dbus_notify(env, "ide-turn-alerts is ready", "This is a test notification.")
        bus.close()
    except (OSError, ValueError, IndexError) as e:
        print("failed: %s" % e)
        return 1
    print("posted (id %d)" % nid)
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ)
    try:
        if "--deliver" in argv:                 # the detached child; the alert comes on stdin, not in argv (ps)
            deliver(json.loads(sys.stdin.read()), env)
            return 0
        if "--selftest" in argv:                # /ide-turn-alerts:setup on Linux: post a test notification
            return selftest(env)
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
