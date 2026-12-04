<#
.SYNOPSIS
  Packs the tools needed to build the HRAG .exe on a PC without internet.

.DESCRIPTION
  Run once on a PC that has built the .exe before (for example the development laptop). The zip holds Node.js
  (node.exe only) and the packaging tools; with -WithPackages also frontend\node_modules, for a PC that has none.
  It holds no data, no passwords and no .env.

      powershell -ExecutionPolicy Bypass -File scripts\make_build_kit.ps1
      powershell -ExecutionPolicy Bypass -File scripts\make_build_kit.ps1 -WithPackages

  On the other PC:
      powershell -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1 -Kit "E:\HRAG_build_kit.zip"
#>
param(
    [string]$Out = (Join-Path ([Environment]::GetFolderPath("Desktop")) "HRAG_build_kit.zip"),
    [switch]$WithPackages
)
$ErrorActionPreference = "Stop"
$proj = Split-Path $PSScriptRoot -Parent
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem

function Fail($t) { Write-Host "`nSTOP: $t" -ForegroundColor Red; exit 1 }

$builder = Join-Path $proj "offline_files\electron_cache\builder"
foreach ($name in "nsis", "winCodeSign") {
    if (-not (Get-ChildItem (Join-Path $builder $name) -ErrorAction SilentlyContinue)) {
        Fail "the packaging tools are not here yet. Build the .exe once on this PC (scripts\build_client_exe.ps1), then run this again."
    }
}
$node = (Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $node) { $node = Join-Path $proj "offline_files\node\node.exe" }
if (-not (Test-Path $node) -or "$(& $node -v)" -notmatch "^v(20|22)\.") { Fail "Node.js 20 or 22 was not found on this PC." }
$modules = Join-Path $proj "frontend\node_modules"
if ($WithPackages -and -not (Test-Path (Join-Path $modules "electron\dist\electron.exe"))) { Fail "frontend\node_modules is not complete on this PC." }

$files = New-Object System.Collections.Generic.List[object]
$files.Add(@($node, "HRAG_project/offline_files/node/node.exe"))
$folders = @(, @($builder, "HRAG_project/offline_files/electron_cache/builder"))
if ($WithPackages) { $folders += , @($modules, "HRAG_project/frontend/node_modules") }
foreach ($pair in $folders) {
    $root = $pair[0]
    foreach ($f in Get-ChildItem -LiteralPath $root -Recurse -File -Force) {
        $files.Add(@($f.FullName, ($pair[1] + $f.FullName.Substring($root.Length).Replace('\', '/'))))
    }
}

Write-Host "packing $($files.Count) files ..."
if (Test-Path $Out) { Remove-Item $Out -Force }
$zip = [IO.Compression.ZipFile]::Open($Out, "Create")
try {
    foreach ($f in $files) { [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $f[0], $f[1], "Optimal") }
} finally { $zip.Dispose() }
Write-Host ("Build kit:  {0}  ({1:N0} MB)" -f $Out, ((Get-Item $Out).Length / 1MB)) -ForegroundColor Green
Write-Host "Carry it on a USB drive and run there:  scripts\build_client_exe.ps1 -Kit <path to this zip>"
