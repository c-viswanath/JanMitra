"""Bhashini ASR/TTS client abstraction for JanMitra.

Provider abstraction over the Bhashini ULCA/NPLT inference pipeline with:
  * abstract base class (BhashiniClient),
  * FakeBhashiniClient for unit tests (deterministic, no network calls),
  * OpenSourceBhashiniClient for local demo (faster-whisper + piper-tts),
  * RealBhashiniClient for production (httpx.AsyncClient to Bhashini API),
  * make_bhashini_client factory (mirrors make_llm_client pattern).

Per CLAUDE.md, never log decoded audio bytes or transcribed text values.
Log only lengths, language codes, and latency.

Languages supported by Bhashini (production):
  Odia (or), Hindi (hi), English (en), Santali (sat).
  Kui (kxu) and Ho (hoc) are NOT currently supported by Bhashini's ASR
  pipeline — the Fake client accepts them; the Real client will raise
  NotImplementedError for those language codes until Bhashini adds them.

Selection via JANMITRA_VOICE_MODE env var:
  fake (default) → FakeBhashiniClient  (tests, no dependencies)
  oss            → OpenSourceBhashiniClient  (faster-whisper + piper-tts)
  real           → RealBhashiniClient  (Bhashini API credentials required)
  JANMITRA_USE_REAL_BHASHINI=1 is kept as a back-compat alias for 'real'.
"""

from __future__ import annotations

import base64
import os
import struct
import time
from abc import ABC, abstractmethod
from typing import Any

import httpx
import structlog
from pydantic_settings import BaseSettings, SettingsConfigDict

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Supported languages
# ---------------------------------------------------------------------------
SUPPORTED_LANGUAGES: frozenset[str] = frozenset({"or", "hi", "en", "sat", "kxu", "hoc"})

# Languages supported by Bhashini's real ASR/TTS (production).
# Kui and Ho lack Bhashini pipeline support as of 2026-Q2.
BHASHINI_REAL_ASR_LANGUAGES: frozenset[str] = frozenset({"or", "hi", "en", "sat"})
BHASHINI_REAL_TTS_LANGUAGES: frozenset[str] = frozenset({"or", "hi", "en", "sat"})


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class BhashiniSettings(BaseSettings):
    """Bhashini API credentials loaded from environment / .env.

    All fields are optional so that the module imports cleanly in test
    environments where credentials are absent. The RealBhashiniClient
    raises NotImplementedError at call time when credentials are missing.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bhashini_api_key: str | None = None
    bhashini_user_id: str | None = None
    # Base URL for the Bhashini ULCA inference pipeline.
    # Example: https://dhruva-api.bhashini.gov.in
    bhashini_pipeline_url: str = "https://dhruva-api.bhashini.gov.in"
    # Pipeline IDs configured in the Bhashini console.
    bhashini_asr_pipeline_id: str | None = None
    bhashini_tts_pipeline_id: str | None = None
    bhashini_langid_pipeline_id: str | None = None


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------
class BhashiniClient(ABC):
    """Async Bhashini ASR/TTS client interface."""

    @abstractmethod
    async def transcribe(
        self,
        audio: bytes,
        source_language: str,
    ) -> dict[str, Any]:
        """Transcribe ``audio`` from ``source_language`` to text.

        Parameters
        ----------
        audio:
            Raw audio bytes.  Preferred format: 16 kHz mono 16-bit PCM WAV.
        source_language:
            BCP-47 language code, one of: or/hi/en/sat/kxu/hoc.

        Returns
        -------
        dict with keys:
            text (str): transcribed text (UTF-8, may be Odia/Hindi/etc.)
            language_detected (str): BCP-47 code detected by the model
            confidence (float): 0.0-1.0 ASR confidence
            model_used (str): name/id of ASR model
            latency_ms (int): wall-clock latency in milliseconds
        """

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        target_language: str,
        voice: str = "female",
    ) -> dict[str, Any]:
        """Synthesize ``text`` to speech in ``target_language``.

        Parameters
        ----------
        text:
            Input text to synthesise (UTF-8; may contain Odia/Devanagari).
        target_language:
            BCP-47 language code, one of: or/hi/en/sat.
        voice:
            Speaker gender preference: 'female' (default) or 'male'.

        Returns
        -------
        dict with keys:
            audio (bytes): WAV-format audio bytes
            audio_format (str): always 'wav'
            sample_rate (int): e.g. 16000
            model_used (str): name/id of TTS model
            latency_ms (int): wall-clock latency in milliseconds
        """

    async def detect_language(
        self,
        audio: bytes,
    ) -> dict[str, Any]:
        """Identify the spoken language in ``audio``.

        Default implementation — subclasses may override with a real
        Bhashini language-ID pipeline call.

        Returns
        -------
        dict with keys:
            language_detected (str): BCP-47 code
            confidence (float): 0.0-1.0
        """
        # Default stub used when the subclass doesn't override.
        return {"language_detected": "or", "confidence": 0.92}


# ---------------------------------------------------------------------------
# Helpers: minimal WAV construction
# ---------------------------------------------------------------------------
_WAV_RIFF_HEADER_SIZE = 44  # bytes, standard PCM WAV


def _build_wav_header(
    num_samples: int,
    sample_rate: int = 16000,
    num_channels: int = 1,
    bits_per_sample: int = 16,
) -> bytes:
    """Return a 44-byte PCM WAV header for ``num_samples`` zero-value samples.

    The header describes a valid minimal WAV file; callers should append
    ``num_samples * (bits_per_sample // 8) * num_channels`` bytes of PCM data
    (or silence, i.e. zero bytes) after the header.
    """
    byte_rate = sample_rate * num_channels * bits_per_sample // 8
    block_align = num_channels * bits_per_sample // 8
    data_size = num_samples * block_align
    chunk_size = 36 + data_size  # RIFF chunk size = 36 + data subchunk size

    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        chunk_size,
        b"WAVE",
        b"fmt ",
        16,             # fmt subchunk size (PCM)
        1,              # audio format (PCM = 1)
        num_channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b"data",
        data_size,
    )


def _make_silence_wav(
    duration_ms: int = 200,
    sample_rate: int = 16000,
) -> bytes:
    """Return a valid WAV file containing silence of ``duration_ms`` ms."""
    num_samples = sample_rate * duration_ms // 1000
    header = _build_wav_header(num_samples, sample_rate=sample_rate)
    # 16-bit PCM silence = zero bytes
    silence = b"\x00" * (num_samples * 2)  # 2 bytes per 16-bit sample
    return header + silence


# ---------------------------------------------------------------------------
# Fake client (tests)
# ---------------------------------------------------------------------------
_FAKE_TRANSCRIPTIONS: dict[str, str] = {
    "or": "ନମସ୍କାର, ମୋତେ KALIA ଯୋଜନା ବିଷୟରେ କୁହନ୍ତୁ",
    "hi": "नमस्कार, मुझे KALIA योजना के बारे में बताइए",
    "en": "Hello, tell me about KALIA scheme",
    "sat": "ᱡᱚᱦᱟᱨ, ᱢᱮ KALIA ᱡᱚᱡᱚᱱᱟ ᱵᱟᱵᱛᱮ ᱩᱠᱩᱭᱮᱫ",
    "kxu": "nnsmkaar, mote KALIA yojana bisayare kuhanthu",  # romanised Kui placeholder
    "hoc": "johar, nia KALIA yojana re doa",               # romanised Ho placeholder
}

_FAKE_ASR_MODELS: dict[str, str] = {
    "or": "fake-asr-odia-v1",
    "hi": "fake-asr-hindi-v1",
    "en": "fake-asr-english-v1",
    "sat": "fake-asr-santali-v1",
    "kxu": "fake-asr-kui-v1",
    "hoc": "fake-asr-ho-v1",
}

_FAKE_TTS_MODELS: dict[str, str] = {
    "or": "fake-tts-odia-v1",
    "hi": "fake-tts-hindi-v1",
    "en": "fake-tts-english-v1",
    "sat": "fake-tts-santali-v1",
    "kxu": "fake-tts-kui-v1",
    "hoc": "fake-tts-ho-v1",
}


class FakeBhashiniClient(BhashiniClient):
    """Deterministic in-memory Bhashini client for unit tests.

    * transcribe: returns a canned phrase per source_language.
    * synthesize: returns a valid minimal WAV (silence) — deterministic size.
    * detect_language: returns ('or', 0.92) always.
    * Latency values are deterministic small ints (50-200 ms range).

    No network calls are made. Safe to use without any API credentials.
    """

    def __init__(self, asr_latency_ms: int = 80, tts_latency_ms: int = 120) -> None:
        self._asr_latency_ms = asr_latency_ms
        self._tts_latency_ms = tts_latency_ms

    async def transcribe(
        self,
        audio: bytes,
        source_language: str,
    ) -> dict[str, Any]:
        lang = source_language if source_language in _FAKE_TRANSCRIPTIONS else "en"
        text = _FAKE_TRANSCRIPTIONS[lang]
        model = _FAKE_ASR_MODELS.get(lang, "fake-asr-generic-v1")
        log.info(
            "bhashini.fake.transcribe",
            source_language=source_language,
            audio_bytes_len=len(audio),
            language_detected=lang,
            model_used=model,
        )
        return {
            "text": text,
            "language_detected": lang,
            "confidence": 0.95,
            "model_used": model,
            "latency_ms": self._asr_latency_ms,
        }

    async def synthesize(
        self,
        text: str,
        target_language: str,
        voice: str = "female",
    ) -> dict[str, Any]:
        lang = target_language if target_language in _FAKE_TTS_MODELS else "en"
        model = _FAKE_TTS_MODELS.get(lang, "fake-tts-generic-v1")
        # Deterministic WAV: 200 ms silence at 16 kHz
        wav_bytes = _make_silence_wav(duration_ms=200, sample_rate=16000)
        log.info(
            "bhashini.fake.synthesize",
            target_language=target_language,
            text_len=len(text),
            voice=voice,
            audio_bytes_len=len(wav_bytes),
            model_used=model,
        )
        return {
            "audio": wav_bytes,
            "audio_format": "wav",
            "sample_rate": 16000,
            "model_used": model,
            "latency_ms": self._tts_latency_ms,
        }

    async def detect_language(
        self,
        audio: bytes,
    ) -> dict[str, Any]:
        log.info("bhashini.fake.detect_language", audio_bytes_len=len(audio))
        return {"language_detected": "or", "confidence": 0.92}


# ---------------------------------------------------------------------------
# Real client (production)
# ---------------------------------------------------------------------------
class RealBhashiniClient(BhashiniClient):
    """Production Bhashini ASR/TTS client using the Bhashini ULCA pipeline.

    API Shape (Bhashini ULCA inference endpoint):
    ---
    POST {pipeline_url}/services/inference/pipeline
    Headers:
        Authorization: <BHASHINI_API_KEY>
        userID: <BHASHINI_USER_ID>
        ulcaApiKey: <BHASHINI_API_KEY>
        Content-Type: application/json

    ASR request body::

        {
          "pipelineTasks": [
            {
              "taskType": "asr",
              "config": {
                "language": {"sourceLanguage": "<bcp47>"},
                "audioFormat": "wav",
                "samplingRate": 16000
              }
            }
          ],
          "inputData": {
            "audio": [{"audioContent": "<base64-wav>"}]
          }
        }

    ASR response body (200 OK)::

        {
          "pipelineResponse": [
            {
              "taskType": "asr",
              "output": [{"source": "<transcribed-text>"}]
            }
          ]
        }

    TTS request body::

        {
          "pipelineTasks": [
            {
              "taskType": "tts",
              "config": {
                "language": {"sourceLanguage": "<bcp47>"},
                "gender": "female|male",
                "samplingRate": 16000
              }
            }
          ],
          "inputData": {
            "input": [{"source": "<text>"}]
          }
        }

    TTS response body (200 OK)::

        {
          "pipelineResponse": [
            {
              "taskType": "tts",
              "audio": [{"audioContent": "<base64-wav>"}]
            }
          ]
        }

    Language ID request body::

        {
          "pipelineTasks": [
            {
              "taskType": "langdetection",
              "config": {
                "audioFormat": "wav",
                "samplingRate": 16000
              }
            }
          ],
          "inputData": {
            "audio": [{"audioContent": "<base64-wav>"}]
          }
        }

    Credentials are resolved from environment variables on construction.
    Import is safe without credentials — methods raise NotImplementedError
    when BHASHINI_API_KEY is absent.
    """

    def __init__(
        self,
        api_key: str | None = None,
        user_id: str | None = None,
        pipeline_url: str | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        settings = BhashiniSettings()
        self._api_key = api_key or settings.bhashini_api_key or os.getenv("BHASHINI_API_KEY")
        self._user_id = user_id or settings.bhashini_user_id or os.getenv("BHASHINI_USER_ID")
        self._pipeline_url = (
            pipeline_url
            or settings.bhashini_pipeline_url
            or "https://dhruva-api.bhashini.gov.in"
        )
        self._timeout_s = timeout_s
        self._client: httpx.AsyncClient | None = None

    def _require_credentials(self) -> None:
        """Raise NotImplementedError if API key is not configured."""
        if not self._api_key:
            raise NotImplementedError(
                "RealBhashiniClient requires BHASHINI_API_KEY env var. "
                "Use FakeBhashiniClient in tests."
            )

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=self._timeout_s,
                headers={
                    "Authorization": self._api_key or "",
                    "userID": self._user_id or "",
                    "ulcaApiKey": self._api_key or "",
                    "Content-Type": "application/json",
                },
            )
        return self._client

    async def close(self) -> None:
        """Close the underlying httpx session."""
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def transcribe(
        self,
        audio: bytes,
        source_language: str,
    ) -> dict[str, Any]:
        """Transcribe audio via Bhashini ASR pipeline.

        Limitations (as of 2026-Q2):
            Kui (kxu) and Ho (hoc) are not supported by Bhashini ASR.
            Attempting them raises NotImplementedError.
        """
        self._require_credentials()
        if source_language not in BHASHINI_REAL_ASR_LANGUAGES:
            raise NotImplementedError(
                f"Bhashini ASR does not support language '{source_language}'. "
                f"Supported: {sorted(BHASHINI_REAL_ASR_LANGUAGES)}"
            )

        audio_b64 = base64.b64encode(audio).decode("ascii")
        payload: dict[str, Any] = {
            "pipelineTasks": [
                {
                    "taskType": "asr",
                    "config": {
                        "language": {"sourceLanguage": source_language},
                        "audioFormat": "wav",
                        "samplingRate": 16000,
                    },
                }
            ],
            "inputData": {
                "audio": [{"audioContent": audio_b64}]
            },
        }

        start = time.perf_counter()
        client = self._get_client()
        url = f"{self._pipeline_url.rstrip('/')}/services/inference/pipeline"

        log.info(
            "bhashini.real.transcribe.request",
            source_language=source_language,
            audio_bytes_len=len(audio),
            url=url,
        )

        try:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            log.error(
                "bhashini.real.transcribe.http_error",
                status_code=exc.response.status_code,
                source_language=source_language,
                audio_bytes_len=len(audio),
            )
            raise

        latency_ms = int((time.perf_counter() - start) * 1000)
        data = resp.json()

        pipeline_responses = data.get("pipelineResponse", [])
        transcribed_text = ""
        model_used = "bhashini-asr"
        for pr in pipeline_responses:
            if pr.get("taskType") == "asr":
                outputs = pr.get("output", [])
                if outputs:
                    transcribed_text = outputs[0].get("source", "")
                model_used = pr.get("pipelineResponse", {}).get("modelId", "bhashini-asr")

        log.info(
            "bhashini.real.transcribe.ok",
            source_language=source_language,
            audio_bytes_len=len(audio),
            text_len=len(transcribed_text),
            latency_ms=latency_ms,
        )
        return {
            "text": transcribed_text,
            "language_detected": source_language,
            "confidence": 0.90,  # Bhashini API does not expose confidence scores yet
            "model_used": model_used,
            "latency_ms": latency_ms,
        }

    async def synthesize(
        self,
        text: str,
        target_language: str,
        voice: str = "female",
    ) -> dict[str, Any]:
        """Synthesize text to speech via Bhashini TTS pipeline."""
        self._require_credentials()
        if target_language not in BHASHINI_REAL_TTS_LANGUAGES:
            raise NotImplementedError(
                f"Bhashini TTS does not support language '{target_language}'. "
                f"Supported: {sorted(BHASHINI_REAL_TTS_LANGUAGES)}"
            )

        gender = "male" if voice.lower().startswith("m") else "female"
        payload: dict[str, Any] = {
            "pipelineTasks": [
                {
                    "taskType": "tts",
                    "config": {
                        "language": {"sourceLanguage": target_language},
                        "gender": gender,
                        "samplingRate": 16000,
                    },
                }
            ],
            "inputData": {
                "input": [{"source": text}]
            },
        }

        start = time.perf_counter()
        client = self._get_client()
        url = f"{self._pipeline_url.rstrip('/')}/services/inference/pipeline"

        log.info(
            "bhashini.real.synthesize.request",
            target_language=target_language,
            text_len=len(text),
            gender=gender,
            url=url,
        )

        try:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            log.error(
                "bhashini.real.synthesize.http_error",
                status_code=exc.response.status_code,
                target_language=target_language,
                text_len=len(text),
            )
            raise

        latency_ms = int((time.perf_counter() - start) * 1000)
        data = resp.json()

        pipeline_responses = data.get("pipelineResponse", [])
        audio_b64 = ""
        model_used = "bhashini-tts"
        for pr in pipeline_responses:
            if pr.get("taskType") == "tts":
                audios = pr.get("audio", [])
                if audios:
                    audio_b64 = audios[0].get("audioContent", "")
                model_used = pr.get("pipelineResponse", {}).get("modelId", "bhashini-tts")

        audio_bytes = base64.b64decode(audio_b64) if audio_b64 else b""

        log.info(
            "bhashini.real.synthesize.ok",
            target_language=target_language,
            text_len=len(text),
            audio_bytes_len=len(audio_bytes),
            latency_ms=latency_ms,
        )
        return {
            "audio": audio_bytes,
            "audio_format": "wav",
            "sample_rate": 16000,
            "model_used": model_used,
            "latency_ms": latency_ms,
        }

    async def detect_language(
        self,
        audio: bytes,
    ) -> dict[str, Any]:
        """Identify spoken language using Bhashini language-detection pipeline."""
        self._require_credentials()

        audio_b64 = base64.b64encode(audio).decode("ascii")
        payload: dict[str, Any] = {
            "pipelineTasks": [
                {
                    "taskType": "langdetection",
                    "config": {
                        "audioFormat": "wav",
                        "samplingRate": 16000,
                    },
                }
            ],
            "inputData": {
                "audio": [{"audioContent": audio_b64}]
            },
        }

        start = time.perf_counter()
        client = self._get_client()
        url = f"{self._pipeline_url.rstrip('/')}/services/inference/pipeline"

        log.info(
            "bhashini.real.detect_language.request",
            audio_bytes_len=len(audio),
            url=url,
        )

        try:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            log.error(
                "bhashini.real.detect_language.http_error",
                status_code=exc.response.status_code,
                audio_bytes_len=len(audio),
            )
            raise

        latency_ms = int((time.perf_counter() - start) * 1000)
        data = resp.json()

        pipeline_responses = data.get("pipelineResponse", [])
        language_detected = "or"
        confidence = 0.0
        for pr in pipeline_responses:
            if pr.get("taskType") == "langdetection":
                outputs = pr.get("output", [])
                if outputs:
                    language_detected = outputs[0].get("langCode", "or")
                    confidence = float(outputs[0].get("confidence", 0.0))

        log.info(
            "bhashini.real.detect_language.ok",
            audio_bytes_len=len(audio),
            language_detected=language_detected,
            latency_ms=latency_ms,
        )
        return {
            "language_detected": language_detected,
            "confidence": confidence,
        }


# ---------------------------------------------------------------------------
# Open-source client (JANMITRA_VOICE_MODE=oss)
# ---------------------------------------------------------------------------
class OpenSourceBhashiniClient(BhashiniClient):
    """BhashiniClient backed by local OSS models — no API keys needed.

    ASR: faster-whisper (WhisperASRClient)
    TTS: piper-tts (PiperTTSClient)

    Both inner clients are constructed lazily on first call to avoid the
    5-15 s cold-start during service import.  Pass pre-constructed instances
    to override (useful in tests).

    Parameters
    ----------
    whisper_client:
        Optional pre-constructed WhisperASRClient.  If None, one is created
        with defaults (model_size from WHISPER_MODEL_SIZE env var or 'base').
    piper_client:
        Optional pre-constructed PiperTTSClient.  If None, one is created
        with defaults (voices_dir from PIPER_VOICES_DIR env var or
        ~/.cache/janmitra/models/piper).
    """

    def __init__(
        self,
        whisper_client: Any | None = None,
        piper_client: Any | None = None,
    ) -> None:
        # Defer imports so the module is importable even when the OSS packages
        # are not installed (e.g. in CI environments running only unit tests).
        self._whisper_client = whisper_client
        self._piper_client = piper_client

    def _get_whisper(self) -> Any:
        """Return the active ASR client.

        Selected by JANMITRA_ASR_BACKEND env var:
          * 'openai'  → OpenAIASRClient (gpt-4o-mini-transcribe). Network call,
                        ~0.5-1.5 s, ~USD 0.003/min. Needs OPENAI_API_KEY.
          * 'whisper' → WhisperASRClient (faster-whisper on-device). Default.
        The attribute is still called `_whisper_client` for back-compat; the
        contract (async transcribe()) is identical.
        """
        if self._whisper_client is None:
            backend = os.getenv("JANMITRA_ASR_BACKEND", "whisper").lower().strip()
            if backend == "sarvam":
                from shared.clients.sarvam_asr import SarvamASRClient

                self._whisper_client = SarvamASRClient()
                log.info("bhashini.oss.asr_backend", backend="sarvam")
            elif backend == "openai":
                from shared.clients.openai_asr import OpenAIASRClient

                self._whisper_client = OpenAIASRClient()
                log.info("bhashini.oss.asr_backend", backend="openai")
            else:
                from shared.clients.whisper_asr import WhisperASRClient

                model_size = os.getenv("WHISPER_MODEL_SIZE", "base")
                self._whisper_client = WhisperASRClient(model_size=model_size)
                log.info("bhashini.oss.asr_backend", backend="whisper", model_size=model_size)
        return self._whisper_client

    def _get_piper(self) -> Any:
        """Return the active TTS client.

        Selected by JANMITRA_TTS_BACKEND env var:
          * 'openai' → OpenAITTSClient (gpt-4o-mini-tts). Multilingual, no
                       voice-model download. Needs OPENAI_API_KEY.
          * 'piper'  → PiperTTSClient (offline ONNX). Default. Requires the
                       voice .onnx file in PIPER_VOICES_DIR.
        Attribute name kept as `_piper_client` for back-compat; the contract
        (async synthesize()) is identical.
        """
        if self._piper_client is None:
            backend = os.getenv("JANMITRA_TTS_BACKEND", "piper").lower().strip()
            if backend == "openai":
                from shared.clients.openai_tts import OpenAITTSClient

                self._piper_client = OpenAITTSClient()
                log.info("bhashini.oss.tts_backend", backend="openai")
            else:
                from pathlib import Path

                from shared.clients.piper_tts import PiperTTSClient

                voices_env = os.getenv("PIPER_VOICES_DIR", "")
                voices_dir = Path(voices_env) if voices_env else None
                self._piper_client = PiperTTSClient(voices_dir=voices_dir)
                log.info("bhashini.oss.tts_backend", backend="piper")
        return self._piper_client

    async def transcribe(
        self,
        audio: bytes,
        source_language: str,
    ) -> dict[str, Any]:
        """Delegate to WhisperASRClient."""
        log.info(
            "bhashini.oss.transcribe",
            source_language=source_language,
            audio_bytes_len=len(audio),
        )
        result: dict[str, Any] = await self._get_whisper().transcribe(audio, source_language)
        return result

    async def synthesize(
        self,
        text: str,
        target_language: str,
        voice: str = "female",
    ) -> dict[str, Any]:
        """Delegate to PiperTTSClient."""
        log.info(
            "bhashini.oss.synthesize",
            target_language=target_language,
            text_len=len(text),
        )
        result: dict[str, Any] = await self._get_piper().synthesize(text, target_language, voice)
        return result

    async def detect_language(
        self,
        audio: bytes,
    ) -> dict[str, Any]:
        """Run Whisper on the first ~1 second of audio for language detection.

        Whisper's detected language is mapped back to a BCP-47 code.
        Falls back to 'or' (Odia) if detection fails or produces an unknown code.
        """
        log.info("bhashini.oss.detect_language", audio_bytes_len=len(audio))

        # Truncate to first ~1 s (16000 Hz x 1 s x 2 bytes/sample = 32000 bytes PCM)
        header_skip = 44 if audio[:4] == b"RIFF" else 0
        snippet_pcm = audio[header_skip: header_skip + 32000]
        if not snippet_pcm:
            snippet_pcm = audio[header_skip:]

        # Re-wrap PCM as minimal WAV so Whisper can parse it
        snippet_wav = _make_silence_wav(0) if not snippet_pcm else _wrap_pcm_wav(snippet_pcm)

        try:
            result = await self._get_whisper().transcribe(snippet_wav, source_language="auto")
            detected = result.get("language_detected", "or") or "or"
        except Exception:
            detected = "or"

        return {"language_detected": detected, "confidence": 0.80}


def _wrap_pcm_wav(pcm: bytes, sample_rate: int = 16000) -> bytes:
    """Wrap raw 16-bit mono PCM bytes in a minimal RIFF/WAV header."""
    num_channels = 1
    bits_per_sample = 16
    byte_rate = sample_rate * num_channels * bits_per_sample // 8
    block_align = num_channels * bits_per_sample // 8
    data_size = len(pcm)
    chunk_size = 36 + data_size
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", chunk_size, b"WAVE",
        b"fmt ", 16, 1, num_channels,
        sample_rate, byte_rate, block_align, bits_per_sample,
        b"data", data_size,
    ) + pcm


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------
def make_bhashini_client(
    mode: str | None = None,
    use_real: bool | None = None,
) -> BhashiniClient:
    """Return the appropriate BhashiniClient based on JANMITRA_VOICE_MODE.

    Resolution order:
    1. ``mode`` argument (explicit override)
    2. JANMITRA_VOICE_MODE env var: 'fake' | 'oss' | 'real'
    3. JANMITRA_USE_REAL_BHASHINI=1 (back-compat alias for 'real')
    4. Default: 'fake'

    Modes
    -----
    fake  → FakeBhashiniClient   (default; deterministic; no deps)
    oss   → OpenSourceBhashiniClient  (faster-whisper + piper-tts; no API keys)
    real  → RealBhashiniClient   (Bhashini ULCA API; requires credentials)
    """
    # Resolve effective mode string
    if mode is None:
        mode = os.getenv("JANMITRA_VOICE_MODE", "").lower().strip()

    # Back-compat: JANMITRA_USE_REAL_BHASHINI=1 → 'real'
    if not mode and use_real is None:
        use_real = os.getenv("JANMITRA_USE_REAL_BHASHINI", "0") == "1"
    if not mode and use_real:
        mode = "real"

    if not mode:
        mode = "fake"

    client: BhashiniClient
    if mode == "oss":
        client = OpenSourceBhashiniClient()
    elif mode == "real":
        client = RealBhashiniClient()
    else:
        client = FakeBhashiniClient()

    log.info(
        "bhashini.make_client",
        mode=mode,
        client_class=type(client).__name__,
    )
    return client
