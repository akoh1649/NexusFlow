#!/bin/bash
# NexusFlow v21 - Dev Mode (hot-reload backend + frontend)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRONTEND="$ROOT/frontend"

echo ""
echo "  [DEV] NexusFlow v21 -- Backend :8000  Frontend :5173"
echo ""

# --- Check api_config.json ---
if [ ! -f "$ROOT/api_config.json" ]; then
    echo "[ERROR] api_config.json not found."
    exit 1
fi
if ! grep -q '"api_key": ".\{3,\}' "$ROOT/api_config.json"; then
    echo "[!] WARNING: No API key in api_config.json. Edit it before running."
    exit 1
fi

# --- Dependencies ---
python3 -m pip install -r "$ROOT/requirements.txt" -q
pushd "$FRONTEND" > /dev/null
npm install --legacy-peer-deps --silent
popd > /dev/null

# --- Cleanup on exit ---
cleanup() { kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

# --- Start backend ---
echo "[*] Starting backend  -> http://localhost:8000"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
cd "$ROOT"
python3 -X utf8 -m uvicorn app.server:app --host 0.0.0.0 --port 8000 --reload &
BACKEND_PID=$!
sleep 2

# --- Start frontend dev server ---
echo "[*] Starting frontend -> http://localhost:5173"
pushd "$FRONTEND" > /dev/null
npm run dev &
FRONTEND_PID=$!
popd > /dev/null

echo ""
echo "  Dev UI:  http://localhost:5173"
echo "  API:     http://localhost:8000"
echo "  Ctrl+C to stop both servers."
wait "$BACKEND_PID" "$FRONTEND_PID"
