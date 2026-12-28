"""Read a signed-in Claude Code meter on Linux through an isolated terminal.

The caller verifies the CLI account before and after each read. Only /usage
and its submission can be sent. All terminal output stays in memory.
"""
import os
from pathlib import Path
import re
import select
import signal
import sys
import time

from claude_console import BLOCK, HEIGHT, PROMPT, TYPED, WIDTH, parse_usage, screen


class _Dialog:
    """An input is allowed only after its expected screen settles."""
    def __init__(self):
        self.phase = 'prompt'
        self.since = None
        self.labels = {}
        self.values = None

    def step(self, text, now):
        # The read-only meter can show a cancel hint while it loads. Only
        # ignore that hint once submission has completed and no input remains.
        check = re.sub(r'\besc to cancel\b', '', text, flags=re.I) if self.phase == 'meter' else text
        if BLOCK.search(check):
            return 'needs-review', None
        if self.phase == 'prompt':
            if 'claude code' not in text.lower() or not PROMPT.search(text):
                self.since = None
            elif self.since is None:
                self.since = now
            elif now - self.since >= .9:
                self.phase, self.since = 'draft', now
                return b'/usage'
        elif self.phase == 'draft':
            if now - self.since > 2.5:
                return 'command-unavailable', None
            if now - self.since >= .5 and TYPED.search(text) and not parse_usage(text):
                self.phase, self.since = 'meter', None
                return b'\r'
        else:
            data = parse_usage(text)
            if not data:
                self.since = None
                return
            for key, window in data.items():
                if window['reset']:
                    self.labels[key] = window['reset']
                elif key in self.labels:
                    window['reset'] = self.labels[key]
            # A cached meter can appear briefly while the new one loads.
            if self.since is None or self.values != data:
                self.values, self.since = data, now
            elif now - self.since >= 1.6:
                return 'ok', data


def _poll(fd, timeout):
    dialog = _Dialog()
    end = time.monotonic() + timeout
    raw = bytearray()
    text = ''
    while time.monotonic() < end:
        if select.select([fd], [], [], .1)[0]:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            raw.extend(chunk)
            if len(raw) > 512000:
                return 'overflow', None
            text = screen(bytes(raw))
        if time.monotonic() >= end:
            break
        action = dialog.step(text, time.monotonic())
        if isinstance(action, bytes):
            if os.write(fd, action) != len(action):
                return 'command-unavailable', None
        elif action is not None:
            return action
    return ('no-quota' if dialog.phase == 'meter' else 'not-ready'), None


def _environment(env):
    # Do not forward API keys, server credentials or desktop/browser handles.
    keep = ('HOME', 'USER', 'LOGNAME', 'PATH', 'TZ', 'CLAUDE_CONFIG_DIR',
            'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME')
    return {**{key: env[key] for key in keep if key in env},
            'TERM': 'xterm-256color', 'LC_ALL': 'C.UTF-8', 'LANG': 'C.UTF-8',
            'BROWSER': '/bin/false', 'USAGE_PULSE_METER': '1',
            'DISABLE_AUTOUPDATER': '1'}


def _stop(pid, fd):
    os.close(fd)
    for _ in range(10):
        if os.waitpid(pid, os.WNOHANG)[0]:
            return
        time.sleep(.05)
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    os.waitpid(pid, 0)


def read_usage(exe, cwd, env, timeout=16):
    if sys.platform != 'linux':
        return 'unsupported', None
    import termios
    exe, cwd = Path(exe), Path(cwd)
    if not exe.is_absolute() or not exe.is_file() or not os.access(exe, os.X_OK):
        return 'missing-cli', None
    if not cwd.is_absolute() or not cwd.is_dir() or cwd.resolve() != cwd:
        return 'awaiting-setup', None
    info = cwd.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o022:
        return 'unsafe-folder', None
    if any(cwd.iterdir()):
        return 'folder-not-empty', None
    args = [str(exe), '--strict-mcp-config', '--no-chrome',
            '--setting-sources', 'user', '--tools=']
    child_env = _environment(env)
    # forkpty gives this one-shot worker its own controlling terminal and
    # process group, including when invoked as a systemd user service.
    pid, fd = os.forkpty()
    if pid == 0:
        try:
            termios.tcsetwinsize(0, (HEIGHT, WIDTH))
            os.chdir(cwd)
            os.execve(exe, args, child_env)
        finally:
            os._exit(127)
    try:
        return _poll(fd, timeout)
    except OSError:
        return 'terminal-unavailable', None
    finally:
        _stop(pid, fd)
