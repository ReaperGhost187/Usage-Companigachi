"""Explicit desktop actions for sign-in and per-user startup.

The background reader never invokes launch_setup. The provider CLI owns the
entire sign-in session and the companion never captures terminal output.
"""
import os
from pathlib import Path
import plistlib
import shlex
import subprocess
import sys
import tempfile

import companion_feeds as feeds
from companion_feeds import find_cli


_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "Usage Pulse Companion"
_LABEL = "app.usagepulse.companion"
_CONFLICT = "A different login entry already uses the companion startup name."


def _login_env(slot, client, exe):
    base = None
    if client == "claude":
        if sys.platform == "darwin":
            from companion_mac import _profile
            base = _profile(slot)
        else:
            from claude_poll import profile
            base = profile(slot)
    env = feeds._environment(client, exe, base)
    # Unlike a scheduled check, this is an explicit request for browser login.
    env.pop("BROWSER", None)
    env.pop("NO_COLOR", None)
    if slot == "claude2":
        config = Path(env["CLAUDE_CONFIG_DIR"])
        if not config.is_absolute() or config.resolve() != config:
            raise OSError("Invalid profile folder.")
        config.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix" and (config.stat().st_uid != os.getuid()
                                   or config.stat().st_mode & 0o022):
            raise OSError("Check profile permissions.")
    return env


def _open_terminal(command, cwd, env):
    # Terminal opens executable .command files. Only fixed commands, paths
    # and the allowlisted CLI environment go into this single-use launcher.
    # Clear any API keys added by the user's interactive shell startup files.
    launcher = ["exec", "/usr/bin/env", "-i", "TERM=xterm-256color"]
    launcher += [f"{key}={value}" for key, value in env.items()]
    source = ("#!/bin/sh\nset -eu\n/bin/rm -f \"$0\"\n"
              + shlex.join(["cd", str(cwd)]) + "\n"
              + shlex.join(launcher + command) + "\n")
    fd, filename = tempfile.mkstemp(prefix="Usage-Pulse-", suffix=".command", dir=cwd.parent)
    path = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as script:
            script.write(source)
        path.chmod(0o700)
        subprocess.run(["/usr/bin/open", "-a", "Terminal", str(path)],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=6, check=True)
    except Exception:
        path.unlink(missing_ok=True)
        raise


def launch_setup_result(slot: str, work: Path) -> tuple[bool, str]:
    """Open one provider's official terminal only from the setup button."""
    if slot == "x":
        if sys.platform == "win32":
            return False, feeds._HELP["x"]
        return False, "Use the optional Linux hub for Grok Bot."
    if slot not in feeds._CLIENT:
        return False, "Choose a supported account."
    if sys.platform not in ("win32", "darwin"):
        return False, "Use the desktop companion on Windows or macOS."
    client = feeds._CLIENT[slot]
    try:
        exe = find_cli(client)
        if exe is None:
            return False, feeds._INSTALL[client]
        cwd = feeds._workspace(work, slot)
        env = _login_env(slot, client, exe)
        command = [str(exe)] if client == "claude" else [str(exe), "login"]
        if sys.platform == "win32":
            subprocess.Popen(command, cwd=cwd, env=env,
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10))
        else:
            _open_terminal(command, cwd, env)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return False, "Could not open setup. Check the CLI and work folder."
    if client == "claude":
        return True, f"Review Claude {slot[-1]} in the terminal. Try /usage, then /exit."
    if client == "codex":
        return True, "Finish signing in with ChatGPT in the Codex window."
    return True, "Finish signing in with Google in the Antigravity window."


def launch_setup(slot: str, work: Path) -> str:
    return launch_setup_result(slot, work)[1]


def _startup_args():
    executable = Path(sys.executable).absolute()
    if getattr(sys, "frozen", False):
        args = [str(executable)]
    else:
        if sys.platform == "win32":
            executable = executable.with_name("pythonw.exe")
        script = Path(__file__).resolve().with_name("companion.py")
        args = [str(executable), "-B", str(script)]
    return [*args, "--background"]


def _windows_startup(args, change):
    import winreg

    value = subprocess.list2cmdline(args)
    if change is True and len(value) >= 260:
        raise OSError("Move the app to a shorter path before enabling startup.")
    access = winreg.KEY_QUERY_VALUE
    if change is not None:
        access |= winreg.KEY_SET_VALUE
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, access)
    except FileNotFoundError:
        if change is not True:
            return False
        key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, access)
    with key:
        try:
            existing = winreg.QueryValueEx(key, _RUN_VALUE)
        except FileNotFoundError:
            existing = None
        if existing is not None and existing != (value, winreg.REG_SZ):
            if change is None:
                return False
            raise OSError(_CONFLICT)
        if change is True and existing is None:
            winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, value)
        elif change is False and existing is not None:
            winreg.DeleteValue(key, _RUN_VALUE)
        return existing is not None if change is None else change


def _mac_startup(args, change):
    target = Path.home() / "Library/LaunchAgents" / (_LABEL + ".plist")
    data = plistlib.dumps({"Label": _LABEL, "ProgramArguments": args,
                           "RunAtLoad": True, "LimitLoadToSessionType": "Aqua"})
    if target.resolve() != target:
        raise OSError(_CONFLICT)
    try:
        existing = target.read_bytes()
    except FileNotFoundError:
        existing = None
    if existing is not None and existing != data:
        if change is None:
            return False
        raise OSError(_CONFLICT)
    if change is True and existing is None:
        target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
        except OSError:
            target.unlink(missing_ok=True)
            raise
    elif change is False and existing is not None:
        target.unlink()
    return existing is not None if change is None else change


def _startup(change):
    args = _startup_args()
    if change is True:
        if not Path(args[0]).is_file() or (len(args) > 2 and not Path(args[2]).is_file()):
            raise OSError("The desktop companion or interpreter is missing.")
        if sys.platform == "darwin" and "AppTranslocation" in Path(args[0]).parts:
            raise OSError("Move the app to Applications and reopen it first.")
    if sys.platform == "win32":
        return _windows_startup(args, change)
    if sys.platform == "darwin":
        return _mac_startup(args, change)
    raise OSError("Startup is available on Windows and macOS.")


def startup_enabled() -> bool:
    """Report only this installation's login entry, without creating it."""
    try:
        return _startup(None)
    except (OSError, ValueError, RuntimeError):
        return False


def set_startup(enabled: bool) -> None:
    """Register or remove this installation for the next user sign-in."""
    if type(enabled) is not bool:
        raise OSError("Choose whether to start at sign-in.")
    try:
        _startup(enabled)
    except (ValueError, RuntimeError) as error:
        raise OSError("Could not change sign-in settings.") from error
