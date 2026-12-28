#!/usr/bin/env python3
"""Claude Code status line. A new response can also signal a local workspace."""
import argparse
from contextlib import closing
import hashlib
import json
import math
import os
import sqlite3
import sys
import time
from publish import publish

MAX_SESSIONS = 128

def parse_status(payload):
    limits = payload.get("rate_limits") or {}
    def window(key):
        value = limits.get(key) or {}
        used = value.get("used_percentage")
        if type(used) not in (int, float) or not math.isfinite(used) or not 0 <= used <= 100:
            return None
        return {"used": int(used + .5), "reset_at": value.get("resets_at")}
    record = {"weekly": window("seven_day"), "session": window("five_hour"),
              "source": "claude-statusline", "observed_at": int(time.time())}
    return record if record["weekly"] or record["session"] else None


def cache_status(account, payload, record):
    """A status-line redraw can replay an old response, even across a reset."""
    from pc_feed import STATE, cache

    session = payload.get("session_id")
    requests = (payload.get("prompt_cache") or {}).get("requests")
    if not isinstance(session, str) or not session or len(session) > 256:
        if record:
            cache(account, record)  # Older clients can still report changed values.
        return
    if requests is None and not record and not payload.get("prompt_cache"):
        # Before the first response Claude supplies neither quotas nor a count.
        requests = 0
    if type(requests) is not int or not 0 <= requests < 2**63:
        if record:
            cache(account, record)
        return

    # Keep the high-water mark local. No prompt data or raw IDs reach disk.
    key = hashlib.sha256((account + "\0" + session).encode()).digest()
    STATE.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(STATE / "claude-events.sqlite3", timeout=.2)) as db, db:
        # Parallel redraws must see the previous write before deciding freshness.
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS counts (id BLOB PRIMARY KEY, n INTEGER)")
        prior = db.execute("SELECT n FROM counts WHERE id=?", (key,)).fetchone()
        if prior and requests <= prior[0]:
            return
        db.execute("INSERT OR REPLACE INTO counts VALUES (?, ?)", (key, requests))
        db.execute("DELETE FROM counts WHERE rowid IN "
                   "(SELECT rowid FROM counts ORDER BY rowid DESC LIMIT -1 OFFSET ?)",
                   (MAX_SESSIONS,))
        if record and requests:
            # The first nonzero count on resume may predate the current reading.
            # Seed an empty slot, but require a count increase to replace a reading.
            if prior or not (STATE / (account + ".json")).exists():
                cache(account, record, explicit=prior is not None)
            if prior and os.getenv("USAGE_PULSE_METER")!="1":
                try:
                    from project_watch import note
                    workspace = payload.get("workspace") or {}
                    cwd = workspace.get("project_dir") or workspace.get("current_dir") or payload.get("cwd")
                    if cwd:
                        note(account, cwd, record["observed_at"])
                except Exception:
                    pass  # A project signal must never interrupt the status line.


if __name__ == "__main__":
    if os.getenv("USAGE_PULSE_METER")=="1":
        raise SystemExit(0)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("account", choices=["claude1", "claude2"])
    p.add_argument("--cache",action="store_true",help="Save numeric readings locally for the SSH publisher")
    a=p.parse_args()
    try:
        payload=json.load(sys.stdin)
        record=parse_status(payload)
        if a.cache:
            from claude_poll import DISPLAY_SLOT, BASE, identity, matches_display
            display=DISPLAY_SLOT[a.account]
            allowed=True
            if record and (BASE/'account-pins.json').exists():
                try:allowed=matches_display(display,identity(a.account))
                except Exception:allowed=False
            if allowed:cache_status(display, payload, record)
        elif record:
            try: publish(a.account, record, timeout=1)
            except Exception: pass  # never block an interactive Claude Code session
        active=record or {}
        vals=[]
        for key,label in [("session","5h"),("weekly","7d")]:
            if active.get(key): vals.append(f"{label} {100-active[key]['used']}% left")
        print(" | ".join(vals) or "Usage Pulse: awaiting quota data")
    except Exception:
        print("Usage Pulse: unavailable")
