"""Quiet, subscription-only Claude Code checks. Never sign in or accept a dialog."""
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

from claude_console import read_usage
from desktop_usage import reset_epoch

HOME = Path.home()
LOCAL = Path(os.environ.get("LOCALAPPDATA",HOME/".local/share"))
BASE = LOCAL / "UsagePulse"
EXE = HOME / ".local/bin/claude.exe"
SLOTS = ("claude1", "claude2")
# In this example, the first CLI is the second desktop account, confirmed by its reset.
# The two physical Clawd positions must stay consistent with the desktop apps.
DISPLAY_SLOT = {"claude1": "claude2", "claude2": "claude1"}
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def profile(slot):
    if slot not in SLOTS:
        raise ValueError("Unexpected Claude profile")
    env = os.environ.copy()
    env.pop("CLAUDE_CONFIG_DIR", None)
    # A PC may also be used with a managed API provider. Do not send queries
    # to that provider or fall back to its credentials.
    for key in list(env):
        if key.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_")) or key in (
                "CLAUDECODE", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_SESSION_ID"):
            del env[key]
    if slot == "claude2":
        env["CLAUDE_CONFIG_DIR"] = str(LOCAL / "ClaudeCode-Account2")
    env["USAGE_PULSE_METER"] = "1"
    return env

def identity(slot):
    # Local, transient comparison only. Never log, save or return an auth response.
    p = subprocess.run([str(EXE), "auth", "status", "--json"], env=profile(slot),
                       creationflags=QUIET, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6)
    if p.returncode:
        return None
    result = json.loads(p.stdout)
    if result.get("loggedIn") is True and result.get("authMethod") == "claude.ai":
        return (result.get("email") or "").strip().casefold() or None
    return None

def fingerprint(value):
    return hashlib.sha256(value.strip().casefold().encode("utf-8")).hexdigest()

def matches_display(display, email):
    """Compare the live login to local profile pins. No email goes to the hub."""
    if not email:
        return False
    config=BASE / 'account-pins.json'
    if not config.exists():
        return True
    try:
        pins=json.loads(config.read_text(encoding='utf-8'))[display]
        user,sep,domain=email.strip().casefold().partition('@')
        if not sep or not user or not domain:return False
        if 'email' in pins:
            return fingerprint(email) == pins['email']
        if domain in ('gmail.com','googlemail.com'):
            user=user.replace('.','')
        return fingerprint(user) in pins['usernames']
    except (KeyError,TypeError,ValueError,OSError):
        return False

def reset(label, now, window):
    dated = re.fullmatch(r'([a-z]{3}) (\d{1,2}), (?:(20\d\d), )?(\d{1,2})(?::(\d\d))?\s*([ap]m)',label,re.I)
    if dated and window=="weekly":
        mo,day,year,h,minute,period=dated.groups()
        if not 1<=int(h)<=12:return None
        base=datetime.fromtimestamp(now)
        try:
            month='jan feb mar apr may jun jul aug sep oct nov dec'.split().index(mo.lower())+1
            dt=datetime(int(year or base.year),month,int(day),
                        int(h)%12+(12 if period.lower()=='pm' else 0),int(minute or 0))
            if not year and dt<=base:dt=dt.replace(year=base.year+1)
            seconds=int(dt.timestamp())
            return seconds if 0<seconds-now<=609000 else None
        except ValueError:return None
    m = re.fullmatch(r"(?:([a-z]{3,9}) )?(\d{1,2})(?::(\d\d))?\s*([ap]m)", label, re.I)
    if not m:
        return None
    day,h,minute,ampm = m.groups()
    minute = int(minute or 0)
    if not 1 <= int(h) <= 12 or minute > 59:
        return None
    if day:
        result = reset_epoch(f"Resets {day} {h}:{minute:02d} {ampm}",now)
    elif window == "session":
        base = datetime.fromtimestamp(now)
        dt = base.replace(hour=int(h)%12 + (12 if ampm.upper()=="PM" else 0),
                          minute=minute, second=0, microsecond=0)
        if dt <= base:
            dt += timedelta(days=1)
        result = int(dt.timestamp())
    else:
        return None
    if result and result-now <= (18200 if window=="session" else 609000):
        return result

def observe(slot):
    path=BASE / ("quota-" + slot[-1])
    if not path.is_dir() or path.is_symlink() or getattr(path,"is_junction",lambda:False)():
        return "awaiting-setup", None
    if any(path.iterdir()):
        return "folder-not-empty", None
    ident = identity(slot)
    if not ident:
        return "signed-out", None
    if not matches_display(DISPLAY_SLOT[slot],ident):
        return "wrong-account",None
    if slot == "claude2":
        first = identity("claude1")
        if ident == first or (not first and not (BASE/'account-pins.json').exists()):
            return "check-profiles", None
    status, data = read_usage(EXE, path, profile(slot))
    if status != "ok" or not data:
        return status, None
    if identity(slot) != ident:
        return "profile-changed", None
    now = int(time.time())
    record = {"source":"claude-cli", "observed_at":now}
    for k in ("weekly","session"):
        record[k] = {"used":data[k]["used"],"reset_at":reset(data[k]["reset"],now,k)}
    return "ok",record

def poll():
    """Called from the two-minute task. A failed check never touches observed_at."""
    from pc_feed import cache
    summary = {}
    for cli in SLOTS:
        slot=DISPLAY_SLOT[cli]
        try:
            path = BASE / ("quota-" + cli[-1])
            stamp = BASE / (slot+"-poll.json")
            if not path.is_dir():
                summary[slot] = "awaiting-setup"
                continue
            now = int(time.time())
            try:
                last = json.loads(stamp.read_text())
                delay = 600 if last["status"] == "ok" else 240
                if 0 <= now - last["checked"] < delay:
                    summary[slot] = last["status"]
                    continue
            except (OSError,ValueError,KeyError,TypeError):
                pass
            status,record = observe(cli)
            if record:
                cache(slot,record,explicit=True)
            summary[slot] = status
            stamp.write_text(json.dumps({"status":status,"checked":now}))
        except Exception:
            summary[slot] = "check-failed"
    return summary

if __name__ == "__main__":
    print(json.dumps(poll()))
