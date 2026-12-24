@echo off
setlocal
cd /d "%~dp0"
py -3 -B -m tracepilot.demo --case joint --seed 17 --at 2026-12-17T12:00:00Z
if errorlevel 1 exit /b 1
start "" "%CD%\output\index.html"
