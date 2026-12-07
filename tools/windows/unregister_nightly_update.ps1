# Remove the scheduled task created by register_nightly_update.ps1.
param([string]$TaskName = "PySGRAS index update")
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "Removed '$TaskName'"
