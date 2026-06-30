"""Piper TTS client for JanMitra — offline, ONNX-runtime, CPU-fast.

This module provides ``PiperTTSClient``, an open-source TTS backend that uses
`piper-tts <https://github.com/rhasspy/piper>`_ (PyPI: ``piper-tts >= 1.2``).
It is selected when ``JANMITRA_VOICE_MODE=oss`` and replaces the Bhashini TTS
pipeline without changing the ``BhashiniClient.synthesize()`` interface.

Voice-per-language map (default)
---------------------------------
Language code  BCP-47 tag  Piper voice model
-------------- ----------- --------------------------------
en             English     en_US-amy-medium
hi             Hindi       hi_IN-priyamvada-medium
or             Odia        hi_IN-priyamvada-medium  (*)
bn             Bengali     hi_IN-priyamvada-medium  (*)
sat            Santali     hi_IN-priyamvada-medium  (*)
kui            Kui         hi_IN-priyamvada-medium  (*)
ho             Ho          hi_IN-priyamvada-medium  (*)

(*) Odia/Santali/Kui/Ho fallback rationale
------------------------------------------
Piper has no native Odia, Santali, Kui, or Ho voice as of 2026-Q2.
Hindi is used as a surrogate because:
  1. Odia and Hindi share the Brahmic script family and many loanwords.
  2. In the pilot districts (Mayurbhanj, Koraput, Khordha) Hindi is widely
     understood alongside Odia for government communications.
  3. Bhashini's own TTS falls back to Hindi for Santali/Kui/Ho (same gap).
This is a pragmatic demo choice. When a native Odia Piper voice is published
(the community is actively training one), replace 'or' in language_voice_map.

Voice model files
-----------------
Each voice needs two files in ``voices_dir`` (default
``~/.cache/janmitra/models/piper``):
  * ``<voice>.onnx``       — the neural model weights
  * ``<voice>.onnx.json``  — speaker/phoneme config

Run ``python -m shared.clients.piper_tts download`` to fetch the default
voice set from Hugging Face.

Cold-start cost
---------------
First call for a language: ~5-15 s on modern laptop CPU (model load + JIT).
Subsequent calls for the same language: <2 s (model cached in memory).
The client lazy-loads each voice on first use and caches it.

Output format
-------------
16-bit PCM, mono, 22050 Hz (Piper's native sample rate), wrapped in a
standard 44-byte RIFF/WAV header.
"""

from __future__ import annotations

import asyncio
import io
import struct
import time
import urllib.request
from pathlib import Path
from typing import Any

import structlog

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_DEFAULT_VOICES_DIR = Path.home() / ".cache" / "janmitra" / "models" / "piper"

_DEFAULT_LANGUAGE_VOICE_MAP: dict[str, str] = {
    "en": "en_US-amy-medium",
    "hi": "hi_IN-priyamvada-medium",
    # Odia falls back to Hindi (see module docstring for rationale)
    "or": "hi_IN-priyamvada-medium",
    "bn": "hi_IN-priyamvada-medium",
    "sat": "hi_IN-priyamvada-medium",
    "kui": "hi_IN-priyamvada-medium",
    "ho": "hi_IN-priyamvada-medium",
}

# Hugging Face raw download URLs for the default voice set
_VOICE_URLS: dict[str, list[str]] = {
    "en_US-amy-medium": [
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium.onnx",
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium.onnx.json",
    ],
    "hi_IN-priyamvada-medium": [
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx",
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx.json",
    ],
}

# Piper's native output sample rate for ONNX medium-quality voices
_PIPER_SAMPLE_RATE = 22050


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class PiperVoiceNotInstalled(RuntimeError):
    """Raised when a required Piper voice model is not found on disk."""


# ---------------------------------------------------------------------------
# WAV helper
# ---------------------------------------------------------------------------

def _pcm_to_wav(pcm_bytes: bytes, sample_rate: int = _PIPER_SAMPLE_RATE) -> bytes:
    """Wrap 16-bit mono PCM bytes with a standard 44-byte RIFF/WAV header.

    Parameters
    ----------
    pcm_bytes:
        Raw 16-bit little-endian mono PCM samples.
    sample_rate:
        Sampling rate in Hz (default: 22050 — Piper medium voice native rate).

    Returns
    -------
    bytes
        Complete WAV file (44-byte header + PCM data).
    """
    num_channels = 1
    bits_per_sample = 16
    byte_rate = sample_rate * num_channels * bits_per_sample // 8
    block_align = num_channels * bits_per_sample // 8
    data_size = len(pcm_bytes)
    chunk_size = 36 + data_size

    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        chunk_size,
        b"WAVE",
        b"fmt ",
        16,             # PCM format subchunk size
        1,              # audio format = PCM
        num_channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b"data",
        data_size,
    )
    return header + pcm_bytes


# ---------------------------------------------------------------------------
# PiperTTSClient
# ---------------------------------------------------------------------------

class PiperTTSClient:
    """Offline TTS client backed by piper-tts (ONNX, CPU-only).

    Implements the same ``synthesize()`` interface as ``BhashiniClient``
    so it can be swapped in transparently when ``JANMITRA_VOICE_MODE=oss``.

    Parameters
    ----------
    voices_dir:
        Directory containing ``<voice>.onnx`` and ``<voice>.onnx.json`` files.
        Defaults to ``~/.cache/janmitra/models/piper``.
    language_voice_map:
        Mapping from BCP-47 language code to Piper voice name (without
        extension).  Defaults to ``_DEFAULT_LANGUAGE_VOICE_MAP`` which maps
        all pilot languages; Odia/Santali/Kui/Ho fall back to Hindi.
    """

    def __init__(
        self,
        voices_dir: Path | None = None,
        language_voice_map: dict[str, str] | None = None,
    ) -> None:
        self._voices_dir = voices_dir or _DEFAULT_VOICES_DIR
        self._language_voice_map: dict[str, str] = (
            language_voice_map if language_voice_map is not None
            else dict(_DEFAULT_LANGUAGE_VOICE_MAP)
        )
        # Lazily loaded voice objects, keyed by voice name (not language code)
        # so that multiple language codes sharing the same voice share one load.
        self._loaded_voices: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _voice_name_for_language(self, language: str) -> str:
        """Return the Piper voice name for ``language``, or raise."""
        voice = self._language_voice_map.get(language)
        if voice is None:
            # Fall back to English as last resort
            voice = self._language_voice_map.get("en", "en_US-amy-medium")
            log.warning(
                "piper_tts.unknown_language_fallback",
                requested=language,
                fallback_voice=voice,
            )
        return voice

    def _require_voice_files(self, voice_name: str) -> tuple[Path, Path]:
        """Return (onnx_path, config_path) or raise PiperVoiceNotInstalled."""
        onnx_path = self._voices_dir / f"{voice_name}.onnx"
        json_path = self._voices_dir / f"{voice_name}.onnx.json"
        if not onnx_path.exists() or not json_path.exists():
            raise PiperVoiceNotInstalled(
                f"Piper voice '{voice_name}' not found in {self._voices_dir}.\n"
                f"Expected files:\n"
                f"  {onnx_path}\n"
                f"  {json_path}\n"
                f"Install with:\n"
                f"  python -m shared.clients.piper_tts download\n"
                f"Or manually:\n"
                f"  mkdir -p {self._voices_dir}\n"
                f"  wget -P {self._voices_dir} "
                + " ".join(
                    _VOICE_URLS.get(voice_name, [f"<url-for-{voice_name}>"])
                )
            )
        return onnx_path, json_path

    def _load_voice_sync(self, voice_name: str) -> Any:
        """Load and return a piper Voice object (blocking, call via to_thread)."""
        if voice_name in self._loaded_voices:
            return self._loaded_voices[voice_name]

        onnx_path, json_path = self._require_voice_files(voice_name)

        log.info(
            "piper_tts.loading_voice",
            voice=voice_name,
            onnx=str(onnx_path),
            note="cold-start may take 5-15s",
        )
        load_start = time.perf_counter()

        # Import is deferred to keep module import fast when piper is absent
        # (tests that only test construction don't need piper installed).
        try:
            from piper.voice import PiperVoice
        except ImportError as exc:
            raise ImportError(
                "piper-tts is not installed. Add 'piper-tts>=1.2' to dependencies "
                "and run 'uv sync'."
            ) from exc

        voice = PiperVoice.load(str(onnx_path), config_path=str(json_path))
        load_ms = int((time.perf_counter() - load_start) * 1000)
        self._loaded_voices[voice_name] = voice
        log.info("piper_tts.voice_loaded", voice=voice_name, load_ms=load_ms)
        return voice

    def _synthesize_sync(self, text: str, voice_name: str) -> tuple[bytes, int]:
        """Synthesize ``text`` with Piper (blocking).

        Returns
        -------
        (wav_bytes, sample_rate)
        """
        voice = self._load_voice_sync(voice_name)

        buf = io.BytesIO()
        # synthesize_ids_to_file writes raw WAV; capture in-memory
        # piper >= 1.2 exposes synthesize() -> generator[AudioChunk]
        # and synthesize_stream_raw() -> generator[bytes] (raw 16-bit PCM)
        pcm_chunks: list[bytes] = []
        sample_rate: int = _PIPER_SAMPLE_RATE

        # Use synthesize() which returns AudioChunk objects with .audio (numpy)
        # and .phoneme_ids; fall back to raw stream if attribute absent.
        if hasattr(voice, "synthesize_stream_raw"):
            for chunk in voice.synthesize_stream_raw(text):
                if isinstance(chunk, (bytes, bytearray)):
                    pcm_chunks.append(bytes(chunk))
                    _ = buf  # keep buf reference for clarity
        elif hasattr(voice, "synthesize"):
            # synthesize() may write directly to a file-like WAV sink
            voice.synthesize(text, buf)
            buf.seek(0)
            return buf.read(), sample_rate
        else:
            raise RuntimeError(
                f"Installed piper-tts version does not expose 'synthesize' or "
                f"'synthesize_stream_raw' on {type(voice).__name__}. "
                f"Upgrade to piper-tts >= 1.2."
            )

        pcm_bytes = b"".join(pcm_chunks)
        wav_bytes = _pcm_to_wav(pcm_bytes, sample_rate=sample_rate)
        return wav_bytes, sample_rate

    # ------------------------------------------------------------------
    # Public API — matches BhashiniClient.synthesize() signature
    # ------------------------------------------------------------------

    async def synthesize(
        self,
        text: str,
        target_language: str,
        voice: str = "female",
    ) -> dict[str, Any]:
        """Synthesize ``text`` in ``target_language`` using Piper TTS.

        Parameters
        ----------
        text:
            UTF-8 text to synthesize.  May contain Devanagari (Hindi/Odia
            transliterated) or Latin script.
        target_language:
            BCP-47 language code.  Unknown codes fall back to English.
            Odia ('or'), Santali ('sat'), Kui ('kui'), Ho ('ho') all fall
            back to the Hindi voice (see module docstring).
        voice:
            Ignored by Piper (single speaker per model); accepted for
            interface compatibility with BhashiniClient.

        Returns
        -------
        dict with keys:
            audio (bytes): WAV-format audio (RIFF header + 16-bit PCM)
            audio_format (str): 'wav'
            sample_rate (int): 22050 (Piper medium native rate)
            model_used (str): voice model name
            latency_ms (int): wall-clock latency in ms
        """
        voice_name = self._voice_name_for_language(target_language)

        log.info(
            "piper_tts.synthesize.start",
            target_language=target_language,
            voice_name=voice_name,
            text_len=len(text),
        )

        start = time.perf_counter()
        wav_bytes, sample_rate = await asyncio.to_thread(
            self._synthesize_sync, text, voice_name
        )
        latency_ms = int((time.perf_counter() - start) * 1000)

        log.info(
            "piper_tts.synthesize.ok",
            target_language=target_language,
            voice_name=voice_name,
            audio_bytes_len=len(wav_bytes),
            latency_ms=latency_ms,
        )

        return {
            "audio": wav_bytes,
            "audio_format": "wav",
            "sample_rate": sample_rate,
            "model_used": voice_name,
            "latency_ms": latency_ms,
        }


# ---------------------------------------------------------------------------
# CLI: python -m shared.clients.piper_tts download
# ---------------------------------------------------------------------------

def _download_voices(voices_dir: Path | None = None) -> None:
    """Download default voice set (en_US-amy-medium + hi_IN-priyamvada-medium)."""
    target = voices_dir or _DEFAULT_VOICES_DIR
    target.mkdir(parents=True, exist_ok=True)

    print(f"Downloading Piper voices to: {target}")

    for _voice_name, urls in _VOICE_URLS.items():
        for url in urls:
            filename = url.split("/")[-1]
            dest = target / filename
            if dest.exists():
                print(f"  [skip] {filename} already exists")
                continue
            print(f"  Downloading {filename} ...", end=" ", flush=True)
            try:
                urllib.request.urlretrieve(url, dest)
                print(f"OK ({dest.stat().st_size // 1024} KB)")
            except Exception as exc:  # broad catch for CLI download helper
                print(f"FAILED: {exc}")
                print(f"    Manual download: wget -P {target} {url}")

    print("Done. Verify with:")
    print(f"  ls -lh {target}")


def _cli_main() -> None:
    import sys

    if len(sys.argv) < 2 or sys.argv[1] != "download":
        print("Usage: python -m shared.clients.piper_tts download")
        sys.exit(1)

    _download_voices()


if __name__ == "__main__":
    _cli_main()
