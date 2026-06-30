"""OpenAI-hosted TTS client (gpt-4o-mini-tts by default).

Drop-in replacement for ``PiperTTSClient`` when ``JANMITRA_TTS_BACKEND=openai``.

Trade-offs vs local Piper:
  + No voice-model download / management
  + Sounds natural across many languages incl. Indic (Hindi/Bengali/Tamil/Telugu)
  + Cost: ~USD 0.015 / minute of audio for ``gpt-4o-mini-tts`` (Apr 2025)
  - Audio text leaves the device (PII boundary — assistant_text may quote citizen)
  - Needs OPENAI_API_KEY and network connectivity
  - Voice selection is fixed to the small OpenAI voice set
    (alloy, ash, ballad, coral, echo, fable, onyx, nova, sage, shimmer)

Logging contract:
  * Never log the text being synthesized at INFO. DEBUG only, redacted.
"""

from __future__ import annotations

import os
import time
from typing import Any

import structlog

try:
    from openai import AsyncOpenAI
except ImportError:  # pragma: no cover - import guard
    AsyncOpenAI = None  # type: ignore[assignment,misc]

from shared.observability.redaction import redact_text

logger = structlog.get_logger(__name__)


# Default model — cheapest of the three OpenAI TTS models as of Apr 2025.
# Override via JANMITRA_OPENAI_TTS_MODEL if needed.
DEFAULT_MODEL = "gpt-4o-mini-tts"

# OpenAI doesn't expose a per-language voice set; one neutral voice covers all
# languages. 'alloy' is reliable for Indic + English.
DEFAULT_VOICE = "alloy"


class PiperVoiceNotInstalled(Exception):
    """Re-exported here so callers can keep a single exception type when
    they swap between Piper and OpenAI TTS backends."""


class OpenAITTSClient:
    """Async OpenAI TTS wrapper conforming to BhashiniClient.synthesize.

    Constructor parameters
    ----------------------
    model:
        TTS model. Defaults to ``gpt-4o-mini-tts``. Pass ``"tts-1"`` for the
        older API or ``"gpt-4o-tts"`` for higher quality at 4x the cost.
    voice:
        OpenAI voice name (alloy/ash/ballad/coral/echo/fable/onyx/nova/sage/
        shimmer). Defaults to 'alloy' (neutral, good across languages).
    api_key:
        OpenAI API key. Defaults to ``os.environ["OPENAI_API_KEY"]`` at
        first synthesize() call.
    timeout_s:
        Per-call HTTP timeout. ~30 s comfortably covers a few sentences.
    """

    def __init__(
        self,
        model: str | None = None,
        voice: str | None = None,
        api_key: str | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        self._model = model or os.getenv("JANMITRA_OPENAI_TTS_MODEL", DEFAULT_MODEL)
        self._voice = voice or os.getenv("JANMITRA_OPENAI_TTS_VOICE", DEFAULT_VOICE)
        self._api_key = api_key
        self._timeout_s = timeout_s
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if AsyncOpenAI is None:  # pragma: no cover - import guard
            raise RuntimeError("openai SDK is not installed.")
        if self._client is None:
            key = self._api_key or os.getenv("OPENAI_API_KEY")
            if not key:
                raise RuntimeError(
                    "OPENAI_API_KEY is not set. Cannot call OpenAI TTS."
                )
            self._client = AsyncOpenAI(api_key=key, timeout=self._timeout_s)
        return self._client

    async def synthesize(
        self,
        text: str,
        target_language: str,
        voice: str = "female",
    ) -> dict[str, Any]:
        """Synthesize *text* to WAV bytes via OpenAI's hosted TTS.

        Returns the same shape as PiperTTSClient.synthesize:
        {audio: bytes, audio_format: 'wav', sample_rate: int, model_used: str, latency_ms: int}.

        Empty input text → empty WAV header (skips the API call, saves cost).
        """
        if not text or not text.strip():
            # Return a minimal valid silent WAV — 44-byte RIFF header, 0 samples.
            silent = (
                b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
                b"\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"
            )
            return {
                "audio": silent,
                "audio_format": "wav",
                "sample_rate": 8000,
                "model_used": self._model,
                "latency_ms": 0,
            }

        client = self._get_client()

        t0 = time.perf_counter()
        try:
            # OpenAI returns audio as a streaming response; .response is the
            # underlying httpx.Response we can read bytes from.
            resp = await client.audio.speech.create(
                model=self._model,
                voice=self._voice,
                input=text,
                response_format="wav",
            )
            audio_bytes = resp.read()  # AsyncOpenAI returns an async streamable
            if hasattr(audio_bytes, "__await__"):
                audio_bytes = await audio_bytes
        except Exception as exc:
            logger.warning(
                "openai.tts.failed",
                model=self._model,
                error_type=type(exc).__name__,
            )
            raise

        latency_ms = int((time.perf_counter() - t0) * 1000)

        logger.debug(
            "openai.tts.ok",
            model=self._model,
            voice=self._voice,
            latency_ms=latency_ms,
            audio_bytes=len(audio_bytes),
            text_len=len(text),
            text_redacted=redact_text(text)[:120],
        )

        return {
            "audio": audio_bytes,
            "audio_format": "wav",
            # OpenAI WAV output is typically 24 kHz; the header is authoritative.
            "sample_rate": 24000,
            "model_used": self._model,
            "latency_ms": latency_ms,
        }


__all__ = ["DEFAULT_MODEL", "DEFAULT_VOICE", "OpenAITTSClient"]
