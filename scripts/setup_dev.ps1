<#
.SYNOPSIS
  Set HRAG up for development on a PC WITH internet, straight after "git clone".

.DESCRIPTION
  Install first: Python 3.12, PostgreSQL 16, Ollama, Node.js 20 or newer. Then, from the project folder:
      powershell -ExecutionPolicy Bypass -File scripts\setup_dev.ps1
  It pulls the two AI models, creates .venv, writes .env (asking for the PostgreSQL password), creates the 'hrag' and
  'hrag_test' databases, loads the sample institute and installs and builds the desktop client. Safe to run again:
  finished steps are skipped and an existing .env is kept. Database settings always come from .env once it exists.

  -Sample none      create only the tables and a headquarters account 'hq' (no sample organisation)
  -SkipFrontend     server only
  -Password, -Database and -TestDatabase are for unattended runs; without -Password you are asked.
#>
param(
    [ValidateSet("niart", "none")] [string]$Sample = "niart",
    [string]$Password,
    [string]$Database = "hrag",
    [string]$TestDatabase = "hrag_test",
    [switch]$SkipFrontend
)
$ErrorActionPreference = "Stop"
$proj = Split-Path $PSScriptRoot -Parent
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "`nSTOP: $t" -ForegroundColor Red; exit 1 }

if ($TestDatabase -notmatch "_test$") { Fail "-TestDatabase must end in _test (the tests wipe it)." }
if ($Database -eq $TestDatabase) { Fail "-Database and -TestDatabase must differ." }

# ---------------------------------------------------------------- 1. tools
Step "Checking installed tools"
$v = $null
try { $v = & py -3.12 --version; if ($LASTEXITCODE -ne 0) { $v = $null } } catch { }
if (-not $v) { Fail "Python 3.12 not found (3.13 will not do). Install it from python.org, then open a new PowerShell." }
Write-Host "   $v"

$psql = (Get-Command psql -ErrorAction SilentlyContinue).Source
if (-not $psql) { $psql = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName }
if (-not $psql) { Fail "PostgreSQL not found. Install PostgreSQL 16, then run this again." }
Write-Host "   PostgreSQL: $psql"

$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollama) { $ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe" }
if (-not (Test-Path $ollama)) { Fail "Ollama not found. Install it from ollama.com, then run this again." }
Write-Host "   Ollama: $ollama"

if (-not $SkipFrontend) {
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { Fail "Node.js not found. Install Node.js 20 or newer, or use -SkipFrontend." }
    Write-Host "   Node.js $(& node -v)"
}

# ---------------------------------------------------------------- 2. models
Step "AI models (first time: about 2.5 GB to download)"
foreach ($m in "nomic-embed-text", "llama3.2") {
    $list = & $ollama list | Out-String
    if ($LASTEXITCODE -ne 0) { Fail "Ollama is not running. Start it from the Start menu, then run this again." }
    if ($list -match "(?m)^$([regex]::Escape($m))(:latest)?\s") { Write-Host "   $m is already there"; continue }
    & $ollama pull $m
    if ($LASTEXITCODE -ne 0) { Fail "could not download $m." }
}

# ---------------------------------------------------------------- 3. python
Step "Python environment"
$venvPy = Join-Path $proj ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { & py -3.12 -m venv (Join-Path $proj ".venv"); if ($LASTEXITCODE -ne 0) { Fail "could not create .venv" } }
& $venvPy -m pip install -q -r (Join-Path $proj "backend\requirements-dev.txt")
if ($LASTEXITCODE -ne 0) { Fail "installing the Python packages failed (see above)." }
Write-Host "   packages installed"

# ---------------------------------------------------------------- 4. .env (stays on this PC, never committed)
Step ".env"
$envFile = Join-Path $proj ".env"
if (Test-Path $envFile) {
    Write-Host "   .env already exists, keeping it"
} else {
    $pg = $env:PGPASSWORD
    if (-not $pg) {
        $sec = Read-Host "PostgreSQL 'postgres' password (chosen when PostgreSQL was installed)" -AsSecureString
        $pg = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
    }
    $bytes = New-Object byte[] 36; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $jwt = ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
    $lines = [string[]]@(
        "HRAG_DATABASE_URL=postgresql://postgres:$([uri]::EscapeDataString($pg))@localhost:5432/$Database",
        "HRAG_JWT_SECRET=$jwt",
        "HRAG_ENV=dev",
        "HRAG_CHAT_MODEL=llama3.2"
    )
    [IO.File]::WriteAllLines($envFile, $lines)        # UTF-8 without a byte-order mark
    Write-Host "   .env written (not shown; it holds your database password)"
}

# ---------------------------------------------------------------- 5. databases
Step "Databases"
$line = Get-Content $envFile -Encoding UTF8 | Where-Object { $_ -match "^\s*HRAG_DATABASE_URL=" } | Select-Object -First 1
if ("$line" -notmatch "=\s*postgres(?:ql)?://([^:/]+):(.*)@([^@/:]+)(?::(\d+))?/([^?\s]+)") {
    Fail "HRAG_DATABASE_URL in .env is not of the form postgresql://user:password@host:port/name"
}
$pgUser = $Matches[1]; $pgPass = [uri]::UnescapeDataString($Matches[2]); $pgHost = $Matches[3]
$pgPort = if ($Matches[4]) { $Matches[4] } else { "5432" }
$dbName = $Matches[5]
if ($dbName -eq $TestDatabase) { Fail ".env points at the test database, which the tests wipe. Change HRAG_DATABASE_URL." }

$savedPgPassword = $env:PGPASSWORD
$env:PGPASSWORD = $pgPass
foreach ($name in $dbName, $TestDatabase) {
    $exists = & $psql -U $pgUser -h $pgHost -p $pgPort -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$name'"
    if ($LASTEXITCODE -ne 0) { $env:PGPASSWORD = $savedPgPassword; Fail "cannot connect to PostgreSQL. Wrong password? Delete .env and run this again." }
    if ("$exists".Trim() -eq "1") { Write-Host "   $name exists"; continue }
    & $psql -U $pgUser -h $pgHost -p $pgPort -d postgres -qc "CREATE DATABASE `"$name`""
    if ($LASTEXITCODE -ne 0) { $env:PGPASSWORD = $savedPgPassword; Fail "could not create the database $name." }
    Write-Host "   $name created"
}
$people = & $psql -U $pgUser -h $pgHost -p $pgPort -d $dbName -tAc "SELECT CASE WHEN to_regclass('public.users') IS NULL THEN 0 ELSE 1 END"
if ("$people".Trim() -eq "1") { $people = & $psql -U $pgUser -h $pgHost -p $pgPort -d $dbName -tAc "SELECT count(*) FROM users" } else { $people = "0" }
$env:PGPASSWORD = $savedPgPassword

Push-Location (Join-Path $proj "backend")
try {
    & $venvPy -m app.cli init-db
    if ($LASTEXITCODE -ne 0) { Fail "creating the tables failed (see above)." }

    # ------------------------------------------------------------ 6. data (only into an empty database)
    Step "Sample data"
    if ([int]"$people".Trim() -gt 0) {
        Write-Host "   the database already has accounts: nothing loaded, nothing changed"
    } else {
        if (-not $Password) {
            $sec = Read-Host "Choose one password for the sample accounts (8 characters or more)" -AsSecureString
            $Password = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
        }
        if ($Password.Length -lt 8) { Fail "the password needs 8 characters or more. Run the script again." }
        if ($Sample -eq "niart") {
            Write-Host "   loading the NIART sample institute (about 2 minutes)"
            & $venvPy -m app.cli import-org (Join-Path $proj "data\niart") --password $Password
        } else {
            & $venvPy -m app.cli create-hq --username hq --password $Password
        }
        if ($LASTEXITCODE -ne 0) { Fail "loading the data failed (see above). Is Ollama running?" }
    }
} finally { Pop-Location }

# ---------------------------------------------------------------- 7. desktop client
if (-not $SkipFrontend) {
    Step "Desktop client"
    Push-Location (Join-Path $proj "frontend")
    try {
        if (-not (Test-Path "node_modules")) {
            & npm.cmd ci
            if ($LASTEXITCODE -ne 0) { Fail "npm ci failed (see above)." }
        }
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { Fail "building the client failed (see above)." }
    } finally { Pop-Location }
}

Step "Done"
$signIn = if ($Sample -eq "niart") { "dg.niart (headquarters), head.cai.ml (department head), sci.cai.ml (scientist). More: docs\NIART_LOGINS.md" } else { "hq" }
Write-Host @"
1. Start the server:  start_backend.bat    (keep that window open)
2. Start the app:     start_frontend.bat   server address: http://localhost:8000
3. Sign in:           $signIn
Questions to try:     docs\NIART_TESTS.md
"@ -ForegroundColor Green
