"""Tests for WhisperASRClient (shared/clients/whisper_asr.py).

Requires: faster-whisper >= 1.0, soundfile >= 0.12, numpy.
Tests that need the actual model are marked @pytest.mark.slow and skipped
by default in CI.  All other tests either mock the model or generate
synthetic audio in-process.
"""

from __future__ import annotations

import importlib
import struct
import sys
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Availability guard — skip the whole module if faster-whisper is absent.
# ---------------------------------------------------------------------------
_faster_whisper_available = importlib.util.find_spec("faster_whisper") is not None
_soundfile_available = importlib.util.find_spec("soundfile") is not None

pytestmark = pytest.mark.skipif(
    not (_faster_whisper_available and _soundfile_available),
    reason="faster-whisper and/or soundfile not installed; skipping WhisperASRClient tests",
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_silence_wav(duration_ms: int = 1000, sample_rate: int = 16000) -> bytes:
    """Return a minimal valid WAV containing PCM silence."""
    num_samples = sample_rate * duration_ms // 1000
    num_channels = 1
    bits_per_sample = 16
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
        1,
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


@pytest.fixture
def silence_wav() -> bytes:
    """1-second silent WAV at 16 kHz."""
    return _make_silence_wav(duration_ms=1000, sample_rate=16000)


# ---------------------------------------------------------------------------
# Test 1: Lazy model load — instantiation must NOT load the model
# ---------------------------------------------------------------------------


def test_lazy_load_does_not_load_model() -> None:
    """WhisperASRClient.__init__ must not trigger model download or loading."""
    from shared.clients.whisper_asr import WhisperASRClient

    with patch("shared.clients.whisper_asr.WhisperASRClient._load_model") as mock_load:
        client = WhisperASRClient(model_size="base")
        mock_load.assert_not_called()
        # Internal model handle stays None until first transcribe
        assert client._model is None


# ---------------------------------------------------------------------------
# Test 2: transcribe() on a 1-second silent WAV returns required fields
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.asyncio
async def test_transcribe_returns_required_fields(silence_wav: bytes) -> None:
    """transcribe() on real audio returns a dict with all required keys."""
    from shared.clients.whisper_asr import WhisperASRClient

    client = WhisperASRClient(model_size="tiny")  # smallest/fastest for tests
    result = await client.transcribe(silence_wav, source_language="en")

    assert isinstance(result, dict)
    for key in ("text", "language_detected", "confidence", "model_used", "latency_ms"):
        assert key in result, f"missing key '{key}' in result"

    assert isinstance(result["text"], str)
    assert isinstance(result["language_detected"], str)
    assert 0.0 <= result["confidence"] <= 1.0
    assert "whisper" in result["model_used"].lower()
    assert isinstance(result["latency_ms"], int)
    assert result["latency_ms"] >= 0


# ---------------------------------------------------------------------------
# Test 3: source_language is forwarded as 'language' kwarg to model.transcribe
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_language_hint_forwarded(silence_wav: bytes) -> None:
    """source_language='hi' is passed as language='hi' to the underlying model."""
    from shared.clients.whisper_asr import WhisperASRClient

    # Build a fake segment with the minimal attributes Whisper returns
    fake_segment = MagicMock()
    fake_segment.text = "test"
    fake_segment.avg_logprob = -0.2

    fake_info = MagicMock()
    fake_info.language = "hi"

    fake_model = MagicMock()
    fake_model.transcribe.return_value = (iter([fake_segment]), fake_info)

    client = WhisperASRClient(model_size="base")
    client._model = fake_model  # type: ignore[assignment]  # inject mock

    result = await client.transcribe(silence_wav, source_language="hi")

    # Verify the model was called with language="hi"
    call_kwargs: dict[str, Any] = fake_model.transcribe.call_args.kwargs
    assert call_kwargs.get("language") == "hi", (
        f"expected language='hi', got {call_kwargs.get('language')!r}"
    )
    assert result["language_detected"] == "hi"


# ---------------------------------------------------------------------------
# Test 4: PII logging — Aadhaar digits must not appear in log output
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pii_not_logged(silence_wav: bytes, capsys: pytest.CaptureFixture[str]) -> None:
    """Transcribed text containing Aadhaar numbers must not appear in logs."""
    import structlog

    from shared.clients.whisper_asr import WhisperASRClient

    aadhaar_text = "My Aadhaar is 1234 5678 9012 please help"

    fake_segment = MagicMock()
    fake_segment.text = aadhaar_text
    fake_segment.avg_logprob = -0.1

    fake_info = MagicMock()
    fake_info.language = "en"

    fake_model = MagicMock()
    fake_model.transcribe.return_value = (iter([fake_segment]), fake_info)

    # Configure structlog to write to stdout so capsys can capture it
    structlog.configure(
        processors=[structlog.dev.ConsoleRenderer()],
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
    )

    client = WhisperASRClient(model_size="base")
    client._model = fake_model  # type: ignore[assignment]

    await client.transcribe(silence_wav, source_language="en")

    captured = capsys.readouterr()
    combined = captured.out + captured.err

    # The raw 12-digit Aadhaar string must not appear in any log output
    assert "123456789012" not in combined.replace(" ", "")
    assert "1234 5678 9012" not in combined

    # Restore canonical logging after test (avoids structlog capsys leak)
    from shared.observability.logging import configure_logging

    configure_logging()
