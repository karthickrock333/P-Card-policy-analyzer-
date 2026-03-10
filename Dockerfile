# ─── Build Stage ─────────────────────────────────────────────
FROM node:20-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# ─── Runtime Stage ───────────────────────────────────────────
FROM python:3.11-slim
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . ./agentic_code/
COPY --from=frontend-build /app/frontend/dist ./agentic_code/frontend/dist

ENV PYTHONPATH=/app
EXPOSE 8080

CMD ["uvicorn", "agentic_code.main:app", "--host", "0.0.0.0", "--port", "8080"]
