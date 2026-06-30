"""JanMitra ASR/TTS Service FastAPI application (port 8008).

Provides:
  POST /transcribe   — Bhashini ASR: audio → text
  POST /synthesize   — Bhashini TTS: text → WAV audio
  POST /detect-language — Bhashini language ID: audio → BCP-47 code

Attaches a BhashiniClient to app.state.bhashini at startup via
make_bhashini_client().  The client is chosen by JANMITRA_VOICE_MODE:
  fake (default) → FakeBhashiniClient
  oss            → OpenSourceBhashiniClient (faster-whisper + piper-tts)
  real           → RealBhashiniClient (requires BHASHINI_API_KEY)
JANMITRA_USE_REAL_BHASHINI=1 still works as a back-compat alias for 'real'.
"""
from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shared.clients.bhashini import (
    OpenSourceBhashiniClient,
    RealBhashiniClient,
    make_bhashini_client,
)
from shared.clients.db import get_settings, healthcheck, make_engine
from shared.observability.logging import configure_logging
from shared.observability.metrics import metrics_app

from .router import router

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(level=settings.log_level, service="asr_tts")
    # Database engine (used by agent_actions writes).
    engine = make_engine()
    app.state.engine = engine

    # Bhashini client — mode driven by JANMITRA_VOICE_MODE env var.
    voice_mode = os.getenv("JANMITRA_VOICE_MODE", "fake").lower().strip()
    app.state.bhashini = make_bhashini_client()

    # Log chosen mode + model identifiers for observability.
    extra: dict[str, str] = {}
    if isinstance(app.state.bhashini, OpenSourceBhashiniClient):
        extra["whisper_model_size"] = os.getenv("WHISPER_MODEL_SIZE", "base")
        extra["piper_voices_dir"] = os.getenv(
            "PIPER_VOICES_DIR",
            "~/.cache/janmitra/models/piper",
        )
    elif isinstance(app.state.bhashini, RealBhashiniClient):
        extra["bhashini_pipeline_url"] = os.getenv(
            "BHASHINI_PIPELINE_URL",
            "https://dhruva-api.bhashini.gov.in",
        )

    log.info(
        "asr_tts.startup",
        port=8008,
        voice_mode=voice_mode,
        bhashini_client=type(app.state.bhashini).__name__,
        **extra,
    )
    yield
    # Graceful shutdown: close httpx session on RealBhashiniClient.
    if isinstance(app.state.bhashini, RealBhashiniClient):
        await app.state.bhashini.close()
    await engine.dispose()
    log.info("asr_tts.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="JanMitra ASR/TTS Service",
        version="0.1.0",
        description=(
            "Bhashini-backed speech transcription (ASR) and synthesis (TTS) "
            "for JanMitra voice-first citizen services. "
            "Supports Odia, Hindi, English, Santali (and Kui/Ho via Fake client)."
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
        ok = await healthcheck(request.app.state.engine)
        if not ok:
            return JSONResponse({"status": "not ready"}, status_code=503)
        return {"status": "ready"}

    return app


app = create_app()
