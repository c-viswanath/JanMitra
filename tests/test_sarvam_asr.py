"""Tests for the Sarvam AI ASR client + OSS-wrapper routing.

The Sarvam SDK is mocked — no live calls.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from shared.clients.sarvam_asr import DEFAULT_MODEL, SarvamASRClient


def test_default_model() -> None:
    assert DEFAULT_MODEL == "saaras:v3"
    assert SarvamASRClient(api_key="sk-test")._model == "saaras:v3"


def test_lazy_no_key_required_at_construction() -> None:
    SarvamASRClient()  # must not raise


@pytest.mark.asyncio
async def test_transcribe_maps_odia_to_od_in() -> None:
    """source_language='or' → Sarvam wants language_code='od-IN'."""
    asr = SarvamASRClient(api_key="sk-test")
    fake_resp = MagicMock()
    fake_resp.transcript = "ନମସ୍କାର"
    fake_resp.language_code = "od-IN"
    fake_resp.language_probability = 0.97

    fake_sdk = MagicMock()
    fake_sdk.speech_to_text.transcribe.return_value = fake_resp
    asr._client = fake_sdk

    result = await asr.transcribe(b"\x00\x01fake_audio", source_language="or")

    _, kwargs = fake_sdk.speech_to_text.transcribe.call_args
    assert kwargs["model"] == "saaras:v3"
    assert kwargs["mode"] == "transcribe"
    assert kwargs["language_code"] == "od-IN"

    assert result["text"] == "ନମସ୍କାର"
    # 'od-IN' must be normalised back to 'or' (our internal ISO code).
    assert result["language_detected"] == "or"
    assert result["confidence"] == pytest.approx(0.97)
    assert result["model_used"] == "saaras:v3"


@pytest.mark.asyncio
async def test_transcribe_drops_language_for_unknown_hint() -> None:
    """Unsupported hint (e.g. 'sat') → omit language_code, let Sarvam detect."""
    asr = SarvamASRClient(api_key="sk-test")
    fake_resp = MagicMock(transcript="text", language_code="hi-IN", language_probability=0.8)
    fake_sdk = MagicMock()
    fake_sdk.speech_to_text.transcribe.return_value = fake_resp
    asr._client = fake_sdk

    await asr.transcribe(b"x", source_language="sat")
    _, kwargs = fake_sdk.speech_to_text.transcribe.call_args
    assert "language_code" not in kwargs


@pytest.mark.asyncio
async def test_transcribe_maps_hindi_english() -> None:
    asr = SarvamASRClient(api_key="sk-test")
    fake_resp = MagicMock(transcript="नमस्ते", language_code="hi-IN", language_probability=1.0)
    fake_sdk = MagicMock()
    fake_sdk.speech_to_text.transcribe.return_value = fake_resp
    asr._client = fake_sdk

    await asr.transcribe(b"x", source_language="hi")
    _, k = fake_sdk.speech_to_text.transcribe.call_args
    assert k["language_code"] == "hi-IN"

    fake_sdk.speech_to_text.transcribe.reset_mock()
    await asr.transcribe(b"x", source_language="en")
    _, k = fake_sdk.speech_to_text.transcribe.call_args
    assert k["language_code"] == "en-IN"


@pytest.mark.asyncio
async def test_oss_bhashini_routes_to_sarvam(monkeypatch: pytest.MonkeyPatch) -> None:
    """JANMITRA_ASR_BACKEND=sarvam must route via SarvamASRClient."""
    from shared.clients.bhashini import OpenSourceBhashiniClient
    from shared.clients.sarvam_asr import SarvamASRClient as _SAC

    monkeypatch.setenv("JANMITRA_ASR_BACKEND", "sarvam")
    client = OpenSourceBhashiniClient()
    asr = client._get_whisper()
    assert isinstance(asr, _SAC)
