FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source
COPY backend/ ./backend/
COPY .env.example .env.example

# Copy pre-built frontend (run: cd frontend && npm run build first)
# COPY frontend/dist ./dist/

EXPOSE 8000

# Run via FastAPI (recommended for Cloud Run)
CMD ["uvicorn", "backend.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

# ── Alternative: run via ADK ──────────────────────────────────────────────────
# CMD ["adk", "api_server", "--port", "8000"]
