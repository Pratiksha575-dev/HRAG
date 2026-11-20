@echo off
rem Starts the HRAG API (FastAPI/uvicorn) on the server PC. Needs PostgreSQL and Ollama running.
rem Reads settings from .env in this folder. Listens on all interfaces so LAN clients can connect.
rem Optional HTTPS: set HRAG_SSL_KEY and HRAG_SSL_CERT to PEM file paths before running this script.
setlocal
cd /d "%~dp0backend"
if not exist "..\.venv\Scripts\python.exe" (
  echo Python venv not found at .venv. Create it first: py -3.12 -m venv .venv ^&^& .venv\Scripts\pip install -r backend\requirements.txt
  pause
  exit /b 1
)
if "%HRAG_PORT%"=="" set HRAG_PORT=8000
set SSL_ARGS=
if not "%HRAG_SSL_KEY%"=="" if not "%HRAG_SSL_CERT%"=="" set SSL_ARGS=--ssl-keyfile "%HRAG_SSL_KEY%" --ssl-certfile "%HRAG_SSL_CERT%"
echo Starting HRAG backend on port %HRAG_PORT% ... (Ctrl+C to stop)
"..\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port %HRAG_PORT% %SSL_ARGS%
pause
