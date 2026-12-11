@echo off
rem ============================================================================
rem  HRAG AI setup: Ollama 0.40.21 and the models VYOMA can use.
rem
rem  1) On a PC WITH internet: double-click. It downloads Ollama and the models
rem     into the folder HRAG_ai next to this file (about 35 GB).
rem  2) Copy this file AND the HRAG_ai folder to the offline server PC (use a
rem     drive formatted NTFS or exFAT; FAT32 cannot hold files this large).
rem  3) There, double-click again and choose Install.
rem
rem  Other ways to run it:
rem     HRAG_ai_setup.bat check                 look only, change nothing
rem     HRAG_ai_setup.bat download gpt-oss:20b  only the models named
rem     HRAG_ai_setup.bat pack                  copy models this PC already has
rem     HRAG_ai_setup.bat install               install from the HRAG_ai folder
rem  Afterwards HRAG_model.bat chooses which model VYOMA answers with.
rem ============================================================================
setlocal
set "HRAG_BAT=%~f0"
set "HRAG_ARGS=%*"
powershell -NoProfile -Command "$t = Get-Content -Raw -LiteralPath $env:HRAG_BAT; Invoke-Expression $t.Substring($t.LastIndexOf('#PS#') + 4)"
set "rc=%errorlevel%"
if not defined HRAG_NOPAUSE pause
exit /b %rc%
#PS#
$ErrorActionPreference = 'Stop'
$version = '0.40.21'
$sha     = '613c3d713a2b2e40a24782a96a36748260e147c847d7be2d38a1666752db5cd2'
$url     = "https://github.com/ollama/ollama/releases/download/v$version/OllamaSetup.exe"
$folder  = Join-Path (Split-Path -Parent $env:HRAG_BAT) 'HRAG_ai'
$setup   = Join-Path $folder 'OllamaSetup.exe'
$packed  = Join-Path $folder 'models'
# name and download size in GB
$all = [ordered]@{
    'nomic-embed-text' = 0.3    # search (always needed)
    'llama3.2'         = 2.0    # small and quick
    'llava:7b'         = 4.7    # describes pictures in documents
    'qwen3.5:4b'       = 3.3
    'qwen3.5:9b'       = 6.6    # for a PC with a graphics card
    'gpt-oss:20b'      = 13.8   # for a 16 GB graphics card
}

function Stop-Setup($why) { Write-Host "`n$why" -ForegroundColor Red; exit 1 }

function Get-Store {
    if ($env:OLLAMA_MODELS) { return $env:OLLAMA_MODELS }
    return (Join-Path $env:USERPROFILE '.ollama\models')
}

function Get-OllamaExe {
    $found = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    $local = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (Test-Path $local) { return $local }
    return $null
}

function Get-OllamaVersion {
    $exe = Get-OllamaExe
    if (-not $exe) { return $null }
    $ErrorActionPreference = 'Continue'
    $said = (& $exe --version 2>&1 | Out-String)
    $m = [regex]::Matches($said, '\d+\.\d+\.\d+')
    if ($m.Count -eq 0) { return $null }
    return $m[$m.Count - 1].Value
}

function Test-Newer($have) { return $have -and ([version]$have -ge [version]$version) }

function Get-ManifestPath($name) {
    $parts = $name.Split(':')
    $tag = 'latest'
    if ($parts.Count -gt 1) { $tag = $parts[1] }
    return "manifests\registry.ollama.ai\library\$($parts[0])\$tag"
}

function Get-ModelFiles($root, $name) {
    $manifest = Get-ManifestPath $name
    $path = Join-Path $root $manifest
    if (-not (Test-Path $path)) { return $null }
    $data = Get-Content -Raw -LiteralPath $path | ConvertFrom-Json
    $files = @($manifest)
    foreach ($digest in (@($data.config.digest) + @($data.layers | ForEach-Object { $_.digest }) | Select-Object -Unique)) {
        $files += "blobs\$($digest.Replace(':', '-'))"
    }
    return $files
}

function Copy-Model($from, $to, $name, $verify) {
    $files = Get-ModelFiles $from $name
    if (-not $files) { Stop-Setup "$name is not in $from" }
    foreach ($rel in $files) {
        $src = Join-Path $from $rel
        $dst = Join-Path $to $rel
        if (-not (Test-Path $src)) { Stop-Setup "A file of $name is missing: $src" }
        $blob = $rel.StartsWith('blobs\')
        if ($blob -and (Test-Path $dst) -and (Get-Item $dst).Length -eq (Get-Item $src).Length) { continue }
        if ($blob -and $verify) {
            $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $src).Hash.ToLower()
            if ("blobs\sha256-$hash" -ne $rel) { Stop-Setup "A file of $name was damaged on the way: $src. Copy the HRAG_ai folder again." }
        }
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
        Copy-Item -LiteralPath $src -Destination $dst -Force
    }
}

function Show-Plan($names) {
    Write-Host "Ollama wanted : $version"
    $have = Get-OllamaVersion
    if ($have) { Write-Host "Ollama here   : $have" } else { Write-Host "Ollama here   : not installed" }
    Write-Host "Model folder  : $(Get-Store)"
    Write-Host "Package folder: $folder"
    if (Test-Path $setup) { Write-Host "Installer     : in the package folder" } else { Write-Host "Installer     : not downloaded yet" }
    Write-Host ""
    foreach ($n in $names) {
        $here = 'not on this PC'
        if (Get-ModelFiles (Get-Store) $n) { $here = 'on this PC' }
        $inpack = ''
        if ((Test-Path $packed) -and (Get-ModelFiles $packed $n)) { $inpack = ', in the package' }
        $size = ''
        if ($all.Contains($n)) { $size = "$($all[$n]) GB" }
        Write-Host ("  {0,-20} {1,8}   {2}{3}" -f $n, $size, $here, $inpack)
    }
}

function Start-Ollama {
    $exe = Get-OllamaExe
    $ErrorActionPreference = 'Continue'
    & $exe list *> $null
    if ($LASTEXITCODE -eq 0) { return $null }
    $proc = Start-Process -FilePath $exe -ArgumentList 'serve' -WindowStyle Hidden -PassThru
    foreach ($i in 1..30) {
        Start-Sleep -Seconds 1
        & $exe list *> $null
        if ($LASTEXITCODE -eq 0) { return $proc }
    }
    Stop-Setup 'Ollama is installed but did not start. Start the Ollama app and run this again.'
}

function Install-Ollama {
    if (Test-Newer (Get-OllamaVersion)) { Write-Host "Ollama $(Get-OllamaVersion) is already installed."; return }
    if (-not (Test-Path $setup)) { Stop-Setup "The installer is missing: $setup" }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $setup).Hash.ToLower() -ne $sha) {
        Stop-Setup "The installer does not match Ollama $version (damaged or changed). Delete it and download again."
    }
    Write-Host "Installing Ollama $version. Follow the window that opens; this waits for it."
    Start-Process -FilePath $setup -ArgumentList '/SILENT' -Wait
    if (-not (Test-Newer (Get-OllamaVersion))) { Stop-Setup 'Ollama was not installed. Run the installer by hand, then run this again.' }
}

function Save-Package($names) {
    foreach ($n in $names) {
        if (-not (Get-ModelFiles (Get-Store) $n)) { Write-Host "  $n is not on this PC, left out." -ForegroundColor Yellow; continue }
        Write-Host "  packing $n ..."
        Copy-Model (Get-Store) $packed $n $false
    }
    Copy-Item -LiteralPath $env:HRAG_BAT -Destination $folder -Force -ErrorAction SilentlyContinue
}

function Invoke-Download($names) {
    Show-Plan $names
    $gb = 2.0
    foreach ($n in $names) { if ($all.Contains($n)) { $gb += $all[$n] } }
    $drive = (Get-Item (Split-Path -Parent $env:HRAG_BAT)).PSDrive
    Write-Host ("`nUp to {0:N0} GB is downloaded, and a second copy goes into HRAG_ai. Free here: {1:N0} GB." -f $gb, ($drive.Free / 1GB))
    if ((Read-Host 'Download now? (y/n)') -ne 'y') { Write-Host 'Nothing was downloaded.'; return }
    New-Item -ItemType Directory -Force -Path $packed | Out-Null
    if (-not (Test-Path $setup) -or (Get-FileHash -Algorithm SHA256 -LiteralPath $setup).Hash.ToLower() -ne $sha) {
        Write-Host "`nDownloading the Ollama $version installer (about 2 GB). It continues where it stopped if run again."
        & "$env:SystemRoot\System32\curl.exe" -L --fail --retry 5 -C - -o "$setup.part" $url
        if ($LASTEXITCODE -ne 0) { Stop-Setup 'The download of Ollama stopped. Check the internet and run this again.' }
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath "$setup.part").Hash.ToLower() -ne $sha) {
            Remove-Item -LiteralPath "$setup.part" -Force
            Stop-Setup 'The downloaded installer is damaged. Run this again.'
        }
        Move-Item -LiteralPath "$setup.part" -Destination $setup -Force
    }
    Install-Ollama
    $started = Start-Ollama
    $exe = Get-OllamaExe
    $failed = @()
    foreach ($n in $names) {
        Write-Host "`n--- $n"
        $ErrorActionPreference = 'Continue'
        & $exe pull $n
        if ($LASTEXITCODE -ne 0) { $failed += $n }
        $ErrorActionPreference = 'Stop'
    }
    Write-Host "`nCopying into $folder"
    Save-Package $names
    if ($started) { Stop-Process -Id $started.Id -Force -ErrorAction SilentlyContinue }
    if ($failed) { Stop-Setup "Not downloaded: $($failed -join ', '). Run this again; finished parts are kept." }
    Write-Host "`nDone. Copy this file and the HRAG_ai folder to the server PC, then run it there." -ForegroundColor Green
}

function Invoke-Install($names) {
    if (-not (Test-Path (Join-Path $packed 'manifests'))) { Stop-Setup "No packed models in $packed. Run 'download' on a PC with internet first." }
    Install-Ollama
    $store = Get-Store
    foreach ($n in $names) {
        if (-not (Get-ModelFiles $packed $n)) { Write-Host "  $n is not in the package, left out." -ForegroundColor Yellow; continue }
        Write-Host "  adding $n (checking the files first, this takes a few minutes) ..."
        Copy-Model $packed $store $n $true
    }
    Write-Host "`nDone. Restart Ollama if a model does not show, then run HRAG_model.bat to choose one." -ForegroundColor Green
}

$words = @("$env:HRAG_ARGS" -split '\s+' | Where-Object { $_ })
$mode = ''
$names = @($all.Keys)
if ($words.Count -gt 0) { $mode = $words[0].ToLower() }
if ($words.Count -gt 1) { $names = @($words[1..($words.Count - 1)]) }
if (-not $mode) {
    $mode = 'download'
    if (Test-Path (Join-Path $packed 'manifests')) {
        Write-Host "A package is ready in $folder."
        if ((Read-Host '[I]nstall it on this PC, or [D]ownload again? (i/d)') -eq 'i') { $mode = 'install' }
    }
}
switch ($mode) {
    'check'    { Show-Plan $names; Write-Host "`nNothing was changed." }
    'download' { Invoke-Download $names }
    'install'  { Invoke-Install $names }
    'pack'     { New-Item -ItemType Directory -Force -Path $packed | Out-Null; Save-Package $names; Write-Host "Packed into $folder." }
    default    { Stop-Setup "Use: HRAG_ai_setup.bat [check | download | pack | install] [model names]" }
}
