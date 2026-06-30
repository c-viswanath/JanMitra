"""audit-service FastAPI application (port 8007)."""
from __future__ import annotations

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
    settings = get_settings()
    configure_logging(level=settings.log_level, service="audit")
    engine = make_engine()
    redis = make_redis()
    app.state.engine = engine
    app.state.redis = redis
    log.info("audit.startup", port=8007)
    yield
    await engine.dispose()
    await redis.close()
    log.info("audit.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="JanMitra Audit Service",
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
            return JSONResponse(
                {"status": "not ready", "db": db_ok, "redis": redis_ok},
                status_code=503,
            )
        return {"status": "ready", "db": True, "redis": True}

    return app


app = create_app()
