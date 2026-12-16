# syntax=docker/dockerfile:1
# Multi-arch image (linux/arm64 for Oracle Ampere A1 & linux/amd64)

FROM node:22-bookworm-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Vite emits directly to ../src/t1fx/dashboard relative to /app/frontend
RUN mkdir -p /app/src/t1fx && npm run build

FROM ghcr.io/astral-sh/uv:0.6-python3.11-bookworm-slim AS runtime
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    T1FX_HOST=0.0.0.0 \
    T1FX_PORT=8000 \
    T1FX_PROXY_HEADERS=1 \
    T1FX_ARTIFACT_ROOT=/app/artifacts \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra ml --extra parquet --no-install-project

COPY configs/ configs/
COPY src/ src/
COPY --from=frontend-builder /app/src/t1fx/dashboard ./src/t1fx/dashboard

RUN uv sync --frozen --no-dev --extra ml --extra parquet

VOLUME ["/app/artifacts"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health/live || exit 1

CMD ["/app/.venv/bin/python", "-m", "t1fx.cli", "--artifacts", "/app/artifacts", "start"]
