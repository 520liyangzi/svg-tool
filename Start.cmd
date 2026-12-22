@echo off
setlocal
chcp 65001 > nul
set "PYTHONUTF8=1"
where py.exe > nul 2> nul
if not errorlevel 1 (
  py -3 -c "import sys; sys.exit(sys.version_info < (3,9))" > nul 2> nul
  if not errorlevel 1 goto runPy
)
python -c "import sys; sys.exit(sys.version_info < (3,9))" > nul 2> nul
if errorlevel 1 (
  echo Python 3.9 or newer is required. Install Python and add it to PATH.
  pause
  exit /b 1
)
python "%~dp0desktop.py" %*
goto done
:runPy
py -3 "%~dp0desktop.py" %*
:done
if errorlevel 1 pause
