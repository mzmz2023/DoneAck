@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
where git >nul 2>nul
if errorlevel 1 (
  echo Please install Git for Windows first.
  pause
  exit /b 1
)
py -3 -c "import sys;sys.exit(sys.version_info<(3,10))" >nul 2>nul
if not errorlevel 1 (
  py -3 -X utf8 "%~dp0run.py" menu
) else (
  python -X utf8 "%~dp0run.py" menu
)
if errorlevel 1 (
  echo Check Git and Python 3.10+ installation.
  pause
)
