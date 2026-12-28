FROM node:22-alpine AS frontend
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src/ ./src/
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AGENTMESH_DB=:memory:
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 --no-create-home demo
COPY backend/*.py backend/
COPY deploy/public_demo.py deploy/public_demo.py
COPY --from=frontend /app/dist frontend/dist
USER 10001
EXPOSE 10000
CMD ["sh","-c","exec python -m uvicorn deploy.public_demo:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --limit-concurrency 48 --no-access-log"]
