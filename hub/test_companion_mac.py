"""Offline Claude fixtures. No real clients, terminals, or accounts."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

import companion_mac as mac


METERS = {"session": {"used": 0, "reset": "11:59pm"},
          "weekly": {"used": 59, "reset": "Mon 1am"}}


class ClaudeMacTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        use = self.stack.enter_context
        self.home = Path(use(tempfile.TemporaryDirectory())).resolve()
        self.work = self.home / "work"
        self.exe = self.home / "cli"
        self.exe.touch(mode=0o700)
        use(patch.object(mac.sys, "platform", "darwin"))
        use(patch.object(Path, "home", return_value=self.home))
        use(patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "sensitive",
                                    "ANTHROPIC_API_KEY": "sensitive",
                                    "CLAUDE_CODE_OAUTH_TOKEN": "sensitive",
                                    "USAGE_WRITE_TOKEN": "sensitive"}))
        self.clock = int(datetime(2026, 12, 27, 22, 31).timestamp())
        use(patch.object(mac.feeds.time, "time", return_value=self.clock))
        self.capture = io.StringIO()
        use(redirect_stdout(self.capture))
        use(redirect_stderr(self.capture))
        self.login = use(patch.object(mac.feeds.subprocess, "run", side_effect=self._auth))
        self.poll = use(patch.object(mac.linux_console, "_poll", return_value=("ok", METERS)))
        self.term = Mock()
        self.pty = Mock()
        self.pty.openpty.return_value = (37, 38)
        use(patch.dict(sys.modules, {"termios": self.term, "pty": self.pty}))
        self.launch = use(patch.object(mac.subprocess, "Popen"))
        self.launch.return_value.pid = 8721
        # Keep standard library file operations intact while isolating the PTY.
        terminal_os = use(patch.object(mac, "os", wraps=os, environ=os.environ, X_OK=os.X_OK))
        terminal_os.name = os.name
        terminal_os.close = self.close = Mock()
        terminal_os.killpg = self.kill = Mock()
        use(patch.object(mac.signal, "SIGKILL", 9, create=True))
        self.secondary = self.home / "Library/Application Support/Usage Pulse/ClaudeCode-Account2"

    def _auth(self, command, **kwargs):
        self.assertEqual(command, [str(self.exe), "auth", "status", "--json"])
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.assertNotIn("sensitive", kwargs["env"].values())
        name = "second" if "CLAUDE_CONFIG_DIR" in kwargs["env"] else "first"
        return self._reply(name)

    @staticmethod
    def _reply(name):
        data = {"loggedIn": True, "authMethod": "claude.ai", "email": name + "@example.invalid"}
        return subprocess.CompletedProcess([], 0, json.dumps(data).encode())

    def check(self, slot="claude1"):
        return mac.read_claude(slot, self.work, self.exe)

    def test_normalized_meter_and_private_session(self):
        self.assertEqual(self.check(), ("ok", {
            "source": "claude-cli", "observed_at": self.clock,
            "session": {"used": 0, "reset_at": self.clock + 88 * 60},
            "weekly": {"used": 59, "reset_at": self.clock + 149 * 60}}))
        self.assertEqual(self.login.call_count, 2)
        command, opts = self.launch.call_args
        self.assertEqual(command[0][0], str(self.exe))
        self.assertIn("--tools=", command[0])
        self.assertIn("--strict-mcp-config", command[0])
        self.assertEqual(opts["cwd"], self.work / "claude1")
        self.assertEqual(opts["env"]["TERM"], "xterm-256color")
        self.assertNotIn("CLAUDE_CONFIG_DIR", opts["env"])
        self.assertNotIn("sensitive", opts["env"].values())
        self.assertTrue(opts["start_new_session"] and opts["close_fds"])
        self.assertEqual([opts[k] for k in ("stdin", "stdout", "stderr")], [38] * 3)
        self.term.tcsetwinsize.assert_called_once_with(38, (50, 132))
        self.poll.assert_called_once_with(37, 16)
        self.kill.assert_called_once_with(8721, signal.SIGTERM)
        self.assertEqual(self.close.call_args_list, [call(38), call(37)])
        self.assertEqual(self.capture.getvalue(), "")

    def test_second_account_requires_two_stable_logins(self):
        self.assertIsNone(self.check("claude2")[1])
        self.login.assert_not_called()
        self.secondary.mkdir(mode=0o700, parents=True)
        self.assertEqual(self.check("claude2")[0], "ok")
        profiles = [c.kwargs["env"].get("CLAUDE_CONFIG_DIR") for c in self.login.call_args_list]
        self.assertEqual(profiles, [str(self.secondary), None] * 2)
        self.assertEqual(self.launch.call_args.kwargs["cwd"], self.work / "claude2")
        self.assertEqual(self.launch.call_args.kwargs["env"]["CLAUDE_CONFIG_DIR"], str(self.secondary))
        self.login.side_effect = [self._reply(k) for k in ("second", "first", "second", "other")]
        self.assertIsNone(self.check("claude2")[1])
        self.login.side_effect = [self._reply(k) for k in ("Second", "second")]
        self.assertIn("different", self.check("claude2")[0])
        self.assertEqual(self.launch.call_count, 2)
        self.assertEqual(self.capture.getvalue(), "")

    def test_secondary_profile_must_be_owned_by_current_user(self):
        self.secondary.mkdir(mode=0o700, parents=True)
        mac.os.name = "posix"
        mac.os.getuid = Mock(return_value=self.secondary.stat().st_uid + 1)
        self.assertIn("permissions", self.check("claude2")[0])
        self.login.assert_not_called()

    def test_workspace_and_client_checks(self):
        self.assertIsNone(self.check("../claude1")[1])
        self.assertIsNone(mac.read_claude("claude1", self.work, Path("claude"))[1])
        (self.work / "claude1" / "unexpected").touch()
        self.assertIn("empty", self.check()[0])
        self.login.assert_not_called()
        self.launch.assert_not_called()

    def test_no_sign_in_or_private_diagnostics(self):
        self.login.side_effect = [subprocess.CompletedProcess([], 1, b"private"),
                                  subprocess.CompletedProcess([], 0, b"private"),
                                  subprocess.TimeoutExpired("private", 6)]
        for _ in range(3):
            result = self.check()
            self.assertIsNone(result[1])
            self.assertNotIn("private", result[0])
        self.launch.assert_not_called()
        self.assertEqual(self.capture.getvalue(), "")

    def test_blocked_dialog_and_partial_or_switched_meter(self):
        self.poll.return_value = ("needs-review", None)
        self.assertIn("review", self.check()[0])
        self.poll.return_value = ("ok", dict(METERS, weekly={"used": None, "reset": ""}))
        self.assertIsNone(self.check()[1])
        self.poll.return_value = ("ok", METERS)
        self.login.side_effect = [self._reply("first"), self._reply("switched")]
        self.assertIsNone(self.check()[1])
        self.assertEqual(self.capture.getvalue(), "")

    def test_failed_launch_and_timeout_reap_children(self):
        self.launch.side_effect = OSError("private")
        self.assertIsNone(self.check()[1])
        self.assertEqual(self.close.call_args_list, [call(38), call(37)])
        self.kill.assert_not_called()
        self.launch.side_effect = None
        self.poll.side_effect = OSError("private")
        self.launch.return_value.wait.side_effect = [subprocess.TimeoutExpired("private", 1), 0]
        self.assertIsNone(self.check()[1])
        self.assertEqual(self.kill.call_args_list, [call(8721, signal.SIGTERM), call(8721, signal.SIGKILL)])
        self.assertEqual(self.close.call_args_list, [call(38), call(37)] * 2)
        self.assertEqual(self.capture.getvalue(), "")
