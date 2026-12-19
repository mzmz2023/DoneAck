@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
py -3 -c "import sys,tkinter;sys.exit(sys.version_info<(3,10))" >nul 2>nul
if not errorlevel 1 (
  set "runner=py -3"
  set "window=pyw -3"
  goto run
)
python -c "import sys,tkinter;sys.exit(sys.version_info<(3,10))" >nul 2>nul
if errorlevel 1 (
  echo Desktop mode requires Python 3.10 or newer with Tcl/Tk.
  echo For manual review, open examples\DoneAck-Demo.html directly.
  pause
  exit /b 1
)
set "runner=python"
set "window=pythonw"
:run
if /i "%~1"=="--menu" (
  %runner% -X utf8 "%~dp0run.py" -C "%~f2" menu
  exit /b
)
if "%~1"=="" (
  start "" %window% -X utf8 "%~dp0run.py" gui
) else (
  start "" %window% -X utf8 "%~dp0run.py" -C "%~f1" gui
)
