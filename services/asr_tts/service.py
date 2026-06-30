"""Business logic thin-wrappers for asr-tts-service.

These are intentionally thin passthroughs to BhashiniClient today.
The layer exists so we can add caching, pre/post-processing, language
normalisation, or MinIO audio archiving in Phase 4 without touching
the router.

SECURITY: Never log decoded audio bytes or transcribed text. Log only
lengths, language codes, and latency_ms. Citizens' voice utterances may
contain Aadhaar numbers, phone numbers, or other PII.
"""
from __future__ import annotations

from typing import Any

from shared.clients.bhashini import BhashiniClient


async def transcribe_audio(
    client: BhashiniClient,
    audio: bytes,
    source_language: str,
) -> dict[str, Any]:
    """Transcribe audio bytes to text.

    Returns the dict produced by BhashiniClient.transcribe unchanged.
    Future: add audio normalisation (resample to 16 kHz mono) here.
    """
    return await client.transcribe(audio=audio, source_language=source_language)


async def synthesize_speech(
    client: BhashiniClient,
    text: str,
    target_language: str,
    voice: str = "female",
) -> dict[str, Any]:
    """Synthesize text to WAV audio.

    Returns the dict produced by BhashiniClient.synthesize unchanged.
    Future: cache synthesized audio keyed on hash(text+lang+voice) in Redis.
    """
    return await client.synthesize(
        text=text, target_language=target_language, voice=voice
    )


async def detect_spoken_language(
    client: BhashiniClient,
    audio: bytes,
) -> dict[str, Any]:
    """Detect the language spoken in audio bytes.

    Returns the dict produced by BhashiniClient.detect_language unchanged.
    """
    return await client.detect_language(audio=audio)
