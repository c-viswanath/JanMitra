"""Async HTTP retry helper for JanMitra cross-service calls.

Usage::

    from shared.clients.http_retry import fetch_with_retry

    async with httpx.AsyncClient() as client:
        resp = await fetch_with_retry(client, "POST", url, json=payload)
        resp.raise_for_status()   # caller decides whether to raise

Retry policy
------------
- Up to ``max_attempts`` total attempts (default 3).
- Retries on: httpx.ConnectError, ReadTimeout, retriable HTTP status codes
  (default 500/502/503/504).
- Does NOT retry on 4xx — those are caller bugs; retrying would be wrong.
- Backoff: base_delay * 2^attempt  + uniform jitter in [0, base_delay).
  e.g. attempt 0 → ~0.5 s, attempt 1 → ~1 s, attempt 2 → ~2 s.
- Each retry attempt is logged at WARNING level via structlog; the method,
  URL, attempt index, and exception type are included. Request/response
  bodies are never logged.
"""

from __future__ import annotations

import random
from typing import Any

import httpx
import structlog

log = structlog.get_logger(__name__)

_DEFAULT_RETRIABLE: tuple[int, ...] = (500, 502, 503, 504)


async def fetch_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    max_attempts: int = 3,
    base_delay: float = 0.5,
    retriable_status_codes: tuple[int, ...] = _DEFAULT_RETRIABLE,
    **kw: Any,
) -> httpx.Response:
    """Send an HTTP request, retrying on transient failures.

    Parameters
    ----------
    client:
        Shared httpx.AsyncClient (the caller manages its lifetime).
    method:
        HTTP method string, e.g. "GET", "POST".
    url:
        Full URL to request.
    max_attempts:
        Maximum total attempts including the first.  Must be >= 1.
    base_delay:
        Base delay in seconds.  Actual delay = base_delay * 2^attempt + jitter,
        where jitter is uniform in [0, base_delay).
    retriable_status_codes:
        HTTP status codes that warrant a retry.  4xx codes are never retried.
    **kw:
        Extra kwargs forwarded to ``client.request()`` (json=, content=,
        headers=, params=, timeout=, etc.).

    Returns
    -------
    httpx.Response
        The successful (or last-attempt) response.  Callers invoke
        ``raise_for_status()`` themselves if they want to treat 4xx/5xx
        as exceptions.

    Notes
    -----
    - The function does NOT call ``raise_for_status()`` internally; it
      returns the response as-is after exhausting attempts, so callers
      can inspect the body before deciding to raise.
    - Never logs request/response bodies (may contain PII per CLAUDE.md §2).
    """
    last_exc: Exception | None = None
    last_resp: httpx.Response | None = None

    for attempt in range(max_attempts):
        last_exc = None
        last_resp = None
        try:
            resp = await client.request(method, url, **kw)
            last_resp = resp

            # Non-retriable statuses (4xx non-429) — return immediately
            if resp.status_code < 500 and resp.status_code not in retriable_status_codes:
                return resp

            # Retriable status code
            if resp.status_code in retriable_status_codes:
                if attempt < max_attempts - 1:
                    delay = base_delay * (2**attempt) + random.uniform(0, base_delay)
                    log.warning(
                        "http_retry.retry",
                        method=method,
                        url=url,
                        status_code=resp.status_code,
                        attempt=attempt + 1,
                        max_attempts=max_attempts,
                        delay_s=round(delay, 3),
                    )
                    await _async_sleep(delay)
                    continue
                # Final attempt — return whatever we got
                return resp

            # 2xx / 3xx success
            return resp

        except (httpx.ConnectError, httpx.ReadTimeout) as exc:
            last_exc = exc
            if attempt < max_attempts - 1:
                delay = base_delay * (2**attempt) + random.uniform(0, base_delay)
                log.warning(
                    "http_retry.retry",
                    method=method,
                    url=url,
                    error_type=type(exc).__name__,
                    attempt=attempt + 1,
                    max_attempts=max_attempts,
                    delay_s=round(delay, 3),
                )
                await _async_sleep(delay)
            else:
                log.error(
                    "http_retry.exhausted",
                    method=method,
                    url=url,
                    error_type=type(exc).__name__,
                    attempts=max_attempts,
                )
                raise

    # If we exhausted attempts on retriable status codes, return the last response.
    if last_resp is not None:
        return last_resp
    if last_exc is not None:
        raise last_exc
    # Unreachable — loop always executes at least once.
    raise RuntimeError("fetch_with_retry: no attempts were made")  # pragma: no cover


async def _async_sleep(seconds: float) -> None:
    """Async sleep wrapper (extracted for test patching)."""
    import asyncio
    await asyncio.sleep(seconds)
