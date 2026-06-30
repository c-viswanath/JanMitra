"""social-registry-service FastAPI application (port 8001)."""
from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shared.clients.db import get_settings, healthcheck, make_engine
from shared.observability.logging import configure_logging
from shared.observability.metrics import metrics_app

from .router import router

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(level=settings.log_level, service="social-registry")
    engine = make_engine()
    app.state.engine = engine
    app.state.pii_key = settings.janmitra_pii_key
    log.info("social_registry.startup", port=8001)
    yield
    await engine.dispose()
    log.info("social_registry.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="JanMitra Social Registry Service",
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
        ok = await healthcheck(request.app.state.engine)
        if not ok:
            return JSONResponse({"status": "not ready"}, status_code=503)
        return {"status": "ready"}

    return app


app = create_app()
