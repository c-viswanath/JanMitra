"""Tests for services/orchestrator HTTP API (router.py + main.py).

Verifies POST /conversations, POST /conversations/{id}/turn,
POST /conversations/{id}/end, and GET /conversations/{id}
using FakeLLMClient and fakeredis in-memory state so no real
LLM, Redis, or external service is ever contacted.

Pattern mirrors test_scheme_service.py / test_grievance_service.py.
"""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import fakeredis.aioredis
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from services.orchestrator.graph import JanMitraGraph
from services.orchestrator.main import create_app
from services.orchestrator.state_store import RedisStateStore
from shared.clients.llm import FakeLLMClient, LLMResponse

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _plain_response(text_body: str = "ଆପଣଙ୍କ ପ୍ରଶ୍ନ ପ୍ରାପ୍ତ ହୋଇଛି।") -> LLMResponse:
    """Canned LLMResponse with no tool calls."""
    return FakeLLMClient.canned(text=text_body, tokens_in=10, tokens_out=5)


def _tool_response(tool_name: str = "search_schemes", args: dict[str, Any] | None = None) -> LLMResponse:
    """Canned LLMResponse with one tool call."""
    return FakeLLMClient.canned(
        text="",
        tool_calls=[
            {
                "id": "call_test_001",
                "name": tool_name,
                "args": args or {"query": "health"},
            }
        ],
        tokens_in=20,
        tokens_out=8,
    )


def _mock_fetch_with_retry_scheme() -> AsyncMock:
    """AsyncMock for fetch_with_retry that mimics scheme service /schemes/search."""
    mock_resp = Mock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = [
        {"code": "BSKY", "name_en": "Biju Swasthya Kalyana Yojana", "status": "active"}
    ]
    amock = AsyncMock(return_value=mock_resp)
    return amock


@pytest_asyncio.fixture
async def orchestrator_client(engine, session_factory) -> AsyncClient:  # type: ignore[no-untyped-def]
    """AsyncClient wrapping the orchestrator FastAPI app.

    - engine comes from the session-scoped conftest fixture (real Postgres).
    - fakeredis replaces real Redis for state persistence.
    - FakeLLMClient with a default plain response is wired into app.state.graph.
      Individual tests may replace app.state.graph with a custom-scripted version.
    """
    app = create_app()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    state_store = RedisStateStore(fake_redis)

    # Default FakeLLMClient — returns a canned plain response unless overridden.
    default_llm = FakeLLMClient(default=_plain_response())
    graph = JanMitraGraph(llm=default_llm, engine=engine, state_store=state_store)

    # Override lifespan-injected state so no real connections are made.
    app.state.engine = engine
    app.state.redis = fake_redis
    app.state.state_store = state_store
    app.state.graph = graph

    # Skip the lifespan (it would try to connect to real Postgres/Redis).
    app.router.lifespan_context = None  # type: ignore[assignment]

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client


# ---------------------------------------------------------------------------
# Test 1 — POST /conversations returns 201 + UUID
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_conversation_returns_id(orchestrator_client: AsyncClient, engine) -> None:  # type: ignore[no-untyped-def]
    """POST /conversations {channel:'voice'} → 201, conversation_id is valid UUID,
    and a corresponding row exists in the conversations table.
    """
    resp = await orchestrator_client.post(
        "/conversations",
        json={"channel": "voice", "language": "or"},
    )
    assert resp.status_code == 201, resp.text

    data = resp.json()
    assert "conversation_id" in data
    conv_id = uuid.UUID(data["conversation_id"])  # raises ValueError if not a UUID
    assert data["channel"] == "voice"
    assert data["language"] == "or"

    # Verify DB row was created
    async with AsyncSession(engine) as s:
        row = await s.execute(
            text("SELECT channel FROM conversations WHERE conversation_id = :cid"),
            {"cid": str(conv_id)},
        )
        db_row = row.mappings().first()
    assert db_row is not None, "conversations row must exist in DB"
    assert db_row["channel"] == "voice"


# ---------------------------------------------------------------------------
# Test 2 — Invalid channel → 422
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_conversation_invalid_channel_422(orchestrator_client: AsyncClient) -> None:
    """POST /conversations with channel='ivr' (not in enum) → 422 Unprocessable Entity."""
    resp = await orchestrator_client.post(
        "/conversations",
        json={"channel": "ivr"},
    )
    assert resp.status_code == 422, resp.text
    body = resp.json()
    # FastAPI validation error wraps Pydantic's ValueError
    assert "detail" in body


# ---------------------------------------------------------------------------
# Test 3 — turn with no tool calls → assistant_text matches canned reply
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_turn_creates_assistant_response(orchestrator_client: AsyncClient, engine) -> None:
    """POST /turn with a FakeLLMClient that returns a plain text reply.

    Checks:
    - response status 200
    - assistant_text matches the canned text
    - no agent_actions rows created (no tool calls)
    """
    canned_text = "ଆପଣ ସ୍ୱାଗତ।"

    # Replace app graph with a fresh FakeLLMClient scripted for one plain reply.
    app = orchestrator_client._transport.app  # type: ignore[attr-defined]
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    state_store = RedisStateStore(fake_redis)
    plain_llm = FakeLLMClient(script=[_plain_response(canned_text)])
    app.state.graph = JanMitraGraph(llm=plain_llm, engine=engine, state_store=state_store)
    app.state.state_store = state_store

    # Create conversation
    create_resp = await orchestrator_client.post(
        "/conversations", json={"channel": "voice", "language": "or"}
    )
    assert create_resp.status_code == 201
    conv_id = create_resp.json()["conversation_id"]

    # Run one turn
    turn_resp = await orchestrator_client.post(
        f"/conversations/{conv_id}/turn",
        json={"user_text": "ନମସ୍କାର", "language": "or"},
    )
    assert turn_resp.status_code == 200, turn_resp.text
    turn_data = turn_resp.json()
    assert turn_data["assistant_text"] == canned_text
    assert turn_data["conversation_id"] == conv_id
    # No tool calls
    assert turn_data.get("tool_calls") is None

    # Verify zero agent_actions rows for this conversation
    async with AsyncSession(engine) as s:
        cnt = await s.execute(
            text("SELECT COUNT(*) FROM agent_actions WHERE conversation_id = :cid"),
            {"cid": conv_id},
        )
        assert cnt.scalar() == 0, "no agent_actions rows expected when no tools were called"


# ---------------------------------------------------------------------------
# Test 4 — turn with tool call persists agent_action row
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_turn_with_tool_call_persists_agent_action(orchestrator_client: AsyncClient, engine) -> None:
    """FakeLLMClient scripted with turn1=tool call, turn2=plain reply.

    After POST /turn, exactly one agent_actions row must exist with
    tool_name='search_schemes'.
    """
    turn1 = _tool_response("search_schemes", {"query": "health"})
    turn2 = _plain_response("BSKY ଯୋଜନା ଆପଣଙ୍କ ପାଇଁ ଉପଲବ୍ଧ।")

    app = orchestrator_client._transport.app  # type: ignore[attr-defined]
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    state_store = RedisStateStore(fake_redis)
    tool_llm = FakeLLMClient(script=[turn1, turn2])
    app.state.graph = JanMitraGraph(llm=tool_llm, engine=engine, state_store=state_store)
    app.state.state_store = state_store

    # Create conversation
    create_resp = await orchestrator_client.post(
        "/conversations", json={"channel": "voice", "language": "or"}
    )
    assert create_resp.status_code == 201
    conv_id = create_resp.json()["conversation_id"]

    mock_fetch = _mock_fetch_with_retry_scheme()

    with patch("services.orchestrator.tools.fetch_with_retry", mock_fetch):
        turn_resp = await orchestrator_client.post(
            f"/conversations/{conv_id}/turn",
            json={"user_text": "Show me health schemes", "language": "en"},
        )

    assert turn_resp.status_code == 200, turn_resp.text
    turn_data = turn_resp.json()
    assert "ଯୋଜନା" in turn_data["assistant_text"] or "BSKY" in turn_data["assistant_text"]

    # Verify agent_actions row persisted
    async with AsyncSession(engine) as s:
        row = await s.execute(
            text(
                "SELECT tool_name, status FROM agent_actions "
                "WHERE conversation_id = :cid ORDER BY created_at ASC LIMIT 1"
            ),
            {"cid": conv_id},
        )
        action = row.mappings().first()
    assert action is not None, "agent_actions row must exist after a tool call"
    assert action["tool_name"] == "search_schemes"
    assert action["status"] == "success"


# ---------------------------------------------------------------------------
# Test 5 — unknown conversation_id → 404
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_turn_unknown_conversation_returns_404(orchestrator_client: AsyncClient) -> None:
    """POST /conversations/{random-uuid}/turn → 404."""
    random_id = str(uuid.uuid4())
    resp = await orchestrator_client.post(
        f"/conversations/{random_id}/turn",
        json={"user_text": "hello", "language": "en"},
    )
    assert resp.status_code == 404, resp.text
    assert "not found" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Test 6 — end conversation closes the DB row
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_end_conversation_closes_row(orchestrator_client: AsyncClient, engine) -> None:
    """POST /conversations/{id}/end → 200, conversations.ended_at IS NOT NULL."""
    app = orchestrator_client._transport.app  # type: ignore[attr-defined]
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    state_store = RedisStateStore(fake_redis)
    plain_llm = FakeLLMClient(default=_plain_response())
    app.state.graph = JanMitraGraph(llm=plain_llm, engine=engine, state_store=state_store)
    app.state.state_store = state_store

    # Create conversation
    create_resp = await orchestrator_client.post(
        "/conversations", json={"channel": "voice"}
    )
    assert create_resp.status_code == 201
    conv_id = create_resp.json()["conversation_id"]

    # End it
    end_resp = await orchestrator_client.post(f"/conversations/{conv_id}/end")
    assert end_resp.status_code == 200, end_resp.text
    end_data = end_resp.json()
    assert end_data["conversation_id"] == conv_id
    assert end_data["ended_at"] is not None

    # Verify DB row has ended_at set
    async with AsyncSession(engine) as s:
        row = await s.execute(
            text("SELECT ended_at FROM conversations WHERE conversation_id = :cid"),
            {"cid": conv_id},
        )
        db_row = row.mappings().first()
    assert db_row is not None
    assert db_row["ended_at"] is not None, "conversations.ended_at must be set after /end"


# ---------------------------------------------------------------------------
# Test 7 — GET /conversations returns state with recent_actions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_conversation_returns_state(orchestrator_client: AsyncClient, engine) -> None:
    """GET /conversations/{id} → 200 with conversation metadata and recent_actions list.

    Runs one tool-calling turn first so that recent_actions is non-empty.
    """
    turn1 = _tool_response("search_schemes", {"query": "housing"})
    turn2 = _plain_response("OSFSS ଯୋଜନା ଉପଲବ୍ଧ।")

    app = orchestrator_client._transport.app  # type: ignore[attr-defined]
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    state_store = RedisStateStore(fake_redis)
    tool_llm = FakeLLMClient(script=[turn1, turn2])
    app.state.graph = JanMitraGraph(llm=tool_llm, engine=engine, state_store=state_store)
    app.state.state_store = state_store

    # Create conversation
    create_resp = await orchestrator_client.post(
        "/conversations", json={"channel": "web", "language": "hi"}
    )
    assert create_resp.status_code == 201
    conv_id = create_resp.json()["conversation_id"]

    mock_fetch = _mock_fetch_with_retry_scheme()
    with patch("services.orchestrator.tools.fetch_with_retry", mock_fetch):
        await orchestrator_client.post(
            f"/conversations/{conv_id}/turn",
            json={"user_text": "Show housing schemes", "language": "hi"},
        )

    # GET conversation detail
    get_resp = await orchestrator_client.get(f"/conversations/{conv_id}")
    assert get_resp.status_code == 200, get_resp.text
    detail = get_resp.json()

    assert detail["conversation_id"] == conv_id
    assert detail["channel"] == "web"
    assert "started_at" in detail
    assert isinstance(detail["recent_actions"], list)
    assert len(detail["recent_actions"]) >= 1, "at least one agent_action must appear"

    # Check the action entry shape
    action = detail["recent_actions"][0]
    assert "action_id" in action
    assert action["tool_name"] == "search_schemes"
    assert action["status"] == "success"


# ---------------------------------------------------------------------------
# Test 8 — GET /conversations (list) returns paginated response
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_conversations_returns_paginated(orchestrator_client: AsyncClient) -> None:
    """GET /conversations creates 2 conversations then lists them."""
    for _ in range(2):
        r = await orchestrator_client.post(
            "/conversations", json={"channel": "voice", "language": "or"}
        )
        assert r.status_code == 201

    resp = await orchestrator_client.get("/conversations", params={"limit": 10})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "items" in body
    assert "total" in body
    assert body["limit"] == 10
    assert body["total"] >= 2
    # Each item has required fields
    for item in body["items"]:
        assert "conversation_id" in item
        assert "channel" in item
        assert "outcome" in item
        assert item["outcome"] in {"open", "ended", "filed", "blocked", "failed"}


# ---------------------------------------------------------------------------
# Test 9 — GET /conversations filter by channel
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_conversations_filter_channel(orchestrator_client: AsyncClient) -> None:
    """GET /conversations?channel=web returns only web conversations."""
    # Create one web and one whatsapp conversation
    await orchestrator_client.post(
        "/conversations", json={"channel": "web", "language": "en"}
    )
    await orchestrator_client.post(
        "/conversations", json={"channel": "whatsapp", "language": "hi"}
    )

    resp = await orchestrator_client.get("/conversations", params={"channel": "web"})
    assert resp.status_code == 200
    body = resp.json()
    for item in body["items"]:
        assert item["channel"] == "web"


# ---------------------------------------------------------------------------
# Test 10 — GET /eval-runs returns list (empty is fine)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_eval_runs_returns_list(orchestrator_client: AsyncClient) -> None:
    """GET /eval-runs returns a list (may be empty on fresh DB)."""
    resp = await orchestrator_client.get("/eval-runs", params={"limit": 5})
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)
    # If there are items, verify shape
    for item in body:
        assert "run_id" in item
        assert "pass_rate" in item


# ---------------------------------------------------------------------------
# Test 11 — GET /eval-runs/{run_id} 404 on unknown
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_eval_run_unknown_404(orchestrator_client: AsyncClient) -> None:
    """GET /eval-runs/{random-uuid} → 404."""
    resp = await orchestrator_client.get(f"/eval-runs/{uuid.uuid4()}")
    assert resp.status_code == 404
    assert "not found" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Test 12 — GET /eval-runs with seeded data returns pass_rate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_eval_run_seeded(orchestrator_client: AsyncClient, engine) -> None:
    """Insert an eval_run row; GET /eval-runs/{id} returns it with pass_rate."""
    import uuid as _uuid

    run_id = _uuid.uuid4()
    async with AsyncSession(engine) as s:
        await s.execute(
            text(
                "INSERT INTO eval_runs (run_id, git_sha, scenario_count, passed, failed) "
                "VALUES (:rid, 'abc123', 50, 46, 4)"
            ),
            {"rid": str(run_id)},
        )
        await s.commit()

    resp = await orchestrator_client.get(f"/eval-runs/{run_id}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["run_id"] == str(run_id)
    assert body["passed"] == 46
    assert body["scenario_count"] == 50
    assert abs(body["pass_rate"] - 0.92) < 0.001


# ---------------------------------------------------------------------------
# Test 13 — GET /conversations/{id}/stream closes immediately when ended_at set
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sse_stream_closes_on_ended_conversation(
    orchestrator_client: AsyncClient, engine  # type: ignore[no-untyped-def]
) -> None:
    """SSE endpoint returns 200 and emits a 'done' event when the conversation
    already has ended_at set — verifying the generator terminates rather than
    spinning forever and holding a DB connection.
    """
    # Create then immediately end a conversation so ended_at is non-null.
    create_resp = await orchestrator_client.post(
        "/conversations", json={"channel": "voice", "language": "or"}
    )
    assert create_resp.status_code == 201
    conv_id = create_resp.json()["conversation_id"]

    end_resp = await orchestrator_client.post(f"/conversations/{conv_id}/end")
    assert end_resp.status_code == 200

    # Consume SSE stream; it must emit the 'done' sentinel quickly and stop.
    chunks: list[str] = []
    async with orchestrator_client.stream("GET", f"/conversations/{conv_id}/stream") as resp:
        assert resp.status_code == 200
        async for line in resp.aiter_lines():
            chunks.append(line)
            # Stop reading once we see the done sentinel so the test doesn't block.
            if '"type":"done"' in line:
                break

    combined = "\n".join(chunks)
    assert '"type":"done"' in combined, (
        f"expected done event in SSE stream; got: {combined!r}"
    )


# ---------------------------------------------------------------------------
# Test 14 — GET /conversations?district= filters by social_registry.district
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_conversations_filter_district(orchestrator_client: AsyncClient, engine) -> None:  # type: ignore[no-untyped-def]
    """Seed two citizens in different districts, one conversation each.
    GET /conversations?district=Mayurbhanj must return only the Mayurbhanj conv.
    """
    import datetime

    from shared.security.pii import encrypt_pii

    pii_key = "test-pii-key-32chars-padding-here"

    async with AsyncSession(engine) as s:
        enc_mb = await encrypt_pii(s, "Citizen Mayurbhanj Dist", pii_key)
        cid_mb = uuid.uuid4()
        await s.execute(
            text(
                "INSERT INTO social_registry "
                "(citizen_id, full_name_enc, date_of_birth, preferred_language, district) "
                "VALUES (:cid, :enc, :dob, 'or', 'Mayurbhanj')"
            ),
            {"cid": str(cid_mb), "enc": enc_mb, "dob": datetime.date(1985, 6, 1)},
        )

        enc_kp = await encrypt_pii(s, "Citizen Koraput Dist", pii_key)
        cid_kp = uuid.uuid4()
        await s.execute(
            text(
                "INSERT INTO social_registry "
                "(citizen_id, full_name_enc, date_of_birth, preferred_language, district) "
                "VALUES (:cid, :enc, :dob, 'or', 'Koraput')"
            ),
            {"cid": str(cid_kp), "enc": enc_kp, "dob": datetime.date(1990, 3, 15)},
        )
        await s.commit()

    # Create two conversations (no citizen_id at creation — bind via DB update)
    mb_resp = await orchestrator_client.post("/conversations", json={"channel": "voice", "language": "or"})
    assert mb_resp.status_code == 201
    mb_conv_id = mb_resp.json()["conversation_id"]

    kp_resp = await orchestrator_client.post("/conversations", json={"channel": "voice", "language": "or"})
    assert kp_resp.status_code == 201
    kp_conv_id = kp_resp.json()["conversation_id"]

    # Bind citizen_ids
    async with AsyncSession(engine) as s:
        await s.execute(
            text("UPDATE conversations SET citizen_id = :cid WHERE conversation_id = :conv"),
            {"cid": str(cid_mb), "conv": mb_conv_id},
        )
        await s.execute(
            text("UPDATE conversations SET citizen_id = :cid WHERE conversation_id = :conv"),
            {"cid": str(cid_kp), "conv": kp_conv_id},
        )
        await s.commit()

    # Filter by Mayurbhanj
    resp = await orchestrator_client.get("/conversations", params={"district": "Mayurbhanj", "limit": 100})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    returned_ids = {item["conversation_id"] for item in body["items"]}
    assert mb_conv_id in returned_ids, "Mayurbhanj conversation must appear in district-filtered results"
    assert kp_conv_id not in returned_ids, "Koraput conversation must NOT appear when filtering by Mayurbhanj"


# ---------------------------------------------------------------------------
# Test 15 — fetch_with_retry retries on 500 then succeeds
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fetch_with_retry_retries_on_500_then_succeeds() -> None:
    """fetch_with_retry: first call returns 500, second call returns 200.

    Verifies:
    - Two calls are made to the underlying client.
    - The function returns the successful response.
    - No exception is raised (caller invokes raise_for_status if needed).
    """
    from unittest.mock import AsyncMock, MagicMock, patch

    from shared.clients.http_retry import fetch_with_retry

    # Build two mock responses
    err_resp = MagicMock()
    err_resp.status_code = 500
    err_resp.is_success = False

    ok_resp = MagicMock()
    ok_resp.status_code = 200
    ok_resp.is_success = True

    mock_client = MagicMock()
    mock_client.request = AsyncMock(side_effect=[err_resp, ok_resp])

    # Patch sleep so the test doesn't actually wait
    with patch("shared.clients.http_retry._async_sleep", new_callable=AsyncMock):
        result = await fetch_with_retry(
            mock_client,  # type: ignore[arg-type]
            "GET",
            "http://fake/schemes/search",
            max_attempts=3,
            base_delay=0.1,
        )

    assert result.status_code == 200, "Should return the successful response"
    assert mock_client.request.call_count == 2, "Should have made exactly 2 attempts"


# ---------------------------------------------------------------------------
# Test 16 — GET /healthz/aggregate returns per-service status
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_healthz_aggregate_returns_per_service_status(
    orchestrator_client: AsyncClient,
) -> None:
    """GET /healthz/aggregate returns a dict with all expected service keys.

    All downstream services are unavailable in the test environment (no real
    ports), so they all return 'down'.  We verify:
    - The endpoint responds (200/207/503).
    - The JSON contains all required service keys.
    - 'orchestrator' key is present.
    - Each value is one of ok/degraded/down.
    """
    resp = await orchestrator_client.get("/healthz/aggregate")
    # Any of 200/207/503 is valid in the test environment
    assert resp.status_code in {200, 207, 503}, resp.text

    body = resp.json()
    required_keys = {
        "orchestrator",
        "social_registry",
        "scheme",
        "grievance",
        "spar",
        "asr_tts",
        "voice_gateway",
        "auth",
        "redis",
        "postgres",
    }
    for key in required_keys:
        assert key in body, f"Missing key: {key}"
        assert body[key] in {"ok", "degraded", "down"}, (
            f"Unexpected value for {key}: {body[key]!r}"
        )
