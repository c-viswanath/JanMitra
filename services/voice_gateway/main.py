"""JanMitra Voice Gateway — FastAPI application (port 8009).

Lifespan:
  * Creates async DB engine + session factory (for conversation rows).
  * Creates async Redis client (for orchestrator state store if needed).
  * Creates ExotelClient (Fake by default; Real when JANMITRA_USE_REAL_EXOTEL=1).
  * Disposes all on shutdown.

Endpoints:
  POST /voice/exotel/incoming
  POST /voice/exotel/recording
  POST /voice/audio
  POST /voice/text
  GET  /voice/web-demo
  GET  /healthz
  GET  /readyz
  GET  /metrics
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shared.clients.db import get_settings, healthcheck, make_engine
from shared.clients.exotel import make_exotel_client
from shared.clients.redis_client import make_redis, redis_healthcheck
from shared.observability.logging import configure_logging
from shared.observability.metrics import metrics_app

from .router import readyz_checks, router

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(level=settings.log_level, service="voice-gateway")

    engine = make_engine()
    redis = make_redis()
    exotel_client = make_exotel_client()

    app.state.engine = engine
    app.state.redis = redis
    app.state.exotel_client = exotel_client

    log.info("voice_gateway.startup", port=8009)
    yield

    await engine.dispose()
    await redis.aclose()  # type: ignore[attr-defined]  # redis 8.0 stubs miss aclose on Redis[Any]
    log.info("voice_gateway.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="JanMitra Voice Gateway",
        version="0.1.0",
        description=(
            "Voice-first entry point for JanMitra citizen services. "
            "Handles Exotel webhooks, WebRTC audio, and text bypass for the demo."
        ),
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
        upstream = await readyz_checks()

        checks: dict[str, bool] = {
            "db": db_ok,
            "redis": redis_ok,
            **upstream,
        }
        all_ok = all(checks.values())
        if not all_ok:
            return JSONResponse({"status": "not ready", "checks": checks}, status_code=503)
        return {"status": "ready", "checks": checks}

    return app


app = create_app()
