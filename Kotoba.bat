@echo off
rem Double-click this to start. The first run installs what is needed and takes
rem a minute or two; every run after that opens straight away.

setlocal
cd /d "%~dp0"

set "VENV_PY=.venv\Scripts\python.exe"
set "VENV_PYW=.venv\Scripts\pythonw.exe"

if exist "%VENV_PY%" goto launch

echo.
echo   Setting up Kotoba.
echo   This only happens once and takes a minute or two.
echo.

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -m venv .venv
) else (
    python -m venv .venv
)

if not exist "%VENV_PY%" (
    echo.
    echo   Python is not installed, or it was not added to PATH.
    echo.
    echo   Install it from https://www.python.org/downloads/ and tick
    echo   "Add python.exe to PATH" on the first screen of the installer,
    echo   then run this file again.
    echo.
    pause
    exit /b 1
)

"%VENV_PY%" -m pip install --upgrade pip --quiet
"%VENV_PY%" -m pip install -r service\requirements.txt
if errorlevel 1 (
    echo.
    echo   Installing failed. Check the internet connection and try again.
    echo.
    pause
    exit /b 1
)

echo.
echo   Ready.

:launch
cd service
if exist "..\%VENV_PYW%" (
    rem pythonw keeps the black console window from hanging around.
    start "" "..\%VENV_PYW%" gui.py
) else (
    start "" "..\%VENV_PY%" gui.py
)
exit /b 0
