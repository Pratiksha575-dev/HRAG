<#
.SYNOPSIS
  On the SERVER PC: lets other PCs on the same local network reach the HRAG backend, and shows the address to type.

.DESCRIPTION
  Adds one Windows Firewall rule for the backend's port, limited to the local subnet. Needs PowerShell opened with
  "Run as administrator".

      powershell -ExecutionPolicy Bypass -File scripts\allow_lan.ps1
      powershell -ExecutionPolicy Bypass -File scripts\allow_lan.ps1 -Remove
#>
param([int]$Port = 8000, [switch]$Remove)
$ErrorActionPreference = "Stop"
$name = "HRAG backend (port $Port)"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Host "STOP: open PowerShell with 'Run as administrator' and run this again." -ForegroundColor Red; exit 1 }

Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if ($Remove) { Write-Host "Rule removed: other PCs can no longer connect." ; exit 0 }
New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -RemoteAddress LocalSubnet | Out-Null
Write-Host "Firewall rule added (local network only)." -ForegroundColor Green

$addresses = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch "^(127\.|169\.254\.)" } | Select-Object -ExpandProperty IPAddress)
Write-Host "`nOn the other PCs, type one of these as the server address in the app:"
$addresses | ForEach-Object { Write-Host "   http://$($_):$Port" -ForegroundColor Cyan }
Write-Host "Test from another PC: open  http://<that address>:$Port/health  in a browser; it shows {`"status`":`"ok`"}."
