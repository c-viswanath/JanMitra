# Shared Python service Dockerfile for all JanMitra backend services.
# Parameterized via build args so a single file serves all 11 Python services.
#
# Usage:
#   docker build --build-arg SERVICE_MODULE=services.orchestrator.main \
#                --build-arg PORT=8000 \
#                -t janmitra-orchestrator .
#
# The BUILD_CONTEXT arg controls which service subdirectory is copied.
# Defaults to the full monorepo layout — override only for slimmer images.
#
# Non-root user: uid/gid 1000 (nodejs parity if ever co-located).

ARG PYTHON_VERSION=3.12
ARG SERVICE_MODULE=services.orchestrator.main
ARG PORT=8000

# ── Stage 1: dependency install ───────────────────────────────────────────────
FROM python:${PYTHON_VERSION}-slim AS deps

# Install uv via the official install script (single layer, no pip bloat)
COPY --from=ghcr.io/astral-sh/uv:0.4.30 /uv /usr/local/bin/uv
COPY --from=ghcr.io/astral-sh/uv:0.4.30 /uvx /usr/local/bin/uvx

ENV UV_SYSTEM_PYTHON=0 \
    UV_NO_CACHE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Copy lockfile + manifest first for layer-cache efficiency
COPY pyproject.toml uv.lock ./

# Install production deps only (--no-dev) into /app/.venv
RUN uv sync --frozen --no-dev --no-install-project

# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:${PYTHON_VERSION}-slim AS runtime

ARG SERVICE_MODULE
ARG PORT

# Re-copy uv into runtime stage (needed for CMD)
COPY --from=ghcr.io/astral-sh/uv:0.4.30 /uv /usr/local/bin/uv

ENV UV_SYSTEM_PYTHON=0 \
    UV_NO_CACHE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=${PORT}

# Install curl for HEALTHCHECK (slim has none)
RUN apt-get update && apt-get install -y --no-install-recommends curl && \
    rm -rf /var/lib/apt/lists/*

# Create non-root user uid=1000
RUN groupadd --gid 1000 appgroup && \
    useradd --uid 1000 --gid appgroup --shell /bin/bash --create-home appuser

WORKDIR /app

# Copy pre-built virtualenv from deps stage
COPY --from=deps /app/.venv ./.venv
COPY --from=deps /app/pyproject.toml /app/uv.lock ./

# Copy application source — shared library + all services + db assets
COPY shared/ ./shared/
COPY services/ ./services/
COPY db/migrations/ ./db/migrations/
COPY db/seed/ ./db/seed/

# Ensure the venv is on PATH so `uv run` finds it immediately
ENV PATH="/app/.venv/bin:$PATH"

RUN chown -R appuser:appgroup /app
USER appuser

EXPOSE ${PORT}

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:${PORT}/healthz || exit 1

# uv run ensures the venv is active; uvicorn is installed inside it
CMD uv run uvicorn ${SERVICE_MODULE}:app \
        --host 0.0.0.0 \
        --port ${PORT} \
        --workers 1 \
        --log-config /dev/null
