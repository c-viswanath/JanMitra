"""Sarvam AI ASR client (saaras:v3 — Indian-built, Indic-native).

Drop-in replacement for ``WhisperASRClient`` / ``OpenAIASRClient`` when
``JANMITRA_ASR_BACKEND=sarvam``.

Why Sarvam for JanMitra:
  + Native first-class support for Indian languages: Odia, Hindi, Bengali,
    Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Punjabi.
  + No language-code allowlist gotchas — unlike OpenAI Whisper, Odia ('or')
    is a real supported language with proper acoustic models.
  + Built and hosted in India — story-wise much stronger for a Government
    of Odisha pilot than US-hosted transcription.

Trade-offs:
  - 30-second max audio per request on the realtime ``transcribe`` endpoint
    (the batch API is for longer clips; not used here).
  - Pricing: ~₹0.40 / minute of audio (~$0.005, comparable to OpenAI).
  - Audio bytes leave the device — same PII boundary considerations as OpenAI.

Logging contract (matches the other ASR clients):
  * Never log raw audio or the full transcript at INFO level.
  * DEBUG-level transcript logs route through ``redact_text()``.
"""

from __future__ import annotations

import io
import os
import time
from typing import Any

import structlog

try:
    from sarvamai import SarvamAI
except ImportError:  # pragma: no cover - import guard
    SarvamAI = None  # type: ignore[assignment,misc]

from shared.observability.redaction import redact_text

logger = structlog.get_logger(__name__)


# Default model — Sarvam's latest realtime STT as of June 2025.
# Override via JANMITRA_SARVAM_ASR_MODEL if needed.
DEFAULT_MODEL = "saaras:v3"


# Map JanMitra language codes to Sarvam language codes.
# Sarvam uses BCP-47-style "ll-IN" forms. We pass the hint when known,
# and "unknown" so Sarvam auto-detects when the citizen's language is
# tribal (Santali/Kui/Ho) — those aren't first-class but auto-detect at
# least won't 400 the request.
_SARVAM_LANGUAGE_MAP: dict[str, str] = {
    "or": "od-IN",   # Odia
    "hi": "hi-IN",   # Hindi
    "en": "en-IN",   # English (Indian)
    "bn": "bn-IN",   # Bengali
    "ta": "ta-IN",   # Tamil
    "te": "te-IN",   # Telugu
    "mr": "mr-IN",   # Marathi
    "gu": "gu-IN",   # Gujarati
    "kn": "kn-IN",   # Kannada
    "ml": "ml-IN",   # Malayalam
    "pa": "pa-IN",   # Punjabi
}


class SarvamASRClient:
    """Async Sarvam AI Speech-to-Text wrapper conforming to BhashiniClient.transcribe.

    The underlying SDK is synchronous; we run calls in ``asyncio.to_thread``
    so the FastAPI event loop is not blocked.

    Constructor parameters
    ----------------------
    model:
        STT model. Defaults to ``saaras:v3`` (Sarvam's latest realtime).
    api_key:
        Sarvam subscription key. Defaults to ``os.environ["SARVAM_API_KEY"]``
        at first ``transcribe()`` call.
    timeout_s:
        HTTP timeout. 30 s comfortably covers a 30 s clip + network.
    """

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        self._model = model or os.getenv("JANMITRA_SARVAM_ASR_MODEL", DEFAULT_MODEL)
        self._api_key = api_key
        self._timeout_s = timeout_s
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if SarvamAI is None:  # pragma: no cover - import guard
            raise RuntimeError("sarvamai SDK is not installed.")
        if self._client is None:
            key = self._api_key or os.getenv("SARVAM_API_KEY")
            if not key:
                raise RuntimeError(
                    "SARVAM_API_KEY is not set. Cannot call Sarvam ASR."
                )
            self._client = SarvamAI(api_subscription_key=key)
        return self._client

    async def transcribe(
        self,
        audio: bytes,
        source_language: str,
    ) -> dict[str, Any]:
        """Transcribe *audio* via Sarvam saaras:v3.

        Parameters
        ----------
        audio:
            Raw audio bytes (WAV/MP3/OGG/FLAC/WebM accepted, ≤ 30 seconds).
        source_language:
            BCP-47-ish code ('or', 'hi', 'en', ...). Mapped to Sarvam's
            'll-IN' format when known; otherwise omitted (auto-detect).

        Returns the standard {text, language_detected, confidence,
        model_used, latency_ms} shape.
        """
        import asyncio

        client = self._get_client()

        # Sarvam is fussy about duration headers: a "streaming" container with
        # missing/unknown duration (browser MediaRecorder WebM, OpenAI TTS WAV
        # with RIFF size 0xFFFFFFFF) is rejected as "exceeds 30 s". Repair
        # WAV headers in-place; for anything else, transcode to PCM WAV via
        # PyAV so Sarvam sees a clean, finite clip.
        audio = _fix_streaming_wav_sizes(audio)
        if audio[:4] != b"RIFF":
            try:
                audio = _transcode_to_wav(audio)
            except Exception as exc:
                logger.warning(
                    "sarvam.asr.transcode_failed",
                    error_type=type(exc).__name__,
                    error_summary=str(exc)[:200],
                )

        buf = io.BytesIO(audio)
        buf.name = "audio.wav"

        hint = (source_language or "").lower().strip()[:3]
        sarvam_lang = _SARVAM_LANGUAGE_MAP.get(hint) or _SARVAM_LANGUAGE_MAP.get(hint[:2])

        def _do_transcribe() -> Any:
            kwargs: dict[str, Any] = {
                "file": buf,
                "model": self._model,
                "mode": "transcribe",
            }
            if sarvam_lang:
                kwargs["language_code"] = sarvam_lang
            return client.speech_to_text.transcribe(**kwargs)

        t0 = time.perf_counter()
        try:
            resp = await asyncio.to_thread(_do_transcribe)
        except Exception as exc:
            # The SDK BadRequestError carries the real reason in .body['error']['message'].
            err_body = getattr(exc, "body", None)
            err_msg: str | None = None
            if isinstance(err_body, dict):
                err_msg = (err_body.get("error") or {}).get("message")
            if os.getenv("JANMITRA_SARVAM_DUMP_ON_FAIL") == "1":
                import pathlib
                dump = pathlib.Path("/tmp/sarvam_fail.bin")
                dump.write_bytes(audio)
                logger.warning("sarvam.asr.dumped", path=str(dump), bytes=len(audio), head=audio[:16].hex())
            logger.warning(
                "sarvam.asr.failed",
                model=self._model,
                source_language=source_language,
                error_type=type(exc).__name__,
                error_message=err_msg or str(exc)[:300],
            )
            raise

        latency_ms = int((time.perf_counter() - t0) * 1000)
        text = getattr(resp, "transcript", "") or ""
        detected_raw = getattr(resp, "language_code", "") or ""
        # Strip Sarvam's "-IN" suffix to match the rest of the system's
        # bare ISO codes (e.g. 'od-IN' → 'or' to align with our internal use).
        # Sarvam uses 'od' for Odia, our system uses 'or'; normalize.
        norm = detected_raw.split("-", 1)[0].lower()
        if norm == "od":
            norm = "or"
        language_detected = norm or source_language or "auto"
        confidence = getattr(resp, "language_probability", None)
        if confidence is not None:
            try:
                confidence = float(confidence)
            except (TypeError, ValueError):
                confidence = None

        logger.debug(
            "sarvam.asr.ok",
            model=self._model,
            latency_ms=latency_ms,
            language_detected=language_detected,
            text_len=len(text),
            text_redacted=redact_text(text)[:120],
        )

        return {
            "text": text,
            "language_detected": language_detected,
            "confidence": confidence,
            "model_used": self._model,
            "latency_ms": latency_ms,
        }


def _transcode_to_wav(audio: bytes, sample_rate: int = 16000) -> bytes:
    """Decode arbitrary audio (WebM/Opus, OGG, MP3, FLAC, ...) to mono 16-bit PCM WAV.

    Uses PyAV (which links libav/ffmpeg). Required because browser
    MediaRecorder emits "streaming" WebM clusters with no duration in the
    EBML header — Sarvam treats those as unbounded and 400s with
    "exceeds 30 seconds" even on a 2-second clip.
    """
    import av  # local import; only paid for when transcoding is needed

    in_buf = io.BytesIO(audio)
    in_container = av.open(in_buf, "r")
    out_buf = io.BytesIO()
    out_container = av.open(out_buf, mode="w", format="wav")
    out_stream = out_container.add_stream("pcm_s16le", rate=sample_rate)
    out_stream.layout = "mono"

    resampler = av.audio.resampler.AudioResampler(
        format="s16", layout="mono", rate=sample_rate
    )
    try:
        for frame in in_container.decode(audio=0):
            for rs in resampler.resample(frame):
                for packet in out_stream.encode(rs):
                    out_container.mux(packet)
        # flush
        for rs in resampler.resample(None):
            for packet in out_stream.encode(rs):
                out_container.mux(packet)
        for packet in out_stream.encode(None):
            out_container.mux(packet)
    finally:
        out_container.close()
        in_container.close()
    return out_buf.getvalue()


def _fix_streaming_wav_sizes(audio: bytes) -> bytes:
    """Patch placeholder 0xFFFFFFFF chunk sizes in a streaming WAV header.

    OpenAI TTS returns ``audio/wav`` with the RIFF and ``data`` chunk lengths
    set to ``0xFFFFFFFF`` because the response is chunk-transferred. Sarvam's
    decoder interprets that as an unbounded clip and rejects the request
    with "Audio duration exceeds the maximum limit of 30 seconds". Patch
    both sizes to the actual byte lengths so downstream decoders see a
    well-formed RIFF file. No-op for non-RIFF payloads.
    """
    if len(audio) < 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return audio
    buf = bytearray(audio)
    # RIFF chunk size = total - 8
    riff_size = len(buf) - 8
    if buf[4:8] == b"\xff\xff\xff\xff":
        buf[4:8] = riff_size.to_bytes(4, "little")
    # Find "data" sub-chunk and patch its size.
    i = 12
    while i + 8 <= len(buf):
        chunk_id = bytes(buf[i : i + 4])
        chunk_size = int.from_bytes(buf[i + 4 : i + 8], "little")
        if chunk_id == b"data":
            if chunk_size == 0xFFFFFFFF:
                data_size = len(buf) - (i + 8)
                buf[i + 4 : i + 8] = data_size.to_bytes(4, "little")
            break
        # 0xFFFFFFFF before reaching data: can't safely advance — stop.
        if chunk_size == 0xFFFFFFFF:
            break
        i += 8 + chunk_size + (chunk_size & 1)  # word-align
    return bytes(buf)


__all__ = ["DEFAULT_MODEL", "SarvamASRClient"]
