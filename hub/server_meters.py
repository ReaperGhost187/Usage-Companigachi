"""Private Linux meters. Sign-in is a separate, user-initiated operation."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

import codex_collector
import ingest
import linux_console
from claude_poll import fingerprint, reset
from hub import normalize

HOME = Path.home()
BIN = HOME / ".local/share/usage-pulse/bin"
CONFIG = HOME / ".config/usage-pulse"
STATE = HOME / ".local/state/usage-pulse"
SLOTS = ("claude1", "claude2", "gpt")
SOURCE = {"claude1": "server-claude", "claude2": "server-claude", "gpt": "server-codex"}
MAX_AGE = {"claude1": 900, "claude2": 900, "gpt": 360, "x": 1800}


def client(slot):
    if slot not in SLOTS:
        raise ValueError("Unknown slot")
    claude = slot != "gpt"
    exe = BIN / ("claude" if claude else "codex")
    cwd = STATE / ("quota-" + slot)
    # Neither service keys nor model API keys belong in a CLI's environment.
    env = {key: os.environ[key] for key in ("USER", "LOGNAME", "TZ") if key in os.environ}
    env.update(HOME=str(HOME), PATH=f"{BIN}:/usr/local/bin:/usr/bin:/bin",
               LC_ALL="C.UTF-8", LANG="C.UTF-8", TERM="xterm-256color",
               BROWSER="/bin/false", DISABLE_AUTOUPDATER="1")
    env["CLAUDE_CONFIG_DIR" if claude else "CODEX_HOME"] = str(CONFIG / "profiles" / slot)
    return exe, cwd, env


def _pin(slot):
    try:
        pins = json.loads((CONFIG / "account-pins.json").read_text(encoding="utf-8-sig"))
        values = [pins[k]["email"] for k in ("claude1", "claude2")]
        if values[0] != values[1] and all(re.fullmatch("[0-9a-f]{64}", v) for v in values):
            return pins[slot]["email"]
    except (KeyError, TypeError, OSError, ValueError):
        pass
    return None


def _safe_directory(folder):
    if not folder.is_dir() or folder.resolve() != folder:
        return False
    meta = folder.stat()
    return meta.st_uid == os.getuid() and not (meta.st_mode & 0o022)


def login_status(slot):
    """Verify the official client and account without exposing its auth response."""
    exe, cwd, env = client(slot)
    if not exe.is_file() or not os.access(exe, os.X_OK):
        return "missing-cli"
    try:
        if not all(_safe_directory(d) for d in (cwd, CONFIG / "profiles" / slot)):
            return "awaiting-setup"
        if any(cwd.iterdir()):
            return "awaiting-setup"
        if slot != "gpt":
            expected = _pin(slot)
            if not expected:
                return "check-pins"
        args = ["login", "status"] if slot == "gpt" else ["auth", "status", "--json"]
        p = subprocess.run([str(exe), *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=8)
        if p.returncode:
            return "signed-out"
        if slot == "gpt":
            lines = {line.strip().lower() for line in (p.stdout + b"\n" + p.stderr).splitlines()}
            return "ok" if lines.intersection({b"logged in using chatgpt", b"logged in with chatgpt"}) else "wrong-account"
        info = json.loads(p.stdout)
        if info.get("loggedIn") is not True or info.get("authMethod") != "claude.ai":
            return "signed-out"
        return "ok" if fingerprint(info.get("email") or "") == expected else "wrong-account"
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        return "login-unavailable"


def _fresh(slot, record, now):
    source = "server-grok" if slot == "x" else SOURCE[slot]
    if record["source"] != source or type(record.get("observed_at")) is not int:
        return False
    if not 0 < record["observed_at"] <= now or not 0 <= now - record["observed_at"] < MAX_AGE[slot]:
        return False
    for key in ("weekly", "session"):
        w = record[key]
        if w["used"] is None and not (key == "session" and slot in ("gpt", "x")):
            return False
        if w["reset_at"] and w["reset_at"] <= now:
            return False
    return True


def _observe(slot):
    status = login_status(slot)
    if status != "ok":
        return status, None
    exe, cwd, env = client(slot)
    if slot == "gpt":
        record = codex_collector.read_limits(str(exe), cwd=cwd, env=env)
    else:
        status, data = linux_console.read_usage(exe, cwd, env)
        if status != "ok":
            return status, None
        now = int(time.time())
        record = {"observed_at": now}
        for name in ("weekly", "session"):
            record[name] = {"used": data[name]["used"],
                            "reset_at": reset(data[name]["reset"], now, name)}
    if login_status(slot) != "ok":
        return "profile-changed", None
    record["source"] = SOURCE[slot]
    clean = normalize(record)
    if not _fresh(slot, clean, int(time.time())):
        return "incomplete-meter", None
    ingest.exchange({slot: clean})
    # Concurrent PC publication can win the race. Never credit its snapshot
    # to a server client, even if all the percentages happen to be identical.
    reply = ingest.exchange({})
    found = reply["accounts"][slot]
    if reply.get("demo") is not False or any(found.get(k) != v for k, v in clean.items()):
        return "verify-failed", None
    return "ok", clean


def _load():
    try:
        result = json.loads((STATE / "meters.json").read_text())
        if isinstance(result, dict):
            return result
    except (OSError, ValueError):
        pass
    return {}


def _save(records):
    tmp = STATE / "meters.tmp"
    tmp.write_text(json.dumps(records, separators=(",", ":")))
    os.replace(tmp, STATE / "meters.json")


def latest(slot):
    """A failed or interrupted attempt invalidates any previous success."""
    try:
        item = _load()[slot]
        if item["status"] != "ok" or type(item["checked"]) is not int:
            return False
        if item["record"]["observed_at"] < item["checked"]:
            return False
        return _fresh(slot, normalize(item["record"]), int(time.time()))
    except (KeyError, TypeError, ValueError):
        return False


def refresh(force=False):
    records = _load()
    now = int(time.time())
    for slot in SLOTS:
        # A few seconds of jitter in the two-minute timer shouldn't add a full cycle.
        if slot != "gpt" and not force and latest(slot):
            if 0 <= now - records[slot]["checked"] < 590:
                continue
        records[slot] = {"checked": now, "status": "checking"}
        _save(records)
        try:
            status, record = _observe(slot)
        except Exception:
            status, record = "check-failed", None
        records[slot]["status"] = status
        if status == "ok":
            records[slot]["record"] = record
        _save(records)
    print(" ".join(f"{k}={records[k]['status']}" for k in SLOTS))
    return all(latest(slot) for slot in SLOTS)


def _units_healthy():
    def systemctl(*args):
        return subprocess.check_output(["systemctl", "--user", *args],
                                       stderr=subprocess.DEVNULL, text=True, timeout=6)
    for unit in ("usage-pulse.service", "usage-pulse-meters.timer", "usage-pulse-grok.timer"):
        if systemctl("is-enabled", unit).strip() != "enabled":
            return False
        if systemctl("is-active", unit).strip() != "active":
            return False
    # A successful oneshot normally goes inactive between scheduled checks.
    info = systemctl("show", "usage-pulse-meters.service", "-p", "LoadState", "-p", "Result",
                     "-p", "ExecMainStatus", "-p", "ExecMainExitTimestampMonotonic")
    unit = dict(line.split("=", 1) for line in info.splitlines() if "=" in line)
    return (unit["LoadState"] == "loaded" and unit["Result"] == "success"
            and unit["ExecMainStatus"] == "0" and int(unit["ExecMainExitTimestampMonotonic"]) > 0)


def ready():
    try:
        if not all(latest(slot) for slot in SLOTS) or not _units_healthy():
            return False
        records = _load()
        if any(login_status(slot) != "ok" for slot in SLOTS):
            return False
        snap = ingest.exchange({})
        if snap.get("demo") is not False or snap.get("schema") != 1:
            return False
        now = int(time.time())
        for slot in SLOTS:
            found = normalize(snap["accounts"][slot])
            if not _fresh(slot, found, now) or found != records[slot]["record"]:
                return False
        return _fresh("x", normalize(snap["accounts"]["x"]), now)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        return False


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--ready", action="store_true", help="Check if the Windows relay can retire")
    group.add_argument("--force", action="store_true", help="Refresh every profile now")
    args = parser.parse_args()
    os.umask(0o077)
    STATE.mkdir(exist_ok=True, parents=True, mode=0o700)
    with (STATE / "meters.lock").open("a") as lock:
        deadline = time.monotonic() + (90 if args.force else 0)
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    print("Meter check busy")
                    return 1 if args.force or args.ready else 0
                time.sleep(1)
        if args.ready:
            ok = ready()
            print("ready" if ok else "pending")
            return 0 if ok else 1
        complete = refresh(args.force)
        return 1 if args.force and not complete else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print("Server meter check unavailable")
        raise SystemExit(1)
