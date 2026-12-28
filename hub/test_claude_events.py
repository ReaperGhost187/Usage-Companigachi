"""Check Claude's cached response events without calling any account or service."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import call, patch

import claude_statusline as status
import pc_feed


class ClaudeEvents(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        state = patch.object(pc_feed, "STATE", self.state)
        state.start()
        self.addCleanup(state.stop)

    def send(self, now, count, used=10, slot="claude1", session="private-session-id"):
        data = {"session_id": session, "transcript_path": "secret-path"}
        if count is not None:
            data["prompt_cache"] = {"requests": count}
        if used is not None:
            data["rate_limits"] = {"five_hour": {"used_percentage": used}}
        record = status.parse_status(data)
        if record:
            record["observed_at"] = now
        status.cache_status(slot, data, record)

    def reading(self, slot="claude1"):
        return json.loads((self.state / (slot + ".json")).read_text(encoding="utf-8"))

    def test_only_a_new_response_refreshes_equal_percentages(self):
        self.send(10, 1, 10.1)
        self.send(11, 1, 10.1)
        self.assertEqual(self.reading()["observed_at"], 10)
        self.send(20, 2, 10.2)
        self.assertEqual(self.reading()["observed_at"], 20)
        self.send(30, 1, 4)
        self.send(40, 2, 99)
        self.assertEqual(self.reading()["observed_at"], 20)
        self.assertEqual(self.reading()["session"]["used"], 10)

    def test_first_response_and_profile_isolation(self):
        for slot in ("claude1", "claude2"):
            self.send(10, None, slot=slot)
            self.send(20, None, None, slot=slot)
            self.send(30, 1, slot=slot)
            self.assertEqual(self.reading(slot)["observed_at"], 30)
        self.send(40, 2, slot="claude2")
        self.assertEqual(self.reading()["observed_at"], 30)
        self.assertEqual(self.reading("claude2")["observed_at"], 40)

    def test_project_signal_requires_new_response_and_keeps_profiles_separate(self):
        with patch("project_watch.note") as note, patch.dict(os.environ, {"USAGE_PULSE_METER":"0"}):
            for slot in ("claude1", "claude2"):
                payload = {"session_id":"same-id", "workspace":{"project_dir":slot+"-project"},
                           "rate_limits":{"five_hour":{"used_percentage":3}}}
                for at, count in ((10,5),(11,5),(12,6),(13,6),(14,7)):
                    os.environ["USAGE_PULSE_METER"] = "1" if at==14 else "0"
                    payload["prompt_cache"] = {"requests":count}
                    record = status.parse_status(payload)
                    record["observed_at"] = at
                    status.cache_status(slot,payload,record)
            self.assertEqual(note.call_args_list, [
                call("claude1","claude1-project",12), call("claude2","claude2-project",12)])

    def test_resume_and_missing_quota_are_conservative(self):
        self.send(10, 1)
        self.send(20, 44, 1, session="resumed")
        self.send(30, 45, None, session="resumed")
        self.send(40, 45, 1, session="resumed")
        self.assertEqual(self.reading()["observed_at"], 10)
        self.send(50, 46, 5, session="resumed")
        self.assertEqual(self.reading()["observed_at"], 50)

    def test_legacy_or_invalid_counter_never_confirms_an_unchanged_number(self):
        self.send(10, None)
        for count in (None, 0, -1, True, 1.5, "3", 2**63):
            self.send(20, count)
        self.send(30, 1, session=None)
        self.assertEqual(self.reading()["observed_at"], 10)
        self.send(40, None, 15)
        self.assertEqual(self.reading()["observed_at"], 40)

    def test_parallel_redraws_confirm_once(self):
        self.send(10, 1)
        with patch.object(pc_feed, "cache", wraps=pc_feed.cache) as save:
            with ThreadPoolExecutor(max_workers=4) as workers:
                list(workers.map(lambda _: self.send(20, 2), range(6)))
            self.assertEqual(save.call_count, 1)
            self.assertEqual(self.reading()["observed_at"], 20)

    def test_private_and_bounded_state(self):
        with patch.object(status, "MAX_SESSIONS", 3):
            for i in range(5):
                self.send(10 + i, 1, session="private-session-id-" + str(i))
        with closing(sqlite3.connect(self.state / "claude-events.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM counts").fetchone()[0], 3)
        for path in self.state.iterdir():
            contents = path.read_bytes()
            self.assertNotIn(b"private-session-id", contents)
            self.assertNotIn(b"secret-path", contents)
        self.assertEqual(set(self.reading()), {"session", "weekly", "source", "observed_at"})


if __name__ == "__main__":
    unittest.main()
