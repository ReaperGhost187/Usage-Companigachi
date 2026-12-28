#!/usr/bin/env python3
"""Record Usage Pulse project events locally on the hub.

    python3 activity.py gpt coding "Usage Pulse"
    python3 activity.py shared shipped "Usage Pulse" --at UNIX_SECONDS
    python3 activity.py --clear gpt

For automation, send a single JSON object over stdin with --stdin. Fields
are slot, kind, project (a short public alias) and optional at (Unix seconds).
Only use shipped after a successful commit, push, deployment or release.
Shared events stay available in local history without crediting any pet.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

STATE = Path.home() / ".local/state/usage-pulse/activity.json"
SLOTS = ("shared", "gpt", "x", "claude1", "claude2", "gemini")
KINDS = ("coding", "research", "working", "shipped")
WEEK = 7 * 24 * 3600
MAX_FILE = 65536
MAX_INPUT = 1024


def alias(value):
    # Never extract a name from an arbitrary file path, URL or commit.
    if (not isinstance(value, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+&-]{0,23}", value)
            or value.endswith(" ") or ".." in value
            or re.fullmatch(r"[a-fA-F0-9]{7,24}", value)):
        raise ValueError("expected a short project alias")
    return value


def timestamp(value, now):
    if type(value) is not int or not 0 < value <= now:
        raise ValueError("invalid event time")
    return value


def event(raw, now):
    if not isinstance(raw, dict) or set(raw) - {"slot", "kind", "project", "at"}:
        raise ValueError("unexpected activity fields")
    if raw.get("slot") not in SLOTS or raw.get("kind") not in KINDS:
        raise ValueError("unknown slot or activity")
    return raw["slot"], raw["kind"], alias(raw.get("project")), timestamp(raw.get("at", now), now)


def _record(raw, now):
    """Keep work and release clocks independent, including legacy ship-only rows."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        raise ValueError("invalid record")
    project = alias(raw.get("project"))
    at = timestamp(raw.get("at"), now)
    result = {"project": project, "kind": raw["kind"], "at": at}
    if raw["kind"] == "shipped":
        result.update(shipped=project, shipped_at=at)
    elif "shipped" in raw or "shipped_at" in raw:
        result.update(shipped=alias(raw.get("shipped")),
                      shipped_at=timestamp(raw.get("shipped_at"), now))
    # Keep only the last verified shipment per alias in the rolling window.
    history = raw.get("_recent", {})
    if not isinstance(history, dict):
        raise ValueError("invalid activity history")
    recent = {alias(name).lower(): stamp for name, stamp in history.items()
              if timestamp(stamp, result.get("shipped_at", at)) > now - WEEK}
    if result.get("shipped_at", 0) > max(0, now - WEEK):
        recent[result["shipped"].lower()] = result["shipped_at"]
    if recent:
        result["_recent"] = recent
    return result


def _read(path):
    if path.is_symlink():
        raise ValueError("invalid state path")
    try:
        if not path.exists():
            return {}
        if not path.is_file():
            raise ValueError("expected regular file")
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE + 1)
    except FileNotFoundError:
        return {}
    if len(raw) > MAX_FILE:
        raise ValueError("oversized activity file")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or set(data) - set(SLOTS):
        raise ValueError("invalid activity file")
    return data


def snapshot_activity(path, now, *, include_shared=False):
    """Return only each pet's own activity. Omit damaged or missing records."""
    try:
        source = _read(path)
    except (OSError, ValueError, RecursionError):
        return {}
    public = {}
    for slot, raw in source.items():
        if slot == "shared" and not include_shared:
            continue
        try:
            record = _record(raw, now)
        except ValueError:
            continue
        record["shipped_7d"] = len(record.pop("_recent", {}))
        public[slot] = record
    return public


@contextmanager
def _locked(path):
    """Serialize local deployment hooks. Hub readers see an atomic rename."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path.with_suffix(".lock"), flags, 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _store(path, data):
    payload = json.dumps(data, separators=(",", ":")).encode("ascii")
    if len(payload) > MAX_FILE:
        raise ValueError("activity history is full")
    fd, temp = tempfile.mkstemp(prefix=".activity-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def update(path, raw=None, *, clear=None):
    if clear is not None and (clear not in SLOTS or raw is not None):
        raise ValueError("expected a single slot to clear")
    with _locked(path):
        now = int(time.time())
        data = _read(path)
        if clear is not None:
            data.pop(clear, None)
        else:
            slot, kind, project, at = event(raw, now)
            previous = _record(data[slot], now) if slot in data else {}
            if kind == "shipped":
                if at > previous.get("shipped_at", 0):
                    previous.update(shipped=project, shipped_at=at)
                    # A ship-only row also serves as its own primary caption.
                    if previous.get("kind", "shipped") == "shipped":
                        previous.update(project=project, kind=kind, at=at)
                recent = previous.setdefault("_recent", {})
                key = project.lower()
                recent[key] = max(at, recent.get(key, 0))
            elif previous.get("kind") == "shipped" or at > previous.get("at", 0):
                # A delayed first work event can fill a ship-only row. From
                # then on only a newer work event may change the work clock.
                previous.update(project=project, kind=kind, at=at)
            data[slot] = _record(previous, now)
        _store(path, data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slot", nargs="?", choices=SLOTS)
    parser.add_argument("kind", nargs="?", choices=KINDS)
    parser.add_argument("project", nargs="?", help="public display name, 1 to 24 ASCII characters")
    parser.add_argument("--at", type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stdin", action="store_true", help="read one JSON event")
    mode.add_argument("--clear", choices=SLOTS, help="forget this slot's current and shipped projects")
    args = parser.parse_args(argv)
    if (args.stdin or args.clear) and (args.slot or args.at is not None):
        parser.error("use a single update mode")
    try:
        if args.clear:
            update(STATE, clear=args.clear)
        elif args.stdin:
            payload = sys.stdin.buffer.read(MAX_INPUT + 1)
            if len(payload) > MAX_INPUT:
                raise ValueError("event too large")
            update(STATE, json.loads(payload.decode("utf-8")))
        else:
            if args.project is None:
                parser.error("provide slot, kind and project alias")
            raw = {"slot": args.slot, "kind": args.kind, "project": args.project}
            if args.at is not None:
                raw["at"] = args.at
            update(STATE, raw)
    except (OSError, ValueError, RecursionError):
        print("Activity unchanged. Check the event fields, time and local state file.", file=sys.stderr)
        return 1
    print("Activity cleared" if args.clear else "Activity recorded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
