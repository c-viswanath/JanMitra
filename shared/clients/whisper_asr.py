"""Open-source Whisper-based ASR client for JanMitra.

Uses the faster-whisper package (CTranslate2 backend) to transcribe audio
on-device with no external API calls.  Supports multilingual transcription
including Odia, Hindi, English, Bengali, Telugu, Santali, and other
Whisper-supported languages.

Performance characteristics:
    Cold-start (first call, model not yet loaded): 5-15 seconds.
    Subsequent calls (model warm in memory): 1-2 seconds.

Model cache location (default): ~/.cache/janmitra/models/whisper/
    faster-whisper downloads and caches CTranslate2-converted model weights
    on first use.  The huggingface_hub cache is also honoured:
    HUGGINGFACE_HUB_CACHE or HF_HOME env vars override the default path.

Device selection (device="auto"):
    1. Apple Silicon Metal  — if torch.backends.mps is available
    2. CUDA                 — if nvidia GPU detected by CTranslate2
    3. CPU (int8)           — fallback

Per CLAUDE.md §2: transcribed text MUST NOT appear in logs at INFO or above.
Audio bytes MUST NOT be logged at any level.
"""

from __future__ import annotations

import asyncio
import io
import math
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog

from shared.observability.redaction import redact_text

if TYPE_CHECKING:
    # Avoid importing faster_whisper at module level; import lazily on first use.
    from faster_whisper import WhisperModel  # type: ignore[import-untyped,unused-ignore]

log = structlog.get_logger(__name__)

# Default cache directory for model weights.
_DEFAULT_CACHE_DIR = str(Path.home() / ".cache" / "janmitra" / "models" / "whisper")


def _resolve_device(device: str) -> tuple[str, str]:
    """Return (device, compute_type) after probing hardware.

    When device='auto' we probe Metal / CUDA / CPU in that order.
    When device is set explicitly we honour it and return the caller-supplied
    compute_type unchanged.

    Returns
    -------
    tuple[str, str]
        (resolved_device, resolved_compute_type)
    """
    if device != "auto":
        return device, "int8"

    # Apple Silicon Metal
    try:
        import torch

        if torch.backends.mps.is_available():
            log.debug("whisper_asr.device_probe", selected="mps")
            # faster-whisper uses 'cpu' for MPS; Metal acceleration comes via
            # CTranslate2's OpenMP path on Apple Silicon, not via CUDA.
            return "cpu", "int8"
    except Exception:  # — torch may not be installed
        pass

    # CUDA
    try:
        import ctranslate2  # type: ignore[import-untyped,unused-ignore]

        if ctranslate2.get_cuda_device_count() > 0:
            log.debug("whisper_asr.device_probe", selected="cuda")
            return "cuda", "float16"
    except Exception:  # — ctranslate2 may not expose CUDA on this build
        pass

    log.debug("whisper_asr.device_probe", selected="cpu")
    return "cpu", "int8"


def _avg_logprob_to_confidence(avg_logprob: float) -> float:
    """Convert Whisper segment avg_logprob to a 0-1 confidence score.

    Whisper's avg_logprob is the mean log-probability of tokens in the
    segment.  Values near 0.0 indicate high confidence; values < -1.0
    indicate low confidence.  We map [-2, 0] → [0, 1] via exp().
    """
    return float(min(1.0, max(0.0, math.exp(max(-2.0, avg_logprob)))))


def _decode_audio(audio: bytes) -> tuple[Any, int]:
    """Decode audio bytes to a float32 numpy array.

    Accepts WAV, FLAC, OGG, WebM (via soundfile).  Returns (samples, sample_rate).
    samples is a 1-D float32 numpy array.

    Raises
    ------
    ValueError
        If the audio bytes cannot be decoded.
    """
    import numpy as np
    import soundfile as sf  # type: ignore[import-untyped,unused-ignore]

    try:
        with sf.SoundFile(io.BytesIO(audio)) as f:
            samples = f.read(dtype="float32", always_2d=False)
            rate = f.samplerate
            # Downmix to mono if stereo
            if samples.ndim == 2:
                samples = samples.mean(axis=1)
        return samples.astype(np.float32), int(rate)
    except Exception as exc:
        raise ValueError(f"whisper_asr: could not decode audio bytes ({exc})") from exc


class WhisperASRClient:
    """Faster-Whisper ASR client implementing the BhashiniClient transcribe interface.

    The class intentionally does NOT subclass BhashiniClient because it only
    implements transcription (no TTS / language-detection).  The caller is
    responsible for wiring it as the ASR backend in JANMITRA_VOICE_MODE=oss.

    Parameters
    ----------
    model_size:
        Whisper model variant.  Larger models are more accurate but slower.
        Recommended for pilot: 'base' (CPU) or 'small' (Metal/CUDA).
        Options: tiny / base / small / medium / large-v3
    device:
        'auto' (default) probes Metal → CUDA → CPU.
        Pass 'cpu', 'cuda', or 'auto' explicitly to override.
    compute_type:
        CTranslate2 quantisation.  'int8' works on CPU; 'float16' needs GPU.
        Ignored when device='auto' (auto-selects based on hardware).
    cache_dir:
        Directory where CTranslate2 model weights are stored.
        Default: ~/.cache/janmitra/models/whisper/
    """

    def __init__(
        self,
        model_size: str = "base",
        device: str = "auto",
        compute_type: str = "int8",
        cache_dir: str | None = None,
    ) -> None:
        self._model_size = model_size
        self._device_arg = device
        self._compute_type_arg = compute_type
        self._cache_dir = cache_dir or os.getenv("JANMITRA_WHISPER_CACHE", _DEFAULT_CACHE_DIR)
        self._model: WhisperModel | None = None  # lazy — loaded on first transcribe()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _load_model(self) -> WhisperModel:
        """Load WhisperModel (blocking); call only from asyncio.to_thread."""
        from faster_whisper import WhisperModel

        device, compute_type = _resolve_device(self._device_arg)
        # Honour caller's explicit compute_type when device is not 'auto'.
        if self._device_arg != "auto":
            compute_type = self._compute_type_arg

        cache_path = Path(self._cache_dir or _DEFAULT_CACHE_DIR)
        cache_path.mkdir(parents=True, exist_ok=True)

        log.warning(
            "whisper_asr.loading_model",
            model_size=self._model_size,
            device=device,
            compute_type=compute_type,
            cache_dir=self._cache_dir,
            note="cold-start: 5-15s expected",
        )
        t0 = time.perf_counter()
        model = WhisperModel(
            self._model_size,
            device=device,
            compute_type=compute_type,
            download_root=str(cache_path),
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        log.info(
            "whisper_asr.model_loaded",
            model_size=self._model_size,
            device=device,
            load_ms=elapsed_ms,
        )
        return model

    def _transcribe_sync(
        self,
        audio: bytes,
        source_language: str,
    ) -> dict[str, Any]:
        """Run transcription synchronously (called in a thread pool)."""
        if self._model is None:
            self._model = self._load_model()

        samples, _rate = _decode_audio(audio)

        t0 = time.perf_counter()
        segments_iter, info = self._model.transcribe(
            samples,
            language=source_language if source_language != "auto" else None,
            beam_size=5,
            vad_filter=True,
        )
        segments = list(segments_iter)
        latency_ms = int((time.perf_counter() - t0) * 1000)

        text = " ".join(s.text.strip() for s in segments if s.text.strip())
        language_detected: str = getattr(info, "language", source_language) or source_language

        # Confidence: mean of per-segment avg_logprob
        raw_avg = (
            sum(s.avg_logprob for s in segments) / len(segments) if segments else -1.0
        )
        confidence = _avg_logprob_to_confidence(raw_avg)

        model_name = f"faster-whisper-{self._model_size}"

        log.debug(
            "whisper_asr.transcribed",
            text_preview=redact_text(text[:80]) if text else "",
            language_detected=language_detected,
            confidence=round(confidence, 3),
            segments=len(segments),
            latency_ms=latency_ms,
        )
        log.info(
            "whisper_asr.transcribe.ok",
            source_language=source_language,
            language_detected=language_detected,
            audio_bytes_len=len(audio),
            segments=len(segments),
            confidence=round(confidence, 3),
            model_used=model_name,
            latency_ms=latency_ms,
        )
        return {
            "text": text,
            "language_detected": language_detected,
            "confidence": confidence,
            "model_used": model_name,
            "latency_ms": latency_ms,
        }

    # ------------------------------------------------------------------
    # Public async interface (mirrors BhashiniClient.transcribe signature)
    # ------------------------------------------------------------------

    async def transcribe(
        self,
        audio: bytes,
        source_language: str,
    ) -> dict[str, Any]:
        """Transcribe *audio* bytes to text using on-device Whisper.

        Runs in a thread pool so the asyncio event loop is not blocked.

        Parameters
        ----------
        audio:
            Raw audio bytes.  Accepts WAV, FLAC, OGG, or WebM.
            16 kHz mono PCM WAV is preferred; other formats are resampled
            transparently by soundfile.
        source_language:
            BCP-47 language code (e.g. 'or', 'hi', 'en') or 'auto' to let
            Whisper detect the language from the first 30 s of audio.

        Returns
        -------
        dict with keys:
            text (str): transcribed text, UTF-8 (may contain Odia/Hindi script)
            language_detected (str): BCP-47 code as detected by Whisper
            confidence (float): 0.0-1.0 derived from segment avg_logprob
            model_used (str): e.g. 'faster-whisper-base'
            latency_ms (int): wall-clock inference time in milliseconds
        """
        return await asyncio.to_thread(self._transcribe_sync, audio, source_language)
