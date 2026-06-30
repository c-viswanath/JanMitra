"""Tests for asr-tts-service.

Happy-path and security tests for:
  POST /transcribe       — multipart audio → TranscribeResponse
  POST /synthesize       — JSON body → audio/wav (or base64 JSON)
  POST /detect-language  — multipart audio → DetectLanguageResponse
  Agent-action DB write  — conversation_id triggers agent_actions insert
  PII safety             — no audio bytes appear in log records
"""
from __future__ import annotations

import base64
import io
import json
import logging
import struct
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from services.asr_tts.deps import get_session
from services.asr_tts.main import create_app
from shared.clients.bhashini import _FAKE_TRANSCRIPTIONS, FakeBhashiniClient

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_minimal_wav(duration_ms: int = 50, sample_rate: int = 16000) -> bytes:
    """Return a tiny valid PCM WAV for upload tests (avoids 0-byte rejection)."""
    num_samples = sample_rate * duration_ms // 1000
    bits_per_sample = 16
    num_channels = 1
    byte_rate = sample_rate * num_channels * bits_per_sample // 8
    block_align = num_channels * bits_per_sample // 8
    data_size = num_samples * block_align
    chunk_size = 36 + data_size

    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        chunk_size,
        b"WAVE",
        b"fmt ",
        16,
        1,              # PCM
        num_channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b"data",
        data_size,
    )
    silence = b"\x00" * data_size
    return header + silence


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def asr_client(engine, session_factory) -> AsyncIterator[httpx.AsyncClient]:
    """ASGI test client with FakeBhashiniClient and overridden DB session."""
    app = create_app()

    async def _override_session():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    app.state.engine = engine
    # Inject FakeBhashiniClient unconditionally — never make real Bhashini calls.
    app.state.bhashini = FakeBhashiniClient()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Helper: insert a voice conversation row so agent_actions FK is satisfied
# ---------------------------------------------------------------------------

async def _create_voice_conversation(session) -> str:
    """Insert a conversations row (channel='voice') and return its UUID string."""
    conv_id = str(uuid.uuid4())
    await session.execute(
        text(
            """
            INSERT INTO conversations
                (conversation_id, channel, language_detected, started_at)
            VALUES
                (:cid, 'voice', 'or', NOW())
            """
        ),
        {"cid": conv_id},
    )
    await session.commit()
    return conv_id


# ---------------------------------------------------------------------------
# 1. test_transcribe_returns_canned_odia
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_transcribe_returns_canned_odia(asr_client: httpx.AsyncClient) -> None:
    """POST /transcribe with Odia source language returns the FakeClient canned phrase."""
    wav_bytes = _make_minimal_wav()
    resp = await asr_client.post(
        "/transcribe",
        files={"audio": ("audio.wav", io.BytesIO(wav_bytes), "audio/wav")},
        data={"source_language": "or"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["text"] == _FAKE_TRANSCRIPTIONS["or"]
    assert body["language_detected"] == "or"
    assert 0.0 <= body["confidence"] <= 1.0
    assert body["latency_ms"] >= 0
    assert "model_used" in body


# ---------------------------------------------------------------------------
# 2. test_transcribe_hindi
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_transcribe_hindi(asr_client: httpx.AsyncClient) -> None:
    """POST /transcribe with Hindi source language returns Hindi canned phrase."""
    wav_bytes = _make_minimal_wav()
    resp = await asr_client.post(
        "/transcribe",
        files={"audio": ("audio.wav", io.BytesIO(wav_bytes), "audio/wav")},
        data={"source_language": "hi"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["text"] == _FAKE_TRANSCRIPTIONS["hi"]
    assert body["language_detected"] == "hi"


# ---------------------------------------------------------------------------
# 3. test_synthesize_returns_wav_bytes
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_synthesize_returns_wav_bytes(asr_client: httpx.AsyncClient) -> None:
    """POST /synthesize returns audio/wav with valid RIFF header (≥ 44 bytes)."""
    payload = {
        "text": "ନମସ୍କାର",
        "target_language": "or",
        "voice": "female",
    }
    resp = await asr_client.post("/synthesize", json=payload)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "audio/wav"
    body = resp.content
    assert len(body) >= 44, "WAV response too short to contain a valid RIFF header"
    assert body[:4] == b"RIFF", "Response body does not start with RIFF magic"


# ---------------------------------------------------------------------------
# 4. test_synthesize_base64_format
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_synthesize_base64_format(asr_client: httpx.AsyncClient) -> None:
    """POST /synthesize?format=base64 returns JSON with audio_b64 field."""
    payload = {
        "text": "ନମସ୍କାର",
        "target_language": "or",
    }
    resp = await asr_client.post("/synthesize?format=base64", json=payload)
    assert resp.status_code == 200
    assert "application/json" in resp.headers["content-type"]
    body = resp.json()
    assert "audio_b64" in body, "Expected audio_b64 key in base64 response"
    assert "audio_format" in body
    assert "sample_rate" in body
    # The base64 payload must decode to a valid RIFF WAV (≥ 44 bytes).
    decoded = base64.b64decode(body["audio_b64"])
    assert len(decoded) >= 44
    assert decoded[:4] == b"RIFF"


# ---------------------------------------------------------------------------
# 5. test_detect_language_returns_or
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_detect_language_returns_or(asr_client: httpx.AsyncClient) -> None:
    """POST /detect-language returns 'or' per FakeBhashiniClient stub."""
    wav_bytes = _make_minimal_wav()
    resp = await asr_client.post(
        "/detect-language",
        files={"audio": ("audio.wav", io.BytesIO(wav_bytes), "audio/wav")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["language_detected"] == "or"
    assert 0.0 <= body["confidence"] <= 1.0


# ---------------------------------------------------------------------------
# 6. test_transcribe_with_conversation_id_writes_agent_action
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_transcribe_with_conversation_id_writes_agent_action(
    asr_client: httpx.AsyncClient,
    session_factory,
) -> None:
    """Passing a valid conversation_id writes an agent_actions row with tool_name='asr_transcribe'.

    Uses session_factory directly (not the session fixture) so that:
    - The conversation row is fully committed and visible to the service's own session.
    - The agent_action row written by the service (in its own session) is visible on read-back.
    - No shared-transaction teardown conflicts occur.
    """
    # Insert a conversations row that the service's DB session can see.
    conv_id = str(uuid.uuid4())
    async with session_factory() as setup_sess:
        await setup_sess.execute(
            text(
                """
                INSERT INTO conversations
                    (conversation_id, channel, language_detected, started_at)
                VALUES
                    (:cid, 'voice', 'or', NOW())
                """
            ),
            {"cid": conv_id},
        )
        await setup_sess.commit()

    wav_bytes = _make_minimal_wav()
    resp = await asr_client.post(
        "/transcribe",
        files={"audio": ("audio.wav", io.BytesIO(wav_bytes), "audio/wav")},
        data={"source_language": "or", "conversation_id": conv_id},
    )
    assert resp.status_code == 200

    # Query via a fresh session so we see the committed agent_actions row.
    async with session_factory() as read_sess:
        row = await read_sess.execute(
            text(
                """
                SELECT tool_name, tool_input, tool_output
                FROM agent_actions
                WHERE conversation_id = :cid
                  AND tool_name = 'asr_transcribe'
                LIMIT 1
                """
            ),
            {"cid": conv_id},
        )
        result = row.fetchone()

    assert result is not None, "Expected an agent_actions row for asr_transcribe"
    assert result.tool_name == "asr_transcribe"

    # tool_input must carry safe metadata only — not raw audio bytes.
    tool_input = result.tool_input  # asyncpg returns dict for jsonb columns
    if isinstance(tool_input, str):
        tool_input = json.loads(tool_input)
    assert "source_language" in tool_input
    assert "audio_bytes_len" in tool_input
    # Transcribed text must NOT appear in the stored action (PII guard).
    assert "text" not in tool_input

    tool_output = result.tool_output
    if isinstance(tool_output, str):
        tool_output = json.loads(tool_output)
    assert "language_detected" in tool_output
    assert "text" not in tool_output


# ---------------------------------------------------------------------------
# 7. test_no_audio_bytes_in_logs
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_no_audio_bytes_in_logs(
    asr_client: httpx.AsyncClient,
    caplog,
) -> None:
    """Audio bytes (base64-encoded strings > 200 chars) must not appear in log records.

    Verifies the CLAUDE.md hard rule: never log decrypted/raw PII, and
    specifically that voice audio is not echoed into structured logs.
    """
    wav_bytes = _make_minimal_wav(duration_ms=200)  # produce a larger payload

    with caplog.at_level(logging.DEBUG):
        resp = await asr_client.post(
            "/transcribe",
            files={"audio": ("audio.wav", io.BytesIO(wav_bytes), "audio/wav")},
            data={"source_language": "or"},
        )

    assert resp.status_code == 200

    # Scan all captured log record strings for suspiciously long base64 tokens.
    for record in caplog.records:
        message = record.getMessage()
        # A base64-encoded audio snippet of > 200 chars is a strong signal
        # that raw audio bytes leaked into the log stream.
        words = message.split()
        for word in words:
            assert len(word) <= 200, (
                f"Suspected raw audio bytes in log record (word length {len(word)} > 200): "
                f"record={record.name!r}"
            )
