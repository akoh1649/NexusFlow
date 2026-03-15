#!/bin/bash
set -e
cd "$(dirname "$0")"

echo ""
echo "  NexusFlow v19 - Starting"
echo ""

# Python test
python3 -c "import sys; sys.path.insert(0,'.'); from app.server import app; print('OK')" || {
    echo "[ERROR] Server failed to load"; exit 1
}
echo "[OK] Server code loaded"

# Dependencies
pip install -r requirements.txt -q
echo "[OK] Python dependencies ready"

# Frontend build — rebuild if src is newer than dist
NEED_BUILD=0
[ ! -f "frontend/dist/index.html" ] && NEED_BUILD=1
[ ! -d "frontend/node_modules" ]    && NEED_BUILD=1

if [ $NEED_BUILD -eq 0 ]; then
    if find frontend/src -newer frontend/dist/index.html -name "*.jsx" -o -name "*.js" 2>/dev/null | grep -q .; then
        NEED_BUILD=1
    fi
fi

if [ $NEED_BUILD -eq 1 ]; then
    echo "[3/4] Building frontend..."
    cd frontend
    [ ! -d "node_modules" ] && npm install --legacy-peer-deps
    npm run build
    cd ..
    echo "[OK] Frontend built"
else
    echo "[3/4] Frontend up-to-date"
fi

echo ""
echo "  Open http://localhost:8000 in your browser"
echo "  Press Ctrl+C to stop"
echo ""

python3 -m uvicorn app.server:app --host 0.0.0.0 --port 8000
