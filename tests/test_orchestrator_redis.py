"""Tests for RedisStateStore and JanMitraGraph.run_turn_persistent.

Uses fakeredis.aioredis.FakeRedis so no real Redis is required.
All DB-touching tests use the session-scoped testcontainers engine from
conftest.py.
"""

from __future__ import annotations

from decimal import Decimal

import fakeredis.aioredis
import pytest

from services.orchestrator.graph import (
    AgentState,
    JanMitraGraph,
    create_conversation,
)
from services.orchestrator.state_store import RedisStateStore
from shared.clients.llm import FakeLLMClient, LLMResponse

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_redis() -> fakeredis.aioredis.FakeRedis:
    return fakeredis.aioredis.FakeRedis(decode_responses=True)


def _sample_state(conv_id: str) -> AgentState:
    return AgentState(
        messages=[{"role": "user", "content": "hi"}],
        conversation_id=conv_id,
        tokens_in=10,
        tokens_out=0,
        cost_inr=Decimal("0.05"),
    )


# ---------------------------------------------------------------------------
# Test 1: save → load round-trip
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_state_store_save_and_load_roundtrip() -> None:
    """AgentState with Decimal cost_inr survives a Redis round-trip exactly."""
    redis = _make_redis()
    store = RedisStateStore(redis, ttl_seconds=300)

    conv_id = "test-conv-roundtrip"
    original = _sample_state(conv_id)

    await store.save(original)
    loaded = await store.load(conv_id)

    assert loaded is not None
    assert loaded["conversation_id"] == conv_id
    assert loaded["messages"] == [{"role": "user", "content": "hi"}]
    assert loaded["tokens_in"] == 10
    assert loaded["tokens_out"] == 0
    # Decimal must be preserved (not a float)
    assert isinstance(loaded["cost_inr"], Decimal)
    assert loaded["cost_inr"] == Decimal("0.05")


# ---------------------------------------------------------------------------
# Test 2: load of unknown key returns None
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_state_store_load_missing_returns_none() -> None:
    """load() returns None for a key that was never saved."""
    redis = _make_redis()
    store = RedisStateStore(redis, ttl_seconds=300)

    result = await store.load("this-id-does-not-exist")
    assert result is None


# ---------------------------------------------------------------------------
# Test 3: TTL is applied on save
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_state_store_ttl_applied() -> None:
    """After save(), redis.ttl() returns a positive value ≤ ttl_seconds."""
    redis = _make_redis()
    ttl_seconds = 600
    store = RedisStateStore(redis, ttl_seconds=ttl_seconds)

    conv_id = "test-conv-ttl"
    await store.save(_sample_state(conv_id))

    key = f"janmitra:conv:{conv_id}"
    ttl = await redis.ttl(key)
    assert ttl > 0, "TTL should be positive after save()"
    assert ttl <= ttl_seconds, f"TTL {ttl} exceeds configured {ttl_seconds}"


# ---------------------------------------------------------------------------
# Test 4: delete removes the key so load returns None
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_state_store_delete() -> None:
    """save() then delete() causes load() to return None."""
    redis = _make_redis()
    store = RedisStateStore(redis, ttl_seconds=300)

    conv_id = "test-conv-delete"
    await store.save(_sample_state(conv_id))
    # Confirm it's there
    assert await store.load(conv_id) is not None

    await store.delete(conv_id)
    assert await store.load(conv_id) is None


# ---------------------------------------------------------------------------
# Test 5: run_turn_persistent persists state between calls
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_turn_persistent_first_then_resume(engine) -> None:
    """Two sequential run_turn_persistent() calls share state via Redis.

    First call: LLM returns a plain text reply (no tool calls).
    Second call: LLM also returns a plain text reply.
    After the second call the loaded state in Redis must contain the
    messages from *both* turns (user + assistant x 2), proving that
    state was persisted between calls.
    """
    # Script two simple text-only LLM responses (no tool calls).
    resp1 = LLMResponse(
        text="ନମସ୍କାର! ମୁଁ ଆପଣଙ୍କୁ କିପରି ସାହାଯ୍ୟ କରିପାରିବି?",  # Odia greeting
        tool_calls=[],
        tokens_in=30,
        tokens_out=15,
        latency_ms=8,
        cost_inr=Decimal("0.01"),
        model_used="fake",
        raw=None,
    )
    resp2 = LLMResponse(
        text="KALIA ଯୋଜନା କୃଷକମାନଙ୍କ ପାଇଁ।",  # Odia reply
        tool_calls=[],
        tokens_in=50,
        tokens_out=20,
        latency_ms=10,
        cost_inr=Decimal("0.02"),
        model_used="fake",
        raw=None,
    )
    llm = FakeLLMClient(script=[resp1, resp2])

    redis = _make_redis()
    store = RedisStateStore(redis, ttl_seconds=3600)
    graph = JanMitraGraph(llm=llm, engine=engine, state_store=store)

    conv_id = await create_conversation(engine)

    # --- First turn ---
    state_after_turn1 = await graph.run_turn_persistent(conv_id, "hi")

    # State must have been saved to Redis.
    persisted = await store.load(conv_id)
    assert persisted is not None, "state should be in Redis after first turn"

    # Messages: [user:"hi", assistant:resp1.text]
    assert len(state_after_turn1["messages"]) == 2
    assert state_after_turn1["messages"][0] == {"role": "user", "content": "hi"}
    assert state_after_turn1["messages"][1]["role"] == "assistant"

    # --- Second turn ---
    state_after_turn2 = await graph.run_turn_persistent(conv_id, "KALIA ବିଷୟରେ କୁହ")

    # The second turn must have loaded the first turn's state and appended.
    # Expected: [user1, assistant1, user2, assistant2] = 4 messages
    assert len(state_after_turn2["messages"]) == 4, (
        f"Expected 4 messages after 2 turns, got {len(state_after_turn2['messages'])}: "
        f"{state_after_turn2['messages']}"
    )
    # First user message is preserved from turn 1
    assert state_after_turn2["messages"][0] == {"role": "user", "content": "hi"}
    # Third message is the second user utterance
    assert state_after_turn2["messages"][2]["role"] == "user"
    assert "KALIA" in state_after_turn2["messages"][2]["content"]

    # Accumulated cost across both turns
    expected_cost = Decimal("0.01") + Decimal("0.02")
    assert state_after_turn2["cost_inr"] == expected_cost

    # Redis state after second turn also reflects 4 messages
    final_redis = await store.load(conv_id)
    assert final_redis is not None
    assert len(final_redis["messages"]) == 4
