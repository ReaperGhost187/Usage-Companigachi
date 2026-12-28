"""Exercise the optional activity feed without server credentials or sockets."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import activity
from hub import Store


class ActivityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "state" / "activity.json"
        self.hub = Store(self.path.with_name("usage.json"))
        clock = patch("time.time", return_value=1_800_000_000)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.now = self.clock.return_value

    def record(self, project, at, kind="shipped", slot="gpt"):
        activity.update(self.path, dict(slot=slot, kind=kind, project=project, at=at))

    def history(self):
        return activity.snapshot_activity(self.path, self.clock.return_value, include_shared=True)

    def test_snapshot_is_optional_and_separate(self):
        self.hub.update("gpt", {"session":{"used":18}, "observed_at":self.now - 3600})
        before = self.hub.snapshot()
        self.assertNotIn("activity", before)
        self.record("Pulse", self.now - 90, slot="shared")
        self.assertEqual(self.hub.snapshot(), before)
        self.record("Workbench", self.now, "coding")
        result = self.hub.snapshot()
        live = result.pop("activity")
        self.assertEqual(before, result)
        self.assertEqual(set(live), {"gpt"})
        self.assertEqual(self.history()["shared"]["shipped"], "Pulse")
        self.assertNotIn("shipped", live["gpt"])
        self.assertNotIn("activity", self.hub.snapshot(True))
        self.assertNotIn("activity", json.loads(self.hub.path.read_text()))
        self.assertEqual(Store(self.hub.path).snapshot()["activity"], live)

    def test_release_preserves_earlier_work_and_its_age(self):
        self.record("On the bench", self.now - 3600, "coding")
        self.record("Deployed", self.now - 60)
        self.record("Delayed work", self.now - 3700, "research")
        self.record("Earlier release", self.now - 90)
        self.record("On the bench", self.now - 3600, "coding")
        self.record("Deployed", self.now - 60)
        self.record("Another pet", self.now - 10, slot="x")
        self.record("Unassigned", self.now, slot="shared")
        live = Store(self.hub.path).snapshot()["activity"]
        self.assertEqual(set(live), {"gpt", "x"})
        self.assertEqual(live["gpt"], {
            "project":"On the bench", "at":self.now - 3600, "kind":"coding",
            "shipped":"Deployed", "shipped_at":self.now - 60, "shipped_7d":2})
        self.assertEqual(live["x"]["shipped"], "Another pet")
        self.assertEqual(self.history()["shared"]["shipped"], "Unassigned")
        # Work can advance independently of a more recent release.
        self.record("Second bench", self.now - 180, "working")
        updated = self.hub.snapshot()["activity"]["gpt"]
        self.assertEqual(updated, {**live["gpt"], "project":"Second bench",
                                   "kind":"working", "at":self.now - 180})

    def test_legacy_release_only_and_delayed_first_work(self):
        self.path.parent.mkdir()
        self.path.write_text(json.dumps({
            "claude1":{"kind":"shipped","project":"Original","at":self.now - 200},
            "claude2":{"kind":"working","project":"B","at":self.now - 10,
                       "shipped":"Other","shipped_at":self.now - 300}}))
        self.record("Later", self.now - 90, slot="claude1")
        self.record("Late retry", self.now - 150, slot="claude1")
        shipped = self.hub.snapshot()["activity"]["claude1"]
        self.assertEqual(shipped, {"project":"Later", "kind":"shipped",
                                   "at":self.now - 90, "shipped":"Later",
                                   "shipped_at":self.now - 90, "shipped_7d":3})
        self.record("A", self.now - 120, "research", "claude1")
        self.record("Newest", self.now, slot="claude2")
        live = self.hub.snapshot()["activity"]
        self.assertEqual(live["claude1"], {**shipped, "project":"A", "kind":"research",
                                           "at":self.now - 120})
        self.assertEqual(live["claude2"], {"project":"B", "kind":"working",
                                           "at":self.now - 10, "shipped":"Newest",
                                           "shipped_at":self.now, "shipped_7d":2})
        activity.update(self.path, clear="claude1")
        self.assertEqual(self.hub.snapshot()["activity"], {"claude2":live["claude2"]})

    def test_same_second_work_and_commit_arrive_in_either_order(self):
        for slot, kinds in (("gpt", ("shipped","coding")), ("x", ("coding","shipped"))):
            for kind in kinds:
                self.record("Radio", self.now, kind, slot)
            self.assertEqual(self.hub.snapshot()["activity"][slot], {
                "project":"Radio", "kind":"coding", "at":self.now,
                "shipped":"Radio", "shipped_at":self.now, "shipped_7d":1})

    def test_gemini_activity_precedes_usage_and_clears_independently(self):
        self.record("Another project", self.now-60)
        self.record("Workbench", self.now-30, kind="coding", slot="gemini")
        self.record("Local commit", self.now, slot="gemini")
        snap = self.hub.snapshot()
        self.assertNotIn("gemini", snap["accounts"])
        self.assertEqual(snap["activity"]["gemini"]["project"], "Workbench")
        self.assertEqual(snap["activity"]["gemini"]["shipped"], "Local commit")
        activity.update(self.path, clear="gemini")
        self.assertEqual(self.hub.snapshot()["activity"], {"gpt":snap["activity"]["gpt"]})

    def test_out_of_order_retries_and_rolling_week(self):
        self.record("Current", self.now, "working")
        self.record("Older", self.now - 5, "research")
        self.record("Beacon", self.now - 10)
        self.record("Beacon", self.now - 10)
        self.record("BEACON", self.now - 40)
        self.record("Radio", self.now - activity.WEEK + 1)
        self.record("Radar", self.now - activity.WEEK)
        self.assertEqual(self.hub.snapshot()["activity"]["gpt"], {
            "kind":"working", "project":"Current", "at":self.now,
            "shipped":"Beacon", "shipped_at":self.now - 10, "shipped_7d":2})
        self.clock.return_value += 1
        self.assertEqual(self.hub.snapshot()["activity"]["gpt"]["shipped_7d"], 1)
        self.clock.return_value += activity.WEEK
        last = self.hub.snapshot()["activity"]["gpt"]
        self.assertEqual(last["shipped_7d"], 0)
        self.assertEqual(last["shipped"], "Beacon")

    def test_invalid_events_never_overwrite_verified_release(self):
        event = dict(project="A B", kind="shipped", slot="x")
        activity.update(self.path, event)
        before = self.path.read_bytes()
        for fields in (dict(slot="other"), dict(kind="commit"), dict(at=True),
                       dict(at=self.now + 1), dict(at=-1), dict(at=5.2), dict(id="raw"),
                       *(dict(project=p) for p in ("", "../private", "C:\\Users", "name@host",
                                                   "fe9a7c2", "\nprivate", "a"*25, 2))):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                activity.update(self.path, {**event, **fields})
        self.assertEqual(self.path.read_bytes(), before)
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.path.parent.stat().st_mode & 0o777, 0o700)

    def test_fail_safe_on_malformed_or_missing_state(self):
        before = self.hub.snapshot()
        self.path.parent.mkdir()
        for damaged in (b"", b"{}", b"[]", b"\xff", b"{", b'{"x":null}', b" "*70000,
                        b'{"x":{"kind":"shipped","project":"A","at":false}}',
                        b'{"x":{"kind":"working","project":"A","at":1,"_recent":[]}}'):
            self.path.write_bytes(damaged)
            self.assertEqual(self.hub.snapshot(), before)
        self.path.write_text('{"shared":{"project":"Pulse","at":1,"kind":"shipped",'
                             '"logs":"private"},"gpt":null}')
        self.assertEqual(self.hub.snapshot(), before)
        result = self.history()
        self.assertEqual(set(result), {"shared"})
        self.assertNotIn("private", json.dumps(result))

    def test_interrupted_write_retains_previous_state(self):
        self.record("Good", self.now - 30)
        with patch("activity.os.replace", side_effect=OSError()), self.assertRaises(OSError):
            self.record("Missing", self.now)
        self.assertEqual(self.hub.snapshot()["activity"]["gpt"]["project"], "Good")
        self.assertFalse(list(self.path.parent.glob(".activity-*")))

    def test_multiple_writers(self):
        def record(slot):
            self.record("Build "+slot, self.now, slot=slot)
        with ThreadPoolExecutor(max_workers=3) as workers:
            list(workers.map(record, activity.SLOTS))
        self.assertEqual(set(self.hub.snapshot()["activity"]), set(activity.SLOTS) - {"shared"})
        self.assertEqual(set(self.history()), set(activity.SLOTS))

    def test_cli_and_stdin(self):
        event = b'{"slot":"claude1","kind":"coding","project":"Lab"}'
        output = io.StringIO()
        with patch.object(activity, "STATE", self.path), redirect_stdout(output), redirect_stderr(output):
            self.assertEqual(activity.main(["shared","shipped","Pulse","--at",str(self.now-1)]), 0)
            for payload, expected in ((event, 0), (b"{" + b"private"*200, 1), (b"oops", 1)):
                with patch("sys.stdin", io.TextIOWrapper(io.BytesIO(payload))):
                    self.assertEqual(activity.main(["--stdin"]), expected)
            self.assertEqual(set(self.hub.snapshot()["activity"]), {"claude1"})
            self.assertEqual(set(self.history()), {"shared","claude1"})
            self.assertEqual(activity.main(["--clear","claude1"]), 0)
            self.assertNotIn("activity", self.hub.snapshot())
            self.assertEqual(set(self.history()), {"shared"})
        self.assertNotIn("private", output.getvalue())


if __name__ == "__main__":
    unittest.main()
