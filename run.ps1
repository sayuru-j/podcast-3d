# Start the Podcast3D desk in this window. Ctrl+C stops it.
# Open http://127.0.0.1:8765
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$candidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
)
$onPath = Get-Command python -ErrorAction SilentlyContinue
if ($onPath) { $candidates += $onPath.Source }

$python = $candidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $python) {
    Write-Error "Python was not found. Install Python 3.12, or put python on PATH."
}

& $python -u web\server.py
