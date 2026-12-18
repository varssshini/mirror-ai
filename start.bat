@echo off
REM Mirror AI - double-click to start. Nothing else to configure.
setlocal enableextensions
cd /d "%~dp0"
title Mirror AI

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo [ERROR] Python was not found. Install Python 3.10 or newer from https://www.python.org/downloads/
  echo         and tick "Add python.exe to PATH" in the installer, then double-click start.bat again.
  goto :end
)

if not exist ".venv\Scripts\python.exe" (
  echo Preparing the application for the first start...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] The virtual environment could not be created. Python 3.10 or newer is required.
    goto :end
  )
)

".venv\Scripts\python.exe" tools\bootstrap.py
if errorlevel 1 goto :end
goto :eof

:end
echo.
pause
