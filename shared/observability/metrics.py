"""Prometheus metrics + ASGI exporter for JanMitra services.

All metrics share the ``janmitra_`` prefix so they namespace cleanly in
Prometheus / Grafana. Counters and histograms are module-level so that
importing the module twice (e.g. test reloads) still produces a single
registry entry per metric name.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    Counter,
    Histogram,
    generate_latest,
)

# --- Counters / histograms ---------------------------------------------------

pii_decrypt_total: Counter = Counter(
    "janmitra_pii_decrypt_total",
    "Decryptions of PII fields",
    ["purpose", "table", "status"],
)

consent_check_total: Counter = Counter(
    "janmitra_consent_check_total",
    "Consent checks performed",
    ["purpose", "granted"],
)

http_request_duration: Histogram = Histogram(
    "janmitra_http_request_duration_seconds",
    "HTTP request duration",
    ["service", "route", "status"],
)

llm_calls_total: Counter = Counter(
    "janmitra_llm_calls_total",
    "LLM calls by model",
    ["model", "status"],
)

llm_cost_inr_total: Counter = Counter(
    "janmitra_llm_cost_inr_total",
    "Cumulative LLM cost in INR",
    ["model"],
)

llm_tokens_total: Counter = Counter(
    "janmitra_llm_tokens_total",
    "Cumulative LLM tokens",
    ["model", "direction"],  # direction in/out
)

tool_calls_total: Counter = Counter(
    "janmitra_tool_calls_total",
    "Tool calls by name",
    ["tool", "status"],
)

tool_latency_ms: Histogram = Histogram(
    "janmitra_tool_latency_ms",
    "Tool call latency",
    ["tool"],
)


# --- ASGI exporter -----------------------------------------------------------


def metrics_app() -> Callable[..., Awaitable[None]]:
    """Return a minimal ASGI app that serves the Prometheus exposition.

    Mount with e.g. ``app.mount("/metrics", metrics_app())`` on a FastAPI
    application. Kept dependency-free so it can be reused outside FastAPI
    too.
    """

    async def app(scope: dict[str, Any], receive: Callable[..., Awaitable[Any]], send: Callable[..., Awaitable[Any]]) -> None:
        if scope.get("type") != "http":
            raise RuntimeError("metrics_app only supports HTTP scope")
        payload = generate_latest(REGISTRY)
        headers = [
            (b"content-type", CONTENT_TYPE_LATEST.encode("latin-1")),
            (b"content-length", str(len(payload)).encode("latin-1")),
        ]
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": headers,
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": payload,
                "more_body": False,
            }
        )

    return app
