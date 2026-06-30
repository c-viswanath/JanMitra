"""Tests for the OpenAI (GPT-4o) provider in shared/clients/llm.py.

Covers the Anthropic <-> OpenAI translation layer (the part most likely to
break) and response normalization. Live API calls are NOT made — the OpenAI
client is mocked.
"""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest

from shared.clients.llm import (
    LLMClient,
    _anthropic_messages_to_openai,
    _anthropic_tools_to_openai,
    _calc_cost_inr,
    _provider_for,
)

TOOLS = [
    {
        "name": "search_schemes",
        "description": "Search Odisha schemes",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    }
]


def test_provider_for_gpt() -> None:
    assert _provider_for("gpt-4o") == "openai"
    assert _provider_for("gpt-4o-mini") == "openai"
    assert _provider_for("claude-sonnet-4-6") == "anthropic"
    assert _provider_for("gemini-2.5-flash") == "google"


def test_pricing_gpt4o_nonzero() -> None:
    cost = _calc_cost_inr("gpt-4o", 1000, 1000)
    assert cost > Decimal("0")


def test_tools_translation_to_openai() -> None:
    out = _anthropic_tools_to_openai(TOOLS)
    assert out is not None
    assert out[0]["type"] == "function"
    assert out[0]["function"]["name"] == "search_schemes"
    assert out[0]["function"]["parameters"]["properties"]["query"]["type"] == "string"


def test_tools_translation_empty() -> None:
    assert _anthropic_tools_to_openai(None) is None
    assert _anthropic_tools_to_openai([]) is None


def test_messages_str_content() -> None:
    msgs = [{"role": "user", "content": "hello"}]
    out = _anthropic_messages_to_openai(msgs, system="be nice")
    assert out[0] == {"role": "system", "content": "be nice"}
    assert out[1] == {"role": "user", "content": "hello"}


def test_messages_assistant_tool_use() -> None:
    msgs = [
        {"role": "user", "content": "find health schemes"},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Let me search."},
                {
                    "type": "tool_use",
                    "id": "call_1",
                    "name": "search_schemes",
                    "input": {"query": "health"},
                },
            ],
        },
    ]
    out = _anthropic_messages_to_openai(msgs, system=None)
    asst = out[1]
    assert asst["role"] == "assistant"
    assert asst["content"] == "Let me search."
    assert asst["tool_calls"][0]["id"] == "call_1"
    assert asst["tool_calls"][0]["function"]["name"] == "search_schemes"
    # arguments must be a JSON string
    assert json.loads(asst["tool_calls"][0]["function"]["arguments"]) == {"query": "health"}


def test_messages_tool_result_becomes_tool_role() -> None:
    msgs = [
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "call_1",
                    "content": '{"schemes": ["BSKY"]}',
                }
            ],
        }
    ]
    out = _anthropic_messages_to_openai(msgs, system=None)
    assert out[0]["role"] == "tool"
    assert out[0]["tool_call_id"] == "call_1"
    assert "BSKY" in out[0]["content"]


def test_messages_tool_result_non_str_content_serialized() -> None:
    msgs = [
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": {"ok": True}}
            ],
        }
    ]
    out = _anthropic_messages_to_openai(msgs, system=None)
    assert out[0]["role"] == "tool"
    assert json.loads(out[0]["content"]) == {"ok": True}


@pytest.mark.asyncio
async def test_call_openai_normalizes_tool_calls() -> None:
    """_call_openai should turn an OpenAI tool_call into the {id,name,args} shape."""
    client = LLMClient(openai_key="sk-test")

    # Build a fake OpenAI response object graph.
    fake_fn = MagicMock()
    fake_fn.name = "search_schemes"
    fake_fn.arguments = '{"query": "KALIA"}'
    fake_tc = MagicMock()
    fake_tc.id = "call_abc"
    fake_tc.function = fake_fn
    fake_msg = MagicMock()
    fake_msg.content = "Searching now."
    fake_msg.tool_calls = [fake_tc]
    fake_choice = MagicMock()
    fake_choice.message = fake_msg
    fake_resp = MagicMock()
    fake_resp.choices = [fake_choice]
    fake_resp.usage = MagicMock(prompt_tokens=50, completion_tokens=12)

    fake_openai = MagicMock()
    fake_openai.chat.completions.create = AsyncMock(return_value=fake_resp)
    client._openai = fake_openai  # inject mock, bypass _get_openai

    resp = await client._call_openai(
        messages=[{"role": "user", "content": "KALIA scheme info"}],
        model="gpt-4o",
        system="You are JanMitra.",
        tools=TOOLS,
        temperature=0.0,
        max_tokens=512,
    )

    assert resp.text == "Searching now."
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0] == {
        "id": "call_abc",
        "name": "search_schemes",
        "args": {"query": "KALIA"},
    }
    assert resp.tokens_in == 50
    assert resp.tokens_out == 12
    assert resp.model_used == "gpt-4o"

    # Verify the call passed translated tools + tool_choice
    _, kwargs = fake_openai.chat.completions.create.call_args
    assert kwargs["tool_choice"] == "auto"
    assert kwargs["tools"][0]["function"]["name"] == "search_schemes"
    # system prompt should be the first message
    assert kwargs["messages"][0] == {"role": "system", "content": "You are JanMitra."}


@pytest.mark.asyncio
async def test_call_openai_handles_no_tool_calls() -> None:
    client = LLMClient(openai_key="sk-test")
    fake_msg = MagicMock()
    fake_msg.content = "Hello, how can I help?"
    fake_msg.tool_calls = None
    fake_choice = MagicMock()
    fake_choice.message = fake_msg
    fake_resp = MagicMock()
    fake_resp.choices = [fake_choice]
    fake_resp.usage = MagicMock(prompt_tokens=10, completion_tokens=8)
    fake_openai = MagicMock()
    fake_openai.chat.completions.create = AsyncMock(return_value=fake_resp)
    client._openai = fake_openai

    resp = await client._call_openai(
        messages=[{"role": "user", "content": "hi"}],
        model="gpt-4o",
        system=None,
        tools=None,
        temperature=0.0,
        max_tokens=256,
    )
    assert resp.text == "Hello, how can I help?"
    assert resp.tool_calls == []
