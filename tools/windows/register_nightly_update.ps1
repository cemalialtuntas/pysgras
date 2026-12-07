# Register a daily Windows scheduled task that updates the PySGRAS track index.
# Usage (PowerShell, in the repository folder):
#   .\tools\windows\register_nightly_update.ps1                 # every day at 03:17
#   .\tools\windows\register_nightly_update.ps1 -Time 23:40
# The task runs for the current user when the user is logged on, needs the network, starts as
# soon as possible if the computer was off or asleep at the set time, and stops after 6 hours.
# Remove it with .\tools\windows\unregister_nightly_update.ps1
param(
    [string]$Time = "03:17",
    [string]$TaskName = "PySGRAS index update"
)
$script = Join-Path $PSScriptRoot "nightly_index_update.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 6) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Description "PySGRAS: pysgras index --update (HydroGNSS track index)" -Force | Out-Null
$info = Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo
Write-Host "Registered '$TaskName': daily at $Time, next run $($info.NextRunTime)"
Write-Host "Run it now with:  Start-ScheduledTask -TaskName '$TaskName'"
