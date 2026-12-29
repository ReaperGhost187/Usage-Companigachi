# Desktop production binary release gate

The owner restored private visibility and the original pet previews. Do not publish the repository or installer drafts until the owner authorizes release and the remaining distribution gates are reviewed. The existing packages are portable development ZIPs, not signed installers.

## Verified baseline

- GitHub private main: `4b382572aaf98c42d4977486e8cc37320f62c457`; one draft, no published release or tags at the time of review.
- The three existing draft ZIPs target `2c0f184e1ea4315864caf453e5d997e953bc6ec3`. Windows x64 and Apple silicon CI passed; the separately rebuilt Intel Mac job passed. Downloaded archive digests match GitHub, archive CRCs pass, and the Mac executable architectures and modes are correct.
- Historical source scan: 111 unique blobs across three commits, no matches for the checked local identifiers, private network addresses or common credential patterns. Documentation screenshots show demo data. GitHub commit attribution uses a GitHub noreply address. Pattern scans are limited evidence, not proof of absence of every possible secret.
- Desktop changes after the draft: invalidate old readings at pause/resume and explicit recheck; read both selected Claude profiles together and reject changed/duplicate identities; cancel superseded USB sends before writing the payload; show stale/reset state; distinguish unsuccessful setup from successful sign-in launch. A transfer already on the serial wire cannot be recalled.
- Windows: 44 desktop tests passed; full suite 147 tests, one Linux-only skip. Patched archive built and passed its own fresh extraction smoke test. EXE is unsigned.
- Intel Mac: downloaded original draft ZIP passed native launch and digest verification; patched source passed 44 desktop tests, built natively, and launched from a fresh extraction. Gatekeeper rejected both builds (not notarized).
- The locally rebuilt Intel package also contains personal build-path references in the Python runtime's embedded `_sysconfigdata__darwin_darwin` constants. Do not distribute this local artifact. Build in neutral CI and inspect embedded Python code as well as ordinary archive entries. The prior CI ZIPs passed the raw archive scan, but their embedded code and all future artifacts still need that deeper check.
- Apple silicon: original package checked in CI; patched source and new ZIP still need rebuilding and native validation.

## Required before public distribution

- [ ] Commit reviewed changes and run a new private build on all three targets; use a clean build runner, verify extracted packages, hashes, notices, executable permissions and dependency inventory. Do not reuse the old draft as the fixed version.
- [ ] Provide a per-user Windows setup/uninstall flow and a normal Mac application installation flow. Document how to remove startup and preferences without deleting provider logins. Sign Windows binaries/installer and sign/notarize the Mac app/package; verify downloaded builds on default security settings. Do not instruct users to defeat OS security.
- [ ] Perform native clean-user setup tests on Windows, Intel Mac and Apple silicon: no provider installed, provider installed but signed out, each supported live account, distinct Claude accounts, provider logout/switch, suspend/resume, quiet background startup and removal, and uninstall. Test on a spare **unconfigured** board, including physical USB unplug/replug, stale data and firmware mismatch. The companion is not a flasher. Existing Wi-Fi configured units must remain untouched.
- [ ] Windows PowerShell Grok reader under ordinary policy, including a downloaded archive; Grok on macOS requires the optional Linux hub. Explain USB mode's lack of project history.
- [ ] Resolve server and project privacy/accuracy, firmware transport and reset, serial overflow and scanout issues from the T3 review. Do not market the advanced Wi-Fi setup as ready until these are verified; do not ship the CYD prototype as a live tracking build.
- [ ] Final review of code, history, archives, build logs, media (including recorded project names), release notes and license/asset permissions; choose the original code license. Check dependency notices and matching source obligations. Keep all keys, credentials, account metadata and device provisioning out of artifacts.
- [x] Owner authorizes publication and changing repository visibility once all required gates are satisfied.

## Release-hardening branch

- Added per-user Windows Setup and Mac disk image recipes, disposable Windows install/update/uninstall checks, mounted Mac disk image launch checks, dependency inventories, and an embedded Python home-path audit. Signing and notarization remain mandatory before public distribution.
- The hub now rechecks queued project privacy preferences before sending, distinguishes server Grok provenance from PC observations, and requires all selected server readings to match the hub before declaring readiness.
- Invalid observation timestamps are rejected or shown as unknown; firmware discards oversized serial lines and skips a frame when the RGB back buffer is not available. Windows Python suite: 149 tests, one platform-specific skip. ESP32 compiler failed locally with a Windows DLL relocation error; hardware validation remains pending. Do not flash these changes until they are compiled and checked on spare hardware.
- Private CI and clean OS verification are still pending. The advanced LAN transport, credential reset behavior, Linux fresh enrollment and live provider verification remain release gates.

## Latest verified candidate

- Private CI run [52462376674](https://github.com/ReaperGhost187/Usage-Companigachi/actions/runs/52462376674) at `da9a282b4708bc814ebe63441660ae02abddad7f` passed Windows x64, Intel macOS (Rosetta), and Apple silicon macOS. Nine assets (three native installers, three portable archives, three dependency manifests) are attached to an unpublished draft with verified SHA-256 digests. Windows successfully installed, launched, upgraded and uninstalled the app, removed its own startup registration and preserved preferences. Mac disk images verified and launched offscreen; a separate native Intel Mac test passed. Packages remain unsigned/not notarized.
- Native C++ display checks passed, including all 31 visibility masks, usage thresholds, timers and stale data. The round board firmware compiled successfully at 56% application flash and 15% static RAM. No physical device was flashed in this release pass.
- The public [DadCanMakeIT showcase](https://dadcanmakeit.com/usage-tracker) is live with simulated numbers and original neutral preview artwork. It does not link to private downloads. The original mascot art remains private until rights are established or the public release is rebuilt with replacement assets and sanitized history.
- New changes after that candidate: exact Codex login-status matching, no insecure HTTPS fallback, a coordinated Wi-Fi credential reset and a correction to the Grok caption. Recompiled successfully: 1,788,597 bytes (56% app flash), 51,552 bytes (15% static RAM). Reset still needs an unconfigured spare-board test. Added first-run Claude enrollment and optional server timer installation; updated Windows and native Intel Mac tests each passed 150 of 152 with two platform-specific skips. Plain HTTP remains private-LAN-only and experimental.
- **Release remains blocked**: Windows trusted publisher signing; macOS Developer ID signing/notarization (no valid Developer ID Application identity found on the test Mac); clean-account and physical hardware verification; complete distribution review including artwork, board code, Qt matching sources and source license. Do not publish unsigned binaries as a production release.

The local companion never needs a provider password entered into Usage Pulse itself. The official provider clients own authentication. The desktop app reads only opted-in accounts, and startup remains opt-in.

## Community beta source publication

The owner authorized public source visibility separately from production binary distribution. CI run [52464636205](https://github.com/ReaperGhost187/Usage-Companigachi/actions/runs/52464636205) passed the three desktop targets. Installer drafts remain unpublished; artwork permissions and third-party distribution obligations are not certified.

The owner subsequently restored private visibility and original pet artwork in the README. No production binaries were published.
