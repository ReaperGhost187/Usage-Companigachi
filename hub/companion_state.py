"""User choices on disk, usage reports in memory only. No LAN listener or server setup."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

import hub

INTERVAL = {"claude1": 600, "claude2": 600, "gpt": 120, "gemini": 300, "x": 300}


def app_dir():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Usage Pulse/Companion"
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "UsagePulse/Companion"


@dataclass(frozen=True)
class Choices:
    serial: str = ""
    slots: tuple[str, ...] = ()
    paused: bool = False

    @classmethod
    def load(cls, path):
        try:
            fields = json.loads(path.read_text(encoding="utf-8"))
            serial, slots, paused = fields["serial"], fields["slots"], fields["paused"]
            if (not isinstance(serial, str) or not re.fullmatch(r"[A-Za-z0-9._+-]{0,128}", serial)
                    or not isinstance(slots, list) or any(k not in INTERVAL for k in slots)
                    or type(paused) is not bool):
                return cls()
            return cls(serial, tuple(k for k in hub.ACCOUNTS if k in slots), paused)
        except (OSError, ValueError, KeyError, TypeError):
            return cls()

    def save(self, path):
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"serial": self.serial, "slots": self.slots, "paused": self.paused}, f)
            os.replace(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)


class Session:
    """All mutable state belongs to the UI thread. Discard results from superseded checks."""
    def __init__(self, choices):
        self.choices = choices
        self.records = {}
        self.notes = {}
        self.due = {}
        self.generation = 0
        self.next_send = 0
        self.link = ""

    def change(self, choices):
        self.generation += 1
        if self.choices.serial != choices.serial:
            self.link = ""
        self.choices = choices
        self.invalidate()

    def invalidate(self):
        """Never reuse a previous login's records after an explicit change."""
        self.records.clear()
        self.notes.clear()
        self.due.clear()
        self.next_send = 0

    def fresh(self, record, now):
        return (0 < record['observed_at'] <= now
                and now - record['observed_at'] <= 1800
                and not any(record[w]['reset_at'] is not None and record[w]['reset_at'] <= now
                            for w in ('session', 'weekly')))

    def expire(self):
        now = int(time.time())
        for slot, record in list(self.records.items()):
            if not self.fresh(record, now):
                del self.records[slot]
                self.notes[slot] = 'Stale — check again.'
                self.due.pop(slot, None)
                self.next_send = 0

    def next_feed(self, now):
        if self.choices.paused:
            return None
        return next((k for k in self.choices.slots if self.due.get(k, 0) <= now), None)

    def result(self, slot, version, status, value, now):
        if version != self.generation or slot not in self.choices.slots or self.choices.paused:
            return
        self.due[slot] = now + (INTERVAL[slot] if status == "ok" else 120)
        if status != "ok" or value is None:
            self.notes[slot] = status if status != "ok" else "Check sign-in."
            # A provider error or logout cannot carry a previous identity into a new session.
            if self.records.pop(slot, None):
                self.next_send = 0
            return
        self.records[slot] = hub.account_record(slot, value)
        self.notes.pop(slot, None)
        self.next_send = 0

    def snapshot(self):
        now = int(time.time())
        rows = {slot: hub.empty() for slot in hub.REQUIRED_ACCOUNTS}
        rows.update({k: v for k, v in self.records.items()
                     if not self.choices.paused and k in self.choices.slots and self.fresh(v, now)})
        return {"schema": 1, "demo": False, "now": now, "accounts": rows}

    def label(self, slot):
        if slot not in self.choices.slots:
            return "Off"
        if self.choices.paused:
            return "Paused"
        if slot in self.notes:
            return self.notes[slot]
        r = self.records.get(slot)
        if not r:
            return "Paused" if self.choices.paused else "Waiting to check"
        values = [f"{r[w]['used']}% {name}" for w, name in (("session", "5h"), ("weekly", "weekly"))
                  if r[w]["used"] is not None]
        age = time.strftime("%H:%M", time.localtime(r["observed_at"]))
        return "  /  ".join(values) + "    ·    " + ("seen " if slot == "x" else "checked ") + age
