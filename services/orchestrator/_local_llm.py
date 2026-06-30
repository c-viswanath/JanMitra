# ============================================================
# DEV ONLY — local Ollama adapter for offline testing.
# Delete this entire file before any production deploy.
# Not mypy-strict. Not tested. Not monitored.
#
# Activated by: JANMITRA_LOCAL_LLM=1 in .env
# Model:        JANMITRA_LOCAL_MODEL=qwen2.5:0.5b   (default — fast on CPU)
# Ollama URL:   OLLAMA_URL=http://localhost:11434     (default)
#
# OPTION A — fast, CPU-only (Docker Ollama):
#   docker compose up -d ollama
#   docker compose exec ollama ollama pull qwen2.5:0.5b
#   JANMITRA_LOCAL_LLM=1 make demo
#
# OPTION B — full quality, Metal GPU (native Ollama on macOS):
#   docker compose stop ollama        # free port 11434
#   ollama serve &                    # native, uses Metal
#   ollama pull qwen2.5:7b
#   JANMITRA_LOCAL_LLM=1 JANMITRA_LOCAL_MODEL=qwen2.5:7b make demo
# ============================================================
from __future__ import annotations

import json
import os
import time
import uuid
from decimal import Decimal
from typing import Any

import httpx

from shared.clients.llm import LLMClient, LLMResponse

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
# OLLAMA_MODEL (Phase 6 .env.example key) is preferred; JANMITRA_LOCAL_MODEL
# is the legacy key kept for back-compat.
LOCAL_MODEL = (
    os.getenv("OLLAMA_MODEL")
    or os.getenv("JANMITRA_LOCAL_MODEL")
    or "qwen2.5:0.5b"
)


def _tools_to_ollama(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """Anthropic input_schema format → Ollama/OpenAI function format."""
    if not tools:
        return None
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
            },
        }
        for t in tools
    ]


def _msgs_to_ollama(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Anthropic-native messages → Ollama chat messages.

    Handles:
    - string content (simple user/assistant turns)
    - assistant content list with tool_use blocks
    - user content list with tool_result blocks
    """
    out: list[dict[str, Any]] = []
    for msg in messages:
        role = msg["role"]
        content = msg["content"]

        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue

        if role == "assistant":
            text_parts: list[str] = []
            tool_calls: list[dict[str, Any]] = []
            for block in content:
                btype = block.get("type")
                if btype == "text":
                    text_parts.append(block["text"])
                elif btype == "tool_use":
                    tool_calls.append({
                        "id": block.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": block["name"],
                            "arguments": block["input"],  # dict, not JSON string (Ollama 0.16+)
                        },
                    })
            entry: dict[str, Any] = {"role": "assistant", "content": " ".join(text_parts)}
            if tool_calls:
                entry["tool_calls"] = tool_calls
            out.append(entry)

        elif role == "user":
            for block in content:
                if block.get("type") == "tool_result":
                    out.append({
                        "role": "tool",
                        "tool_call_id": block.get("tool_use_id", ""),
                        "content": block.get("content", ""),
                    })

    return out


class LocalOllamaClient(LLMClient):
    """LLMClient backed by a local Ollama instance instead of the Anthropic API.

    Cost is always Decimal("0") since Ollama runs locally.
    Drops into the existing graph.py/cli.py without any other code changes.
    """

    def __init__(self) -> None:
        super().__init__()  # no API keys needed

    async def complete(
        self,
        messages: list[dict[str, Any]],
        model: str,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        ollama_msgs: list[dict[str, Any]] = []
        if system:
            ollama_msgs.append({"role": "system", "content": system})
        ollama_msgs.extend(_msgs_to_ollama(messages))

        payload: dict[str, Any] = {
            "model": LOCAL_MODEL,
            "messages": ollama_msgs,
            "stream": False,
            # keep_alive=-1 pins the model in memory so it never unloads between
            # turns. Ollama's default (5 min) would unload during a demo pause,
            # and the next turn would pay a multi-second cold-reload on top of an
            # already-slow CPU inference — which previously blew the timeout.
            "keep_alive": -1,
            "options": {
                "temperature": temperature,
                # Cap local-model output tight: on CPU each token costs ~0.3-0.4s,
                # so 256 keeps a turn near ~90s instead of ~3min, and also curbs
                # the 7B model's tendency to ramble in Odia.
                "num_predict": min(max_tokens, 256),
                "repeat_penalty": 1.1,                # prevent repetition loops
            },
        }
        ollama_tools = _tools_to_ollama(tools)
        if ollama_tools:
            payload["tools"] = ollama_tools

        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=240) as client:
            resp = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
        latency_ms = int((time.perf_counter() - t0) * 1000)

        msg = data.get("message", {})
        text = msg.get("content") or ""

        tool_calls: list[dict[str, Any]] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            tool_calls.append({
                "id": f"local_{uuid.uuid4().hex[:12]}",
                "name": fn.get("name", ""),
                "args": args,
            })

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            tokens_in=data.get("prompt_eval_count", 0),
            tokens_out=data.get("eval_count", 0),
            latency_ms=latency_ms,
            cost_inr=Decimal("0"),
            model_used=LOCAL_MODEL,
            raw=data,
        )
