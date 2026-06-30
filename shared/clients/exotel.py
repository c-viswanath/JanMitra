"""Exotel client abstraction for JanMitra voice gateway.

Provides:
  * ExotelWebhookEvent — Pydantic model for Exotel webhook payloads (PascalCase
    field aliases matching Exotel's application/x-www-form-urlencoded format).
  * ExotelClient (ABC) — interface for fetching recordings and playing responses.
  * FakeExotelClient — in-memory stub for tests; never makes network calls.
  * RealExotelClient — live Exotel API v1 client; raises NotImplementedError
    when credentials are absent.
  * make_exotel_client() — factory respecting JANMITRA_USE_REAL_EXOTEL env var.

NEVER log raw audio bytes, recording URLs that embed auth tokens, or any
field that could carry citizen PII (From/To phone numbers are redacted in logs).
"""

from __future__ import annotations

import collections
import os
from abc import ABC, abstractmethod
from typing import Any

import httpx
import structlog
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Webhook event model
# ---------------------------------------------------------------------------

# Minimal 44-byte valid WAV (PCM 8 kHz, 8-bit mono, 0 samples of audio data).
# Used by FakeExotelClient so tests can assert on byte lengths / content-type.
_FAKE_WAV_BYTES: bytes = (
    b"RIFF"
    b"\x24\x00\x00\x00"  # ChunkSize = 36 (header only, no audio data)
    b"WAVE"
    b"fmt "
    b"\x10\x00\x00\x00"  # Subchunk1Size = 16
    b"\x01\x00"          # AudioFormat = PCM
    b"\x01\x00"          # NumChannels = 1
    b"\x40\x1f\x00\x00"  # SampleRate = 8000
    b"\x40\x1f\x00\x00"  # ByteRate = 8000
    b"\x01\x00"          # BlockAlign = 1
    b"\x08\x00"          # BitsPerSample = 8
    b"data"
    b"\x00\x00\x00\x00"  # Subchunk2Size = 0
)


class ExotelWebhookEvent(BaseModel):
    """Parsed Exotel webhook payload.

    Exotel sends application/x-www-form-urlencoded with PascalCase keys.
    FastAPI form parsing produces them as-is; we use ``alias`` so the
    Pydantic model populates from those keys while Python attributes stay
    snake_case.

    All fields are Optional except CallSid — the spec says some fields are
    only present for certain event types (e.g. RecordingUrl only when a
    recording is complete).
    """

    model_config = {"populate_by_name": True}

    call_sid: str = Field(alias="CallSid")
    from_number: str | None = Field(default=None, alias="From")
    to_number: str | None = Field(default=None, alias="To")
    call_status: str | None = Field(default=None, alias="CallStatus")
    direction: str | None = Field(default=None, alias="Direction")
    recording_url: str | None = Field(default=None, alias="RecordingUrl")
    recording_duration: int | None = Field(default=None, alias="RecordingDuration")
    digits: str | None = Field(default=None, alias="Digits")
    # Speech: Bhashini-transcribed text forwarded by Exotel SR if configured.
    speech: str | None = Field(default=None, alias="Speech")
    created_time: str | None = Field(default=None, alias="CreatedTime")


# ---------------------------------------------------------------------------
# Abstract client
# ---------------------------------------------------------------------------


class ExotelClient(ABC):
    """Abstract interface for Exotel operations used by the voice gateway."""

    @abstractmethod
    async def fetch_recording(self, recording_url: str) -> bytes:
        """Download a call recording and return raw WAV bytes.

        Implementations must NOT log the URL (it may embed auth tokens or
        carry the citizen's phone number in the path).
        """

    @abstractmethod
    async def play_response(
        self,
        call_sid: str,
        audio_url: str | None = None,
        twiml: str | None = None,
    ) -> None:
        """Send a play / TwiML directive back to an active Exotel call.

        Exactly one of ``audio_url`` or ``twiml`` must be provided.
        """


# ---------------------------------------------------------------------------
# Fake client (tests + local dev)
# ---------------------------------------------------------------------------


class FakeExotelClient(ExotelClient):
    """In-memory Exotel stub.

    ``fetch_recording`` always returns a minimal 44-byte valid WAV.
    ``play_response`` records calls into ``play_calls`` deque for assertions.

    Both methods are async to match the real client's interface.
    """

    def __init__(self) -> None:
        self.play_calls: collections.deque[dict[str, Any]] = collections.deque()

    async def fetch_recording(self, recording_url: str) -> bytes:
        log.debug(
            "fake_exotel.fetch_recording",
            recording_url_len=len(recording_url),  # log only length, not URL
        )
        return _FAKE_WAV_BYTES

    async def play_response(
        self,
        call_sid: str,
        audio_url: str | None = None,
        twiml: str | None = None,
    ) -> None:
        if audio_url is None and twiml is None:
            raise ValueError("play_response requires audio_url or twiml")
        entry: dict[str, Any] = {"call_sid": call_sid}
        if audio_url is not None:
            entry["audio_url"] = audio_url
        if twiml is not None:
            entry["twiml"] = twiml
        self.play_calls.append(entry)
        log.debug("fake_exotel.play_response", call_sid=call_sid)


# ---------------------------------------------------------------------------
# Credentials settings (for RealExotelClient)
# ---------------------------------------------------------------------------


class ExotelSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    exotel_api_key: str | None = None
    exotel_api_token: str | None = None
    exotel_account_sid: str | None = None


# ---------------------------------------------------------------------------
# Real client
# ---------------------------------------------------------------------------


class RealExotelClient(ExotelClient):
    """Live Exotel API v1 client using httpx.

    Reads credentials from env vars:
      EXOTEL_API_KEY, EXOTEL_API_TOKEN, EXOTEL_ACCOUNT_SID

    Raises ``NotImplementedError`` if any credential is missing — this is
    intentional: Phase 3 has no real Exotel account for the pilot yet and we
    want a loud failure rather than a silent auth error.

    Recording download uses HTTP Basic auth (key:token) against the
    RecordingUrl directly (Exotel embeds the account SID in the URL path).
    Play-response uses the Exotel Calls API:
      POST https://api.exotel.com/v1/Accounts/{sid}/Calls/{call_sid}
    with ``Url`` (TwiML app URL) or custom XML body per Exotel docs.
    """

    _BASE = "https://api.exotel.com/v1"

    def __init__(self, timeout_s: float = 30.0) -> None:
        cfg = ExotelSettings()
        if not cfg.exotel_api_key or not cfg.exotel_api_token or not cfg.exotel_account_sid:
            raise NotImplementedError(
                "RealExotelClient requires EXOTEL_API_KEY, EXOTEL_API_TOKEN, "
                "and EXOTEL_ACCOUNT_SID environment variables. "
                "Set JANMITRA_USE_REAL_EXOTEL=0 (or leave unset) to use FakeExotelClient."
            )
        self._key = cfg.exotel_api_key
        self._token = cfg.exotel_api_token
        self._sid = cfg.exotel_account_sid
        self._timeout = timeout_s

    async def fetch_recording(self, recording_url: str) -> bytes:
        """Download recording bytes using Basic auth. URL is not logged."""
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(
                recording_url,
                auth=(self._key, self._token),
            )
            resp.raise_for_status()
        log.info(
            "exotel.fetch_recording.ok",
            content_length=len(resp.content),
            # Never log recording_url — may embed auth tokens.
        )
        return resp.content

    async def play_response(
        self,
        call_sid: str,
        audio_url: str | None = None,
        twiml: str | None = None,
    ) -> None:
        if audio_url is None and twiml is None:
            raise ValueError("play_response requires audio_url or twiml")

        url = f"{self._BASE}/Accounts/{self._sid}/Calls/{call_sid}"
        payload: dict[str, str] = {}
        if audio_url is not None:
            payload["Url"] = audio_url
        if twiml is not None:
            payload["Twiml"] = twiml

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                url,
                data=payload,
                auth=(self._key, self._token),
            )
            resp.raise_for_status()

        log.info("exotel.play_response.ok", call_sid=call_sid)


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def make_exotel_client(use_real: bool | None = None) -> ExotelClient:
    """Return an ExotelClient instance.

    Decision order:
    1. If ``use_real`` is explicitly provided, honour it.
    2. Otherwise check env var ``JANMITRA_USE_REAL_EXOTEL``:
       ``"1"`` or ``"true"`` (case-insensitive) → RealExotelClient.
       Anything else (including absent) → FakeExotelClient.

    RealExotelClient raises ``NotImplementedError`` at construction time
    if credentials are missing; the caller should catch that and fall back
    or surface a clear config error.
    """
    if use_real is None:
        raw = os.getenv("JANMITRA_USE_REAL_EXOTEL", "0").strip().lower()
        use_real = raw in ("1", "true", "yes")

    if use_real:
        log.info("exotel.client", mode="real")
        return RealExotelClient()

    log.info("exotel.client", mode="fake")
    return FakeExotelClient()
