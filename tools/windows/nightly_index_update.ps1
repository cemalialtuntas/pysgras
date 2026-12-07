# PySGRAS nightly track index update, started by Windows Task Scheduler
# (see register_nightly_update.ps1). Runs `pysgras index --update`, then `pysgras index --status`,
# and writes logs\index_update_<date>.log in the repository folder (the last 30 logs are kept).
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $repo
New-Item -ItemType Directory -Force logs | Out-Null
$log = Join-Path $repo ("logs\index_update_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))
$exe = Join-Path $repo ".venv\Scripts\pysgras.exe"
if (-not (Test-Path $exe)) { $exe = "pysgras" }
# cmd.exe redirection keeps stdout and stderr of the tool in the log file
cmd.exe /c "`"$exe`" index --update > `"$log`" 2>&1"
$code = $LASTEXITCODE
cmd.exe /c "`"$exe`" index --status >> `"$log`" 2>&1"
Get-ChildItem logs -Filter "index_update_*.log" | Sort-Object Name -Descending |
    Select-Object -Skip 30 | Remove-Item -ErrorAction SilentlyContinue
exit $code
