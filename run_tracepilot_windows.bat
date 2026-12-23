@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer is required. Install from https://python.org and enable Add Python to PATH.
  pause
  exit /b 1
)
start "TracePilot server" cmd /c "python -B ops_center.py"
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8787
 echo TracePilot is running. Keep the server window open. Close it to stop.
pause
