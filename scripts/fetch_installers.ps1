<#
.SYNOPSIS
  Download the installers HRAG may need, on a PC that HAS internet, so you can carry them to the offline PC.

.DESCRIPTION
  It only downloads; it installs nothing. Default: only Node.js 20. Use -All for Python, PostgreSQL and Ollama too.
  Files go to the 'installers' folder next to this script (or -Out). Complete files are skipped, broken ones resume.
  -CheckOnly downloads nothing and says what is present and whether each source answers.
  (scripts\download_requirements.ps1 calls this and also downloads everything else.)

      powershell -ExecutionPolicy Bypass -File .\fetch_installers.ps1 -All
#>
param(
    [string[]]$Only = @("node"),
    [switch]$All,
    [switch]$CheckOnly,
    [string]$Out = (Join-Path $PSScriptRoot "installers")
)
$ErrorActionPreference = "Stop"

$catalog = [ordered]@{
    node     = @{ name = "Node.js 20 LTS (for start_frontend.bat)"; file = "node-v20.20.0-x64.msi";
                  url = "https://nodejs.org/dist/v20.20.0/node-v20.20.0-x64.msi"; minMB = 20 }
    python   = @{ name = "Python 3.12.10 (64-bit)"; file = "python-3.12.10-amd64.exe";
                  url = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"; minMB = 20 }
    postgres = @{ name = "PostgreSQL 16"; file = "postgresql-16.15-1-windows-x64.exe";
                  url = "https://get.enterprisedb.com/postgresql/postgresql-16.15-1-windows-x64.exe"; minMB = 300 }
    ollama   = @{ name = "Ollama (about 2 GB)"; file = "OllamaSetup.exe";
                  url = "https://ollama.com/download/OllamaSetup.exe"; minMB = 1500 }
}
$wanted = if ($All) { @($catalog.Keys) } else { $Only | ForEach-Object { $_.ToLower() } }
foreach ($w in $wanted) { if (-not $catalog.Contains($w)) { throw "Unknown item '$w'. Choose from: $($catalog.Keys -join ', ')" } }

if (-not $CheckOnly) { New-Item -ItemType Directory -Force $Out | Out-Null }
foreach ($key in $wanted) {
    $it = $catalog[$key]
    $dest = Join-Path $Out $it.file
    $done = Join-Path $Out ($it.file + ".ok")          # marker: written only after a complete download
    Write-Host "`n== $($it.name)" -ForegroundColor Cyan
    if ((Test-Path $dest) -and (Test-Path $done)) { Write-Host "   already downloaded: $($it.file)"; continue }
    if ($CheckOnly) {
        $code = & curl.exe -sIL --max-time 40 -o NUL -w "%{http_code}" $it.url
        if ("$code" -eq "200") { Write-Host "   not downloaded yet; source reachable: $($it.url)" }
        else { Write-Warning "source did not answer ($code): $($it.url)" }
        continue
    }
    Write-Host "   downloading $($it.url)"
    & curl.exe -L --fail --retry 5 --retry-delay 5 -C - -o $dest $it.url
    if ($LASTEXITCODE -ne 0) {
        if (Test-Path $dest) { Remove-Item $dest -Force }
        & curl.exe -L --fail --retry 5 --retry-delay 5 -o $dest $it.url
        if ($LASTEXITCODE -ne 0) { throw "download of $($it.file) failed (curl $LASTEXITCODE)" }
    }
    if ((Get-Item $dest).Length -lt $it.minMB * 1MB) { Remove-Item $dest -Force; throw "$($it.file) came out too small. Run again." }
    if ($key -eq "node") {                       # integrity check against the official checksum list
        $sums = (& curl.exe -sSL --fail "https://nodejs.org/dist/v20.20.0/SHASUMS256.txt") -join "`n"
        $line = $sums -split "`n" | Where-Object { $_ -match [regex]::Escape($it.file) } | Select-Object -First 1
        if ($line) {
            if ($line.Split(" ")[0].Trim() -ne (Get-FileHash $dest -Algorithm SHA256).Hash.ToLower()) {
                Remove-Item $dest -Force; throw "Node.js checksum does not match. The file was deleted; run again." }
            Write-Host "   checksum OK (matches nodejs.org)" -ForegroundColor Green
        } else { Write-Warning "could not read the checksum list" }
    }
    Set-Content $done "complete"
    Write-Host ("   saved {0} ({1:N0} MB)" -f $it.file, ((Get-Item $dest).Length / 1MB))
}

if (-not $CheckOnly) {
    Write-Host "`nInstallers are in: $Out" -ForegroundColor Green
    Get-ChildItem $Out | Where-Object { $_.Extension -ne ".ok" } | ForEach-Object { Write-Host ("   {0}  ({1:N0} MB)" -f $_.Name, ($_.Length / 1MB)) }
}
