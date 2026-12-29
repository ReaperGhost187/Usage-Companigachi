# Usage Companigachi Companion

Formerly Usage Pulse. Existing installation paths, app filenames and startup identifiers retain the old name for compatibility. The companion checks selected accounts and sends their usage to the round display through its USB cable. Start with **Accounts only** to check your accounts before connecting a board. It runs locally without an SSH server, open network port, router changes or a Wi-Fi password.

![Windows setup panel in the unpaired state](desktop.png)

## Get started

1. Use a private test build or [build from source](#build-from-source). On Windows extract the **entire folder**, keep it together and open **Usage Pulse.exe**. On macOS use the build for your processor, move **Usage Pulse.app** to Applications and launch it there. These development builds have no publisher signature or Apple notarization. If your system declines to run one, use the source path below.
2. Select only the accounts you want to check. The helper begins checking them with the clients installed on that computer. Each row shows a reading or an instruction. A first check can take a minute.
3. If you need to connect a client, click **Set up** beside that account and review the prompt. Complete sign-in in the provider’s own terminal or browser. Return here and click **Check now**. The companion has no password field. It never asks for session cookies or API keys.
4. Plug in an [unconfigured Usage Companigachi display](PARTS.md) via **USB TO UART**. Click **Rescan** and choose the port matching the board. Selecting the port enables sending. **Test USB** checks the reply. The helper cannot replace settings on an existing Wi-Fi hub display.
5. On the board, use **Settings → Accounts** to hide pets you do not use. The companion controls what gets read, while the board controls what appears. The two choices are independent.
6. Click **Run in background**. Open the icon in the Windows notification area or Mac menu bar to pause, check or quit. If the tray is unavailable the window minimizes. To start quietly at future logins, first put the app in a permanent location, then enable **Start in background at sign-in**.

## What each account needs

| Account | Sign-in and data source | Normal check |
| --- | --- | --- |
| Claude 1 | Use Claude Code’s default subscription profile. In the setup terminal, inspect the empty workspace, sign in if necessary, check `/usage` and type `/exit`. | 10 minutes |
| Claude 2 | Connect Claude 1 first. Repeat with a different login in the second profile. A second copy of the first account is rejected. | 10 minutes |
| GPT | Use the Codex CLI with a ChatGPT subscription. Select **Sign in with ChatGPT** in the official login flow. This tracks Codex limits. | 2 minutes |
| Gemini | Sign in to the Antigravity CLI (`agy`) with Google. The helper reads the Gemini Models five-hour and weekly limits. | 5 minutes |
| X / Grok | On Windows, open Grok Bot’s **Settings → Usage** and leave it open. The helper observes the visible weekly value. Its timestamp means “seen on screen.” A cached pane can lag the actual service. On macOS use the [Linux hub](../README.md#use-the-server-meters) for Grok. | 5 minutes on Windows |

Install the relevant official clients first. The app searches absolute PATH entries and common user install directories. Windows needs native executables named `claude.exe`, `codex.exe` and `agy.exe` for the corresponding rows. A command that exists only as a shell alias or batch shim may require the native client. macOS also checks Homebrew directories. The clients can change their commands and quota formats. If a check fails, the app shows a hint and retries after about two minutes.

The helper checks each selected client in turn. The USB connection sends a small snapshot about every 30 seconds and as results change. Only usage percentages, reset times, source labels, measurement timestamps and the required display schema travel to the board. The USB mode currently omits project names and Git history. Use the Linux hub for the project backdrop.

## Privacy and controls

- **Start in background** is off by default. **Pause** prevents new automatic checks and USB updates. A check already running can finish. **Quit** waits for the current client to exit. If syncing stops, the screen may retain the last reading until it goes stale.
- Choose **Accounts only** to stop sending new readings to USB. The companion remembers a selected device by its unique hardware serial number. It validates the port, firmware, and USB mode before sending data. It has no command to erase or provision a display.
- The helper stores the selected account slots, pause state and USB serial in `choices.json`. Usage readings stay in memory. The official clients handle their own credentials and local state. For two Claude profiles, the helper compares their login identities in memory.
- The Windows preferences folder is `%LOCALAPPDATA%\UsagePulse\Companion`. The Mac preferences folder is `~/Library/Application Support/Usage Pulse/Companion`. The empty per-account work folders are inside `rooms`. Keep those folders empty.
- The second Claude profile uses `%LOCALAPPDATA%\ClaudeCode-Account2` or `~/Library/Application Support/Usage Pulse/ClaudeCode-Account2`. It can already be in use. Check which account is signed in before changing it. The USB helper follows CLI order. The optional Windows-to-Linux relay has a separate mapping.
- Before moving or uninstalling the app, uncheck startup and quit. Startup is a per-user Windows Run entry or a macOS LaunchAgent. Remove the app folder and, if desired, just the companion preferences. Sign out in the provider’s client if you intend to revoke a login.

## Build from source

Use the repository root and a dedicated **64-bit CPython 3.13** environment. Windows x64, Intel Mac and Apple silicon builds use the same source. Use macOS 13 or newer for the pinned Qt packages. No administrator access is required for the Python environment.

### Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-companion.txt
.\.venv\Scripts\python.exe -B hub\companion.py
```

### macOS Terminal

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --only-binary=:all: -r requirements-companion.txt
python -B hub/companion.py
```

### Offline tests and packaging

From the active environment, run these commands. On Windows you can substitute `.\.venv\Scripts\python.exe` for `python` throughout.

```sh
python -B -m unittest discover -s hub -p "test_companion*.py"
python -B hub/companion.py --smoke-test
python -B tools/build_companion.py --smoke-test
```

The last command builds a desktop bundle for the host processor, launches it offscreen with accounts and USB disabled, and verifies the archive in `dist/`. Add `--installer` to build an unsigned QA setup EXE (requires Inno Setup 6 on Windows) or a drag-to-Applications DMG (macOS). Windows Setup installs for the current user, adds a Start menu shortcut and provides an uninstall entry. Uninstall removes only its own matching startup entry and leaves preferences and provider logins intact. On Mac, disable startup in the app, quit, then move the app to Trash. Do not override platform security warnings.

The manual **Build desktop companion** workflow tests the three targets on the private repository's main or release-hardening branch. It creates an unpublished draft in **Releases**, attaches successful ZIPs, native installers and dependency inventories, and verifies SHA-256 digests. It checks for embedded non-CI home paths, tests installation and removal on a disposable Windows runner and checks the Mac disk image. Intel CI uses Rosetta; separate native Intel and Apple silicon checks are still required. It never publishes the draft. Hardware, real sign-in prompts, background startup and sleep/reconnect still need a manual pass on each target. See [third-party notices](../notices/THIRD-PARTY.md).
