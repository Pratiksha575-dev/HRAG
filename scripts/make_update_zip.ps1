<#
.SYNOPSIS
  Run on the development laptop: packs the current code (committed or not) into a small zip to send to the internet PC.

.DESCRIPTION
  Takes exactly the files git knows about or would add, so .env (passwords), the Python environment, node_modules,
  downloaded files and database backups are never included.

      powershell -ExecutionPolicy Bypass -File scripts\make_update_zip.ps1
#>
param([string]$Out = (Join-Path ([Environment]::GetFolderPath("Desktop")) "HRAG_update.zip"))
$ErrorActionPreference = "Stop"
$proj = Split-Path $PSScriptRoot -Parent
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem

Push-Location $proj
try { $files = & git -c core.quotepath=off ls-files --cached --others --exclude-standard } finally { Pop-Location }
if ($LASTEXITCODE -ne 0 -or -not $files) { Write-Host "STOP: git could not list the project files." -ForegroundColor Red; exit 1 }
$skip = '(^|/)(\.env$|AGENTS\.md$|\.claude/|backups/|offline_files/|node_modules/|__pycache__/)'
$files = @($files | Where-Object { $_ -notmatch $skip -and (Test-Path -LiteralPath (Join-Path $proj $_) -PathType Leaf) })

if (Test-Path $Out) { Remove-Item $Out -Force }
$zip = [IO.Compression.ZipFile]::Open($Out, "Create")
try {
    foreach ($f in $files) {
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $proj $f), "HRAG_project/$f", "Optimal")
    }
} finally { $zip.Dispose() }

Write-Host ("{0} files packed into  {1}  ({2:N1} MB)" -f $files.Count, $Out, ((Get-Item $Out).Length / 1MB)) -ForegroundColor Green
Write-Host "Send it with Google Drive / OneDrive (a link in the mail). Mail services usually block zips that contain scripts."
