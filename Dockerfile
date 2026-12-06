# Stage 1: Build React/Vite frontend
FROM node:22.12.0-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Minimal Python 3.12 runtime (no dev dependencies)
FROM python:3.12.8-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    BONDENGINE_FRONTEND_DIST=/app/frontend/dist \
    BONDENGINE_SAMPLES_DIR=/app/data/samples \
    BONDENGINE_BENCHMARK_PATH=/app/benchmarks/results.json

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY data/ ./data/
COPY benchmarks/ ./benchmarks/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN addgroup --system appuser && adduser --system --ingroup appuser appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" || exit 1

CMD ["uvicorn", "bondengine.api:app", "--host", "0.0.0.0", "--port", "8000"]
