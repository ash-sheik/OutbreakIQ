#!/usr/bin/env bash
# ============================================================
# OutbreakIQ one-command launcher (Git Bash / Linux / Mac)
# Starts the FastAPI backend and the Streamlit dashboard.
# Usage: ./start.sh
# ============================================================

cd "$(dirname "$0")" || exit 1

# --- Locate Python (prefer the "outbreakiq" conda environment) ---
if command -v conda >/dev/null 2>&1; then
    # shellcheck disable=SC1091
    source "$(conda info --base)/etc/profile.d/conda.sh" 2>/dev/null
    conda activate outbreakiq 2>/dev/null
fi

if ! command -v python >/dev/null 2>&1; then
    echo "[ERROR] Python not found."
    echo "        Activate your conda/virtual environment first, then re-run."
    exit 1
fi

# --- First-run dependency check ---
if ! python -c "import uvicorn, streamlit" >/dev/null 2>&1; then
    echo "[SETUP] Installing dependencies..."
    python -m pip install -r requirements.txt
fi

# --- Ensure .env exists ---
if [ ! -f .env ]; then
    echo "[WARN] .env not found - creating it from .env.example."
    echo "       Edit .env with your MySQL and Groq credentials, then re-run."
    cp .env.example .env
    exit 1
fi

echo
echo "Starting OutbreakIQ..."
echo "  API       : http://localhost:8000  (docs at /docs)"
echo "  Dashboard : http://localhost:8501"
echo

# --- Start backend in the background ---
python -m uvicorn app.main:app --reload &
API_PID=$!

# --- Start dashboard in the background ---
python -m streamlit run dashboard/app.py --server.headless true &
DASH_PID=$!

# --- Open the dashboard in the browser ---
(sleep 5 && start http://localhost:8501 2>/dev/null) &

# --- Ctrl+C stops both ---
trap 'echo; echo "Stopping OutbreakIQ..."; kill $API_PID $DASH_PID 2>/dev/null; exit 0' INT TERM

echo "Press Ctrl+C to stop both services."
wait
