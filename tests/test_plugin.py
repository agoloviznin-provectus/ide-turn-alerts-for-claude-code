"""Contract tests for the plugin layout: manifests, hooks.json, the hook command and the files.

Run: python3 -m unittest discover -s tests -v
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PLUGIN_JSON = os.path.join(REPO, ".claude-plugin", "plugin.json")
MARKET_JSON = os.path.join(REPO, ".claude-plugin", "marketplace.json")
HOOKS_JSON = os.path.join(REPO, "hooks", "hooks.json")
STDLIB = {"json", "os", "re", "shutil", "signal", "socket", "stat", "subprocess", "sys", "tempfile", "time"}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class TestManifests(unittest.TestCase):
    def test_plugin_and_marketplace(self):
        m = load(PLUGIN_JSON)
        self.assertEqual(m["name"], "ide-turn-alerts")
        self.assertRegex(m["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(m["license"], "Apache-2.0")
        self.assertTrue(os.path.exists(os.path.join(REPO, "LICENSE")))
        if not os.path.exists(MARKET_JSON):
            return                              # the library copy has no marketplace of its own
        mk = load(MARKET_JSON)
        self.assertEqual(mk["name"], "ide-turn-alerts")
        self.assertEqual([(p["name"], p["source"]) for p in mk["plugins"]], [("ide-turn-alerts", "./")])

    def test_setup_command_may_run_only_setup_sh(self):
        with open(os.path.join(REPO, "commands", "setup.md"), encoding="utf-8") as f:
            head = f.read().split("---")[1]
        self.assertIn('allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/ccnotify/setup.sh")', head)

    def test_no_skills_or_agents_and_one_setup_command(self):
        for folder in ("skills", "agents"):
            self.assertFalse(os.path.exists(os.path.join(REPO, folder)), folder)
        self.assertEqual(os.listdir(os.path.join(REPO, "commands")), ["setup.md"])
        with open(os.path.join(REPO, "commands", "setup.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('bash "${CLAUDE_PLUGIN_ROOT}/ccnotify/setup.sh"', text)
        self.assertTrue(os.access(os.path.join(REPO, "ccnotify", "setup.sh"), os.X_OK))


FAKE_TOOL = """#!/bin/bash
case "$(basename "$0")" in
  uname) echo "${FAKE_UNAME:-Darwin}" ;;
  sw_vers) echo "${FAKE_MACOS:-15.1}" ;;
  xcode-select) [ -n "${FAKE_NO_CLT:-}" ] && exit 2; echo /Library/Developer/CommandLineTools ;;
  xcrun) [ -n "${FAKE_NO_CLT:-}" ] && exit 1; echo /usr/bin/swiftc ;;
esac
"""


class TestSetupScript(unittest.TestCase):
    """ccnotify/setup.sh (and linux/setup.sh, which it runs on Linux) stops with one NOT READY line and the
    next step when something is missing. The tools are fakes on PATH; the build and the test banner are
    never reached."""

    def run_setup(self, **env):
        tmp = tempfile.mkdtemp(prefix="ide-turn-alerts-setup-")
        self.addCleanup(shutil.rmtree, tmp, True)
        for name in ("uname", "sw_vers", "xcode-select", "xcrun"):
            path = os.path.join(tmp, name)
            with open(path, "w") as f:
                f.write(FAKE_TOOL)
            os.chmod(path, 0o755)
        e = {"PATH": tmp + ":/bin:/usr/bin", "HOME": tmp}
        e.update(env)
        r = subprocess.run(["/bin/bash", os.path.join(REPO, "ccnotify", "setup.sh")], capture_output=True, text=True,
                           env=e, timeout=30)
        return r.returncode, r.stdout.strip().splitlines()[-1]

    def test_not_macos_or_linux(self):
        code, last = self.run_setup(FAKE_UNAME="FreeBSD")
        self.assertEqual(code, 1)
        self.assertEqual(last, "NOT READY: ide-turn-alerts supports macOS and Linux only.")

    def test_linux_runs_the_linux_checks(self):
        code, last = self.run_setup(FAKE_UNAME="Linux", SSH_CONNECTION="10.0.0.1 1 10.0.0.2 22")
        self.assertEqual(code, 1)
        self.assertIn("runs over SSH", last)

    def test_linux_without_a_session_bus(self):
        code, last = self.run_setup(FAKE_UNAME="Linux", DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent/bus")
        self.assertEqual(code, 1)
        self.assertTrue(last.startswith("NOT READY: no desktop notification could be posted"), last)

    def test_old_macos(self):
        code, last = self.run_setup(FAKE_MACOS="13.6")
        self.assertEqual(code, 1)
        self.assertIn("macOS 13.6. CCNotify needs macOS 14 or newer", last)

    def test_no_command_line_tools(self):
        code, last = self.run_setup(FAKE_NO_CLT="1")
        self.assertEqual(code, 1)
        self.assertIn("xcode-select --install", last)


class TestHooksJson(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hooks = load(HOOKS_JSON)["hooks"]

    def commands(self):
        for event, entries in self.hooks.items():
            for entry in entries:
                for h in entry["hooks"]:
                    yield event, h

    def test_events_matchers_and_shape(self):
        self.assertEqual(set(self.hooks), {"UserPromptSubmit", "Stop", "Notification"})
        matcher = self.hooks["Notification"][0]["matcher"]
        self.assertIn("permission_prompt", matcher)
        self.assertNotIn("idle_prompt", matcher)            # a repeat of Stop, 60 s later
        for event, h in self.commands():
            with self.subTest(event=event):
                self.assertEqual(h["type"], "command")
                self.assertLessEqual(h["timeout"], 10)
                self.assertTrue(h["command"].startswith('python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/turn_alert.py" '))
                self.assertTrue(h["command"].endswith(" " + event))

    def test_hook_is_stdlib_python(self):
        with open(os.path.join(REPO, "hooks", "turn_alert.py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertLessEqual(names, STDLIB, names)

    def test_every_hook_command_runs_with_empty_input(self):
        tmp = tempfile.mkdtemp(prefix="ide-turn-alerts-plugin-")
        self.addCleanup(shutil.rmtree, tmp, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("IDE_TURN_ALERTS", "CLAUDE_"))}
        env.update({"HOME": tmp, "IDE_TURN_ALERTS_HOME": os.path.join(tmp, "state")})
        for event, h in self.commands():
            cmd = h["command"].replace("${CLAUDE_PLUGIN_ROOT}", REPO).replace("python3 ", sys.executable + " ", 1)
            with self.subTest(event=event):
                r = subprocess.run(cmd, shell=True, input="{}", capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout, "")

    @unittest.skipUnless(shutil.which("claude"), "claude CLI not on PATH")
    def test_claude_plugin_validate(self):
        for target in [REPO] + ([MARKET_JSON] if os.path.exists(MARKET_JSON) else []):
            with self.subTest(target=target):
                r = subprocess.run(["claude", "plugin", "validate", target], capture_output=True, text=True, timeout=90)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestCCNotifySource(unittest.TestCase):
    def test_click_opens_only_the_editor_and_settings_schemes(self):
        sys.path.insert(0, os.path.join(REPO, "hooks"))
        self.addCleanup(sys.path.remove, os.path.join(REPO, "hooks"))
        import turn_alert
        with open(os.path.join(REPO, "ccnotify", "main.swift"), encoding="utf-8") as f:
            src = f.read()
        line = next(l for l in src.splitlines() if l.startswith("let allowedSchemes"))
        schemes = set(re.findall(r'"([^"]+)"', line))
        self.assertEqual(schemes, set(turn_alert.EDITORS.values()) | {"x-apple.systempreferences"})
        self.assertIn("allowedSchemes.contains(scheme)", src)


class TestGnomeExtension(unittest.TestCase):
    def test_extension_hook_and_setup_agree(self):
        sys.path.insert(0, os.path.join(REPO, "hooks"))
        self.addCleanup(sys.path.remove, os.path.join(REPO, "hooks"))
        import turn_alert
        ext = os.path.join(REPO, "linux", "gnome-extension")
        meta = load(os.path.join(ext, "metadata.json"))
        with open(os.path.join(ext, "extension.js"), encoding="utf-8") as f:
            js = f.read()
        with open(os.path.join(REPO, "linux", "setup.sh"), encoding="utf-8") as f:
            setup = f.read()
        self.assertIn('EXT_UUID="%s"' % meta["uuid"], setup)
        self.assertIn("const PATH = '%s';" % turn_alert.GNOME_EXT_PATH, js)
        self.assertIn('<interface name="%s">' % turn_alert.GNOME_EXT_IFACE, js)
        table = re.search(r"const EDITORS = \{(.*?)\n\};", js, re.S).group(1)
        names = set(re.findall(r"^    '([^']+)':", table, re.M))
        self.assertLessEqual(names, set(turn_alert.LINUX_EDITORS))           # every answer means an editor
        self.assertEqual({turn_alert.LINUX_EDITORS[n] for n in names}, set(turn_alert.LINUX_EDITORS.values()))
        self.assertIn("50", meta["shell-version"])


class TestNoPrivateData(unittest.TestCase):
    """The repo is shared with a team: no home paths or personal ids in any file.

    More words to block (for example client names) go one per line in `.private-words`,
    a local file ignored by git, so the words themselves are never shared."""
    WORDS = [r"/Users/[a-z]", "agoloviznin"]
    REPO_ADDRESS = "agoloviznin-provectus/ide-turn-alerts-for-claude-code"     # the install address is allowed
    LOCAL = (".library-owners.json", ".library-install.md", ".library-update.md", ".private-words")  # ignored by git

    def pattern(self):
        words = list(self.WORDS)
        local = os.path.join(REPO, ".private-words")
        if os.path.exists(local):
            with open(local, encoding="utf-8") as f:
                words += [re.escape(w.strip()) for w in f if w.strip()]
        return re.compile("|".join(words), re.I)

    def test_files_are_clean(self):
        pattern, hits = self.pattern(), []
        for root, dirs, files in os.walk(REPO):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", ".mypy_cache", "CCNotify.app")]
            if os.path.relpath(root, REPO) in (".awos", os.path.join(".claude", "commands", "awos")):
                dirs[:] = []                # AWOS files are vendored (installed by npx), not ours to edit
                continue
            for name in files:
                path = os.path.join(root, name)
                if path == os.path.abspath(__file__) or name in self.LOCAL:
                    continue
                owners_file = os.path.relpath(path, REPO) == os.path.join(".claude-plugin", "plugin.json")
                with open(path, encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f, 1):
                        if owners_file and '"email"' in line:
                            continue            # library owners in metadata.owners (library copy only)
                        if pattern.search(line.replace(self.REPO_ADDRESS, "")):
                            hits.append("%s:%d" % (os.path.relpath(path, REPO), i))
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
