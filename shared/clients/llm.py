"""Typed async LLM client for JanMitra.

Provider abstraction over Anthropic and Google Gemini with:
  * tool-use support (Anthropic-native format; adapted for Gemini),
  * tenacity-based retries on transient errors,
  * structured logging (never logs message contents or decrypted PII),
  * Prometheus counters for call count and INR cost,
  * Langfuse generation spans for every LLM call (async background; failures
    degrade gracefully — warning logged, no exception raised),
  * lazy env-var key resolution,
  * a ``FakeLLMClient`` for unit tests of the orchestrator and tools.

Per CLAUDE.md, every LLM call in JanMitra MUST go through this module so
that token usage and INR cost are accounted for. Do not bypass.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import httpx
import structlog
from prometheus_client import Counter
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

# ---------------------------------------------------------------------------
# Provider SDK imports — wrapped so that mypy --strict is happy even when the
# SDKs are not installed in some CI lane. The runtime requires them.
# ---------------------------------------------------------------------------
try:
    import anthropic
    from anthropic import AsyncAnthropic
except ImportError:  # pragma: no cover - import guard
    anthropic = None  # type: ignore[assignment]
    AsyncAnthropic = None  # type: ignore[assignment,misc]

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover - import guard
    genai = None  # type: ignore[assignment]
    genai_types = None  # type: ignore[assignment]

try:
    from openai import AsyncOpenAI
except ImportError:  # pragma: no cover - import guard
    AsyncOpenAI = None  # type: ignore[assignment,misc]

# ---------------------------------------------------------------------------
# Langfuse — optional observability. Missing SDK or missing env vars → None.
# All Langfuse calls are best-effort: if anything goes wrong we log a warning
# and continue. Latency must not be affected.
# ---------------------------------------------------------------------------
try:
    import langfuse as _langfuse_module
    _LANGFUSE_AVAILABLE = True
except ImportError:
    _langfuse_module = None  # type: ignore[assignment]
    _LANGFUSE_AVAILABLE = False

_langfuse_client: Any | None = None  # module-level singleton; None = unavailable
_langfuse_warned: bool = False  # emit warning at most once per process

# Carries the parent Langfuse trace id across every LLMClient.complete() call
# inside a single async task. Using a ContextVar instead of an instance
# attribute removes the race that would otherwise occur when two coroutines
# share the same LLMClient (which they do in the orchestrator HTTP service —
# one LLMClient per app, many concurrent /turn requests).
_LANGFUSE_TRACE_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "janmitra_langfuse_trace_id", default=None
)


def _get_langfuse() -> Any | None:
    """Return a cached Langfuse client or None (graceful degradation)."""
    global _langfuse_client, _langfuse_warned
    if _langfuse_client is not None:
        return _langfuse_client
    if not _LANGFUSE_AVAILABLE:
        return None
    host = os.getenv("LANGFUSE_HOST")
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    if not (host and public_key and secret_key):
        return None
    try:
        _langfuse_client = _langfuse_module.Langfuse(
            host=host,
            public_key=public_key,
            secret_key=secret_key,
        )
    except Exception as exc:
        if not _langfuse_warned:
            _langfuse_warned = True
            structlog.get_logger(__name__).warning(
                "langfuse.init.failed",
                error_type=type(exc).__name__,
            )
    return _langfuse_client


def _emit_langfuse_generation(
    *,
    trace_id: str | None,
    model: str,
    tokens_in: int,
    tokens_out: int,
    cost_inr: Decimal,
    latency_ms: int,
    system_prompt: str | None,
    messages_count: int,
    has_tool_calls: bool,
) -> None:
    """Best-effort Langfuse generation span. Never raises."""
    lf = _get_langfuse()
    if lf is None:
        return
    try:
        system_hash = (
            hashlib.sha256(system_prompt.encode()).hexdigest()[:16]
            if system_prompt
            else None
        )
        kwargs: dict[str, Any] = {
            "name": "llm.complete",
            "model": model,
            "usage": {
                "input": tokens_in,
                "output": tokens_out,
                "total": tokens_in + tokens_out,
            },
            "metadata": {
                "cost_inr": str(cost_inr),
                "latency_ms": latency_ms,
                "system_prompt_hash": system_hash,
                "input_messages_count": messages_count,
                "has_tool_calls": has_tool_calls,
            },
        }
        if trace_id is not None:
            kwargs["trace_id"] = trace_id
        lf.generation(**kwargs)
    except Exception as exc:
        structlog.get_logger(__name__).warning(
            "langfuse.generation.failed",
            error_type=type(exc).__name__,
        )


log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Prometheus metrics. Registered once at import time.
# ---------------------------------------------------------------------------
LLM_CALLS_TOTAL = Counter(
    "llm_calls_total",
    "Total LLM calls by model and status.",
    labelnames=("model", "status"),
)
LLM_COST_INR_TOTAL = Counter(
    "llm_cost_inr_total",
    "Total INR cost of LLM calls by model.",
    labelnames=("model",),
)

# ---------------------------------------------------------------------------
# Pricing. USD per million tokens.
# Convert to INR with USD_INR = Decimal("84.0") per CLAUDE.md / prompt.
# ---------------------------------------------------------------------------
USD_INR: Decimal = Decimal("84.0")

PRICING_USD_PER_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    # model: (input, output) USD per 1,000,000 tokens
    "claude-sonnet-4-6": (Decimal("3.00"), Decimal("15.00")),
    "claude-opus-4-7": (Decimal("15.00"), Decimal("75.00")),
    "claude-haiku-4-5-20251001": (Decimal("1.00"), Decimal("5.00")),
    "gemini-2.5-flash": (Decimal("0.30"), Decimal("2.50")),
    "gemini-2.5-pro": (Decimal("1.25"), Decimal("10.00")),
    "gpt-4o": (Decimal("2.50"), Decimal("10.00")),
    "gpt-4o-mini": (Decimal("0.15"), Decimal("0.60")),
    "gpt-4.1": (Decimal("2.00"), Decimal("8.00")),
    "gpt-4.1-mini": (Decimal("0.40"), Decimal("1.60")),
}


def _calc_cost_inr(model: str, tokens_in: int, tokens_out: int) -> Decimal:
    """Return INR cost for a single call. Unknown models -> Decimal(0)."""
    pricing = PRICING_USD_PER_MTOK.get(model)
    if pricing is None:
        return Decimal("0")
    in_usd_per_mtok, out_usd_per_mtok = pricing
    million = Decimal("1000000")
    cost_usd = (Decimal(tokens_in) * in_usd_per_mtok + Decimal(tokens_out) * out_usd_per_mtok) / million
    return (cost_usd * USD_INR).quantize(Decimal("0.0001"))


def _provider_for(model: str) -> str:
    if model.startswith("claude-"):
        return "anthropic"
    if model.startswith("gemini-"):
        return "google"
    if model.startswith(("gpt-", "o1", "o3", "o4")):
        return "openai"
    raise ValueError(f"Unknown model: {model!r}")


# ---------------------------------------------------------------------------
# Public dataclass
# ---------------------------------------------------------------------------
@dataclass
class LLMResponse:
    """Provider-agnostic LLM call result.

    ``tool_calls`` is a normalized list of ``{"id":..., "name":..., "args":{...}}``
    so callers do not need to know which provider produced them.
    """

    text: str
    tool_calls: list[dict[str, Any]]
    tokens_in: int
    tokens_out: int
    latency_ms: int
    cost_inr: Decimal
    model_used: str
    raw: Any = field(repr=False)


# ---------------------------------------------------------------------------
# Retry policy
# ---------------------------------------------------------------------------
def _is_retryable(exc: BaseException) -> bool:
    """True if the exception is transient and worth retrying."""
    if isinstance(exc, httpx.TimeoutException):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (429, 500, 502, 503, 504)
    if anthropic is not None:
        if isinstance(exc, anthropic.APITimeoutError):
            return True
        if isinstance(exc, anthropic.APIStatusError):
            status = getattr(exc, "status_code", None)
            if status == 429 or (isinstance(status, int) and 500 <= status < 600):
                return True
    return False


# ---------------------------------------------------------------------------
# Tool-format adapter: Anthropic -> Google
# ---------------------------------------------------------------------------
def _anthropic_tools_to_google(
    tools: list[dict[str, Any]] | None,
) -> list[Any] | None:
    """Convert Anthropic-format tool definitions to Google function declarations.

    Anthropic tool shape::

        {"name": ..., "description": ..., "input_schema": {...JSON schema...}}

    Google expects ``genai.types.Tool(function_declarations=[FunctionDeclaration(...)])``.
    """
    if not tools:
        return None
    if genai_types is None:  # pragma: no cover - import guard
        raise RuntimeError("google-genai SDK is not installed.")
    decls: list[Any] = []
    for t in tools:
        decls.append(
            genai_types.FunctionDeclaration(
                name=t["name"],
                description=t.get("description", ""),
                parameters=t.get("input_schema", {"type": "object", "properties": {}}),
            )
        )
    return [genai_types.Tool(function_declarations=decls)]


def _anthropic_tools_to_openai(
    tools: list[dict[str, Any]] | None,
) -> list[dict[str, Any]] | None:
    """Convert Anthropic-format tool defs to OpenAI function-tool defs.

    Anthropic: {"name", "description", "input_schema": {...}}
    OpenAI:    {"type": "function", "function": {"name", "description", "parameters": {...}}}
    """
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


def _anthropic_messages_to_openai(
    messages: list[dict[str, Any]],
    system: str | None,
) -> list[dict[str, Any]]:
    """Translate the orchestrator's Anthropic-native message list to OpenAI's.

    Handles four content shapes the orchestrator emits:
      * str content                          -> {role, content}
      * assistant text + tool_use blocks     -> {role:"assistant", content, tool_calls:[...]}
      * user tool_result blocks              -> one {role:"tool", tool_call_id, content} each
      * plain text blocks                    -> joined into content
    """
    out: list[dict[str, Any]] = []
    if system:
        out.append({"role": "system", "content": system})

    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")

        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue

        # content is a list of Anthropic blocks
        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        tool_results: list[dict[str, Any]] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                text_parts.append(block.get("text", ""))
            elif btype == "tool_use":
                tool_calls.append(
                    {
                        "id": block.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": block.get("name", ""),
                            "arguments": json.dumps(block.get("input", {}) or {}),
                        },
                    }
                )
            elif btype == "tool_result":
                tr_content = block.get("content", "")
                if not isinstance(tr_content, str):
                    tr_content = json.dumps(tr_content)
                tool_results.append(
                    {
                        "role": "tool",
                        "tool_call_id": block.get("tool_use_id", ""),
                        "content": tr_content,
                    }
                )

        if tool_results:
            # A user turn carrying tool results becomes one OpenAI 'tool'
            # message per result (they must directly follow the assistant
            # message whose tool_calls they answer).
            out.extend(tool_results)
        elif role == "assistant" and tool_calls:
            msg: dict[str, Any] = {"role": "assistant", "tool_calls": tool_calls}
            # OpenAI allows content alongside tool_calls; omit if empty.
            if text_parts:
                msg["content"] = "".join(text_parts)
            out.append(msg)
        else:
            out.append({"role": role, "content": "".join(text_parts)})

    return out


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------
class LLMClient:
    """Async, typed wrapper around Anthropic + Google with cost accounting."""

    def __init__(
        self,
        anthropic_key: str | None = None,
        google_key: str | None = None,
        openai_key: str | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        # Keys are resolved lazily on first use, so test code can construct
        # the client without env vars present.
        self._anthropic_key = anthropic_key
        self._google_key = google_key
        self._openai_key = openai_key
        self._timeout_s = timeout_s
        self._anthropic: AsyncAnthropic | None = None
        self._google: Any | None = None  # genai.Client
        self._openai: Any | None = None  # AsyncOpenAI
        # Note: langfuse_trace_id is exposed as a property backed by a
        # module-level ContextVar (see top of file). The orchestrator sets it
        # to correlate every LLM call inside a single run_turn with one parent
        # trace, and a ContextVar is the only safe way to do that when the
        # LLMClient instance is shared across concurrent /turn requests.

    @property
    def langfuse_trace_id(self) -> str | None:
        """Current Langfuse trace id (per-async-context, never per-instance)."""
        return _LANGFUSE_TRACE_ID.get()

    @langfuse_trace_id.setter
    def langfuse_trace_id(self, value: str | None) -> None:
        _LANGFUSE_TRACE_ID.set(value)

    # ---- lazy provider handles ----------------------------------------
    def _get_anthropic(self) -> AsyncAnthropic:
        if AsyncAnthropic is None:  # pragma: no cover - import guard
            raise RuntimeError("anthropic SDK is not installed.")
        if self._anthropic is None:
            key = self._anthropic_key or os.getenv("ANTHROPIC_API_KEY")
            if not key:
                raise RuntimeError(
                    "ANTHROPIC_API_KEY is not set. Cannot call Anthropic models."
                )
            self._anthropic = AsyncAnthropic(api_key=key, timeout=self._timeout_s)
        return self._anthropic

    def _get_google(self) -> Any:
        if genai is None:  # pragma: no cover - import guard
            raise RuntimeError("google-genai SDK is not installed.")
        if self._google is None:
            key = self._google_key or os.getenv("GOOGLE_API_KEY")
            if not key:
                raise RuntimeError(
                    "GOOGLE_API_KEY is not set. Cannot call Gemini models."
                )
            self._google = genai.Client(api_key=key)
        return self._google

    def _get_openai(self) -> Any:
        if AsyncOpenAI is None:  # pragma: no cover - import guard
            raise RuntimeError("openai SDK is not installed.")
        if self._openai is None:
            key = self._openai_key or os.getenv("OPENAI_API_KEY")
            if not key:
                raise RuntimeError(
                    "OPENAI_API_KEY is not set. Cannot call OpenAI models."
                )
            self._openai = AsyncOpenAI(api_key=key, timeout=self._timeout_s)
        return self._openai

    # ---- public API ---------------------------------------------------
    async def complete(
        self,
        messages: list[dict[str, Any]],
        model: str,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Run a single completion against the named model.

        ``messages`` follows Anthropic shape (``role`` in ``{"user","assistant"}``,
        ``content`` is str or list of content blocks). For Gemini we adapt
        internally; callers always speak Anthropic-format.
        """
        provider = _provider_for(model)
        start = time.perf_counter()
        status = "error"

        async def _do() -> LLMResponse:
            if provider == "anthropic":
                return await self._call_anthropic(
                    messages=messages,
                    model=model,
                    system=system,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            if provider == "openai":
                return await self._call_openai(
                    messages=messages,
                    model=model,
                    system=system,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            # provider == "google"
            return await self._call_google(
                messages=messages,
                model=model,
                system=system,
                tools=tools,
                temperature=temperature,
                max_tokens=max_tokens,
            )

        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(3),
                wait=wait_exponential_jitter(initial=1, max=10, exp_base=2, jitter=1),
                retry=retry_if_exception(_is_retryable),
                reraise=True,
            ):
                with attempt:
                    resp = await _do()
                    latency_ms = int((time.perf_counter() - start) * 1000)
                    resp.latency_ms = latency_ms
                    status = "ok"
                    LLM_CALLS_TOTAL.labels(model=model, status=status).inc()
                    LLM_COST_INR_TOTAL.labels(model=model).inc(float(resp.cost_inr))
                    log.info(
                        "llm.call",
                        model=model,
                        provider=provider,
                        status=status,
                        tokens_in=resp.tokens_in,
                        tokens_out=resp.tokens_out,
                        latency_ms=resp.latency_ms,
                        cost_inr=str(resp.cost_inr),
                        has_tools=bool(tools),
                        n_tool_calls=len(resp.tool_calls),
                    )
                    _emit_langfuse_generation(
                        trace_id=self.langfuse_trace_id,
                        model=model,
                        tokens_in=resp.tokens_in,
                        tokens_out=resp.tokens_out,
                        cost_inr=resp.cost_inr,
                        latency_ms=resp.latency_ms,
                        system_prompt=system,
                        messages_count=len(messages),
                        has_tool_calls=bool(resp.tool_calls),
                    )
                    return resp
            # Unreachable: AsyncRetrying always yields at least once.
            raise RuntimeError("retry loop produced no attempts")  # pragma: no cover
        except RetryError as e:
            latency_ms = int((time.perf_counter() - start) * 1000)
            LLM_CALLS_TOTAL.labels(model=model, status="retry_exhausted").inc()
            last_exc = e.last_attempt.exception() if e.last_attempt else None
            log.error(
                "llm.call.retry_exhausted",
                model=model,
                provider=provider,
                latency_ms=latency_ms,
                # Log only the exception type — httpx/Anthropic str(e) may
                # stringify the request/response body and leak prompt content.
                error_type=type(last_exc).__name__ if last_exc else "unknown",
            )
            raise
        except Exception as e:
            latency_ms = int((time.perf_counter() - start) * 1000)
            LLM_CALLS_TOTAL.labels(model=model, status="error").inc()
            log.error(
                "llm.call.error",
                model=model,
                provider=provider,
                latency_ms=latency_ms,
                # Log only the exception type — str(e) on httpx/Anthropic
                # exceptions can include full request/response bodies.
                error_type=type(e).__name__,
            )
            raise

    async def complete_with_fallback(
        self,
        primary_model: str,
        fallback_model: str,
        **kwargs: Any,
    ) -> LLMResponse:
        """Try ``primary_model``; on retry-exhaustion or non-retryable provider error, log and use ``fallback_model``.

        NOT to be used by the orchestrator planner — the planner must surface
        failures so the caller can decide. Use this only for non-critical
        background work (e.g. translation, summarization) where degradation
        is acceptable.
        """
        try:
            return await self.complete(model=primary_model, **kwargs)
        except (RetryError, httpx.HTTPError) as e:
            log.error(
                "llm.fallback",
                primary_model=primary_model,
                fallback_model=fallback_model,
                error_type=type(e).__name__,
                # Do not log str(e) — may contain request/response bodies.
            )
            return await self.complete(model=fallback_model, **kwargs)
        except Exception as e:
            # Anthropic / Google non-retryable provider errors (4xx other than
            # 429, schema errors, auth errors). Fall back loudly.
            if anthropic is not None and isinstance(
                e, (anthropic.APIStatusError, anthropic.APIError)
            ):
                log.error(
                    "llm.fallback",
                    primary_model=primary_model,
                    fallback_model=fallback_model,
                    error_type=type(e).__name__,
                    # Do not log str(e) — may contain request/response bodies.
                )
                return await self.complete(model=fallback_model, **kwargs)
            raise

    # ---- Anthropic adapter -------------------------------------------
    async def _call_anthropic(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str,
        system: str | None,
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        client = self._get_anthropic()
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if system is not None:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools

        resp = await client.messages.create(**kwargs)

        # Normalize response
        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for block in resp.content:
            btype = getattr(block, "type", None)
            if btype == "text":
                text_parts.append(getattr(block, "text", ""))
            elif btype == "tool_use":
                tool_calls.append(
                    {
                        "id": getattr(block, "id", ""),
                        "name": getattr(block, "name", ""),
                        "args": dict(getattr(block, "input", {}) or {}),
                    }
                )

        tokens_in = int(getattr(resp.usage, "input_tokens", 0))
        tokens_out = int(getattr(resp.usage, "output_tokens", 0))
        cost = _calc_cost_inr(model, tokens_in, tokens_out)

        return LLMResponse(
            text="".join(text_parts),
            tool_calls=tool_calls,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=0,  # filled by caller
            cost_inr=cost,
            model_used=model,
            raw=resp,
        )

    # ---- OpenAI adapter ----------------------------------------------
    async def _call_openai(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str,
        system: str | None,
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        """Call an OpenAI chat model, translating the orchestrator's
        Anthropic-native message + tool format to/from OpenAI's schema.

        Anthropic content blocks the orchestrator emits:
          - assistant: list of {type:"text"} and {type:"tool_use", id, name, input}
          - user (tool results): list of {type:"tool_result", tool_use_id, content}
        OpenAI equivalents:
          - assistant: {role, content, tool_calls:[{id, type:"function",
                        function:{name, arguments(json str)}}]}
          - tool result: {role:"tool", tool_call_id, content}
        """
        client = self._get_openai()
        oa_messages = _anthropic_messages_to_openai(messages, system)
        oa_tools = _anthropic_tools_to_openai(tools)

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": oa_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if oa_tools:
            kwargs["tools"] = oa_tools
            kwargs["tool_choice"] = "auto"

        resp = await client.chat.completions.create(**kwargs)

        choice = resp.choices[0]
        msg = choice.message
        text = msg.content or ""
        tool_calls: list[dict[str, Any]] = []
        for tc in msg.tool_calls or []:
            raw_args = tc.function.arguments or "{}"
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                args = {}
            tool_calls.append(
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "args": args if isinstance(args, dict) else {},
                }
            )

        usage = getattr(resp, "usage", None)
        tokens_in = int(getattr(usage, "prompt_tokens", 0) or 0)
        tokens_out = int(getattr(usage, "completion_tokens", 0) or 0)
        cost = _calc_cost_inr(model, tokens_in, tokens_out)

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=0,  # filled by caller
            cost_inr=cost,
            model_used=model,
            raw=resp,
        )

    # ---- Google adapter ----------------------------------------------
    async def _call_google(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str,
        system: str | None,
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        if genai_types is None:  # pragma: no cover - import guard
            raise RuntimeError("google-genai SDK is not installed.")
        client = self._get_google()

        # Convert Anthropic-shape messages -> Google contents.
        # Google uses role in {"user","model"} and ``parts=[{"text": ...}]``.
        contents: list[Any] = []
        for m in messages:
            role = "model" if m.get("role") == "assistant" else "user"
            content = m.get("content", "")
            parts: list[Any] = []
            if isinstance(content, str):
                parts.append(genai_types.Part.from_text(text=content))
            else:
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text":
                        parts.append(genai_types.Part.from_text(text=block.get("text", "")))
            contents.append(genai_types.Content(role=role, parts=parts))

        cfg_kwargs: dict[str, Any] = {
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
        if system is not None:
            cfg_kwargs["system_instruction"] = system
        google_tools = _anthropic_tools_to_google(tools)
        if google_tools is not None:
            cfg_kwargs["tools"] = google_tools

        config = genai_types.GenerateContentConfig(**cfg_kwargs)
        resp = await client.aio.models.generate_content(
            model=model,
            contents=contents,
            config=config,
        )

        # Normalize text + tool calls
        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        candidates = getattr(resp, "candidates", None) or []
        for cand in candidates:
            content_obj = getattr(cand, "content", None)
            if content_obj is None:
                continue
            for part in getattr(content_obj, "parts", None) or []:
                ptext = getattr(part, "text", None)
                if ptext:
                    text_parts.append(ptext)
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    args = getattr(fc, "args", None) or {}
                    tool_calls.append(
                        {
                            "id": getattr(fc, "id", "") or f"call_{uuid.uuid4().hex[:12]}",
                            "name": getattr(fc, "name", ""),
                            "args": dict(args),
                        }
                    )

        usage = getattr(resp, "usage_metadata", None)
        tokens_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tokens_out = int(getattr(usage, "candidates_token_count", 0) or 0)
        cost = _calc_cost_inr(model, tokens_in, tokens_out)

        return LLMResponse(
            text="".join(text_parts),
            tool_calls=tool_calls,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=0,  # filled by caller
            cost_inr=cost,
            model_used=model,
            raw=resp,
        )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------
def make_llm_client(
    anthropic_key: str | None = None,
    google_key: str | None = None,
    openai_key: str | None = None,
    timeout_s: float = 60.0,
) -> LLMClient:
    """Construct a real LLMClient. Keys default to env vars on first call."""
    return LLMClient(
        anthropic_key=anthropic_key,
        google_key=google_key,
        openai_key=openai_key,
        timeout_s=timeout_s,
    )


# ---------------------------------------------------------------------------
# Fake client for unit tests
# ---------------------------------------------------------------------------
class FakeLLMClient(LLMClient):
    """In-memory LLM client that returns canned responses.

    Use in tests of the orchestrator and tools. Two modes:

    1. ``script`` — a list of ``LLMResponse`` consumed in order. Raises
       ``IndexError`` when exhausted to make over-calls visible.
    2. ``default`` — a fallback response returned when the script is empty
       or exhausted (if ``allow_default_after_script=True``).

    Records every call into ``calls`` for assertions.
    """

    def __init__(
        self,
        script: list[LLMResponse] | None = None,
        default: LLMResponse | None = None,
        allow_default_after_script: bool = False,
    ) -> None:
        super().__init__()
        self._script: list[LLMResponse] = list(script or [])
        self._default: LLMResponse | None = default
        self._allow_default_after_script = allow_default_after_script
        self.calls: list[dict[str, Any]] = []

    @staticmethod
    def canned(
        text: str = "",
        tool_calls: list[dict[str, Any]] | None = None,
        model: str = "fake-model",
        tokens_in: int = 0,
        tokens_out: int = 0,
    ) -> LLMResponse:
        """Convenience builder for a canned LLMResponse."""
        return LLMResponse(
            text=text,
            tool_calls=tool_calls or [],
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=0,
            cost_inr=Decimal("0"),
            model_used=model,
            raw=None,
        )

    async def complete(
        self,
        messages: list[dict[str, Any]],
        model: str,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        self.calls.append(
            {
                "model": model,
                "messages": messages,
                "system": system,
                "tools": tools,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        )
        if self._script:
            resp = self._script.pop(0)
        elif self._default is not None:
            resp = self._default
        else:
            raise IndexError(
                "FakeLLMClient script exhausted and no default response set."
            )
        # Make sure model_used reflects what the caller asked for unless
        # the canned response explicitly overrode it.
        if resp.model_used == "fake-model":
            resp = LLMResponse(
                text=resp.text,
                tool_calls=resp.tool_calls,
                tokens_in=resp.tokens_in,
                tokens_out=resp.tokens_out,
                latency_ms=resp.latency_ms,
                cost_inr=resp.cost_inr,
                model_used=model,
                raw=resp.raw,
            )
        return resp
