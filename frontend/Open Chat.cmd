@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\pythonw.exe" (
    echo The Python environment is missing. See frontend\README.md for setup.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -B -m frontend.launch
