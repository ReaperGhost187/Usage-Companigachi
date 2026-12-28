# Windows interactive shortcut. The Windows scheduled task never launches this.
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$common = @('-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=20',
            '-o', 'ServerAliveCountMax=4')
$setup = 'python3 -B ~/usage-pulse/hub/server_login.py'
$ready = 'python3 -B ~/usage-pulse/hub/server_meters.py --ready'
$taskName = 'Usage Pulse - quota refresh'
$result = 1

try {
    if (!$CheckOnly) {
        Write-Host 'Connecting to usage-pulse-hub for Usage Pulse setup.' -ForegroundColor Cyan
        & ssh.exe @common -tt -o ClearAllForwardings=yes usage-pulse-hub $setup
        if ($LASTEXITCODE -eq 42) {
            # Only after the user requests browser login in the wizard.
            & ssh.exe @common -tt -o ExitOnForwardFailure=yes -L '127.0.0.1:1455:127.0.0.1:1455' usage-pulse-hub "$setup --browser"
        }
        if ($LASTEXITCODE -ne 0) { throw 'The server wizard did not complete.' }
    }
    # This proof is a separate connection. Never rely on a login message,
    # a PC-supplied percentage or the interactive terminal alone.
    & ssh.exe @common -T -n -o ClearAllForwardings=yes usage-pulse-hub $ready
    if ($LASTEXITCODE -ne 0) { throw 'Server readings have not been confirmed.' }
    Write-Host 'usage-pulse-hub verified all four accounts.' -ForegroundColor Green
    if (!$CheckOnly) {
        $task = Get-ScheduledTask -TaskPath '\' -TaskName $taskName
        $scriptPath = Join-Path $env:LOCALAPPDATA 'UsagePulse\collector\refresh.py'
        if (@($task.Actions).Count -ne 1 -or
            [IO.Path]::GetFileName($task.Actions[0].Execute) -notin @('pythonw.exe','python.exe') -or
            $task.Actions[0].Arguments.Trim().Trim('"') -ne $scriptPath) {
            throw 'The existing PC task has changed. Review it before switching.'
        }
        if ($task.State -ne 'Disabled') {
            Disable-ScheduledTask -TaskPath '\' -TaskName $taskName | Out-Null
        }
        if ((Get-ScheduledTask -TaskPath '\' -TaskName $taskName).State -ne 'Disabled') {
            throw 'Windows could not confirm that the PC task is disabled.'
        }
        Write-Host 'The Windows collector is disabled. You can now turn off this PC.' -ForegroundColor Green
    }
    $result = 0
}
catch {
    Write-Host $_.Exception.Message -ForegroundColor Yellow
    Write-Host 'The switch is incomplete. Keep Windows running and retry setup.' -ForegroundColor Yellow
}
finally {
    if (!$CheckOnly) { [void](Read-Host 'Press Enter to close') }
}
exit $result
