@echo off
setlocal
cd /d "%~dp0"
if not exist "backend\.venv\Scripts\python.exe" (
  echo Install Python 3.13 and the backend first. See README.md.
  pause
  exit /b 1
)
"backend\.venv\Scripts\python.exe" -B -X utf8 scripts\console.py --open
if errorlevel 1 (
  echo Failed to start the local console. See README.md.
  pause
  exit /b 1
)
endlocal
