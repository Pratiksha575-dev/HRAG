@echo off
rem Builds the desktop app (.exe) into frontend\release. Needs no internet after DOWNLOAD.bat.
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1 %*
pause
