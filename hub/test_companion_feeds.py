"""Offline client fixtures. Never run an application or read a real profile."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import claude_console
import companion_feeds as feeds


NOW = 1_800_000_000
CLAUDE = {"weekly": {"used": 4, "reset": ""}, "session": {"used": 0, "reset": ""}}
GPT = {"observed_at": NOW, "source": "codex-app-server",
       "weekly": {"used": 23, "reset_at": NOW + 1800}, "session": None}


def response(data=None, code=0):
    return subprocess.CompletedProcess([], code,
                                       data if isinstance(data, bytes) else json.dumps(data).encode())


def signed_in(email):
    return response({"loggedIn": True, "authMethod": "claude.ai", "email": email})


class ClientTests(unittest.TestCase):
    def setUp(self):
        enter = self.enterContext
        self.work = Path(enter(tempfile.TemporaryDirectory())).resolve() / "work"
        self.platform("win32")
        enter(patch("time.time", return_value=NOW))
        enter(patch.dict(os.environ, {"SystemRoot": str(self.work.parent),
                                      "ANTHROPIC_API_KEY": "private",
                                      "OPENAI_API_KEY": "private", "GOOGLE_API_KEY": "private",
                                      "USAGE_READ_TOKEN": "private", "SSH_CONNECTION": "private",
                                      "CLAUDE_CONFIG_DIR": "private"}))
        self.find = enter(patch.object(feeds, "find_cli", side_effect=lambda name: self.work / name))
        self.run = enter(patch.object(feeds.subprocess, "run"))
        self.codex = enter(patch.object(feeds.codex_collector, "read_limits"))
        self.usage = enter(patch.object(claude_console, "read_usage", return_value=("ok", CLAUDE)))
        self.console = io.StringIO()
        enter(redirect_stdout(self.console))
        enter(redirect_stderr(self.console))

    def platform(self, name):
        self.enterContext(patch.object(sys, "platform", name))

    def tearDown(self):
        self.assertEqual(self.console.getvalue(), "")
        for call in self.run.call_args_list:
            self.assertEqual(call.kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(call.kwargs["creationflags"], feeds._QUIET)
            self.assertNotIn("private", call.kwargs["env"].values())
            self.assertNotIn("private", call.args[0])
        for folder in self.work.glob("*"):
            if folder.is_dir():
                self.assertFalse(any(folder.iterdir()))

    def read(self, slot):
        hint, result = feeds.read_feed(slot, self.work)
        self.assertLessEqual(len(hint), 60)
        self.assertNotIn("private", repr((hint, result)))
        self.assertEqual(hint == "ok", result is not None)
        return hint, result

    def test_no_implicit_launch_or_workspace_for_invalid_input(self):
        self.assertIsNone(self.read("../x")[1])
        self.assertFalse(self.work.exists())
        self.find.assert_not_called()
        self.find.side_effect = None
        self.find.return_value = None
        self.assertIn("Install", self.read("gemini")[0])
        unexpected = self.work / "gemini" / ".file"
        unexpected.touch()
        try:
            self.assertIn("empty", self.read("gemini")[0])
        finally:
            unexpected.unlink()
        self.assertEqual(self.find.call_count, 1)
        self.run.assert_not_called()
        self.usage.assert_not_called()

    def test_codex_login_and_clean_record(self):
        self.run.return_value = response(b"Logged in using ChatGPT")
        self.codex.return_value = dict(GPT, diagnostic="private")
        for platform in ("win32", "darwin"):
            self.platform(platform)
            status, result = self.read("gpt")
            self.assertEqual(status, "ok")
            self.assertEqual(result["weekly"], GPT["weekly"])
            self.assertEqual(result["session"], {"used": None, "reset_at": None})
            self.assertEqual(self.codex.call_args.kwargs["cwd"], self.work / "gpt")
            self.assertNotIn("private", self.codex.call_args.kwargs["env"].values())
            self.assertEqual(self.run.call_args.args[0][1:], ["login", "status"])
        self.usage.assert_not_called()

    def test_codex_refuses_api_key_and_expired_or_ambiguous_data(self):
        for text in (b"Logged in using API key", b"Not logged in using ChatGPT",
                     b"Logged in using API key. Sign in with ChatGPT for limits."):
            self.run.return_value = response(text)
            self.assertIn("ChatGPT", self.read("gpt")[0])
        self.codex.assert_not_called()
        self.run.return_value = response(b"Logged in using ChatGPT")
        for record in (dict(GPT, observed_at=NOW - 3600), dict(GPT, weekly=None),
                       dict(GPT, weekly={"used": 99, "reset_at": NOW}),
                       dict(GPT, source="private"), dict(GPT, weekly={"used": True})):
            self.codex.return_value = record
            self.assertIsNone(self.read("gpt")[1])
        self.codex.side_effect = RuntimeError("private")
        self.assertIsNone(self.read("gpt")[1])

    def test_antigravity_login_before_meter_and_real_parser(self):
        self.run.return_value = response(code=1)
        self.assertIn("Sign in", self.read("gemini")[0])
        self.assertEqual(self.run.call_count, 1)
        payload = {"status": "SUCCESS", "num_turns": 0, "private": "private",
                   "command": {"name": "usage", "data": {"groups": [
                       {"name": "Gemini Models", "buckets": [
                           {"id": "gemini-5h", "window": "5h", "remaining_fraction": 1},
                           {"id": "gemini-weekly", "window": "weekly",
                            "remaining_fraction": .885, "reset_time": "2028-06-01T10:00:00Z"}]}]}}}
        for platform in ("win32", "darwin"):
            self.platform(platform)
            self.run.reset_mock()
            self.run.side_effect = [response(), response(payload)]
            status, result = self.read("gemini")
            self.assertEqual(status, "ok")
            self.assertEqual(result["weekly"]["used"], 12)
            self.assertEqual(result["session"]["used"], 0)
            self.assertEqual([call.args[0][1:] for call in self.run.call_args_list],
                             [["login", "--status"], ["usage", "--json"]])
            self.assertEqual(self.run.call_args.kwargs["cwd"], self.work / "gemini")
        self.run.side_effect = [response(), response(dict(payload, num_turns=1))]
        self.assertIsNone(self.read("gemini")[1])
        self.codex.assert_not_called()
        self.usage.assert_not_called()

    def test_claude_profiles_order_and_identity_checks(self):
        one, two = signed_in("one@private.example"), signed_in("two@private.example")
        self.run.side_effect = [one, one, two, one, two, one]
        for index in (1, 2):
            slot = f"claude{index}"
            status, result = self.read(slot)
            self.assertEqual(status, "ok")
            self.assertEqual(result["session"]["used"], 0)
            exe, folder, env = self.usage.call_args.args
            self.assertEqual(folder, self.work / slot)
            self.assertEqual(exe, self.work / "claude")
            if index == 1:
                self.assertNotIn("CLAUDE_CONFIG_DIR", env)
            else:
                self.assertEqual(Path(env["CLAUDE_CONFIG_DIR"]).name, "ClaudeCode-Account2")
            self.assertNotIn("private", env.values())
        for call in self.run.call_args_list:
            self.assertEqual(call.args[0][1:], ["auth", "status", "--json"])
        self.codex.assert_not_called()

    def test_claude_wrong_duplicate_and_changed_profiles(self):
        one, two = signed_in("one@private.example"), signed_in("two@private.example")
        self.run.side_effect = [one, signed_in(" ONE@private.EXAMPLE "), one, response(code=1)]
        self.assertIn("different", self.read("claude2")[0])
        self.assertIn("Claude 1", self.read("claude2")[0])
        self.usage.assert_not_called()
        self.run.side_effect = [one, two, two, one, two, two, one]
        self.assertIn("changed", self.read("claude1")[0])
        self.assertIn("changed", self.read("claude2")[0])
        self.usage.return_value = "needs-review", None
        self.assertIn("review", self.read("claude1")[0])

    def test_pair_never_publishes_changed_or_duplicate_identities(self):
        one, two = 'one@example.invalid', 'two@example.invalid'
        with patch.object(feeds, '_claude_identity', side_effect=[one, two, two, two]), patch.object(feeds, 'read_feed', return_value=('ok', GPT)):
            self.assertTrue(all(record is None for _, record in feeds.read_claude_pair(self.work).values()))
        with patch.object(feeds, '_claude_identity', side_effect=[one, two, one, two]), patch.object(feeds, 'read_feed', return_value=('ok', GPT)):
            self.assertTrue(all(status == 'ok' for status, _ in feeds.read_claude_pair(self.work).values()))
        with patch.object(feeds, '_claude_identity', side_effect=[one, one]), patch.object(feeds, 'read_feed') as read:
            self.assertTrue(all(record is None for _, record in feeds.read_claude_pair(self.work).values()))
            read.assert_not_called()

    def test_grok_reads_only_existing_usage_pane(self):
        self.run.return_value = response({"x": {"weekly": {"used": 7}}, "private": "private"})
        self.assertEqual(self.read("x")[1]["weekly"]["used"], 7)
        args = self.run.call_args.args[0]
        self.assertEqual(args[-2:], ["-Only", "x"])
        self.assertNotIn("-Open", args)
        self.assertIn("-NonInteractive", args)
        self.run.return_value = response({})
        self.assertIn("Grok Bot", self.read("x")[0])
        self.platform("darwin")
        self.assertEqual(self.read("x"), ("Use the optional Linux hub for Grok Bot.", None))
        self.assertEqual(self.run.call_count, 2)
        self.find.assert_not_called()
        self.codex.assert_not_called()
        self.usage.assert_not_called()

    def test_mac_claude_is_delegated(self):
        self.platform("darwin")
        read = Mock(return_value=("ok", dict(GPT, source="claude-cli")))
        with patch.dict(sys.modules, {"companion_mac": SimpleNamespace(read_claude=read)}):
            self.assertEqual(self.read("claude2")[0], "ok")
            read.assert_called_once_with("claude2", self.work, self.work / "claude")
        self.run.assert_not_called()
        self.usage.assert_not_called()


class DiscoveryTests(unittest.TestCase):
    def test_find_executable_by_platform_without_shell_or_current_folder(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=root))
        self.enterContext(patch.object(os, "get_exec_path", return_value=[".", "", "relative", str(root)]))
        for platform, filename in [("win32", "codex.exe"), ("darwin", "codex")]:
            with patch.object(sys, "platform", platform):
                exe = root / filename
                exe.touch()
                exe.chmod(0o700)
                self.assertEqual(feeds.find_cli("codex"), exe)
                self.assertIsNone(feeds.find_cli("../codex"))
                self.assertTrue(all(path.is_absolute() for path in feeds._search_dirs("agy")))
                self.assertTrue(feeds._environment("codex", exe)["PATH"].startswith(str(root)))
