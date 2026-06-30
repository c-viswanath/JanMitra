"""Tests for the OpenAI ASR client and its integration into OpenSourceBhashiniClient.

No live API calls — the OpenAI client is mocked.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from shared.clients.openai_asr import DEFAULT_MODEL, OpenAIASRClient


def test_default_model_is_mini() -> None:
    """Default to gpt-4o-mini-transcribe (the cheapest tier)."""
    client = OpenAIASRClient(api_key="sk-test")
    assert client._model == DEFAULT_MODEL == "gpt-4o-mini-transcribe"


def test_model_override_via_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JANMITRA_OPENAI_ASR_MODEL", "whisper-1")
    client = OpenAIASRClient(api_key="sk-test")
    assert client._model == "whisper-1"


def test_constructor_override_wins() -> None:
    client = OpenAIASRClient(model="gpt-4o-transcribe", api_key="sk-test")
    assert client._model == "gpt-4o-transcribe"


def test_lazy_client_no_key_required_at_construction() -> None:
    """Should NOT raise just because we constructed without a key.

    Key is read lazily on first transcribe(), so tests can mock the client.
    """
    OpenAIASRClient()  # no key, no env — must not raise


@pytest.mark.asyncio
async def test_transcribe_calls_openai_with_normalised_args() -> None:
    """transcribe() should pass the audio bytes + language hint + model name
    correctly to the OpenAI SDK, and normalise the response."""
    asr = OpenAIASRClient(api_key="sk-test")

    fake_resp = MagicMock()
    fake_resp.text = "मेरा KALIA पैसा नहीं मिला"
    fake_resp.language = "hi"

    fake_openai = MagicMock()
    fake_openai.audio.transcriptions.create = AsyncMock(return_value=fake_resp)
    asr._client = fake_openai  # inject the mock, bypass _get_client()

    result = await asr.transcribe(b"\x00\x01\x02fake_audio", source_language="hi")

    assert result["text"] == "मेरा KALIA पैसा नहीं मिला"
    assert result["language_detected"] == "hi"
    assert result["model_used"] == "gpt-4o-mini-transcribe"
    assert isinstance(result["latency_ms"], int)
    assert result["latency_ms"] >= 0
    # OpenAI's basic response doesn't expose confidence — must be None.
    assert result["confidence"] is None

    # Verify the SDK call shape
    _, kwargs = fake_openai.audio.transcriptions.create.call_args
    assert kwargs["model"] == "gpt-4o-mini-transcribe"
    assert kwargs["response_format"] == "json"
    assert kwargs["language"] == "hi"
    # The file must be a file-like object with a .name attribute (the SDK
    # uses the filename to infer MIME type).
    sent_file = kwargs["file"]
    assert hasattr(sent_file, "read")
    assert sent_file.name.endswith(".webm")


@pytest.mark.asyncio
async def test_transcribe_omits_language_when_unknown() -> None:
    """When source_language is 'auto' or empty, do not pass language kwarg
    (OpenAI rejects unknown ISO codes)."""
    asr = OpenAIASRClient(api_key="sk-test")
    fake_resp = MagicMock(text="hello", language="en")
    fake_openai = MagicMock()
    fake_openai.audio.transcriptions.create = AsyncMock(return_value=fake_resp)
    asr._client = fake_openai

    await asr.transcribe(b"x", source_language="auto")
    _, kwargs = fake_openai.audio.transcriptions.create.call_args
    assert "language" not in kwargs

    await asr.transcribe(b"x", source_language="")
    _, kwargs = fake_openai.audio.transcriptions.create.call_args
    assert "language" not in kwargs


@pytest.mark.asyncio
async def test_transcribe_handles_unsupported_language_with_prompt() -> None:
    """Odia ('or') isn't in OpenAI's transcription language allowlist.
    Instead of sending the code (which 400s), we inject a `prompt` that
    names the language so OpenAI can bias auto-detection."""
    asr = OpenAIASRClient(api_key="sk-test")
    fake_resp = MagicMock(text="ନମସ୍କାର", language="or")
    fake_openai = MagicMock()
    fake_openai.audio.transcriptions.create = AsyncMock(return_value=fake_resp)
    asr._client = fake_openai

    await asr.transcribe(b"x", source_language="or")
    _, kwargs = fake_openai.audio.transcriptions.create.call_args
    # No `language` kwarg (would 400)
    assert "language" not in kwargs
    # But a prompt naming Odia
    assert kwargs.get("prompt", "").lower().__contains__("odia")


@pytest.mark.asyncio
async def test_transcribe_supported_language_still_passed_through() -> None:
    """Sanity: Hindi IS in OpenAI's allowlist, so language=hi should be sent."""
    asr = OpenAIASRClient(api_key="sk-test")
    fake_resp = MagicMock(text="नमस्ते", language="hi")
    fake_openai = MagicMock()
    fake_openai.audio.transcriptions.create = AsyncMock(return_value=fake_resp)
    asr._client = fake_openai

    await asr.transcribe(b"x", source_language="hi")
    _, kwargs = fake_openai.audio.transcriptions.create.call_args
    assert kwargs.get("language") == "hi"
    assert "prompt" not in kwargs


@pytest.mark.asyncio
async def test_oss_bhashini_uses_openai_backend_when_env_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JANMITRA_ASR_BACKEND=openai must route OpenSourceBhashiniClient
    through OpenAIASRClient instead of WhisperASRClient."""
    from shared.clients.bhashini import OpenSourceBhashiniClient
    from shared.clients.openai_asr import OpenAIASRClient

    monkeypatch.setenv("JANMITRA_ASR_BACKEND", "openai")
    client = OpenSourceBhashiniClient()
    asr = client._get_whisper()  # lazy load
    assert isinstance(asr, OpenAIASRClient)


@pytest.mark.asyncio
async def test_oss_bhashini_defaults_to_local_whisper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without JANMITRA_ASR_BACKEND set, the wrapper falls back to WhisperASRClient."""
    from shared.clients.bhashini import OpenSourceBhashiniClient

    monkeypatch.delenv("JANMITRA_ASR_BACKEND", raising=False)
    client = OpenSourceBhashiniClient()
    asr = client._get_whisper()
    # We don't import WhisperASRClient at module level to keep this test
    # runnable even without faster-whisper installed; check class name instead.
    assert type(asr).__name__ == "WhisperASRClient"
