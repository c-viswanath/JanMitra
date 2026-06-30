"""notification-service FastAPI application (port 8006).

Lifespan:
  1. configure_logging
  2. make_redis → app.state.redis
  3. app.state.recent = deque(maxlen=100)
  4. start_subscriber background task
  5. on shutdown: cancel task, close Redis
"""
from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shared.clients.db import get_settings
from shared.clients.redis_client import make_redis, redis_healthcheck
from shared.observability.logging import configure_logging
from shared.observability.metrics import metrics_app

from .router import router
from .subscriber import start_subscriber

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(level=settings.log_level, service="notification")

    redis = make_redis()
    app.state.redis = redis
    recent: deque[dict[str, Any]] = deque(maxlen=100)
    app.state.recent = recent

    task = asyncio.create_task(start_subscriber(app))
    app.state.subscriber_task = task

    log.info("notification.startup", port=8006)
    yield

    # --- shutdown ---
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await redis.aclose()  # type: ignore[attr-defined]
    log.info("notification.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="JanMitra Notification Service",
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
        ok = await redis_healthcheck(request.app.state.redis)
        if not ok:
            return JSONResponse({"status": "not ready"}, status_code=503)
        return {"status": "ready"}

    return app


app = create_app()
