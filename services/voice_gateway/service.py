"""Voice gateway orchestration service.

Ties together three async legs:
  1. STT  — POST /transcribe  on asr-tts-service (port 8008)
  2. TURN — POST /conversations/{id}/turn  on orchestrator (port 8000)
  3. TTS  — POST /synthesize  on asr-tts-service (port 8008)

All cross-service calls use httpx.AsyncClient.  Latencies are logged (not
audio bytes or transcribed text at INFO level per CLAUDE.md §2).

Conversation rows use channel='voice'; creation delegates to the orchestrator
HTTP API so the DB write stays in one service.
"""

from __future__ import annotations

import os
import time
from typing import Any

import httpx
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from shared.clients.http_retry import fetch_with_retry
from shared.observability.voice_tracing import VoicePipelineTracer

log = structlog.get_logger(__name__)

ASR_TTS_URL: str = os.getenv("ASR_TTS_SERVICE_URL", "http://localhost:8008")
ORCHESTRATOR_URL: str = os.getenv("ORCHESTRATOR_SERVICE_URL", "http://localhost:8000")

# httpx timeout for upstream calls (seconds).
# read=240s tolerates the local OSS LLM path: qwen2.5:7b doing tool-calling can
# take ~60s per call on CPU, and a turn makes up to 2 LLM calls. Production
# (managed API, JANMITRA_VOICE_MODE=real) responds in low single-digit seconds.
_TIMEOUT = httpx.Timeout(connect=5.0, read=240.0, write=10.0, pool=5.0)


# ---------------------------------------------------------------------------
# Conversation management (direct DB — avoids adding a new orchestrator
# endpoint just for voice conversations).
# ---------------------------------------------------------------------------


async def create_voice_conversation(
    session: AsyncSession,
    language: str = "or",
) -> str:
    """INSERT a conversations row with channel='voice'; return UUID string."""
    result = await session.execute(
        text(
            "INSERT INTO conversations (channel, language_detected) "
            "VALUES ('voice', :lang) RETURNING conversation_id"
        ),
        {"lang": language},
    )
    conv_id = str(result.scalar_one())
    await session.commit()
    log.info("voice.conversation.created", conversation_id=conv_id, language=language)
    return conv_id


async def update_conversation_language(
    session: AsyncSession,
    conversation_id: str,
    language: str,
) -> None:
    """Back-fill language_detected once STT returns a detected language."""
    await session.execute(
        text(
            "UPDATE conversations SET language_detected = :lang "
            "WHERE conversation_id = :cid"
        ),
        {"lang": language, "cid": conversation_id},
    )
    await session.commit()


# ---------------------------------------------------------------------------
# STT
# ---------------------------------------------------------------------------


async def transcribe_audio(
    audio_bytes: bytes,
    source_language: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """POST raw audio bytes to asr-tts /transcribe.

    Returns the JSON body from the service, expected shape:
      {"text": "...", "language": "or", "confidence": 0.92}

    Log only byte-length and language — never the transcribed text at INFO.
    """
    t0 = time.monotonic()
    _client = client or httpx.AsyncClient(timeout=_TIMEOUT)
    close_after = client is None

    try:
        # asr-tts /transcribe expects multipart/form-data: audio (UploadFile)
        # + source_language (Form field). httpx builds the right body when
        # we pass `files=` for the upload and `data=` for the form fields.
        resp = await fetch_with_retry(
            _client, "POST",
            f"{ASR_TTS_URL}/transcribe",
            files={"audio": ("audio.webm", audio_bytes, "application/octet-stream")},
            data={"source_language": source_language},
        )
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
    finally:
        if close_after:
            await _client.aclose()

    latency_ms = int((time.monotonic() - t0) * 1000)
    # asr-tts returns `language_detected`; older fixtures used `language`.
    # Normalise so downstream callers can rely on a single key.
    detected = data.get("language_detected") or data.get("language") or source_language
    data["language_detected"] = detected
    log.info(
        "voice.stt.ok",
        audio_bytes=len(audio_bytes),
        language=source_language,
        detected_language=detected,
        latency_ms=latency_ms,
        # Do NOT log data["text"] — citizen utterance may contain PII.
    )
    return data


# ---------------------------------------------------------------------------
# Orchestrator turn
# ---------------------------------------------------------------------------


async def run_orchestrator_turn(
    conversation_id: str,
    user_text: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """POST to orchestrator /conversations/{id}/turn.

    Returns the JSON body, expected shape:
      {"conversation_id": "...", "assistant_text": "...", "language": "or"}

    Log only conversation_id and latency — not user_text or assistant_text
    at INFO (DEBUG logging is guarded by the caller).
    """
    t0 = time.monotonic()
    _client = client or httpx.AsyncClient(timeout=_TIMEOUT)
    close_after = client is None

    try:
        resp = await fetch_with_retry(
            _client, "POST",
            f"{ORCHESTRATOR_URL}/conversations/{conversation_id}/turn",
            json={"user_text": user_text},
        )
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
    finally:
        if close_after:
            await _client.aclose()

    latency_ms = int((time.monotonic() - t0) * 1000)
    log.info(
        "voice.orchestrator.ok",
        conversation_id=conversation_id,
        latency_ms=latency_ms,
    )
    return data


# ---------------------------------------------------------------------------
# TTS
# ---------------------------------------------------------------------------


async def synthesize_speech(
    text: str,
    language: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> bytes:
    """POST to asr-tts /synthesize; return WAV bytes.

    Log only byte-length of the response — not the text being synthesized.
    """
    t0 = time.monotonic()
    _client = client or httpx.AsyncClient(timeout=_TIMEOUT)
    close_after = client is None

    try:
        resp = await fetch_with_retry(
            _client, "POST",
            f"{ASR_TTS_URL}/synthesize",
            # asr-tts expects {text, target_language, voice?, conversation_id?}
            json={"text": text, "target_language": language},
        )
        resp.raise_for_status()
        wav_bytes = resp.content
    finally:
        if close_after:
            await _client.aclose()

    latency_ms = int((time.monotonic() - t0) * 1000)
    log.info(
        "voice.tts.ok",
        language=language,
        wav_bytes=len(wav_bytes),
        latency_ms=latency_ms,
    )
    return wav_bytes


# ---------------------------------------------------------------------------
# Full voice turn: audio → text → orchestrator → audio
# ---------------------------------------------------------------------------


async def process_voice_turn(
    audio_bytes: bytes,
    source_language: str,
    conversation_id: str,
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    audio_mime: str = "audio/webm",
) -> dict[str, Any]:
    """Execute a full voice round-trip and trace every stage to DB.

    Pipeline:
      1. gateway.received      (event, with audio bytes len)
      2. asr                   (stage, calls asr-tts /transcribe → Sarvam)
      3. orchestrator          (stage, calls orchestrator /turn)
      4. tts                   (stage, calls asr-tts /synthesize → OpenAI TTS)
      5. gateway.respond       (event)

    Each stage row lands in ``voice_turn_events``. Citizen + agent audio
    bytes land in ``message_audio``. Returns a dict the HTTP layer can
    serialize as JSON:
      {conversation_id, turn_no, user_text, assistant_text,
       language_detected, audio_bytes: bytes}
    """
    turn_no = await _next_turn_no(session_factory, conversation_id)
    tracer = VoicePipelineTracer(conversation_id, turn_no, session_factory)
    user_text = ""
    assistant_text = ""
    detected_lang = source_language
    reply_lang = source_language
    wav_bytes = b""

    try:
        await tracer.event(
            "gateway.received",
            audio_bytes=len(audio_bytes),
            source_language=source_language,
            mime=audio_mime,
        )
        # Persist citizen audio first — survives a mid-turn crash, so an
        # operator can replay the failing input from the DB.
        await tracer.save_audio("citizen", audio_bytes, mime=audio_mime)

        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            async with tracer.stage(
                "asr",
                audio_bytes=len(audio_bytes),
                source_language=source_language,
            ) as obs:
                stt_result = await transcribe_audio(
                    audio_bytes, source_language, client=http
                )
                user_text = stt_result.get("text", "")
                detected_lang = (
                    stt_result.get("language_detected") or source_language
                )
                obs["detected_language"] = detected_lang
                obs["user_text"] = user_text
                obs["latency_ms_inner"] = stt_result.get("latency_ms")
                obs["model"] = stt_result.get("model_used")

            if detected_lang != source_language:
                await update_conversation_language(session, conversation_id, detected_lang)

            async with tracer.stage(
                "orchestrator",
                user_text=user_text,
                detected_language=detected_lang,
            ) as obs:
                orch_result = await run_orchestrator_turn(
                    conversation_id, user_text, client=http
                )
                assistant_text = orch_result.get("assistant_text", "")
                reply_lang = orch_result.get("language", detected_lang)
                obs["assistant_text"] = assistant_text
                obs["reply_language"] = reply_lang

            async with tracer.stage(
                "tts",
                text=assistant_text,
                language=reply_lang,
            ) as obs:
                wav_bytes = await synthesize_speech(
                    assistant_text, reply_lang, client=http
                )
                obs["wav_bytes"] = len(wav_bytes)

        await tracer.save_audio("agent", wav_bytes, mime="audio/wav")
        await tracer.event(
            "gateway.respond",
            response_bytes=len(wav_bytes),
            user_text_len=len(user_text),
            assistant_text_len=len(assistant_text),
        )
    finally:
        # Flush even on exception so the failing stage is in DB.
        try:
            await tracer.flush()
        except Exception as flush_exc:
            log.warning(
                "voice.tracer.flush_failed",
                conversation_id=conversation_id,
                turn_no=turn_no,
                error_type=type(flush_exc).__name__,
                error_message=str(flush_exc)[:200],
            )

    return {
        "conversation_id": conversation_id,
        "turn_no": turn_no,
        "user_text": user_text,
        "assistant_text": assistant_text,
        "language_detected": detected_lang,
        "reply_language": reply_lang,
        "audio_bytes": wav_bytes,
    }


async def _next_turn_no(
    session_factory: async_sessionmaker[AsyncSession],
    conversation_id: str,
) -> int:
    """Compute the next ``turn_no`` for this conversation.

    Uses MAX(turn_no) over ``voice_turn_events`` (the most recent record
    of voice activity). Starts at 1 if no prior turns. Race conditions
    between concurrent turns on the same conversation are tolerable —
    the schema doesn't enforce uniqueness, and the dashboard always
    groups by ``(conversation_id, turn_no, started_at)``.
    """
    async with session_factory() as session:
        result = await session.execute(
            text(
                "SELECT COALESCE(MAX(turn_no), 0) + 1 "
                "FROM voice_turn_events WHERE conversation_id = :cid"
            ),
            {"cid": conversation_id},
        )
        return int(result.scalar_one())


# ---------------------------------------------------------------------------
# Health ping helpers (used by /readyz)
# ---------------------------------------------------------------------------


async def ping_upstream(url: str, path: str = "/healthz") -> bool:
    """Return True if GET {url}{path} responds 2xx within 3 s."""
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{url}{path}")
            return resp.is_success
    except Exception:
        return False


async def ping_asr_tts() -> bool:
    return await ping_upstream(ASR_TTS_URL)


async def ping_orchestrator() -> bool:
    return await ping_upstream(ORCHESTRATOR_URL)
