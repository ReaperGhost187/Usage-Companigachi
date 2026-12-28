"""Read new local commit and push events from a single observed worktree.

No Git process, hooks, network, or project code. The JSON cursor is for local
storage only. Callers receive event times and types, never ref names, commit
messages, identities, paths, or object IDs. A first observation normally sets
a baseline unless the caller supplies its recent successful poll time.
"""
import hashlib
import os
from pathlib import Path
import re
import stat


_MAX_LOG_BYTES = 256 * 1024
_MAX_REMOTE_ENTRIES = 128
_OID = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_COMMITS = (b"commit:", b"commit (initial):", b"commit (amend):",
            b"commit (merge):", b"commit (cherry-pick):", b"commit (revert):",
            b"cherry-pick:", b"revert:")


def _key(value):
    return hashlib.sha256(value).hexdigest()[:32]


def _kind(path):
    # Neither symlinks nor Windows directory junctions are Git metadata.
    try:
        meta = path.lstat()
    except OSError:
        return 0
    if getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return 0
    return stat.S_IFMT(meta.st_mode)


def _pointer(path, prefix=b""):
    if _kind(path) != stat.S_IFREG:
        return None
    with path.open("rb") as stream:
        line = stream.read(8193).rstrip(b"\r\n")
    if len(line) > 8192 or not line.startswith(prefix):
        return None
    value = os.fsdecode(line[len(prefix):])
    if not value or value.startswith(("//", "\\\\")) or "\n" in value or "\0" in value:
        return None
    return Path(os.path.abspath(path.parent / value))


def _gitdir(root):
    marker = root / ".git"
    if _kind(marker) == stat.S_IFDIR:
        git = marker
    else:
        git = _pointer(marker, b"gitdir: ")
        if git is None or _kind(git) != stat.S_IFDIR:
            return None
        # A linked worktree's back-pointer proves which worktree owns HEAD.
        # A submodule stores metadata under its enclosing repo's modules/.
        if git.parent.name == "worktrees":
            if _pointer(git / "gitdir") != marker:
                return None
        elif not any(git.is_relative_to(p / ".git" / "modules") for p in root.parents):
            return None
        if git.resolve(strict=True) != git:
            return None
    return git if _kind(git / "HEAD") == stat.S_IFREG else None


def find_root(path: Path) -> Path | None:
    """Nearest valid worktree, stopping at an unrecognized nested .git."""
    try:
        path = Path(path)
        if str(path).startswith(("//", "\\\\")):
            return None
        path = path.resolve(strict=True)
        if not path.is_dir():
            path = path.parent
        for candidate in (path, *path.parents):
            if _kind(candidate / ".git"):
                return candidate if _gitdir(candidate) else None
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _logs(git):
    logs = git / "logs"
    if _kind(logs) != stat.S_IFDIR:
        return
    if _kind(logs / "HEAD") == stat.S_IFREG:
        yield "head", logs / "HEAD"
    # Remote-tracking logs are shared by all linked worktrees. They do not
    # identify which worktree pushed. Avoid falsely crediting another pet.
    refs = logs / "refs"
    if _kind(git / "commondir") or _kind(git / "worktrees") or _kind(refs) != stat.S_IFDIR:
        return
    remote = refs / "remotes"
    if _kind(remote) != stat.S_IFDIR:
        return
    todo = [remote]
    budget = _MAX_REMOTE_ENTRIES
    while todo:
        folder = todo.pop()
        with os.scandir(folder) as items:
            for entry in items:
                if budget <= 0:
                    return
                budget -= 1
                path = Path(entry.path)
                kind = _kind(path)
                if kind == stat.S_IFDIR:
                    todo.append(path)
                elif kind == stat.S_IFREG and not entry.name.endswith(".lock"):
                    yield _key(os.fsencode(path.relative_to(remote))), path


def _entry(line, head):
    fields, tab, action = line.partition(b"\t")
    if not tab:
        return None
    if head:
        if not action.startswith(_COMMITS):
            return None
    elif action.rstrip(b"\r") != b"update by push":
        return None
    try:
        old, new, author = fields.split(b" ", 2)
        _, timestamp, zone = author.rsplit(b" ", 2)
        if (len(old) != len(new) or not _OID.fullmatch(old) or not _OID.fullmatch(new)
                or old == new or not new.strip(b"0") or not re.fullmatch(rb"\d{1,12}", timestamp)
                or not re.fullmatch(rb"[+-]\d{4}", zone)):
            return None
        return int(timestamp), "commit" if head else "push", _key(new)
    except ValueError:
        return None


def _read_log(path, cursor, start):
    # Verify a short anchor at the previous byte offset. Rewritten or expired
    # histories become a fresh baseline instead of replaying historical lines.
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        offset = 0
        if isinstance(cursor, list) and len(cursor) == 2 and type(cursor[0]) is int:
            offset, anchor = cursor
            if 0 <= offset <= size:
                stream.seek(max(0, offset - 128))
                if _key(stream.read(min(128, offset))) != anchor:
                    start = None
                elif offset == size:
                    return cursor, ()
            else:
                start = None
        # Cap work even if a remote branch has a huge history. Skip a cut
        # first line. A concurrent partial append waits for the next poll.
        begin = max(offset if start is not None else size - 4096, size - _MAX_LOG_BYTES, 0)
        stream.seek(begin)
        data = stream.read(size - begin)
        if len(data) != size - begin:
            raise OSError("Git log changed while reading")
        end = data.rfind(b"\n") + 1
        if not end and begin and (start is None or begin != offset):
            stream.seek(max(0, size - 128))
            return [size, _key(stream.read(min(128, size)))], ()
        position = begin + end
        stream.seek(max(0, position - 128))
        anchor = _key(stream.read(min(128, position)))
        lines = data[:end].split(b"\n") if start is not None else ()
        return [position, anchor], lines[1:] if begin > offset else lines


def observe(root: Path, previous: dict | None, now: int, *,
            first_since: int | None = None) -> tuple[dict, list[tuple[int, str]]]:
    """Return a JSON-safe cursor and new (Unix seconds, commit|push) events.

    Use one cursor per worktree. A missing or unreadable repository produces
    no events. Git reflogs must be enabled. Tags and fetches cannot prove a
    release or a successful push and are deliberately ignored. Pass first_since
    only on discovery after a successful poll within the last 120 seconds.
    Existing cursors and rewritten reflogs never use this lookback.
    """
    prior = previous if isinstance(previous, dict) else {}
    try:
        root = Path(root)
        if str(root).startswith(("//", "\\\\")):
            return {}, []
        git = _gitdir(root.resolve(strict=True))
        if git is None:
            return {}, []
        identity = _key(os.fsencode(git))
        start = prior.get("at")
        if (prior.get("id") != identity or type(start) is not int or not 0 < start <= now
                or not isinstance(prior.get("logs"), dict) or not isinstance(prior.get("seen"), list)):
            start, prior = None, {}
            if (previous in (None, {}) and type(first_since) is int and first_since > 0
                    and 0 <= now - first_since <= 120):
                start = first_since
        seen = [v for v in prior.get("seen", [])[-128:] if isinstance(v, str) and
                re.fullmatch("[a-f0-9]{32}", v)]
        logs, pending = {}, []
        for key, path in _logs(git):
            logs[key], lines = _read_log(path, prior.get("logs", {}).get(key), start)
            for line in lines:
                entry = _entry(line, key == "head")
                if entry and start <= entry[0] <= now:
                    pending.append(entry)
        events = []
        for at, kind, oid in sorted(pending):
            if oid not in seen:
                seen.append(oid)
                events.append((at, kind))
        return {"id": identity, "at": now, "logs": logs, "seen": seen[-128:]}, events
    except (OSError, RuntimeError, ValueError):
        return prior, []
