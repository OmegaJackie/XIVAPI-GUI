@echo off
REM Create a local virtual environment (first run only), install dependencies,
REM and launch XIVAPI Explorer. Double-click this file or run it from a terminal.
setlocal
cd /d "%~dp0"

REM Prefer the official Python launcher (py); fall back to python on PATH.
where py >nul 2>nul && (set "PY=py") || (set "PY=python")

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    %PY% -m venv .venv
    if errorlevel 1 goto :error
)

call ".venv\Scripts\activate.bat"

echo Installing dependencies ...
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
if errorlevel 1 goto :error

echo Launching XIVAPI Explorer ...
python main.py
goto :eof

:error
echo.
echo Setup failed. Make sure Python 3.9+ is installed and on your PATH
echo ^(get it from https://www.python.org/downloads/ and tick "Add to PATH"^).
pause
exit /b 1
