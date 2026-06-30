"""Tests for PiperTTSClient (shared/clients/piper_tts.py).

Test categories:
  1. Construction does NOT load voices (no disk I/O, no piper import).
  2. Voice map honours fallback: 'or' resolves to the hi_IN voice.
  3. synth on 'en' returns valid WAV (RIFF header, length > 100 bytes).
     Marked @pytest.mark.slow — requires piper-tts installed + model downloaded.
  4. Missing voice file raises PiperVoiceNotInstalled with helpful message.
"""

from __future__ import annotations

import struct
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from shared.clients.piper_tts import (
    _DEFAULT_LANGUAGE_VOICE_MAP,
    PiperTTSClient,
    PiperVoiceNotInstalled,
    _pcm_to_wav,
)

# ---------------------------------------------------------------------------
# Test 1: Construction does not load voices
# ---------------------------------------------------------------------------

def test_construction_does_not_load_voices(tmp_path: Path) -> None:
    """PiperTTSClient.__init__ must not touch disk or import piper."""
    # tmp_path is empty — no .onnx files present
    client = PiperTTSClient(voices_dir=tmp_path)
    # No voice loaded yet
    assert client._loaded_voices == {}
    # Voice map populated from default
    assert "en" in client._language_voice_map
    assert "or" in client._language_voice_map


# ---------------------------------------------------------------------------
# Test 2: Language map honours Odia→Hindi fallback
# ---------------------------------------------------------------------------

def test_odia_resolves_to_hindi_voice() -> None:
    """'or' must map to the hi_IN voice, not a non-existent Odia voice."""
    client = PiperTTSClient()
    odia_voice = client._voice_name_for_language("or")
    hindi_voice = client._voice_name_for_language("hi")
    assert odia_voice == hindi_voice, (
        f"Odia should fall back to same voice as Hindi. "
        f"Got odia={odia_voice!r}, hindi={hindi_voice!r}"
    )
    assert "hi_IN" in odia_voice


def test_all_pilot_languages_have_voice_mapping() -> None:
    """All BCP-47 codes used in the pilot must be in the default map."""
    pilot_languages = {"en", "hi", "or", "sat", "kui", "ho", "bn"}
    for lang in pilot_languages:
        assert lang in _DEFAULT_LANGUAGE_VOICE_MAP, (
            f"Language '{lang}' missing from _DEFAULT_LANGUAGE_VOICE_MAP"
        )


# ---------------------------------------------------------------------------
# Test 3: synth returns valid WAV (requires piper-tts + downloaded model)
# ---------------------------------------------------------------------------

@pytest.mark.slow
@pytest.mark.asyncio
async def test_synth_en_returns_valid_wav() -> None:
    """Synthesize English text and verify RIFF/WAV header + non-trivial size."""
    client = PiperTTSClient()  # uses default ~/.cache/janmitra/models/piper
    result = await client.synthesize("Hello, this is a test.", target_language="en")

    audio: bytes = result["audio"]
    assert len(audio) > 100, "Audio should be more than 100 bytes"
    assert result["audio_format"] == "wav"
    assert result["sample_rate"] > 0
    assert isinstance(result["latency_ms"], int)
    assert result["latency_ms"] >= 0

    # Verify RIFF header magic bytes
    assert audio[:4] == b"RIFF", "WAV must start with RIFF"
    assert audio[8:12] == b"WAVE", "WAV must have WAVE marker at offset 8"
    assert audio[12:16] == b"fmt ", "WAV must have fmt  subchunk"


# ---------------------------------------------------------------------------
# Test 4: Missing voice file raises PiperVoiceNotInstalled with helpful msg
# ---------------------------------------------------------------------------

def test_missing_voice_raises_with_helpful_message(tmp_path: Path) -> None:
    """Attempting to load a voice with no .onnx file must raise PiperVoiceNotInstalled
    with a message that includes expected path and download command."""
    client = PiperTTSClient(voices_dir=tmp_path)
    voice_name = "en_US-amy-medium"

    with pytest.raises(PiperVoiceNotInstalled) as exc_info:
        client._require_voice_files(voice_name)

    msg = str(exc_info.value)
    assert voice_name in msg, "Exception should mention the voice name"
    assert str(tmp_path) in msg, "Exception should mention the expected directory"
    # Must include download instructions
    assert "download" in msg.lower() or "wget" in msg.lower() or "curl" in msg.lower()


@pytest.mark.asyncio
async def test_synth_missing_voice_raises_piper_not_installed(tmp_path: Path) -> None:
    """synthesize() propagates PiperVoiceNotInstalled when model not on disk."""
    client = PiperTTSClient(voices_dir=tmp_path)
    with pytest.raises(PiperVoiceNotInstalled):
        await client.synthesize("test", target_language="en")


# ---------------------------------------------------------------------------
# Test: _pcm_to_wav helper
# ---------------------------------------------------------------------------

def test_pcm_to_wav_header_structure() -> None:
    """_pcm_to_wav must produce a valid 44-byte RIFF header."""
    pcm = b"\x00\x01" * 100  # 200 bytes of fake 16-bit PCM
    wav = _pcm_to_wav(pcm, sample_rate=22050)

    assert len(wav) == 44 + len(pcm)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"
    assert wav[12:16] == b"fmt "
    assert wav[36:40] == b"data"

    # data subchunk size at offset 40 should equal len(pcm)
    (data_size,) = struct.unpack_from("<I", wav, 40)
    assert data_size == len(pcm)


# ---------------------------------------------------------------------------
# Test: synthesize with mocked piper (no actual model needed)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_synth_mocked_piper(tmp_path: Path) -> None:
    """synthesize() with a mocked PiperVoice returns well-formed dict."""
    # Create dummy voice files so _require_voice_files doesn't raise
    voice_name = "en_US-amy-medium"
    (tmp_path / f"{voice_name}.onnx").touch()
    (tmp_path / f"{voice_name}.onnx.json").touch()

    # Mock the piper import and Voice.synthesize
    fake_pcm = b"\x00\x01" * 200  # 400 bytes
    mock_voice = MagicMock()
    mock_voice.synthesize_stream_raw.return_value = [fake_pcm]
    mock_voice.synthesize = None  # ensure stream path is used

    client = PiperTTSClient(voices_dir=tmp_path)

    with patch("shared.clients.piper_tts.PiperTTSClient._load_voice_sync", return_value=mock_voice):
        result = await client.synthesize("Hello world", target_language="en")

    assert result["audio_format"] == "wav"
    assert result["audio"][:4] == b"RIFF"
    assert len(result["audio"]) > 44
    assert result["model_used"] == voice_name
    assert isinstance(result["latency_ms"], int)
