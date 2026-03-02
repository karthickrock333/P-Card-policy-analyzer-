#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# run_local.sh — Start HD SKYE Multi-Agent system locally
# ─────────────────────────────────────────────────────────────────────────────
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# ── Check .env ────────────────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
    echo "⚠  .env not found. Copying from .env.example..."
    cp .env.example .env
    echo "✏  Please edit .env with your GCP credentials and re-run."
    exit 1
fi

# ── Check Redis ───────────────────────────────────────────────────────────────
echo "🔍 Checking Redis..."
if ! redis-cli ping > /dev/null 2>&1; then
    echo "⚠  Redis not running. Starting via Docker..."
    docker run -d --name skye-redis -p 6379:6379 redis:7-alpine
    sleep 2
fi
echo "✅ Redis: OK"

# ── Python venv ───────────────────────────────────────────────────────────────
if [ ! -d ".venv" ]; then
    echo "🐍 Creating virtual environment..."
    python3 -m venv .venv
fi
source .venv/bin/activate

# ── Install dependencies ──────────────────────────────────────────────────────
echo "📦 Installing Python dependencies..."
pip install -q -r requirements.txt

# ── GCP Auth ─────────────────────────────────────────────────────────────────
echo "🔑 GCP auth check..."
if ! gcloud auth application-default print-access-token > /dev/null 2>&1; then
    echo "⚠  No ADC found. Running: gcloud auth application-default login"
    gcloud auth application-default login
fi
echo "✅ GCP Auth: OK"

# ── Build frontend ────────────────────────────────────────────────────────────
if [ ! -d "frontend/dist" ]; then
    echo "🎨 Building frontend..."
    cd frontend
    npm install --silent
    npm run build --silent
    cd ..
    echo "✅ Frontend built."
fi

# ── Mode selection ────────────────────────────────────────────────────────────
MODE="${1:-fastapi}"

if [ "$MODE" = "adk" ]; then
    echo ""
    echo "🤖 Starting with Google ADK Web UI..."
    echo "   ADK Web UI: http://localhost:8080"
    echo ""
    cd backend && adk web
elif [ "$MODE" = "adk-api" ]; then
    echo ""
    echo "🚀 Starting ADK API Server (FastAPI compatible)..."
    echo "   API: http://localhost:8000"
    echo ""
    cd backend && adk api_server --port 8000
else
    echo ""
    echo "🚀 Starting FastAPI backend..."
    echo "   Backend API: http://localhost:8000"
    echo "   Frontend:    http://localhost:5173 (run: cd frontend && npm run dev)"
    echo "   API Docs:    http://localhost:8000/docs"
    echo ""
    uvicorn backend.api.main:app --reload --host 0.0.0.0 --port 8000
fi
