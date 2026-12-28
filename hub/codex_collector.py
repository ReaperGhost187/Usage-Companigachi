#!/usr/bin/env python3
"""Fetch authenticated Codex account rate limits using the CLI's app-server protocol.
No model prompt is sent. Run under the account that has signed into Codex normally.
"""
import argparse
import json
import queue
import subprocess
import threading
import time
from publish import publish

def extract(result):
    # The legacy snapshot is the service's default bucket. Use its duration rather
    # than assuming primary always means 5h or secondary always means a week.
    snap = result.get("rateLimits", {})
    windows = {"weekly": None, "session": None}
    for name in ("primary", "secondary"):
        w = snap.get(name)
        if not isinstance(w, dict):
            continue
        mins, used = w.get("windowDurationMins"), w.get("usedPercent")
        if type(used) is not int or not 0 <= used <= 100:
            continue
        key = {300: "session", 10080: "weekly"}.get(mins)
        if key:
            windows[key] = {"used": used, "reset_at": w.get("resetsAt")}
    if not any(windows.values()):
        raise ValueError("No supported 5-hour/weekly window returned; refusing to guess")
    return {**windows, "observed_at": int(time.time()), "source": "codex-app-server"}

def read_limits(executable, *, cwd=None, env=None):
    proc = subprocess.Popen([executable, "app-server", "--listen", "stdio://"],
                            cwd=cwd, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, encoding="utf-8", bufsize=1,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    jobs = queue.Queue()
    def reader():
        for line in proc.stdout:
            try: jobs.put(json.loads(line))
            except ValueError: pass
        jobs.put(None)
    threading.Thread(target=reader, daemon=True).start()
    def send(data):
        proc.stdin.write(json.dumps(data)+"\n"); proc.stdin.flush()
    def response(key):
        deadline = time.monotonic()+30
        while time.monotonic() < deadline:
            msg = jobs.get(timeout=max(0.01, deadline-time.monotonic()))
            if msg is None: raise RuntimeError("app-server closed")
            if msg.get("id") == key and ("result" in msg or "error" in msg):
                if "error" in msg: raise RuntimeError("app-server rejected usage read; verify login and CLI version")
                return msg["result"]
        raise TimeoutError("usage read timed out")
    try:
        send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "usage-pulse", "version": "0.1"}}})
        response(1)
        send({"method": "initialized"})
        send({"id": 2, "method": "account/rateLimits/read", "params": {"excludeResetCreditDetails": True}})
        return extract(response(2))
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait()

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--codex", default="codex")
    p.add_argument("--interval", type=int, default=300, help="seconds between reads (minimum 120)")
    p.add_argument("--once", action="store_true")
    a=p.parse_args()
    while True:
        try: publish("gpt", read_limits(a.codex)); print("GPT subscription usage updated", flush=True)
        except Exception as e: print("GPT usage unavailable:", type(e).__name__, flush=True)
        if a.once: break
        time.sleep(max(120, a.interval))
