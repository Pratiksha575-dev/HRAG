<#
.SYNOPSIS
  Run on the OFFLINE PC: puts a new version of HRAG over an existing installation, keeping its settings and data.

.DESCRIPTION
  Run it from the NEW folder (the one unzipped from the USB drive) and point it at the installation you already use:

      powershell -ExecutionPolicy Bypass -File scripts\apply_update.ps1 -Target "C:\HRAG\HRAG_project"

  It backs up the database and the old code, copies the new code, leaves .env, .venv, offline_files, node_modules and
  backups alone, and upgrades the database tables. Close the backend window before running it. Nothing is downloaded.
#>
param(
    [Parameter(Mandatory = $true)][string]$Target,
    [string]$Python,
    [switch]$SkipBackup
)
$ErrorActionPreference = "Stop"
$source = Split-Path $PSScriptRoot -Parent
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "`nSTOP: $t" -ForegroundColor Red; exit 1 }

Step "Checking"
if (-not (Test-Path (Join-Path $source "backend\app"))) { Fail "run this from the scripts folder of the NEW HRAG folder." }
if (-not (Test-Path (Join-Path $Target "backend\app"))) { Fail "$Target is not an HRAG installation (no backend\app). Give the folder that holds start_backend.bat." }
$Target = (Resolve-Path $Target).Path
if ((Resolve-Path $source).Path.TrimEnd("\") -ieq $Target.TrimEnd("\")) { Fail "the new folder and the installation are the same folder. Unzip the update somewhere else." }
if (-not (Test-Path (Join-Path $Target ".env"))) { Fail "$Target has no .env: this is not a working installation. Use scripts\setup_offline.ps1 for a first installation." }
if (-not $Python) { $Python = Join-Path $Target ".venv\Scripts\python.exe" }
if (-not (Test-Path $Python)) { Fail "no Python environment at $Python. Run scripts\setup_offline.ps1 once." }
$port = 8000
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    Write-Warning "something is listening on port $port. If it is the HRAG backend, close its window now."
    Read-Host "Press Enter when it is closed (or Ctrl+C to stop)" | Out-Null
}
Write-Host "   new version:  $source"
Write-Host "   installation: $Target"

if (-not $SkipBackup) {
    Step "Backing up the database"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $source "scripts\backup_database.ps1") -Project $Target
    if ($LASTEXITCODE -ne 0) { Fail "no backup, so nothing was changed. Start PostgreSQL, or add -SkipBackup if the data does not matter." }
    Step "Backing up the old code"
    $backups = Join-Path $Target "backups"
    New-Item -ItemType Directory -Force $backups | Out-Null
    $old = Join-Path $backups ("code_{0}.zip" -f (Get-Date -Format "yyyyMMdd_HHmmss"))
    & "$env:SystemRoot\System32\tar.exe" -a -c -f $old --exclude "node_modules" --exclude "offline_files" --exclude ".venv" --exclude ".env" --exclude "backups" --exclude "release" -C $Target .
    if ($LASTEXITCODE -ne 0) { Fail "could not back up the old code; nothing was changed." }
    Write-Host "   $old"
}

Step "Copying the new version"
# /E copies folders; /XD and /XF leave the installation's own things alone
& robocopy.exe $source $Target /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP `
    /XD (Join-Path $source ".venv") (Join-Path $source "offline_files") (Join-Path $source "backups") (Join-Path $source "frontend\node_modules") (Join-Path $source ".git") __pycache__ `
    /XF .env | Out-Null
if ($LASTEXITCODE -ge 8) { Fail "copying failed (robocopy $LASTEXITCODE). The database is unchanged; the old code is in the backups folder." }
if (-not (Test-Path (Join-Path $source "frontend\dist\index.html"))) {
    # no ready-built screens came along: remove the old ones so start_frontend.bat builds the new ones
    $stale = Join-Path $Target "frontend\dist"
    if (Test-Path $stale) { Remove-Item $stale -Recurse -Force }
    Write-Host "   old screens removed; start_frontend.bat will build the new ones (needs Node.js and node_modules)"
}

$wheels = Join-Path $Target "offline_files\wheels"
if (Test-Path $wheels) {
    Step "Checking Python packages (from the files already on this PC)"
    & $Python -m pip install --no-index --find-links $wheels -r (Join-Path $Target "backend\requirements.txt") -q
    if ($LASTEXITCODE -ne 0) { Fail "a Python package is missing from offline_files\wheels." }
}

Step "Upgrading the database tables"
Push-Location (Join-Path $Target "backend")
try { & $Python -m app.cli init-db; $code = $LASTEXITCODE } finally { Pop-Location }
if ($code -ne 0) { Fail "the database upgrade failed (see above). The backup is in $Target\backups." }

Step "Updated"
$version = (Get-Content (Join-Path $Target "frontend\package.json") -Raw | ConvertFrom-Json).version
$exe = @(Get-ChildItem (Join-Path $Target "frontend\release") -Filter "*$version.exe" -ErrorAction SilentlyContinue)
Write-Host "Start the server:  $Target\start_backend.bat   (keep the window open)"
if ($exe) { Write-Host "Desktop app:"; $exe | ForEach-Object { Write-Host "   $($_.FullName)" } }
else {
    Write-Host "Build the desktop app $version here:  powershell -ExecutionPolicy Bypass -File `"$Target\scripts\build_client_exe.ps1`""
    Write-Host "   (without internet add  -Kit <path to HRAG_build_kit.zip>  the first time)"
}
Write-Host "To let other PCs on the network connect, run scripts\allow_lan.ps1 once as administrator."
