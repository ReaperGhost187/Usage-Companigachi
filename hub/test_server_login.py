"""Offline setup tests. All account clients, SSH calls and scheduler actions are mocked."""
from contextlib import nullcontext, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch


HERE = Path(__file__).resolve().parent


class WizardTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock(return_value=(Path('/bin/example'), Path('/mock/empty'), {}))
        self.meters = SimpleNamespace(SLOTS=('claude1', 'claude2', 'gpt'), CONFIG=Path('/mock'),
                                      client=self.client, login_status=Mock(return_value='ok'),
                                      latest=Mock(return_value=False))
        spec = importlib.util.spec_from_file_location('offline_login', HERE/'server_login.py')
        self.w = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'server_meters':self.meters}):
            spec.loader.exec_module(self.w)
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(self.w, 'setup_lock', return_value=nullcontext()))
        self.enterContext(patch.object(self.w, 'directory'))
        self.enterContext(patch.object(self.w.sys.stdin, 'isatty', return_value=True))
        self.enterContext(patch.object(self.output, 'isatty', return_value=True))
        self.ask = self.enterContext(patch('builtins.input', return_value=''))
        self.runcli = self.enterContext(patch('subprocess.run', return_value=SimpleNamespace(returncode=0)))

    def test_no_redirected_auto_login(self):
        with patch.object(self.w.sys.stdin, 'isatty', return_value=False):
            with self.assertRaises(self.w.SetupError):
                self.w.run()
        self.runcli.assert_not_called()

    @unittest.skipUnless(os.name=="posix", "Linux enrollment hard-link test")
    def test_first_run_enrollment_distinct_and_non_overwriting(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            self.meters.CONFIG = Path(folder)
            def response(email):
                return SimpleNamespace(returncode=0, stdout=json.dumps(
                    {"loggedIn":True,"authMethod":"claude.ai","email":email}).encode())
            self.runcli.side_effect = [SimpleNamespace(returncode=0), response("one@test.invalid"),
                                       SimpleNamespace(returncode=0), response("two@test.invalid")]
            self.assertEqual(self.w.enroll_claude(),0)
            path=Path(folder)/"account-pins.json"
            contents=path.read_text()
            self.assertNotIn("@",contents)
            self.assertNotEqual(json.loads(contents)["claude1"],json.loads(contents)["claude2"])
            with self.assertRaises(self.w.SetupError):
                self.w.enroll_claude()
            self.assertEqual(path.read_text(),contents)

    def test_first_run_duplicate_rejected(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            self.meters.CONFIG = Path(folder)
            response=SimpleNamespace(returncode=0,stdout=b'{"loggedIn":true,"authMethod":"claude.ai","email":"same@test.invalid"}')
            self.runcli.side_effect = [SimpleNamespace(returncode=0), response,
                                       SimpleNamespace(returncode=0), response]
            with self.assertRaises(self.w.SetupError):
                self.w.enroll_claude()
            self.assertFalse((Path(folder)/"account-pins.json").exists())

    def test_correct_login_skips_profiles_but_requires_proof(self):
        self.meters.latest.return_value=True
        self.assertEqual(self.w.run(),0)
        self.assertEqual([row.args[0][-1] for row in self.runcli.call_args_list],
                         ['--force','--ready'])
        self.ask.assert_not_called()
        self.assertEqual(self.meters.login_status.call_args_list,
                         [call('claude1'),call('claude2'),call('gpt')])

    def test_wrong_login_stops_before_claude_or_cutover(self):
        self.meters.login_status.side_effect=['signed-out','wrong-account']
        with self.assertRaises(self.w.SetupError):
            self.w.run()
        self.runcli.assert_called_once()
        self.assertEqual(self.runcli.call_args.args[0][1:],['auth','login','--claudeai'])
        for key in ('stdin','stdout','stderr','capture_output','input'):
            self.assertNotIn(key,self.runcli.call_args.kwargs)

    def test_ssh_fallback_requires_explicit_request(self):
        self.meters.login_status.return_value='signed-out'
        with self.assertRaises(self.w.SetupError):
            self.w.login('gpt',False)
        self.assertEqual(self.runcli.call_args.args[0][1:],['login','--device-auth'])
        self.ask.return_value='browser'
        self.assertEqual(self.w.login('gpt',False),42)
        self.meters.login_status.side_effect=['signed-out','ok']
        self.assertEqual(self.w.run(browser=True),0)
        self.assertEqual(self.runcli.call_args_list[-3].args[0][1:],['login'])

    def test_per_profile_manual_review_and_force_fail(self):
        self.meters.login_status.side_effect=['signed-out','ok','ok']
        self.w.login('claude1',False)
        self.assertEqual(self.runcli.call_args.args[0][1:],
                         ['--strict-mcp-config','--no-chrome','--setting-sources','user','--tools='])
        self.ask.assert_called_once()
        self.meters.login_status.side_effect=None
        self.meters.latest.return_value=True
        self.runcli.reset_mock()
        self.runcli.return_value=SimpleNamespace(returncode=1)
        with self.assertRaises(self.w.SetupError):
            self.w.run()
        self.runcli.assert_called_once()
        self.assertEqual(self.runcli.call_args.args[0][-1],'--force')


@unittest.skipUnless(os.name=='nt' and shutil.which('powershell.exe'), 'Windows launcher test')
class HandoffTests(unittest.TestCase):
    def test_handoff_requires_independent_proof_and_expected_task(self):
        # Replace all platform operations before parsing the launcher body.
        source=(HERE/'Connect-UsagePulseServer.ps1').read_text(encoding='utf-8')
        for original,stub in (('ssh.exe','Invoke-FakeSSH'),('Get-ScheduledTask','Get-FakeTask'),
                              ('Disable-ScheduledTask','Disable-FakeTask'),('Read-Host','Read-Fake')):
            self.assertIn(original,source)
            source=source.replace(original,stub)
        prelude=r'''
$env:LOCALAPPDATA='C:\Mock'
$script:state='Ready'
$script:calls=0
function Invoke-FakeSSH {
    Write-Host "SSH $args"
    $global:LASTEXITCODE=$script:codes[$script:calls]
    $script:calls++
}
function Get-FakeTask {
    [pscustomobject]@{State=$script:state; Actions=@([pscustomobject]@{
       Execute='C:\Mock\pythonw.exe';Arguments=$script:taskArgs})}
}
function Disable-FakeTask { Write-Host "DISABLED $args"; $script:state='Disabled' }
function Read-Fake {}
'''
        for codes, other, check, count in (('1',False,False,0),('0,1',False,False,0),
                                           ('0,0',True,False,0),('0,0',False,False,1),
                                           ('42,0,0',False,False,1),('0',False,True,0)):
            with self.subTest(codes=codes, other=other, check=check):
                script='unrelated.py' if other else 'refresh.py'
                env=fr"""$script:taskArgs='"C:\Mock\UsagePulse\collector\{script}"'
$script:codes=@({codes})
"""
                cmd=prelude+env+'& {\n'+source+'\n}'+(' -CheckOnly' if check else '')
                p=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',cmd],
                                 timeout=20,capture_output=True,text=True,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
                self.assertEqual(p.stdout.count('SSH '), len(codes.split(',')),p.stdout+p.stderr)
                self.assertEqual(p.stdout.count('DISABLED '),count,p.stdout+p.stderr)
                if count:
                    self.assertIn('Usage Pulse - quota refresh', p.stdout)
                    self.assertLess(p.stdout.index('--ready'),p.stdout.index('DISABLED '))
                if check:
                    self.assertNotIn('server_login.py',p.stdout)
                if codes.startswith('42'):
                    self.assertIn('127.0.0.1:1455:127.0.0.1:1455',p.stdout)


if __name__=='__main__':
    unittest.main()
