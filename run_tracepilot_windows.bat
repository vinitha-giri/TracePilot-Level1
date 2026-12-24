@echo off
setlocal
cd /d "%~dp0"
py -3 -B service.py %*
if errorlevel 1 pause
