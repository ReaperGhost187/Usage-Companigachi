import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
import pc_feed
from desktop_usage import normalize,reset_epoch
from install_profiles import configure
from claude_statusline import parse_status

class TestFeed(unittest.TestCase):
    def test_optional_server_only_gemini(self):
        with patch.object(pc_feed.subprocess,'run') as run:
            run.return_value.returncode=0
            for keys in (pc_feed.ACCOUNTS,pc_feed.ACCOUNTS+('gemini',),('gemini',),pc_feed.ACCOUNTS+('other',)):
                snap={'schema':1,'demo':False,'accounts':dict.fromkeys(keys,{})}
                run.return_value.stdout=json.dumps(snap)
                if len(keys)>=4 and 'other' not in keys:
                    self.assertEqual(pc_feed.exchange({'gemini':{}}),snap)
                    self.assertEqual(json.loads(run.call_args.kwargs['input']),{})
                else:
                    with self.assertRaises(RuntimeError):pc_feed.exchange({})
    def test_local_resets(self):
        t=int(datetime(2026,12,27,21,46).timestamp())
        self.assertEqual(reset_epoch('Resets Mon 1:10 AM',t),int(datetime(2026,12,28,1,10).timestamp()))
        self.assertEqual(reset_epoch('Resets Saturday 6:00 AM',t),int(datetime(2027,1,2,6).timestamp()))
        self.assertIsNone(reset_epoch('Resets in 7 days',t))
        self.assertIsNone(normalize('claude1',{'session':{'used':0,'reset':'Resets Wednesday 9:00 PM'}},t)['session']['reset_at'])
    def test_profile_isolation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            a=Path(tmp)/'a'; b=Path(tmp)/'b'
            for folder in (a,b):
                folder.mkdir()
                (folder/'settings.json').write_text('{"unrelated":true}')
            for name,p in [('claude1',a),('claude2',b)]:
                configure(p,name)
                text=(p/'settings.json').read_text()
                self.assertIn(name+' --cache',text)
                self.assertTrue(json.loads(text)['unrelated'])
                self.assertEqual(configure(p,name),'already installed')
                self.assertEqual(len(list(p.glob('*.bak'))),1)
            (b/'settings.json').write_text('{"statusLine":{"command":"custom"}}')
            self.assertEqual(configure(b,'claude2'),'existing status line kept')
    def test_no_session_contents(self):
        r=parse_status({'transcript_path':'sensitive','rate_limits':{'five_hour':{'used_percentage':0}}})
        self.assertEqual(r['session']['used'],0)
        self.assertIsNone(r['weekly'])
        self.assertNotIn('sensitive',json.dumps(r))
        with self.assertRaises(ValueError):pc_feed.check_record(dict(r,source='unrecognized'))
        with self.assertRaises(ValueError):pc_feed.check_record(dict(r,session={'used':200}))
    def test_cache_not_freshened_on_repaint(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp,patch.object(pc_feed,'STATE',Path(tmp)):
            v={'weekly':{'used':20}}
            pc_feed.cache('x',normalize('x',v,50))
            pc_feed.cache('x',normalize('x',v,100))
            path=Path(tmp)/'x.json'
            self.assertEqual(json.loads(path.read_text())['observed_at'],50)
            pc_feed.cache('x',normalize('x',v,110),explicit=True)
            self.assertEqual(json.loads(path.read_text())['observed_at'],110)
            self.assertIsNone(json.loads(path.read_text())['weekly']['reset_at'])

if __name__=='__main__':unittest.main()
