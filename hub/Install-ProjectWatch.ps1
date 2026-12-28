# Add the local activity reader without changing the quota task or the client settings.
[CmdletBinding()]
param([string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference='Stop'
$base = Join-Path $env:LOCALAPPDATA 'UsagePulse'
$collector = Join-Path $base 'collector'
$events = Join-Path $base 'project-events'
$taskName = 'Usage Pulse - project activity'
$quota = Get-ScheduledTask -TaskName 'Usage Pulse - quota refresh' -TaskPath '\'
$python = $quota.Actions[0].Execute
if ([IO.Path]::GetFileName($python) -ne 'pythonw.exe' -or !(Test-Path -LiteralPath $python)) {
    throw 'The installed windowless Python interpreter is unavailable.'
}
$console = Join-Path (Split-Path -Parent $python) 'python.exe'
$argsLine = '-B "'+(Join-Path $collector 'project_watch.py')+'"'
$existing = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions[0].Execute -ne $python -or $existing.Actions[0].Arguments -ne $argsLine)) {
    throw 'A different job has this name. No changes made.'
}
if (!(Test-Path -LiteralPath (Join-Path $base 'account-pins.json'))) {throw 'Missing account mapping'}
$status = Join-Path $collector 'claude_statusline.py'
if ((Get-FileHash -LiteralPath $status).Hash -notin @(
    '19A6979FBED8924E145A364618AC0D742E69699AAE7B6847BFB0577F4D6DE867',
    (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'claude_statusline.py')).Hash)) {
    throw 'Status line has changed. Please check it before installation.'
}
$backup = Join-Path $base ('Backups\projects-'+(Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backup | Out-Null
if (!(Test-Path -LiteralPath $events)) {New-Item -ItemType Directory -Path $events | Out-Null}
foreach ($name in @('activity.py','project_git.py','project_sources.py','project_watch.py',
                     'Publish-UsagePulseProject.ps1','claude_statusline.py')) {
    $src=Join-Path $PSScriptRoot $name
    $dest=Join-Path $collector $name
    if ($name -like '*.ps1') { $dest=Join-Path $base $name }
    if (Test-Path -LiteralPath $dest) {
        if ((Get-FileHash $dest).Hash -eq (Get-FileHash $src).Hash) {continue}
        Copy-Item -LiteralPath $dest -Destination $backup
        if ((Get-FileHash (Join-Path $backup $name)).Hash -ne (Get-FileHash $dest).Hash) {
            throw 'Backup mismatch'
        }
    }
    Copy-Item -LiteralPath $src -Destination "$dest.new"
    if ((Get-FileHash "$dest.new").Hash -ne (Get-FileHash $src).Hash) {throw 'Copy mismatch'}
    if (Test-Path -LiteralPath $dest) {
        [IO.File]::Replace("$dest.new",$dest,(Join-Path $backup "$name.prev"))
    } else {Move-Item -LiteralPath "$dest.new" -Destination $dest}
}
Push-Location -LiteralPath $collector
try {
    & $console -B -c "import project_watch as w,sys; path=w.DIR/'names.json'; a=w.load(path,{}); a.setdefault(w.key(w.Path(sys.argv[1]).resolve()),'Usage Pulse'); w.save(path,a)" $ProjectRoot
    if ($LASTEXITCODE) {throw 'Alias setup failed'}
    & $console -B project_watch.py --dry-run
    if ($LASTEXITCODE) {throw 'Dry run failed'}
} finally {Pop-Location}
if (!$existing) {
    $action = New-ScheduledTaskAction -Execute $python -Argument $argsLine -WorkingDirectory $collector
    $trigger = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Minutes 1)
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 55) -StartWhenAvailable
    $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Send changed project labels and verified local Git events to usage-pulse-hub. No quota reads.' | Out-Null
}
Start-ScheduledTask -TaskName $taskName
Write-Output 'Windowless project reader installed. Quota task untouched.'
