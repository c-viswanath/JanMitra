"""Tests for OSS voice stack wiring in shared/clients/bhashini.py.

Covers:
  1. make_bhashini_client(mode='fake')  → FakeBhashiniClient
  2. make_bhashini_client() with JANMITRA_VOICE_MODE=oss → OpenSourceBhashiniClient
  3. OpenSourceBhashiniClient.transcribe() delegates to inner whisper_client
  4. OpenSourceBhashiniClient.synthesize() delegates to inner piper_client
  5. make_bhashini_client() with JANMITRA_USE_REAL_BHASHINI=1 back-compat → RealBhashiniClient
"""
from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from shared.clients.bhashini import (
    FakeBhashiniClient,
    OpenSourceBhashiniClient,
    RealBhashiniClient,
    make_bhashini_client,
)

# ---------------------------------------------------------------------------
# 1. Factory — explicit mode argument
# ---------------------------------------------------------------------------

def test_make_bhashini_client_fake_explicit() -> None:
    """make_bhashini_client(mode='fake') returns FakeBhashiniClient."""
    client = make_bhashini_client(mode="fake")
    assert isinstance(client, FakeBhashiniClient)


def test_make_bhashini_client_default_is_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no env vars set, factory defaults to FakeBhashiniClient."""
    monkeypatch.delenv("JANMITRA_VOICE_MODE", raising=False)
    monkeypatch.delenv("JANMITRA_USE_REAL_BHASHINI", raising=False)
    client = make_bhashini_client()
    assert isinstance(client, FakeBhashiniClient)


# ---------------------------------------------------------------------------
# 2. Factory — JANMITRA_VOICE_MODE=oss via monkeypatch
# ---------------------------------------------------------------------------

def test_make_bhashini_client_oss_via_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """JANMITRA_VOICE_MODE=oss selects OpenSourceBhashiniClient."""
    monkeypatch.setenv("JANMITRA_VOICE_MODE", "oss")
    monkeypatch.delenv("JANMITRA_USE_REAL_BHASHINI", raising=False)
    client = make_bhashini_client()
    assert isinstance(client, OpenSourceBhashiniClient)


def test_make_bhashini_client_oss_explicit() -> None:
    """make_bhashini_client(mode='oss') returns OpenSourceBhashiniClient."""
    client = make_bhashini_client(mode="oss")
    assert isinstance(client, OpenSourceBhashiniClient)


# ---------------------------------------------------------------------------
# 3. Delegation — transcribe() calls inner whisper_client
# ---------------------------------------------------------------------------

def test_oss_bhashini_transcribe_delegates_to_whisper() -> None:
    """OpenSourceBhashiniClient.transcribe() calls whisper_client.transcribe()."""
    fake_result: dict[str, Any] = {
        "text": "ନମସ୍କାର",
        "language_detected": "or",
        "confidence": 0.91,
        "model_used": "faster-whisper-base",
        "latency_ms": 350,
    }
    mock_whisper = MagicMock()
    mock_whisper.transcribe = AsyncMock(return_value=fake_result)

    # Pass a mock piper too so _get_piper() is never called in this test
    mock_piper = MagicMock()

    client = OpenSourceBhashiniClient(
        whisper_client=mock_whisper,
        piper_client=mock_piper,
    )

    audio_bytes = b"\x00" * 100
    result = asyncio.run(
        client.transcribe(audio_bytes, source_language="or")
    )

    mock_whisper.transcribe.assert_called_once_with(audio_bytes, "or")
    assert result["text"] == "ନମସ୍କାର"
    assert result["language_detected"] == "or"


# ---------------------------------------------------------------------------
# 4. Delegation — synthesize() calls inner piper_client
# ---------------------------------------------------------------------------

def test_oss_bhashini_synthesize_delegates_to_piper() -> None:
    """OpenSourceBhashiniClient.synthesize() calls piper_client.synthesize()."""
    fake_result: dict[str, Any] = {
        "audio": b"\x00" * 44,
        "audio_format": "wav",
        "sample_rate": 22050,
        "model_used": "hi_IN-priyamvada-medium",
        "latency_ms": 500,
    }
    mock_piper = MagicMock()
    mock_piper.synthesize = AsyncMock(return_value=fake_result)
    mock_whisper = MagicMock()

    client = OpenSourceBhashiniClient(
        whisper_client=mock_whisper,
        piper_client=mock_piper,
    )

    result = asyncio.run(
        client.synthesize("ନମସ୍କାର", target_language="or", voice="female")
    )

    mock_piper.synthesize.assert_called_once_with("ନମସ୍କାର", "or", "female")
    assert result["audio_format"] == "wav"
    assert result["model_used"] == "hi_IN-priyamvada-medium"


# ---------------------------------------------------------------------------
# 5. Back-compat: JANMITRA_USE_REAL_BHASHINI=1 → RealBhashiniClient
# ---------------------------------------------------------------------------

def test_make_bhashini_client_real_back_compat(monkeypatch: pytest.MonkeyPatch) -> None:
    """JANMITRA_USE_REAL_BHASHINI=1 still selects RealBhashiniClient."""
    monkeypatch.delenv("JANMITRA_VOICE_MODE", raising=False)
    monkeypatch.setenv("JANMITRA_USE_REAL_BHASHINI", "1")
    client = make_bhashini_client()
    assert isinstance(client, RealBhashiniClient)
