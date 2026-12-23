@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 goto fallback
py -3.10 -c "import sys; print(sys.version)" >nul 2>&1
if errorlevel 1 goto fallback
py -3.10 -m venv .venv
if errorlevel 1 goto fail
goto install
:fallback
python -c "import sys; assert (3,10)<=sys.version_info[:2]<=(3,12), 'Use Python 3.10, 3.11 or 3.12'"
if errorlevel 1 goto fail
python -m venv .venv
if errorlevel 1 goto fail
:install
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "import app; print('Database and application initialized successfully.')"
if errorlevel 1 goto fail
echo Setup complete. Run START_WINDOWS.bat.
pause
exit /b 0
:fail
echo Setup failed. Read the error above and README.md.
pause
exit /b 1
