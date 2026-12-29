import io
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import time
import ingest
import ipaddress
from install_hub import private_lan
from hub import Store, normalize
from codex_collector import extract
from claude_statusline import parse_status

class Tests(unittest.TestCase):
    def test_private_lan_scope(self):
        for ip in ("10.2.3.4","172.16.1.2","192.168.0.2"):
            self.assertTrue(private_lan(ipaddress.ip_address(ip)))
        for ip in ("0.0.0.0","127.0.0.1","169.254.1.2","8.8.8.8","::1","100.64.1.2","192.0.2.3"):
            self.assertFalse(private_lan(ipaddress.ip_address(ip)))
    def test_unknown_and_demo(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            s=Store(Path(d)/"s.json")
            self.assertIsNone(s.snapshot()["accounts"]["x"]["weekly"]["used"])
            self.assertTrue(s.snapshot(True)["demo"])
            self.assertIsNone(s.snapshot()["accounts"]["x"]["weekly"]["used"])
    def test_roundtrip_and_old_observation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            p=Path(d)/"s.json"; s=Store(p); now=int(time.time())
            s.update("claude1", {"weekly":{"used":72},"observed_at":now})
            self.assertEqual(Store(p).snapshot()["accounts"]["claude1"]["weekly"]["used"],72)
            with self.assertRaises(ValueError): s.update("claude1", {"observed_at":now-1})
    def test_invalid(self):
        for v in [-1,101,False,"30"]:
            with self.assertRaises(ValueError): normalize({"weekly":{"used":v}})
        with self.assertRaises(ValueError):
            normalize({"weekly":{"used":33},"observed_at":0})
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            p=Path(d)/"s.json"
            p.write_text(json.dumps({"gpt":{"weekly":{"used":33},"observed_at":0}}))
            self.assertIsNone(Store(p).snapshot()["accounts"]["gpt"]["weekly"]["used"])

    def test_optional_antigravity_roundtrip(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            p = Path(d)/"s.json"
            store = Store(p)
            store.update("gpt", {"weekly":{"used":72}})
            original = Store(p).snapshot()["accounts"]
            self.assertEqual(set(original), {"claude1","claude2","gpt","x"})
            self.assertIn("gemini", store.snapshot(True)["accounts"])
            self.assertNotIn("gemini", store.snapshot()["accounts"])
            now = int(time.time())
            record = {"source":"antigravity","observed_at":now,
                      "weekly":{"used":0,"reset_at":now+9000},
                      "session":{"used":100,"reset_at":None}}
            store.update("gemini", record)
            with self.assertRaises(ValueError):
                store.update("gemini", dict(record, observed_at=now-1))
            self.assertEqual(Store(p).snapshot()["accounts"], {**original,"gemini":record})
            for broken in (None, {}, dict(record, source="manual"), dict(record, session={"used":-2})):
                p.write_text(json.dumps({**original, "gemini":broken}), encoding="utf-8")
                self.assertEqual(Store(p).snapshot()["accounts"],original)

    def test_antigravity_no_fabricated_or_misdirected_quota(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            store = Store(Path(d)/"s.json")
            record = {"source":"antigravity","session":{"used":5}}
            for key, bad in (("x",record), ("gemini",dict(record,source="grok-usage")),
                             ("gemini",dict(record,session=None)), ("antigravity",record)):
                with self.assertRaises(ValueError):
                    store.update(key, bad)
            self.assertNotIn("gemini", store.snapshot()["accounts"])
            store.update("gemini",record)
            self.assertEqual(store.snapshot()["accounts"]["gemini"]["weekly"],
                             {"used":None,"reset_at":None})

    def test_ingest_first_antigravity_reading_and_skip_duplicate(self):
        # Exercise the SSH exchange through an in-memory substitute for the HTTP connection.
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            store = Store(Path(d)/"s.json")
            posts = []
            def fake_request(req, timeout):
                if req.get_method() == "POST":
                    body = json.loads(req.data)
                    store.update(body["account"],body["record"])
                    posts.append(body["account"])
                    return io.BytesIO(b'{"ok":true}')
                return io.BytesIO(json.dumps(store.snapshot()).encode())
            keys = {"USAGE_READ_TOKEN":"dummy1","USAGE_WRITE_TOKEN":"dummy2"}
            with patch.object(ingest,"config",return_value=("http://localhost",keys)), \
                 patch.object(ingest.http,"build_opener") as opener:
                opener.return_value.open.side_effect = fake_request
                record = {"source":"antigravity","session":{"used":0},"observed_at":1234}
                result = ingest.exchange({"gemini":record})
                self.assertEqual(result["accounts"]["gemini"]["session"]["used"],0)
                ingest.exchange({"gemini":record})
                self.assertEqual(posts,["gemini"])
                with self.assertRaises(ValueError):
                    ingest.exchange({"antigravity":record})
    def test_codex_reordered_windows(self):
        r=extract({"rateLimits":{"secondary":{"usedPercent":3,"windowDurationMins":300},"primary":{"usedPercent":27,"windowDurationMins":10080}}})
        self.assertEqual(r["weekly"]["used"],27); self.assertEqual(r["session"]["used"],3)
    def test_claude(self):
        r=parse_status({"rate_limits":{"five_hour":{"used_percentage":12.5,"resets_at":1500000000}}})
        self.assertEqual(r["session"]["used"],13); self.assertIsNone(r["weekly"])
        self.assertIsNone(parse_status({}))

if __name__=="__main__": unittest.main()
