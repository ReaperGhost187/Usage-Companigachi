#!/usr/bin/env python3
"""Read Gemini Models quotas from the signed-in Antigravity CLI without sending a prompt."""
import argparse
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json
import os
from pathlib import Path
import re
import subprocess
import time

import ingest

HOME = Path.home()
BIN = HOME / ".local/share/usage-pulse/bin"
WORKSPACE = HOME / ".local/state/usage-pulse/quota-gemini"
BUCKETS = {"gemini-weekly": ("weekly", "weekly"), "gemini-5h": ("5h", "session")}


def _window(bucket, now):
    fraction = bucket.get("remaining_fraction")
    if type(fraction) not in (int, float, Decimal):
        raise ValueError("Expected numeric quota")
    left = Decimal(str(fraction))
    if not left.is_finite() or not 0 <= left <= 1:
        raise ValueError("Invalid quota fraction")
    used = int(((1 - left) * 100).to_integral_value(rounding=ROUND_HALF_UP))
    raw = bucket.get("reset_time")
    if raw is None and left == 1:
        reset = None
    else:
        if not isinstance(raw, str) or not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})", raw):
            raise ValueError("Missing or malformed quota reset")
        reset = int(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp())
        if not now < reset <= 4102444800:
            raise ValueError("Expired or invalid quota reset")
    return {"used": used, "reset_at": reset}


def extract(payload, now=None):
    """Require both Gemini windows from a single successful zero-turn usage call."""
    if (not isinstance(payload, dict) or payload.get("status") != "SUCCESS"
            or type(payload.get("num_turns")) is not int or payload["num_turns"] != 0):
        raise ValueError("Unsuccessful or unexpected CLI response")
    command = payload.get("command")
    if (not isinstance(command, dict) or command.get("name") != "usage"
            or not isinstance(command.get("data"), dict)):
        raise ValueError("Expected the usage command")
    groups = command["data"].get("groups")
    if not isinstance(groups, list) or not all(isinstance(g, dict) for g in groups):
        raise ValueError("Invalid quota groups")
    matches = [g for g in groups if g.get("name") == "Gemini Models"]
    if len(matches) != 1 or not isinstance(matches[0].get("buckets"), list):
        raise ValueError("Missing or ambiguous Gemini Models group")
    now = int(time.time()) if now is None else now
    windows = {}
    for bucket in matches[0]["buckets"]:
        if not isinstance(bucket, dict) or not isinstance(bucket.get("id"), str):
            raise ValueError("Malformed usage bucket")
        if bucket["id"] not in BUCKETS:
            continue
        expected, key = BUCKETS[bucket["id"]]
        if key in windows or bucket.get("window") != expected:
            raise ValueError("Mismatched or duplicate Gemini window")
        windows[key] = _window(bucket, now)
    if len(windows) != len(BUCKETS):
        raise ValueError("Incomplete Gemini usage")
    return {**windows, "source": "antigravity", "observed_at": now}


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("Ambiguous JSON")
        result[k] = v
    return result


def read_limits():
    WORKSPACE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if WORKSPACE.resolve() != WORKSPACE or any(WORKSPACE.iterdir()):
        raise ValueError("Expected an empty private workspace")
    env = {k: os.environ[k] for k in ("USER", "LOGNAME", "TZ", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                                      "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if k in os.environ}
    env.update(HOME=str(HOME), PATH=f"{BIN}:/usr/local/bin:/usr/bin:/bin",
               LC_ALL="C.UTF-8", LANG="C.UTF-8", BROWSER="/bin/false", NO_COLOR="1")
    # agy 1.6.4 selects a different local profile in a desktop session.
    # Use the headless profile authorized by Connect-Moffy over SSH. This
    # child-only hint does not open a connection or carry sign-in material.
    env["SSH_CONNECTION"] = "headless"
    exe = str(BIN / "agy")
    options = dict(cwd=WORKSPACE, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   check=True)
    subprocess.run([exe, "login", "--status"], timeout=10, stdout=subprocess.DEVNULL, **options)
    result = subprocess.run([exe, "usage", "--json"], timeout=25, stdout=subprocess.PIPE, **options)
    return extract(json.loads(result.stdout, object_pairs_hook=_unique, parse_float=Decimal))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Read and validate quotas without publishing")
    args = parser.parse_args(argv)
    try:
        record = read_limits()
    except Exception:
        # Errors from the CLI and JSON decoder can include private account details.
        print("Antigravity usage unavailable")
        return 1
    if not args.check:
        try:
            reply = ingest.exchange({"gemini": record})
            if (reply.get("schema") != 1 or reply.get("demo") is not False
                    or reply["accounts"]["gemini"] != record):
                raise ValueError("Unverified hub result")
        except Exception:
            print("Antigravity publication unverified")
            return 1
    action = "checked" if args.check else "published"
    print(f"Antigravity {action} weekly={record['weekly']['used']}% 5h={record['session']['used']}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
