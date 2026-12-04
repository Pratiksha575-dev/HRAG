<#
.SYNOPSIS
  Builds the HRAG desktop app as Windows .exe files, on the PC where you run it, with or without internet.

.DESCRIPTION
  Produces, in frontend\release:
      HRAG Client Setup <version>.exe       installer
      HRAG Client Portable <version>.exe    runs without installing (just double-click)
  The app holds no data: on first start it asks for the server address, e.g. http://192.168.1.20:8000
  Nothing gets installed on this PC.

  What is needed, and where it is looked for:
      Node.js 20 or 22    installed, or offline_files\node\node.exe (from the build kit), or downloaded
      client packages     frontend\node_modules, or downloaded (about 600 MB)
      packaging tools     offline_files\electron_cache\builder, or downloaded
  On a PC with internet the script fetches whatever is missing. On a PC without internet, bring the build kit made
  with scripts\make_build_kit.ps1 and give its path with -Kit (once is enough; it stays in the project folder).

      powershell -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1
      powershell -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1 -Kit "E:\HRAG_build_kit.zip"
      powershell -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1 -CheckOnly     (only say what is missing)
      powershell -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1 -Zip           (also make HRAG_for_offline.zip)
#>
param(
    [string]$Kit,
    [switch]$CheckOnly,
    [switch]$Zip,
    [string]$NpmRegistry = "https://registry.npmjs.org/"
)
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$proj = Split-Path $PSScriptRoot -Parent
$front = Join-Path $proj "frontend"
$release = Join-Path $front "release"
$cache = Join-Path $proj "offline_files\electron_cache"
$kitNode = Join-Path $proj "offline_files\node\node.exe"
$tools = Join-Path $env:TEMP "hrag_tools"
$portable = Join-Path $tools "node-v20.20.0-win-x64"
$nodeZip = "https://nodejs.org/dist/v20.20.0/node-v20.20.0-win-x64.zip"

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "`nSTOP: $t" -ForegroundColor Red; exit 1 }
$needKit = "No internet here? On the PC where HRAG was built before, run scripts\make_build_kit.ps1, bring the zip and run this script with  -Kit <path to the zip>"

function Test-Node($exe) {
    if (-not $exe -or -not (Test-Path $exe)) { return $false }
    try { return ("$(& $exe -v)" -match "^v(20|22)\.") } catch { return $false }
}

function Get-PortableNode {
    if (-not (Test-Path (Join-Path $portable "node.exe"))) {
        Write-Host "   downloading a portable copy of Node.js (nothing gets installed)"
        New-Item -ItemType Directory -Force $tools | Out-Null
        $pkg = Join-Path $tools "node-portable.zip"
        & curl.exe -L --fail --retry 2 --connect-timeout 20 -o $pkg $nodeZip
        if ($LASTEXITCODE -ne 0) { Fail "Node.js is missing and could not be downloaded. $needKit" }
        Expand-Archive $pkg $tools -Force
    }
    return (Join-Path $portable "node.exe")
}

if (-not (Test-Path (Join-Path $front "package.json"))) { Fail "run this from the scripts folder inside the HRAG project." }
$version = (Get-Content (Join-Path $front "package.json") -Raw | ConvertFrom-Json).version
Write-Host "HRAG client version $version"

if ($Kit) {
    Step "Unpacking the build kit"
    if (-not (Test-Path -LiteralPath $Kit)) { Fail "no file at $Kit" }
    Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $Kit).Path)
    $count = 0
    try {
        foreach ($entry in $archive.Entries) {
            # only the three places a build kit fills are ever written
            if ($entry.FullName -notmatch '^HRAG_project/((offline_files/(electron_cache|node)|frontend/node_modules)/.+)$') { continue }
            $relative = $Matches[1]
            if ($relative -match '(^|/)\.\.(/|$)' -or $relative.EndsWith("/")) { continue }
            $target = Join-Path $proj ($relative -replace '/', '\')
            New-Item -ItemType Directory -Force (Split-Path $target -Parent) | Out-Null
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
            $count++
        }
    } finally { $archive.Dispose() }
    if ($count -eq 0) { Fail "that zip is not a HRAG build kit." }
    Write-Host "   $count files placed in the project folder"
}

Step "Node.js"
$node = $null
$found = Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -First 1
if ($found -and (Test-Node $found.Source)) { $node = $found.Source }
elseif (Test-Node $kitNode) { $node = $kitNode }
elseif (Test-Node (Join-Path $portable "node.exe")) { $node = Join-Path $portable "node.exe" }
elseif (-not $CheckOnly) { $node = Get-PortableNode }
if ($node) {
    $env:Path = "$(Split-Path $node);$env:Path"
    Write-Host "   using $(& $node -v) from $node"
} else { Write-Host "   MISSING (would be downloaded)" -ForegroundColor Yellow }

Step "Packaging tools kept inside the project"
New-Item -ItemType Directory -Force (Join-Path $cache "electron"), (Join-Path $cache "builder") | Out-Null
# if this PC already built it before, reuse what it downloaded then
$known = @{ "electron" = (Join-Path $env:LOCALAPPDATA "electron\Cache"); "builder" = (Join-Path $env:LOCALAPPDATA "electron-builder\Cache") }
foreach ($name in $known.Keys) {
    $target = Join-Path $cache $name
    if (-not (Get-ChildItem $target -ErrorAction SilentlyContinue) -and (Test-Path $known[$name])) {
        Write-Host "   copying the $name cache from this PC"
        Copy-Item (Join-Path $known[$name] "*") $target -Recurse -Force -ErrorAction SilentlyContinue
    }
}
$missingTools = @("nsis", "winCodeSign" | Where-Object { -not (Get-ChildItem (Join-Path $cache "builder\$_") -ErrorAction SilentlyContinue) })
if ($missingTools) { Write-Host "   MISSING: $($missingTools -join ', ') (needs internet or the build kit)" -ForegroundColor Yellow }
else { Write-Host "   present" }
$env:ELECTRON_CACHE = Join-Path $cache "electron"
$env:electron_config_cache = $env:ELECTRON_CACHE
$env:ELECTRON_BUILDER_CACHE = Join-Path $cache "builder"
$env:CSC_IDENTITY_AUTO_DISCOVERY = "false"          # the exe is not code-signed

Step "Client packages"
$parts = "node_modules\electron\dist\electron.exe", "node_modules\electron-builder\cli.js", "node_modules\vite\bin\vite.js", "node_modules\typescript\bin\tsc"
$missingParts = @($parts | Where-Object { -not (Test-Path (Join-Path $front $_)) })
if ($missingParts) { Write-Host "   MISSING: $($missingParts -join ', ')" -ForegroundColor Yellow }
else { Write-Host "   present" }

if ($CheckOnly) {
    if ($node -and -not $missingTools -and -not $missingParts) { Write-Host "`nReady: this PC can build the .exe without internet." -ForegroundColor Green; exit 0 }
    Write-Host "`nNot ready for a build without internet. $needKit" -ForegroundColor Yellow
    exit 1
}

Push-Location $front
try {
    if ($missingParts) {
        Write-Host "   downloading (needs internet; about 600 MB, several minutes)"
        $npm = Join-Path (Split-Path $node) "npm.cmd"
        if (-not (Test-Path $npm)) {
            $node = Get-PortableNode
            $env:Path = "$(Split-Path $node);$env:Path"
            $npm = Join-Path (Split-Path $node) "npm.cmd"
        }
        & $npm ci --registry $NpmRegistry --replace-registry-host=always --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { Fail "the client packages could not be downloaded. $needKit (make the kit with -WithPackages)" }
    }

    Step "Building the screens"
    & $node node_modules\typescript\bin\tsc --noEmit
    if ($LASTEXITCODE -ne 0) { Fail "the screens did not pass the type check (see the error above)." }
    & $node node_modules\vite\bin\vite.js build
    if ($LASTEXITCODE -ne 0) { Fail "the screens did not build (see the error above)." }

    Step "Building the .exe files (a few minutes)"
    # electronDist: pack the Electron already in node_modules instead of fetching it again
    & $node node_modules\electron-builder\cli.js --win nsis portable --publish never "--config.electronDist=node_modules/electron/dist"
    if ($LASTEXITCODE -ne 0) {
        Fail "the .exe was not built. If the message above mentions 'symbolic link', open PowerShell with 'Run as administrator' and run this script again. If it tried to download something: $needKit"
    }
    $unpacked = Join-Path $release "win-unpacked"
    if (Test-Path $unpacked) { Remove-Item $unpacked -Recurse -Force -ErrorAction SilentlyContinue }
} finally { Pop-Location }

$made = @(Get-ChildItem $release -Filter "*$version.exe")
if ($made.Count -lt 2) { Fail "expected two .exe files of version $version in $release" }
# older versions are removed only now that the new ones exist
Get-ChildItem $release -Filter "HRAG Client*.exe*" | Where-Object { $_.Name -notlike "* $version.exe*" } | Remove-Item -Force -ErrorAction SilentlyContinue
Step "Built"
$made | ForEach-Object { Write-Host ("   {0}   ({1:N0} MB)" -f $_.FullName, ($_.Length / 1MB)) -ForegroundColor Green }
Write-Host "`nCopy the Portable .exe to any PC on the same network and double-click it. It asks for the server address"
Write-Host "(on the server, scripts\allow_lan.ps1 run as administrator prints it)."

if ($Zip) {
    Step "Zipping what the offline PC needs (code, built screens and the .exe files)"
    $parent = Split-Path $proj -Parent
    $zipPath = Join-Path $parent "HRAG_for_offline.zip"
    if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
    & "$env:SystemRoot\System32\tar.exe" -a -c -f $zipPath --exclude ".env" --exclude ".git" --exclude ".venv" --exclude "node_modules" --exclude "offline_files" --exclude "backups" --exclude "__pycache__" --exclude "data/raw" --exclude "data/processed" -C $parent (Split-Path $proj -Leaf)
    if ($LASTEXITCODE -ne 0) { Fail "zip failed; right-click the project folder and compress it instead (leave out node_modules and offline_files)." }
    Write-Host ("   {0}   ({1:N0} MB)" -f $zipPath, ((Get-Item $zipPath).Length / 1MB)) -ForegroundColor Green
}
