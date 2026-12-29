"""Fixture-only tests. No serial module or display is required."""
import json
from types import SimpleNamespace
import unittest
from threading import Event
from unittest.mock import Mock, patch

import companion_usb as usb
import hub


def adapter(port="COM8", serial="TEST123", vid=0x1A86, pid=0x55D3):
    return SimpleNamespace(device=port, serial_number=serial, vid=vid, pid=pid)


def data():
    accounts = {slot: hub.empty() for slot in hub.REQUIRED_ACCOUNTS}
    for slot, source in (("gpt", "codex-app-server"), ("gemini", "antigravity")):
        accounts[slot] = hub.account_record(slot, dict(source=source, observed_at=100,
                                                      weekly={"used": 100}, session={"used": 0}))
    return {"schema": 1, "now": 150, "demo": False, "accounts": accounts}


STATUS = [
    b"WiFi: offline | Hub: not configured\n",
    b"Display: awake card=-1 auto=0 cycle=10s sleep=10min backlight=75 frames=123 touch=detected\n",
    b"Feed: demo readings=0 age=26s\n",
    b"Accounts: shown=5 hidden=0x0 menu=0 gemini=4/3\n",
    b"Memory: heap=200000 minimum=188800 psram=6000000\n",
    b"Scene: projects activity=0 work=0x0 shipped=0x0\n",
]
ACCEPTED = b"Snapshot accepted\r\n"


class UsbTests(unittest.TestCase):
    def setUp(self):
        self.ports = [adapter()]
        self.conn = Mock()
        self.writes = []
        self.conn.open.side_effect = self.check_open
        self.conn.write.side_effect = self.write
        self.conn.read_until.side_effect = STATUS + [ACCEPTED]
        self.serial = Mock(return_value=self.conn)
        self.driver = self.enterContext(patch.object(
            usb, "_driver", return_value=(self.serial, lambda: self.ports)))
        self.enterContext(patch.object(usb.sys, "platform", "win32"))

    def check_open(self):
        self.assertIs(self.conn.dtr, False)
        self.assertIs(self.conn.rts, False)
        self.assertIsNone(self.serial.call_args.kwargs["port"])

    def write(self, line):
        self.writes.append(line)
        return len(line)

    def test_match_by_serial_and_port(self):
        self.ports.extend([
            adapter("COM17", "OTHER"), adapter("COM18", "OTHER"), adapter("COM19", None),
            adapter("COM20", ""), adapter("COM21", "WRONG", pid=1),
            adapter("COM23", "ALPHA"), adapter("com23", "BETA"),
            adapter("/dev/cu.device", "MAC"), adapter("COM4\n", "BAD"),
        ])
        self.assertEqual(usb.ports(), {"TEST123": "COM8"})
        self.assertNotEqual(usb.probe("OTHER"), "ok")
        self.assertNotEqual(usb.send("COM8", data()), "ok")
        self.serial.assert_not_called()
        self.assertEqual(usb.probe("TEST123"), "ok")
        self.assertEqual(self.writes, [b"STATUS\n"])
        self.assertEqual(self.conn.port, "COM8")
        self.conn.close.assert_called_once()

    def test_mac_callout_only_and_detach(self):
        self.ports = [adapter("/dev/tty.usbmodem141"), adapter("/dev/cu.usbmodem141"),
                      adapter("/dev/cu.usbserial-1", None), adapter("COM5", "WIN")]
        with patch.object(usb.sys, "platform", "darwin"):
            self.assertEqual(usb.ports(), {"TEST123": "/dev/cu.usbmodem141"})
            self.assertEqual(usb.send("TEST123", data()), "ok")
            self.assertEqual(self.conn.port, "/dev/cu.usbmodem141")
            self.ports.append(adapter("/dev/cu.usbmodem151"))
            self.assertEqual(usb.ports(), {})
            self.ports = [adapter("/dev/cu.usbmodem141", "REPLACED")]
            self.assertNotEqual(usb.send("TEST123", data()), "ok")
            self.serial.assert_called_once()

    def test_probe_does_not_authorize_later_writes(self):
        self.assertEqual(usb.probe("TEST123"), "ok")
        self.conn.read_until.side_effect = [b"WiFi: connected | Hub: configured\n"]
        self.assertIn("Wi-Fi", usb.send("TEST123", data()))
        self.assertEqual(self.writes, [b"STATUS\n", b"STATUS\n"])

    def test_cancel_during_handshake_never_writes_snapshot(self):
        cancelled = Event()
        def report(link):
            cancelled.set()
            return 'ok'
        with patch.object(usb, '_status', side_effect=report):
            self.assertIn('cancelled', usb.send('TEST123', data(), cancelled))
        self.assertEqual(self.writes, [])

    def test_incomplete_foreign_or_invalid_report(self):
        for index, line in enumerate((b"unknown\n", b"Display: frames=23\n", b"Feed: hub readings=4 age=2s\n",
                                      STATUS[5], b"Memory: absent\n", b"Scene: broken\n")):
            with self.subTest(index=index):
                self.conn.read_until.side_effect = STATUS[:index] + [line]
                self.assertNotEqual(usb.send("TEST123", data()), "ok")
        self.assertEqual(self.writes, [b"STATUS\n"] * 6)

    def test_valid_payloads(self):
        sample = data()
        self.assertEqual(usb.send("TEST123", sample), "ok")
        self.assertEqual(json.loads(self.writes[1]), sample)
        self.assertEqual(self.writes[1].count(b"\n"), 1)
        self.assertTrue(self.writes[1].endswith(b"\n"))
        del sample["accounts"]["gemini"]
        self.conn.read_until.side_effect = STATUS[:2] + [b"Feed: usb readings=2 age=30s\n"] + STATUS[3:] + [ACCEPTED]
        self.assertEqual(usb.send("TEST123", sample), "ok")
        self.assertEqual(self.writes[::2], [b"STATUS\n", b"STATUS\n"])
        self.assertEqual(json.loads(self.writes[3]), sample)
        sample["accounts"]["gemini"] = hub.empty()
        self.assertNotIn("gemini", json.loads(usb._encode(sample))["accounts"])

    def test_bad_input_never_opens_a_port(self):
        for edit in (
            lambda s: s.update(schema=True), lambda s: s.update(demo=True),
            lambda s: s.update(now=False), lambda s: s.update(ssid="hidden", hub="invalid"),
            lambda s: s.update(activity={}), lambda s: s["accounts"].pop("claude2"),
            lambda s: s["accounts"].update(extra={}),
            lambda s: s["accounts"]["x"].update(source="unknown"),
            lambda s: s["accounts"]["gemini"].update(source="codex-app-server"),
            lambda s: s["accounts"]["gpt"].update(source="bad\ncommand"),
            lambda s: s["accounts"]["gpt"].update(private="data"),
            lambda s: s["accounts"]["gpt"].update(observed_at=160),
            lambda s: s["accounts"]["gpt"]["weekly"].update(used=True),
            lambda s: s["accounts"]["gpt"]["weekly"].update(used=101),
            lambda s: s["accounts"]["gpt"]["weekly"].update(reset_at="arbitrary"),
        ):
            sample = data()
            edit(sample)
            self.assertNotEqual(usb.send("TEST123", sample), "ok")
        with patch.object(usb, "_MAX_LINE", 5):
            self.assertNotEqual(usb.send("TEST123", data()), "ok")
        self.driver.assert_not_called()

    def test_acknowledgement_and_serial_errors(self):
        for reply in (b"", b"not Snapshot accepted\n", b"Snapshot accepted", b"Invalid configuration\n"):
            self.conn.read_until.side_effect = STATUS + [reply]
            self.assertNotEqual(usb.send("TEST123", data()), "ok")
        self.conn.open.side_effect = OSError("private driver details")
        result = usb.probe("TEST123")
        self.assertNotIn("private", result)
        self.assertLessEqual(len(result), 72)
        self.assertEqual(self.conn.close.call_count, 5)

    def test_missing_dependency(self):
        self.driver.side_effect = ImportError("serial")
        self.assertEqual(usb.ports(), {})
        self.assertIn("pip install pyserial", usb.availability())
        self.assertIn("pyserial", usb.probe("TEST123"))
        self.serial.assert_not_called()
