"""Offline tests for the Linux meter worker. No account or CLI required."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

import linux_console as console


PROMPT = 'Claude Code\r\n\u276f Try asking'
DRAFT = 'Claude Code\r\n\u276f /usage'
METERS = ('Current session\r\n10% used\r\nResets 11:05pm\r\n'
          'Current week (all models)\r\n3% used\r\nResets Jan 2, 2027, 6am')


class MeterDialogTests(unittest.TestCase):
    def start(self):
        dialog = console._Dialog()
        self.assertIsNone(dialog.step(PROMPT, 0))
        self.assertEqual(dialog.step(PROMPT, 1), b'/usage')
        return dialog

    def test_only_verified_prompt_and_echo(self):
        dialog = console._Dialog()
        for text in ('Claude Code', '> ', 'Claude Code\r\n> 1. Option'):
            self.assertIsNone(dialog.step(text, 0))
            self.assertIsNone(dialog.step(text, 2))
        dialog = self.start()
        self.assertIsNone(dialog.step('> /usage plus a prompt', 2))
        self.assertEqual(dialog.step(PROMPT, 4), ('command-unavailable', None))

    def test_stop_on_login_trust_or_permission(self):
        for message in ('Do you trust this folder?', 'Please sign in to Claude',
                        'Allow once', 'Press Enter to confirm', 'Open your browser'):
            blocked = ('needs-review', None)
            self.assertEqual(console._Dialog().step(PROMPT+'\n'+message, 1), blocked)
            self.assertEqual(self.start().step(DRAFT+'\n'+message, 2), blocked)

    def test_late_meter_and_no_transcript(self):
        dialog = self.start()
        self.assertEqual(dialog.step(DRAFT, 2), b'\r')
        self.assertIsNone(dialog.step('Context 50% used', 3))
        self.assertIsNone(dialog.step(METERS.replace('3%', '2%'), 4))
        self.assertIsNone(dialog.step(METERS, 5))
        self.assertIsNone(dialog.step(METERS, 6))
        self.assertEqual(dialog.step('private sample\n'+METERS, 7), ('ok', {
            'session': {'used': 10, 'reset': '11:05pm'},
            'weekly': {'used': 3, 'reset': 'Jan 2, 2027, 6am'}}))

    def test_clean_environment(self):
        env = console._environment({'HOME': '/home/demo', 'CLAUDE_CONFIG_DIR': '/demo',
                                    'DISPLAY': ':0', 'ANTHROPIC_API_KEY': 'dummy',
                                    'USAGE_WRITE_TOKEN': 'dummy', 'OTHER': 'dummy'})
        self.assertEqual(env['CLAUDE_CONFIG_DIR'], '/demo')
        self.assertEqual(env['HOME'], '/home/demo')
        self.assertNotIn('dummy', env.values())
        self.assertNotIn('DISPLAY', env)

    def test_cancel_hint_only_allowed_after_submission(self):
        hint = '\r\nEsc to cancel'
        blocked = ('needs-review', None)
        self.assertEqual(self.start().step(DRAFT + hint, 2), blocked)
        dialog = self.start()
        self.assertEqual(dialog.step(DRAFT, 2), b'\r')
        self.assertIsNone(dialog.step('Loading' + hint, 3))
        self.assertIsNone(dialog.step(METERS + hint, 4))
        self.assertEqual(dialog.step(METERS + hint, 6)[0], 'ok')
        self.assertEqual(dialog.step('Login required' + hint, 7), blocked)


@unittest.skipUnless(sys.platform == 'linux', 'requires Linux PTY')
class TerminalTests(unittest.TestCase):
    def test_private_terminal_and_folder_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            cwd = base / 'quota'
            cwd.mkdir(mode=0o700)
            link = base / 'link'
            link.symlink_to(cwd)
            fake = base / 'fixture'
            fake.write_text(
                '#!' + sys.executable + '\n'
                'import os, sys, tty, time\n'
                'assert os.isatty(0) and os.get_terminal_size() == (132, 50)\n'
                'tty.setraw(0)\n'
                'os.write(1, ' + repr(PROMPT.encode()) + ')\n'
                'assert sys.stdin.buffer.read(6) == b"/usage"\n'
                'os.write(1, b"\\x1b[2J\\x1b[H" + ' + repr(DRAFT.encode()) + ')\n'
                'assert sys.stdin.buffer.read(1) == b"\\r"\n'
                'os.write(1, b"\\x1b[2J\\x1b[H" + ' + repr(METERS.encode()) + ')\n'
                'time.sleep(6)\n')
            fake.chmod(0o700)
            self.assertEqual(console.read_usage(fake, link, {})[0], 'awaiting-setup')
            cwd.chmod(0o770)
            self.assertEqual(console.read_usage(fake, cwd, {})[0], 'unsafe-folder')
            cwd.chmod(0o700)
            (cwd/'unexpected').touch()
            self.assertEqual(console.read_usage(fake, cwd, {})[0], 'folder-not-empty')
            (cwd/'unexpected').unlink()
            status, data = console.read_usage(fake, cwd, {'HOME': tmp}, timeout=8)
            self.assertEqual(status, 'ok')
            self.assertEqual(data['weekly']['used'], 3)
            self.assertFalse(list(cwd.iterdir()))
