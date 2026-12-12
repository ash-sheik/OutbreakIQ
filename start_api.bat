@echo off
REM ============================================================
REM OutbreakIQ API-only launcher (Windows)
REM Usage: double-click this file, or run "start_api.bat".
REM ============================================================

cd /d "%~dp0"

where conda >nul 2>nul
if %errorlevel%==0 (
    call conda activate outbreakiq 2>nul
)

python --version >nul 2>nul
if not %errorlevel%==0 (
    echo [ERROR] Python not found.
    echo         Activate your conda/virtual environment first, then re-run.
    pause
    exit /b 1
)

echo Starting OutbreakIQ API at http://localhost:8000 ...
python -m uvicorn app.main:app --reload
