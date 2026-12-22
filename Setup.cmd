@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || exit /b 1
call npm.cmd --prefix frontend ci || exit /b 1
call npm.cmd --prefix frontend run build || exit /b 1
if not exist ".env" copy /Y .env.example .env >nul
echo Ready. Configure .env and run frontend\Open Chat.cmd
