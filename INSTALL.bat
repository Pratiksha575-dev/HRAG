@echo off
rem Run on the OFFLINE PC, in the project folder copied from the internet PC. Installs what is missing,
rem sets HRAG up, builds the app (.exe) and offers to start it. Safe to run again.
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_offline.ps1 %*
pause
