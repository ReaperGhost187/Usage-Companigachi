"""Read one local subscription meter for the USB companion.

No hub, network listener, credentials file or sign-in flow is needed here.
Only the selected official client runs. Claude 2 also checks that Claude 1
is a distinct login. Profile identities never leave the function.
"""
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import antigravity_meter
import codex_collector
import hub


_CLIENT = {"claude1": "claude", "claude2": "claude", "gpt": "codex", "gemini": "agy"}
_INSTALL = {"claude": "Install the Claude Code CLI.",
            "codex": "Install the Codex CLI.",
            "agy": "Install the Antigravity CLI (agy)."}
_HELP = {"claude": "Check /usage in this Claude Code profile.",
         "codex": "Check Codex login and subscription limits.",
         "agy": "Check Antigravity login and Gemini limits.",
         "x": "Open Settings > Usage in Grok Bot and leave it open."}
_SOURCES = {"claude": "claude-cli", "codex": "codex-app-server",
            "agy": "antigravity", "x": "grok-usage"}
_QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_CONSOLE = threading.Lock()


def _search_dirs(client: str) -> list[Path]:
    home = Path.home()
    # Search explicit absolute PATH directories, never implicit cwd or
    # relative search entries. GUI and sign-in launches often have a short PATH.
    paths = [Path(p.strip('"')) for p in os.get_exec_path() if p]
    paths.extend([home / ".local/bin", home / ".agy/bin", home / ".antigravity/bin"])
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        paths.extend([local / "Microsoft/WinGet/Links", local / "Programs/OpenAI/Codex/bin",
                      local / "Programs/Antigravity/bin"])
    else:
        paths.extend([Path("/opt/homebrew/bin"), Path("/usr/local/bin"),
                      home / ".npm-global/bin", home / ".volta/bin", home / "bin"])
        if client == "codex":
            paths.extend([Path("/Applications/Codex.app/Contents/Resources"),
                          home / "Applications/Codex.app/Contents/Resources"])
    return list(dict.fromkeys(p for p in paths if p.is_absolute()))


def find_cli(name: str) -> Path | None:
    """Locate a client for checking or interactive setup. Never run a shell."""
    if name not in _INSTALL:
        return None
    filename = name + (".exe" if sys.platform == "win32" else "")
    for directory in _search_dirs(name):
        candidate = directory / filename
        try:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                # Preserve npm/Homebrew shim names and their associated bin dir.
                return candidate
        except OSError:
            continue
    return None


def _environment(client, exe, base=None):
    # Narrow the child environment to the desktop session and its user
    # directories. Never inherit API keys or credentials for a different CLI.
    base = os.environ if base is None else base
    keys = ("APPDATA", "COMSPEC", "HOME", "HOMEDRIVE", "HOMEPATH", "LANG", "LC_ALL",
            "LOCALAPPDATA", "LOGNAME", "PATHEXT", "PROGRAMDATA", "PROGRAMFILES",
            "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "TZ", "USER", "USERNAME",
            "USERPROFILE", "WINDIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME")
    env = {key: base[key] for key in keys if key in base}
    if client == "claude":
        env.update(USAGE_PULSE_METER="1", DISABLE_AUTOUPDATER="1")
        if "CLAUDE_CONFIG_DIR" in base:
            env["CLAUDE_CONFIG_DIR"] = base["CLAUDE_CONFIG_DIR"]
    if client == "codex" and "CODEX_HOME" in base:
        env["CODEX_HOME"] = base["CODEX_HOME"]
    dirs = dict.fromkeys([exe.parent, *_search_dirs(client)])
    env.update(PATH=os.pathsep.join(map(str, dirs)), NO_COLOR="1",
               BROWSER="NUL" if sys.platform == "win32" else "/usr/bin/false")
    return env


def _command(exe, args, cwd, env, timeout, *, diagnostic=False, discard=False):
    return subprocess.run([str(exe), *args], cwd=cwd, env=env, timeout=timeout,
                          stdin=subprocess.DEVNULL, creationflags=_QUIET,
                          stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
                          stderr=subprocess.STDOUT if diagnostic else subprocess.DEVNULL)


def _workspace(work, slot):
    root = Path(work).absolute()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if root.resolve() != root:
        raise ValueError("Redirected workspace")
    cwd = root / slot
    cwd.mkdir(exist_ok=True, mode=0o700)
    if cwd.resolve() != cwd or not cwd.is_dir() or any(cwd.iterdir()):
        raise ValueError("Unsafe workspace")
    if os.name == "posix" and (cwd.stat().st_uid != os.getuid() or cwd.stat().st_mode & 0o077):
        raise ValueError("Shared workspace")
    return cwd


def _codex(exe, cwd):
    env = _environment("codex", exe)
    login = _command(exe, ["login", "status"], cwd, env, 8, diagnostic=True)
    lines = {line.strip().lower() for line in login.stdout.splitlines()}
    if login.returncode or not lines.intersection({b"logged in using chatgpt", b"logged in with chatgpt"}):
        return "Sign in to Codex with your ChatGPT account.", None
    return "ok", codex_collector.read_limits(str(exe), cwd=cwd, env=env)


def _gemini(exe, cwd):
    env = _environment("agy", exe)
    if _command(exe, ["login", "--status"], cwd, env, 10, discard=True).returncode:
        return "Sign in to the Antigravity CLI with agy login.", None
    reply = _command(exe, ["usage", "--json"], cwd, env, 25)
    if reply.returncode:
        return _HELP["agy"], None
    payload = json.loads(reply.stdout, parse_float=Decimal,
                         object_pairs_hook=antigravity_meter._unique)
    return "ok", antigravity_meter.extract(payload)


def _claude_identity(exe, cwd, env):
    reply = _command(exe, ["auth", "status", "--json"], cwd, env, 6)
    if not reply.returncode:
        data = json.loads(reply.stdout)
        address = data.get("email")
        if (data.get("loggedIn") is True and data.get("authMethod") == "claude.ai"
                and isinstance(address, str) and address.count("@") == 1
                and all(address.strip().split("@"))):
            return address.strip().casefold()
    return None


def _claude_record(data):
    from claude_poll import reset
    now = int(time.time())
    record = {"source": "claude-cli", "observed_at": now}
    for name in ("weekly", "session"):
        record[name] = {"used": data[name]["used"],
                        "reset_at": reset(data[name]["reset"], now, name)}
    return record


def _claude(slot, cwd, exe, profile, read_usage):
    # The USB companion uses CLI order directly, independent of any mapping
    # the optional Windows-to-Linux desktop relay has configured.
    env = _environment("claude", exe, profile(slot))
    before = _claude_identity(exe, cwd, env)
    if not before:
        return f"Sign in to Claude Code profile {slot[-1]}.", None
    if slot == "claude2":
        primary_env = _environment("claude", exe, profile("claude1"))
        primary = _claude_identity(exe, cwd, primary_env)
        if not primary:
            return "Sign in to Claude 1 to verify distinct profiles.", None
        if primary == before:
            return "Use a different Claude account for profile 2.", None
    status, data = read_usage(exe, cwd, env)
    if status == "needs-review":
        return f"Open Claude {slot[-1]} setup to review its workspace.", None
    if status != "ok" or not data:
        return _HELP["claude"], None
    if (_claude_identity(exe, cwd, env) != before
            or (slot == "claude2" and _claude_identity(exe, cwd, primary_env) != primary)):
        return "Claude profile changed. Check sign-in and retry.", None
    return "ok", _claude_record(data)


def _grok(cwd):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(__file__).resolve().with_name("read_desktop.ps1")
    args = ["-NoProfile", "-NonInteractive", "-File", str(script), "-Only", "x"]
    reply = _command(shell, args, cwd, _environment("x", shell), 15)
    if reply.returncode:
        return _HELP["x"], None
    pane = json.loads(reply.stdout).get("x")
    if not pane:
        return _HELP["x"], None
    # The pane exposes a weekly bar without a provider refresh timestamp.
    return "ok", {"source": "grok-usage", "observed_at": int(time.time()),
                  "weekly": {"used": pane["weekly"]["used"], "reset_at": None}}


def read_feed(slot: str, work: Path) -> tuple[str, dict | None]:
    """Return a clean display record or a safe instruction. No cached reads."""
    if slot not in hub.ACCOUNTS:
        return "Choose a supported account.", None
    if slot == "x" and sys.platform != "win32":
        return "Use the optional Linux hub for Grok Bot.", None
    client = _CLIENT.get(slot, "x")
    try:
        cwd = _workspace(work, slot)
    except (OSError, ValueError, RuntimeError):
        return f"Check access to the empty {slot} work folder.", None
    try:
        if client == "x":
            status, record = _grok(cwd)
        else:
            exe = find_cli(client)
            if exe is None:
                return _INSTALL[client], None
            if client == "codex":
                status, record = _codex(exe, cwd)
            elif client == "agy":
                status, record = _gemini(exe, cwd)
            elif sys.platform == "darwin":
                import companion_mac
                status, record = companion_mac.read_claude(slot, Path(work), exe)
            elif sys.platform == "win32":
                import claude_poll
                import claude_console
                # ConPTY briefly manipulates process-wide standard handles.
                with _CONSOLE:
                    status, record = _claude(slot, cwd, exe, claude_poll.profile,
                                             claude_console.read_usage)
            else:
                return "Use the Linux hub to check Claude on Linux.", None
        if status != "ok":
            return status, None
        clean = hub.account_record(slot, record)
        now = int(time.time())
        if (clean["source"] != _SOURCES[client] or "observed_at" not in record
                or not 0 <= now - clean["observed_at"] <= 120
                or all(clean[w]["used"] is None for w in ("session", "weekly"))
                or any(clean[w]["reset_at"] is not None and clean[w]["reset_at"] <= now
                       for w in ("session", "weekly"))):
            return _HELP[client], None
        return "ok", clean
    except Exception:
        # Subprocess errors and malformed CLI JSON can contain private data.
        return _HELP[client], None


def read_claude_pair(work: Path):
    """Read both selected profiles as one batch; never return either if identities shift."""
    slots = ('claude1', 'claude2')
    failure = {slot: ('Verify two distinct Claude logins.', None) for slot in slots}
    try:
        exe = find_cli('claude')
        if exe is None:
            return {slot: (_INSTALL['claude'], None) for slot in slots}
        if sys.platform == 'darwin':
            from companion_mac import _profile as profile
        elif sys.platform == 'win32':
            from claude_poll import profile
        else:
            return failure
        cwd = _workspace(work, 'claude1')
        def identities():
            return tuple(_claude_identity(exe, cwd, _environment('claude', exe, profile(slot))) for slot in slots)
        before = identities()
        if not all(before) or before[0] == before[1]:
            return failure
        results = {slot: read_feed(slot, work) for slot in slots}
        if identities() != before or any(status != 'ok' for status, _ in results.values()):
            return failure
        return results
    except Exception:
        return failure
