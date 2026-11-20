@echo off
rem Starts the HRAG desktop client (Electron). First run installs dependencies and builds the UI.
rem On first launch the app asks for the server address, e.g. http://192.168.1.10:8000
setlocal
cd /d "%~dp0frontend"
if not exist node_modules (
  echo Installing client dependencies ^(one time, needs internet^) ...
  call npm install
  if errorlevel 1 ( echo npm install failed & pause & exit /b 1 )
)
if not exist dist\index.html (
  echo Building the UI ...
  call npm run build
  if errorlevel 1 ( echo Build failed & pause & exit /b 1 )
)
echo Starting HRAG client ...
call npx electron .
