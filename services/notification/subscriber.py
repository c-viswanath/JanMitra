"""Redis Pub/Sub subscriber — consumes grievance, SLA, and disbursement events.

Channel constants are defined here; ``start_subscriber`` is launched as a
background asyncio task from the lifespan in ``main.py``.

Dispatch rules
--------------
- sla.breaches          → SMS + WhatsApp
- grievance.events      → SMS  (status updates)
- disbursement.events   → SMS + WhatsApp  (success or failure)

CRITICAL: only citizen_id (UUID string) and template_key and vars KEYS are
ever logged — never the template variable *values* (PII discipline).
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import structlog
from fastapi import FastAPI

from .service import dispatch_and_record

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Channel constants
# ---------------------------------------------------------------------------

CHANNEL_GRIEVANCE_EVENTS = "grievance.events"
CHANNEL_SLA_BREACHES = "sla.breaches"
CHANNEL_DISBURSEMENT_EVENTS = "disbursement.events"

ALL_CHANNELS = (CHANNEL_GRIEVANCE_EVENTS, CHANNEL_SLA_BREACHES, CHANNEL_DISBURSEMENT_EVENTS)

# ---------------------------------------------------------------------------
# Internal dispatch logic
# ---------------------------------------------------------------------------


async def _dispatch(channel: str, data: dict[str, Any], state: Any) -> None:
    """Route a decoded pub/sub message to the appropriate notification(s).

    ``state`` is ``app.state``; we read ``state.recent`` (the ring buffer)
    from it and pass it down to ``dispatch_and_record``.
    """
    recent = state.recent

    if channel == CHANNEL_SLA_BREACHES:
        # Payload: {grievance_id, tracking_no, citizen_id, department_id, hours_overdue}
        raw_citizen_id = data.get("citizen_id")
        if raw_citizen_id is None:
            log.warning("sla_breach.missing_citizen_id", channel=channel)
            return
        try:
            citizen_id = uuid.UUID(str(raw_citizen_id))
        except ValueError:
            log.warning("sla_breach.invalid_citizen_id", channel=channel)
            return

        template_key = "sla_breach_alert"
        vars_: dict[str, Any] = {
            "grievance_id": data.get("grievance_id"),
            "tracking_no": data.get("tracking_no"),
            "department_id": data.get("department_id"),
            "hours_overdue": data.get("hours_overdue"),
        }
        log.info(
            "dispatch.sla_breach",
            citizen_id=str(citizen_id),
            template_key=template_key,
            vars_keys=sorted(vars_.keys()),
        )
        dispatch_and_record(recent, "sms", citizen_id, template_key, vars_)
        dispatch_and_record(recent, "whatsapp", citizen_id, template_key, vars_)

    elif channel == CHANNEL_GRIEVANCE_EVENTS:
        # Payload: {event_type, grievance_id, tracking_no, citizen_id, status, message?}
        raw_citizen_id = data.get("citizen_id")
        if raw_citizen_id is None:
            log.warning("grievance_event.missing_citizen_id", channel=channel)
            return
        try:
            citizen_id = uuid.UUID(str(raw_citizen_id))
        except ValueError:
            log.warning("grievance_event.invalid_citizen_id", channel=channel)
            return

        template_key = f"grievance_status_{data.get('status', 'updated')}"
        vars_: dict[str, Any] = {  # type: ignore[no-redef]
            "grievance_id": data.get("grievance_id"),
            "tracking_no": data.get("tracking_no"),
            "status": data.get("status"),
            "event_type": data.get("event_type"),
        }
        # Include 'message' key only if present (don't log value).
        if "message" in data:
            vars_["message"] = data["message"]

        log.info(
            "dispatch.grievance_event",
            citizen_id=str(citizen_id),
            template_key=template_key,
            vars_keys=sorted(vars_.keys()),
        )
        dispatch_and_record(recent, "sms", citizen_id, template_key, vars_)

    elif channel == CHANNEL_DISBURSEMENT_EVENTS:
        # Payload: {disbursement_id, entitlement_id, citizen_id, status, amount}
        raw_citizen_id = data.get("citizen_id")
        if raw_citizen_id is None:
            log.warning("disbursement_event.missing_citizen_id", channel=channel)
            return
        try:
            citizen_id = uuid.UUID(str(raw_citizen_id))
        except ValueError:
            log.warning("disbursement_event.invalid_citizen_id", channel=channel)
            return

        status = data.get("status", "unknown")
        # Only SMS+WhatsApp for terminal statuses; log a warning for others.
        if status not in ("success", "failure", "credited", "failed", "reversed"):
            log.info(
                "dispatch.disbursement_event.skipped",
                citizen_id=str(citizen_id),
                status=status,
                reason="non-terminal status",
            )
            return

        template_key = f"disbursement_{status}"
        vars_: dict[str, Any] = {  # type: ignore[no-redef]
            "disbursement_id": data.get("disbursement_id"),
            "entitlement_id": data.get("entitlement_id"),
            "status": status,
            "amount": data.get("amount"),
        }
        log.info(
            "dispatch.disbursement_event",
            citizen_id=str(citizen_id),
            template_key=template_key,
            vars_keys=sorted(vars_.keys()),
        )
        dispatch_and_record(recent, "sms", citizen_id, template_key, vars_)
        dispatch_and_record(recent, "whatsapp", citizen_id, template_key, vars_)

    else:
        log.warning("subscriber.unknown_channel", channel=channel)


# ---------------------------------------------------------------------------
# Pub/Sub subscriber coroutine
# ---------------------------------------------------------------------------


async def start_subscriber(app: FastAPI) -> None:
    """Consume messages from all subscribed Redis channels indefinitely.

    Intended to be run as an ``asyncio`` background task from the lifespan.
    Handles ``CancelledError`` cleanly so the lifespan shutdown is tidy.
    """
    pubsub = app.state.redis.pubsub()
    await pubsub.subscribe(*ALL_CHANNELS)
    log.info("subscriber.started", channels=list(ALL_CHANNELS))
    try:
        async for msg in pubsub.listen():
            if msg["type"] != "message":
                continue
            raw_data = msg["data"]
            try:
                data: dict[str, Any] = json.loads(raw_data)
            except (json.JSONDecodeError, TypeError) as exc:
                log.warning(
                    "subscriber.bad_json",
                    channel=msg.get("channel"),
                    error=str(exc),
                )
                continue
            channel = msg["channel"]
            try:
                await _dispatch(channel, data, app.state)
            except Exception as exc:
                log.error(
                    "subscriber.dispatch_error",
                    channel=channel,
                    error=str(exc),
                )
    except asyncio.CancelledError:
        log.info("subscriber.cancelled")
    finally:
        await pubsub.unsubscribe(*ALL_CHANNELS)
        await pubsub.aclose()
        log.info("subscriber.stopped")
