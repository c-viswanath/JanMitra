"""API routes for notification-service."""
from __future__ import annotations

import uuid
from typing import Any, Literal

import structlog
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from .service import NotificationChannel, dispatch_and_record

log = structlog.get_logger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class SendNotificationRequest(BaseModel):
    channel: Literal["sms", "whatsapp"]
    citizen_id: uuid.UUID
    template_key: str
    vars: dict[str, Any] = {}


class SendNotificationResponse(BaseModel):
    status: str
    channel: str
    citizen_id: str
    template_key: str


class DispatchRecord(BaseModel):
    channel: str
    citizen_id: str
    template_key: str
    vars_keys: list[str]
    timestamp: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/notifications/send",
    response_model=SendNotificationResponse,
    status_code=202,
    summary="Manually dispatch a notification",
)
async def send_notification_endpoint(
    body: SendNotificationRequest,
    request: Request,
) -> Any:
    """Manually dispatch a notification to a citizen via SMS or WhatsApp.

    Accepts template_key + vars dict. Only the *keys* of vars are logged —
    values are never written to logs (PII discipline).
    """
    channel: NotificationChannel = body.channel
    try:
        dispatch_and_record(
            request.app.state.recent,
            channel,
            body.citizen_id,
            body.template_key,
            body.vars,
        )
    except Exception as exc:
        log.error(
            "notification.send.error",
            channel=channel,
            citizen_id=str(body.citizen_id),
            template_key=body.template_key,
            error=str(exc),
        )
        raise HTTPException(status_code=500, detail="dispatch failed") from exc

    return SendNotificationResponse(
        status="queued",
        channel=channel,
        citizen_id=str(body.citizen_id),
        template_key=body.template_key,
    )


@router.get(
    "/notifications/recent",
    response_model=list[DispatchRecord],
    summary="Recent dispatches (ring buffer, most-recent-first)",
)
async def recent_notifications(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
) -> Any:
    """Return the most-recent dispatches from the in-memory ring buffer.

    The ring buffer holds at most 100 entries (deque maxlen=100).
    Returns most-recent-first, up to *limit* entries.
    """
    recent: list[dict[str, Any]] = list(request.app.state.recent)
    # deque is ordered oldest-first; reverse for most-recent-first
    recent.reverse()
    return recent[:limit]
