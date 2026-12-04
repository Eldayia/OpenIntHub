# syntax=docker/dockerfile:1
# OpenINT Hub backend image (API and worker share it).
# Build from the repository root:
#   docker build -f backend/Dockerfile .

# ---------------------------------------------------------------------------
# Stage 1: builder. Resolve and install the dependencies into a venv with uv.
# ---------------------------------------------------------------------------
FROM python:3.13-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies only: this layer stays cached while the code changes.
# --frozen installs exactly what uv.lock pins, --no-dev keeps the test and
# lint toolchain out of the image, and --no-cache keeps the layer small and
# the build working with or without BuildKit.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv venv /opt/venv \
    && UV_PROJECT_ENVIRONMENT=/opt/venv uv sync --frozen --no-dev --no-install-project --no-cache

# ---------------------------------------------------------------------------
# Stage 2: runtime. Slim image with the venv, running as non-root.
# ---------------------------------------------------------------------------
FROM python:3.13-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

# curl: HEALTHCHECK and debugging. tzdata: honour TZ.
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
    && apt-get install -y --no-install-recommends curl tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system appuser \
    && useradd --system --gid appuser --no-create-home --home-dir /app \
       --shell /usr/sbin/nologin appuser

WORKDIR /app

COPY --from=builder --chown=appuser:appuser /opt/venv /opt/venv
COPY --chown=appuser:appuser backend/app ./app
COPY --chown=appuser:appuser backend/alembic.ini ./alembic.ini
# Migrations (`alembic upgrade head`) and the seed data (`python -m
# app.services.seeding`) run from the image.
COPY --chown=appuser:appuser backend/migrations ./migrations
COPY --chown=appuser:appuser data ./data

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -sf http://127.0.0.1:8000/api/v1/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
