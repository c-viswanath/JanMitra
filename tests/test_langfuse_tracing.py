"""Tests for Langfuse tracing integration.

Covers four cases per the Phase 4 spec:
  1. complete() returns the same LLMResponse whether or not Langfuse env vars
     are set (graceful degradation).
  2. With Langfuse mocked, generation() is called with model + tokens_in +
     cost_inr metadata.
  3. graph.run_turn with Langfuse mocked: trace() called once with
     name='run_turn'.
  4. Bad Langfuse credentials (env vars set, SDK raises on init) → no
     exception raised, warning emitted to structlog.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from shared.clients.llm import (
    FakeLLMClient,
    LLMResponse,
    _emit_langfuse_generation,
)

# ---------------------------------------------------------------------------
# Helper — a canned two-turn LLM script for the orchestrator tests
# ---------------------------------------------------------------------------

def _two_turn_script() -> list[LLMResponse]:
    """Return a scripted [tool-call, final-text] pair."""
    return [
        FakeLLMClient.canned(
            tool_calls=[{"id": "c1", "name": "search_schemes", "args": {"query": "health"}}],
            tokens_in=50,
            tokens_out=12,
        ),
        FakeLLMClient.canned(
            text="ଆପଣଙ୍କ ପାଇଁ BSKY ଯୋଜନା ଉପଲବ୍ଧ ଅଛି।",
            tokens_in=80,
            tokens_out=25,
        ),
    ]


# ---------------------------------------------------------------------------
# Test 1 — complete() degrades gracefully without Langfuse env vars
# ---------------------------------------------------------------------------


def test_complete_returns_response_without_langfuse_env() -> None:
    """FakeLLMClient.complete() returns the correct LLMResponse even when no
    Langfuse env vars are present (default dev environment)."""
    import shared.clients.llm as llm_module

    scripted = LLMResponse(
        text="ନମସ୍କାର! ଆପଣ କେମିତି ଅଛନ୍ତି?",  # Odia greeting
        tool_calls=[],
        tokens_in=10,
        tokens_out=8,
        latency_ms=5,
        cost_inr=Decimal("0.0001"),
        model_used="fake-model",
        raw=None,
    )
    client = FakeLLMClient(script=[scripted])

    # Ensure Langfuse client cache is cleared and no env vars are set
    original_client = llm_module._langfuse_client
    try:
        llm_module._langfuse_client = None
        with patch.dict("os.environ", {}, clear=False):
            # Remove Langfuse keys if they happen to be set in test env
            import os
            for key in ("LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
                os.environ.pop(key, None)

            result = asyncio.run(
                client.complete(
                    messages=[{"role": "user", "content": "ନମସ୍କାର"}],
                    model="claude-sonnet-4-6",
                )
            )
    finally:
        llm_module._langfuse_client = original_client

    assert result.text == "ନମସ୍କାର! ଆପଣ କେମିତି ଅଛନ୍ତି?"
    assert result.tokens_in == 10
    assert result.tokens_out == 8


# ---------------------------------------------------------------------------
# Test 2 — complete() calls langfuse.generation() with correct metadata
# ---------------------------------------------------------------------------


def test_langfuse_generation_called_with_correct_metadata() -> None:
    """When Langfuse is available and env vars are set, _emit_langfuse_generation
    calls lf.generation() with model, tokens_in, and cost_inr."""
    mock_lf = MagicMock()

    import shared.clients.llm as llm_module

    original_client = llm_module._langfuse_client
    try:
        llm_module._langfuse_client = mock_lf

        _emit_langfuse_generation(
            trace_id="test-trace-abc",
            model="claude-sonnet-4-6",
            tokens_in=100,
            tokens_out=50,
            cost_inr=Decimal("0.0252"),
            latency_ms=320,
            system_prompt="You are a helpful assistant.",
            messages_count=3,
            has_tool_calls=False,
        )
    finally:
        llm_module._langfuse_client = original_client

    mock_lf.generation.assert_called_once()
    call_kwargs: dict[str, Any] = mock_lf.generation.call_args.kwargs

    assert call_kwargs["model"] == "claude-sonnet-4-6"
    assert call_kwargs["usage"]["input"] == 100
    assert call_kwargs["usage"]["output"] == 50
    assert call_kwargs["trace_id"] == "test-trace-abc"
    assert call_kwargs["metadata"]["cost_inr"] == "0.0252"
    assert call_kwargs["metadata"]["has_tool_calls"] is False
    # system_prompt_hash must be present and exactly 16 hex chars (sha256[:16])
    h = call_kwargs["metadata"]["system_prompt_hash"]
    assert isinstance(h, str) and len(h) == 16


# ---------------------------------------------------------------------------
# Test 3 — graph.run_turn calls langfuse.trace() once with name='run_turn'
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_graph_run_turn_creates_langfuse_trace(engine: Any) -> None:
    """run_turn calls lf.trace(name='run_turn') once when Langfuse is available."""
    from unittest.mock import Mock
    from unittest.mock import patch as upatch

    from services.orchestrator.graph import (
        JanMitraGraph,
        create_conversation,
        initial_state,
    )

    # Build a mock trace object with an .id attribute
    mock_trace = MagicMock()
    mock_trace.id = "fake-trace-id-001"

    mock_lf = MagicMock()
    mock_lf.trace.return_value = mock_trace

    # Mock the httpx call to scheme-service (sync httpx.get in tools.py)
    mock_resp = Mock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = [
        {"code": "BSKY", "name_en": "Biju Swasthya Kalyana Yojana", "status": "active"}
    ]

    import shared.clients.llm as llm_module

    original_client = llm_module._langfuse_client
    try:
        llm_module._langfuse_client = mock_lf

        llm = FakeLLMClient(script=_two_turn_script())
        conv_id = await create_conversation(engine)
        graph = JanMitraGraph(llm=llm, engine=engine)
        state = initial_state(conv_id)

        with upatch("services.orchestrator.tools.httpx.get", return_value=mock_resp):
            await graph.run_turn(state, "ଆମ ଜିଲ୍ଲାରେ ସ୍ୱାସ୍ଥ୍ୟ ଯୋଜନା ଦେଖାନ୍ତୁ")
    finally:
        llm_module._langfuse_client = original_client

    # trace() must have been called exactly once with name='run_turn'
    mock_lf.trace.assert_called_once()
    call_kwargs = mock_lf.trace.call_args.kwargs
    assert call_kwargs["name"] == "run_turn"
    assert call_kwargs["metadata"]["conversation_id"] == conv_id


# ---------------------------------------------------------------------------
# Test 4 — Bad Langfuse credentials → no exception, warning emitted
# ---------------------------------------------------------------------------


def test_langfuse_bad_credentials_no_exception(caplog: Any) -> None:
    """If Langfuse raises during init (bad credentials/unreachable), the client
    silently degrades: no exception propagates and a warning is logged."""
    import shared.clients.llm as llm_module

    original_client = llm_module._langfuse_client
    original_warned = llm_module._langfuse_warned
    try:
        # Force re-init attempt
        llm_module._langfuse_client = None
        llm_module._langfuse_warned = False

        with (
            patch.dict(
                "os.environ",
                {
                    "LANGFUSE_HOST": "http://localhost:9999",
                    "LANGFUSE_PUBLIC_KEY": "pk-bad",
                    "LANGFUSE_SECRET_KEY": "sk-bad",
                },
            ),
            patch("shared.clients.llm._LANGFUSE_AVAILABLE", True),
            patch("shared.clients.llm._langfuse_module") as mock_lf_module,
        ):
            mock_lf_module.Langfuse.side_effect = ConnectionRefusedError("unreachable")

            import structlog.testing

            with structlog.testing.capture_logs() as captured:
                result = llm_module._get_langfuse()

            assert result is None, "Should return None on failed init"
            warning_events = [e for e in captured if e.get("log_level") == "warning"]
            assert any(
                e.get("event") == "langfuse.init.failed" for e in warning_events
            ), f"Expected langfuse.init.failed warning; got: {captured}"
    finally:
        llm_module._langfuse_client = original_client
        llm_module._langfuse_warned = original_warned
