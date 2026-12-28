"""Offline tests using representative agy usage data. No account or network calls."""
from contextlib import redirect_stdout
from datetime import datetime
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import antigravity_meter as meter


NOW = int(datetime.fromisoformat("2026-12-28T20:29:00+00:00").timestamp())
WEEKLY = {"id":"gemini-weekly", "window":"weekly", "remaining_fraction":0.9653208255767822,
          "reset_time":"2026-12-30T20:29:16Z"}
SESSION = {"id":"gemini-5h", "window":"5h", "remaining_fraction":0.9634983539581299,
           "reset_time":"2026-12-29T01:23:55Z"}


def payload(*buckets):
    return {"status":"SUCCESS", "num_turns":0, "command":{"name":"usage","data":{"groups":[
        {"name":"Other Models","buckets":[dict(SESSION, remaining_fraction=0)]},
        {"name":"Gemini Models","buckets":list(buckets)}]}}}


class ParseTests(unittest.TestCase):
    def test_only_gemini_model_pair(self):
        result = meter.extract(payload(SESSION, {"id":"other-models"}, WEEKLY), NOW)
        self.assertEqual(result, {
            "source":"antigravity","observed_at":NOW,
            "weekly":{"used":3, "reset_at":NOW+172816},
            "session":{"used":4, "reset_at":NOW+17695}})

    def test_limits_rounding_and_idle_reset(self):
        for fraction, used in ((0,100), (0.965,4), (1,0)):
            result = meter.extract(payload(dict(WEEKLY,remaining_fraction=fraction),
                                           {"id":"gemini-5h","window":"5h","remaining_fraction":1}), NOW)
            self.assertEqual(result["weekly"]["used"], used)
            self.assertEqual(result["session"], {"used":0, "reset_at":None})

    def test_incomplete_ambiguous_or_wrong_response(self):
        ok = payload(WEEKLY, SESSION)
        command = ok["command"]
        duplicate = payload(WEEKLY,SESSION)
        groups = duplicate["command"]["data"]["groups"]
        groups.append(groups[-1])
        for p in (None, [], {}, duplicate, dict(ok, status="ERROR"),dict(ok,num_turns=False),
                  dict(ok,num_turns=1), dict(ok,command=dict(command,name="prompt")),
                  dict(ok,command=dict(command,data={})),payload(WEEKLY),payload(SESSION),
                  payload(WEEKLY,SESSION,WEEKLY),payload(dict(WEEKLY,window="5h"),SESSION),
                  payload(WEEKLY,dict(SESSION,id="other-models")),payload(WEEKLY,SESSION,None)):
            with self.subTest(p=p), self.assertRaises(ValueError):
                meter.extract(p,NOW)

    def test_reject_bad_quota_or_expired_reset(self):
        for k,values in (
            ("remaining_fraction",[None, False, "0.5", -0.01,1.01,float("inf"),float("nan")]),
            ("reset_time",[None, "", 0, "2026-12-30T20:29:16", "2026-12-20T20:29:16Z",
                           "2026-12-28T20:29:00Z","2026-15-30T20:29:16Z"])):
            for v in values:
                with self.subTest(k=k, v=v), self.assertRaises(ValueError):
                    meter.extract(payload(dict(WEEKLY,**{k:v}),SESSION),NOW)


class ClientTests(unittest.TestCase):
    def setUp(self):
        def use(p):
            self.addCleanup(p.stop)
            return p.start()
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name).resolve() / "quota-gemini"
        use(patch.object(meter, "WORKSPACE", self.cwd))
        use(patch("time.time", return_value=NOW))
        self.cli = use(patch.object(meter.subprocess, "run"))
        self.hub = use(patch.object(meter.ingest,"exchange"))
        self.data = payload(WEEKLY,SESSION)
        self.cli.return_value.stdout = json.dumps(dict(self.data, private="never-log")).encode()
        self.cli.return_value.stderr = b"never-log"
        self.result = meter.extract(self.data, NOW)
        self.hub.return_value = {"schema":1,"demo":False,"accounts":{"gemini":self.result}}

    def run_main(self, *args):
        text = io.StringIO()
        with redirect_stdout(text):
            status = meter.main(list(args))
        self.assertNotIn("never-log", text.getvalue())
        if status == 0:
            self.assertIn("weekly=3% 5h=4%",text.getvalue())
        return status

    def test_check_does_not_send(self):
        with patch.dict(meter.os.environ, {"GEMINI_API_KEY":"never-log", "USAGE_READ_TOKEN":"never-log"}):
            self.assertEqual(self.run_main("--check"), 0)
        self.hub.assert_not_called()
        calls = self.cli.call_args_list
        self.assertEqual([c.args[0] for c in calls], [[str(meter.BIN/"agy"), "login", "--status"],
                                                      [str(meter.BIN/"agy"), "usage", "--json"]])
        self.assertTrue(self.cwd.is_dir())
        for c in calls:
            self.assertEqual(c.kwargs["cwd"],self.cwd)
            self.assertEqual(c.kwargs["stdin"],subprocess.DEVNULL)
            self.assertEqual(c.kwargs["stderr"],subprocess.DEVNULL)
            self.assertTrue(c.kwargs["check"])
            self.assertNotIn("never-log", c.kwargs["env"].values())
            self.assertEqual(c.kwargs["env"]["SSH_CONNECTION"],"headless")

    def test_publish_and_verify(self):
        self.assertEqual(self.run_main(),0)
        self.hub.assert_called_once_with({"gemini":self.result})
        self.hub.return_value["accounts"] = {}
        self.assertEqual(self.run_main(),1)
        self.hub.side_effect = ValueError("never-log")
        self.assertEqual(self.run_main(),1)

    def test_failure_does_not_publish_or_expose_details(self):
        self.cli.side_effect = subprocess.CalledProcessError(1,"never-log")
        self.assertEqual(self.run_main(),1)
        self.assertEqual(self.cli.call_count,1)
        self.cli.side_effect = [None,subprocess.TimeoutExpired("never-log",25)]
        self.assertEqual(self.run_main(),1)
        self.cli.side_effect = None
        self.cli.return_value.stdout = b'{"status":"never-log","status":"SUCCESS"}'
        self.assertEqual(self.run_main(),1)
        self.hub.assert_not_called()


if __name__ == "__main__":
    unittest.main()
