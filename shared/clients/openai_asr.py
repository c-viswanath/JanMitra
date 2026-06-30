"""OpenAI-hosted ASR client (gpt-4o-mini-transcribe by default).

Drop-in replacement for ``WhisperASRClient`` when ``JANMITRA_ASR_BACKEND=openai``.

Trade-offs vs local Whisper:
  + Network call ~0.5-1.5 s end-to-end vs 5-15 s cold / 1-2 s warm on local CPU
  + No model download, no warmup
  + Multilingual incl. Indic (Odia/Hindi/Bengali/Tamil/Telugu...)
  + Cost: roughly USD 0.003 / minute for ``gpt-4o-mini-transcribe`` (Apr 2025)
  - Requires OPENAI_API_KEY and network connectivity
  - Audio bytes leave the device — not appropriate for high-PII production
    deployments without an enterprise data-handling agreement

Logging contract (matches Whisper client):
  * Never log decoded audio bytes or the full transcribed text at INFO level.
  * DEBUG-level transcript logging routes through redact_text() to scrub
    Aadhaar/phone/email patterns before emission.
"""

from __future__ import annotations

import io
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


# Default model — cheapest of the three transcription models OpenAI exposes
# as of Apr 2025. Override via JANMITRA_OPENAI_ASR_MODEL if needed.
DEFAULT_MODEL = "gpt-4o-mini-transcribe"

# OpenAI's transcription API accepts only ISO-639-1 codes from a fixed
# allowlist (~57 languages). Codes outside this set cause a 400 with
# "Language code 'X' is not recognized." For unsupported codes we drop the
# hint (auto-detect) and inject a prompt naming the language so the model
# can still bias toward it.
# https://platform.openai.com/docs/guides/speech-to-text/supported-languages
_OPENAI_SUPPORTED_LANGUAGES: frozenset[str] = frozenset({
    "af", "ar", "az", "be", "bg", "bn", "bs", "ca", "cs", "cy", "da", "de",
    "el", "en", "es", "et", "fa", "fi", "fr", "gl", "he", "hi", "hr", "hu",
    "hy", "id", "is", "it", "ja", "kk", "kn", "ko", "lt", "lv", "mi", "mk",
    "mr", "ms", "ne", "nl", "no", "pl", "pt", "ro", "ru", "sk", "sl", "sr",
    "sv", "sw", "ta", "tg", "th", "tl", "tr", "uk", "ur", "vi", "zh",
})

# Human-readable names for codes that lack first-class OpenAI support.
# Used to bias auto-detection via the `prompt` parameter.
_LANGUAGE_NAMES: dict[str, str] = {
    "or": "Odia",
    "sat": "Santali",
    "kxu": "Kui",
    "hoc": "Ho",
    "kui": "Kui",
}


class OpenAIASRClient:
    """Async OpenAI Speech-to-Text wrapper conforming to BhashiniClient.transcribe.

    Constructor parameters
    ----------------------
    model:
        Transcription model name. Defaults to ``gpt-4o-mini-transcribe``
        (cheapest). Pass ``"gpt-4o-transcribe"`` or ``"whisper-1"`` for
        higher quality / older API.
    api_key:
        OpenAI API key. Defaults to ``os.environ["OPENAI_API_KEY"]`` at
        first ``transcribe()`` call.
    timeout_s:
        Per-call HTTP timeout. The default 30 s comfortably covers up to
        ~3 min of audio.
    """

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        self._model = model or os.getenv("JANMITRA_OPENAI_ASR_MODEL", DEFAULT_MODEL)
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
                    "OPENAI_API_KEY is not set. Cannot call OpenAI ASR."
                )
            self._client = AsyncOpenAI(api_key=key, timeout=self._timeout_s)
        return self._client

    async def transcribe(
        self,
        audio: bytes,
        source_language: str,
    ) -> dict[str, Any]:
        """Transcribe *audio* via OpenAI's hosted ASR.

        Parameters
        ----------
        audio:
            Raw audio bytes. OpenAI accepts wav / mp3 / mp4 / mpeg / mpga /
            m4a / ogg / flac / webm. The browser MediaRecorder default
            (webm/opus) works directly.
        source_language:
            BCP-47-ish code ('or', 'hi', 'en', 'sat', 'kxu', 'hoc', ...).
            Passed as a hint; OpenAI auto-detects when the hint is 'auto'
            or unknown to the model. The result's ``language_detected``
            field reflects the model's own detection.

        Returns
        -------
        dict with keys: text, language_detected, confidence, model_used,
        latency_ms — same shape as WhisperASRClient.transcribe.
        """
        client = self._get_client()

        # OpenAI expects a file-like object with a .name; the SDK uses the
        # extension to infer the MIME type. Browser MediaRecorder defaults to
        # webm/opus, but the test fixtures and some other callers send WAV —
        # so sniff the first few bytes and pick the right extension.
        # Magic numbers:
        #   "RIFF...WAVE" → WAV
        #   "OggS"        → Ogg (audio/ogg)
        #   "\x1AEß£"     → EBML / Matroska (WebM)
        #   "ID3" or 0xFFFx → MP3
        #   "fLaC"        → FLAC
        head = audio[:16]
        if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
            ext = "wav"
        elif head[:4] == b"OggS":
            ext = "ogg"
        elif head[:4] == b"fLaC":
            ext = "flac"
        elif head[:3] == b"ID3" or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
            ext = "mp3"
        else:
            ext = "webm"  # MediaRecorder default
        buf = io.BytesIO(audio)
        buf.name = f"audio.{ext}"

        kwargs: dict[str, Any] = {
            "model": self._model,
            "file": buf,
            "response_format": "json",
        }
        # Language handling: OpenAI accepts only ISO-639-1 codes from a fixed
        # allowlist (~57 langs). Codes outside it cause a 400. For unsupported
        # codes (Odia 'or', Santali 'sat', Kui, Ho), drop the hint and inject
        # a `prompt` naming the language so the model can bias auto-detection.
        hint = (source_language or "").lower().strip()[:3]
        if hint and hint != "auto":
            short = hint[:2]
            if short in _OPENAI_SUPPORTED_LANGUAGES:
                kwargs["language"] = short
            elif hint in _LANGUAGE_NAMES or short in _LANGUAGE_NAMES:
                name = _LANGUAGE_NAMES.get(hint) or _LANGUAGE_NAMES.get(short)
                # `prompt` is treated by OpenAI as a style/context hint;
                # naming the language reliably nudges detection.
                kwargs["prompt"] = f"The following audio is in {name}."

        t0 = time.perf_counter()
        try:
            resp = await client.audio.transcriptions.create(**kwargs)
        except Exception as exc:
            logger.warning(
                "openai.asr.failed",
                model=self._model,
                error_type=type(exc).__name__,
            )
            raise

        latency_ms = int((time.perf_counter() - t0) * 1000)
        text = getattr(resp, "text", "") or ""
        # gpt-4o-*-transcribe doesn't expose language detection in basic
        # response_format='json'; fall back to the hint.
        detected = getattr(resp, "language", None) or source_language or "auto"

        # DEBUG-only transcript log, scrubbed of PII patterns. NEVER INFO.
        logger.debug(
            "openai.asr.ok",
            model=self._model,
            latency_ms=latency_ms,
            language_detected=detected,
            text_len=len(text),
            text_redacted=redact_text(text)[:120],
        )

        return {
            "text": text,
            "language_detected": detected,
            # OpenAI doesn't expose a confidence score in the simple response;
            # return None so callers know they shouldn't treat it as a number.
            "confidence": None,
            "model_used": self._model,
            "latency_ms": latency_ms,
        }


__all__ = ["DEFAULT_MODEL", "OpenAIASRClient"]
