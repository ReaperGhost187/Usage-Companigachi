# Only run interactively. Google sign-in happens inside the SSH session.
$ErrorActionPreference='Stop'
$remote='set -e; umask 077; mkdir -p ~/.local/state/usage-pulse/quota-gemini; cd ~/.local/state/usage-pulse/quota-gemini; agy=~/.local/share/usage-pulse/bin/agy; if ! $agy login --status >/dev/null 2>&1; then $agy login --no-browser; fi; $agy login --status >/dev/null 2>&1; echo Antigravity sign-in verified on usage-pulse-hub.; if systemctl --user is-enabled --quiet usage-pulse-gemini.timer 2>/dev/null; then systemctl --user start --no-block usage-pulse-gemini.service; fi'
try {
    Write-Host 'Moffy | Connect Antigravity on usage-pulse-hub' -ForegroundColor Cyan
    Write-Host 'Use the Google account you use in Antigravity. Enter any authorization code only here.'
    Write-Host 'If the sign-in link is plain text, copy it to your browser.'
    & ssh.exe -tt -o BatchMode=yes -o StrictHostKeyChecking=yes -o ClearAllForwardings=yes -o ConnectTimeout=10 -o ServerAliveInterval=20 usage-pulse-hub $remote
    if ($LASTEXITCODE -ne 0) {throw 'Sign-in or the final check did not finish.'}
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Yellow
} finally {
    [void](Read-Host 'Press Enter to close this window')
}
