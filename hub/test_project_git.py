"""Synthetic local Git metadata fixtures. No client, credentials or network."""
import json
from pathlib import Path
import tempfile
import unittest

from project_git import find_root, observe


class GitEvents(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "Project"
        self.git = self.root / ".git"
        self.git.mkdir(parents=True)
        (self.git / "HEAD").write_bytes(b"ref: refs/heads/main\n")
        self.head = self.git / "logs/HEAD"
        self.remote = self.git / "logs/refs/remotes/origin/private-branch"
        self.at = 1_800_000_000

    def entry(self, number, action, path=None, at=None, size=40):
        path = path or self.head
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = self.at if at is None else at
        line = (f"{number-1:0{size}x} {number:0{size}x} Person <private@example.test> "
                f"{stamp} -0800\t{action}\n")
        with path.open("ab") as f:
            f.write(line.encode())

    def test_baseline_and_append(self):
        (self.root / "src").mkdir()
        self.assertEqual(find_root(self.root / "src"), self.root)
        self.assertIsNone(find_root(self.home / "missing"))
        self.entry(1, "commit (initial): private-history")
        self.entry(2, "update by push", self.remote)
        state, events = observe(self.root, None, self.at)
        self.assertEqual(events, [])
        self.entry(3, "commit: private-feature")
        self.entry(4, "commit (amend): private-feature")
        self.entry(5, "commit (merge): more work", at=self.at + 1)
        self.entry(6, "cherry-pick: pick", at=self.at + 2)
        self.entry(7, "revert: undo", at=self.at + 3)
        state, events = observe(self.root, json.loads(json.dumps(state)), self.at + 5)
        self.assertEqual(events, [(self.at + n, "commit") for n in [0, 0, 1, 2, 3]])
        self.assertEqual(observe(self.root, state, self.at + 5)[1], [])
        self.assertNotIn("private", json.dumps(state))
        self.assertNotIn("Project", json.dumps(state))
        self.assertNotIn(f"{3:040x}", json.dumps(state))

    def test_first_commit_and_new_remote(self):
        state, _ = observe(self.root, None, self.at)
        self.entry(1, "commit (initial): start", size=64)
        self.entry(1, "update by push", self.remote, size=64)
        self.entry(2, "update by push", self.remote, size=64)
        state, events = observe(self.root, state, self.at)
        self.assertEqual(events, [(self.at, "commit"), (self.at, "push")])
        self.entry(1, "update by push", self.remote, size=64)
        self.assertFalse(observe(self.root, state, self.at)[1])

    def test_discovery_since_previous_successful_poll(self):
        self.entry(1, "commit: old", at=self.at - 121)
        self.entry(2, "commit: edge", at=self.at - 120)
        self.entry(3, "commit: same minute", at=self.at - 12)
        self.entry(3, "update by push", self.remote)
        self.entry(4, "commit: new")
        state, rows = observe(self.root, None, self.at, first_since=self.at - 120)
        self.assertEqual(rows, [(self.at - n, "commit") for n in (120, 12, 0)])
        self.assertFalse(observe(self.root, state, self.at, first_since=self.at - 120)[1])
        self.assertEqual(observe(self.root, {}, self.at, first_since=self.at)[1],
                         [(self.at, "commit"), (self.at, "push")])

    def test_no_replay_for_bad_discovery_time_or_rewritten_history(self):
        self.entry(1, "commit: historical")
        for since in (None, self.at + 1, self.at - 121, float(self.at), True, "time"):
            self.assertFalse(observe(self.root, None, self.at, first_since=since)[1])
        self.assertFalse(observe(self.root, {"id": "wrong"}, self.at, first_since=self.at)[1])
        state, _ = observe(self.root, None, self.at)
        self.head.write_bytes(b"")
        self.entry(2, "commit: rewritten")
        state, rows = observe(self.root, state, self.at, first_since=self.at - 30)
        self.assertFalse(rows)
        self.entry(3, "commit: later", at=self.at + 1)
        self.assertEqual(observe(self.root, state, self.at + 1)[1], [(self.at + 1, "commit")])

    def test_non_shipping_actions(self):
        state, _ = observe(self.root, None, self.at)
        for i, action in enumerate(("checkout: moving from x to y", "reset: moving to HEAD",
                                    "merge x: Fast-forward", "rebase (pick): change",
                                    "fetch origin: fast-forward", "clone: from remote",
                                    "update by push", "checkout: commit: fake"), 1):
            self.entry(i, action)
        self.entry(21, "fetch: storing head", self.remote)
        self.entry(22, "commit: invalid", self.remote)
        self.entry(23, "update by push: fake", self.remote)
        self.entry(24, "commit: from the future", at=self.at + 10)
        self.entry(25, "commit: archived", at=self.at - 10)
        self.entry(26, "commit: invalid", size=12)
        with self.head.open("ab") as f:
            f.write(b"malformed\tcommit: fake\n")
        self.assertEqual(observe(self.root, state, self.at)[1], [])

    def test_expiry_and_partial_write(self):
        self.entry(1, "commit: original")
        state, _ = observe(self.root, None, self.at)
        self.head.write_bytes(b"")
        self.entry(2, "commit: replacement")
        state, events = observe(self.root, state, self.at)
        self.assertFalse(events)
        self.entry(3, "commit: append")
        self.head.write_bytes(self.head.read_bytes()[:-1])
        state, events = observe(self.root, state, self.at)
        self.assertFalse(events)
        with self.head.open("ab") as f:
            f.write(b"\n")
        self.assertEqual(observe(self.root, state, self.at)[1], [(self.at, "commit")])

    def test_linked_worktree(self):
        work = self.home / "Other"
        work.mkdir()
        link = self.git / "worktrees/other"
        link.mkdir(parents=True)
        (link / "HEAD").write_bytes(b"ref: refs/heads/other\n")
        (link / "commondir").write_bytes(b"../..\n")
        (work / ".git").write_bytes(b"gitdir: ../Project/.git/worktrees/other\n")
        self.assertIsNone(find_root(work))
        (link / "gitdir").write_text(str(work / ".git") + "\n")
        self.assertEqual(find_root(work), work)
        primary, _ = observe(self.root, None, self.at)
        secondary, _ = observe(work, None, self.at)
        self.entry(1, "commit: linked", link / "logs/HEAD")
        self.entry(2, "update by push", self.remote)
        self.assertEqual(observe(self.root, primary, self.at)[1], [])
        self.assertEqual(observe(work, secondary, self.at)[1], [(self.at, "commit")])

    def test_submodule_and_untrusted_pointer(self):
        sub = self.root / "child"
        sub.mkdir()
        (sub / ".git").write_bytes(b"gitdir: ../.git\n")
        self.assertIsNone(find_root(sub))
        self.assertEqual(observe(sub, None, self.at), ({}, []))
        git = self.git / "modules/child"
        git.mkdir(parents=True)
        (git / "HEAD").write_bytes(b"ref: refs/heads/main\n")
        (sub / ".git").write_bytes(b"gitdir: ../.git/modules/child\n")
        self.assertEqual(find_root(sub), sub)


if __name__ == "__main__":
    unittest.main()
