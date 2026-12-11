<#
.SYNOPSIS
  Sets HRAG up on a PC with NO internet, from the project folder that DOWNLOAD.bat filled (offline_files).

.DESCRIPTION
  Installs only what is missing (Python, PostgreSQL, Node.js, Ollama), copies the AI models, makes the Python
  environment, writes .env, creates the database (or puts back a backup from the backups folder), creates the
  headquarters account, builds the .exe and offers to start HRAG. An existing .env and existing data are kept.
  It is run by INSTALL.bat. -CheckOnly only says what is there and changes nothing.
#>
param([switch]$CheckOnly, [switch]$NoBuild)
$ErrorActionPreference = "Stop"
$proj = Split-Path $PSScriptRoot -Parent
$off = Join-Path $proj "offline_files"
$installers = Join-Path $off "installers"
$wheels = Join-Path $off "wheels"
$modelSrc = Join-Path $off "ollama_models"
$modelDst = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "`nSTOP: $t" -ForegroundColor Red; exit 1 }
function Update-Path {      # a program installed a moment ago is not yet on this window's PATH
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Read-Secret($prompt) {
    $s = Read-Host $prompt -AsSecureString
    return [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}
function Find-Installer($pattern) {
    $f = Get-ChildItem $installers -Filter $pattern -ErrorAction SilentlyContinue | Where-Object { $_.Extension -ne ".ok" } | Select-Object -First 1
    if (-not $f) { Fail "installer $pattern is not in $installers. Run DOWNLOAD.bat on the internet PC and copy the whole folder again." }
    return $f.FullName
}
function Start-Installer($file, $arguments) {
    Write-Host "   starting $(Split-Path $file -Leaf) ..."
    if ($arguments) { $p = Start-Process $file -ArgumentList $arguments -PassThru } else { $p = Start-Process $file -PassThru }
    $p.WaitForExit()          # not -Wait: the Ollama installer leaves Ollama running
    Update-Path
}

function Find-Python {
    try { $exe = & py -3.12 -c "import sys,struct; print(sys.executable if struct.calcsize('P') == 8 else '')" 2>$null } catch { $exe = $null }
    if ($exe -and (Test-Path $exe)) { return $exe }
    $exe = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
    if (Test-Path $exe) { return $exe }
    return $null
}
function Find-Pg($name) {
    $f = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\$name.exe" -ErrorAction SilentlyContinue |
        Sort-Object { [int]($_.Directory.Parent.Name -replace "\D", "") } -Descending | Select-Object -First 1
    if ($f) { return $f.FullName }
    return (Get-Command "$name.exe" -ErrorAction SilentlyContinue).Source
}
function Test-Node {
    try { return ("$(& node.exe -v 2>$null)" -match "^v(20|22)\.") } catch { return $false }
}
function Find-Ollama {
    $c = (Get-Command ollama.exe -ErrorAction SilentlyContinue).Source
    if ($c) { return $c }
    $c = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $c) { return $c }
    return $null
}
function Test-OllamaOld($exe) {      # the newer models need a recent Ollama
    try { $text = (& $exe --version 2>&1 | Out-String) } catch { return $false }
    if ($text -match "(\d+\.\d+\.\d+)") { return ([version]$Matches[1] -lt [version]"0.40.21") }
    return $false
}
function Test-Model($model) {
    $name, $tag = $model -split ":", 2
    if (-not $tag) { $tag = "latest" }
    return (Test-Path (Join-Path $modelDst "manifests\registry.ollama.ai\library\$name\$tag"))
}

if (-not (Test-Path (Join-Path $proj "backend\app"))) { Fail "run INSTALL.bat from inside the HRAG project folder." }
Update-Path

if ($CheckOnly) {
    Step "Check only: nothing is changed"
    $rows = [ordered]@{
        "downloaded installers" = [bool](Get-ChildItem $installers -Filter *.ok -ErrorAction SilentlyContinue)
        "downloaded packages"   = [bool](Get-ChildItem $wheels -Filter *.whl -ErrorAction SilentlyContinue)
        "downloaded models"     = Test-Path (Join-Path $modelSrc "manifests")
        "Python 3.12 installed" = [bool](Find-Python)
        "PostgreSQL installed"  = [bool](Find-Pg "psql")
        "Node.js installed"     = Test-Node
        "Ollama installed"      = [bool](Find-Ollama)
        "settings (.env)"       = Test-Path (Join-Path $proj ".env")
    }
    foreach ($k in $rows.Keys) { Write-Host ("   {0,-24} {1}" -f $k, $(if ($rows[$k]) { "yes" } else { "no" })) }
    exit 0
}

if (-not (Get-ChildItem $wheels -Filter *.whl -ErrorAction SilentlyContinue)) {
    Fail "offline_files is empty. Run DOWNLOAD.bat on a PC with internet and copy the whole project folder here."
}

# ---------------------------------------------------------------- 1. programs
Step "Python 3.12"
if (-not (Find-Python)) { Start-Installer (Find-Installer "python-3.12*.exe") "/passive InstallAllUsers=0 PrependPath=1 Include_launcher=1" }
$python = Find-Python
if (-not $python) { Fail "Python 3.12 was not installed." }
Write-Host "   $python"

Step "PostgreSQL"
if (-not (Find-Pg "psql")) {
    Write-Host "   Keep the default folder and port 5432. WRITE DOWN the password you choose. Untick Stack Builder." -ForegroundColor Yellow
    Start-Installer (Find-Installer "postgresql-*.exe") $null
}
$psql = Find-Pg "psql"
if (-not $psql) { Fail "PostgreSQL was not installed." }
Write-Host "   $psql"

Step "Node.js"
if (-not (Test-Node)) { Start-Installer "msiexec.exe" "/i `"$(Find-Installer 'node-*.msi')`" /passive" }
if (-not (Test-Node)) { Fail "Node.js was not installed. If another version is installed, remove it and run INSTALL.bat again." }
Write-Host "   $(& node.exe -v)"

Step "Ollama"
$ollama = Find-Ollama
if (-not $ollama -or (Test-OllamaOld $ollama)) { Start-Installer (Find-Installer "OllamaSetup.exe") $null }
$ollama = Find-Ollama
if (-not $ollama) { Fail "Ollama was not installed." }
Write-Host "   $ollama"

# ---------------------------------------------------------------- 2. models
Step "AI models (several minutes)"
if (Test-Path $modelSrc) {
    New-Item -ItemType Directory -Force $modelDst | Out-Null
    robocopy $modelSrc $modelDst /E /XF *.part /NFL /NDL /NJH /NJS /NP | Out-Null      # files already there are skipped
    if ($LASTEXITCODE -ge 8) { Fail "the models could not be copied (is the disk full?)." }
}
foreach ($m in "nomic-embed-text", "llama3.2") {
    if (-not (Test-Model $m)) { Fail "model $m is missing. Run DOWNLOAD.bat again on the internet PC." }
}
try { Invoke-WebRequest "http://localhost:11434/api/tags" -UseBasicParsing -TimeoutSec 5 | Out-Null }
catch { Start-Process $ollama -ArgumentList "serve" -WindowStyle Hidden; Start-Sleep 5 }
try { & $ollama list } catch { Write-Warning "Ollama did not answer; open Ollama from the Start menu." }

# ---------------------------------------------------------------- 3. python environment
Step "Python environment"
$venvPy = Join-Path $proj ".venv\Scripts\python.exe"
$works = $false
if (Test-Path $venvPy) { try { & $venvPy -c "pass" 2>$null; $works = ($LASTEXITCODE -eq 0) } catch { } }
if (-not $works) {
    & $python -m venv --clear (Join-Path $proj ".venv")
    if ($LASTEXITCODE -ne 0) { Fail "could not create the Python environment." }
}
& $venvPy -m pip install --no-index --find-links $wheels -r (Join-Path $proj "backend\requirements.txt") -q --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Fail "the Python packages could not be installed." }
Write-Host "   ready"

# ---------------------------------------------------------------- 4. settings
Step "Settings (.env)"
$envFile = Join-Path $proj ".env"
$haveEnv = Test-Path $envFile
if ($haveEnv) {
    Write-Host "   .env exists: kept as it is"
    $line = Get-Content $envFile | Where-Object { $_ -match "^\s*HRAG_DATABASE_URL\s*=" } | Select-Object -First 1
    if (-not $line) { Fail ".env has no HRAG_DATABASE_URL." }
    $url = [Uri](($line -split "=", 2)[1].Trim())
    $pgUser, $pgPass = $url.UserInfo -split ":", 2
    $pgUser = [Uri]::UnescapeDataString($pgUser); $pgPass = [Uri]::UnescapeDataString("$pgPass")
    $pgHost = $url.Host; $pgPort = $url.Port; if ($pgPort -lt 0) { $pgPort = 5432 }
    $database = $url.AbsolutePath.Trim("/")
} else {
    $pgUser = "postgres"; $pgHost = "localhost"; $pgPort = 5432; $database = "hrag"
    $pgPass = Read-Secret "   PostgreSQL password (chosen when PostgreSQL was installed)"
}
$env:PGPASSWORD = $pgPass
$pg = @("-h", $pgHost, "-p", "$pgPort", "-U", $pgUser)
$exists = & $psql @pg -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$database'"
if ($LASTEXITCODE -ne 0) { Fail "cannot connect to PostgreSQL (wrong password, or its service is not running)." }
if (-not $haveEnv) {
    $bytes = New-Object byte[] 36; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $lines = @(
        "HRAG_DATABASE_URL=postgresql://postgres:$([uri]::EscapeDataString($pgPass))@localhost:5432/hrag",
        "HRAG_JWT_SECRET=$(($bytes | ForEach-Object { $_.ToString('x2') }) -join '')",
        "HRAG_ENV=dev"
    )
    $gpu = $null -ne (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue)
    if ($gpu -and (Test-Model "qwen3.5:9b")) {
        $lines += "HRAG_CHAT_MODEL=qwen3.5:9b", "HRAG_NUM_CTX=8192", "HRAG_DETAIL_TOKENS=1200"
    } else { $lines += "HRAG_CHAT_MODEL=llama3.2" }
    if (Test-Model "llava:7b") { $lines += "HRAG_VISION_MODEL=llava:7b" }
    [IO.File]::WriteAllLines($envFile, [string[]]$lines)      # UTF-8 without a byte-order mark
    Write-Host ("   written ({0}; it holds your database password and is not shown)" -f $(if ($gpu) { "graphics card found" } else { "no graphics card found" }))
}

# ---------------------------------------------------------------- 5. database
Step "Database"
if ("$exists".Trim() -ne "1") {
    & $psql @pg -d postgres -c "CREATE DATABASE $database" | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail "could not create the database." }
}
$tables = & $psql @pg -d $database -tAc "SELECT count(*) FROM information_schema.tables WHERE table_name='users'"
if ("$tables".Trim() -eq "0") {
    $dump = Get-ChildItem (Join-Path $proj "backups") -Filter *.dump -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($dump -and (Read-Host "   Put back the backup $($dump.Name) ($($dump.LastWriteTime))? (Y/n)") -ne "n") {
        & (Find-Pg "pg_restore") @pg -d $database --no-owner --exit-on-error $dump.FullName
        if ($LASTEXITCODE -ne 0) { Fail "the backup could not be put back (was it made with a newer PostgreSQL than this one?)." }
        Write-Host "   backup put back: accounts, documents and chats are as on the old PC"
    }
} else { Write-Host "   the database already has data: kept" }
Push-Location (Join-Path $proj "backend")
try {
    & $venvPy -m app.cli init-db
    if ($LASTEXITCODE -ne 0) { Fail "the tables could not be created (see above)." }
    $admins = & $psql @pg -d $database -tAc "SELECT count(*) FROM users WHERE role='hq'"
    if ("$admins".Trim() -eq "0") {
        do { $first = Read-Secret "   Choose a password for the headquarters account 'admin' (at least 8 characters)" } while ($first.Length -lt 8)
        & $venvPy -m app.cli create-hq --username admin --password $first
        if ($LASTEXITCODE -ne 0) { Fail "the account could not be created." }
    }
} finally { Pop-Location; Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }

# ---------------------------------------------------------------- 6. app
if (-not $NoBuild) {
    Step "Building the app (.exe)"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "build_client_exe.ps1")
    if ($LASTEXITCODE -ne 0) { Write-Warning "the .exe was not built. HRAG can still be started with start_frontend.bat; run BUILD_CLIENT.bat to try again." }
}

Step "Done"
Write-Host "   Server:  start_backend.bat   (leave its window open)"
Write-Host "   App:     frontend\release\HRAG Client Setup ...exe, or start_frontend.bat   (server address http://localhost:8000)"
Write-Host "   Other PCs: in an administrator PowerShell run scripts\allow_lan.ps1"
if ((Read-Host "`nStart HRAG now? (Y/n)") -ne "n") {
    Start-Process (Join-Path $proj "start_backend.bat") -WorkingDirectory $proj
    for ($i = 0; $i -lt 60; $i++) {
        try { Invoke-WebRequest "http://localhost:8000/health" -UseBasicParsing -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 2 }
    }
    $app = Get-ChildItem (Join-Path $proj "frontend\release") -Filter "HRAG Client Portable*.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($app) { Start-Process $app.FullName } else { Start-Process (Join-Path $proj "start_frontend.bat") -WorkingDirectory $proj }
}
