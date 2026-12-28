#!/usr/bin/env python3
"""Publish observed subscription usage; input values are USED percentages, not left."""
import argparse
import datetime as dt
import json
import os
import time
from urllib.request import Request, urlopen

def publish(account, record, timeout=10):
    base = os.environ.get("USAGE_HUB_URL", "http://127.0.0.1:8766").rstrip("/")
    token = os.environ["USAGE_WRITE_TOKEN"]
    body = json.dumps({"account": account, "record": record}).encode()
    req = Request(base + "/v1/account", body, {"Content-Type": "application/json", "Authorization": "Bearer " + token})
    with urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise RuntimeError("publication failed")

def timestamp(value):
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("include timezone in ISO reset time")
        return int(parsed.timestamp())

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("account", choices=["claude1", "claude2", "gpt", "x"])
    p.add_argument("--weekly-used", type=int)
    p.add_argument("--session-used", type=int)
    p.add_argument("--weekly-reset")
    p.add_argument("--session-reset")
    p.add_argument("--source", default="manual")
    a = p.parse_args()
    publish(a.account, {"weekly": {"used": a.weekly_used, "reset_at": timestamp(a.weekly_reset)},
                        "session": {"used": a.session_used, "reset_at": timestamp(a.session_reset)},
                        "observed_at": int(time.time()), "source": a.source})
    print("Updated", a.account)

if __name__ == "__main__":
    main()
