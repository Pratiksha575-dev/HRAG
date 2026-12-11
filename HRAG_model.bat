@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" scripts\model.py %*
if "%~1"=="" pause
