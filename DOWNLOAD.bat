@echo off
rem Run on a PC WITH internet, in the project folder. Downloads everything the offline PC needs into this folder.
rem Safe to run again: finished files are skipped. "DOWNLOAD.bat -CheckOnly" only looks.
setlocal
cd /d "%~dp0"
set "gpt="
set "extra="
if "%~1"=="" set /p "gpt=Also download gpt-oss:20b, 14 GB more? (y/N) "
if /i "%gpt%"=="y" set "extra=-WithGptOss"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\download_requirements.ps1 %extra% %*
pause
