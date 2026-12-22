@echo off
cd /d "%~dp0"
echo Choose your test Gmail account in the browser if prompted.
".venv\Scripts\python.exe" -B gmail_auth.py
pause
