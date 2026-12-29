"""Manual terminal setup on usage-pulse-hub. Never run this from a timer."""
import argparse
from contextlib import contextmanager
import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time
import tempfile

import server_meters as meters


METER_SCRIPT = Path(__file__).resolve().with_name("server_meters.py")
USE_TUNNEL = 42
TITLES = {"claude1": "Claude 1 (regular desktop account)",
          "claude2": "Claude 2 (Claude Second account)", "gpt": "GPT / Codex"}


class SetupError(Exception):
    """Only constant, user-facing messages are printed."""


def directory(path, *, private=False, empty=False):
    if path.resolve() != path:
        raise SetupError("Unexpected folder link. Check the server installation.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & (0o077 if private else 0o022):
        raise SetupError("Check ownership and permissions on the server profile folders.")
    if empty and any(path.iterdir()):
        raise SetupError("The quota workspace contains files. Check it before continuing.")


@contextmanager
def setup_lock():
    import fcntl
    directory(meters.STATE)
    fd = os.open(meters.STATE / "meters.lock",
                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        end = time.monotonic() + 90
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise SetupError("Another check is still running. Please retry shortly.")
                time.sleep(1)
        yield


def interactive(slot, *args):
    exe, cwd, env = meters.client(slot)
    # The client owns stdin/stdout directly, including any browser code.
    # Do not use a pipe, redirect to logs, or inherit hub/API credentials.
    env = dict(env, TERM=os.environ.get("TERM") or "xterm-256color")
    env.pop("BROWSER", None)
    env.pop("CI", None)
    return subprocess.run([str(exe), *args], cwd=cwd, env=env).returncode


def enroll_claude():
    """Explicit first-run enrollment; never print or store raw account identities."""
    pins = meters.CONFIG / "account-pins.json"
    directory(meters.CONFIG, private=True)
    if pins.exists() or pins.is_symlink():
        raise SetupError("Account pins already exist; enrollment will not replace them.")
    identities = {}
    with setup_lock():
        for slot in ("claude1", "claude2"):
            exe, cwd, env = meters.client(slot)
            directory(meters.CONFIG / "profiles" / slot, private=True)
            directory(cwd, private=True, empty=True)
            print(f"Sign in to {TITLES[slot]} in the official client.", flush=True)
            interactive(slot, "auth", "login", "--claudeai")
            result = subprocess.run([str(exe), "auth", "status", "--json"],
                                    cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=8)
            try:
                data = json.loads(result.stdout)
                email = data.get("email")
                if result.returncode or data.get("loggedIn") is not True or data.get("authMethod") != "claude.ai" or not isinstance(email, str) or not email.strip():
                    raise ValueError("not a subscription login")
                identities[slot] = {"email": hashlib.sha256(email.strip().casefold().encode("utf-8")).hexdigest()}
            except (ValueError, TypeError, AttributeError):
                raise SetupError("Claude subscription sign-in was not confirmed.")
        if identities["claude1"] == identities["claude2"]:
            raise SetupError("The two profiles use the same account. No pins were saved.")
        fd, name = tempfile.mkstemp(dir=meters.CONFIG, prefix=".enroll-")
        try:
            with os.fdopen(fd, "w", encoding="ascii") as stream:
                json.dump(identities, stream)
            # Link atomically without replacing an existing registration.
            os.link(name, pins)
        finally:
            Path(name).unlink(missing_ok=True)
    print("Two distinct subscription profiles enrolled. Run normal setup next.")
    return 0


def login(slot, browser):
    print(f"\n{TITLES[slot]}", flush=True)
    _, cwd, _ = meters.client(slot)
    directory(meters.CONFIG / "profiles" / slot, private=True)
    directory(cwd, private=True, empty=True)
    status = meters.login_status(slot)
    if status == "ok" and meters.latest(slot):
        print("Recent server reading confirmed. Skipping this account.")
        return 0
    if status not in {"ok", "signed-out", "wrong-account"}:
        raise SetupError(f"Server profile unavailable ({status}). Check the installation.")

    if slot == "gpt":
        if status != "ok":
            if browser:
                print("Open the printed login link in your PC browser.")
                interactive(slot, "login")
            else:
                print("Enter the one-time code only on the official ChatGPT sign-in page.")
                interactive(slot, "login", "--device-auth")
            if meters.login_status(slot) != "ok":
                if not browser:
                    print("Device sign-in did not complete. Browser login can use a temporary")
                    print("SSH tunnel on the PC's loopback port 1455.")
                    if input("Type browser to try that now, or press Enter to stop. ").strip().lower() == "browser":
                        return USE_TUNNEL
                raise SetupError("Codex still needs a ChatGPT sign-in.")
        return 0

    if status != "ok":
        if status == "wrong-account":
            print("This profile is signed into a different account.")
        print("Choose the matching account in the official Claude sign-in page.")
        print("If the browser shows a code, paste it into Claude Code here.")
        interactive(slot, "auth", "login", "--claudeai")
        status = meters.login_status(slot)
        if status == "wrong-account":
            raise SetupError("That login belongs to another account. Retry with the matching Claude login.")
        if status != "ok":
            raise SetupError("Claude sign-in is incomplete.")
    print(f"Review the empty folder {cwd} in Claude Code.")
    print("At the prompt, use /usage, press Esc, then type /exit to continue.")
    input("Press Enter to open Claude Code. ")
    if interactive(slot, "--strict-mcp-config", "--no-chrome", "--setting-sources", "user", "--tools="):
        raise SetupError("Claude Code closed early. Please retry and use /exit.")
    if meters.login_status(slot) != "ok":
        raise SetupError("The Claude login changed. Check the selected account.")
    return 0


def run(browser=False):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SetupError("Start the server setup shortcut in an interactive terminal.")
    print("Usage Pulse  |  usage-pulse-hub")
    print("Keep codes in the official sign-in flows. Never paste them into chat.")
    print("Waiting for any running quota check to finish...", flush=True)
    with setup_lock():
        # The tunnel retry follows two completed Claude setup steps. The
        # subsequent --force still requires fresh readings from both of them.
        for slot in (("gpt",) if browser else meters.SLOTS):
            result = login(slot, browser)
            if result:
                return result
    print("\nChecking fresh server readings. This may take a minute.", flush=True)
    for flag in ("--force", "--ready"):
        if subprocess.run([sys.executable, "-B", str(METER_SCRIPT), flag],
                          stdin=subprocess.DEVNULL).returncode:
            raise SetupError("Server verification is incomplete. Run the shortcut again to retry.")
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--enroll-claude", action="store_true", help="First-run enrollment of two Claude profiles")
    group.add_argument("--browser", action="store_true",
                        help="Use the PC shortcut's SSH tunnel for Codex browser sign-in.")
    try:
        args = parser.parse_args()
        if args.enroll_claude:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise SetupError("Start enrollment in an interactive terminal.")
            sys.exit(enroll_claude())
        sys.exit(run(args.browser))
    except SetupError as error:
        print(error)
    except (KeyboardInterrupt, EOFError):
        print("\nSetup cancelled.")
    except Exception:
        print("Could not finish setup. Check the server installation and try again.")
    sys.exit(1)
