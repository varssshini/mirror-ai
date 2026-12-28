@echo off
REM Stops Mirror AI, which runs in the background without a window.
setlocal
cd /d "%~dp0"
title Mirror AI - stop
if not exist ".venv\Scripts\python.exe" (
  echo Mirror AI is not installed in this folder.
  pause
  goto :eof
)
".venv\Scripts\python.exe" tools\bootstrap.py --stop
if errorlevel 1 (
  pause
  goto :eof
)
timeout /t 2 >nul
