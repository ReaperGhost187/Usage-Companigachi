# Optional local build or deployment hook. Use -Kind shipped after verified success.
# .\Publish-UsagePulseProject.ps1 'Usage Pulse' -Slot gpt -Kind coding
# .\Publish-UsagePulseProject.ps1 'Usage Pulse' -Slot gpt -Kind shipped
# .\Publish-UsagePulseProject.ps1 -Slot gpt -Clear
[CmdletBinding(DefaultParameterSetName='Publish')]
param(
    [Parameter(Mandatory, Position=0, ParameterSetName='Publish')]
    [Alias('Project')]
    [ValidateNotNullOrEmpty()]
    [string]$DisplayName,

    [Parameter(Mandatory)]
    [ValidateSet('shared','gpt','x','claude1','claude2','gemini')]
    [string]$Slot,

    [Parameter(ParameterSetName='Publish')]
    [ValidateSet('working','coding','research','shipped')]
    [string]$Kind = 'working',

    [Parameter(ParameterSetName='Publish')]
    [ValidateRange(1,4102444800)]
    [long]$At,

    [Parameter(Mandatory, ParameterSetName='Clear')]
    [switch]$Clear
)

$ErrorActionPreference = 'Stop'
$sshOptions = @('-T','-o','BatchMode=yes','-o','ConnectTimeout=6','-o','StrictHostKeyChecking=yes')
$Slot = $Slot.ToLowerInvariant()

if ($PSCmdlet.ParameterSetName -eq 'Clear') {
    if (!$Clear) { throw 'Specify -Clear to forget a project history.' }
    # All remote commands are constants. The caller never supplies shell text.
    $command = switch ($Slot) {
        'shared'  { 'python3 ~/usage-pulse/hub/activity.py --clear shared' }
        'gpt'     { 'python3 ~/usage-pulse/hub/activity.py --clear gpt' }
        'x'       { 'python3 ~/usage-pulse/hub/activity.py --clear x' }
        'claude1' { 'python3 ~/usage-pulse/hub/activity.py --clear claude1' }
        'claude2' { 'python3 ~/usage-pulse/hub/activity.py --clear claude2' }
        'gemini'  { 'python3 ~/usage-pulse/hub/activity.py --clear gemini' }
        default   { throw 'Unknown display slot.' }
    }
    & ssh.exe @sshOptions -n usage-pulse-hub $command
} else {
    if (![regex]::IsMatch($DisplayName,'\A[A-Za-z0-9][A-Za-z0-9 ._+&-]{0,23}\z') -or
        $DisplayName.EndsWith(' ') -or $DisplayName.Contains('..') -or
        $DisplayName -match '\A[A-Fa-f0-9]{7,24}\z') {
        throw 'Choose a public alias of 1 to 24 ASCII characters. Omit paths, URLs and commit hashes.'
    }
    $payload = @{slot=$Slot; kind=$Kind.ToLowerInvariant(); project=$DisplayName}
    if ($PSBoundParameters.ContainsKey('At')) { $payload.at = $At }
    $OutputEncoding = [Text.UTF8Encoding]::new($false)
    $payload | ConvertTo-Json -Compress | & ssh.exe @sshOptions usage-pulse-hub 'python3 ~/usage-pulse/hub/activity.py --stdin'
}
if ($LASTEXITCODE -ne 0) { throw "Usage Pulse project update failed (SSH exit $LASTEXITCODE)." }
