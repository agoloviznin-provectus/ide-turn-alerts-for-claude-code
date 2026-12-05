"""Tests for hooks/turn_alert.py (end-of-turn and needs-you alerts).

Run: python3 -m unittest discover -s tests -v
Hook inputs are synthetic and follow the fields in the Claude Code hooks reference (Stop,
Notification, UserPromptSubmit). Notifiers, lsappinfo, lsof and ps are fakes on PATH; nothing is
posted for real.
"""
import json
import os
import shutil
import signal
import statistics
import subprocess
import sys
import socket
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
HOOK = os.path.join(REPO, "hooks", "turn_alert.py")
sys.path.insert(0, os.path.dirname(HOOK))
import turn_alert as ta  # noqa: E402  (its D-Bus marshalling builds the fake server's replies)

FAKE = """#!{exe}
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({{"name": os.path.basename(sys.argv[0]), "argv": sys.argv[1:],
                        "msg": os.environ.get("IDE_TURN_ALERTS_MESSAGE"), "kind": os.environ.get("IDE_TURN_ALERTS_KIND"),
                        "token": os.environ.get("XDG_ACTIVATION_TOKEN"),
                        "vscode_env": sorted(k for k in os.environ if k.startswith(("VSCODE_", "ELECTRON_")))}}) + "\\n")
sys.exit(int(os.environ.get("FAKE_EXIT_" + os.path.basename(sys.argv[0]).replace("-", "_"), "0")))
"""
LSAPPINFO = """#!{exe}
import os, sys
if sys.argv[1] == "front":
    print("ASN:0x0-0x3d2dd2a:")
else:   # the real multi-line output of lsappinfo info -only bundleid
    print('[ NULL ]  ASN:0x0-0x3d2dd2a: (in front) \\n    bundleID="%s"\\n    bundle path=[ NULL ] ' % os.environ.get("FRONT_BUNDLE", "com.google.Chrome"))
"""
# lsof of the extension host: FAKE_WINDOW set -> a VS Code window log path; ps: every parent is 1
LSOF = """#!{exe}
import os
w = os.environ.get("FAKE_WINDOW")
if w:
    print("p42\\nn/home/u/.config/Code/logs/20261202T094209/window%s/exthost/exthost.log" % w)
"""
PS = """#!{exe}
print("    1")
"""
XDOTOOL = """#!{exe}
import os
print(os.environ.get("FAKE_TITLE", "Firefox"))
"""


class FakeNotifyBus(object):
    """A session bus with only org.freedesktop.Notifications, on a unix socket, in a thread.
    after: what follows Notify: "click" (ActivationToken + ActionInvoked), "close" or "" (nothing)."""
    def __init__(self, path, caps=("actions", "body", "body-markup"), after="click"):
        self.caps, self.after, self.calls, self.nid = list(caps), after, [], 6
        self.owner, self.closed = {}, []                 # notification id -> posting connection; ids really closed
        self.front = None                               # the GNOME extension's answer; None: not installed
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(path)
        self.srv.listen(8)
        threading.Thread(target=self.serve, daemon=True).start()

    def close(self):
        self.srv.close()

    def serve(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(conn,), daemon=True).start()

    def handle(self, conn):
        bus = ta.Bus.__new__(ta.Bus)           # reuse the reader on the server side of the socket
        bus.sock, bus.rbuf, bus.serial, bus.pending = conn, b"", 100, []
        conn.settimeout(10)
        try:
            while True:
                line = bus._line()
                if line.lstrip(b"\0").startswith(b"AUTH EXTERNAL "):
                    conn.sendall(b"OK 0123456789abcdef0123456789abcdef\r\n")
                elif line == b"BEGIN":
                    break
            while True:
                kind, fields, body = bus.recv()
                member = fields.get(3)
                args = []
                if member == "Notify":
                    args = [body.get(s) for s in ("s", "u", "s", "s", "s", "as")]
                    raw = body.data[body.pos:]          # hints a{sv}: urgency is the byte after "urgency\0" + "\1y\0"
                    at = raw.find(b"urgency\x00")
                    args.append(raw[at + 11] if at >= 0 else None)
                elif member == "CloseNotification":
                    args = [body.get("u")]
                self.calls.append((member, args))
                reply = {"Hello": ("s", [":1.99"]), "GetCapabilities": ("as", [self.caps])}.get(member, ("", []))
                if member == "Notify":
                    self.nid += 1
                    self.owner[self.nid] = conn
                    reply = ("u", [self.nid])
                if member == "FrontEditor":                     # linux/gnome-extension, on org.gnome.Shell
                    if self.front is None:
                        self.send(conn, 3, [(5, ("u", fields["serial"])), (4, ("s", "org.freedesktop.DBus.Error.UnknownMethod"))], "", [])
                    else:
                        self.send(conn, 2, [(5, ("u", fields["serial"]))], "s", [self.front])
                    continue
                if member == "CloseNotification" and self.owner.get(args[0]) is not conn:
                    # GNOME: only the connection that posted a notification may close it
                    self.send(conn, 3, [(5, ("u", fields["serial"])), (4, ("s", "org.freedesktop.DBus.Error.InvalidArgs"))], "", [])
                    continue
                self.send(conn, 2, [(5, ("u", fields["serial"]))], *reply)
                if member == "CloseNotification":
                    self.closed.append(args[0])
                    self.signal(conn, "NotificationClosed", "uu", [args[0], 3])
                if member == "Notify" and self.after == "click":
                    self.signal(conn, "ActivationToken", "us", [self.nid, "tok-1"])
                    self.signal(conn, "ActionInvoked", "us", [self.nid, "default"])
                elif member == "Notify" and self.after == "close":
                    self.signal(conn, "NotificationClosed", "uu", [self.nid, 2])
        except (OSError, ValueError, IndexError):
            pass
        finally:
            conn.close()

    def signal(self, conn, member, sig, args):
        self.send(conn, 4, [(1, ("o", ta.NOTIFY_PATH)), (2, ("s", ta.NOTIFY_DEST)), (3, ("s", member))], sig, args)

    def send(self, conn, kind, fields, sig, args):
        body = ta._Out()
        for s, a in zip(ta._split_sig(sig), args):
            body.put(s, a)
        if sig:
            fields = fields + [(8, ("g", sig))]
        head = ta._Out()
        head.buf.extend(b"l" + bytes([kind]) + b"\x00\x01")
        head.buf.extend(len(body.buf).to_bytes(4, "little") + (1).to_bytes(4, "little"))
        head.put("a(yv)", fields)
        ta._pad(head.buf, 8)
        conn.sendall(bytes(head.buf + body.buf))


class TestTurnAlert(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ide-turn-alerts-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.state = os.path.join(self.tmp, "state")
        self.fakebin = os.path.join(self.tmp, "fakebin")
        self.fakelog = os.path.join(self.tmp, "notified.jsonl")
        self.cwd = os.path.join(self.tmp, "my-project")
        for d in (self.home, self.state, self.fakebin, self.cwd):
            os.makedirs(d)
        for name in ("osascript", "notify-send", "recorder", "xdg-open"):
            self.fake(os.path.join(self.fakebin, name), FAKE)
        self.fake(os.path.join(self.fakebin, "lsappinfo"), LSAPPINFO)
        self.fake(os.path.join(self.fakebin, "lsof"), LSOF)
        self.fake(os.path.join(self.fakebin, "ps"), PS)
        self.fake(os.path.join(self.fakebin, "xdotool"), XDOTOOL)
        cc = os.path.join(self.home, "Applications", "CCNotify.app", "Contents", "MacOS")
        os.makedirs(cc)
        self.fake(os.path.join(cc, "ccnotify"), FAKE)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("SSH_", "CLAUDE_", "IDE_TURN_ALERTS", "FAKE_"))
                    and k not in ("TERM_PROGRAM", "KITTY_WINDOW_ID", "LC_TERMINAL", "DISPLAY", "WAYLAND_DISPLAY",
                                 "DBUS_SESSION_BUS_ADDRESS", "__CFBundleIdentifier")}
        self.env.update({"HOME": self.home, "IDE_TURN_ALERTS_HOME": self.state, "FAKE_LOG": self.fakelog, "PATH": self.fakebin,
                         "IDE_TURN_ALERTS_SYSTEM_DIRS": self.fakebin,      # the fakes stand in for the OS tools
                         "CLAUDE_CODE_ENTRYPOINT": "claude-vscode", "IDE_TURN_ALERTS_DELAY_S": "0",
                         "IDE_TURN_ALERTS_PLATFORM": "darwin", "FRONT_BUNDLE": "com.google.Chrome",
                         "IDE_TURN_ALERTS_BODY": "on"})        # most tests check the reply text; the default is off

    def fake(self, path, text):
        with open(path, "w") as f:
            f.write(text.format(exe=sys.executable))
        os.chmod(path, 0o755)

    def data(self, event, sid="sess-1", **extra):
        d = {"session_id": sid, "transcript_path": "/t.jsonl", "cwd": self.cwd, "hook_event_name": event,
             "permission_mode": "default"}
        d.update(extra)
        return d

    def run_hook(self, data, env=None, raw=None, sync=True, event=None, allow_stderr=False):
        e = dict(self.env)
        e.update(env or {})
        argv = [sys.executable, "-I", HOOK, event or data.get("hook_event_name")] + (["--sync"] if sync else [])
        r = subprocess.run(argv, input=raw if raw is not None else json.dumps(data), capture_output=True, text=True,
                           env=e, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "", "a turn hook must print nothing")
        if not allow_stderr:
            self.assertEqual(r.stderr, "", "the hook must not fail: " + r.stderr)
        return r.stderr

    def record(self, sid="sess-1", age=90.0, **extra):
        turns = os.path.join(self.state, "turns")
        os.makedirs(turns, exist_ok=True)
        rec = {"prompt_at": time.time() - age, "cwd": self.cwd}
        rec.update(extra)
        with open(os.path.join(turns, sid + ".json"), "w") as f:
            json.dump(rec, f)

    def notified(self):
        if not os.path.exists(self.fakelog):
            return []
        with open(self.fakelog) as f:
            return [json.loads(x) for x in f if x.strip()]

    def stop(self, sid="sess-1", **extra):
        extra.setdefault("last_assistant_message", "All tests pass.\nDetails follow.")
        extra.setdefault("stop_hook_active", False)
        return self.data("Stop", sid=sid, **extra)

    # --- UserPromptSubmit
    def test_prompt_submit_writes_the_record_and_prunes(self):
        turns = os.path.join(self.state, "turns")
        os.makedirs(turns)
        old = os.path.join(turns, "old.json")
        with open(old, "w") as f:
            f.write("{}")
        os.utime(old, (time.time() - 8 * 86400, time.time() - 8 * 86400))
        self.run_hook(self.data("UserPromptSubmit", prompt="run the tests"))
        with open(os.path.join(turns, "sess-1.json")) as f:
            rec = json.load(f)
        self.assertAlmostEqual(rec["prompt_at"], time.time(), delta=5)
        self.assertEqual(rec["cwd"], self.cwd)
        self.assertFalse(os.path.exists(old))
        self.assertEqual(self.notified(), [])

    # --- Stop
    def test_short_turn_is_silent(self):
        self.record(age=5)
        self.run_hook(self.stop())
        self.assertEqual(self.notified(), [])

    def test_no_record_is_silent(self):
        self.run_hook(self.stop())
        self.assertEqual(self.notified(), [])

    def test_long_turn_posts_once_with_the_session_deep_link(self):
        self.record(age=90)
        self.run_hook(self.stop())
        calls = self.notified()
        self.assertEqual([c["name"] for c in calls], ["ccnotify"])
        argv = calls[0]["argv"]
        self.assertEqual(argv[argv.index("--id") + 1], "turn-sess-1")
        self.assertEqual(argv[argv.index("--url") + 1], "vscode://anthropic.claude-code/open?session=sess-1")
        self.assertEqual(argv[argv.index("--folder") + 1], self.cwd)
        self.assertEqual(argv[argv.index("--title") + 1], "Claude finished (2m)")
        self.assertEqual(argv[argv.index("--body") + 1], "my-project: All tests pass.")
        # the same kind again within 5 s posts nothing (Stop followed by a repeat)
        self.run_hook(self.stop())
        self.assertEqual(len(self.notified()), 1)

    def test_deep_link_names_the_vscode_window_that_holds_the_session(self):
        # several VS Code windows: without windowId the link goes to the last active one
        self.record(age=90)
        self.run_hook(self.stop(), env={"FAKE_WINDOW": "7"})
        argv = self.notified()[0]["argv"]
        self.assertEqual(argv[argv.index("--url") + 1],
                         "vscode://anthropic.claude-code/open?session=sess-1&windowId=7")

    def test_vscode_in_front_is_silent_unless_forced(self):
        self.record(age=90)
        self.run_hook(self.stop(), env={"FRONT_BUNDLE": "com.microsoft.VSCode"})
        self.assertEqual(self.notified(), [])
        self.record(sid="sess-2", age=90)
        self.run_hook(self.stop(sid="sess-2"), env={"FRONT_BUNDLE": "com.microsoft.VSCode", "IDE_TURN_ALERTS_FORCE": "1"})
        self.assertEqual(len(self.notified()), 1)      # force skips the presence check

    def test_stop_hook_active_is_silent(self):
        self.record(age=90)
        self.run_hook(self.stop(stop_hook_active=True))
        self.assertEqual(self.notified(), [])

    def test_min_turn_is_configurable(self):
        self.record(age=40)
        self.run_hook(self.stop(), env={"IDE_TURN_ALERTS_MIN_S": "60"})
        self.assertEqual(self.notified(), [])
        self.run_hook(self.stop(), env={"IDE_TURN_ALERTS_MIN_S": "0"})
        self.assertEqual(len(self.notified()), 1)

    def test_long_message_is_cut_at_a_word_with_an_ellipsis(self):
        self.record(age=90)
        words = " ".join("word%d" % i for i in range(40))          # 40 words, about 270 characters
        self.run_hook(self.stop(last_assistant_message="# heading\n\n" + words + "\nsecond line"))
        argv = self.notified()[0]["argv"]
        self.assertTrue(argv[argv.index("--body") + 1].startswith("my-project: # heading"))
        self.record(sid="s2", age=90)
        self.run_hook(self.stop(sid="s2", last_assistant_message=words))
        argv = self.notified()[1]["argv"]
        text = argv[argv.index("--body") + 1].split(": ", 1)[1]
        self.assertLessEqual(len(text), 120)
        self.assertRegex(text, r"word\d+…$")                       # cut after a whole word

    # --- editors built on VS Code
    def test_antigravity_gets_its_own_link_folder_app_and_presence_check(self):
        ag = {"__CFBundleIdentifier": "com.google.antigravity-ide"}
        self.record(age=90)
        self.run_hook(self.stop(), env=dict(ag, FAKE_WINDOW="3"))
        argv = self.notified()[0]["argv"]
        self.assertEqual(argv[argv.index("--url") + 1],
                         "antigravity-ide://anthropic.claude-code/open?session=sess-1&windowId=3")
        self.assertEqual(argv[argv.index("--app") + 1], "com.google.antigravity-ide")
        # Antigravity in front: silent; VS Code in front while the session runs in Antigravity: posts
        self.record(sid="s2", age=90)
        self.run_hook(self.stop(sid="s2"), env=dict(ag, FRONT_BUNDLE="com.google.antigravity-ide"))
        self.assertEqual(len(self.notified()), 1)
        self.record(sid="s3", age=90)
        self.run_hook(self.stop(sid="s3"), env=dict(ag, FRONT_BUNDLE="com.microsoft.VSCode"))
        self.assertEqual(len(self.notified()), 2)

    def test_cursor_link_and_unknown_editor_falls_back_to_vscode(self):
        self.record(age=90)
        self.run_hook(self.stop(), env={"__CFBundleIdentifier": "com.todesktop.230313mzl4w4u92"})
        argv = self.notified()[0]["argv"]
        self.assertTrue(argv[argv.index("--url") + 1].startswith("cursor://anthropic.claude-code/open?session=sess-1"))
        self.record(sid="s2", age=90)
        self.run_hook(self.stop(sid="s2"), env={"__CFBundleIdentifier": "com.example.unknown"})
        argv = self.notified()[1]["argv"]
        self.assertTrue(argv[argv.index("--url") + 1].startswith("vscode://"))
        self.assertNotIn("--app", argv)

    # --- reply text and removing old banners
    def test_shown_marker_path_uses_a_sanitised_id(self):
        alert = {"kind": "turn", "title": "Claude finished (2m)", "body": "my-project",
                 "sid": "../../evil", "group": "turn-x", "folder": self.cwd, "url": None,
                 "surface": "vscode-panel", "force": True, "editor": None, "ppid": None}
        r = subprocess.run([sys.executable, "-I", HOOK, "--deliver"], input=json.dumps(alert),
                           capture_output=True, text=True, env=self.env, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.notified()), 1)
        self.assertTrue(os.path.exists(os.path.join(self.state, "turns", "evil.shown")))
        self.assertFalse(os.path.exists(os.path.join(self.state, "..", "evil.shown")))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.state), "evil.shown")))

    def test_os_tools_come_from_system_folders_before_path(self):
        sysdir = os.path.join(self.tmp, "sys")
        os.makedirs(sysdir)
        for name in ("ps", "terminal-notifier"):
            for d in (self.fakebin, sysdir):
                self.fake(os.path.join(d, name), "")
        sys.path.insert(0, os.path.dirname(HOOK))
        self.addCleanup(sys.path.remove, os.path.dirname(HOOK))
        import turn_alert
        env = {"PATH": self.fakebin, "IDE_TURN_ALERTS_SYSTEM_DIRS": sysdir}
        self.assertEqual(turn_alert.tool("ps", env), os.path.join(sysdir, "ps"))
        self.assertEqual(turn_alert.tool("terminal-notifier", env), os.path.join(self.fakebin, "terminal-notifier"))
        real = turn_alert.tool("ps", {"PATH": self.fakebin})     # no seam: the real system folders
        self.assertIn(os.path.dirname(real), turn_alert.SYSTEM_DIRS.split(":"))

    # --- state folder fallback (issue #1)
    def fallback_env(self):
        blocker = os.path.join(self.tmp, "not-a-folder")
        with open(blocker, "w") as f:
            f.write("x")
        tmpdir = os.path.join(self.tmp, "systmp")
        os.makedirs(tmpdir)
        env = {"IDE_TURN_ALERTS_HOME": os.path.join(blocker, "state"), "TMPDIR": tmpdir}
        return env, os.path.join(tmpdir, "ide-turn-alerts-%d" % os.getuid())

    def test_fallback_is_a_private_per_user_temp_folder(self):
        env, fallback = self.fallback_env()
        self.record(age=90)
        self.run_hook(self.data("UserPromptSubmit"), env=env)
        st = os.stat(fallback)
        self.assertEqual((st.st_uid, st.st_mode & 0o777), (os.getuid(), 0o700))
        self.assertTrue(os.path.exists(os.path.join(fallback, "turns", "sess-1.json")))

    def test_planted_or_open_fallback_is_not_used(self):
        env, fallback = self.fallback_env()
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(os.path.join(elsewhere, "turns"))
        os.symlink(elsewhere, fallback)             # someone planted a link
        err = self.run_hook(self.data("UserPromptSubmit"), env=env, allow_stderr=True)
        self.assertIn("no safe state folder", err)
        self.assertEqual(os.listdir(os.path.join(elsewhere, "turns")), [])
        os.unlink(fallback)
        os.makedirs(os.path.join(fallback, "turns"))
        os.chmod(fallback, 0o777)                   # a folder others can write to
        self.run_hook(self.data("UserPromptSubmit"), env=env, allow_stderr=True)
        self.assertEqual(os.listdir(os.path.join(fallback, "turns")), [])

    def test_shown_marker_does_not_follow_a_planted_link(self):
        victim = os.path.join(self.tmp, "victim.txt")
        with open(victim, "w") as f:
            f.write("keep me")
        os.makedirs(os.path.join(self.state, "turns"), exist_ok=True)
        os.symlink(victim, os.path.join(self.state, "turns", "sess-1.shown"))
        alert = {"kind": "turn", "title": "Claude finished (2m)", "body": "my-project", "sid": "sess-1",
                 "group": "turn-sess-1", "folder": self.cwd, "url": None, "surface": "vscode-panel",
                 "force": True, "editor": None, "ppid": None}
        subprocess.run([sys.executable, "-I", HOOK, "--deliver"], input=json.dumps(alert),
                       capture_output=True, text=True, env=self.env, timeout=20)
        self.assertEqual(len(self.notified()), 1)
        with open(victim) as f:
            self.assertEqual(f.read(), "keep me")

    def test_reply_text_is_off_by_default_and_with_body_off(self):
        del self.env["IDE_TURN_ALERTS_BODY"]
        for sid, env in (("s1", None), ("s2", {"IDE_TURN_ALERTS_BODY": "off"})):
            self.record(sid=sid, age=90)
            self.run_hook(self.stop(sid=sid), env=env)
        for note in self.notified():
            self.assertEqual(note["argv"][note["argv"].index("--body") + 1], "my-project")
        self.assertEqual(len(self.notified()), 2)
        self.assertNotIn("tests pass", json.dumps(self.notified()))

    def test_detached_child_gets_the_alert_on_stdin_not_in_argv(self):
        self.record(age=90)
        self.run_hook(self.stop(), sync=False)
        notes = self.wait_for(1)
        self.assertEqual(len(notes), 1)
        self.assertIn("tests pass", notes[0]["argv"][notes[0]["argv"].index("--body") + 1])
        with open(HOOK, encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn('"--deliver", json.dumps', src)

    def wait_for(self, count):
        deadline = time.monotonic() + 10
        while len(self.notified()) < count and time.monotonic() < deadline:
            time.sleep(0.05)
        return self.notified()

    def test_next_prompt_removes_the_last_banner_once(self):
        self.record(age=90)
        self.run_hook(self.stop())                                   # CCNotify posts
        self.run_hook(self.data("UserPromptSubmit", prompt="next"))
        calls = self.wait_for(2)
        self.assertEqual(calls[1]["argv"], ["remove", "--id", "turn-sess-1"])
        self.run_hook(self.data("UserPromptSubmit", prompt="again"))  # nothing left to remove
        time.sleep(0.5)
        self.assertEqual(len(self.notified()), 2)

    def test_turn_end_removes_a_stale_banner_and_terminal_notifier_too(self):
        self.fake(os.path.join(self.fakebin, "terminal-notifier"), FAKE)
        shutil.rmtree(os.path.join(self.home, "Applications"))      # no CCNotify
        self.run_hook(self.data("Notification", message="Allow Bash?", notification_type="permission_prompt"))
        self.record(age=5)                                           # short turn: no new banner
        self.run_hook(self.stop())
        calls = self.wait_for(2)
        self.assertEqual([c["name"] for c in calls], ["terminal-notifier", "terminal-notifier"])
        self.assertEqual(calls[1]["argv"], ["-remove", "turn-sess-1"])

    # --- Notification
    def test_permission_prompt_posts_at_once(self):
        d = self.data("Notification", message="Claude needs your permission to use Bash", title="Permission needed",
                      notification_type="permission_prompt")
        self.run_hook(d)                                # no record, 0 s into the turn: still posts
        calls = self.notified()
        self.assertEqual(len(calls), 1)
        argv = calls[0]["argv"]
        self.assertEqual(argv[argv.index("--title") + 1], "Claude needs you")
        self.assertEqual(argv[argv.index("--body") + 1], "my-project: Claude needs your permission to use Bash")
        self.assertEqual(argv[argv.index("--id") + 1], "turn-sess-1")

    def test_other_notification_types_are_silent(self):
        for kind in ("idle_prompt", "auth_success", "plugin_notification", "agent_completed"):
            with self.subTest(kind=kind):
                self.run_hook(self.data("Notification", message="x", notification_type=kind))
        self.assertEqual(self.notified(), [])

    # --- channels
    def test_channel_fallback_order_on_macos(self):
        self.record(age=90)
        self.fake(os.path.join(self.fakebin, "terminal-notifier"), FAKE)
        # CCNotify fails (exit 2: notifications not allowed) -> terminal-notifier with the same group and URL
        err = self.run_hook(self.stop(), env={"FAKE_EXIT_ccnotify": "2"}, allow_stderr=True)
        self.assertIn("CCNotify failed with exit 2", err)
        calls = self.notified()
        self.assertEqual([c["name"] for c in calls], ["ccnotify", "terminal-notifier"])
        argv = calls[1]["argv"]
        self.assertEqual(argv[argv.index("-group") + 1], "turn-sess-1")
        self.assertEqual(argv[argv.index("-open") + 1], "vscode://anthropic.claude-code/open?session=sess-1")
        # no CCNotify, no terminal-notifier -> osascript
        shutil.rmtree(os.path.join(self.home, "Applications"))
        os.unlink(os.path.join(self.fakebin, "terminal-notifier"))
        self.record(sid="s2", age=90)
        self.run_hook(self.stop(sid="s2"))
        self.assertEqual(self.notified()[-1]["name"], "osascript")

    # --- Linux
    def linux(self, exe="/usr/share/code-insiders/code-insiders", window="2", **bus):
        """A fake session bus and a fake /proc in which the hook's parent (this test) is the extension host."""
        sockdir = tempfile.mkdtemp(prefix="ita-", dir="/tmp")    # short: unix socket paths are limited to ~100 bytes
        self.addCleanup(shutil.rmtree, sockdir, True)
        self.bus = FakeNotifyBus(os.path.join(sockdir, "bus"), **bus)
        self.addCleanup(self.bus.close)
        proc = os.path.join(self.tmp, "proc", str(os.getpid()))
        os.makedirs(os.path.join(proc, "fd"))
        os.symlink(exe, os.path.join(proc, "exe"))
        os.symlink("/dev/null", os.path.join(proc, "fd", "0"))
        if window:
            os.symlink("/home/u/.config/Code - Insiders/logs/20261205T020552/window%s/exthost/exthost.log" % window,
                       os.path.join(proc, "fd", "41"))
        with open(os.path.join(proc, "stat"), "w") as f:
            f.write("%d (code insiders) S 1 1" % os.getpid())
        return {"IDE_TURN_ALERTS_PLATFORM": "linux", "IDE_TURN_ALERTS_PROC": os.path.join(self.tmp, "proc"),
                "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + os.path.join(sockdir, "bus"), "WAYLAND_DISPLAY": "wayland-0",
                "IDE_TURN_ALERTS_WAIT_S": "5" if bus.get("after", "click") == "click" else "0"}

    def bus_calls(self, member):
        return [args for m, args in self.bus.calls if m == member]

    def test_linux_click_opens_the_session_in_its_editor_window(self):
        env = self.linux()
        self.record(age=90)
        self.run_hook(self.stop(), env=env)
        notify, = self.bus_calls("Notify")
        self.assertEqual(notify, ["ide-turn-alerts", 0, "", "Claude finished (2m)", "my-project: All tests pass.",
                                  ["default", "Open"], 2])
        opened, = [c for c in self.notified() if c["name"] == "xdg-open"]
        self.assertEqual(opened["argv"], ["vscode-insiders://anthropic.claude-code/open?session=sess-1&windowId=2"])
        self.assertEqual(opened["token"], "tok-1")              # lets the editor take the focus on Wayland
        # The poster is gone after the click, so it removed its record: its pid may be reused.
        self.assertFalse(os.path.exists(os.path.join(self.state, "turns", "sess-1.shown")))

    def test_linux_editor_from_the_extension_host_executable(self):
        for exe, scheme in (("/usr/share/code/code", "vscode"), ("/opt/cursor/cursor", "cursor"),
                            ("/usr/share/cursor/grokbuild", "cursor"),
                            ("/usr/share/antigravity/antigravity", "antigravity-ide"),
                            ("/snap/antigravity-ide-snap/21/usr/share/antigravity-ide/antigravity-ide", "antigravity-ide"),
                            ("/usr/bin/other", "vscode")):
            with self.subTest(exe=exe):
                shutil.rmtree(os.path.join(self.tmp, "proc"), True)
                if os.path.exists(self.fakelog):
                    os.unlink(self.fakelog)
                env = self.linux(exe=exe, window=None)
                self.record(age=90)
                self.run_hook(self.stop(), env=env)
                opened, = [c for c in self.notified() if c["name"] == "xdg-open"]
                self.assertEqual(opened["argv"], [scheme + "://anthropic.claude-code/open?session=sess-1"])

    def test_linux_scheme_from_the_editors_product_json(self):
        # Antigravity on Linux registers antigravity://; a scheme outside the list is never used.
        for protocol, scheme in (("antigravity", "antigravity"), ("javascript", "antigravity-ide"), (None, "antigravity-ide")):
            with self.subTest(protocol=protocol):
                shutil.rmtree(os.path.join(self.tmp, "proc"), True)
                if os.path.exists(self.fakelog):
                    os.unlink(self.fakelog)
                app = os.path.join(self.tmp, "ag-%s" % protocol)
                os.makedirs(os.path.join(app, "resources", "app"), exist_ok=True)
                if protocol:
                    with open(os.path.join(app, "resources", "app", "product.json"), "w") as f:
                        json.dump({"urlProtocol": protocol}, f)
                env = self.linux(exe=os.path.join(app, "antigravity"), window="1")
                self.record(age=90)
                self.run_hook(self.stop(), env=env)
                opened, = [c for c in self.notified() if c["name"] == "xdg-open"]
                self.assertEqual(opened["argv"], [scheme + "://anthropic.claude-code/open?session=sess-1&windowId=1"])

    def test_linux_click_runs_the_editor_when_its_link_handler_cannot_take_a_link(self):
        # The community Antigravity Snap lists antigravity-ide:// on its main entry (Exec=... %F), so xdg-open
        # would open a new empty window. The hook runs the editor itself with --open-url instead.
        for exec_line, direct in (("Exec=/snap/bin/antigravity-ide-snap.antigravity-ide %F", True),
                                  ("Exec=/usr/share/antigravity-ide/antigravity-ide --open-url %U", False)):
            with self.subTest(exec_line=exec_line):
                shutil.rmtree(os.path.join(self.tmp, "proc"), True)
                if os.path.exists(self.fakelog):
                    os.unlink(self.fakelog)
                exe = os.path.join(self.tmp, "snap", "antigravity-ide")
                os.makedirs(os.path.dirname(exe), exist_ok=True)
                self.fake(exe, FAKE)
                self.fake(os.path.join(self.fakebin, "xdg-mime"), "#!/bin/sh\necho antigravity-ide.desktop\n")
                apps = os.path.join(self.home, ".local", "share", "applications")
                os.makedirs(apps, exist_ok=True)
                with open(os.path.join(apps, "antigravity-ide.desktop"), "w") as f:
                    f.write("[Desktop Entry]\n%s\nMimeType=x-scheme-handler/antigravity-ide;\n" % exec_line)
                env = self.linux(exe=exe, window="1")
                env.update({"VSCODE_IPC_HOOK": "/run/user/1/vscode.sock", "ELECTRON_RUN_AS_NODE": "1"})   # the extension host's
                self.record(age=90)
                self.run_hook(self.stop(), env=env)
                url = "antigravity-ide://anthropic.claude-code/open?session=sess-1&windowId=1"
                if direct:                              # started detached: it may still be starting
                    self.assertTrue(self.until(lambda: any(c["name"] == "antigravity-ide" for c in self.notified())))
                    opened, = [c for c in self.notified() if c["name"] == "antigravity-ide"]
                    self.assertEqual(opened["argv"], ["--no-sandbox", "--open-url", url])
                    self.assertEqual(opened["token"], "tok-1")
                    self.assertEqual(opened["vscode_env"], [])      # a clean environment, or it starts a new instance
                    self.assertEqual([c for c in self.notified() if c["name"] == "xdg-open"], [])
                else:
                    opened, = [c for c in self.notified() if c["name"] == "xdg-open"]
                    self.assertEqual(opened["argv"], [url])

    def test_linux_window_and_executable_are_found_before_the_parent_exits(self):
        # The hook's parent (a shell) is gone when the alert is delivered a few seconds later, so the
        # alert must already carry the editor window and executable.
        from unittest import mock
        exe = "/snap/antigravity-ide-snap/21/usr/share/antigravity-ide/antigravity-ide"
        env = self.linux(exe=exe, window="3")
        self.record(age=90)
        e = dict(self.env)
        e.update(env)
        with mock.patch.object(os, "getppid", return_value=os.getpid()):
            alert = ta.decide("Stop", self.stop(), e)
        self.assertEqual((alert["window"], alert["exe"]), ("3", exe))
        shutil.rmtree(os.path.join(self.tmp, "proc"))              # the parent has exited
        self.assertEqual(ta.vscode_window_id(alert["ppid"], e), None)
        alert.update(delay=0)
        with mock.patch.dict(os.environ, env):
            ta.deliver(alert, e, delay=0)
        opened, = [c for c in self.notified() if c["name"] == "xdg-open"]
        self.assertTrue(opened["argv"][0].endswith("&windowId=3"))

    def test_linux_editor_updated_while_it_runs_is_still_recognised(self):
        # /proc/<pid>/exe of a replaced executable reads "<path> (deleted)" after an apt upgrade.
        env = self.linux(exe="/usr/share/cursor/grokbuild (deleted)", window="4")
        self.record(age=90)
        self.run_hook(self.stop(), env=env)
        opened, = [c for c in self.notified() if c["name"] == "xdg-open"]
        self.assertEqual(opened["argv"], ["cursor://anthropic.claude-code/open?session=sess-1&windowId=4"])

    def test_linux_editor_started_for_a_click_is_not_waited_for(self):
        # When the editor was closed, the started process is the editor itself and never exits.
        exe = os.path.join(self.tmp, "snap", "antigravity-ide")
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        pidfile = os.path.join(self.tmp, "editor.pid")
        self.fake(exe, "#!/bin/sh\necho $$ > %s\nexec %s 30\n" % (pidfile, shutil.which("sleep")))
        self.fake(os.path.join(self.fakebin, "xdg-mime"), "#!/bin/sh\necho antigravity-ide.desktop\n")
        apps = os.path.join(self.home, ".local", "share", "applications")
        os.makedirs(apps, exist_ok=True)
        with open(os.path.join(apps, "antigravity-ide.desktop"), "w") as f:
            f.write("[Desktop Entry]\nExec=antigravity-ide %F\n")
        e = dict(self.env, PATH=self.fakebin)
        t = time.monotonic()
        self.assertTrue(ta.open_url("antigravity-ide://anthropic.claude-code/open?session=s", None, e, exe))
        self.assertLess(time.monotonic() - t, 3)
        self.assertTrue(self.until(lambda: os.path.exists(pidfile) and os.path.getsize(pidfile)))
        with open(pidfile) as f:
            os.kill(int(f.read()), signal.SIGKILL)   # the "editor" was started on its own and still runs

    def test_a_second_signal_or_one_after_the_click_does_not_lose_the_click(self):
        import signal as sig
        from unittest import mock
        env = self.linux()
        e = dict(self.env)
        e.update(env)
        self.record(age=90)
        alert = ta.decide("Stop", self.stop(), e)
        real_forget = ta.forget_shown

        def forget(*a):                         # a newer alert signals us just after the click
            os.kill(os.getpid(), sig.SIGUSR1)
            os.kill(os.getpid(), sig.SIGUSR1)
            return real_forget(*a)
        old = [sig.getsignal(s) for s in (sig.SIGUSR1, sig.SIGTERM)]
        self.addCleanup(lambda: [sig.signal(s, h) for s, h in zip((sig.SIGUSR1, sig.SIGTERM), old)])
        with mock.patch.object(ta, "forget_shown", side_effect=forget):
            self.assertEqual(ta.deliver_dbus(alert, e), ["dbus"])
        opened, = [c for c in self.notified() if c["name"] == "xdg-open"]
        self.assertIn("session=sess-1", opened["argv"][0])

    def test_a_click_on_a_notification_without_a_link_opens_nothing(self):
        from unittest import mock
        env = self.linux()
        e = dict(self.env)
        e.update(env)
        alert = {"sid": "sess-1", "title": "Claude finished", "body": "b", "url": None, "kind": "finished"}
        with mock.patch.object(ta, "wait_click", side_effect=lambda bus, nid, limit: (bus.close(), (True, "tok"))[1]), \
                mock.patch.object(ta, "open_url") as opened:
            self.assertEqual(ta.deliver_dbus(alert, e), ["dbus"])
        opened.assert_not_called()

    def test_next_prompt_during_the_delay_drops_the_alert(self):
        self.record(age=90)
        e = dict(self.env)
        alert = ta.decide("Stop", self.stop(), e)
        self.record(age=0)                      # UserPromptSubmit arrives before delivery
        self.assertEqual(ta.deliver(alert, e, delay=0), [])
        self.assertEqual(self.notified(), [])

    def test_an_alert_dropped_because_you_are_looking_does_not_suppress_the_next_one(self):
        from unittest import mock
        e = dict(self.env)
        e["IDE_TURN_ALERTS_DELAY_S"] = "0"
        data = self.data("Notification", sid="sess-1", notification_type="permission_prompt", message="ok?")
        first = ta.decide("Notification", data, e)
        with mock.patch.object(ta, "present", return_value=True):      # you are looking: nothing is shown
            self.assertEqual(ta.deliver(first, e, delay=0), [])
        second = ta.decide("Notification", data, e)                      # inside the 5 s dedupe window
        self.assertIsNotNone(second)
        self.assertIsNone(ta.decide("Notification", data, e))            # but two quick events still give one

    def test_a_signal_between_the_post_and_the_wait_still_closes_the_notification(self):
        from unittest import mock
        env = self.linux()
        e = dict(self.env)
        e.update(env)
        self.record(age=90)
        alert = ta.decide("Stop", self.stop(), e)
        with mock.patch.object(ta, "record_shown", side_effect=ta.CloseRequested):
            self.assertEqual(ta.deliver_dbus(alert, e), ["dbus"])
        self.assertEqual(len(self.bus.closed), 1)                        # the poster closed it itself

    def test_linux_no_click_opens_nothing(self):
        for after in ("close", ""):
            with self.subTest(after=after):
                env = self.linux(after=after)
                env["IDE_TURN_ALERTS_WAIT_S"] = "0.5"
                self.record(age=90)
                t = time.monotonic()
                self.run_hook(self.stop(), env=env)
                self.assertLess(time.monotonic() - t, 5)
                self.assertEqual(len(self.bus_calls("Notify")), 1)
                self.assertEqual([c for c in self.notified() if c["name"] == "xdg-open"], [])
                shutil.rmtree(os.path.join(self.tmp, "proc"), True)

    def until(self, check, timeout=10):
        deadline = time.monotonic() + timeout
        while not check() and time.monotonic() < deadline:
            time.sleep(0.05)
        return check()

    def start_waiter(self, env):
        """A real detached poster that keeps waiting for a click; returns its pid from <sid>.shown."""
        self.record(age=90)
        self.run_hook(self.stop(), env=dict(env, IDE_TURN_ALERTS_WAIT_S="30"), sync=False)
        shown = os.path.join(self.state, "turns", "sess-1.shown")
        self.assertTrue(self.until(lambda: os.path.exists(shown) and os.path.getsize(shown)))
        with open(shown) as f:
            return int(f.read()[5:])

    def alive(self, pid):
        try:
            with open("/proc/%d/stat" % pid) as f:
                return f.read().rsplit(")", 1)[1].split()[0] != "Z"
        except OSError:
            return False

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs /proc")
    def test_linux_next_prompt_closes_the_notification_through_its_poster(self):
        env = self.linux(after="")
        pid = self.start_waiter(env)
        self.assertTrue(self.alive(pid))
        self.run_hook(self.data("UserPromptSubmit", prompt="next"), env=env)
        self.assertTrue(self.until(lambda: self.bus.closed == [7]), self.bus.calls)   # closed by its own poster
        self.assertTrue(self.until(lambda: not self.alive(pid)))
        self.assertFalse(os.path.exists(os.path.join(self.state, "turns", "sess-1.shown")))

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs /proc")
    def test_linux_new_notification_replaces_the_last_one(self):
        env = self.linux(after="")
        pid = self.start_waiter(env)
        self.run_hook(self.data("Notification", notification_type="permission_prompt",
                                message="Claude needs your permission to use Bash"), env=env)
        self.assertTrue(self.until(lambda: self.bus.closed[:1] == [7]), self.bus.calls)   # the new one may follow
        self.assertTrue(self.until(lambda: not self.alive(pid)))
        self.assertEqual([n[3] for n in self.bus_calls("Notify")], ["Claude finished (2m)", "Claude needs you"])

    def test_linux_poster_removes_its_notification_when_the_time_is_up(self):
        env = self.linux(after="")                                # WAIT_S 0: the time is up at once
        self.record(age=90)
        self.run_hook(self.stop(), env=env)
        self.assertEqual(self.bus.closed, [7])                   # nobody else could remove it later
        self.assertFalse(os.path.exists(os.path.join(self.state, "turns", "sess-1.shown")))

    def test_a_foreign_connection_cannot_close_it(self):          # the GNOME rule the fake server follows
        env = self.linux(after="")
        bus, nid = ta.dbus_notify(env, "t", "b")
        other = ta.Bus(env)
        with self.assertRaises(OSError):
            other.call(ta.NOTIFY_DEST, ta.NOTIFY_PATH, ta.NOTIFY_DEST, "CloseNotification", "u", [nid])
        other.close()
        bus.close()

    def test_linux_reply_text_is_plain_text_not_markup(self):
        env = self.linux(after="")
        self.record(age=90)
        self.run_hook(self.stop(last_assistant_message="Use <b>x</b> & y"), env=env)
        self.assertEqual(self.bus_calls("Notify")[0][4], "my-project: Use &lt;b&gt;x&lt;/b&gt; &amp; y")

    def test_linux_without_actions_posts_without_a_click(self):
        env = self.linux(caps=("body",), after="")
        self.record(age=90)
        self.run_hook(self.stop(last_assistant_message="a <b>"), env=env)
        notify, = self.bus_calls("Notify")
        self.assertEqual(notify[4:6], ["my-project: a <b>", []])

    def test_linux_without_a_session_bus_falls_back_to_notify_send(self):
        self.record(age=90)
        err = self.run_hook(self.stop(), env={"IDE_TURN_ALERTS_PLATFORM": "linux", "IDE_TURN_ALERTS_PROC": self.tmp,
                                              "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent/bus"},
                            allow_stderr=True)
        self.assertIn("D-Bus notification failed", err)
        calls = self.notified()
        self.assertEqual([c["name"] for c in calls], ["notify-send"])
        self.assertEqual(calls[0]["argv"][-2:], ["Claude finished (2m)", "my-project: All tests pass."])

    def test_linux_presence_on_x11_and_wayland(self):
        env = self.linux(after="")
        env.update({"DISPLAY": ":0", "FAKE_TITLE": "main.py - proj - Visual Studio Code - Insiders"})
        for sid in ("w", "x", "y"):
            self.record(sid=sid, age=90)
        self.run_hook(self.stop(sid="w"), env=env)                # Wayland: cannot tell, so it posts
        self.assertEqual(len(self.bus_calls("Notify")), 1)
        del env["WAYLAND_DISPLAY"]
        self.run_hook(self.stop(sid="x"), env=env)                # X11 and the editor in front: silent
        self.assertEqual(len(self.bus_calls("Notify")), 1)
        env["FAKE_TITLE"] = "Firefox"
        self.run_hook(self.stop(sid="y"), env=env)
        self.assertEqual(len(self.bus_calls("Notify")), 2)

    def test_linux_wayland_asks_the_gnome_extension(self):
        env = self.linux(after="")                                # the session runs in VS Code Insiders
        for front, posts in (("code-insiders", False), ("code", True), ("", True), (None, True)):
            with self.subTest(front=front):
                self.bus.front = front
                before = len(self.bus_calls("Notify"))
                self.record(sid="s-%s" % front, age=90)
                self.run_hook(self.stop(sid="s-%s" % front), env=env)
                self.assertEqual(len(self.bus_calls("Notify")) - before, int(posts))
        self.assertIn([], self.bus_calls("FrontEditor"))

    def test_linux_notifications_stay_on_screen_by_default(self):
        env = self.linux(after="")
        for sid in ("a", "b"):
            self.record(sid=sid, age=90)
        self.run_hook(self.stop(sid="a"), env=env)
        self.run_hook(self.data("Notification", sid="b", notification_type="permission_prompt", message="Allow?"), env=env)
        self.assertEqual([(n[3], n[6]) for n in self.bus_calls("Notify")],
                         [("Claude finished (2m)", 2), ("Claude needs you", 2)])     # 2: critical, stays until clicked
        for mode, want in (("needs-you", 1), ("off", 1), ("all", 2)):
            with self.subTest(mode=mode):
                self.record(sid=mode, age=90)
                self.run_hook(self.stop(sid=mode), env=dict(env, IDE_TURN_ALERTS_STAY=mode))
                self.assertEqual(self.bus_calls("Notify")[-1][6], want)

    def test_linux_host_is_found_through_the_shell_and_claude(self):
        proc = os.path.join(self.tmp, "proc")
        chain = [(101, "/bin/dash", 102), (102, "/home/u/.vscode/extensions/anthropic.claude-code-2-linux-x64/claude", 103),
                 (103, "/usr/share/code/code", 1)]           # hook -> sh -c -> claude -> extension host
        for pid, exe, ppid in chain:
            os.makedirs(os.path.join(proc, str(pid), "fd"))
            os.symlink(exe, os.path.join(proc, str(pid), "exe"))
            with open(os.path.join(proc, str(pid), "stat"), "w") as f:
                f.write("%d (a (b) c) S %d 1" % (pid, ppid))
        os.symlink("/home/u/.config/Code/logs/1/window3/exthost/exthost.log", os.path.join(proc, "103", "fd", "40"))
        env = {"IDE_TURN_ALERTS_PROC": proc}
        self.assertEqual(ta.linux_host(101, env), ("com.microsoft.VSCode", "3"))
        self.assertEqual(ta.linux_host(101, env, levels=2), (None, None))
        self.assertEqual(ta.linux_host(1, env), (None, None))

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs /proc")
    def test_only_a_waiting_poster_of_this_hook_gets_the_signal(self):
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "--deliver"])
        self.addCleanup(other.wait)             # cleanups run last-in first-out: kill, then wait
        self.addCleanup(other.kill)
        self.assertFalse(ta.stop_waiter(other.pid, {}))           # not this hook: a reused pid is left alone
        self.assertFalse(ta.stop_waiter(os.getpid(), {}))
        self.assertFalse(ta.stop_waiter(999999999, {}))
        self.assertIsNone(other.poll())
        # A poster of another installed version (the plugin path holds the version) still gets it.
        old = os.path.join(self.tmp, "0.4.9", "hooks", "turn_alert.py")
        os.makedirs(os.path.dirname(old))
        with open(old, "w") as f:
            f.write("import signal, time\nsignal.signal(signal.SIGUSR1, lambda *a: exit(7))\ntime.sleep(30)\n")
        poster = subprocess.Popen([sys.executable, old, "--deliver"])
        self.addCleanup(poster.wait)
        self.addCleanup(poster.kill)
        time.sleep(0.3)
        self.assertTrue(ta.stop_waiter(poster.pid, {}))
        self.assertEqual(poster.wait(5), 7)
        turns = os.path.join(self.state, "turns")
        os.makedirs(turns, exist_ok=True)
        for bad in ("dbus:7;rm", "dbus:", "dbus:../x", "dbus:-1", "dbus:1"):
            with open(os.path.join(turns, "s.shown"), "w") as f:
                f.write(bad)
            ta.clear(turns, "s", {})                              # must not raise or signal anything
        self.assertIsNone(other.poll())

    def test_dbus_marshalling_round_trip(self):
        out = ta._Out()
        out.put("y", 1)
        out.put("s", "héllo")
        out.put("as", ["a", "bc"])
        out.put("u", 7)
        reader = ta._In(bytes(out.buf), "little")
        self.assertEqual([reader.get(s) for s in ("y", "s", "as", "u")], [1, "héllo", ["a", "bc"], 7])
        self.assertEqual(ta._split_sig("susssasa{sv}i"), ["s", "u", "s", "s", "s", "as", "a{sv}", "i"])

    # --- surfaces
    def test_native_surfaces_are_silent_unless_forced(self):
        self.record(age=90)
        for env in ({"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}, {"CLAUDE_CODE_ENTRYPOINT": "orca"},
                    {"CLAUDE_CODE_ENTRYPOINT": "", "TERM_PROGRAM": "iTerm.app"},
                    {"CLAUDE_CODE_ENTRYPOINT": "", "KITTY_WINDOW_ID": "1"}):
            with self.subTest(env=env):
                self.run_hook(self.stop(), env=env)
        self.assertEqual(self.notified(), [])
        self.run_hook(self.stop(), env={"CLAUDE_CODE_ENTRYPOINT": "claude-desktop", "IDE_TURN_ALERTS_FORCE": "1"})
        self.assertEqual(len(self.notified()), 1)

    def test_headless_gets_no_alert_and_no_custom_command_runs(self):
        self.record(age=90)
        rec = os.path.join(self.fakebin, "recorder")
        self.run_hook(self.stop(), env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli", "IDE_TURN_ALERTS_NOTIFY_CMD": rec})
        self.assertEqual(self.notified(), [])
        with open(HOOK, encoding="utf-8") as f:
            self.assertNotIn("NOTIFY_CMD", f.read())

    def test_plain_terminal_posts_banner_without_url(self):
        self.record(age=90)
        self.run_hook(self.stop(), env={"CLAUDE_CODE_ENTRYPOINT": "", "TERM_PROGRAM": "Apple_Terminal"})
        calls = self.notified()
        self.assertEqual([c["name"] for c in calls], ["ccnotify"])
        self.assertNotIn("--url", calls[0]["argv"])

    # --- switches and robustness
    def test_off_switch_and_subagents_are_silent(self):
        self.record(age=90)
        self.run_hook(self.stop(), env={"IDE_TURN_ALERTS": "off"})
        self.run_hook(self.stop(agent_id="a1", agent_type="Explore"))
        self.assertEqual(self.notified(), [])

    def test_bad_input_exits_0_and_prints_nothing(self):
        err = self.run_hook({}, raw="not json", event="Stop", allow_stderr=True)
        self.assertIn("skipped: JSONDecodeError", err)
        self.run_hook({}, raw="", event="Stop")
        self.run_hook({}, raw="[1,2]", event="Stop")
        self.run_hook(self.data("Stop", session_id="../../x"))
        self.assertEqual(self.notified(), [])

    def test_detached_delivery_and_parent_timing(self):
        times = []
        for i in range(5):
            self.record(sid="t%d" % i, age=90)
            t = time.monotonic()
            self.run_hook(self.stop(sid="t%d" % i), sync=False)
            times.append(time.monotonic() - t)
        deadline = time.monotonic() + 10
        while len(self.notified()) < 5 and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(len(self.notified()), 5)
        self.assertLess(statistics.median(times), 0.4, times)   # includes one interpreter start-up


if __name__ == "__main__":
    unittest.main()
