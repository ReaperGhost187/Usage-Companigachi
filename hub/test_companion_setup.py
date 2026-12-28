"""No GUI, real client, host startup folder or registry access in these tests."""
import os
from pathlib import Path
import plistlib
import shlex
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

import claude_poll
import companion_setup as setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        enter = self.enterContext
        self.home = Path(enter(tempfile.TemporaryDirectory())).resolve() / "User's copy & desktop"
        self.work = self.home / "work"
        enter(patch.object(Path, "home", return_value=self.home))
        enter(patch.object(claude_poll, "LOCAL", self.home))
        enter(patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "wrong-profile",
                                      "ANTHROPIC_API_KEY": "test-secret-sentinel",
                                      "OPENAI_API_KEY": "test-secret-sentinel",
                                      "GEMINI_API_KEY": "test-secret-sentinel", "USAGE_READ_TOKEN": "test-secret-sentinel",
                                      "BROWSER": "wrong-browser", "HOME": str(self.home)}))
        self.exe = self.home / "client's name $(false)"
        self.find = enter(patch.object(setup, "find_cli", return_value=self.exe))
        self.popen = enter(patch.object(subprocess, "Popen"))
        self.run = enter(patch.object(subprocess, "run"))
        self.platform("win32")

    def platform(self, name):
        self.enterContext(patch.object(sys, "platform", name))

    def test_windows_sign_in_uses_selected_client_and_own_console(self):
        for slot, client in (("gpt", "codex"), ("gemini", "agy"),
                             ("claude1", "claude"), ("claude2", "claude")):
            with self.subTest(slot=slot):
                message = setup.launch_setup(slot, self.work)
                self.assertNotIn("Could not", message)
                self.find.assert_called_with(client)
                args, opts = self.popen.call_args
                self.assertEqual(args[0], [str(self.exe)] + ([] if client == "claude" else ["login"]))
                self.assertEqual(opts["cwd"], self.work / slot)
                self.assertEqual(opts["creationflags"], 0x10)
                self.assertNotIn("shell", opts)
                self.assertNotIn("stdout", opts)
                env = opts["env"]
                self.assertNotIn("test-secret-sentinel", env.values())
                self.assertNotIn("BROWSER", env)
                if slot == "claude2":
                    self.assertEqual(Path(env["CLAUDE_CONFIG_DIR"]), self.home / "ClaudeCode-Account2")
                else:
                    self.assertNotIn("CLAUDE_CONFIG_DIR", env)
        self.run.assert_not_called()

    def test_only_explicit_valid_setups_launch(self):
        self.assertIn("Usage", setup.launch_setup("x", self.work))
        self.assertIn("Choose", setup.launch_setup("../gpt", self.work))
        self.find.assert_not_called()
        self.find.return_value = None
        self.assertIn("Install", setup.launch_setup("gemini", self.work))
        self.find.return_value = self.exe
        self.assertFalse(self.work.exists())
        (self.work / "gpt").mkdir(parents=True, mode=0o700)
        (self.work / "gpt" / "data").touch()
        self.assertIn("work folder", setup.launch_setup("gpt", self.work))
        self.platform("darwin")
        self.assertIn("Linux", setup.launch_setup("x", self.work))
        self.popen.assert_not_called()
        self.run.assert_not_called()

    def test_mac_local_terminal_launcher_quotes_paths_and_discards_inherited_keys(self):
        self.platform("darwin")
        for slot in ("gpt", "gemini", "claude1", "claude2"):
            with self.subTest(slot=slot):
                message = setup.launch_setup(slot, self.work)
                self.assertNotIn("Could not", message)
                args = self.run.call_args.args[0]
                self.assertEqual(args[:3], ["/usr/bin/open", "-a", "Terminal"])
                script = Path(args[3])
                self.assertEqual(script.parent, self.work)
                self.assertEqual(script.suffix, ".command")
                if os.name == "posix":
                    self.assertEqual(script.stat().st_mode & 0o777, 0o700)
                text = script.read_text(encoding="utf-8")
                self.assertIn('/bin/rm -f "$0"', text)
                self.assertNotIn("test-secret-sentinel", text)  # macOS temp paths start with /private
                self.assertNotIn("wrong-profile", text)
                self.assertNotIn("wrong-browser", text)
                cd, command = text.splitlines()[-2:]
                self.assertEqual(shlex.split(cd), ["cd", str(self.work / slot)])
                invocation = shlex.split(command)
                self.assertEqual(invocation[:3], ["exec", "/usr/bin/env", "-i"])
                if slot.startswith("claude"):
                    self.assertEqual(invocation[-1], str(self.exe))
                else:
                    self.assertEqual(invocation[-2:], [str(self.exe), "login"])
                if slot == "claude2":
                    profile = self.home / "Library/Application Support/Usage Pulse/ClaudeCode-Account2"
                    self.assertIn("CLAUDE_CONFIG_DIR=" + str(profile), invocation)
                else:
                    self.assertNotIn("CLAUDE_CONFIG_DIR", text)
        self.popen.assert_not_called()

    def test_launch_errors_do_not_leak_or_leave_a_launcher(self):
        self.popen.side_effect = OSError("private")
        self.assertNotIn("private", setup.launch_setup("gpt", self.work))
        self.platform("darwin")
        self.run.side_effect = subprocess.CalledProcessError(1, "private")
        self.assertNotIn("private", setup.launch_setup("gemini", self.work))
        self.assertFalse(list(self.work.glob("*.command")))


class StartupTests(unittest.TestCase):
    def setUp(self):
        enter = self.enterContext
        self.home = Path(enter(tempfile.TemporaryDirectory())).resolve()
        enter(patch.object(Path, "home", return_value=self.home))
        self.popen = enter(patch.object(subprocess, "Popen"))
        self.run = enter(patch.object(subprocess, "run"))
        # Model only the private Run value in memory, never consult HKCU.
        self.values = {}
        key = MagicMock()
        key.__enter__.return_value = key

        def query(handle, name):
            self.assertIs(handle, key)
            if name not in self.values:
                raise FileNotFoundError()
            return self.values[name]

        def write(handle, name, reserved, kind, value):
            self.assertIs(handle, key)
            self.values[name] = (value, kind)

        self.registry = SimpleNamespace(
            HKEY_CURRENT_USER=1, KEY_QUERY_VALUE=2, KEY_SET_VALUE=4, REG_SZ=5,
            OpenKey=Mock(return_value=key), CreateKeyEx=Mock(return_value=key),
            QueryValueEx=Mock(side_effect=query), SetValueEx=Mock(side_effect=write),
            DeleteValue=Mock(side_effect=lambda handle, name: self.values.pop(name)))
        enter(patch.dict(sys.modules, {"winreg": self.registry}))
        self.exe = self.home / "Usage Pulse.exe"
        self.exe.touch()
        enter(patch.object(sys, "platform", "win32"))
        enter(patch.object(sys, "frozen", True, create=True))
        enter(patch.object(sys, "executable", str(self.exe)))

    def tearDown(self):
        self.popen.assert_not_called()
        self.run.assert_not_called()

    def test_windows_opt_in_idempotent_and_no_touch_on_conflict(self):
        self.assertFalse(setup.startup_enabled())
        self.registry.SetValueEx.assert_not_called()
        self.registry.CreateKeyEx.assert_not_called()
        setup.set_startup(False)
        self.registry.DeleteValue.assert_not_called()
        setup.set_startup(True)
        setup.set_startup(True)
        self.assertTrue(setup.startup_enabled())
        self.registry.SetValueEx.assert_called_once()
        self.assertEqual(self.values[setup._RUN_VALUE][0],
                         subprocess.list2cmdline([str(self.exe), "--background"]))
        setup.set_startup(False)
        self.assertFalse(setup.startup_enabled())
        self.values[setup._RUN_VALUE] = ("unrelated", self.registry.REG_SZ)
        for enabled in (False, True):
            with self.assertRaises(OSError):
                setup.set_startup(enabled)
            self.assertEqual(self.values[setup._RUN_VALUE][0], "unrelated")

    def test_mac_local_plist_round_trip_and_conflict(self):
        self.enterContext(patch.object(sys, "platform", "darwin"))
        agent = self.home / "Library/LaunchAgents" / (setup._LABEL + ".plist")
        self.assertFalse(setup.startup_enabled())
        self.assertFalse(agent.parent.exists())
        setup.set_startup(True)
        setup.set_startup(True)
        self.assertTrue(setup.startup_enabled())
        data = plistlib.loads(agent.read_bytes())
        self.assertEqual(data["ProgramArguments"], [str(self.exe), "--background"])
        self.assertTrue(data["RunAtLoad"])
        setup.set_startup(False)
        self.assertFalse(agent.exists())
        agent.write_bytes(b"other app")
        self.assertFalse(setup.startup_enabled())
        for enabled in (False, True):
            with self.assertRaises(OSError):
                setup.set_startup(enabled)
            self.assertEqual(agent.read_bytes(), b"other app")
        self.registry.OpenKey.assert_not_called()

    def test_source_uses_quiet_python_and_missing_or_invalid_input_is_safe(self):
        self.enterContext(patch.object(sys, "frozen", False))
        args = setup._startup_args()
        self.assertEqual(Path(args[0]).name, "pythonw.exe")
        self.assertEqual(Path(args[2]).name, "companion.py")
        self.assertEqual(args[-1], "--background")
        with self.assertRaises(OSError):
            setup.set_startup(True)
        with self.assertRaises(OSError):
            setup.set_startup("False")
        self.registry.OpenKey.assert_not_called()
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.assertEqual(setup._startup_args()[0], str(self.exe))
