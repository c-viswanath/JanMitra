"""JanMitra Orchestrator — FastAPI HTTP service (port 8000).

This module exposes the orchestrator as an HTTP API so that voice-gateway
and other cross-process callers can drive conversations without embedding
the orchestrator logic themselves.

The CLI in cli.py is unchanged and continues to work independently.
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
from shared.clients.llm import LLMClient, make_llm_client
from shared.clients.redis_client import make_redis, redis_healthcheck
from shared.observability.logging import configure_logging
from shared.observability.metrics import metrics_app

from .graph import JanMitraGraph
from .router import router
from .state_store import RedisStateStore

log = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# LLM factory — mirrors cli.py _make_llm() exactly so env var behaviour
# is consistent whether entering via CLI or HTTP.
# ---------------------------------------------------------------------------


def _make_llm() -> LLMClient:
    """Build LLMClient: Ollama when JANMITRA_LOCAL_LLM=1, else Anthropic/Google.

    Note: compare against "1" explicitly — `if os.getenv(...)` would be truthy
    for the string "0" too, which would keep Ollama on when the operator set
    JANMITRA_LOCAL_LLM=0 to switch to the managed API.
    """
    if os.getenv("JANMITRA_LOCAL_LLM", "").strip() == "1":
        from ._local_llm import LocalOllamaClient  # DEV ONLY

        return LocalOllamaClient()
    return make_llm_client()


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(level=settings.log_level, service="orchestrator")

    engine = make_engine()
    redis = make_redis()
    state_store = RedisStateStore(redis)
    llm = _make_llm()

    graph = JanMitraGraph(llm=llm, engine=engine, state_store=state_store)

    app.state.engine = engine
    app.state.redis = redis
    app.state.state_store = state_store
    app.state.graph = graph

    log.info("orchestrator.startup", port=8000)
    yield

    await engine.dispose()
    await redis.aclose()  # type: ignore[attr-defined]
    log.info("orchestrator.shutdown")


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------


def create_app() -> FastAPI:
    app = FastAPI(
        title="JanMitra Orchestrator HTTP API",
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
