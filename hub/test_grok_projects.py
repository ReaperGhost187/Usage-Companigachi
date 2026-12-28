"""Synthetic process trees and private temporary state. No real desktop or Git."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import activity
import grok_projects as grok
import project_watch as watch


class GrokProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / ".git").mkdir()  # Bound discovery to the fixture, even inside a real checkout.
        self.root = self.home / "RadioLab"
        self.git = self.root / ".git"
        self.git.mkdir(parents=True)
        (self.git / "HEAD").write_bytes(b"ref: refs/heads/main\n")
        self.proc = self.home / "proc"
        self.proc.mkdir()
        self.links = {}
        self.now = 1_800_000_000
        self.enterContext(patch.object(watch, "HOME", self.home))
        self.enterContext(patch.object(grok, "STATE", self.home / "state/cursor.json"))
        self.enterContext(patch.object(activity, "STATE", self.home / "state/activity.json"))
        self.clock = self.enterContext(patch.object(time, "time", return_value=self.now))
        # On Linux a temporary fixture may be under /tmp, which the production
        # source filter rejects. Preserve the hidden-folder rule inside the fixture.
        self.enterContext(patch.object(watch, "safe_folder", side_effect=lambda p:
            p.is_dir() and p.is_relative_to(self.home) and
            not any(s.startswith(".") for s in p.relative_to(self.home).parts)))

    def process(self, pid, exe, parent=0, start=9800, cpu=3, cwd=None):
        folder = self.proc / str(pid)
        folder.mkdir(exist_ok=True)
        self.links[folder / "exe"] = "/opt/apps/" + exe
        self.links[folder / "cwd"] = str(cwd or self.root)
        fields = ["S", str(parent)] + ["0"] * 18
        fields[11], fields[19] = str(cpu), str(start)
        (folder / "stat").write_bytes((f"{pid} (name ) extra) " + " ".join(fields)).encode())

    def scan(self, state):
        uid = self.proc.stat().st_uid
        with (patch.object(os, "getuid", return_value=uid, create=True),
              patch.object(os, "sysconf", return_value=100, create=True),
              patch.object(time, "CLOCK_BOOTTIME", 7, create=True),
              patch.object(time, "clock_gettime", return_value=100, create=True),
              patch.object(os, "readlink", side_effect=lambda path: self.links[path])):
            return grok.active_paths(state, self.proc)

    def test_only_live_grok_descendants_with_activity(self):
        self.process(1, "grok-bot", start=1)
        self.process(2, "bash", 1, start=100)
        self.process(3, "git", 2)
        self.process(4, "electron", 1)
        self.process(5, "bash", 4, cwd=self.home / "Other")
        self.process(6, "python3.13", 0, cwd=self.home / "Unrelated")
        self.process(7, "sh", 1, start=0, cwd=self.home / "PIDReuse")
        self.process(8, "grok-bot-helper")
        self.process(9, "sh", 8, cwd=self.home / "NotGrok")
        state = {}
        self.assertEqual(self.scan(state), {self.root})
        self.assertEqual(self.scan(state), set())
        self.process(2, "bash", 1, start=100, cpu=4)
        self.assertEqual(self.scan(state), {self.root})
        self.assertEqual(self.scan(state), set())
        self.process(3, "git", 2, start=9900, cpu=1)
        self.assertEqual(self.scan(state), {self.root})
        self.assertIsNone(grok._process(self.proc / "3", self.proc.stat().st_uid + 1))
        (self.proc / "1/stat").write_bytes(b"malformed")
        self.assertEqual(self.scan(state), set())
        self.assertNotIn(str(self.home), json.dumps(state))

    def test_reject_default_unmarked_ambiguous_or_hidden_folders(self):
        for name in ("Grok Bot", "resources", ".config", "workspace", "usage-pulse"):
            path = self.home / name
            path.mkdir()
            (path / "package.json").touch()
            self.assertEqual(grok.rows({}, {path}, {}, self.now), [])
        (self.home / "README.md").touch()
        self.assertEqual(grok.rows({}, {self.home, self.proc, self.home.parent}, {}, self.now), [])
        other = self.home / "Radio"
        other.mkdir()
        (other / "pyproject.toml").touch()
        self.assertEqual(grok.rows({}, {other}, {}, self.now), [("x", other, self.now, "grok-bot")])
        src = self.root / "src"
        src.mkdir()
        state = {}
        active = grok.rows(state, {self.root, src}, {}, self.now)
        self.assertEqual(active, [("x", self.root, self.now, "grok-bot")])
        self.assertEqual(grok.rows(state, set(), {}, self.now+899), active)
        self.assertEqual(grok.rows(state, set(), {}, self.now+901), [])
        self.assertEqual(grok.rows(state, {other, self.root}, {}, self.now+910), [])

    def test_commit_after_tool_exit_is_counted_once(self):
        with patch.object(grok, "active_paths", return_value={self.root}):
            self.assertEqual(grok.tick(True), {"observed":1, "queued":1})
            self.assertFalse(grok.STATE.exists())
            self.assertFalse(activity.STATE.exists())
            grok.tick()
        (self.git / "logs").mkdir()
        entry = (f"{0:040x} {1:040x} Name <private@example.test> {self.now+8} "
                 "+0000\tcommit: message\n")
        (self.git / "logs/HEAD").write_bytes(entry.encode())
        self.clock.return_value += 10
        with patch.object(grok, "active_paths", return_value=set()):
            grok.tick()
            self.clock.return_value += 10
            with patch.object(activity, "update") as update:
                grok.tick()
                update.assert_not_called()
        data = activity.snapshot_activity(activity.STATE, self.clock.return_value)
        self.assertEqual(data, {"x": {
            "project":"Radio Lab", "kind":"coding", "at":self.now, "shipped":"Radio Lab",
            "shipped_at":self.now+8, "shipped_7d":1}})
        self.assertNotIn("private", grok.STATE.read_text())
        self.assertNotIn(str(self.home), activity.STATE.read_text())
        if os.name == "posix":
            self.assertEqual(grok.STATE.stat().st_mode & 0o777, 0o600)

    def test_pending_on_error_and_reject_other_slots(self):
        with (patch.object(grok, "active_paths", return_value={self.root}),
              patch.object(activity, "update", side_effect=OSError()), self.assertRaises(OSError)):
            grok.tick()
        self.assertIn("x-work", watch.load(grok.STATE, {})["pending"])
        with patch.object(grok, "active_paths", return_value=set()):
            grok.tick()
            state = watch.load(grok.STATE, {})
            self.assertEqual(state["pending"], {})
            state["pending"]["x-work"] = {"slot":"gpt","kind":"coding","at":self.now,"project":"X"}
            watch.save(grok.STATE, state)
            with self.assertRaises(ValueError):
                grok.tick()
        self.assertEqual(set(activity.snapshot_activity(activity.STATE, self.now)), {"x"})
