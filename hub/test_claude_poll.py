"""Offline tests. No credentials, live logins or UI changes."""
import json
from datetime import datetime
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import claude_poll as cp
from claude_console import parse_usage, screen, TYPED, BLOCK, PROMPT, WIDTH
import pc_feed

METERS = """
Current session
  ===== 10% used
  Resets 11:59pm (America/Los_Angeles)
Current week (all models)
  ===== 3% used
  Resets Mon 1am (America/Los_Angeles)
Current week (Sonnet only)
  = 33% used
  Resets Wed 1am (America/Los_Angeles)
"""

class TestCliPoll(TestCase):
    def test_profile_pins(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d,patch.object(cp,'BASE',Path(d)):
            pins={'claude1':{'usernames':[cp.fingerprint('firstuser')]},
                  'claude2':{'email':cp.fingerprint('second@example.org')}}
            config=Path(d)/'account-pins.json'
            config.write_text(json.dumps(pins))
            self.assertTrue(cp.matches_display('claude1','First.User@gmail.com'))
            self.assertTrue(cp.matches_display('claude2','Second@example.org'))
            self.assertFalse(cp.matches_display('claude1','Second@example.org'))
            self.assertFalse(cp.matches_display('claude2','Second@other.org'))
            (Path(d)/'quota-2').mkdir()
            with patch.object(cp,'identity',return_value='second@example.org'),patch.object(cp,'read_usage') as read:
                self.assertEqual(cp.observe('claude2')[0],'wrong-account')
                read.assert_not_called()
            config.write_text('{')
            self.assertFalse(cp.matches_display('claude1','firstuser@gmail.com'))
    def test_quota_only(self):
        s = parse_usage(METERS)
        self.assertEqual(s['session'],{'used':10,'reset':'11:59pm'})
        self.assertEqual(s['weekly'],{'used':3,'reset':'Mon 1am'})
        self.assertEqual(parse_usage(METERS.replace('10% used','90% remaining')),s)
        self.assertIsNone(parse_usage("Context 86% used"))
        self.assertIsNone(parse_usage(METERS.replace('3% used','200% used')))
        self.assertIsNone(parse_usage(METERS.replace('(all models)','(Opus only)')))
        self.assertIsNone(parse_usage('Failed to load\n'+METERS))
        self.assertIsNone(parse_usage("Current session 12% used\nExtra usage 45% used"))

    def test_vt(self):
        full_rule=('\u2500'*WIDTH+'\x1b[0m\x1b[38;5;137m\u276f Try asking').encode()
        self.assertTrue(PROMPT.search(screen(full_rule)))
        self.assertTrue(TYPED.search(screen(full_rule+b'\x1b[2;3H/usage\x1b[K')))
        data = screen(b'\033[2J\033[HClaude Code\r\n\xe2\x9d\xaf /usage')
        self.assertTrue(TYPED.search(data))
        self.assertFalse(TYPED.search("Enter account code /usage"))
        self.assertTrue(BLOCK.search('Do you trust this folder?'))
        self.assertTrue(BLOCK.search('Please log in to Claude Code'))
        self.assertTrue(BLOCK.search('Press enter to confirm'))

    def test_reset(self):
        t=int(datetime(2026,12,27,22,31).timestamp())
        self.assertEqual(cp.reset('11:59pm',t,'session'),int(datetime(2026,12,27,23,59).timestamp()))
        self.assertEqual(cp.reset('Mon 1am',t,'weekly'),int(datetime(2026,12,28,1).timestamp()))
        self.assertEqual(cp.reset('12am',t,'session'),int(datetime(2026,12,28,0).timestamp()))
        self.assertIsNone(cp.reset('6am',t,'session'))
        self.assertIsNone(cp.reset('12am',t,'weekly'))
        self.assertEqual(cp.reset('Jan 2, 2027, 6am',t,'weekly'),int(datetime(2027,1,2,6).timestamp()))
        self.assertEqual(cp.reset('Dec 30, 9pm',t,'weekly'),int(datetime(2026,12,30,21).timestamp()))
        rendered=METERS.replace('Mon 1am','Jan 2, 2027, 6am')
        self.assertEqual(parse_usage(rendered)['weekly']['reset'],'Jan 2, 2027, 6am')

    def test_config(self):
        with patch.dict('os.environ',{'CLAUDE_CONFIG_DIR':'other','ANTHROPIC_API_KEY':'dummy'}):
            a=cp.profile('claude1')
            b=cp.profile('claude2')
            self.assertNotIn('ANTHROPIC_API_KEY',b)
            self.assertNotIn('CLAUDE_CONFIG_DIR',a)
            self.assertTrue(b['CLAUDE_CONFIG_DIR'].endswith('ClaudeCode-Account2'))

    def test_setup_and_separation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d,patch.object(cp,'BASE',Path(d)),patch.object(cp,'identity') as who,patch.object(cp,'read_usage') as read:
            self.assertEqual(cp.observe('claude2')[0],'awaiting-setup')
            who.assert_not_called()
            path=Path(d)/'quota-2'
            path.mkdir()
            who.return_value=None
            self.assertEqual(cp.observe('claude2')[0],'signed-out')
            who.return_value='same'
            self.assertEqual(cp.observe('claude2')[0],'check-profiles')
            read.assert_not_called()
            who.side_effect=['second','first','changed']
            read.return_value=('ok',parse_usage(METERS))
            self.assertEqual(cp.observe('claude2')[0],'profile-changed')
            (path/'project.txt').touch()
            self.assertEqual(cp.observe('claude2')[0],'folder-not-empty')

    def test_recheck(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d,patch.object(cp,'BASE',Path(d)),patch.object(pc_feed,'STATE',Path(d)/'state'),patch.object(cp,'identity',return_value='primary'),patch.object(cp,'read_usage') as read,patch('time.time',return_value=1800000000) as clock:
            (Path(d)/'quota-1').mkdir()
            read.return_value='ok',parse_usage(METERS)
            result=cp.poll()
            self.assertEqual(result['claude2'],'ok')
            self.assertEqual(result['claude1'],'awaiting-setup')
            file=pc_feed.STATE/'claude2.json'
            first=json.loads(file.read_text())
            self.assertEqual(first['weekly']['used'],3)
            self.assertNotIn('primary',str(first))
            clock.return_value+=120
            cp.poll()
            read.assert_called_once()
            clock.return_value+=480
            cp.poll()
            observed=json.loads(file.read_text())['observed_at']
            self.assertEqual(observed,first['observed_at']+600)
            clock.return_value+=610
            read.return_value='needs-review',None
            self.assertEqual(cp.poll()['claude2'],'needs-review')
            self.assertEqual(json.loads(file.read_text())['observed_at'],observed)
