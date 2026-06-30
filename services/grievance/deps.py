"""Dependency injection for grievance-service."""
from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from shared.clients.db import make_session_factory


async def get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    factory = make_session_factory(request.app.state.engine)
    async with factory() as session:
        yield session


def get_redis(request: Request) -> Redis:  # type: ignore[type-arg]
    return request.app.state.redis  # type: ignore[no-any-return]


SessionDep = Annotated[AsyncSession, Depends(get_session)]
RedisDep = Annotated[Redis, Depends(get_redis)]
