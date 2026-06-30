"""Thin async Redis client factory + health check."""

from __future__ import annotations

from redis.asyncio import Redis

from shared.clients.db import get_settings


def make_redis(url: str | None = None) -> Redis:  # type: ignore[type-arg]
    """Construct an async Redis client.

    Defaults to ``settings.redis_url``. ``decode_responses=True`` keeps
    callers in str-land so logs and JSON payloads do not need a manual
    ``.decode("utf-8")`` everywhere.
    """

    settings = get_settings()
    target = url if url is not None else settings.redis_url
    return Redis.from_url(target, decode_responses=True)


async def redis_healthcheck(client: Redis) -> bool:  # type: ignore[type-arg]
    """Return True if a PING succeeds on ``client``."""

    try:
        pong = await client.ping()
        return bool(pong)
    except Exception:
        return False
