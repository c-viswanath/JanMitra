"""Redis-backed conversation state store for the JanMitra orchestrator.

Key format : ``janmitra:conv:{conversation_id}``
Serialisation: JSON with Decimal serialised as string; on load, ``cost_inr``
               is restored as ``Decimal``.
TTL         : applied on every save so an idle conversation expires cleanly.
"""
from __future__ import annotations

import json
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from redis.asyncio import Redis

# AgentState is defined in .graph; import it at runtime to avoid the circular
# import that would arise if graph.py imported state_store.py and vice-versa.
# The TYPE_CHECKING guard lets mypy resolve the annotation without a runtime
# import cycle.

if TYPE_CHECKING:
    from .graph import AgentState

_KEY_PREFIX = "janmitra:conv:"


def _key(conversation_id: str) -> str:
    return f"{_KEY_PREFIX}{conversation_id}"


def _default_serialiser(obj: object) -> str:
    """JSON serialiser fallback — converts Decimal (and anything else) to str."""
    if isinstance(obj, Decimal):
        return str(obj)
    return str(obj)


class RedisStateStore:
    """Persist and retrieve ``AgentState`` dicts in Redis.

    Each state is stored as a UTF-8 JSON string under a TTL so that
    abandoned conversations do not accumulate indefinitely.
    """

    def __init__(self, redis: Redis, ttl_seconds: int = 86_400) -> None:  # type: ignore[type-arg]
        self._redis = redis
        self._ttl = ttl_seconds

    async def load(self, conversation_id: str) -> AgentState | None:
        """Return the stored state, or ``None`` if the key does not exist."""
        raw = await self._redis.get(_key(conversation_id))
        if raw is None:
            return None
        data: dict[str, Any] = json.loads(raw)
        # Import here to avoid a module-level circular dependency.
        from .graph import AgentState

        # Build explicitly so mypy can verify TypedDict field types.
        return AgentState(
            messages=list(data["messages"]),
            conversation_id=str(data["conversation_id"]),
            tokens_in=int(data["tokens_in"]),
            tokens_out=int(data["tokens_out"]),
            cost_inr=Decimal(str(data["cost_inr"])),
            turn_count=int(data.get("turn_count", 0)),
            language=str(data.get("language", "en")),
            handoff=bool(data.get("handoff", False)),
        )

    async def save(self, state: AgentState) -> None:
        """Serialise and store ``state``, refreshing the TTL."""
        payload = json.dumps(dict(state), default=_default_serialiser)
        await self._redis.set(_key(state["conversation_id"]), payload, ex=self._ttl)

    async def delete(self, conversation_id: str) -> None:
        """Remove the state key (e.g. after a conversation is closed)."""
        await self._redis.delete(_key(conversation_id))
