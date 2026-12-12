# Install only on an owner-controlled checkout. No elevation, password or background login.
[CmdletBinding()]
param(
    [ValidateSet('Install','Status','Remove','Stop')][string]$Action = 'Status',
    [string]$Python = "$PSScriptRoot\..\.venv\Scripts\python.exe",
    [string]$ProfilePath = $(if ($env:RAYA_PROFILE) { $env:RAYA_PROFILE } else { "$HOME\.raya" })
)
$ErrorActionPreference = "Stop"
$name = 'RAYA Autonomous Evolution V1'
if ($Action -eq 'Status') {
    Get-ScheduledTask -TaskName $name | Select-Object TaskName,State,Actions
    Get-ScheduledTaskInfo -TaskName $name
    return
}
if ($Action -eq 'Remove') {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    return
}
$exe = (Resolve-Path -LiteralPath $Python).Path
$repo = (Resolve-Path -LiteralPath "$PSScriptRoot\..").Path
$folder = [IO.Path]::GetFullPath($ProfilePath)
if ($folder.Contains('"') -or $folder.EndsWith('\')) { throw 'Invalid profile folder' }
if ($Action -eq 'Stop') {
    Push-Location -LiteralPath $repo
    try { & $exe -B -m raya.autonomous stop --profile $folder }
    finally { Pop-Location }
    return
}
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$command = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $repo -Argument (
    '-B -m raya.autonomous tick --profile "' + $folder + '"')
$timer = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$login = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 18)
Register-ScheduledTask -TaskName $name -Principal $principal -Action $command -Trigger @($login,$timer) -Settings $settings -Description 'Owner-controlled RAYA idle development. Pause or stop from Evolution Center.'
