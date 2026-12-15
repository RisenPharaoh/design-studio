@echo off
rem Starts Design Studio and opens it in the browser. Close this window to stop it.
cd /d "%~dp0"
py -3.12 studio.py --open
if errorlevel 1 (
  echo.
  echo Design Studio stopped with an error. Python 3.12 must be installed ^(py -3.12^).
  pause
)
