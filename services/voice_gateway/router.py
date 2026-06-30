"""API routes for voice-gateway service (port 8009).

Endpoints
---------
POST /voice/exotel/incoming   — Exotel webhook (call started / recording ready)
POST /voice/exotel/recording  — Exotel recording-completed callback
POST /voice/audio             — WebRTC / demo microphone path (multipart/form-data)
POST /voice/text              — Text-only bypass (no STT/TTS), returns JSON
GET  /voice/web-demo          — Self-contained HTML demo page

PII note: Exotel ``From`` / ``To`` fields are phone numbers.  They are parsed
into ExotelWebhookEvent but NEVER logged at INFO.  Only call_sid and
content-lengths appear in structured logs.
"""

from __future__ import annotations

from typing import Annotated

import structlog
from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel as _BM

from shared.clients.exotel import ExotelWebhookEvent

from .deps import ExotelDep, SessionDep, SessionFactoryDep
from .service import (
    create_voice_conversation,
    ping_asr_tts,
    ping_orchestrator,
    process_voice_turn,
    run_orchestrator_turn,
)
from .web_demo import get_demo_html

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/voice")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_WAV_CONTENT_TYPE = "audio/wav"
_TWIML_CONTENT_TYPE = "application/xml"
_CONV_ID_HEADER = "X-JanMitra-Conversation-Id"


def _twiml_record(conversation_id: str) -> str:
    """TwiML response asking Exotel to record up to 30 s.

    The Record action URL carries the conversation_id back so the next
    webhook (/voice/exotel/recording) can continue the same conversation
    instead of starting fresh.
    """
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Record action="/voice/exotel/recording?conversation_id={conversation_id}" '
        'maxLength="30" playBeep="true" finishOnKey="#" />'
        "</Response>"
    )


def _twiml_play(audio_url: str | None) -> str:
    """TwiML response to play the synthesized reply.

    Phase 3 has no MinIO uploads yet (Phase 4); when audio_url is None we
    fall back to a <Say> directive so the call doesn't die silently.
    """
    if audio_url:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f"<Response><Play>{audio_url}</Play></Response>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response><Say>Your response is being prepared.</Say><Hangup/></Response>"
    )


def _twiml_noop() -> str:
    """TwiML response that just acknowledges and hangs up (busy/no-answer/etc.)."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response><Hangup/></Response>"
    )


def _twiml_response(xml: str, conversation_id: str | None) -> Response:
    """Build a proper Exotel/Twilio TwiML XML response.

    The conversation_id is also sent back in a custom header for clients
    (e.g. our own tests, dashboards) that want to read it without parsing XML.
    """
    headers = {_CONV_ID_HEADER: conversation_id} if conversation_id else None
    return Response(content=xml, media_type=_TWIML_CONTENT_TYPE, headers=headers)


def _parse_exotel_form(**kwargs: str | None) -> ExotelWebhookEvent:
    """Build an ExotelWebhookEvent from raw form fields."""
    # FastAPI Form() fields are passed as kwargs; filter out None so Pydantic
    # model_validate uses its own defaults.
    data = {k: v for k, v in kwargs.items() if v is not None}
    return ExotelWebhookEvent.model_validate(data, by_alias=True)


# ---------------------------------------------------------------------------
# Exotel webhook — incoming call
# ---------------------------------------------------------------------------


@router.post("/exotel/incoming")
async def exotel_incoming(
    request: Request,
    session: SessionDep,
    session_factory: SessionFactoryDep,
    exotel: ExotelDep,
    CallSid: Annotated[str, Form()],
    CallStatus: Annotated[str | None, Form()] = None,
    Direction: Annotated[str | None, Form()] = None,
    RecordingUrl: Annotated[str | None, Form()] = None,
    RecordingDuration: Annotated[str | None, Form()] = None,
    From: Annotated[str | None, Form(alias="From")] = None,
    To: Annotated[str | None, Form(alias="To")] = None,
    CreatedTime: Annotated[str | None, Form()] = None,
    Speech: Annotated[str | None, Form()] = None,
) -> Response:
    """Handle Exotel's initial and in-progress webhook events.

    Returns TwiML XML (Content-Type: application/xml) as Exotel/Twilio
    require — NOT JSON. Conversation_id is also surfaced via the
    X-JanMitra-Conversation-Id response header for non-Exotel callers.

    * CallStatus='in-progress' (or absent)  → create conversation, return
      <Record> directive.
    * CallStatus='completed' with RecordingUrl → fetch recording, run full
      voice turn, return <Play>/<Say> directive.
    * Other statuses → <Hangup/>.
    """
    event = _parse_exotel_form(
        CallSid=CallSid,
        CallStatus=CallStatus,
        Direction=Direction,
        RecordingUrl=RecordingUrl,
        RecordingDuration=RecordingDuration,
        From=From,
        To=To,
        CreatedTime=CreatedTime,
        Speech=Speech,
    )

    # Log only safe fields — never From/To.
    log.info(
        "voice.exotel.incoming",
        call_sid=event.call_sid,
        call_status=event.call_status,
        has_recording=bool(event.recording_url),
        recording_duration=event.recording_duration,
    )

    status = (event.call_status or "").lower()

    # --- Call started: create conversation, ask Exotel to record ---
    if status in ("in-progress", "ringing", "") or not status:
        conv_id = await create_voice_conversation(session, language="or")
        log.info(
            "voice.exotel.record_started",
            call_sid=event.call_sid,
            conversation_id=conv_id,
        )
        return _twiml_response(_twiml_record(conv_id), conv_id)

    # --- Recording ready: full voice pipeline ---
    if status == "completed" and event.recording_url:
        return await _handle_recording(event, session, session_factory, exotel)

    # Acknowledge other statuses (busy, no-answer, failed, etc.)
    return _twiml_response(_twiml_noop(), None)


# ---------------------------------------------------------------------------
# Exotel webhook — recording completed (alternative endpoint)
# ---------------------------------------------------------------------------


@router.post("/exotel/recording")
async def exotel_recording(
    request: Request,
    session: SessionDep,
    session_factory: SessionFactoryDep,
    exotel: ExotelDep,
    CallSid: Annotated[str, Form()],
    CallStatus: Annotated[str | None, Form()] = None,
    Direction: Annotated[str | None, Form()] = None,
    RecordingUrl: Annotated[str | None, Form()] = None,
    RecordingDuration: Annotated[str | None, Form()] = None,
    From: Annotated[str | None, Form(alias="From")] = None,
    To: Annotated[str | None, Form(alias="To")] = None,
    CreatedTime: Annotated[str | None, Form()] = None,
    Speech: Annotated[str | None, Form()] = None,
) -> Response:
    """Handle Exotel's recording-completed webhook specifically.

    Returns TwiML XML (NOT JSON). Exotel may send the recording-completed
    event to a separate URL configured in the telephony app; delegates to
    the same recording handler as /incoming.
    """
    event = _parse_exotel_form(
        CallSid=CallSid,
        CallStatus=CallStatus,
        Direction=Direction,
        RecordingUrl=RecordingUrl,
        RecordingDuration=RecordingDuration,
        From=From,
        To=To,
        CreatedTime=CreatedTime,
        Speech=Speech,
    )

    log.info(
        "voice.exotel.recording_callback",
        call_sid=event.call_sid,
        has_recording=bool(event.recording_url),
        recording_duration=event.recording_duration,
    )

    if not event.recording_url:
        raise HTTPException(status_code=422, detail="RecordingUrl is required")

    return await _handle_recording(event, session, session_factory, exotel)


async def _handle_recording(
    event: ExotelWebhookEvent,
    session: SessionDep,
    session_factory: SessionFactoryDep,
    exotel: ExotelDep,
) -> Response:
    """Shared recording pipeline: fetch → STT → orchestrator → TTS → play.

    Returns a TwiML XML response (NOT JSON).
    """
    from shared.clients.exotel import ExotelClient as _EC  # noqa: F401

    # 1. Fetch recording audio.
    assert event.recording_url is not None  # guarded by callers
    audio_bytes = await exotel.fetch_recording(event.recording_url)
    log.info(
        "voice.recording.fetched",
        call_sid=event.call_sid,
        audio_bytes=len(audio_bytes),
    )

    # 2. Create a fresh conversation (Exotel doesn't carry our conv_id back).
    conv_id = await create_voice_conversation(session, language="or")

    # 3. Full voice pipeline.
    result = await process_voice_turn(
        audio_bytes=audio_bytes,
        source_language="or",
        conversation_id=conv_id,
        session=session,
        session_factory=session_factory,
        audio_mime="audio/wav",  # Exotel recordings are WAV
    )
    wav_bytes = result["audio_bytes"]
    conv_id = result["conversation_id"]

    log.info(
        "voice.turn.done",
        call_sid=event.call_sid,
        conversation_id=conv_id,
        response_wav_bytes=len(wav_bytes),
    )

    # 4. Return a TwiML play directive. In production wav_bytes would be
    #    uploaded to MinIO and the URL passed via <Play> (Phase 4). For now
    #    we fall back to a <Say> placeholder so the call doesn't die.
    return _twiml_response(_twiml_play(audio_url=None), conv_id)


# ---------------------------------------------------------------------------
# WebRTC / browser microphone path
# ---------------------------------------------------------------------------


class VoiceAudioResponse(_BM):
    """Shape of /voice/audio response.

    Returns text + base64 audio in one JSON payload so the admin-ui
    transcript can update and the browser can play the reply without
    a second round-trip.
    """

    conversation_id: str
    turn_no: int
    user_text: str
    assistant_text: str
    language_detected: str
    reply_language: str
    audio_base64: str
    audio_mime: str = "audio/wav"


@router.post("/audio", response_model=VoiceAudioResponse)
async def voice_audio(
    session: SessionDep,
    session_factory: SessionFactoryDep,
    audio: UploadFile,
    conversation_id: str | None = Form(default=None),
    source_language: str = Form(default="or"),
) -> VoiceAudioResponse:
    """Accept multipart audio, run STT→orchestrator→TTS, return JSON+audio.

    ``conversation_id`` is optional.  If absent a new voice conversation row
    is created.  The conversation_id is echoed in ``X-Conversation-Id``
    AND in the JSON body so JS clients can carry it forward.

    Every stage of the pipeline is persisted to ``voice_turn_events``;
    citizen + agent audio land in ``message_audio``.
    """
    audio_bytes = await audio.read()
    audio_mime = audio.content_type or "audio/webm"
    log.info(
        "voice.audio.received",
        audio_bytes=len(audio_bytes),
        audio_mime=audio_mime,
        source_language=source_language,
        has_conversation_id=conversation_id is not None,
    )

    if not audio_bytes:
        raise HTTPException(status_code=422, detail="audio file is empty")

    if not conversation_id:
        conversation_id = await create_voice_conversation(session, language=source_language)

    try:
        result = await process_voice_turn(
            audio_bytes=audio_bytes,
            source_language=source_language,
            conversation_id=conversation_id,
            session=session,
            session_factory=session_factory,
            audio_mime=audio_mime,
        )
    except Exception as exc:
        log.error(
            "voice.audio.failed",
            conversation_id=conversation_id,
            error_type=type(exc).__name__,
            error_message=str(exc)[:300],
        )
        raise HTTPException(
            status_code=502,
            detail={
                "error": "voice_pipeline_failed",
                "stage": type(exc).__name__,
                "message": str(exc)[:300],
                "conversation_id": conversation_id,
            },
        ) from exc

    import base64

    log.info(
        "voice.audio.done",
        conversation_id=result["conversation_id"],
        turn_no=result["turn_no"],
        response_wav_bytes=len(result["audio_bytes"]),
        user_text_len=len(result["user_text"]),
        assistant_text_len=len(result["assistant_text"]),
    )

    return VoiceAudioResponse(
        conversation_id=result["conversation_id"],
        turn_no=result["turn_no"],
        user_text=result["user_text"],
        assistant_text=result["assistant_text"],
        language_detected=result["language_detected"],
        reply_language=result["reply_language"],
        audio_base64=base64.b64encode(result["audio_bytes"]).decode("ascii"),
        audio_mime="audio/wav",
    )


# ---------------------------------------------------------------------------
# Text bypass
# ---------------------------------------------------------------------------


class TextTurnBody(_BM):
    conversation_id: str | None = None
    user_text: str
    language: str = "or"


class TextTurnResponse(_BM):
    conversation_id: str
    assistant_text: str
    language: str


@router.post("/text", response_model=TextTurnResponse)
async def voice_text(
    body: TextTurnBody,
    session: SessionDep,
) -> TextTurnResponse:
    """Text-only path: skip STT/TTS, just hit the orchestrator.

    Useful for the demo dashboard and for integration tests.
    Logs only conversation_id — not user_text or assistant_text at INFO.
    """
    conv_id = body.conversation_id
    if not conv_id:
        conv_id = await create_voice_conversation(session, language=body.language)

    orch_result = await run_orchestrator_turn(conv_id, body.user_text)
    assistant_text: str = orch_result.get("assistant_text", "")
    reply_lang: str = orch_result.get("language", body.language)

    log.info(
        "voice.text.done",
        conversation_id=conv_id,
        language=reply_lang,
    )

    return TextTurnResponse(
        conversation_id=conv_id,
        assistant_text=assistant_text,
        language=reply_lang,
    )


# ---------------------------------------------------------------------------
# Web demo
# ---------------------------------------------------------------------------


@router.get("/web-demo", response_class=HTMLResponse, include_in_schema=False)
async def web_demo() -> str:
    """Serve the self-contained voice demo HTML page."""
    return get_demo_html()


# ---------------------------------------------------------------------------
# Readiness sub-check (called from main.py /readyz)
# ---------------------------------------------------------------------------


async def readyz_checks() -> dict[str, bool]:
    """Run all upstream health checks.  Returns a dict of component→ok."""
    return {
        "asr_tts": await ping_asr_tts(),
        "orchestrator": await ping_orchestrator(),
    }
