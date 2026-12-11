<#
.SYNOPSIS
  Run on a PC that HAS internet: checks what HRAG needs and downloads ALL of it into the project folder.

.DESCRIPTION
  You bring only the code (and demo PDFs) to this PC. This script adds:
    offline_files\installers\     Python 3.12, PostgreSQL 16, Ollama, Node.js 20 installers
    offline_files\wheels\         the Python packages
    offline_files\ollama_models\  the AI models (from Ollama's registry, checksum verified; Ollama need not be installed)
    offline_files\electron_cache\ the tools that build the .exe
    frontend\node_modules, dist\  the desktop client's packages and build
    frontend\release\             the "HRAG Client" .exe files
  Nothing has to be installed on this PC: if Python or Node.js are missing, portable copies are used from %TEMP%.
  It is safe to run again: finished files are skipped and broken downloads resume.
  About 20 GB is downloaded with the default models (34 GB with -WithGptOss). DOWNLOAD.bat runs this.

      powershell -ExecutionPolicy Bypass -File scripts\download_requirements.ps1 -CheckOnly   (only look, download nothing)
      powershell -ExecutionPolicy Bypass -File scripts\download_requirements.ps1 -Zip         (download, then zip it all)

  Afterwards take the zip to the offline PC, unzip, and run scripts\setup_offline.ps1 there.
#>
param(
    [switch]$CheckOnly,
    [switch]$Zip,
    [switch]$SkipFrontend,
    [switch]$WithGptOss,
    [string[]]$Models = @("nomic-embed-text", "llama3.2", "llava:7b", "qwen3.5:9b", "qwen3.5:4b"),
    [string]$NpmRegistry = "https://registry.npmjs.org/"
)
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$proj = Split-Path $PSScriptRoot -Parent
$off = Join-Path $proj "offline_files"
$installers = Join-Path $off "installers"
$wheels = Join-Path $off "wheels"
$modelDir = Join-Path $off "ollama_models"
$tools = Join-Path $env:TEMP "hrag_tools"          # portable Python / Node used only for downloading; not shipped
$front = Join-Path $proj "frontend"
$modelNames = @($Models)
if ($WithGptOss) { $modelNames += "gpt-oss:20b" }
$pythonPkg = "https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg"
$nodeZip = "https://nodejs.org/dist/v20.20.0/node-v20.20.0-win-x64.zip"
$results = New-Object System.Collections.ArrayList

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Add-Result($item, $state, $detail) { [void]$results.Add([pscustomobject]@{ Item = $item; State = $state; Detail = $detail }) }

function Test-Url($url) {
    $code = & curl.exe -sIL --max-time 40 -o NUL -w "%{http_code}" $url
    return ("$code" -eq "200")
}

function Save-Url($url, $dest) {
    & curl.exe -L --fail --retry 5 --retry-delay 5 -C - -o $dest $url      # -C - resumes a partial download
    if ($LASTEXITCODE -ne 0) {
        if (Test-Path $dest) { Remove-Item $dest -Force }
        & curl.exe -L --fail --retry 5 --retry-delay 5 -o $dest $url
        if ($LASTEXITCODE -ne 0) { throw "download failed (curl $LASTEXITCODE): $url" }
    }
}

function Test-Blob($path, $size, $hex) {
    if (-not (Test-Path $path)) { return $false }
    if ((Get-Item $path).Length -ne $size) { return $false }
    return ((Get-FileHash $path -Algorithm SHA256).Hash.ToLower() -eq $hex)
}

function Split-Model($model) {            # "llava:7b" -> llava, 7b ; no tag means latest
    $name, $tag = $model -split ":", 2
    if (-not $tag) { $tag = "latest" }
    return $name, $tag
}

function Test-ModelComplete($model) {
    $name, $tag = Split-Model $model
    $mf = Join-Path $modelDir "manifests\registry.ollama.ai\library\$name\$tag"
    if (-not (Test-Path $mf)) { return $false }
    $j = Get-Content $mf -Raw | ConvertFrom-Json
    foreach ($layer in @($j.config) + @($j.layers)) {
        $blob = Join-Path $modelDir ("blobs\sha256-" + $layer.digest.Substring(7))
        if (-not (Test-Path $blob) -or (Get-Item $blob).Length -ne $layer.size) { return $false }
    }
    return $true
}

function Save-Model($model) {
    $name, $tag = Split-Model $model
    $dir = Join-Path $modelDir "manifests\registry.ollama.ai\library\$name"
    New-Item -ItemType Directory -Force $dir, (Join-Path $modelDir "blobs") | Out-Null
    $base = "https://registry.ollama.ai/v2/library/$name"
    $part = Join-Path $dir "$tag.part"
    & curl.exe -sS -L --fail --retry 5 -H "Accept: application/vnd.docker.distribution.manifest.v2+json" -o $part "$base/manifests/$tag"
    if ($LASTEXITCODE -ne 0) { throw "could not read the model list for $name" }
    $j = Get-Content $part -Raw | ConvertFrom-Json
    foreach ($layer in @($j.config) + @($j.layers)) {
        $hex = $layer.digest.Substring(7)
        $blob = Join-Path $modelDir "blobs\sha256-$hex"
        if (Test-Blob $blob $layer.size $hex) { continue }
        if ((Test-Path $blob) -and (Get-Item $blob).Length -ge $layer.size) { Remove-Item $blob -Force }
        Write-Host ("   {0}: downloading {1:N0} MB" -f $name, ($layer.size / 1MB))
        Save-Url "$base/blobs/$($layer.digest)" $blob
        if (-not (Test-Blob $blob $layer.size $hex)) { Remove-Item $blob -Force; throw "checksum mismatch in $name; run the script again" }
    }
    Move-Item $part (Join-Path $dir $tag) -Force     # written last, so a half-finished model never looks complete
}

function Get-Python {
    $exe = $null
    try { $exe = & py -3.12 -c "import sys,struct; print(sys.executable if struct.calcsize('P') == 8 else '')" } catch { }
    if ($exe -and (Test-Path $exe)) { return $exe }
    $dir = Join-Path $tools "python"
    $exe = Join-Path $dir "tools\python.exe"
    if (-not (Test-Path $exe)) {
        Write-Host "   Python 3.12 is not installed here: using a portable copy (nothing gets installed)"
        New-Item -ItemType Directory -Force $tools | Out-Null
        $pkg = Join-Path $tools "python-3.12.10.zip"
        Save-Url $pythonPkg $pkg
        Expand-Archive $pkg $dir -Force
    }
    & $exe -m ensurepip --default-pip | Out-Null
    return $exe
}

function Get-NodeDir {
    $v = $null
    try { $v = & node -v } catch { }
    if ("$v" -match "^v(20|22)\.") { return (Split-Path (Get-Command node).Source) }
    $dir = Join-Path $tools "node-v20.20.0-win-x64"
    if (-not (Test-Path (Join-Path $dir "node.exe"))) {
        Write-Host "   Node.js 20 is not installed here: using a portable copy (nothing gets installed)"
        New-Item -ItemType Directory -Force $tools | Out-Null
        $pkg = Join-Path $tools "node-portable.zip"
        Save-Url $nodeZip $pkg
        Expand-Archive $pkg $tools -Force
    }
    return $dir
}

# ---------------------------------------------------------------- 0. checks
Step "Checking this PC"
if (-not (Test-Path (Join-Path $proj "backend\app"))) { Write-Host "STOP: run this from the scripts folder inside the HRAG project." -ForegroundColor Red; exit 1 }
if (-not (Get-Command curl.exe -ErrorAction SilentlyContinue)) { Write-Host "STOP: curl.exe is missing (Windows 10 1803 or newer has it)." -ForegroundColor Red; exit 1 }
$free = (Get-Item $proj).PSDrive.Free
Write-Host ("   project: {0}" -f $proj)
Write-Host ("   free disk space: {0:N1} GB" -f ($free / 1GB))
if ($free -lt 25GB -and -not $CheckOnly) { Write-Warning "less than 25 GB free; the downloads may not fit." }
if (Test-Path (Join-Path $proj "data\drdo\org.json")) { Add-Result "organisation and test files" "OK" "data\drdo" }
else { Add-Result "organisation and test files" "MISSING" "data\drdo; download the whole project again" }
if (-not (Test-Url "https://pypi.org/simple/fastapi/")) { Write-Warning "pypi.org did not answer. Check the internet connection or proxy." }

# ---------------------------------------------------------------- 1. installers
Step "Installers (Python, PostgreSQL, Ollama, Node.js)"
try {
    $fetch = Join-Path $PSScriptRoot "fetch_installers.ps1"
    if ($CheckOnly) { & $fetch -All -Out $installers -CheckOnly } else { & $fetch -All -Out $installers }
    $have = @(Get-ChildItem $installers -Filter *.ok -ErrorAction SilentlyContinue).Count      # one marker per complete file
    if ($have -ge 4) { Add-Result "installers" "OK" "$have files" } else { Add-Result "installers" "TO DOWNLOAD" "$have of 4 present" }
} catch { Add-Result "installers" "FAILED" $_.Exception.Message }

# ---------------------------------------------------------------- 2. python packages
Step "Python packages"
try {
    $count = @(Get-ChildItem $wheels -Filter *.whl -ErrorAction SilentlyContinue).Count
    if ($CheckOnly) {
        if ($count -gt 0) { Add-Result "python packages" "PRESENT" "$count wheel files" } else { Add-Result "python packages" "TO DOWNLOAD" "about 25 MB" }
    } else {
        $py = Get-Python
        & $py -m pip download -r (Join-Path $proj "backend\requirements.txt") -d $wheels --only-binary=:all: -q
        if ($LASTEXITCODE -ne 0) { throw "pip download failed" }
        Add-Result "python packages" "OK" ("{0} wheel files" -f @(Get-ChildItem $wheels -Filter *.whl).Count)
    }
} catch { Add-Result "python packages" "FAILED" $_.Exception.Message }

# ---------------------------------------------------------------- 3. AI models
Step "AI models"
foreach ($name in $modelNames) {
    try {
        if (Test-ModelComplete $name) { Write-Host "   $name already downloaded"; Add-Result "model $name" "OK" "present"; continue }
        if ($CheckOnly) {
            $m, $t = Split-Model $name
            if (Test-Url "https://registry.ollama.ai/v2/library/$m/manifests/$t") { Add-Result "model $name" "TO DOWNLOAD" "source reachable" }
            else { Add-Result "model $name" "UNREACHABLE" "registry.ollama.ai did not answer" }
            continue
        }
        Save-Model $name
        Add-Result "model $name" "OK" "downloaded and verified"
    } catch { Add-Result "model $name" "FAILED" $_.Exception.Message }
}

# ---------------------------------------------------------------- 4. desktop client
if (-not $SkipFrontend) {
    Step "Desktop client (packages, packaging tools, .exe)"
    $build = Join-Path $PSScriptRoot "build_client_exe.ps1"
    if ($CheckOnly) { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $build -CheckOnly }
    else { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $build -NpmRegistry $NpmRegistry }
    if ($LASTEXITCODE -eq 0) { Add-Result "client" "OK" "packages, packaging tools and .exe" }
    elseif ($CheckOnly) { Add-Result "client" "TO DOWNLOAD" "about 800 MB (needs registry.npmjs.org and github.com)" }
    else { Add-Result "client" "FAILED" "see the message above" }
}

# ---------------------------------------------------------------- summary
Step "Summary"
$results | Format-Table -AutoSize -Wrap | Out-String | Write-Host
$bad = @($results | Where-Object { $_.State -in "FAILED", "MISSING", "UNREACHABLE" })
if ($CheckOnly) { Write-Host "Check only: nothing was downloaded. Run again without -CheckOnly to download." ; exit 0 }
if ($bad.Count -gt 0) { Write-Host "Some items failed. Fix the cause and run the script again (finished downloads are kept)." -ForegroundColor Red; exit 1 }

if ($Zip) {
    Step "Zipping the project folder (several minutes)"
    $parent = Split-Path $proj -Parent
    $zipPath = Join-Path $parent "HRAG_ready.zip"
    if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
    & "$env:SystemRoot\System32\tar.exe" -a -c -f $zipPath --exclude ".env" --exclude ".git" --exclude ".venv" -C $parent (Split-Path $proj -Leaf)
    if ($LASTEXITCODE -ne 0) { Write-Host "zip failed; right-click the project folder and compress it instead." -ForegroundColor Red; exit 1 }
    Write-Host ("   {0}  ({1:N2} GB)" -f $zipPath, ((Get-Item $zipPath).Length / 1GB)) -ForegroundColor Green
}
Write-Host "`nAll downloaded." -ForegroundColor Green
Write-Host "Copy the WHOLE project folder ($proj) to a drive formatted NTFS or exFAT (not FAT32)."
Write-Host "On the offline PC copy it to the disk, then double-click INSTALL.bat in it."
