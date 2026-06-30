"""Fake SMS / WhatsApp clients + notification dispatch helpers.

No real provider calls are made in Phase 1/2. Clients log structurally
with citizen_id, template_key, and the *keys* of template vars — never
their values (PII discipline).

A module-level ``collections.deque(maxlen=100)`` ring buffer is owned by
the FastAPI app state (``app.state.recent``) and populated by
``record_dispatch``.  This module exposes helpers that callers (router.py
and subscriber.py) use to dispatch and record.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

import structlog

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Type aliases
# ---------------------------------------------------------------------------

NotificationChannel = Literal["sms", "whatsapp"]

DispatchRecord = dict[str, Any]  # serialisable dict stored in the ring buffer


# ---------------------------------------------------------------------------
# Stub provider clients
# ---------------------------------------------------------------------------


class FakeSmsClient:
    """Stub SMS provider — logs intent, does nothing else."""

    def send(
        self,
        citizen_id: uuid.UUID,
        template_key: str,
        vars_keys: list[str],
    ) -> None:
        log.info(
            "sms.sent",
            citizen_id=str(citizen_id),
            template_key=template_key,
            vars_keys=vars_keys,
        )


class FakeWhatsAppClient:
    """Stub WhatsApp provider — logs intent, does nothing else."""

    def send(
        self,
        citizen_id: uuid.UUID,
        template_key: str,
        vars_keys: list[str],
    ) -> None:
        log.info(
            "whatsapp.sent",
            citizen_id=str(citizen_id),
            template_key=template_key,
            vars_keys=vars_keys,
        )


# Module-level singletons — cheap to construct (no I/O).
_sms = FakeSmsClient()
_whatsapp = FakeWhatsAppClient()


# ---------------------------------------------------------------------------
# Dispatch helpers
# ---------------------------------------------------------------------------


def send_notification(
    channel: NotificationChannel,
    citizen_id: uuid.UUID,
    template_key: str,
    vars: dict[str, Any],
) -> None:
    """Send a notification via the stub provider for *channel*.

    Only the *keys* of ``vars`` are logged, never the values.
    """
    vars_keys = sorted(vars.keys())
    if channel == "sms":
        _sms.send(citizen_id, template_key, vars_keys)
    else:
        _whatsapp.send(citizen_id, template_key, vars_keys)


def record_dispatch(
    recent: Any,  # collections.deque — typed as Any to avoid circular import
    channel: NotificationChannel,
    citizen_id: uuid.UUID,
    template_key: str,
    vars: dict[str, Any],
) -> None:
    """Append a dispatch record to the ring buffer.

    Stores only vars *keys*, not values, to avoid PII leakage.
    """
    record: DispatchRecord = {
        "channel": channel,
        "citizen_id": str(citizen_id),
        "template_key": template_key,
        "vars_keys": sorted(vars.keys()),
        "timestamp": datetime.now(UTC).isoformat(),
    }
    recent.append(record)


def dispatch_and_record(
    recent: Any,
    channel: NotificationChannel,
    citizen_id: uuid.UUID,
    template_key: str,
    vars: dict[str, Any],
) -> None:
    """Convenience: send + record in one call."""
    send_notification(channel, citizen_id, template_key, vars)
    record_dispatch(recent, channel, citizen_id, template_key, vars)
