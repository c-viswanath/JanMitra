"""Tests for services/orchestrator — FakeLLMClient end-to-end.

Verifies that a full agent loop (conversation create → tool call →
agent_actions write → response → conversation close) works without
a real LLM or live services. Uses FakeLLMClient from shared/clients/llm.py
and stubs the httpx calls to scheme/grievance services.
"""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import pytest
from sqlalchemy import text

from shared.clients.llm import FakeLLMClient, LLMResponse

# ---------------------------------------------------------------------------
# Minimal FakeLLMClient smoke test (no DB required)
# ---------------------------------------------------------------------------


def test_fake_llm_client_single_response() -> None:
    """FakeLLMClient returns the scripted response on first complete() call."""
    scripted = LLMResponse(
        text="Here are available health schemes.",
        tool_calls=[],
        tokens_in=10,
        tokens_out=20,
        latency_ms=5,
        cost_inr=Decimal("0.0001"),
        model_used="fake",
        raw=None,
    )
    client = FakeLLMClient(script=[scripted])
    result = asyncio.run(
        client.complete(
            messages=[{"role": "user", "content": "Show me health schemes"}],
            model="claude-sonnet-4-6",
        )
    )
    assert result.text == "Here are available health schemes."
    assert result.tokens_in == 10
    assert result.model_used == "fake"


def test_fake_llm_client_tool_call_response() -> None:
    """FakeLLMClient can return scripted tool_calls."""
    scripted = LLMResponse(
        text="",
        tool_calls=[
            {
                "id": "call_001",
                "name": "search_schemes",
                "args": {"query": "health insurance"},
            }
        ],
        tokens_in=15,
        tokens_out=8,
        latency_ms=3,
        cost_inr=Decimal("0.0001"),
        model_used="fake",
        raw=None,
    )
    client = FakeLLMClient(script=[scripted])

    result = asyncio.run(
        client.complete(
            messages=[{"role": "user", "content": "Find health schemes"}],
            model="claude-sonnet-4-6",
        )
    )
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0]["name"] == "search_schemes"
    assert result.tool_calls[0]["args"]["query"] == "health insurance"


# ---------------------------------------------------------------------------
# Graph integration test (with testcontainers DB)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_graph_creates_conversation_and_agent_action(engine) -> None:
    """Full agent loop: conversation open → search_schemes tool → conversation close.

    Uses FakeLLMClient with a scripted two-turn response:
      Turn 1: LLM calls search_schemes
      Turn 2: LLM returns final text after seeing tool result
    """
    from unittest.mock import Mock, patch

    from services.orchestrator.graph import (
        JanMitraGraph,
        create_conversation,
        end_conversation,
        initial_state,
    )

    # Script two LLM responses
    turn1 = LLMResponse(
        text="",
        tool_calls=[{"id": "c1", "name": "search_schemes", "args": {"query": "health"}}],
        tokens_in=50,
        tokens_out=12,
        latency_ms=10,
        cost_inr=Decimal("0.01"),
        model_used="fake",
        raw=None,
    )
    turn2 = LLMResponse(
        text="ଆପଣଙ୍କ ପାଇଁ BSKY ଯୋଜନା ଉପଲବ୍ଧ ଅଛି।",  # Odia response
        tool_calls=[],
        tokens_in=80,
        tokens_out=25,
        latency_ms=15,
        cost_inr=Decimal("0.02"),
        model_used="fake",
        raw=None,
    )
    llm = FakeLLMClient(script=[turn1, turn2])

    # Mock the httpx call to scheme-service (tools.py now uses async fetch_with_retry).
    # Use AsyncMock + MagicMock response to avoid httpx.Response.raise_for_status() pitfall.
    from unittest.mock import AsyncMock

    mock_resp = Mock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = [
        {"code": "BSKY", "name_en": "Biju Swasthya Kalyana Yojana", "status": "active"}
    ]
    mock_resp.status_code = 200

    conv_id = await create_conversation(engine)
    graph = JanMitraGraph(llm=llm, engine=engine)
    state = initial_state(conv_id)

    with patch(
        "services.orchestrator.tools.fetch_with_retry",
        AsyncMock(return_value=mock_resp),
    ):
        new_state = await graph.run_turn(state, "Show me health schemes in Odisha")

    # Final text is the Odia response (turn 2)
    final_msgs = new_state["messages"]
    final_text = next(
        (m["content"] for m in reversed(final_msgs) if m["role"] == "assistant" and isinstance(m["content"], str)),
        "",
    )
    assert "BSKY" in final_text or "ଯୋଜନା" in final_text

    await end_conversation(
        engine,
        conv_id,
        new_state["tokens_in"],
        new_state["tokens_out"],
        new_state["cost_inr"],
    )

    # Verify DB state
    from sqlalchemy.ext.asyncio import AsyncSession

    async with AsyncSession(engine) as s:
        conv_row = await s.execute(
            text("SELECT ended_at FROM conversations WHERE conversation_id = :cid"),
            {"cid": conv_id},
        )
        conv = conv_row.mappings().one()
        assert conv["ended_at"] is not None, "conversation must be closed after end_conversation()"

        action_row = await s.execute(
            text(
                "SELECT tool_name, tool_input, status FROM agent_actions "
                "WHERE conversation_id = :cid ORDER BY created_at ASC LIMIT 1"
            ),
            {"cid": conv_id},
        )
        action = action_row.mappings().one()
        assert action["tool_name"] == "search_schemes"
        assert action["status"] == "success"
        inp = action["tool_input"]
        if isinstance(inp, str):
            inp = json.loads(inp)
        assert inp.get("query") == "health"
