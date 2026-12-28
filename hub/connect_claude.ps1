# Run manually in Windows PowerShell. The scheduled collector never starts this file.
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$cli = Join-Path $HOME '.local\bin\claude.exe'
$base = Join-Path $env:LOCALAPPDATA 'UsagePulse'
$dir2 = Join-Path $env:LOCALAPPDATA 'ClaudeCode-Account2'
$oldConfig = $env:CLAUDE_CONFIG_DIR
$where = Get-Location
function Read-PlanIdentity {
    $ErrorActionPreference = 'SilentlyContinue'
    $raw = & $cli auth status --json 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    $who = $raw | ConvertFrom-Json
    if ($who.loggedIn -and $who.authMethod -eq 'claude.ai') { return $who.email }
}
function Test-AccountPosition($Email,$Number) {
    if (!$Email -or $Number -notin 1,2) {return $false}
    $file=Join-Path $base 'account-pins.json'
    if (!(Test-Path $file)) {return $true}
    $pin=(Get-Content -LiteralPath $file -Raw | ConvertFrom-Json)."claude$Number"
    $value=$Email.Trim().ToLowerInvariant()
    if (!$pin.email) {
        $parts=$value.Split('@')
        $value=$parts[0]
        if ($parts[1] -in 'gmail.com','googlemail.com') {$value=$value.Replace('.','')}
    }
    $sha=[Security.Cryptography.SHA256]::Create()
    try {$digest=[BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($value))).Replace('-','').ToLowerInvariant()}
    finally {$sha.Dispose()}
    return ($digest -eq $pin.email -or $digest -in $pin.usernames)
}
try {
    if (!(Test-Path $cli) -or !(Test-Path $dir2)) { throw 'One of the installed Claude Code profiles was not found.' }
    $first = $null
    foreach ($slot in 1,2) {
        $displaySlot = 3 - $slot
        $env:CLAUDE_CONFIG_DIR = if ($slot -eq 2) { $dir2 } else { $null }
        $path = Join-Path $base "quota-$slot"
        if ($CheckOnly) {
            $identity=Read-PlanIdentity
            [pscustomobject]@{CLI=$slot; Display=$displaySlot; SignedIn=[bool]$identity; Matches=(Test-AccountPosition $identity $displaySlot); Reversed=(Test-AccountPosition $identity $slot)}
            continue
        }
        [void][System.IO.Directory]::CreateDirectory($path)
        if ((Get-Item $path).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected folder link.' }
        if (Get-ChildItem -Force -LiteralPath $path) { throw "Please check the contents of $path before continuing." }
        Set-Location -LiteralPath $path
        Write-Host ""
        Write-Host "CLI profile $slot updates display Clawd $displaySlot  |  $path" -ForegroundColor Cyan
        $identity = Read-PlanIdentity
        if (!$identity -or !(Test-AccountPosition $identity $displaySlot)) {
            Write-Host "Sign in to the account for display Clawd $displaySlot in the official Claude Code window. Choose the correct account in your browser."
            & $cli auth login
            $identity = Read-PlanIdentity
        }
        if (!$identity) { throw "Claude $slot needs a subscription sign-in. Run this shortcut again to finish." }
        if (!(Test-AccountPosition $identity $displaySlot)) { throw "The login does not match display Clawd $displaySlot. Please retry with the other account." }
        if ($slot -eq 1) { $first = $identity }
        elseif ($identity -eq $first) {
            Write-Host 'Both profiles use the first account. Choose the second account in the browser.' -ForegroundColor Yellow
            [void](Read-Host 'Press Enter to switch the second profile')
            & $cli auth login
            $identity = Read-PlanIdentity
            if (!$identity -or $identity -eq $first) { throw 'Please use separate accounts and run this setup again.' }
        }
        $last=Join-Path $base "claude$displaySlot-poll.json"
        if (Test-Path $last) {
            $saved=Get-Content -LiteralPath $last -Raw | ConvertFrom-Json
            if ($saved.status -eq 'ok' -and ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-$saved.checked) -lt 1800) {
                Write-Host "Clawd $displaySlot is already connected. Skipping this profile." -ForegroundColor Green
                continue
            }
        }
        Write-Host "Review the folder prompt in Claude. Only approve the empty quota-$slot folder if you are comfortable with it."
        Write-Host 'At the Claude prompt type /usage, check the meter, press Esc and type /exit to continue.' -ForegroundColor Yellow
        [void](Read-Host 'Press Enter to open Claude Code')
        & $cli --strict-mcp-config --no-chrome --setting-sources user --tools=
        if ($LASTEXITCODE -ne 0) { throw 'Claude Code did not exit normally. Run this shortcut to retry.' }
    }
    if (!$CheckOnly) { Write-Host 'Setup finished. The silent collector will check both profiles.' -ForegroundColor Green }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Yellow
} finally {
    $env:CLAUDE_CONFIG_DIR = $oldConfig
    Set-Location -LiteralPath $where
    if (!$CheckOnly) {[void](Read-Host 'Press Enter to close')}
}
