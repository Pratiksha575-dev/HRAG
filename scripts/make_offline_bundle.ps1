<#
.SYNOPSIS
  Build a self-contained folder (and optional .zip) to carry HRAG to a PC that has NO internet.

.DESCRIPTION
  Run this ON THIS PC (the one with internet and a working HRAG). It collects:
    HRAG_project\      the code, the 44 demo PDFs, docs (NOT .env, .venv, node_modules, git history)
    wheels\            every Python package HRAG needs (installed offline later with pip --no-index)
    ollama_models\     ONLY the models you list (default: nomic-embed-text and llama3.2, about 2.3 GB)
    installers\        optional: the Python / PostgreSQL / Ollama installers you put in -InstallerDir
    HRAG Client Setup.exe   the desktop app installer (if built)
    setup_offline.ps1  the script to run on the office PC
  The target PC must be 64-bit Windows 10/11 with Python 3.12 (same minor version as this PC's .venv).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\make_offline_bundle.ps1 -InstallerDir D:\installers -Zip
#>
param(
    [string]$Out = (Join-Path $env:USERPROFILE "Desktop\HRAG_offline"),
    [string[]]$Models = @("nomic-embed-text:latest", "llama3.2:latest"),
    [string]$InstallerDir = "",
    [switch]$Zip,
    [switch]$WithNodeFrontend,     # also bring frontend node_modules + dist so start_frontend.bat works offline (needs Node.js 20 there)
    [switch]$NoModels              # leave the AI models out (the other PC already has them): about 100 MB instead of 2.4 GB
)
$ErrorActionPreference = "Stop"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$py = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Cannot find $py. Run this from the project that has a working .venv (Python 3.12)." }
if (Test-Path $Out) { throw "'$Out' already exists. Delete it or choose another -Out so old files do not get mixed in." }

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }

New-Item -ItemType Directory -Force $Out | Out-Null

# ---------------------------------------------------------------- 1. project files
Step "Copying the project (no .env, .venv, node_modules, git history, raw datasets)"
$dst = Join-Path $Out "HRAG_project"
$skipDirs = @(".git", ".venv", "node_modules", "__pycache__", "dist", "release", "raw", "processed", ".claude", "win-unpacked")
robocopy $repo $dst /E /XD $skipDirs /XF ".env" "*.pyc" /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE)" }
if (Test-Path (Join-Path $dst ".env")) { throw "refusing to bundle .env" }
$pdfs = (Get-ChildItem (Join-Path $dst "data\demo_files") -Recurse -Filter *.pdf -ErrorAction SilentlyContinue).Count
Write-Host "   project copied ($pdfs demo PDFs)"

if ($WithNodeFrontend) {
    Step "Adding frontend node_modules and dist (about 600 MB) so start_frontend.bat works offline"
    foreach ($sub in "node_modules", "dist") {
        $s = Join-Path $repo "frontend\$sub"
        if (-not (Test-Path $s)) { Write-Warning "frontend\$sub not found here; run 'npm install' / 'npm run build' in frontend\ first"; continue }
        robocopy $s (Join-Path $dst "frontend\$sub") /E /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "robocopy failed for frontend\$sub ($LASTEXITCODE)" }
    }
    Write-Host "   done. On the offline PC install Node.js 20, then run HRAG_project\start_frontend.bat"
}

# ---------------------------------------------------------------- 2. client installer
Step "Desktop app installer"
$exe = Get-ChildItem (Join-Path $repo "frontend\release") -Filter "HRAG Client Setup*.exe" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($exe) {
    Copy-Item $exe.FullName (Join-Path $Out "HRAG Client Setup.exe")
    Write-Host ("   {0} ({1:N0} MB, built {2})" -f $exe.Name, ($exe.Length / 1MB), $exe.LastWriteTime)
    Write-Host "   (rebuild it with 'npm run dist' in frontend\ first if you changed the UI since)"
} else {
    Write-Warning "No installer found. Run 'npm run dist' in frontend\ and re-run, or use start_frontend.bat on a PC that has Node."
}

# ---------------------------------------------------------------- 3. python wheels
Step "Downloading Python packages (needs internet, this PC only)"
$wheels = Join-Path $Out "wheels"
& $py -m pip download -r (Join-Path $repo "backend\requirements.txt") -d $wheels --only-binary=:all: -q
if ($LASTEXITCODE -ne 0) { throw "pip download failed" }
$wc = (Get-ChildItem $wheels).Count
Write-Host ("   {0} wheel files, {1:N0} MB" -f $wc, ((Get-ChildItem $wheels | Measure-Object Length -Sum).Sum / 1MB))

# ---------------------------------------------------------------- 4. ollama models (only the ones asked for)
if ($NoModels) {
    Step "AI models left out (-NoModels): the other PC must already have $($Models -join ', ')"
    $Models = @()
} else {
    Step "Copying Ollama models: $($Models -join ', ')"
}
$src = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }
if (-not (Test-Path $src)) { throw "Ollama models folder not found: $src" }
$omDst = Join-Path $Out "ollama_models"
foreach ($m in $Models) {
    $parts = $m.Split(":"); $name = $parts[0]; $tag = if ($parts.Count -gt 1) { $parts[1] } else { "latest" }
    $mf = Join-Path $src "manifests\registry.ollama.ai\library\$name\$tag"
    if (-not (Test-Path $mf)) { throw "Model '$m' is not installed here (looked for $mf). Run: ollama pull $m" }
    $rel = $mf.Substring($src.Length).TrimStart("\")
    $target = Join-Path $omDst $rel
    New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
    Copy-Item $mf $target -Force
    $json = Get-Content $mf -Raw | ConvertFrom-Json
    $digests = @($json.config.digest) + @($json.layers | ForEach-Object { $_.digest })
    New-Item -ItemType Directory -Force (Join-Path $omDst "blobs") | Out-Null
    $size = 0
    foreach ($d in $digests) {
        $f = "sha256-" + $d.Substring(7)
        $blob = Join-Path $src "blobs\$f"
        if (-not (Test-Path $blob)) { throw "Missing blob $f for $m" }
        Copy-Item $blob (Join-Path $omDst "blobs\$f") -Force
        $size += (Get-Item $blob).Length
    }
    Write-Host ("   {0}: {1:N2} GB" -f $m, ($size / 1GB))
}

# ---------------------------------------------------------------- 5. installers + setup script
Step "Installers and setup script"
if ($InstallerDir -and (Test-Path $InstallerDir)) {
    New-Item -ItemType Directory -Force (Join-Path $Out "installers") | Out-Null
    Copy-Item (Join-Path $InstallerDir "*") (Join-Path $Out "installers") -Recurse
    Write-Host "   copied installers from $InstallerDir"
} else {
    Write-Warning "No -InstallerDir given: download the Python 3.12, PostgreSQL 16 and Ollama installers yourself and put them in $Out\installers (or make sure the office PC already has them)."
}
Copy-Item (Join-Path $PSScriptRoot "setup_offline.ps1") (Join-Path $Out "setup_offline.ps1")
Copy-Item (Join-Path $PSScriptRoot "fetch_installers.ps1") (Join-Path $Out "fetch_installers.ps1")
@"
HRAG offline bundle
===================
1. Copy this whole folder to the office PC (for example D:\HRAG_offline).
2. Install, in this order, from the installers folder if they are not installed yet:
     Python 3.12 (tick "Add python.exe to PATH"), PostgreSQL 16 (remember the postgres password), Ollama.
3. Open PowerShell in this folder and run:
     powershell -ExecutionPolicy Bypass -File .\setup_offline.ps1
4. Start the server:  HRAG_project\start_backend.bat
5. Install the desktop app:  "HRAG Client Setup.exe"   (server address: http://localhost:8000)
   OR, if this bundle has HRAG_project\frontend\node_modules: install Node.js 20 (installers folder, see below) and run
   HRAG_project\start_frontend.bat
6. Demo logins and the demo script: HRAG_project\docs\DEMO.md

Need Node.js (or Python / PostgreSQL / Ollama installers) and have no internet here?
On a PC WITH internet run:  powershell -ExecutionPolicy Bypass -File .\fetch_installers.ps1   (add -All for everything)
It saves them in the installers folder; copy that folder to this PC with a USB drive.
"@ | Set-Content (Join-Path $Out "START_HERE.txt") -Encoding UTF8

# ---------------------------------------------------------------- 6. optional zip
$total = (Get-ChildItem $Out -Recurse -File | Measure-Object Length -Sum).Sum
Write-Host ("`nBundle folder: {0}  ({1:N2} GB)" -f $Out, ($total / 1GB)) -ForegroundColor Green
if ($Zip) {
    Step "Creating zip (can take a few minutes)"
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zipPath = "$Out.zip"
    if (Test-Path $zipPath) { Remove-Item $zipPath }
    [System.IO.Compression.ZipFile]::CreateFromDirectory($Out, $zipPath, [System.IO.Compression.CompressionLevel]::Fastest, $false)
    Write-Host ("Zip: {0}  ({1:N2} GB)" -f $zipPath, ((Get-Item $zipPath).Length / 1GB)) -ForegroundColor Green
    Write-Host "Use an NTFS or exFAT USB drive: FAT32 cannot hold files over 4 GB."
}
