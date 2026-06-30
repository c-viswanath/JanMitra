"""auth-service FastAPI application (port 8010).

Lifespan:
  1. configure_logging
  2. validate JWT_SECRET exists (raises on missing)
  3. make_engine → app.state.engine
  4. make_redis → app.state.redis
  5. on shutdown: dispose engine, close redis
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shared.clients.db import get_settings, healthcheck, make_engine
from shared.clients.redis_client import make_redis, redis_healthcheck
from shared.observability.logging import configure_logging
from shared.observability.metrics import metrics_app

from .router import router

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Fail fast if JWT_SECRET is absent.
    if not os.environ.get("JWT_SECRET"):
        raise RuntimeError("JWT_SECRET environment variable is required but not set")

    settings = get_settings()
    configure_logging(level=settings.log_level, service="auth")

    engine = make_engine()
    redis = make_redis()
    app.state.engine = engine
    app.state.redis = redis

    log.info("auth.startup", port=8010)
    yield

    await engine.dispose()
    await redis.aclose()  # type: ignore[attr-defined]
    log.info("auth.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="JanMitra Auth Service",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(router)
    app.mount("/metrics", metrics_app())

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    async def readyz(request: Request) -> Any:
        db_ok = await healthcheck(request.app.state.engine)
        redis_ok = await redis_healthcheck(request.app.state.redis)
        if not db_ok or not redis_ok:
            return JSONResponse({"status": "not ready"}, status_code=503)
        return {"status": "ready"}

    return app


app = create_app()
