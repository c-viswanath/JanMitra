"""Tests for audit-service.

Happy path + failure modes for:
  - GET /audit/by-resource         (lookup by resource type+id)
  - GET /audit/by-citizen/{id}     (filter by citizen)
  - GET /audit/recent?limit=N      (global recent, DESC)
  - GET /sla/breach-stats          (aggregate breach counts)
  - POST /alerts/check-sla         (publish to Redis 'sla.breaches')
  - GET /audit/by-resource?include_payload=false  (payload omitted by default)
"""

from __future__ import annotations

import datetime
import json
import uuid
from typing import Any

import fakeredis.aioredis
import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.audit.deps import get_redis, get_session
from services.audit.main import create_app

# ---------------------------------------------------------------------------
# Test client fixture
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def fake_redis() -> fakeredis.aioredis.FakeRedis:  # type: ignore[type-arg]
    """In-memory Redis substitute for the test session."""
    r: fakeredis.aioredis.FakeRedis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield r
    await r.aclose()


@pytest_asyncio.fixture
async def audit_client(
    engine: Any, session_factory: async_sessionmaker[AsyncSession], fake_redis: Any
) -> httpx.AsyncClient:
    """ASGI test client with DB session and Redis overrides."""
    app = create_app()

    async def _override_session() -> Any:
        async with session_factory() as s:
            yield s

    def _override_redis() -> Any:
        return fake_redis

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_redis] = _override_redis
    app.state.engine = engine
    app.state.redis = fake_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _insert_audit_row(
    session: AsyncSession,
    *,
    actor_type: str = "citizen",
    actor_id: str | None = None,
    action: str = "read",
    resource_type: str = "social_registry",
    resource_id: str | None = None,
    purpose: str | None = "self_service",
    payload: dict[str, Any] | None = None,
    created_at: datetime.datetime | None = None,
) -> int:
    """Insert one audit_log row and return its audit_id."""
    rid = resource_id or str(uuid.uuid4())
    ts = created_at or datetime.datetime.now(datetime.UTC)
    payload_expr = "CAST(:payload AS jsonb)" if payload is not None else "NULL"
    result = await session.execute(
        text(
            f"""
            INSERT INTO audit_log
                (actor_type, actor_id, action, resource_type, resource_id,
                 purpose, payload, created_at)
            VALUES
                (:actor_type, :actor_id, :action, :resource_type, :resource_id,
                 :purpose, {payload_expr}, :created_at)
            RETURNING audit_id
            """
        ),
        {
            "actor_type": actor_type,
            "actor_id": actor_id,
            "action": action,
            "resource_type": resource_type,
            "resource_id": rid,
            "purpose": purpose,
            "payload": json.dumps(payload) if payload is not None else None,
            "created_at": ts,
        },
    )
    return result.scalar_one()


async def _insert_test_citizen(session: AsyncSession) -> uuid.UUID:
    """Minimal citizen row satisfying FK constraints for grievances."""
    from shared.security.pii import encrypt_pii

    cid = uuid.uuid4()
    enc = await encrypt_pii(session, "Audit Test Citizen", "test-pii-key-32chars-padding-here")
    await session.execute(
        text(
            "INSERT INTO social_registry "
            "(citizen_id, full_name_enc, date_of_birth, preferred_language, district) "
            "VALUES (:cid, :enc, :dob, 'or', 'Mayurbhanj')"
        ),
        {"cid": str(cid), "enc": enc, "dob": datetime.date(1985, 6, 15)},
    )
    await session.commit()
    return cid


async def _insert_overdue_grievance(
    session: AsyncSession,
    citizen_id: uuid.UUID,
    department_id: str,
    *,
    hours_overdue: int = 48,
) -> uuid.UUID:
    """Insert a grievance whose sla_resolution_by is in the past."""
    gid = uuid.uuid4()
    past = datetime.datetime.now(datetime.UTC) - datetime.timedelta(
        hours=hours_overdue
    )
    tracking = f"GRIV-TEST-{gid.hex[:6].upper()}"
    await session.execute(
        text(
            """
            INSERT INTO grievances
                (grievance_id, tracking_no, citizen_id, department_id,
                 title, description, channel, status, sla_resolution_by)
            VALUES
                (:gid, :tracking_no, :cid, :dept,
                 'SLA breach test', 'Test description', 'web', 'open', :sla_res)
            """
        ),
        {
            "gid": str(gid),
            "tracking_no": tracking,
            "cid": str(citizen_id),
            "dept": department_id,
            "sla_res": past,
        },
    )
    await session.commit()
    return gid


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_by_resource(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """INSERT one audit row; GET /audit/by-resource returns it."""
    rid = str(uuid.uuid4())
    # Must commit so the app's separate session can see the row.
    async with session_factory() as s:
        await _insert_audit_row(
            s,
            action="read",
            resource_type="social_registry",
            resource_id=rid,
            actor_type="orchestrator",
        )
        await s.commit()

    resp = await audit_client.get(
        "/audit/by-resource",
        params={"resource_type": "social_registry", "resource_id": rid},
    )
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["resource_id"] == rid
    assert rows[0]["resource_type"] == "social_registry"
    assert rows[0]["actor_type"] == "orchestrator"


@pytest.mark.asyncio
async def test_audit_by_citizen(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """3 rows for citizen A + 1 for citizen B → endpoint returns exactly 3."""
    cid_a = str(uuid.uuid4())
    cid_b = str(uuid.uuid4())

    # Must commit so the app's separate session can see the rows.
    async with session_factory() as s:
        for _ in range(3):
            await _insert_audit_row(
                s,
                resource_type="social_registry",
                resource_id=cid_a,
            )
        await _insert_audit_row(
            s,
            resource_type="social_registry",
            resource_id=cid_b,
        )
        await s.commit()

    resp = await audit_client.get(f"/audit/by-citizen/{cid_a}")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 3
    for row in rows:
        assert row["resource_id"] == cid_a


@pytest.mark.asyncio
async def test_audit_recent_limit(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Insert 5 rows; GET /audit/recent?limit=3 returns exactly 3 newest first."""
    base_ts = datetime.datetime.now(datetime.UTC)
    # Must commit so the app's separate session can see the rows.
    async with session_factory() as s:
        for i in range(5):
            await _insert_audit_row(
                s,
                action=f"read_{i}",
                created_at=base_ts + datetime.timedelta(seconds=i),
            )
        await s.commit()

    resp = await audit_client.get("/audit/recent", params={"limit": 3})
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 3
    # Verify descending order: each row's created_at ≥ the next.
    timestamps = [row["created_at"] for row in rows]
    assert timestamps == sorted(timestamps, reverse=True)


@pytest.mark.asyncio
async def test_sla_breach_stats_empty(audit_client: httpx.AsyncClient) -> None:
    """No overdue grievances in a fresh test scope → breach-stats returns []."""
    resp = await audit_client.get("/sla/breach-stats")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_sla_breach_stats_groups_by_department(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """2 overdue grievances in different departments → 2 groups, each breach_count=1."""
    async with session_factory() as s:
        cid = await _insert_test_citizen(s)
        await _insert_overdue_grievance(s, cid, "WCD", hours_overdue=72)
        await _insert_overdue_grievance(s, cid, "AGRI", hours_overdue=24)

    resp = await audit_client.get("/sla/breach-stats")
    assert resp.status_code == 200
    stats = resp.json()
    dept_ids = {row["department_id"] for row in stats}
    assert "WCD" in dept_ids
    assert "AGRI" in dept_ids
    for row in stats:
        assert row["breach_count"] >= 1
        assert row["avg_hours_overdue"] is not None


@pytest.mark.asyncio
async def test_post_check_sla_publishes_to_redis(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_redis: Any,
) -> None:
    """POST /alerts/check-sla with an overdue grievance → message published to 'sla.breaches'."""
    async with session_factory() as s:
        cid = await _insert_test_citizen(s)
        await _insert_overdue_grievance(s, cid, "HEALTH", hours_overdue=50)

    # Subscribe before POST so we capture the published message.
    pubsub = fake_redis.pubsub()
    await pubsub.subscribe("sla.breaches")

    resp = await audit_client.post("/alerts/check-sla")
    assert resp.status_code == 200
    body = resp.json()
    assert body["channel"] == "sla.breaches"
    assert body["published"] >= 1

    # Drain the subscribe confirmation + the actual message(s).
    messages: list[dict[str, Any]] = []
    async for msg in pubsub.listen():
        if msg["type"] == "message":
            messages.append(json.loads(msg["data"]))
        # Stop after we have at least one real message.
        if len(messages) >= 1:
            break

    assert len(messages) >= 1
    first = messages[0]
    assert "grievance_id" in first
    assert "department_id" in first

    await pubsub.unsubscribe("sla.breaches")


@pytest.mark.asyncio
async def test_audit_payload_excluded_by_default(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """audit_log rows with payload; GET without include_payload=true omits the payload field."""
    rid = str(uuid.uuid4())
    # Must commit so the app's separate session can see the row.
    async with session_factory() as s:
        await _insert_audit_row(
            s,
            resource_type="social_registry",
            resource_id=rid,
            payload={"sensitive": "data", "should_not_appear": True},
        )
        await s.commit()

    resp = await audit_client.get(
        "/audit/by-resource",
        params={"resource_type": "social_registry", "resource_id": rid},
    )
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    row = rows[0]
    # Without include_payload=true the service does NOT select the payload column;
    # the response model defaults it to None.
    assert row.get("payload") is None


# ---------------------------------------------------------------------------
# New Phase 5 — GET /audit/feed tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_feed_returns_paginated(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """GET /audit/feed returns paginated shape with items + total."""
    async with session_factory() as s:
        for i in range(3):
            await _insert_audit_row(s, action=f"feed_test_{i}", resource_type="grievances")
        await s.commit()

    resp = await audit_client.get("/audit/feed", params={"limit": 10, "offset": 0})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "items" in body
    assert "total" in body
    assert body["total"] >= 3
    assert body["limit"] == 10
    assert body["offset"] == 0
    for item in body["items"]:
        assert "audit_id" in item
        assert "action" in item
        assert "created_at" in item


@pytest.mark.asyncio
async def test_audit_feed_filter_by_action(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """GET /audit/feed?action=guard.blocked returns only matching rows."""
    async with session_factory() as s:
        await _insert_audit_row(s, action="guard.blocked", resource_type="conversation")
        await _insert_audit_row(s, action="read", resource_type="social_registry")
        await s.commit()

    resp = await audit_client.get("/audit/feed", params={"action": "guard.blocked"})
    assert resp.status_code == 200
    body = resp.json()
    for item in body["items"]:
        assert item["action"] == "guard.blocked"


@pytest.mark.asyncio
async def test_audit_feed_filter_by_from_ts(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """GET /audit/feed?from_ts filters to rows created at or after from_ts."""
    base = datetime.datetime.now(datetime.UTC)
    old_ts = base - datetime.timedelta(hours=2)
    new_ts = base - datetime.timedelta(seconds=5)

    async with session_factory() as s:
        await _insert_audit_row(s, action="old_action", created_at=old_ts)
        await _insert_audit_row(s, action="new_action", created_at=new_ts)
        await s.commit()

    # Filter so only new_action is included
    from_filter = (base - datetime.timedelta(hours=1)).isoformat()
    resp = await audit_client.get("/audit/feed", params={"from_ts": from_filter})
    assert resp.status_code == 200
    body = resp.json()
    actions = [item["action"] for item in body["items"]]
    assert "new_action" in actions
    assert "old_action" not in actions


@pytest.mark.asyncio
async def test_audit_feed_include_payload(
    audit_client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """GET /audit/feed?include_payload=true includes the payload field."""
    rid = str(uuid.uuid4())
    async with session_factory() as s:
        await _insert_audit_row(
            s,
            action="test_payload_feed",
            resource_type="social_registry",
            resource_id=rid,
            payload={"key": "value"},
        )
        await s.commit()

    resp = await audit_client.get(
        "/audit/feed",
        params={
            "resource_type": "social_registry",
            "include_payload": "true",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    # At least one row should have payload
    items_with_payload = [i for i in body["items"] if i.get("payload") is not None]
    assert len(items_with_payload) >= 1
