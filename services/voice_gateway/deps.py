"""Dependency injection for voice-gateway service."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from shared.clients.db import make_session_factory
from shared.clients.exotel import ExotelClient


async def get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    factory = make_session_factory(request.app.state.engine)
    async with factory() as session:
        yield session


def get_session_factory(
    request: Request,
) -> async_sessionmaker[AsyncSession]:
    """Return a sessionmaker the tracer can open independent sessions on.

    Each tracer write opens a fresh session + commits, so it cannot
    interact with the request-scoped session's outer transaction.
    """
    factory: async_sessionmaker[AsyncSession] = make_session_factory(
        request.app.state.engine
    )
    return factory


def get_redis(request: Request) -> Redis:  # type: ignore[type-arg]
    """Return the Redis client stored on app.state by the lifespan."""
    redis: Redis = request.app.state.redis  # type: ignore[type-arg]
    return redis


def get_exotel(request: Request) -> ExotelClient:
    """Return the ExotelClient stored on app.state by the lifespan."""
    client: ExotelClient = request.app.state.exotel_client  # explicit cast avoids no-any-return
    return client


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SessionFactoryDep = Annotated[
    async_sessionmaker[AsyncSession], Depends(get_session_factory)
]
RedisDep = Annotated[Redis, Depends(get_redis)]
ExotelDep = Annotated[ExotelClient, Depends(get_exotel)]
