@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys,tkinter;sys.exit(sys.version_info<(3,10))" >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 -I -B -X utf8 "%~dp0deploy.py"
  exit /b
)
python -c "import sys,tkinter;sys.exit(sys.version_info<(3,10))" >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.10 or newer with Tcl/Tk to open the setup window.
  pause
  exit /b 1
)
start "" pythonw -I -B -X utf8 "%~dp0deploy.py"
