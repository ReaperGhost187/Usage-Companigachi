#!/usr/bin/env python3
"""Usage Pulse LAN hub. No third-party dependencies or provider account credentials."""
import argparse
import hmac
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .activity import snapshot_activity
else:
    from activity import snapshot_activity

REQUIRED_ACCOUNTS = ("claude1", "claude2", "gpt", "x")
ACCOUNTS = REQUIRED_ACCOUNTS + ("gemini",)
MAX_BODY = 8192

def empty():
    return {"weekly": {"used": None, "reset_at": None},
            "session": {"used": None, "reset_at": None},
            "observed_at": None, "source": "not-connected"}

def window(value):
    if value is None:
        return {"used": None, "reset_at": None}
    if not isinstance(value, dict):
        raise ValueError("window must be an object")
    used, reset = value.get("used"), value.get("reset_at")
    if used is not None and (type(used) is not int or not 0 <= used <= 100):
        raise ValueError("used must be an integer 0..100 or null")
    if reset is not None and (type(reset) is not int or reset < 0 or reset > 4102444800):
        raise ValueError("reset_at must be a Unix timestamp in seconds or null")
    return {"used": used, "reset_at": reset}

def normalize(value):
    if not isinstance(value, dict):
        raise ValueError("record must be an object")
    source = value.get("source", "manual")
    if not isinstance(source, str) or not source or len(source) > 23:
        raise ValueError("source must contain 1..23 characters")
    observed = value.get("observed_at", int(time.time()))
    if type(observed) is not int or observed <= 0 or observed > time.time() + 300:
        raise ValueError("invalid observation timestamp")
    return {"weekly": window(value.get("weekly")), "session": window(value.get("session")),
            "observed_at": observed, "source": source}

def account_record(key, value):
    record = normalize(value)
    if (key == "gemini") != (record["source"] == "antigravity"):
        raise ValueError("Antigravity readings belong to the Gemini slot")
    if key == "gemini" and all(record[name]["used"] is None for name in ("weekly", "session")):
        raise ValueError("missing Antigravity quota")
    return record

class Store:
    def __init__(self, path):
        self.path, self.lock = Path(path), threading.Lock()
        # A four-account installation stays unchanged until its first Gemini reading.
        self.accounts = {k: empty() for k in REQUIRED_ACCOUNTS}
        if self.path.exists():
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            for k in REQUIRED_ACCOUNTS:
                if k in loaded and loaded[k].get("observed_at") is not None:
                    try:
                        self.accounts[k] = normalize(loaded[k])
                    except ValueError:
                        pass  # A damaged cached reading is unknown, not a fresh quota.
            gemini = loaded.get("gemini")
            if isinstance(gemini, dict) and gemini.get("observed_at") is not None:
                try:
                    self.accounts["gemini"] = account_record("gemini", gemini)
                except ValueError:
                    pass  # A damaged optional record must not block the four existing feeds.

    def update(self, key, value):
        if key not in ACCOUNTS:
            raise ValueError("unknown account identifier")
        record = account_record(key, value)
        with self.lock:
            previous = self.accounts.get(key, {}).get("observed_at")
            if previous is not None and record["observed_at"] < previous:
                raise ValueError("refusing an older observation")
            new = {**self.accounts, key: record}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(new, indent=2), encoding="utf-8")
            os.replace(temp, self.path)
            self.accounts = new

    def snapshot(self, demo=False):
        now = int(time.time())
        with self.lock:
            accounts = dict(self.accounts)
        if demo:
            accounts = {k: {"weekly": {"used": w, "reset_at": now + (i+1)*86400},
                            "session": {"used": s, "reset_at": now+5400 if s is not None else None},
                            "observed_at": now, "source": "demo"}
                        for i, (k, w, s) in enumerate(zip(ACCOUNTS, [32, 74, 19, 48, 26],
                                                       [42, 83, None, None, None]))}
        result = {"schema": 1, "now": now, "demo": demo, "accounts": accounts}
        if not demo:
            activity = snapshot_activity(self.path.with_name("activity.json"), now)
            if activity:
                result["activity"] = activity
        return result

def handler(store, read_token, write_token, demo):
    class Handler(BaseHTTPRequestHandler):
        server_version = "UsagePulse/0.1"
        def log_message(self, *_):
            pass  # token and data never logged
        def send_json(self, status, data):
            raw = json.dumps(data, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers(); self.wfile.write(raw)
        def authorized(self, token):
            return hmac.compare_digest(self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode())
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/health":
                return self.send_json(200, {"ok": True})
            if path != "/v1/usage":
                return self.send_json(404, {"error": "not found"})
            if not self.authorized(read_token):
                return self.send_json(401, {"error": "unauthorized"})
            self.send_json(200, store.snapshot(demo))
        def do_POST(self):
            if urlsplit(self.path).path != "/v1/account":
                return self.send_json(404, {"error": "not found"})
            if not self.authorized(write_token):
                return self.send_json(401, {"error": "unauthorized"})
            if demo:
                return self.send_json(409, {"error": "demo mode is read-only"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_BODY:
                    raise ValueError("invalid body length")
                body = json.loads(self.rfile.read(size))
                store.update(body["account"], body["record"])
            except (ValueError, TypeError, KeyError) as e:
                return self.send_json(400, {"error": str(e)})
            self.send_json(200, {"ok": True})
    return Handler

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bind", default="127.0.0.1")
    p.add_argument("--port", default=8766, type=int)
    p.add_argument("--state", default="state/usage.json")
    p.add_argument("--demo", action="store_true", help="explicitly labelled sample data; never writes state")
    args = p.parse_args()
    read, write = os.getenv("USAGE_READ_TOKEN", ""), os.getenv("USAGE_WRITE_TOKEN", "")
    if len(read) < 16 or len(write) < 16 or read == write:
        p.error("set distinct USAGE_READ_TOKEN and USAGE_WRITE_TOKEN, each at least 16 characters")
    server = ThreadingHTTPServer((args.bind, args.port), handler(Store(args.state), read, write, args.demo))
    print(f"Usage Pulse listening on {args.bind}:{args.port} ({'DEMO' if args.demo else 'live'})", flush=True)
    server.serve_forever()

if __name__ == "__main__":
    main()
