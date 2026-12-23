@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo Run SETUP_WINDOWS.bat first.
 pause
 exit /b 1
)
if not defined WATT_PORT set WATT_PORT=8000
echo Open http://127.0.0.1:%WATT_PORT% in your browser.
".venv\Scripts\python.exe" run.py
pause
