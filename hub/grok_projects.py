"""Observe active Grok Bot development tools on Linux, without reading arguments.

Only the user's own project folders can be credited. Grok Bot chats, idle
terminals and the desktop process itself provide no project evidence.
"""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import time
from typing import NamedTuple

import activity
import project_watch as watch


STATE = activity.STATE.with_name("grok-project-cursor.json")
PROC = Path("/proc")
TOOLS = re.compile(r"(?:bash|sh|zsh|dash|fish|ksh|git|make|cmake|ninja|cargo|rustc|go|"
                   r"dotnet|node|nodejs|bun|deno|arduino-cli|esptool|python(?:3(?:\.\d+)?)?|"
                   r"(?:[\w-]+-)?(?:gcc|g\+\+|clang|clang\+\+)(?:-\d+)?)")
SKIP = {"grok", "grok-bot", "grok bot", "electron", "resources", "usage-pulse",
        "default", "workspace", "workspaces", "sandbox", "sand-client-persistence"}


class Process(NamedTuple):
    exe: str
    parent: int
    start: int
    cpu: int


def _process(folder, uid):
    """The comm field in /proc/PID/stat can contain spaces and parentheses."""
    try:
        if folder.lstat().st_uid != uid:
            return None
        with (folder / "stat").open("rb") as stream:
            data = stream.read(4096)
        fields = data.rsplit(b") ", 1)[1].split()
        if fields[0] in (b"Z", b"X", b"T", b"t"):
            return None
        exe = Path(os.readlink(folder / "exe")).name
        # Include waited children to notice short commands in a persistent shell.
        return Process(exe, int(fields[1]), int(fields[19]), sum(map(int, fields[11:15])))
    except (OSError, ValueError, IndexError):
        return None


def _descendant(proc, table):
    for _ in range(24):
        parent = table.get(proc.parent)
        if not parent or parent.start > proc.start:
            return False
        if parent.exe == "grok-bot":
            return True
        # Do not follow unrelated clients such as an editor launched from Grok.
        if not TOOLS.fullmatch(parent.exe) and parent.exe not in ("grok", "grok-build", "env"):
            return False
        proc = parent
    return False


def active_paths(state, procfs=PROC):
    uid = os.getuid()
    table = {}
    with os.scandir(procfs) as dirs:
        for index, item in enumerate(dirs):
            if index >= 8192:
                return set()  # A partial view cannot establish a unique owner.
            if item.name.isdecimal() and (proc := _process(Path(item.path), uid)):
                table[int(item.name)] = proc
    old = state.get("samples", {})
    samples, paths = {}, set()
    hz = os.sysconf("SC_CLK_TCK")
    uptime = time.clock_gettime(time.CLOCK_BOOTTIME)
    for pid, proc in table.items():
        if not TOOLS.fullmatch(proc.exe) or not _descendant(proc, table):
            continue
        if len(samples) >= 256:
            return set()
        key = f"{pid}/{proc.start}"
        samples[key] = proc.cpu
        prior = old.get(key)
        if type(prior) is int:
            if proc.cpu <= prior:
                continue
        elif not 0 <= uptime - proc.start / hz <= 20:
            continue  # First scan of a pre-existing idle terminal.
        folder = procfs / str(pid)
        try:
            cwd = os.readlink(folder / "cwd")
            after = _process(folder, uid)
            if len(cwd) <= 1024 and after and after[:3] == proc[:3]:
                paths.add(Path(cwd))
        except OSError:
            pass  # A process may exit between the two reads.
    state["samples"] = samples
    return paths


def _project(cwd, aliases):
    try:
        if not cwd.is_relative_to(watch.HOME) or cwd == watch.HOME:
            return None
        if any(p.casefold() in SKIP for p in cwd.relative_to(watch.HOME).parts):
            return None
        root = watch.named_root(cwd)
        if not root or root == watch.HOME or not root.is_relative_to(watch.HOME):
            return None
        if not watch.display_name(root, aliases):
            return None
        # named_root accepts a plain folder for direct session metadata.
        # A shell's cwd requires stronger evidence.
        if any((root / marker).exists() and not (root / marker).is_symlink()
               for marker in watch.MARKERS):
            return root
    except (OSError, RuntimeError, TypeError, ValueError):
        pass
    return None


def rows(state, paths, aliases, now):
    active = {root for cwd in paths if (root := _project(cwd, aliases))}
    recent = {}
    for path, stamp in state.get("projects", {}).items():
        if (len(path) <= 1024 and type(stamp) is int and 0 <= now - stamp <= watch.WINDOW
                and _project(Path(path), aliases) == Path(path)):
            recent[path] = stamp
    if len(active) == 1:
        recent[str(active.pop())] = now
    elif active:
        for root in active:
            recent.pop(str(root), None)
    items = sorted(recent.items(), key=lambda pair: pair[1])[-12:]
    state["projects"] = dict(items)
    return [("x", Path(path), stamp, "grok-bot") for path, stamp in items]


def tick(dry_run=False):
    state = watch.load(STATE, {})
    now = int(time.time())
    aliases = watch.load(STATE.with_name("project-names.json"), {})
    hints = rows(state, active_paths(state), aliases, now)
    watch.poll(state, hints, aliases, now)
    pending = state["pending"]
    if not dry_run:
        watch.save(STATE, state)
        for channel, payload in list(pending.items()):
            if channel not in ("x-ship", "x-work") or payload.get("slot") != "x":
                raise ValueError("invalid local cursor")
            activity.update(activity.STATE, payload)
            del pending[channel]
            watch.save(STATE, state)
    return {"observed": len(hints), "queued": len(pending)}


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = STATE.parent.stat()
    if (STATE.parent.resolve() != STATE.parent or info.st_uid != os.getuid()
            or info.st_mode & 0o022):
        raise ValueError("unsafe state directory")
    fd = os.open(STATE.with_suffix(".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("unsafe lock")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        summary = tick(args.dry_run)
        if args.dry_run:
            print(json.dumps(summary))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Grok project check unavailable")
        raise SystemExit(1)
