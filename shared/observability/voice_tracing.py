"""Step-by-step tracer for the JanMitra voice pipeline.

A turn flows through ~7 stages across 3 services:

    gateway.received -> asr.sarvam.start -> asr.sarvam.ok
                     -> orchestrator.start -> orchestrator.ok
                     -> tts.openai.start -> tts.openai.ok
                     -> gateway.respond

Every stage emits a structlog line AND a row in ``voice_turn_events``,
keyed by ``(conversation_id, turn_no, stage)``. Failures capture
``error_type`` + ``error_message`` so a stuck "Transcribing..." UI can
always be traced back to the exact stage that died.

Audio bytes (citizen WebM in, agent WAV out) are persisted to
``message_audio`` so they can be replayed during audit / debugging /
demoes without re-running the live call.

Usage
-----
    tracer = VoicePipelineTracer(conversation_id, turn_no, session)
    async with tracer.stage("asr.sarvam", audio_bytes=len(audio)):
        result = await sarvam.transcribe(audio, "or")
    await tracer.save_audio("citizen", audio_bytes, mime="audio/webm")
    await tracer.flush()

Logging contract
----------------
* Never log decrypted PII, raw audio bytes, or the full transcript at
  INFO level. The tracer logs only metadata (bytes, latency, language,
  detected language, model, ok/fail). Transcript text only appears at
  DEBUG and is passed through ``redact_text``.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from shared.observability.redaction import redact_text

log = structlog.get_logger(__name__)

# Stage names — keep these stable; dashboards + tests filter on them.
GATEWAY_RECEIVED = "gateway.received"
ASR_START = "asr.start"
ASR_OK = "asr.ok"
ORCH_START = "orchestrator.start"
ORCH_OK = "orchestrator.ok"
TTS_START = "tts.start"
TTS_OK = "tts.ok"
GATEWAY_RESPOND = "gateway.respond"


# JSON-safe view of arbitrary kwargs — strips bytes, redacts text fields,
# stringifies anything else exotic so JSONB serialization can't fail.
def _safe_meta(meta: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in meta.items():
        if isinstance(v, bytes | bytearray):
            out[f"{k}_bytes"] = len(v)
            continue
        if isinstance(v, str) and k in {"text", "user_text", "assistant_text", "transcript"}:
            out[k + "_redacted"] = redact_text(v)[:200]
            out[k + "_len"] = len(v)
            continue
        if isinstance(v, str | int | float | bool) or v is None:
            out[k] = v
            continue
        # Last resort: stringify so JSON dump always succeeds.
        try:
            json.dumps(v)
            out[k] = v
        except (TypeError, ValueError):
            out[k] = repr(v)[:200]
    return out


Role = Literal["citizen", "agent"]


class VoicePipelineTracer:
    """Per-turn tracer; instantiate once at the top of the voice handler."""

    def __init__(
        self,
        conversation_id: str,
        turn_no: int,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self.conversation_id = conversation_id
        self.turn_no = turn_no
        self._session_factory = session_factory
        self._pending: list[dict[str, Any]] = []
        # Bind a logger so every stage line carries the same correlation
        # keys without us having to re-pass them.
        self._log = log.bind(
            conversation_id=conversation_id,
            turn_no=turn_no,
        )

    # ---------------------------------------------------------------- stages
    @asynccontextmanager
    async def stage(self, name: str, **meta: Any) -> AsyncIterator[dict[str, Any]]:
        """Wrap a pipeline step. Logs start, then ok or fail; persists a row.

        The yielded dict can be mutated by the caller to attach
        observations available only after the work runs (e.g. detected
        language). Those land in the ``metadata`` JSONB column.
        """
        observed: dict[str, Any] = {}
        started_at = time.time()
        t0 = time.perf_counter()
        self._log.info(f"voice.{name}.start", **_safe_meta(meta))
        try:
            yield observed
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            err_type = type(exc).__name__
            err_msg = _extract_error_message(exc)
            self._log.warning(
                f"voice.{name}.fail",
                duration_ms=duration_ms,
                error_type=err_type,
                error_message=err_msg,
                **_safe_meta(meta),
            )
            self._pending.append(
                {
                    "stage": name,
                    "started_at": started_at,
                    "duration_ms": duration_ms,
                    "ok": False,
                    "error_type": err_type,
                    "error_message": err_msg,
                    "metadata": _safe_meta({**meta, **observed}),
                }
            )
            raise
        duration_ms = int((time.perf_counter() - t0) * 1000)
        self._log.info(
            f"voice.{name}.ok",
            duration_ms=duration_ms,
            **_safe_meta({**meta, **observed}),
        )
        self._pending.append(
            {
                "stage": name,
                "started_at": started_at,
                "duration_ms": duration_ms,
                "ok": True,
                "error_type": None,
                "error_message": None,
                "metadata": _safe_meta({**meta, **observed}),
            }
        )

    async def event(self, name: str, **meta: Any) -> None:
        """Record a one-shot (zero-duration) event — e.g. ``gateway.received``."""
        started_at = time.time()
        self._log.info(f"voice.{name}", **_safe_meta(meta))
        self._pending.append(
            {
                "stage": name,
                "started_at": started_at,
                "duration_ms": 0,
                "ok": True,
                "error_type": None,
                "error_message": None,
                "metadata": _safe_meta(meta),
            }
        )

    # ---------------------------------------------------------------- audio
    async def save_audio(
        self,
        role: Role,
        audio_bytes: bytes,
        *,
        mime: str,
        duration_ms: int | None = None,
        sample_rate_hz: int | None = None,
    ) -> None:
        """Persist citizen or agent audio bytes for the current turn."""
        if not audio_bytes:
            return
        async with self._session_factory() as session:
            await session.execute(
                text(
                    "INSERT INTO message_audio "
                    "(audio_id, conversation_id, turn_no, role, mime_type, "
                    " audio_bytes, bytes_len, sample_rate_hz, duration_ms) "
                    "VALUES (:audio_id, :cid, :tn, :role, :mime, "
                    "        :bytes, :blen, :sr, :dur)"
                ),
                {
                    "audio_id": str(uuid.uuid4()),
                    "cid": self.conversation_id,
                    "tn": self.turn_no,
                    "role": role,
                    "mime": mime,
                    "bytes": audio_bytes,
                    "blen": len(audio_bytes),
                    "sr": sample_rate_hz,
                    "dur": duration_ms,
                },
            )
            await session.commit()
        self._log.info(
            "voice.audio.saved",
            role=role,
            mime=mime,
            bytes=len(audio_bytes),
            duration_ms=duration_ms,
        )

    # ---------------------------------------------------------------- flush
    async def flush(self) -> None:
        """Batch-insert all pending stage rows into ``voice_turn_events``.

        Called in the handler's ``finally`` so even a mid-turn exception
        leaves a complete trace behind.
        """
        if not self._pending:
            return
        rows = self._pending
        self._pending = []
        async with self._session_factory() as session:
            for row in rows:
                await session.execute(
                    text(
                        "INSERT INTO voice_turn_events "
                        "(event_id, conversation_id, turn_no, stage, started_at, "
                        " duration_ms, ok, error_type, error_message, metadata) "
                        "VALUES (:event_id, :cid, :tn, :stage, to_timestamp(:start), "
                        "        :dur, :ok, :et, :em, CAST(:meta AS jsonb))"
                    ),
                    {
                        "event_id": str(uuid.uuid4()),
                        "cid": self.conversation_id,
                        "tn": self.turn_no,
                        "stage": row["stage"],
                        "start": row["started_at"],
                        "dur": row["duration_ms"],
                        "ok": row["ok"],
                        "et": row["error_type"],
                        "em": row["error_message"],
                        "meta": json.dumps(row["metadata"] or {}),
                    },
                )
            await session.commit()


def _extract_error_message(exc: BaseException) -> str:
    """Pull the most-specific human message out of an exception.

    Handles httpx.HTTPStatusError (body), Sarvam BadRequestError (body),
    and falls back to ``str(exc)``.
    """
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict) and isinstance(err.get("message"), str):
            return str(err["message"])[:500]
    resp = getattr(exc, "response", None)
    if resp is not None:
        text_body = getattr(resp, "text", None)
        if isinstance(text_body, str) and text_body:
            return text_body[:500]
    return str(exc)[:500]


# Fire-and-forget helper for events outside a tracer (e.g. background tasks).
def fire_and_forget(coro: Any) -> None:
    """Schedule ``coro`` on the current loop; swallow exceptions."""
    import contextlib

    with contextlib.suppress(RuntimeError):
        asyncio.get_running_loop().create_task(coro)


__all__ = [
    "ASR_OK",
    "ASR_START",
    "GATEWAY_RECEIVED",
    "GATEWAY_RESPOND",
    "ORCH_OK",
    "ORCH_START",
    "TTS_OK",
    "TTS_START",
    "Role",
    "VoicePipelineTracer",
    "fire_and_forget",
]
