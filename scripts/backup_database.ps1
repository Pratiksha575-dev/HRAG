<#
.SYNOPSIS
  Saves a copy of the HRAG database into the project's backups folder.

.DESCRIPTION
  Reads the connection from .env (nothing from it is printed).

      powershell -ExecutionPolicy Bypass -File scripts\backup_database.ps1

  To put a backup back (this REPLACES the current data; stop the backend first):
      & "C:\Program Files\PostgreSQL\16\bin\pg_restore.exe" -U postgres -h localhost -d hrag --clean --if-exists "<file>.dump"
#>
param([string]$Project = (Split-Path $PSScriptRoot -Parent))
$ErrorActionPreference = "Stop"
function Fail($t) { Write-Host "STOP: $t" -ForegroundColor Red; exit 1 }

$envFile = Join-Path $Project ".env"
if (-not (Test-Path $envFile)) { Fail "no .env in $Project" }
$line = Get-Content $envFile | Where-Object { $_ -match "HRAG_DATABASE_URL\s*=" -and $_ -notmatch "^\s*#" } | Select-Object -First 1
if (-not $line) { Fail ".env has no HRAG_DATABASE_URL" }
$url = [Uri](($line -split "=", 2)[1].Trim())
$user, $password = $url.UserInfo -split ":", 2
$database = $url.AbsolutePath.Trim("/")

$dump = (Get-Command pg_dump -ErrorAction SilentlyContinue).Source
if (-not $dump) { $dump = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\pg_dump.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName }
if (-not $dump) { Fail "pg_dump not found (it comes with PostgreSQL)." }

$folder = Join-Path $Project "backups"
New-Item -ItemType Directory -Force $folder | Out-Null
$file = Join-Path $folder ("{0}_{1}.dump" -f $database, (Get-Date -Format "yyyyMMdd_HHmmss"))
$port = $url.Port; if ($port -lt 0) { $port = 5432 }
$env:PGPASSWORD = [Uri]::UnescapeDataString("$password")
try { & $dump -h $url.Host -p $port -U ([Uri]::UnescapeDataString("$user")) -F c -f $file $database } finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
if ($LASTEXITCODE -ne 0) { Fail "the backup failed (is PostgreSQL running?)." }
Write-Host ("Backup written: {0}  ({1:N1} MB)" -f $file, ((Get-Item $file).Length / 1MB)) -ForegroundColor Green
