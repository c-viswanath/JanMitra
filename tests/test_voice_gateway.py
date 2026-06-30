"""Tests for voice-gateway service (port 8009).

Covers:
  POST /voice/text             — text bypass (creates / continues conversation)
  POST /voice/audio            — multipart audio → STT → orchestrator → TTS → WAV
  POST /voice/exotel/incoming  — Exotel in-progress webhook
  POST /voice/exotel/recording — Exotel recording-completed webhook
  GET  /voice/web-demo         — self-contained HTML demo page
  log discipline               — audio bytes / utterances never appear in INFO logs
"""

from __future__ import annotations

import io
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from services.voice_gateway.deps import get_session
from services.voice_gateway.main import create_app
from shared.clients.exotel import _FAKE_WAV_BYTES, FakeExotelClient

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Minimal 44-byte WAV the fake ASR-TTS service always returns for TTS.
_TTS_WAV_BYTES: bytes = _FAKE_WAV_BYTES

# Canned orchestrator JSON response.
_ORCH_REPLY: dict[str, Any] = {
    "conversation_id": "PLACEHOLDER",
    "assistant_text": "KALIA ଯୋଜନା ଛୋଟ ଓ 限ント ଚାଷୀଙ୍କ ପାଇଁ।",
    "language": "or",
}

# Canned STT JSON response.
_STT_REPLY: dict[str, Any] = {
    "text": "KALIA ବିଷୟରେ କୁହ",
    "language": "or",
    "confidence": 0.94,
}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def voice_client(engine, session_factory) -> httpx.AsyncClient:  # type: ignore[type-arg]
    """ASGI test client with:
    - DB session overridden to use the test container.
    - FakeExotelClient injected via app.state.
    - FakeRedis injected (not strictly needed by most tests, but avoids
      the lifespan from connecting to a real Redis).
    """
    import fakeredis.aioredis as fake_aioredis  # type: ignore[import-untyped]

    app = create_app()

    async def _override_session():  # type: ignore[return]
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    app.state.engine = engine
    app.state.redis = fake_aioredis.FakeRedis(decode_responses=True)
    app.state.exotel_client = FakeExotelClient()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Test 1: POST /voice/text — new conversation, happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_voice_text_creates_conversation_and_returns_reply(
    voice_client: httpx.AsyncClient,
    engine: Any,
) -> None:
    """POST /voice/text without a conversation_id must:
    - Create a conversations row (channel='voice').
    - Call the orchestrator HTTP endpoint.
    - Return conversation_id + assistant_text.
    """
    # Patch run_orchestrator_turn in router.py (where it is imported and called)
    # so that the ASGI test client's post() method is unaffected.
    with patch(
        "services.voice_gateway.router.run_orchestrator_turn",
        new_callable=AsyncMock,
        return_value=_ORCH_REPLY,
    ):
        resp = await voice_client.post(
            "/voice/text",
            json={"user_text": "KALIA ବିଷୟରେ କୁହ", "language": "or"},
        )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "conversation_id" in body
    assert body["conversation_id"]  # non-empty UUID string

    # assistant_text comes from the mocked orchestrator reply.
    assert "assistant_text" in body
    assert body["assistant_text"] == _ORCH_REPLY["assistant_text"]
    assert body["language"] == "or"

    # Confirm a conversations row was written to the DB.
    async with engine.connect() as conn:
        row = await conn.execute(
            text(
                "SELECT channel, language_detected "
                "FROM conversations WHERE conversation_id = :cid"
            ),
            {"cid": body["conversation_id"]},
        )
        record = row.mappings().one()
    assert record["channel"] == "voice"
    assert record["language_detected"] == "or"


# ---------------------------------------------------------------------------
# Test 2: POST /voice/text — existing conversation_id is forwarded
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_voice_text_existing_conversation(
    voice_client: httpx.AsyncClient,
    session_factory: Any,
) -> None:
    """If conversation_id is supplied the endpoint must NOT create a new row
    and must call the orchestrator with the supplied id.
    """
    # Pre-create a conversation row directly.
    async with session_factory() as sess:
        result = await sess.execute(
            text(
                "INSERT INTO conversations (channel, language_detected) "
                "VALUES ('voice', 'or') RETURNING conversation_id"
            )
        )
        existing_id = str(result.scalar_one())
        await sess.commit()

    captured_ids: list[str] = []

    async def _fake_run_turn(conversation_id: str, user_text: str, **kwargs: Any) -> dict[str, Any]:
        captured_ids.append(conversation_id)
        return {**_ORCH_REPLY, "conversation_id": conversation_id}

    with patch(
        "services.voice_gateway.router.run_orchestrator_turn",
        new_callable=AsyncMock,
        side_effect=_fake_run_turn,
    ):
        resp = await voice_client.post(
            "/voice/text",
            json={
                "user_text": "ମୋ ଗ୍ରୀଭାନ୍ସ ଷ୍ଟାଟସ ଦେଖ",
                "language": "or",
                "conversation_id": existing_id,
            },
        )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["conversation_id"] == existing_id

    # The orchestrator must have been called with the existing conversation id.
    assert len(captured_ids) == 1
    assert captured_ids[0] == existing_id


# ---------------------------------------------------------------------------
# Test 3: POST /voice/audio — multipart WAV → STT → orchestrator → TTS → WAV
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_voice_audio_wav_flow(voice_client: httpx.AsyncClient) -> None:
    """Multipart audio upload must:
    - Call STT (transcribe_audio) with the raw bytes.
    - Call orchestrator (run_orchestrator_turn).
    - Call TTS (synthesize_speech).
    - Return audio/wav response body.
    - Echo conversation_id in X-Conversation-Id header.
    """
    call_order: list[str] = []

    async def _fake_transcribe(bhashini_or_bytes: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        call_order.append("stt")
        return _STT_REPLY

    async def _fake_run_turn(conversation_id: str, user_text: str, **kwargs: Any) -> dict[str, Any]:
        call_order.append("orchestrator")
        return _ORCH_REPLY

    async def _fake_synthesize(text_: str, language: str, **kwargs: Any) -> bytes:
        call_order.append("tts")
        return _TTS_WAV_BYTES

    with (
        patch(
            "services.voice_gateway.service.transcribe_audio",
            new_callable=AsyncMock,
            side_effect=_fake_transcribe,
        ),
        patch(
            "services.voice_gateway.service.run_orchestrator_turn",
            new_callable=AsyncMock,
            side_effect=_fake_run_turn,
        ),
        patch(
            "services.voice_gateway.service.synthesize_speech",
            new_callable=AsyncMock,
            side_effect=_fake_synthesize,
        ),
    ):
        audio_file = io.BytesIO(_FAKE_WAV_BYTES)
        resp = await voice_client.post(
            "/voice/audio",
            files={"audio": ("test.wav", audio_file, "audio/wav")},
            data={"source_language": "or"},
        )

    assert resp.status_code == 200, resp.text
    # /voice/audio now returns JSON {conversation_id, user_text, assistant_text,
    # audio_base64, ...} so the admin-ui can update the transcript without a
    # second round-trip. Audio still arrives — base64-encoded.
    assert resp.headers.get("content-type", "").startswith("application/json")
    body = resp.json()
    assert body["conversation_id"]
    assert body["audio_base64"]  # non-empty
    assert body["audio_mime"] == "audio/wav"
    assert "turn_no" in body and isinstance(body["turn_no"], int)
    assert body["user_text"] is not None
    assert body["assistant_text"] is not None

    # STT → orchestrator → TTS in that order.
    assert call_order == ["stt", "orchestrator", "tts"]


# ---------------------------------------------------------------------------
# Test 4: POST /voice/exotel/incoming — in-progress → creates conversation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_exotel_incoming_in_progress_creates_conversation(
    voice_client: httpx.AsyncClient,
    engine: Any,
) -> None:
    """In-progress Exotel webhook must create a conversations row and return
    a record directive (action='record') with a conversation_id.
    """
    form_data = {
        "CallSid": "test-call-sid-001",
        "CallStatus": "in-progress",
        "From": "+919000000001",
        "To": "+914422000000",
    }

    resp = await voice_client.post("/voice/exotel/incoming", data=form_data)

    assert resp.status_code == 200, resp.text
    # Must be TwiML XML — Exotel/Twilio will not parse JSON responses.
    assert resp.headers["content-type"].startswith("application/xml")
    body = resp.text
    assert body.startswith("<?xml")
    assert "<Record" in body
    # Action URL must round-trip the conversation_id back to /exotel/recording.
    assert "conversation_id=" in body
    conv_id = resp.headers.get("X-JanMitra-Conversation-Id")
    assert conv_id, "conversation_id missing from response header"

    # Confirm DB row.
    async with engine.connect() as conn:
        row = await conn.execute(
            text(
                "SELECT channel FROM conversations WHERE conversation_id = :cid"
            ),
            {"cid": conv_id},
        )
        record = row.mappings().one()
    assert record["channel"] == "voice"


# ---------------------------------------------------------------------------
# Test 5: POST /voice/exotel/recording — completed → pipeline runs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_exotel_recording_completed_dispatches_to_pipeline(
    voice_client: httpx.AsyncClient,
) -> None:
    """Recording-completed webhook must:
    - Fetch the recording via FakeExotelClient (returns _FAKE_WAV_BYTES).
    - Run STT → orchestrator → TTS chain.
    - Return action='play' directive with a conversation_id.
    """
    call_order: list[str] = []

    async def _fake_transcribe(bhashini_or_bytes: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        call_order.append("stt")
        return _STT_REPLY

    async def _fake_run_turn(conversation_id: str, user_text: str, **kwargs: Any) -> dict[str, Any]:
        call_order.append("orchestrator")
        return _ORCH_REPLY

    async def _fake_synthesize(text_: str, language: str, **kwargs: Any) -> bytes:
        call_order.append("tts")
        return _TTS_WAV_BYTES

    form_data = {
        "CallSid": "test-call-sid-002",
        "CallStatus": "completed",
        "RecordingUrl": "http://example.com/recordings/rec.wav",
        "RecordingDuration": "10",
        "From": "+919000000002",
        "To": "+914422000000",
    }

    with (
        patch(
            "services.voice_gateway.service.transcribe_audio",
            new_callable=AsyncMock,
            side_effect=_fake_transcribe,
        ),
        patch(
            "services.voice_gateway.service.run_orchestrator_turn",
            new_callable=AsyncMock,
            side_effect=_fake_run_turn,
        ),
        patch(
            "services.voice_gateway.service.synthesize_speech",
            new_callable=AsyncMock,
            side_effect=_fake_synthesize,
        ),
    ):
        resp = await voice_client.post("/voice/exotel/recording", data=form_data)

    assert resp.status_code == 200, resp.text
    # TwiML XML, not JSON — Exotel/Twilio contract.
    assert resp.headers["content-type"].startswith("application/xml")
    body = resp.text
    assert body.startswith("<?xml")
    # Phase 3 has no MinIO upload yet → falls back to <Say>; Phase 4 will use <Play>.
    assert "<Say" in body or "<Play" in body
    conv_id = resp.headers.get("X-JanMitra-Conversation-Id")
    assert conv_id, "conversation_id missing from response header"

    # Full pipeline was exercised.
    assert call_order == ["stt", "orchestrator", "tts"]


# ---------------------------------------------------------------------------
# Test 6: GET /voice/web-demo — serves HTML with MediaRecorder
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_web_demo_serves_html(voice_client: httpx.AsyncClient) -> None:
    """GET /voice/web-demo must return 200 text/html containing MediaRecorder
    and mic-capture JS (so we know it's a real voice demo page, not a stub).
    """
    resp = await voice_client.get("/voice/web-demo")

    assert resp.status_code == 200, resp.text
    ct = resp.headers.get("content-type", "")
    assert "text/html" in ct

    html = resp.text
    # Must contain the JS browser API the demo relies on.
    assert "MediaRecorder" in html
    # Must have an audio element for playback.
    assert "<audio" in html
    # Must reference /voice/audio or /voice/text endpoints.
    assert "/voice/audio" in html or "/voice/text" in html


# ---------------------------------------------------------------------------
# Test 7: No audio bytes / transcribed text in INFO-level logs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_no_audio_bytes_in_logs(
    voice_client: httpx.AsyncClient,
    caplog: Any,
) -> None:
    """INFO-level log records must not contain raw audio data.

    The actual transcribed text ('KALIA ବିଷୟରେ କୁହ') and the TTS text must
    NOT appear in structlog output at INFO level.  Only safe fields like
    byte-lengths, conversation_id, and latency_ms should be logged.
    """
    import logging

    async def _fake_transcribe(bhashini_or_bytes: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return _STT_REPLY

    async def _fake_run_turn(conversation_id: str, user_text: str, **kwargs: Any) -> dict[str, Any]:
        return _ORCH_REPLY

    async def _fake_synthesize(text_: str, language: str, **kwargs: Any) -> bytes:
        return _TTS_WAV_BYTES

    with (
        caplog.at_level(logging.INFO),
        patch(
            "services.voice_gateway.service.transcribe_audio",
            new_callable=AsyncMock,
            side_effect=_fake_transcribe,
        ),
        patch(
            "services.voice_gateway.service.run_orchestrator_turn",
            new_callable=AsyncMock,
            side_effect=_fake_run_turn,
        ),
        patch(
            "services.voice_gateway.service.synthesize_speech",
            new_callable=AsyncMock,
            side_effect=_fake_synthesize,
        ),
    ):
        audio_file = io.BytesIO(_FAKE_WAV_BYTES)
        await voice_client.post(
            "/voice/audio",
            files={"audio": ("test.wav", audio_file, "audio/wav")},
            data={"source_language": "or"},
        )

    # Collect all INFO+ log record messages and attribute values.
    log_text = " ".join(
        str(r.getMessage()) + " " + str(r.__dict__)
        for r in caplog.records
        if r.levelno >= logging.INFO
    )

    # The transcribed citizen utterance text must not leak into INFO logs.
    assert _STT_REPLY["text"] not in log_text, (
        "Transcribed citizen utterance found in INFO logs — PII leak!"
    )

    # Raw WAV bytes must not appear as a string literal in logs.
    assert "RIFF" not in log_text, (
        "WAV header bytes found in INFO logs — raw audio leaked!"
    )

    # TTS text (assistant reply) must not appear in INFO logs.
    assert _ORCH_REPLY["assistant_text"] not in log_text, (
        "Assistant TTS text found in INFO logs!"
    )
