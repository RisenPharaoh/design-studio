@echo off
rem Starts Design Studio and opens it in the browser. Close this window to stop it.
cd /d "%~dp0"
rem The newest Python 3 on this PC, by its launcher (py), or else the one that "python" is
where py >nul 2>nul
if errorlevel 1 (set "PY=python") else (set "PY=py -3")
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 (
  echo Design Studio needs Python 3.10 or newer. Get it from https://www.python.org/downloads/windows/
  echo and then start this file again.
  pause
  exit /b 1
)
%PY% studio.py --open
if errorlevel 1 (
  echo.
  echo Design Studio stopped with an error. The lines above say what it was.
  pause
)
