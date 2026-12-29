"""No real client, settings, login or serial port touched."""
from pathlib import Path
import json
import tempfile
import time
import unittest
from unittest.mock import patch
import hub
from companion_state import Choices, Session, INTERVAL
import companion_usb as usb


def quota(source="codex-app-server", value=13):
    return hub.normalize({"source": source, "weekly": {"used": value}, "observed_at": int(time.time())})


class StateTests(unittest.TestCase):
    def test_defaults_and_round_trip_without_quota_or_secrets(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=Path(__file__).parent))
        path = Path(folder) / "local" / "choices.json"
        self.assertEqual(Choices.load(path), Choices())
        c = Choices("fixture", ("gpt", "gemini"), True)
        c.save(path)
        self.assertEqual(c, Choices.load(path))
        self.assertEqual(set(json.loads(path.read_text())), {"serial", "slots", "paused"})
        for bad in ("{", '[]', '{"serial":"x","slots":["unknown"],"paused":false}',
                    '{"serial":"../invalid","slots":[],"paused":false}'):
            path.write_text(bad)
            self.assertEqual(Choices.load(path), Choices())

    def test_intervals_and_snapshot(self):
        m = Session(Choices("fixture", ("gpt", "gemini")))
        self.assertEqual(m.next_feed(0), "gpt")
        m.result("gpt", 0, "ok", quota(), 4)
        self.assertEqual(m.next_feed(5), "gemini")
        m.result("gemini", 0, "ok", quota("antigravity", 0), 8)
        self.assertIsNone(m.next_feed(123))
        self.assertEqual(m.next_feed(4 + INTERVAL["gpt"]), "gpt")
        data = json.loads(usb._encode(m.snapshot()))
        self.assertEqual(data["accounts"]["gemini"]["weekly"]["used"], 0)
        self.assertFalse(data["demo"])
        self.assertEqual(data["accounts"]["claude1"], hub.empty())
        self.assertNotIn("fixture", str(data))
        self.assertIn("13%", m.label("gpt"))

    def test_outdated_jobs_after_pause_cannot_be_published(self):
        m = Session(Choices("fixture", ("gpt",)))
        m.change(Choices("fixture", ("gpt",), True))
        self.assertIsNone(m.next_feed(9999))
        m.result("gpt", 0, "ok", quota(), 12)
        m.result("gpt", 1, "ok", quota(), 15)
        self.assertFalse(m.records)
        self.assertEqual(m.label("gpt"), "Paused")

    def test_deselect_and_failure_drop_results(self):
        m = Session(Choices("fixture", ("gpt",)))
        m.result("gpt", 0, "ok", quota(), 2)
        m.result("gpt", 0, "Login required", None, 50)
        self.assertEqual(m.snapshot()["accounts"]["gpt"], hub.empty())
        self.assertEqual(m.label("gpt"), "Login required")
        self.assertIsNone(m.next_feed(51))
        m.result("gpt", 0, "ok", quota(), 200)
        m.change(Choices("fixture"))
        m.result("gpt", 0, "ok", quota(), 205)
        self.assertEqual(m.snapshot()["accounts"]["gpt"], hub.empty())
        self.assertFalse(m.records or m.notes or m.due)

    def test_resume_does_not_republish_previous_account(self):
        m = Session(Choices('fixture', ('gpt',)))
        m.result('gpt', 0, 'ok', quota(value=85), 2)
        m.change(Choices('fixture', ('gpt',), True))
        m.change(Choices('fixture', ('gpt',), False))
        self.assertEqual(m.snapshot()['accounts']['gpt'], hub.empty())
        m.result('gpt', 0, 'ok', quota(value=85), 4)
        self.assertEqual(m.snapshot()['accounts']['gpt'], hub.empty())

    def test_expired_and_reset_records_not_sent(self):
        m = Session(Choices('fixture', ('gpt',)))
        r = quota()
        r['observed_at'] -= 1801
        m.result('gpt', 0, 'ok', r, 0)
        self.assertEqual(m.snapshot()['accounts']['gpt'], hub.empty())
        m.expire()
        self.assertIn('Stale', m.label('gpt'))
        r = quota()
        r['weekly']['reset_at'] = int(time.time()) - 1
        m.result('gpt', 0, 'ok', r, 0)
        self.assertEqual(m.snapshot()['accounts']['gpt'], hub.empty())

    def test_all_selections_fit_the_device(self):
        src = ("claude-cli", "claude-cli", "codex-app-server", "grok-usage", "antigravity")
        for mask in range(32):
            slots = tuple(k for i, k in enumerate(hub.ACCOUNTS) if mask & 1 << i)
            m = Session(Choices("fixture", slots))
            for k, source in zip(hub.ACCOUNTS, src):
                m.result(k, 0, "ok", quota(source), 25)
            payload = usb._encode(m.snapshot())
            self.assertLess(len(payload), 2000)
            have = [k for k, v in json.loads(payload)["accounts"].items() if v["observed_at"]]
            self.assertEqual(tuple(have), slots)


try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipUnless(QApplication, "install companion dependencies to exercise the UI")
class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def test_offline_ui_pause_and_double_check(self):
        import companion
        with patch.object(companion.usb, "ports") as scan, patch.object(companion.setup, "set_startup") as startup:
            w = companion.Window(offline=True)
            self.addCleanup(w.deleteLater)
            self.assertFalse(w.model.choices.slots)
            w.toggles["gpt"].click()
            self.assertEqual(w.model.choices.slots, ("gpt",))
            w.model.result("gpt", w.model.generation, "ok", quota(), 0)
            w.render()
            self.assertIn("13%", w.values["gpt"].text())
            w.pause.click()
            self.assertFalse(w.refresh.isEnabled())
            w.check()
            self.assertTrue(w.model.choices.paused)
            w.pause.click()
            w.toggles["gpt"].click()
            self.assertFalse(w.model.records)
            scan.assert_not_called()
            startup.assert_not_called()

    def test_selected_board_and_only_active_account(self):
        import companion
        w = companion.Window(offline=True)
        self.addCleanup(w.deleteLater)
        w.toggles["gpt"].click()
        w.combo.addItem("Fixture USB", "TEST123")
        w.combo.setCurrentIndex(1)
        w.change()
        w.offline = False
        with patch.object(w, "job") as job:
            w.pump()
            self.assertEqual(job.call_count, 2)
            self.assertEqual(job.call_args_list[0].args[:3], ("gpt", companion.feeds.read_feed, "gpt"))
            self.assertEqual(job.call_args_list[1].args[:3], (":send", companion.usb.send, "TEST123"))
            version = w.model.generation
            w.events.put(("gpt", version, ("ok", quota())))
            w.events.put((":send", version, "ok"))
            w.pump()
            self.assertEqual(job.call_count, 3)
            snapshot = job.call_args.args[-2]
            self.assertEqual(json.loads(usb._encode(snapshot))["accounts"]["gpt"]["weekly"]["used"], 13)
            w.events.put((":send", version, "ok"))
            w.pump()
            self.assertIn("updated", w.link.text())

    def test_missing_client_does_not_claim_setup_started(self):
        import companion
        w = companion.Window(offline=True)
        self.addCleanup(w.deleteLater)
        w.toggles['gpt'].click()
        w.offline = False
        with patch.object(companion.QMessageBox, 'question', return_value=companion.QMessageBox.Yes), \
                patch.object(companion.setup, 'launch_setup_result', return_value=(False, 'Install the Codex CLI.')):
            w.connect_account('gpt')
        self.assertIn('Install the Codex CLI', w.values['gpt'].text())
        self.assertNotIn('Finish setup', w.values['gpt'].text())

    def test_both_claude_slots_refresh_as_one_batch(self):
        import companion
        w = companion.Window(offline=True)
        self.addCleanup(w.deleteLater)
        w.toggles['claude1'].click()
        w.toggles['claude2'].click()
        w.offline = False
        with patch.object(w, 'job') as job:
            w.pump()
            self.assertEqual(w.busy, 'claude-pair')
            self.assertEqual(job.call_args.args[:2], ('claude-pair', companion.feeds.read_claude_pair))
            w.events.put(('claude-pair', w.model.generation, {
                'claude1': ('Verify two distinct Claude logins.', None),
                'claude2': ('Verify two distinct Claude logins.', None)}))
            w.pump()
            self.assertFalse(w.model.records)
