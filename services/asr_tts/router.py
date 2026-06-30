"""API routes for asr-tts-service.

Endpoints
---------
POST /transcribe
    multipart/form-data: audio (UploadFile), source_language (str form field),
    conversation_id (optional str form field).
    Returns: {text, language_detected, confidence, latency_ms, model_used}.
    If conversation_id provided, writes an agent_actions row.

POST /synthesize
    JSON body: {text, target_language, voice?='female', conversation_id?}.
    Returns: audio/wav response body.
    ?format=base64 → JSON {audio_b64, audio_format, sample_rate}.
    If conversation_id provided, writes an agent_actions row.

POST /detect-language
    multipart/form-data: audio (UploadFile).
    Returns: {language_detected, confidence}.

SECURITY: Never log decoded audio bytes or transcribed text values.
Log only lengths, language codes, and latency.
"""
from __future__ import annotations

import base64
import hashlib
import json
import uuid
from typing import Any

import structlog
from fastapi import APIRouter, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import text

from .deps import BhashiniDep, SessionDep
from .service import detect_spoken_language, synthesize_speech, transcribe_audio

log = structlog.get_logger(__name__)

router = APIRouter()

# Maximum audio upload size: 10 MB.  Callers should compress audio before
# sending; 16 kHz 16-bit mono WAV at 10 MB ≈ 312 seconds of audio.
_MAX_AUDIO_BYTES = 10 * 1024 * 1024


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class TranscribeResponse(BaseModel):
    text: str
    language_detected: str
    # Optional: hosted ASR backends (e.g. OpenAI gpt-4o-mini-transcribe) do not
    # expose a confidence score in the basic response. Local Whisper does.
    confidence: float | None = None
    latency_ms: int
    model_used: str


class SynthesizeRequest(BaseModel):
    text: str
    target_language: str
    voice: str = "female"
    conversation_id: str | None = None


class SynthesizeBase64Response(BaseModel):
    audio_b64: str
    audio_format: str
    sample_rate: int


class DetectLanguageResponse(BaseModel):
    language_detected: str
    confidence: float | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _write_agent_action(
    session: Any,
    conversation_id: str,
    tool_name: str,
    tool_input: dict[str, Any],
    tool_output: dict[str, Any],
) -> None:
    """Write an agent_actions row for the given conversation turn.

    SECURITY: tool_input and tool_output MUST NOT contain raw audio bytes
    or transcribed text. Callers must sanitise before passing here.
    """
    # Validate conversation_id is a well-formed UUID.
    try:
        conv_uuid = uuid.UUID(conversation_id)
    except ValueError:
        log.warning(
            "asr_tts.agent_action.invalid_conversation_id",
            conversation_id_hash=hashlib.sha256(conversation_id.encode()).hexdigest()[:12],
        )
        return

    try:
        await session.execute(
            text(
                """
                INSERT INTO agent_actions
                    (action_id, conversation_id, agent_name, tool_name,
                     tool_input, tool_output, created_at)
                VALUES
                    (gen_random_uuid(), :conv_id, 'asr_tts_service', :tool_name,
                     CAST(:tool_input AS jsonb), CAST(:tool_output AS jsonb),
                     NOW())
                """
            ),
            {
                "conv_id": str(conv_uuid),
                "tool_name": tool_name,
                "tool_input": json.dumps(tool_input),
                "tool_output": json.dumps(tool_output),
            },
        )
        await session.commit()
    except Exception as exc:
        # Agent action logging is best-effort — never fail the main response.
        await session.rollback()
        log.warning(
            "asr_tts.agent_action.write_failed",
            tool_name=tool_name,
            error_type=type(exc).__name__,
        )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe_endpoint(
    bhashini: BhashiniDep,
    session: SessionDep,
    audio: UploadFile,
    source_language: str = Form(..., description="BCP-47 language code: or/hi/en/sat/kxu/hoc"),
    conversation_id: str | None = Form(None, description="Optional UUID of the active conversation"),
) -> TranscribeResponse:
    """Transcribe an uploaded audio file to text.

    Accepts multipart/form-data with fields:
    - audio: audio file (WAV preferred; 16 kHz 16-bit mono)
    - source_language: BCP-47 language code
    - conversation_id: (optional) to link to an existing conversation
    """
    audio_bytes = await audio.read()
    if len(audio_bytes) > _MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Audio too large. Max {_MAX_AUDIO_BYTES // 1024 // 1024} MB.",
        )
    if len(audio_bytes) == 0:
        raise HTTPException(status_code=422, detail="Audio file is empty.")

    # Log only safe metadata — never the audio bytes themselves.
    log.info(
        "asr_tts.transcribe",
        source_language=source_language,
        audio_bytes_len=len(audio_bytes),
        has_conversation_id=conversation_id is not None,
    )

    try:
        result = await transcribe_audio(bhashini, audio_bytes, source_language)
    except NotImplementedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        log.error(
            "asr_tts.transcribe.failed",
            source_language=source_language,
            audio_bytes_len=len(audio_bytes),
            error_type=type(exc).__name__,
        )
        raise HTTPException(status_code=502, detail="ASR service unavailable.") from exc

    # Write agent_action if conversation_id supplied.
    if conversation_id:
        # SECURITY: do NOT include transcribed text in tool_output here;
        # only log safe metadata (language, length). Transcribed text may
        # contain PII (names, IDs spoken by the citizen).
        await _write_agent_action(
            session=session,
            conversation_id=conversation_id,
            tool_name="asr_transcribe",
            tool_input={
                "source_language": source_language,
                "audio_bytes_len": len(audio_bytes),
            },
            tool_output={
                "language_detected": result["language_detected"],
                "confidence": result["confidence"],
                "text_len": len(result.get("text", "")),
                "model_used": result.get("model_used", ""),
            },
        )

    return TranscribeResponse(
        text=result["text"],
        language_detected=result["language_detected"],
        confidence=result["confidence"],
        latency_ms=result["latency_ms"],
        model_used=result["model_used"],
    )


@router.post("/synthesize")
async def synthesize_endpoint(
    bhashini: BhashiniDep,
    session: SessionDep,
    body: SynthesizeRequest,
    response_format: str | None = Query(
        None,
        alias="format",
        description="Set to 'base64' to get JSON with audio_b64 instead of raw WAV bytes",
    ),
) -> Response:
    """Synthesize text to speech.

    Request body (JSON):
    - text: input text (UTF-8; may include Odia/Devanagari)
    - target_language: BCP-47 code (or/hi/en/sat)
    - voice: 'female' (default) or 'male'
    - conversation_id: (optional) links to existing conversation

    Returns audio/wav binary by default.
    With ?format=base64, returns JSON {audio_b64, audio_format, sample_rate}.
    """
    if not body.text.strip():
        raise HTTPException(status_code=422, detail="text must not be empty.")

    log.info(
        "asr_tts.synthesize",
        target_language=body.target_language,
        text_len=len(body.text),
        voice=body.voice,
        has_conversation_id=body.conversation_id is not None,
    )

    try:
        result = await synthesize_speech(
            bhashini,
            text=body.text,
            target_language=body.target_language,
            voice=body.voice,
        )
    except NotImplementedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        log.error(
            "asr_tts.synthesize.failed",
            target_language=body.target_language,
            text_len=len(body.text),
            error_type=type(exc).__name__,
        )
        raise HTTPException(status_code=502, detail="TTS service unavailable.") from exc

    audio_bytes: bytes = result["audio"]

    # Write agent_action if conversation_id supplied.
    if body.conversation_id:
        await _write_agent_action(
            session=session,
            conversation_id=body.conversation_id,
            tool_name="tts_synthesize",
            tool_input={
                "target_language": body.target_language,
                "voice": body.voice,
                "text_len": len(body.text),
            },
            tool_output={
                "audio_format": result.get("audio_format", "wav"),
                "sample_rate": result.get("sample_rate", 16000),
                "audio_bytes_len": len(audio_bytes),
                "model_used": result.get("model_used", ""),
            },
        )

    # Return base64 JSON if requested.
    if response_format == "base64":
        payload: dict[str, Any] = {
            "audio_b64": base64.b64encode(audio_bytes).decode("ascii"),
            "audio_format": result.get("audio_format", "wav"),
            "sample_rate": result.get("sample_rate", 16000),
        }
        return Response(
            content=json.dumps(payload),
            media_type="application/json",
        )

    # Default: return raw WAV bytes.
    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers={
            "Content-Disposition": "attachment; filename=tts_output.wav",
            "X-Sample-Rate": str(result.get("sample_rate", 16000)),
            "X-Model-Used": result.get("model_used", ""),
        },
    )


@router.post("/detect-language", response_model=DetectLanguageResponse)
async def detect_language_endpoint(
    bhashini: BhashiniDep,
    audio: UploadFile,
) -> DetectLanguageResponse:
    """Detect the spoken language from an audio upload.

    Accepts multipart/form-data with field:
    - audio: audio file (WAV preferred; 16 kHz 16-bit mono)

    Returns {language_detected, confidence}.
    FakeBhashiniClient always returns 'or' with confidence 0.92.
    RealBhashiniClient uses the Bhashini language-ID pipeline.
    """
    audio_bytes = await audio.read()
    if len(audio_bytes) > _MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Audio too large. Max {_MAX_AUDIO_BYTES // 1024 // 1024} MB.",
        )
    if len(audio_bytes) == 0:
        raise HTTPException(status_code=422, detail="Audio file is empty.")

    log.info(
        "asr_tts.detect_language",
        audio_bytes_len=len(audio_bytes),
    )

    try:
        result = await detect_spoken_language(bhashini, audio_bytes)
    except Exception as exc:
        log.error(
            "asr_tts.detect_language.failed",
            audio_bytes_len=len(audio_bytes),
            error_type=type(exc).__name__,
        )
        raise HTTPException(status_code=502, detail="Language detection unavailable.") from exc

    return DetectLanguageResponse(
        language_detected=result["language_detected"],
        confidence=result["confidence"],
    )
