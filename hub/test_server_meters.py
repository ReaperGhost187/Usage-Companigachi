"""Offline contracts for login, publication, timing and Windows cutover."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import server_meters as m
from hub import normalize


class LinuxMeters(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        use = self.stack.enter_context
        home = Path(use(tempfile.TemporaryDirectory(dir=Path(__file__).parent))).resolve()
        use(patch.multiple(m, HOME=home, CONFIG=home/"config", STATE=home/"state", BIN=home/"bin"))
        for path in (m.CONFIG, m.STATE, m.BIN):
            path.mkdir(mode=0o700)
        for slot in m.SLOTS:
            exe, cwd, _ = m.client(slot)
            (m.CONFIG/'profiles'/slot).mkdir(parents=True, mode=0o700)
            cwd.mkdir(mode=0o700)
            exe.touch(mode=0o700, exist_ok=True)
        if os.name != 'posix':
            use(patch.object(m, '_safe_directory', return_value=True))
        self.now = use(patch.object(m.time, 'time', return_value=1800000000))
        self.out = use(contextlib.redirect_stdout(io.StringIO()))
        self.cli = use(patch.object(m.subprocess, 'run', side_effect=self.login))
        self.pins = m.CONFIG / 'account-pins.json'
        self.pins.write_text(json.dumps({
            s: {'email': m.fingerprint(s+'@test.invalid')} for s in ('claude1', 'claude2')}))
        self.codex = use(patch.object(m.codex_collector, 'read_limits', side_effect=self.read_codex))
        self.terminal = use(patch.object(m.linux_console, 'read_usage', return_value=('ok', {
            'weekly': {'used': 5, 'reset': ''}, 'session': {'used': 0, 'reset': ''}})))
        self.accounts = {'x': normalize({'weekly': {'used': 1}, 'source': 'server-grok'})}
        self.hub = use(patch.object(m.ingest, 'exchange', side_effect=self.exchange))
        self.systemd = use(patch.object(m.subprocess, 'check_output', side_effect=self.units))

    def login(self, cmd, *, env, **kwargs):
        if cmd[1:] == ['login', 'status']:
            return subprocess.CompletedProcess(cmd, 0, b'', b'Logged in using ChatGPT')
        self.assertEqual(cmd[1:], ['auth', 'status', '--json'])
        slot = Path(env["CLAUDE_CONFIG_DIR"]).name
        response = {'loggedIn':True, 'authMethod':'claude.ai', 'email':slot+'@test.invalid'}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(response).encode(), b'')

    def read_codex(self, exe, *, cwd, env):
        self.assertEqual(cwd, m.STATE/'quota-gpt')
        self.assertEqual(env['CODEX_HOME'], str(m.CONFIG/'profiles/gpt'))
        return {'weekly':{'used': 17, 'reset_at':None}, 'session':None,
                'source':'codex-app-server', 'observed_at':self.now.return_value}

    def exchange(self, changes):
        self.accounts.update(changes)
        return {'schema': 1, 'demo': False, 'accounts': dict(self.accounts)}

    def units(self, args, **kwargs):
        return {'is-active': 'active', 'is-enabled':'enabled', 'show':
                'LoadState=loaded\nResult=success\nExecMainStatus=0\nExecMainExitTimestampMonotonic=20\n'}[args[2]]

    def test_profile_separation(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY':'dummy','CLAUDE_CONFIG_DIR':'other',
                                    'USAGE_WRITE_TOKEN':'dummy','CODEX_HOME':'other'}):
            for slot in m.SLOTS:
                exe, cwd, env = m.client(slot)
                self.assertEqual(exe, m.BIN/('codex' if slot == 'gpt' else 'claude'))
                self.assertEqual(cwd, m.STATE/('quota-'+slot))
                profile = 'CODEX_HOME' if slot == 'gpt' else 'CLAUDE_CONFIG_DIR'
                self.assertEqual(env[profile], str(m.CONFIG/'profiles'/slot))
                self.assertNotIn('dummy', env.values())
                self.assertNotIn('other', env.values())
                self.assertEqual(m.login_status(slot), 'ok')

    def test_missing_signed_out_or_duplicate_profile(self):
        self.assertFalse(m.latest('claude2'))
        self.pins.unlink()
        self.assertEqual(m.login_status('claude1'), 'check-pins')
        self.pins.write_text(json.dumps({k:{'email':'a'*64} for k in ('claude1','claude2')}))
        self.assertEqual(m.login_status('claude1'), 'check-pins')
        self.pins.write_text(json.dumps({'claude1':{'email':'a'*64}, 'claude2':{'email':'b'*64}}))
        self.assertEqual(m._observe('claude2'), ('wrong-account', None))
        self.cli.side_effect = None
        self.cli.return_value = subprocess.CompletedProcess([],1,b'',b'not signed in')
        self.assertEqual(m._observe('claude1'), ('signed-out', None))
        self.cli.return_value = subprocess.CompletedProcess([],0,b'Logged in using API key',b'')
        self.assertEqual(m._observe('gpt'), ('wrong-account', None))
        self.cli.return_value = subprocess.CompletedProcess([],0,b'Not logged in using ChatGPT',b'')
        self.assertEqual(m._observe('gpt'), ('wrong-account', None))
        self.terminal.assert_not_called()
        self.codex.assert_not_called()
        self.hub.assert_not_called()

    def test_login_switch_mid_check(self):
        with patch.object(m, 'login_status', side_effect=['ok','wrong-account']):
            self.assertEqual(m._observe('claude2'), ('profile-changed', None))
        self.hub.assert_not_called()

    def test_scheduler_and_privacy(self):
        self.assertFalse(m.ready())
        self.assertTrue(m.refresh())
        self.assertTrue(m.ready())
        self.assertEqual(self.accounts['claude1']['source'],'server-claude')
        self.assertEqual(self.accounts['gpt']['source'],'server-codex')
        self.assertEqual(self.accounts['gpt']['session'], {'used':None,'reset_at':None})
        self.assertNotIn('test.invalid', (m.STATE/'meters.json').read_text()+self.out.getvalue())
        self.now.return_value += 120
        self.assertTrue(m.refresh())
        self.assertEqual(self.terminal.call_count, 2)
        self.assertEqual(self.codex.call_count, 2)
        self.now.return_value += 480
        self.assertTrue(m.refresh())
        self.assertEqual(self.terminal.call_count, 4)
        self.now.return_value += 10
        self.assertTrue(m.refresh(force=True))
        self.assertEqual(self.terminal.call_count, 6)

    def test_no_credit_for_a_pc_readback(self):
        def different_reader(changes):
            snap = self.exchange(changes)
            if not changes and 'claude1' in self.accounts:
                snap['accounts']['claude1'] = dict(self.accounts['claude1'],source='claude-cli')
            return snap
        self.hub.side_effect = different_reader
        self.assertFalse(m.refresh())
        self.assertEqual(m._load()['claude1']['status'], 'verify-failed')
        self.assertFalse(m.latest('claude1'))
        self.assertTrue(m.latest('claude2'))
        self.assertTrue(m.latest('gpt'))
        self.assertFalse(m.ready())

    def test_failure_does_not_renew_or_keep_last_proof(self):
        self.assertTrue(m.refresh())
        prior = self.accounts['gpt']['observed_at']
        self.codex.side_effect = RuntimeError('private sample')
        self.now.return_value += 20
        self.assertFalse(m.refresh(force=True))
        self.assertFalse(m.latest('gpt'))
        self.assertTrue(m.latest('claude1'))
        self.assertEqual(self.accounts['gpt']['observed_at'], prior)
        self.assertFalse(m.ready())
        self.assertNotIn('private sample', (m.STATE/'meters.json').read_text()+self.out.getvalue())

    def test_cutover_rejects_offline_units_and_stale_or_reset_data(self):
        self.assertTrue(m.refresh())
        self.systemd.side_effect = None
        self.systemd.return_value = 'disabled'
        self.assertFalse(m.ready())
        self.systemd.side_effect = self.units
        self.accounts['x']['weekly']['reset_at'] = self.now.return_value
        self.assertFalse(m.ready())
        self.accounts['x']['weekly']['reset_at'] = None
        self.accounts['x']['observed_at'] -= 2000
        self.assertFalse(m.ready())
        self.accounts['x']['observed_at'] = self.now.return_value
        self.assertTrue(m.ready())
        self.now.return_value += 400
        self.assertFalse(m.ready())
        self.assertFalse(m.latest('gpt'))
        self.assertTrue(m.latest('claude1'))
        self.now.return_value += 600
        self.assertFalse(m.latest('claude1'))

    def test_final_snapshot_must_match_every_server_publication(self):
        self.assertTrue(m.refresh())
        self.assertTrue(m.ready())
        original=self.accounts['gpt']
        self.accounts.pop('gpt')
        self.assertFalse(m.ready())
        self.accounts['gpt']=original
        self.accounts['x']['source']='grok-usage'
        self.assertFalse(m.ready())


if __name__ == '__main__':
    unittest.main()
