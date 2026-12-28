@echo off
title AirDeck Offline PC Bridge
echo Starting AirDeck Offline PC Bridge...
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Download Python 3.10+ from https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv" (
    echo Creating local virtual environment...
    python -m venv .venv
)

call .venv\Scripts\activate.bat
python -c "import websockets" >nul 2>nul
if errorlevel 1 (
    echo Installing required packages...
    pip install -r requirements.txt
)

python server.py %*
pause
