"""Tests for notification-service.

Covers:
  - POST /notifications/send  → ring buffer record created
  - GET /notifications/recent → returns ring buffer, most-recent-first, capped at 100
  - _dispatch (grievance.events)     → single SMS entry
  - _dispatch (sla.breaches)         → SMS + WhatsApp entries
  - PII discipline: no plaintext values logged from citizen_id payloads
"""
from __future__ import annotations

import re
import uuid
from collections import deque
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from services.notification.main import create_app
from services.notification.subscriber import (
    CHANNEL_GRIEVANCE_EVENTS,
    CHANNEL_SLA_BREACHES,
    _dispatch,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def notif_client() -> httpx.AsyncClient:
    """ASGI test client for notification-service.

    The service uses no DB session; it only needs app.state.redis and
    app.state.recent.  We bypass the lifespan entirely — set state manually
    so we can inspect the ring buffer after each call.
    """
    from fakeredis import aioredis as fakeredis_async

    app = create_app()

    # Inject a fresh fake Redis and ring buffer BEFORE the app processes
    # requests.  We override app.state directly; the lifespan is never
    # awaited in ASGI test mode (the client does not trigger startup).
    fake_redis = fakeredis_async.FakeRedis(decode_responses=True)
    app.state.redis = fake_redis
    app.state.recent: deque[dict[str, Any]] = deque(maxlen=100)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

_CITIZEN_ID = str(uuid.uuid4())
_GRIEVANCE_TRACKING_NO = "GRIV-20260612-ABCD01"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_send_records_in_ring_buffer(notif_client: httpx.AsyncClient) -> None:
    """POST /notifications/send creates a ring-buffer entry; GET /recent returns it.

    Verify:
    - Response is 202 with status='queued'
    - GET /recent returns exactly 1 entry
    - Entry channel == 'sms', template_key correct
    - Entry does NOT contain the raw tracking_no value (only vars_keys are stored)
    """
    payload = {
        "channel": "sms",
        "citizen_id": _CITIZEN_ID,
        "template_key": "grievance_filed",
        "vars": {"tracking_no": _GRIEVANCE_TRACKING_NO},
    }
    resp = await notif_client.post("/notifications/send", json=payload)
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "queued"
    assert body["channel"] == "sms"
    assert body["template_key"] == "grievance_filed"

    recent_resp = await notif_client.get("/notifications/recent")
    assert recent_resp.status_code == 200
    recent = recent_resp.json()
    assert len(recent) == 1

    entry = recent[0]
    assert entry["channel"] == "sms"
    assert entry["template_key"] == "grievance_filed"
    # Only keys stored — raw value must NOT appear
    assert "tracking_no" in entry["vars_keys"]
    assert _GRIEVANCE_TRACKING_NO not in str(entry)


@pytest.mark.asyncio
async def test_recent_is_capped_at_max(notif_client: httpx.AsyncClient) -> None:
    """Sending 105 notifications must never cause /recent to return more than 100."""
    for i in range(105):
        payload = {
            "channel": "sms",
            "citizen_id": str(uuid.uuid4()),
            "template_key": f"test_template_{i}",
            "vars": {},
        }
        resp = await notif_client.post("/notifications/send", json=payload)
        assert resp.status_code == 202

    # Default limit is 20; set limit=100 to probe the cap.
    recent_resp = await notif_client.get("/notifications/recent", params={"limit": 100})
    assert recent_resp.status_code == 200
    recent = recent_resp.json()
    assert len(recent) <= 100


@pytest.mark.asyncio
async def test_subscriber_dispatches_grievance_event() -> None:
    """_dispatch on grievance.events must add exactly one SMS entry to the ring buffer."""
    recent: deque[dict[str, Any]] = deque(maxlen=100)
    state = SimpleNamespace(recent=recent)

    data = {
        "event_type": "status_update",
        "grievance_id": str(uuid.uuid4()),
        "tracking_no": "GRIV-20260612-XY0001",
        "citizen_id": str(uuid.uuid4()),
        "status": "in_progress",
    }

    await _dispatch(channel=CHANNEL_GRIEVANCE_EVENTS, data=data, state=state)

    assert len(recent) == 1
    entry = recent[0]
    assert entry["channel"] == "sms"
    assert entry["template_key"].startswith("grievance_status_")


@pytest.mark.asyncio
async def test_subscriber_dispatches_sla_breach_to_sms_and_whatsapp() -> None:
    """_dispatch on sla.breaches must produce exactly 2 entries: sms + whatsapp."""
    recent: deque[dict[str, Any]] = deque(maxlen=100)
    state = SimpleNamespace(recent=recent)

    data = {
        "grievance_id": str(uuid.uuid4()),
        "tracking_no": "GRIV-20260612-SLA001",
        "citizen_id": str(uuid.uuid4()),
        "department_id": "HEALTH",
        "hours_overdue": 5.5,
    }

    await _dispatch(channel=CHANNEL_SLA_BREACHES, data=data, state=state)

    assert len(recent) == 2
    channels = {e["channel"] for e in recent}
    assert channels == {"sms", "whatsapp"}
    for entry in recent:
        assert entry["template_key"] == "sla_breach_alert"


@pytest.mark.asyncio
async def test_no_plaintext_pii_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    """Dispatching an event must not write plaintext PII values to logs.

    We check that neither the tracking_no value nor any phone-like string
    (10-digit sequence) appears in the captured log records. The citizen_id
    UUID is intentionally logged (it's the opaque correlation key — not PII
    itself), so we only gate on clearly sensitive values.
    """
    import logging

    recent: deque[dict[str, Any]] = deque(maxlen=100)
    state = SimpleNamespace(recent=recent)

    sensitive_tracking = "GRIV-20260612-PII999"
    # A fake phone number pattern to ensure it would not slip through
    sensitive_phone = "9876543210"

    data = {
        "event_type": "status_update",
        "grievance_id": str(uuid.uuid4()),
        "tracking_no": sensitive_tracking,
        "citizen_id": str(uuid.uuid4()),
        "status": "resolved",
        "message": f"Call {sensitive_phone} for details",
    }

    with caplog.at_level(logging.DEBUG):
        await _dispatch(channel=CHANNEL_GRIEVANCE_EVENTS, data=data, state=state)

    log_text = " ".join(r.getMessage() for r in caplog.records)
    # The raw tracking_no value must not appear in logs
    assert sensitive_tracking not in log_text, (
        f"Plaintext tracking_no found in logs: {sensitive_tracking!r}"
    )
    # 10-digit phone-like number must not appear
    assert sensitive_phone not in log_text, (
        f"Phone-like value found in logs: {sensitive_phone!r}"
    )
    # 'message' key should NOT have its value logged — only vars_keys
    phone_pattern = re.compile(r"\b\d{10}\b")
    assert not phone_pattern.search(log_text), (
        "10-digit numeric sequence found in log output — possible PII leak"
    )
