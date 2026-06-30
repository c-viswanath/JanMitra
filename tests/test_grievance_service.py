"""Tests for grievance-service.

Happy path + failure modes for:
  - POST /grievances       (file)
  - GET  /grievances/{id}  (get)
  - GET  /sla/breaches     (view)
  - POST /grievances/{id}/events  (add event)
"""

from __future__ import annotations

import datetime
import uuid

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.grievance.deps import get_session
from services.grievance.main import create_app


@pytest_asyncio.fixture
async def grievance_client(engine, session_factory) -> httpx.AsyncClient:
    app = create_app()

    async def _override_session():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    app.state.engine = engine

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def _insert_test_citizen(session: AsyncSession) -> uuid.UUID:
    """Insert a minimal citizen row for FK constraints."""
    from shared.security.pii import encrypt_pii

    cid = uuid.uuid4()
    enc = await encrypt_pii(session, "Test Griever", "test-pii-key-32chars-padding-here")
    await session.execute(
        text(
            "INSERT INTO social_registry "
            "(citizen_id, full_name_enc, date_of_birth, preferred_language, district) "
            "VALUES (:cid, :enc, :dob, 'or', 'Koraput')"
        ),
        {"cid": str(cid), "enc": enc, "dob": datetime.date(1970, 1, 1)},
    )
    await session.commit()
    return cid


@pytest_asyncio.fixture
async def citizen_id(session_factory) -> uuid.UUID:
    async with session_factory() as s:
        cid = await _insert_test_citizen(s)
    return cid


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_file_grievance_returns_tracking_no(
    grievance_client: httpx.AsyncClient, citizen_id: uuid.UUID
) -> None:
    """POST /grievances should return a JM-YYYY-NNNNNN tracking number."""
    payload = {
        "citizen_id": str(citizen_id),
        "department_id": "WCD",
        "category_id": "PAYMENT_FAILURE",
        "title": "Payment not received for two months",
        "description": "ମୋ ସୁଭଦ୍ରା ଟଙ୍କା ଆସିନାହିଁ",
        "channel": "web",
        "priority": "normal",
    }
    resp = await grievance_client.post("/grievances", json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert "tracking_no" in body
    assert body["tracking_no"].startswith("GRIV-")
    assert "grievance_id" in body
    # SLA fields should be set
    assert body.get("sla_first_response_by") is not None
    assert body.get("sla_resolution_by") is not None


@pytest.mark.asyncio
async def test_get_grievance_by_id(
    grievance_client: httpx.AsyncClient, citizen_id: uuid.UUID
) -> None:
    """Filed grievance can be retrieved by ID."""
    payload = {
        "citizen_id": str(citizen_id),
        "department_id": "WCD",
        "category_id": "EKYC_PENDING",
        "title": "E-KYC pending",
        "description": "E-KYC pending for 30 days",
        "channel": "web",
    }
    post = await grievance_client.post("/grievances", json=payload)
    assert post.status_code == 201
    gid = post.json()["grievance_id"]

    resp = await grievance_client.get(f"/grievances/{gid}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["grievance_id"] == gid
    assert body["status"] == "open"
    assert body["department_id"] == "WCD"


@pytest.mark.asyncio
async def test_sla_breaches_endpoint_returns_list(grievance_client: httpx.AsyncClient) -> None:
    """GET /sla/breaches always returns a list (may be empty)."""
    resp = await grievance_client.get("/sla/breaches")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_file_grievance_creates_filed_event(
    grievance_client: httpx.AsyncClient, citizen_id: uuid.UUID, session_factory: async_sessionmaker
) -> None:
    """Filing a grievance must automatically create a 'filed' event."""
    payload = {
        "citizen_id": str(citizen_id),
        "department_id": "AGRI",
        "title": "KALIA payment delay",
        "description": "Payment delayed",
        "channel": "web",
    }
    post = await grievance_client.post("/grievances", json=payload)
    assert post.status_code == 201
    gid = post.json()["grievance_id"]

    async with session_factory() as s:
        row = await s.execute(
            text(
                "SELECT event_type, actor_type FROM grievance_events "
                "WHERE grievance_id = :gid ORDER BY created_at ASC LIMIT 1"
            ),
            {"gid": gid},
        )
        event = row.mappings().one()
    assert event["event_type"] == "filed"
    assert event["actor_type"] == "citizen"


# ---------------------------------------------------------------------------
# Failure modes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_nonexistent_grievance_returns_404(grievance_client: httpx.AsyncClient) -> None:
    resp = await grievance_client.get(f"/grievances/{uuid.uuid4()}")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_file_grievance_unknown_department_returns_422_or_500(
    grievance_client: httpx.AsyncClient, citizen_id: uuid.UUID
) -> None:
    """A non-existent department_id should fail with a 4xx/5xx, not 201."""
    payload = {
        "citizen_id": str(citizen_id),
        "department_id": "DOESNOTEXIST",
        "title": "Test",
        "description": "Test",
        "channel": "web",
    }
    resp = await grievance_client.post("/grievances", json=payload)
    assert resp.status_code >= 400


@pytest.mark.asyncio
async def test_file_grievance_missing_required_field_returns_422(
    grievance_client: httpx.AsyncClient,
) -> None:
    """Missing required fields (citizen_id) must return 422 Unprocessable Entity."""
    payload = {
        "department_id": "WCD",
        "title": "No citizen ID",
        "description": "Test",
        "channel": "web",
    }
    resp = await grievance_client.post("/grievances", json=payload)
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# New Phase 5 endpoints
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def grievance_client_with_redis(engine, session_factory) -> httpx.AsyncClient:
    """grievance test client with a fakeredis override for the respond endpoint."""
    import fakeredis.aioredis

    from services.grievance.deps import get_redis, get_session
    from services.grievance.main import create_app

    app = create_app()
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async def _override_session():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_redis] = lambda: fake_redis
    app.state.engine = engine
    app.state.redis = fake_redis

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


@pytest_asyncio.fixture
async def filed_grievance_id(session_factory, citizen_id) -> str:
    """File a grievance and return its UUID string."""
    from services.grievance.deps import get_session
    from services.grievance.main import create_app

    app = create_app()

    async def _override_session():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    app.state.engine = None  # not used for this fixture

    # Use the service directly instead of going through the app
    from services.grievance.service import file_grievance

    async with session_factory() as s:
        result = await file_grievance(
            s,
            citizen_id=citizen_id,
            department_id="WCD",
            title="Test grievance for officer actions",
            description="Test description",
            channel="web",
            category_id="PAYMENT_FAILURE",
        )
        await s.commit()
    return str(result["grievance_id"])


@pytest.mark.asyncio
async def test_list_grievances_returns_paginated(
    grievance_client: httpx.AsyncClient, citizen_id: uuid.UUID
) -> None:
    """GET /grievances returns paginated list with required fields."""
    # File a grievance first
    payload = {
        "citizen_id": str(citizen_id),
        "department_id": "WCD",
        "title": "List test grievance",
        "description": "Test",
        "channel": "web",
    }
    post = await grievance_client.post("/grievances", json=payload)
    assert post.status_code == 201

    resp = await grievance_client.get("/grievances", params={"limit": 10})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "items" in body
    assert "total" in body
    assert body["total"] >= 1
    for item in body["items"]:
        assert "grievance_id" in item
        assert "tracking_no" in item
        assert "status" in item
        assert "citizen_id" in item  # UUID only


@pytest.mark.asyncio
async def test_list_grievances_filter_by_status(
    grievance_client: httpx.AsyncClient, citizen_id: uuid.UUID
) -> None:
    """GET /grievances?status=open returns only open grievances."""
    payload = {
        "citizen_id": str(citizen_id),
        "department_id": "AGRI",
        "title": "Filter status test",
        "description": "Test",
        "channel": "web",
    }
    post = await grievance_client.post("/grievances", json=payload)
    assert post.status_code == 201

    resp = await grievance_client.get("/grievances", params={"status": "open"})
    assert resp.status_code == 200
    body = resp.json()
    for item in body["items"]:
        assert item["status"] == "open"


@pytest.mark.asyncio
async def test_officer_respond_updates_status(
    grievance_client_with_redis: httpx.AsyncClient,
    filed_grievance_id: str,
) -> None:
    """POST /grievances/{id}/respond should set status to in_progress."""
    resp = await grievance_client_with_redis.post(
        f"/grievances/{filed_grievance_id}/respond",
        json={
            "officer_id": "officer-123",
            "response_text": "We are looking into your complaint.",
            "send_sms": False,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "in_progress"
    assert body["first_response_at"] is not None


@pytest.mark.asyncio
async def test_officer_respond_404_on_unknown(
    grievance_client_with_redis: httpx.AsyncClient,
) -> None:
    """POST /grievances/{unknown-id}/respond → 404."""
    resp = await grievance_client_with_redis.post(
        f"/grievances/{uuid.uuid4()}/respond",
        json={"officer_id": "officer-123", "response_text": "Response"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_officer_escalate_updates_status(
    grievance_client: httpx.AsyncClient,
    filed_grievance_id: str,
) -> None:
    """POST /grievances/{id}/escalate sets status to in_progress and adds event."""
    import fakeredis.aioredis

    from services.grievance.deps import get_redis

    # Need Redis dep for escalate — wire a fake one
    app = grievance_client._transport.app  # type: ignore[attr-defined]
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis

    resp = await grievance_client.post(
        f"/grievances/{filed_grievance_id}/escalate",
        json={
            "officer_id": "officer-123",
            "escalation_level": 1,
            "reason": "Complex financial dispute needs senior review.",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "in_progress"


@pytest.mark.asyncio
async def test_officer_resolve_sets_resolved(
    grievance_client: httpx.AsyncClient,
    filed_grievance_id: str,
) -> None:
    """POST /grievances/{id}/resolve sets status='resolved' and resolution_notes."""
    import fakeredis.aioredis

    from services.grievance.deps import get_redis

    app = grievance_client._transport.app  # type: ignore[attr-defined]
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis

    resp = await grievance_client.post(
        f"/grievances/{filed_grievance_id}/resolve",
        json={
            "officer_id": "officer-456",
            "resolution_notes": "Payment was credited on 15 March. Resolved.",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "resolved"
    assert body["resolution_notes"] == "Payment was credited on 15 March. Resolved."
    assert body["resolved_at"] is not None


@pytest.mark.asyncio
async def test_officer_resolve_404_on_unknown(
    grievance_client: httpx.AsyncClient,
) -> None:
    """POST /grievances/{unknown-id}/resolve → 404."""
    import fakeredis.aioredis

    from services.grievance.deps import get_redis

    app = grievance_client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[get_redis] = lambda: fakeredis.aioredis.FakeRedis()

    resp = await grievance_client.post(
        f"/grievances/{uuid.uuid4()}/resolve",
        json={"officer_id": "officer-456", "resolution_notes": "Done"},
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# State-machine guard tests (Phase 5 Opus review HIGH #1)
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def closed_grievance_id(session_factory, citizen_id) -> str:
    """File and then immediately close a grievance; return its UUID string."""
    from services.grievance.service import file_grievance

    async with session_factory() as s:
        result = await file_grievance(
            s,
            citizen_id=citizen_id,
            department_id="WCD",
            title="Already closed grievance",
            description="This grievance is closed.",
            channel="web",
        )
        gid = str(result["grievance_id"])
        # Force status directly to 'closed' to set up the guard test.
        from sqlalchemy import text

        await s.execute(
            text("UPDATE grievances SET status = 'closed' WHERE grievance_id = CAST(:gid AS UUID)"),
            {"gid": gid},
        )
        await s.commit()
    return gid


@pytest_asyncio.fixture
async def resolved_grievance_id(session_factory, citizen_id) -> str:
    """File and then mark a grievance as resolved; return its UUID string."""
    from services.grievance.service import file_grievance

    async with session_factory() as s:
        result = await file_grievance(
            s,
            citizen_id=citizen_id,
            department_id="WCD",
            title="Already resolved grievance",
            description="This grievance is resolved.",
            channel="web",
        )
        gid = str(result["grievance_id"])
        from sqlalchemy import text

        await s.execute(
            text(
                "UPDATE grievances SET status = 'resolved', resolved_at = now() "
                "WHERE grievance_id = CAST(:gid AS UUID)"
            ),
            {"gid": gid},
        )
        await s.commit()
    return gid


@pytest.mark.asyncio
async def test_resolve_already_closed_returns_422(
    grievance_client: httpx.AsyncClient,
    closed_grievance_id: str,
) -> None:
    """POST /grievances/{id}/resolve on a 'closed' grievance must return 422."""
    import fakeredis.aioredis

    from services.grievance.deps import get_redis

    app = grievance_client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[get_redis] = lambda: fakeredis.aioredis.FakeRedis()

    resp = await grievance_client.post(
        f"/grievances/{closed_grievance_id}/resolve",
        json={"officer_id": "officer-789", "resolution_notes": "Should fail."},
    )
    assert resp.status_code == 422, resp.text
    assert "invalid state transition" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_escalate_resolved_returns_422(
    grievance_client: httpx.AsyncClient,
    resolved_grievance_id: str,
) -> None:
    """POST /grievances/{id}/escalate on a 'resolved' grievance must return 422."""
    import fakeredis.aioredis

    from services.grievance.deps import get_redis

    app = grievance_client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[get_redis] = lambda: fakeredis.aioredis.FakeRedis()

    resp = await grievance_client.post(
        f"/grievances/{resolved_grievance_id}/escalate",
        json={"officer_id": "officer-789", "escalation_level": 1, "reason": "Should fail."},
    )
    assert resp.status_code == 422, resp.text
    assert "invalid state transition" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_stats_officer_summary_returns_three_stats(
    grievance_client: httpx.AsyncClient,
    citizen_id: uuid.UUID,
) -> None:
    """GET /stats/officer-summary returns awaiting_reply, sla_breaches, filed_today."""
    # File a grievance so awaiting_reply is at least 1.
    payload = {
        "citizen_id": str(citizen_id),
        "department_id": "WCD",
        "title": "Stats test grievance",
        "description": "Testing officer summary stats",
        "channel": "web",
    }
    post = await grievance_client.post("/grievances", json=payload)
    assert post.status_code == 201

    resp = await grievance_client.get("/stats/officer-summary")
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert "awaiting_reply" in body
    assert "sla_breaches" in body
    assert "filed_today" in body

    for key in ("awaiting_reply", "sla_breaches", "filed_today"):
        assert "current" in body[key], f"missing 'current' in {key}"
        assert "delta_24h" in body[key], f"missing 'delta_24h' in {key}"
        assert isinstance(body[key]["current"], int)
        assert isinstance(body[key]["delta_24h"], int)

    # The grievance we just filed should appear in filed_today.
    assert body["filed_today"]["current"] >= 1
    # And in awaiting_reply (no officer comment yet).
    assert body["awaiting_reply"]["current"] >= 1
