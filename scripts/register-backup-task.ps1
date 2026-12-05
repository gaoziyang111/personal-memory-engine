param(
    [string]$DataDir = "$env:LOCALAPPDATA\personal-memory-engine",
    [string]$TaskName = "PersonalMemoryEngineBackup",
    [string]$Time = "03:00"
)
$ErrorActionPreference = "Stop"
$BackupScript = Join-Path $PSScriptRoot "backup.ps1"
$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$BackupScript`" -DataDir `"$DataDir`""
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Description "Daily backup for Personal Memory Engine" -Force
Write-Host "Registered daily backup task '$TaskName' at $Time."
