# Install everything CapLanthe / Podcast3D needs on a Windows PC.
#
# From the repo folder:
#   powershell -ExecutionPolicy Bypass -File .\install-deps.ps1
# Or straight from GitHub (run it inside the repo folder so pip/npm steps run too):
#   irm https://raw.githubusercontent.com/sayuru-j/podcast-3d/main/install-deps.ps1 | iex
#
# Installs with winget: Python 3.12, Blender 4.2 LTS, FFmpeg, Node.js LTS.
# Then: pip install -r requirements.txt, and builds the desk UI (web/app -> web/app/dist).
# Safe to re-run; anything already installed is skipped.

$ErrorActionPreference = "Stop"

function Say($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Warn($msg) { Write-Host "!!  $msg" -ForegroundColor Yellow }

function Refresh-Path {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw "winget was not found. Install 'App Installer' from the Microsoft Store, then run this again."
}

function Install-Winget($id, $name) {
    $listed = winget list --id $id --exact --accept-source-agreements 2>$null | Out-String
    if ($listed -match [regex]::Escape($id)) {
        Say "$name already installed"
        return $true
    }
    Say "Installing $name ($id)"
    winget install --id $id --exact --silent --accept-package-agreements --accept-source-agreements | Out-Host
    if ($LASTEXITCODE -ne 0) {
        Warn "winget could not install $name (exit $LASTEXITCODE)"
        return $false
    }
    return $true
}

# Find the repo: the folder this script lives in, or the current folder.
$repo = $null
foreach ($c in @($PSScriptRoot, (Get-Location).Path)) {
    if ($c -and (Test-Path -LiteralPath (Join-Path $c "run.ps1")) -and (Test-Path -LiteralPath (Join-Path $c "scripts"))) {
        $repo = $c; break
    }
}

# 1. Python 3.12 (the server needs <= 3.12 because of the cgi module)
Install-Winget "Python.Python.3.12" "Python 3.12" | Out-Null

# 2. Blender 4.2 LTS (the desk looks in C:\Program Files\Blender Foundation\Blender 4.2)
$blenderExe = "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe"
if (Test-Path -LiteralPath $blenderExe) {
    Say "Blender 4.2 already installed"
} elseif (-not (Install-Winget "BlenderFoundation.Blender.LTS.4.2" "Blender 4.2 LTS")) {
    Say "Downloading Blender 4.2.5 LTS installer instead"
    $msi = Join-Path $env:TEMP "blender-4.2.5-windows-x64.msi"
    Invoke-WebRequest "https://download.blender.org/release/Blender4.2/blender-4.2.5-windows-x64.msi" -OutFile $msi
    Start-Process msiexec.exe -ArgumentList "/i `"$msi`" /qn" -Wait -Verb RunAs
}
if (-not (Test-Path -LiteralPath $blenderExe)) {
    Warn "Blender 4.2 is not at $blenderExe. If it is somewhere else, set BLENDER to its blender.exe."
}

# 3. FFmpeg (must be on PATH)
Install-Winget "Gyan.FFmpeg" "FFmpeg" | Out-Null

# 4. Node.js LTS (only for building the desk UI)
Install-Winget "OpenJS.NodeJS.LTS" "Node.js LTS" | Out-Null

Refresh-Path

# Pick Python 3.12 the same way run.ps1 does.
$python = @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "C:\Program Files\Python312\python.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $python) {
    $p = Get-Command python -ErrorAction SilentlyContinue
    if ($p) { $python = $p.Source }
}

if (-not $repo) {
    Warn "Not inside the podcast-3d folder, so skipping pip packages and the desk UI build."
    Warn "cd into the repo and run .\install-deps.ps1 again to finish."
} else {
    Set-Location $repo

    # 5. Python packages
    if ($python) {
        Say "Installing Python packages with $python"
        & $python -m pip install --upgrade pip
        & $python -m pip install -r (Join-Path $repo "requirements.txt")
        if ($LASTEXITCODE -ne 0) { Warn "pip install failed" }
    } else {
        Warn "Python was not found after install. Open a new PowerShell window and run this again."
    }

    # 6. Desk UI (React/Vite) -> web/app/dist, which web/server.py serves
    if (Get-Command npm -ErrorAction SilentlyContinue) {
        Say "Building the desk UI"
        Push-Location (Join-Path $repo "web\app")
        try {
            if (Test-Path "package-lock.json") { npm ci } else { npm install }
            if ($LASTEXITCODE -eq 0) { npm run build }
            if ($LASTEXITCODE -ne 0) { Warn "Desk UI build failed; the server will fall back to web/static." }
        } finally { Pop-Location }
    } else {
        Warn "npm was not found after install. Open a new PowerShell window and run this again to build the desk UI."
    }
}

# Summary
Refresh-Path
Write-Host ""
Say "Check"
$pyv = if ($python) { & $python --version 2>&1 } else { "NOT FOUND" }
Write-Host ("  Python:  {0}" -f $pyv)
Write-Host ("  Blender: {0}" -f $(if (Test-Path -LiteralPath $blenderExe) { $blenderExe } else { "NOT FOUND at default path" }))
Write-Host ("  ffmpeg:  {0}" -f $(if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { (Get-Command ffmpeg).Source } else { "NOT FOUND (open a new window, PATH may need a refresh)" }))
Write-Host ("  node:    {0}" -f $(if (Get-Command node -ErrorAction SilentlyContinue) { node --version } else { "NOT FOUND" }))
Write-Host ""
Say "Done. Start the desk with .\run.ps1 and open http://127.0.0.1:8765"
