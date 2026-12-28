"""Local project hints from coding clients. No terminal, prompt or transcript APIs.

Only the slot, workspace path, activity timestamp and constant source label leave
this module. The caller resolves local paths into safe public aliases.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
from urllib.parse import unquote, urlsplit


_WEEK = 7 * 86400
_ROWS = 128
_MAX_FILE = 1024 * 1024
_MAX_BYTES = 8 * _MAX_FILE
_IGNORED = {"usagepulse", "quota-1", "quota-2", "quota-claude1", "quota-claude2", "quota-gpt"}


def _stamp(value, now):
    """Clients store seconds, milliseconds, or UTC/offset ISO timestamps."""
    try:
        if isinstance(value, str) and len(value) <= 48:
            if re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]+)?", value):
                value = float(value)
            elif re.match(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d", value):
                date = datetime.fromisoformat(value)
                value = (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp()
        if type(value) in (int, float):
            stamp = int(value / 1000 if value >= 100_000_000_000 else value)
            if 0 < stamp <= now and now - stamp <= _WEEK:
                return stamp
    except (ValueError, OSError, OverflowError):
        pass
    return None


def _workspace(value):
    if not isinstance(value, str) or len(value) > 4096 or not value.isprintable():
        return None
    # Windows may report a local drive with a long-path prefix. Never probe a
    # network share, device path or relative working directory from a client.
    if re.match(r"^\\\\\?\\[a-zA-Z]:\\", value):
        value = value[4:]
    if value.replace("\\", "/").startswith("//"):
        return None
    path = Path(value)
    if not path.is_absolute() or any(part.casefold() in _IGNORED for part in path.parts):
        return None
    return path


def _kind(path):
    try:
        info = path.lstat()
        if not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return stat.S_IFMT(info.st_mode)
    except OSError:
        pass
    return 0


def _metadata(base, depth, filename=None):
    """Walk a fixed-depth metadata layout with per-source I/O limits."""
    stack = [(base, depth)]
    files = []
    budget = 4096
    while stack and budget:
        folder, level = stack.pop()
        if _kind(folder) != stat.S_IFDIR:
            continue
        try:
            with os.scandir(folder) as items:
                for item in items:
                    if budget <= 0:
                        break
                    budget -= 1
                    if level:
                        if item.is_dir(follow_symlinks=False):
                            stack.append((Path(item.path), level - 1))
                    elif (item.name == filename if filename else item.name.endswith(".json")
                          and ".enc." not in item.name):
                        info = item.stat(follow_symlinks=False)
                        if stat.S_ISREG(info.st_mode) and 0 < info.st_size <= _MAX_FILE:
                            files.append((info.st_mtime_ns, item.path, info.st_size))
        except OSError:
            continue
    remaining = _MAX_BYTES
    for _, name, size in sorted(files, reverse=True)[:_ROWS]:
        path = Path(name)
        if size > remaining or _kind(path) != stat.S_IFREG:
            continue
        try:
            with path.open("rb") as stream:
                raw = stream.read(min(_MAX_FILE, remaining) + 1)
            remaining -= len(raw)
            if remaining < 0 or len(raw) > _MAX_FILE:
                continue
            item = json.loads(raw.decode("utf-8-sig"))
            if isinstance(item, dict):
                yield item
        except (OSError, ValueError, RecursionError):
            continue


@contextmanager
def _reader(path):
    """Bound work on the client's live database. Never hold a connection across a poll."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.08)) as db:
        db.execute("PRAGMA query_only = ON")
        db.execute("PRAGMA trusted_schema = OFF")
        deadline = time.monotonic() + .15
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 2000)
        yield db


def _sql(path, table, field):
    """Only static table and column names are used. Skip busy or changed DBs."""
    if _kind(path) != stat.S_IFREG:
        return
    try:
        with _reader(path) as db:
            columns = {c[1] for c in db.execute(f"PRAGMA table_info({table})")}
            if not {"cwd", field} <= columns:
                return
            where = ["typeof(cwd) = 'text'", "length(cwd) BETWEEN 1 AND 4096"]
            if table == "threads":
                if not {"source", "archived"} <= columns:
                    return
                where.append("source IN ('vscode', 'cli')")
            for flag in ("archived", "is_archived"):
                if flag in columns:
                    where.append(f"coalesce({flag}, 0) = 0")
            if "archived_at" in columns:
                where.append("archived_at IS NULL")
            for key in ("agent_role", "agent_nickname"):
                if key in columns:
                    where.append(f"coalesce({key}, '') = ''")
            if "agent_path" in columns:
                where.append("coalesce(agent_path, '') IN ('', '/root')")
            if table != "threads" and "source" in columns:
                where.append("coalesce(source, '') NOT LIKE '%subagent%'")
            query = (f"SELECT cwd, {field} FROM {table} WHERE " + " AND ".join(where) +
                     f" ORDER BY {field} DESC LIMIT ?")
            yield from db.execute(query, (_ROWS,))
    except (sqlite3.Error, ValueError, OSError):
        return


def _local_uri(raw):
    """Accept one local workspace only. Never resolve a remote workspace or multi-root list."""
    try:
        items = json.loads(raw)
        if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], str):
            return None
        uri = items[0]
        if (not uri.startswith("file:///") or not uri.isprintable()
                or re.search(r"%(?![0-9A-Fa-f]{2})|%(?:2[fF]|5[cC])", uri)):
            return None
        parsed = urlsplit(uri)
        if parsed.netloc or parsed.query or parsed.fragment:
            return None
        path = unquote(parsed.path, errors="strict")
        if "\\" in path or path.startswith("//") or ".." in path.split("/"):
            return None
        if os.name == "nt":
            if not re.match(r"^/[a-zA-Z]:/", path) or ":" in path[3:]:
                return None
            path = path[1:]
        elif re.match(r"^/[a-zA-Z]:/", path):
            return None
        return _workspace(path)
    except (ValueError, TypeError, RecursionError):
        return None


def _antigravity(home, now):
    # These two clients can mirror the same CLI turn. The last real user input
    # is the clock, so sync, idle redraws and reopening a folder don't count.
    latest = {}
    for profile in ("antigravity", "antigravity-cli"):
        path = home / ".gemini" / profile / "conversation_summaries.db"
        if (_kind(path.parent.parent) != stat.S_IFDIR or _kind(path.parent) != stat.S_IFDIR
                or _kind(path) != stat.S_IFREG):
            continue
        try:
            with _reader(path) as db:
                rows = db.execute("""
                    SELECT workspace_uris, last_user_input_time FROM conversation_summaries
                    WHERE nesting_depth = 0 AND coalesce(parent_conversation_id, '') = ''
                      AND killed = 0 AND step_count > 0 AND status NOT LIKE '%archiv%'
                      AND typeof(workspace_uris) = 'text' AND length(workspace_uris) BETWEEN 1 AND 8192
                      AND last_user_input_time IS NOT NULL
                    ORDER BY last_user_input_time DESC LIMIT ?
                    """, (_ROWS,))
                for raw, value in rows:
                    stamp = _stamp(value, now)
                    path_hint = _local_uri(raw)
                    if path_hint and stamp and now - stamp <= 86400:
                        latest[path_hint] = max(stamp, latest.get(path_hint, 0))
        except (sqlite3.Error, ValueError, OSError):
            continue
    for path, stamp in latest.items():
        yield "gemini", path, stamp, "antigravity"


def _raw(home, local):
    for db, table, field, slot, source in (
        (home / ".codex/state_5.sqlite", "threads", "updated_at", "gpt", "codex"),
        (home / ".codex/sqlite/codex.db", "local_thread_catalog", "source_updated_at",
         "gpt", "codex-catalog"),
        (home / ".grok/sessions/session_search.sqlite", "session_docs", "updated_at",
         "x", "grok-index"),
    ):
        for cwd, stamp in _sql(db, table, field):
            yield slot, cwd, stamp, source
    # The CLI profiles on this machine are reversed relative to the desktops.
    for profile, slot in ((home / ".claude", "claude2"),
                          (local / "ClaudeCode-Account2", "claude1")):
        for item in _metadata(profile / "sessions", 0):
            if (item.get("kind") in ("subagent", "teammate", "worker", "daemon")
                    or item.get("status") == "archived"):
                continue
            yield slot, item.get("cwd"), item.get("updatedAt"), "claude-cli"
    for profile, slot in (
        (local / "Claude-Data/claude_pzs8sxrjxfjjc", "claude1"),
        (local / "Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude-Second", "claude2"),
    ):
        for item in _metadata(profile / "claude-code-sessions", 2):
            if not item.get("isArchived"):
                at = item.get("lastTurnEdgeAt") or item.get("lastActivityAt")
                yield slot, item.get("cwd"), at, "claude-desktop"
    for item in _metadata(home / ".grok/agent-host-daemon/sessions", 1, "meta.json"):
        paths = item.get("workspacePaths")
        if not item.get("isArchived") and isinstance(paths, list) and len(paths) == 1:
            yield "x", paths[0], item.get("updatedAtMs"), "grok-build"


def collect(home: Path, local: Path, now: int):
    """Yield recent local (slot, cwd, Unix time, source) hints only."""
    for slot, cwd, value, source in _raw(Path(home), Path(local)):
        at = _stamp(value, now)
        path = _workspace(cwd)
        if path is not None and at is not None:
            yield slot, path, at, source
    yield from _antigravity(Path(home), now)
