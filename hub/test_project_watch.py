"""End-to-end local fixtures. These tests never open a real profile or SSH session."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import project_watch as w
import activity


class WatchTests(unittest.TestCase):
    def setUp(self):
        # Hosted runners and downloaded QA checkouts commonly sit below
        # "work" or "Downloads", which the observer intentionally excludes.
        # Keep fixture projects below a normal home path on POSIX.
        tmp=tempfile.TemporaryDirectory(dir=Path.home() if os.name != "nt" or os.environ.get("CI") else Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        (self.home / ".git").mkdir()  # Stop the fixture inheriting the enclosing repository.
        self.root=self.home/"PineLake"
        self.git=self.root/".git"
        (self.git/"logs").mkdir(parents=True)
        (self.git/"HEAD").write_text("ref: refs/heads/main\n")
        self.now=1798000000
        self.enterContext(patch.multiple(w, HOME=self.home,DIR=self.home/"signals"))
        self.enterContext(patch("time.time", return_value=self.now))
        self.path=self.home/"activity.json"

    def write(self,stamp,reason="commit: private"):
        with (self.git/"logs/HEAD").open("a") as fh:
            fh.write("a"*40+" "+"b"*40+f" Name <redacted> {stamp} -0700\t{reason}\n")

    def tick(self,state,offset,*slots):
        return w.poll(state,[(slot,self.root,self.now+offset,"codex") for slot in slots],
                      {},self.now+offset)

    def test_separate_work_and_shipment(self):
        state=self.tick({},-50,"claude2")
        self.write(self.now-40)
        self.tick(state,-30,"claude2")
        for e in state["pending"].values():
            activity.update(self.path,e)
        live=activity.snapshot_activity(self.path,self.now)
        self.assertEqual(list(live),["claude2"])
        self.assertEqual(live["claude2"]["project"],"Pine Lake")
        self.assertEqual(live["claude2"]["shipped_at"],self.now-40)
        self.assertEqual(live["claude2"]["at"],self.now-30)
        self.assertNotIn("private",json.dumps(state))
        self.assertNotIn(str(self.root),json.dumps(state))
        state["pending"].clear()
        self.tick(state,-30,"claude2")
        self.assertEqual(state["pending"],{})

    def test_same_repo_two_pets(self):
        state=self.tick({},-70,"claude1")
        self.write(self.now-20)
        self.tick(state,-1,"gpt")
        self.assertEqual(set(state["pending"]),{"gpt-work","claude1-work"})

    def test_new_project_short_turn_and_skip_checkout(self):
        state=self.tick({},-45)
        self.write(self.now-32,"checkout: moving between refs")
        self.tick(state,-29,"x")
        self.assertEqual(set(state["pending"]),{"x-work"})
        self.write(self.now-22)
        self.tick(state,-5,"x")
        self.assertIn("x-ship",state["pending"])

    def test_codex_inference_yields_to_client(self):
        hints=[("claude1",self.root,self.now-10,"response"),("gpt",self.root,self.now,"work-mode")]
        result=w.poll({},hints,{},self.now)
        self.assertEqual(set(result["pending"]),{"claude1-work"})

    def test_antigravity_work_and_commit_use_only_moffy(self):
        rows=[("gemini",self.root,self.now-70,"antigravity"),
              ("gpt",self.root,self.now-67,"work-mode")]
        state=w.poll({},rows,{},self.now-60)
        self.write(self.now-43)
        w.poll(state,rows,{},self.now)
        self.assertEqual(set(state["pending"]),{"gemini-work","gemini-ship"})
        for event in state["pending"].values():
            activity.update(self.path,event)
        live=activity.snapshot_activity(self.path,self.now)
        self.assertEqual(set(live),{"gemini"})
        self.assertEqual(live["gemini"]["project"],"Pine Lake")
        self.assertEqual(live["gemini"]["shipped_at"],self.now-43)
        self.assertNotIn("private",json.dumps(state))
        self.assertNotIn(str(self.root),json.dumps(state))

    def test_antigravity_skips_unmarked_folders_and_shared_shipments(self):
        generic=self.home/"Workspace"
        generic.mkdir()
        (generic/"README.md").touch()
        folder=self.home/"OnlyOpened"
        folder.mkdir()
        state=w.poll({},[("gemini",p,self.now-60,"antigravity") for p in (generic,folder)],
                     {},self.now-60)
        self.assertEqual(state["pending"],{})
        self.tick(state,-50,"gemini","x")
        self.write(self.now-20)
        self.tick(state,-10,"gemini","x")
        self.assertEqual(set(state["pending"]),{"gemini-work","x-work"})

    def test_dated_workspace_and_privacy(self):
        outer=self.home/"Documents/Codex"/str(w.date.fromtimestamp(self.now))/"private-user-slug"
        nested=outer/"TempScope"
        nested.mkdir(parents=True)
        (nested/"README.md").touch()
        (nested/"main.py").touch()
        w.os.utime(nested/"main.py",(self.now-180,self.now-180))
        rows=list(w.work_mode(self.home,self.now))
        self.assertEqual(rows,[("gpt",nested,self.now-180,"work-mode")])
        self.assertIsNone(w.display_name(outer,{}))
        self.assertIsNone(w.display_name(self.home/"Medical_Record",{}))
        self.assertIsNone(w.display_name(self.home/"alice@example.com",{}))
        self.assertIsNone(w.display_name(self.root,{w.key(self.root):None}))
        self.assertEqual(w.display_name(self.root,{w.key(self.root):"Pine"}),"Pine")
        self.assertFalse(w.safe_folder(self.home))

    def test_offline_retry_and_no_repeat(self):
        self.enterContext(patch.object(w,"candidates",return_value=[("gpt",self.root,self.now,"codex")]))
        send=self.enterContext(patch.object(w,"send",side_effect=[False,True]))
        self.assertEqual(w.tick()["queued"],1)
        self.assertEqual(w.tick()["queued"],0)
        self.assertEqual(w.tick()["queued"],0)
        self.assertEqual(send.call_count,2)
        self.assertEqual(send.call_args_list[0],send.call_args_list[1])

    def test_ssh_envelope(self):
        proc=self.enterContext(patch.object(w.subprocess,"run"))
        proc.return_value.returncode=0
        proc.return_value.stdout=b'Activity recorded'
        event={"slot":"gpt","project":"Pine Lake","at":self.now,"kind":"coding"}
        self.assertTrue(w.send(event))
        self.assertEqual(json.loads(proc.call_args.kwargs["input"]),event)
        self.assertNotIn("Pine Lake",str(proc.call_args.args))
        with self.assertRaises(ValueError):
            w.send(dict(event, project="private/path"))
        proc.assert_called_once()

    def test_queued_events_recheck_alias_and_suppression(self):
        state=self.tick({},-50,'gpt')
        self.write(self.now-40)
        self.tick(state,-30,'gpt')
        self.assertEqual(set(state['pending']),{'gpt-work','gpt-ship'})
        w.recheck_pending(state,{w.key(self.root):'Public alias'})
        self.assertTrue(all(p['project']=='Public alias' for p in state['pending'].values()))
        w.recheck_pending(state,{w.key(self.root):''})
        self.assertFalse(state['pending'])
        self.assertFalse(state['pending_ids'])
        state['pending']['gpt-work']={'project':'Old queued name'}
        w.recheck_pending(state,{})
        self.assertFalse(state['pending'])
