# Usage Companigachi

An animated, round desktop display that shows how much of your AI subscriptions you’ve used and when the limits reset. Two Clawds, Dot, Grok Bot and Moffy each follow their own account. Tap a pet for details, or leave the display to cycle through them.

<p align="center">
  <img src="docs/overview.png" width="31%" alt="Usage Companigachi with five Liquid Glass dials in demo mode">
  <img src="docs/detail.png" width="31%" alt="Single account view with reset countdown">
  <img src="docs/projects.png" width="31%" alt="Clawd working on a sample project in the mountains">
</p>

**Liquid Glass** is the new default on the round display. [Switch to Original](#choose-a-theme) anytime in Settings.

**Community beta candidate.** Existing service names and paths retain “Usage Pulse” for compatibility. See the [release gates](docs/RELEASE-CHECKLIST.md). The screenshots show the original pets with simulated usage. Their redistribution rights remain under review. Windows and macOS packages have passed automated build QA; production downloads remain unpublished.

## Support the project

Usage Companigachi is a free project. If you enjoy it, optional [☕ Buy me a coffee on Ko-fi](https://ko-fi.com/reaperghost187) support helps fund future development and new display versions.

## What you need

The [parts list and board diagram](docs/PARTS.md) cover the round **Waveshare ESP32-S3-Touch-LCD-2.8C**, a USB-C data cable and a computer. The display, Wi-Fi, touch and programmer are built in. No soldering is needed.

1. [Build the firmware](#compile-and-connect-the-display) and verify the five-pet demo on the board.
2. Pick one of the following ways to supply readings.
3. Use [Settings → Accounts](#choose-which-pets-to-show) on the display to choose one to five pets.

| Setup | Choose it when | What stays on |
| --- | --- | --- |
| [Windows or Mac companion](docs/COMPANION.md) | You want to plug the display into a computer and connect your accounts without setting up a server. | The signed-in computer and USB connection. The helper can stay in the system tray or menu bar. |
| [Linux hub over Wi-Fi](#use-the-server-meters) | You want the display to work independently of your computer or show [projects and Git shipments](#automatic-project-activity). | A Linux host and a powered display on a private network. Grok needs an active desktop session on the host. |

The companion can also check account connections without a board. On Windows it can observe Grok Bot’s open Usage pane. For Grok on Mac, use the Linux hub. See the [account support table](docs/COMPANION.md#what-each-account-needs) for the exact sources and limitations.

## Choose which pets to show

1. On the overview, tap **Settings** at the bottom. If a card is open, tap once to return first.
2. Tap **Accounts** at the top. The number beside it shows how many accounts are visible.
3. Tap a row to toggle Claude 1, Claude 2, GPT, X / Grok or Gemini. Leave at least one on. To swap the last pet, switch the new one on first.
4. Tap **Done** to return to Settings, then **Done** again to see the new layout.

The overview rearranges the visible pets without leaving empty spaces. With one enabled, the detail card stays open and **Settings** remains at the bottom. Tap **Settings → Accounts** to bring the other pets back. Hiding a pet removes it from the overview, tour and companion selection. The hub keeps collecting its readings and project history.

All five start visible. Firmware upgrades from the four-account version keep the existing timer and scene preferences. The display stores visibility in the same settings record and saves changes when you exit or pause in Settings for about 1.2 seconds.

### Choose a theme

Tap **Settings** on the overview, choose **Liquid Glass** or **Original**, then tap **Done**. If a pet is open, tap once to return to the overview first. With one pet visible, use **Settings** on its card.

<p align="center">
  <img src="docs/settings.png" width="31%" alt="Settings with Liquid Glass and Original above the cycle timer">
  <img src="docs/original.png" width="31%" alt="The same five accounts in the Original theme">
</p>

The display remembers your choice after sleep and restart. Switching themes leaves account visibility, timers and **Projects** or **Classic** unchanged. The first upgrade starts in Liquid Glass. If the glass artwork cannot fit in available PSRAM, the display falls back to Original.

### Other controls

- **Cycle accounts** opens each visible card in order for 5, 10, 15, 20 or 30 seconds. The default is 10 seconds. Select **Off** to browse by touch. With cycling on, a manually opened card stays up for at least 15 seconds unless you tap to return. Cycling pauses in Settings and when only one pet is visible.
- **Sleep after** offers 1, 2, 5, 10, 15, 30 or 60 minutes, or **Never**. The default is 10 minutes. A touch or explicit wake resets the timer. Automatic cycling and incoming readings leave the timer running.
- **Sleep now** turns off the backlight and pauses drawing. Readings keep updating. Tap once to wake the display.
- **Projects** shows work and shipments behind the pets. **Classic** restores the large pet without captions. Both modes keep collecting project events.

## Read the dial

The number and clockwise ring show the percentage **used**. The overview uses whichever window has the higher percentage. The weekly window wins a tie. Tap a pet to see remaining capacity, reset information and the other window when available.

| Used | Expression |
| --- | --- |
| 0–60% | Relaxed |
| 61–85% | Heavy eyelids |
| 86–100% | Wide eyes, moving sweat and a red ring |

The two Clawds follow separate accounts. Dot follows GPT. Grok Bot looks straight ahead between side glances. Moffy's upper fur stays blue while the lower colors cycle every 12 seconds. The red warning ring works independently of that color cycle.

Tap **Usage Companigachi** to see the companion. It follows the visible Claude account with higher usage when both readings are fresh. If both Claude accounts are hidden, it follows the first visible pet. Tap again to return.

**No data** means a visible account lacks a reading. **Stale** means a past reading is over 30 minutes old, a reset is due or the display has lost sync for over three minutes. A muted ring marks a last known value. A live connection to the hub can coexist with one stale account.

## Use the server meters

This is the **experimental** advanced setup. The scripts assume a private Linux host with Python 3.11+, systemd user services, SSH access, a mapped pair of Claude accounts and official clients installed under `~/.local/share/usage-pulse/bin`. Put the source at `~/usage-pulse`. The host's LAN address and the display's read key must match the provisioned Wi-Fi configuration. The hub uses plain HTTP with bearer authentication. Only use it on a trusted private network.

For a new Linux installation, `python3 hub/install_hub.py --bind YOUR_PRIVATE_LAN_IP --meters claude-codex grok gemini` installs the explicitly selected timer files without enabling them. Remove any meter options you do not want. Before enabling the Claude/Codex timer, enroll the two distinct Claude Code profiles interactively using `python3 hub/server_login.py --enroll-claude`. Existing account pins are never overwritten. The legacy PC handoff still requires all four readings, so do not use it for partial enrollment.

The optional PC relay scripts use the OpenSSH alias `usage-pulse-hub`. Configure that alias in your private SSH config and verify the host key interactively before running them. Adapt the profile mapping and Windows task names to your installation. The legacy relay’s optional serial fallback needs pySerial and the private environment variables `USAGE_USB_PORT` and `USAGE_USB_SERIAL`. Leaving them unset disables fallback. The desktop companion uses its own device selector.

| Pet | Source | Normal check interval |
| --- | --- | --- |
| Claude 1 and Claude 2 | Two signed-in Claude Code profiles, each checked against its saved login fingerprint | About 10 minutes per account |
| GPT | Codex app-server account rate limits | 2 minutes |
| X / Grok | Signed-in Grok Bot desktop Usage pane | 10 minutes when the desktop is idle |
| Gemini | Antigravity CLI, **Gemini Models** group | 5 minutes |

The display can run with the Windows PC off once the server readers are active. The server needs a running user service manager. Grok also needs its signed-in X11 desktop session.

### Claude, GPT and Grok

1. Keep the Windows quota task running for the initial handoff. Run **Connect Usage Pulse Server** or `hub/Connect-UsagePulseServer.ps1` on the PC. The shortcut opens an interactive SSH session.
2. Sign in to the two separate Claude profiles in display order. Review the empty workspace for each, run `/usage`, press Esc and enter `/exit`. The wizard uses the saved account fingerprints to catch switched or duplicate accounts.
3. Sign in to the ChatGPT subscription used for Codex. The wizard can offer a temporary loopback browser tunnel if device login is unavailable.
4. Wait for the second SSH check to verify all three server readings, Grok, the hub and the relevant timers. Only after verification does the shortcut disable **Usage Pulse - quota refresh**. If verification fails, keep the PC running and retry.

The command `python3 -B ~/usage-pulse/hub/server_meters.py --ready` on the server prints `ready` or `pending` for this four-account handoff. Gemini has its own checks below. The server stores separate CLI profiles under `~/.config/usage-pulse/profiles` and uses empty workspaces under `~/.local/state/usage-pulse`. Run the interactive setup again if a login expires.

The Grok reader uses Python GI, AT-SPI and libXss. It waits for over two minutes of desktop inactivity, opens the account menu and Usage pane, then closes the dialog it opened. Existing dialogs or recent input can postpone a check. The rounded number of days in that pane does not give an exact reset time.

### Gemini through Antigravity

1. Install the official Antigravity CLI as `~/.local/share/usage-pulse/bin/agy` on the server. Keep `~/.local/state/usage-pulse/quota-gemini` empty.
2. On the PC, run **Connect Moffy** or `hub/Connect-Moffy.ps1`. Use the Google account linked to Antigravity. Enter any authorization code only in the sign-in terminal. The shortcut verifies the server login.
3. With the hub code installed in `~/usage-pulse/hub`, run the following in the server account. The first command validates both readings without publishing. The timer starts its first check after about 30 seconds.

```sh
cd ~/usage-pulse/hub
python3 -B antigravity_meter.py --check
mkdir -p ~/.config/systemd/user
cp usage-pulse-gemini.service usage-pulse-gemini.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now usage-pulse-gemini.timer
```

Check the timer with `systemctl --user is-active usage-pulse-gemini.timer` and the latest publication with `journalctl --user -u usage-pulse-gemini.service -n 8 --no-pager`. A verified login alone does not establish a successful publication.

The reader uses `agy login --status` followed by `agy usage --json`. It requires a successful zero-turn result containing both `gemini-5h` and `gemini-weekly`, converts the remaining fractions to percent used and verifies the published snapshot. It skips other model groups. Older four-account hubs still work with the display. Hide Gemini until its meter is available to avoid an empty card.

### Windows fallback

The installed **Usage Pulse - quota refresh** task stays available in Task Scheduler after handoff. Recovery is manual. The task runs every two minutes while signed in and uses the collector under `%LOCALAPPDATA%\UsagePulse\collector`. The PC sends percentages, resets, source labels and timestamps over SSH. The hub uses its own local write key.

Use **Connect Claude for Usage Pulse** for the initial interactive setup on Windows. The scheduled reader checks the two profiles about every ten minutes in private terminal sessions. It can read already-open Usage panes without activating them. Unexpected screens, missing logins, duplicate accounts and permissions prompts can block an update. Check `%LOCALAPPDATA%\UsagePulse\last-sync.json`. The optional **Refresh Usage Pulse** shortcut brings desktop apps forward for manual checks.

Display order follows the desktop apps. The supplied `DISPLAY_SLOT` mapping in `hub/claude_poll.py` pairs Claude 1 with the second CLI profile and Claude 2 with the default CLI. Check this mapping for your installation. Each status line caches its own profile's quota numbers and response counter.

## Automatic project activity

Each pet tracks its own current work and **Last shipped**. When both are available, the card alternates every five seconds, or every 2.5 seconds on the shortest tour. After 15 minutes of inactivity or three minutes without a hub sync, current work becomes **Last active**. A recent shipment gets a brief sparkle. If only some visible pets have activity, the others show **No project yet**. If none have activity, the display uses the large pet layout.

The Windows task **Usage Pulse - project activity** runs once a minute with windowless Python while signed in. Allow about 90 seconds for PC work to appear on the display. The task runs independently of the quota task. New work on the PC requires its local observer. The server's Grok Bot observer can keep running when the PC is off.

| Pet | Evidence for a project |
| --- | --- |
| Claude 1 and Claude 2 | Separate response counters, registered CLI workspaces and readable desktop session metadata |
| GPT | Codex workspace metadata and source changes in named projects under recent dated Work Mode folders |
| X / Grok | A single local Grok Build workspace or a development tool running under Grok Bot in a named project on the server |
| Gemini | Antigravity desktop or CLI metadata for a top-level conversation with one local workspace, dated by its last user input |

The observer infers work from available metadata. Private or ambiguous folder names, encrypted session data, short jobs and chats without a workspace may leave a pet idle. The PC publishes only the slot, public label, event kind and time. Paths, prompts, Git messages and credentials stay out of those events. Local state lives under `%LOCALAPPDATA%\UsagePulse\project-events`. The optional `names.json` maps `project_watch.key(path)` to a short alias or an empty string to suppress that folder.

### What counts as shipped

The observer reads local Git reflogs for new commits and successful push updates in observed repositories. It skips preexisting history at setup and deduplicates a push of a recently counted commit. It assigns a shipment only when one pet has qualifying activity in that repository within the 15-minute attribution window. This can include manual commits. Overlapping activity, disabled reflogs or pushes that leave no usable record may prevent attribution. The reader installs no Git hooks.

For verified deployments, device flashes or releases, call the helper from the successful step of the relevant script. Choose a public label up to 24 ASCII characters and a slot from `gpt`, `claude1`, `claude2`, `x` and `gemini`.

```powershell
$publish = Join-Path $env:LOCALAPPDATA 'UsagePulse\Publish-UsagePulseProject.ps1'
& $publish 'Usage Companigachi' -Slot gemini -Kind coding
# Run only after a successful deployment
& $publish 'Usage Companigachi ESP32' -Slot gemini -Kind shipped
# Clear this account's activity until new events arrive
& $publish -Slot gemini -Clear
```

Events can be `working`, `coding`, `research` or `shipped`. The server equivalent is `python3 ~/usage-pulse/hub/activity.py gemini shipped "Usage Companigachi ESP32"`. Optional Unix timestamps preserve the age of queued events. Older shared records stay private on the server.

Check `project-events\status.json` for the last PC poll and queue count. To pause publishing, disable **Usage Pulse - project activity** in Task Scheduler and run `systemctl --user stop usage-pulse-projects.timer` on the server. Re-enable the task and use `systemctl --user start usage-pulse-projects.timer` to resume. These controls leave quota checks running. The installer `hub/Install-ProjectWatch.ps1` expects the configured collector and account mapping. The server checks Grok Bot every ten seconds through `usage-pulse-projects.timer`.

## Rebuild the previews and run tests

Use Python 3.11 or newer, a C++17 compiler, Node.js 18 or newer, FFmpeg with libx264 and ffprobe. On Windows, open a Visual Studio x64 Developer Command Prompt. On Linux or macOS, set `CXX` if needed and use `build/preview` in place of `build/preview.exe`. Run from the project root.

```sh
python tools/preview.py --layouts build/Layouts.mp4 --five build/Gemini.mp4
python tools/preview.py --movie previews
python tools/encode.py previews/Grok-Gaze.mp4 --fps 10 --frames 210 -- build/preview.exe --grok
python tools/encode.py previews/Projects.mp4 --fps 10 --frames 280 -- build/preview.exe --projects
```

The first command runs the native tests, refreshes the stills in `docs` and renders two 10 fps clips. **Layouts.mp4** shows the Accounts switches and the five layouts in 26 seconds. **Gemini.mp4** shows Moffy, project captions and mood changes in 20 seconds. The native tests cover all 31 nonempty account selections, touch targets, saved preferences, the tour, sleep, wake, timer rollover and quota thresholds. Run `python -B -m unittest discover` from `hub` to check the collectors.

The second command creates `Usage-Companigachi.mp4` and `Usage-Companigachi.html` in `previews`. The silent, 50-second tour runs at 30 fps. The encoder verifies all 1,500 frames. Open the HTML in a browser with H.264 support to jump among the five accounts and their moods. The Settings view in the player is a still. Use the layouts clip to see the account switches in action. Neither preview connects to the hub. The playback rates describe the recordings and can differ from the physical display.

The firmware includes the generated glass artwork in `firmware/UsageTracker/glass_art.h`. To change it, compile `tools/bake_glass.cpp` as a standalone C++17 program and run it with that header path as its only argument. It generates the backgrounds for all five layouts without access to the hub or real accounts.

Add `--bake` to regenerate both the texture atlas and Moffy's coat. To regenerate only the coat, use `node tools/moffy/bake.cjs`. The generated headers are included.

## Compile and connect the display

The target uses Arduino ESP32 core 3.3.11, ArduinoJson 7, 16 MB flash and OPI PSRAM. This command builds the sketch without uploading it.

```sh
arduino-cli compile --fqbn esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,PartitionScheme=app3M_fat9M_16MB,CDCOnBoot=default firmware/UsageTracker
```

Use the **USB TO UART** connector. Back up your current firmware and verify the board and port first. Flashing overwrites the installed program. In Arduino IDE select **ESP32S3 Dev Module**, 16 MB flash, OPI PSRAM, the 3 MB app / 9 MB FAT partition scheme, USB CDC on boot disabled, and the correct serial port. Open `firmware/UsageTracker/UsageTracker.ino`, compile, then upload. Keep full flash erase disabled if preserving an existing configuration. A Wi-Fi-configured board continues using its original hub.

The display timing in this build is experimental. The LCD uses a 16 MHz pixel clock and tries 20-line bounce buffers with a 10-line fallback. Check for intermittent horizontal streaks on the physical panel under Wi-Fi load.

For the USB companion, leave Wi-Fi unconfigured and continue with the [desktop steps](docs/COMPANION.md#get-started). The remaining provisioning instructions apply to the Linux hub.

The experimental hub serves schema 1 at `/v1/usage` on a trusted private LAN. The installer `hub/install_hub.py` takes `--bind` with a private IPv4 address and defaults to port 8766. It creates `usage-pulse.service` and keeps the hub keys under `~/.config/usage-pulse/hub.env`. Keep the HTTP endpoint off the public internet. TLS is not implemented; HTTPS provisioning is rejected. Use USB for normal desktop operation.

An unconfigured display shows demo data until a USB snapshot arrives. Provision over a local serial connection at 115200 baud with one newline-terminated JSON object containing `ssid`, `password`, `hub` (the base URL) and `read_token`. Keep credentials out of logs and use only the hub's read key on the device. After a restart, send `STATUS` to check Wi-Fi, touch, the feed, visible account count, Gemini readings and scene mode. The private device backups, Wi-Fi settings, live snapshots, login credentials and compiled binaries are excluded from the source package.

## Before sharing

Review [third-party notices](notices/THIRD-PARTY.md) and the [release checklist](docs/RELEASE-CHECKLIST.md). This private development candidate is not a production binary release. Check fresh installations, additional hardware and clients, dependency licenses and artwork permissions before distributing builds. Build artifacts, device backups, Wi-Fi secrets and account data stay out of Git.
