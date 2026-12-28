"""Read Claude Code usage in a private terminal on a Mac."""
from contextlib import ExitStack
import os
from pathlib import Path
import signal
import subprocess
import sys

import companion_feeds as feeds
import hub
import linux_console


def _second_profile():
    return Path.home() / "Library/Application Support/Usage Pulse/ClaudeCode-Account2"


def _profile(slot):
    # The first account always uses the default profile, even when the GUI
    # was launched from a shell configured for a different Claude account.
    env = {k: os.environ[k] for k in ("USER", "LOGNAME", "TMPDIR", "TZ") if k in os.environ}
    env.update(HOME=str(Path.home()), LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8")
    if slot == "claude2":
        env["CLAUDE_CONFIG_DIR"] = str(_second_profile())
    return env


def _stop(process):
    # The child owns its session. Signal the group before reaping its leader.
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=2)


def _read_usage(exe, cwd, env):
    # Import on demand so Windows can load the same companion bundle.
    import pty
    import termios

    # Check again after auth status, and never attach to the user's terminal.
    if feeds._workspace(cwd.parent, cwd.name) != cwd:
        return "unsafe-folder", None
    args = [str(exe), "--strict-mcp-config", "--no-chrome", "--setting-sources", "user", "--tools="]
    with ExitStack() as resources:
        master, slave = pty.openpty()
        resources.callback(os.close, master)
        try:
            termios.tcsetwinsize(slave, (linux_console.HEIGHT, linux_console.WIDTH))
            # No Python fork, preexec hook, shell, script log or foreground
            # terminal window. Only the isolated child gets the slave end.
            child = subprocess.Popen(args, cwd=cwd, env=dict(env, TERM="xterm-256color"),
                                     stdin=slave, stdout=slave, stderr=slave,
                                     close_fds=True, start_new_session=True)
            resources.callback(_stop, child)
        finally:
            os.close(slave)
        # The shared state machine sends only /usage and its confirmation.
        # It stops on trust, login or consent screens without responding.
        return linux_console._poll(master, 16)


def read_claude(slot: str, work: Path, executable: Path) -> tuple[str, dict | None]:
    """Verify the selected profile around one read. Never expose the raw CLI output."""
    if sys.platform != "darwin" or slot not in ("claude1", "claude2"):
        return "Select a Claude Code profile on macOS.", None
    try:
        cwd = feeds._workspace(work, slot)
        if slot == "claude2":
            profile = _second_profile()
            if not profile.is_dir():
                return "Set up Claude Code profile 2 first.", None
            if (profile.resolve() != profile or (os.name == "posix" and
                    (profile.stat().st_uid != os.getuid() or profile.stat().st_mode & 0o022))):
                return "Check permissions on the Claude 2 profile folder.", None
    except (OSError, ValueError, RuntimeError):
        return f"Check that the {slot} work folder is private and empty.", None
    try:
        if not executable.is_absolute() or not executable.is_file() or not os.access(executable, os.X_OK):
            return "Install the Claude Code CLI.", None
        status, record = feeds._claude(slot, cwd, executable, _profile, _read_usage)
        if status != "ok":
            return status, None
        clean = hub.account_record(slot, record)
        if all(clean[w]["used"] is not None for w in ("weekly", "session")):
            return "ok", clean
    except Exception:
        # JSON and process errors can include account or terminal contents.
        pass
    return "Check /usage in this Claude Code profile.", None
