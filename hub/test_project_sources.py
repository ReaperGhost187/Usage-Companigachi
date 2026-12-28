"""Offline client metadata fixtures, including overlapping Claude accounts."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from project_sources import collect


class Sources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.local = self.home / "AppData/Local"
        self.now = 1_800_000_000
        self.project = self.home / "Native"
        self.cli1 = self.local / "ClaudeCode-Account2/sessions"
        self.cli2 = self.home / ".claude/sessions"
        self.app1 = self.local / "Claude-Data/claude_pzs8sxrjxfjjc/claude-code-sessions/a/b"
        self.app2 = self.local / "Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude-Second/claude-code-sessions/a/b"
        self.grok = self.home / ".grok/agent-host-daemon/sessions"

    def rows(self):
        return list(collect(self.home, self.local, self.now))

    def write(self, path, **item):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"title": "private text", "prompt": "private text", **item}))

    def sql(self, relative, schema, rows):
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        try:
            db.execute("CREATE TABLE " + schema)
            db.executemany("INSERT INTO " + schema.split("(")[0] +
                           " VALUES (" + ",".join(["?"] * len(rows[0])) + ")", rows)
            db.commit()
        finally:
            db.close()

    def test_claude_profile_mapping_and_edge_time(self):
        for slot, cli, desktop in (("claude1", self.cli1, self.app1), ("claude2", self.cli2, self.app2)):
            self.write(cli / "test.json", cwd=str(self.project / slot),
                       updatedAt=(self.now - 3) * 1000, status="waiting")
            self.write(desktop / "test.json", cwd=str(self.project / slot),
                       lastActivityAt=self.now * 1000, lastTurnEdgeAt=(self.now - 2) * 1000)
        rows = self.rows()
        self.assertEqual(len(rows), 4)
        self.assertNotIn("private text", repr(rows))
        for slot in ("claude1", "claude2"):
            self.assertIn((slot, self.project / slot, self.now - 3, "claude-cli"), rows)
            self.assertIn((slot, self.project / slot, self.now - 2, "claude-desktop"), rows)

    def test_ignore_meter_and_bad_or_archived_sessions(self):
        for i, cwd in enumerate((self.local / "UsagePulse/collector", self.home / "quota-2",
                                 self.home / "quota-1", self.home / "quota-gpt", "bad\npath",
                                 "relative/repo", "//example.invalid/private")):
            self.write(self.cli1 / f"{i}.json", cwd=str(cwd), updatedAt=self.now * 1000)
        self.write(self.cli1 / "a.json", cwd=str(self.project), updatedAt=self.now, kind="subagent")
        self.write(self.app1 / "archived.json", cwd=str(self.project), isArchived=True, lastActivityAt=self.now)
        self.write(self.app1 / "x.enc", cwd=str(self.project), lastActivityAt=self.now)
        self.write(self.app1 / "x.enc.json", cwd=str(self.project), lastActivityAt=self.now)
        self.write(self.app1 / "nested.json", data={"cwd": str(self.project)}, lastActivityAt=self.now)
        self.write(self.app2 / "ok.json", cwd=str(self.project), lastActivityAt=self.now * 1000)
        self.write(self.cli1 / "future.json", cwd=str(self.project), updatedAt=self.now + 1)
        self.write(self.cli1 / "old.json", cwd=str(self.project), updatedAt=self.now - 604801)
        (self.cli1 / "broken.json").write_bytes(b"{\xff")
        self.assertEqual(self.rows(), [("claude2", self.project, self.now, "claude-desktop")])

    def test_codex_and_catalog(self):
        self.sql(".codex/state_5.sqlite",
                 "threads(cwd, updated_at, source, archived, agent_role, agent_path, title)",
                 [(str(self.project), self.now - 1, source, archived, role, agent, "private text")
                  for source, archived, role, agent in [
                      ("cli", 0, None, "/root"), ("vscode", 0, None, None),
                      ("vscode", 1, None, None), ("subagent", 0, None, None),
                      ("vscode", 0, "worker", None), ("cli", 0, None, "/root/nested")]])
        self.sql(".codex/sqlite/codex.db", "local_thread_catalog(cwd, source_updated_at, is_archived)",
                 [(str(self.project), (self.now - 2) * 1000, 0),
                  (str(self.project), self.now * 1000, 1)])
        self.assertCountEqual(self.rows(),
                              [("gpt", self.project, self.now - 1, "codex")] * 2 +
                              [("gpt", self.project, self.now - 2, "codex-catalog")])

    def test_single_grok_workspace_and_index(self):
        for i, paths in enumerate(([str(self.project)], ["/one", "/two"], [], None)):
            self.write(self.grok / str(i) / "meta.json", workspacePaths=paths, updatedAtMs=self.now * 1000)
        self.write(self.grok / "archived/meta.json", workspacePaths=[str(self.project)],
                   updatedAtMs=self.now * 1000, isArchived=True)
        self.write(self.grok / "unrelated/chat.json", workspacePaths=[str(self.project)],
                   updatedAtMs=self.now * 1000)
        iso = datetime.fromtimestamp(self.now - 10, timezone.utc).isoformat()
        self.sql(".grok/sessions/session_search.sqlite", "session_docs(cwd, updated_at, prompt)",
                 [(str(self.project), iso, "private text"), (str(self.project), "invalid", "")])
        self.assertCountEqual(self.rows(), [("x", self.project, self.now, "grok-build"),
                                            ("x", self.project, self.now - 10, "grok-index")])

    def antigravity(self, profile, rows):
        self.sql(".gemini/"+profile+"/conversation_summaries.db",
                 "conversation_summaries(workspace_uris, last_user_input_time, last_modified_time, "
                 "nesting_depth, parent_conversation_id, killed, step_count, status, title, preview)",
                 [(*row, "private title", "private text") for row in rows])

    def test_antigravity_uses_parent_turn_and_deduplicates_two_profiles(self):
        folder = self.project / "Lake Monitor"
        raw = json.dumps([folder.as_uri()])
        stamp = datetime.fromtimestamp(self.now - 71, timezone.utc).isoformat(sep=" ")
        row = (raw, stamp, self.now, 0, "", 0, 8, "CASCADE_RUN_STATUS_IDLE")
        self.antigravity("antigravity", [row, (raw, self.now - 501, *row[2:])])
        other = json.dumps([self.project.as_uri()])
        self.antigravity("antigravity-cli", [row, (other, self.now - 33, *row[2:])])
        self.assertCountEqual(self.rows(), [("gemini", folder, self.now - 71, "antigravity"),
                                            ("gemini", self.project, self.now - 33, "antigravity")])

    def test_antigravity_skips_unclear_or_unsafe_workspaces(self):
        p = self.project.as_uri()
        invalid = [None, "", "not JSON", json.dumps([]), json.dumps([p, p]), json.dumps(p)]
        invalid.extend(json.dumps([x]) for x in [
            1, {}, "relative", "file://server/share", "file:////server/share", p+"/../other",
            p+"/%2e%2e/other", p+"%5Cother", p+"%00", p+"%ZX", p+"?arg", p+"#branch",
            "file:///%2F%2Fhost/share", "vscode-remote://machine/private", p+"%FF"])
        self.antigravity("antigravity",
                         [(raw, self.now, self.now, 0, None, 0, 1, "idle") for raw in invalid])
        self.assertEqual(self.rows(), [])

    def test_antigravity_requires_real_user_activity_and_expected_schema(self):
        raw = json.dumps([self.project.as_uri()])
        rows = [(raw, stamp, self.now, 0, None, 0, 1, "idle")
                for stamp in (None, self.now - 86401, self.now + 1, "n/a")]
        for flags in [(1, None, 0, 8, "idle"), (0, "parent", 0, 8, "idle"), (0, None, 1, 8, "idle"),
                      (0, "", 0, 0, "idle"), (0, None, 0, 1, "CASCADE_RUN_STATUS_ARCHIVED")]:
            rows.append((raw, self.now, self.now, *flags))
        self.antigravity("antigravity-cli", rows)
        self.sql(".gemini/antigravity/conversation_summaries.db",
                 "conversation_summaries(workspace_uris, last_modified_time)", [(raw, self.now)])
        self.assertEqual(self.rows(), [])

    def test_tolerates_missing_broken_and_migrated_schemas(self):
        self.assertEqual(self.rows(), [])
        self.assertFalse((self.home / ".codex").exists())
        self.sql(".codex/state_5.sqlite", "threads(cwd, updated_at)", [(str(self.project), self.now)])
        db = self.home / ".codex/sqlite/codex.db"
        db.parent.mkdir(parents=True)
        db.write_bytes(b"not sqlite")
        self.write(self.cli2 / "active.json", cwd=str(self.project), updatedAt=self.now)
        self.assertEqual(self.rows(), [("claude2", self.project, self.now, "claude-cli")])


if __name__ == "__main__":
    unittest.main()
