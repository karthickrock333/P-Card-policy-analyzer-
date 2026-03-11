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

COPY . ./p_card_policy_agent/
COPY --from=frontend-build /app/frontend/dist ./p_card_policy_agent/frontend/dist

ENV PYTHONPATH=/app
EXPOSE 8080

CMD ["uvicorn", "p_card_policy_agent.main:app", "--host", "0.0.0.0", "--port", "8080"]
