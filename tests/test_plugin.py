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
STDLIB = {"json", "os", "re", "shlex", "shutil", "subprocess", "sys", "tempfile", "time"}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class TestManifests(unittest.TestCase):
    def test_plugin_and_marketplace(self):
        m = load(PLUGIN_JSON)
        self.assertEqual(m["name"], "turn-alerts")
        self.assertRegex(m["version"], r"^\d+\.\d+\.\d+$")
        mk = load(MARKET_JSON)
        self.assertEqual(mk["name"], "turn-alerts")
        self.assertEqual([(p["name"], p["source"]) for p in mk["plugins"]], [("turn-alerts", "./")])

    def test_no_skills_agents_or_commands(self):
        for folder in ("skills", "agents", "commands"):
            self.assertFalse(os.path.exists(os.path.join(REPO, folder)), folder)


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
        tmp = tempfile.mkdtemp(prefix="turn-alerts-plugin-")
        self.addCleanup(shutil.rmtree, tmp, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("TURN_ALERTS", "CLAUDE_"))}
        env.update({"HOME": tmp, "TURN_ALERTS_HOME": os.path.join(tmp, "state")})
        for event, h in self.commands():
            cmd = h["command"].replace("${CLAUDE_PLUGIN_ROOT}", REPO).replace("python3 ", sys.executable + " ", 1)
            with self.subTest(event=event):
                r = subprocess.run(cmd, shell=True, input="{}", capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout, "")

    @unittest.skipUnless(shutil.which("claude"), "claude CLI not on PATH")
    def test_claude_plugin_validate(self):
        for target in (REPO, MARKET_JSON):
            with self.subTest(target=target):
                r = subprocess.run(["claude", "plugin", "validate", target], capture_output=True, text=True, timeout=90)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestNoPrivateData(unittest.TestCase):
    """The repo is shared with a team: no home paths, personal ids or client names in any file."""
    PATTERN = re.compile(r"/Users/[a-z]|agoloviznin", re.I)
    REPO_ADDRESS = "agoloviznin-provectus/turn-alerts"     # the install address is allowed, nothing else

    def test_files_are_clean(self):
        hits = []
        for root, dirs, files in os.walk(REPO):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "CCNotify.app")]
            for name in files:
                path = os.path.join(root, name)
                if path == os.path.abspath(__file__):
                    continue
                with open(path, encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f, 1):
                        if self.PATTERN.search(line.replace(self.REPO_ADDRESS, "")):
                            hits.append("%s:%d" % (os.path.relpath(path, REPO), i))
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
