@echo off
REM ============================================================
REM OutbreakIQ one-command launcher (Windows)
REM Starts the FastAPI backend and the Streamlit dashboard.
REM Usage: double-click this file, or run "start.bat" from a terminal.
REM ============================================================

cd /d "%~dp0"

REM --- Locate Python (prefer the "outbreakiq" conda environment) ---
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

REM --- First-run dependency check ---
python -c "import uvicorn, streamlit" >nul 2>nul
if not %errorlevel%==0 (
    echo [SETUP] Installing dependencies...
    python -m pip install -r requirements.txt
)

REM --- Ensure .env exists ---
if not exist .env (
    echo [WARN] .env not found - creating it from .env.example.
    echo        Edit .env with your MySQL and Groq credentials, then re-run.
    copy .env.example .env
    pause
    exit /b 1
)

echo.
echo Starting OutbreakIQ...
echo   API       : http://localhost:8000  (docs at /docs)
echo   Dashboard : http://localhost:8501
echo.

REM --- Start backend in its own window ---
start "OutbreakIQ API" cmd /k "python -m uvicorn app.main:app --reload"

REM --- Give the API a moment, then start the dashboard ---
timeout /t 3 /nobreak >nul
start "OutbreakIQ Dashboard" cmd /k "python -m streamlit run dashboard/app.py"

REM --- Open the dashboard in the browser ---
timeout /t 5 /nobreak >nul
start http://localhost:8501

echo.
echo Both services are running in separate windows.
echo Close those windows (or press Ctrl+C inside them) to stop.
