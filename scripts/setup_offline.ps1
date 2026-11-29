<#
.SYNOPSIS
  Set HRAG up on a PC with NO internet, from the folder made by make_offline_bundle.ps1.

.DESCRIPTION
  Run this ON THE OFFICE PC, from the bundle folder, after installing Python 3.12, PostgreSQL 16 and Ollama:
      powershell -ExecutionPolicy Bypass -File .\setup_offline.ps1
  It: copies the models into Ollama, creates the Python environment from the bundled wheels, writes .env (asking for the
  PostgreSQL password; the file stays on this PC), creates the 'hrag' database, creates the HQ admin, and loads the
  demo organisation. It never touches the internet. -DryRun only checks and prints what it WOULD do.
#>
param([switch]$DryRun, [string]$DemoPassword = "Demo-pass-123")
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$proj = Join-Path $root "HRAG_project"
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "`nSTOP: $t" -ForegroundColor Red; exit 1 }
function Act([string]$what, [scriptblock]$act) { if ($DryRun) { Write-Host "   [dry run] $what" } else { & $act } }

if (-not (Test-Path (Join-Path $proj "backend\app"))) {
    # second layout: this script is in <project>\scripts and download_requirements.ps1 put the files in <project>\offline_files
    $proj = Split-Path $PSScriptRoot -Parent
    $root = Join-Path $proj "offline_files"
}
if (-not (Test-Path (Join-Path $proj "backend\app"))) { Fail "HRAG project not found next to this script." }
if (-not (Test-Path (Join-Path $root "wheels"))) { Fail "no 'wheels' folder in $root. Run scripts\download_requirements.ps1 on a PC with internet first." }
$appSetup = @((Join-Path $root "HRAG Client Setup.exe"), (Join-Path $proj "frontend\release\HRAG Client Setup*.exe")) |
    ForEach-Object { Get-Item $_ -ErrorAction SilentlyContinue } | Select-Object -First 1 -ExpandProperty FullName
if (-not $appSetup) { $appSetup = "(no app installer here: install Node.js and run start_frontend.bat)" }

# ---------------------------------------------------------------- 1. tools
Step "Checking installed tools"
$python = $null
try { $v = & py -3.12 --version 2>&1; if ($LASTEXITCODE -eq 0) { $python = "py" } } catch { }
if (-not $python) { Fail "Python 3.12 not found. Install it from the installers folder (tick 'Add python.exe to PATH'), then run this again." }
Write-Host "   Python: $v"

$psql = (Get-Command psql -ErrorAction SilentlyContinue).Source
if (-not $psql) { $psql = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName }
if (-not $psql) { Fail "PostgreSQL not found. Install PostgreSQL 16 from the installers folder, then run this again." }
Write-Host "   PostgreSQL client: $psql"

$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollama) { $ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"; if (-not (Test-Path $ollama)) { Fail "Ollama not found. Install it from the installers folder, then run this again." } }
Write-Host "   Ollama: $ollama"

# ---------------------------------------------------------------- 2. models
Step "AI models"
$omSrc = Join-Path $root "ollama_models"
$omDst = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }
if (Test-Path $omSrc) {
    Act "robocopy $omSrc -> $omDst" { New-Item -ItemType Directory -Force $omDst | Out-Null; robocopy $omSrc $omDst /E /NFL /NDL /NJH /NJS /NP | Out-Null; if ($LASTEXITCODE -ge 8) { Fail "model copy failed" } }
    Act "ollama list" {
        Start-Sleep 2
        $list = & $ollama list | Out-String
        Write-Host $list
        if ($list -notmatch "nomic-embed-text") { Write-Warning "nomic-embed-text not listed yet. Quit Ollama from the tray icon, start it again, and run 'ollama list'." }
    }
} else {
    Write-Host "   No models in this bundle: checking the ones already installed on this PC"
    $list = ""
    try { $list = & $ollama list | Out-String } catch { }
    $missing = @(@("nomic-embed-text:latest", "llama3.2:latest") | Where-Object { $list -notmatch [regex]::Escape($_) })
    if ($missing.Count -gt 0) {
        $msg = "Not available in Ollama: $($missing -join ', '). Make sure Ollama is running and 'ollama list' shows them."
        if ($DryRun) { Write-Warning $msg } else { Fail $msg }
    } else {
        Write-Host "   found nomic-embed-text and llama3.2"
    }
}

# ---------------------------------------------------------------- 3. python environment
Step "Creating the Python environment from the bundled wheels"
$venvPy = Join-Path $proj ".venv\Scripts\python.exe"
Act "py -3.12 -m venv .venv; pip install --no-index --find-links wheels" {
    if (-not (Test-Path $venvPy)) { & py -3.12 -m venv (Join-Path $proj ".venv"); if ($LASTEXITCODE -ne 0) { Fail "could not create the venv" } }
    & $venvPy -m pip install --no-index --find-links (Join-Path $root "wheels") -r (Join-Path $proj "backend\requirements.txt") -q
    if ($LASTEXITCODE -ne 0) { Fail "offline package install failed (is this Python 3.12 64-bit, like the bundle's source PC?)" }
}

# ---------------------------------------------------------------- 4. configuration (.env stays on this PC)
Step "Writing .env"
$envFile = Join-Path $proj ".env"
$pgPass = $null
if (Test-Path $envFile) { Write-Host "   .env already exists, keeping it" }
if (-not $DryRun) {
    $sec = Read-Host "PostgreSQL 'postgres' password (the one you chose when installing PostgreSQL)" -AsSecureString
    $pgPass = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
    if (-not (Test-Path $envFile)) {
        $bytes = New-Object byte[] 36; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $jwt = ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
        $lines = [string[]]@(
            "HRAG_DATABASE_URL=postgresql://postgres:$([uri]::EscapeDataString($pgPass))@localhost:5432/hrag",
            "HRAG_JWT_SECRET=$jwt",
            "HRAG_ENV=dev",
            "HRAG_CHAT_MODEL=llama3.2"
        )
        [IO.File]::WriteAllLines($envFile, $lines)        # UTF-8 without a byte-order mark
        Write-Host "   .env written (not shown; it holds your database password)"
    }
} else { Write-Host "   [dry run] would ask for the PostgreSQL password and write .env" }

# ---------------------------------------------------------------- 5. database
Step "Creating the 'hrag' database and tables"
Act "CREATE DATABASE hrag; app.cli init-db" {
    $env:PGPASSWORD = $pgPass
    $exists = & $psql -U postgres -h localhost -tAc "SELECT 1 FROM pg_database WHERE datname='hrag'"
    if ($LASTEXITCODE -ne 0) { Remove-Item Env:PGPASSWORD; Fail "cannot connect to PostgreSQL (wrong password, or the service is not running)." }
    if (-not ("$exists".Trim() -eq "1")) {
        & $psql -U postgres -h localhost -c "CREATE DATABASE hrag" | Out-Null
        if ($LASTEXITCODE -ne 0) { Remove-Item Env:PGPASSWORD; Fail "could not create the 'hrag' database." }
    }
    Remove-Item Env:PGPASSWORD
    Push-Location (Join-Path $proj "backend")
    & $venvPy -m app.cli init-db
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { Fail "creating the tables failed (see the error above). If the password was mistyped, delete $envFile and run this again." }
}

# ---------------------------------------------------------------- 6. demo data
Step "Loading the demo organisation (needs Ollama running; about a minute)"
Act "seed_demo.py (3 labs, 9 departments, 18 projects, 44 PDFs)" {
    $hq = Read-Host "Choose a password for the HQ admin account 'hq' (min 8 characters)"
    Push-Location (Join-Path $proj "backend")
    & $venvPy -m app.cli create-hq --username hq --password $hq
    if ($LASTEXITCODE -ne 0) { Pop-Location; Fail "could not create the 'hq' account (see the error above)." }
    & $venvPy (Join-Path $proj "data\demo_org\seed_demo.py") --password $DemoPassword
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { Fail "loading the demo failed (see the error above). Check that Ollama is running and 'ollama list' shows both models, then run this script again." }
}

Step "Done"
Write-Host @"
Start the server:   $proj\start_backend.bat   (leave the window open)
Install the app:    $appSetup   then use the server address  http://localhost:8000
Demo logins:        password '$DemoPassword' for every demo user, for example rohan.mehta, ananya.krishnan, anjali.rao
Demo script:        $proj\docs\DEMO.md
Tip: ask one throwaway question 5 minutes before presenting so the model is already loaded.
"@ -ForegroundColor Green
