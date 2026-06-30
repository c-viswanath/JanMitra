"""Dependency injection for asr-tts-service."""
from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from shared.clients.bhashini import BhashiniClient
from shared.clients.db import make_session_factory


async def get_bhashini(request: Request) -> BhashiniClient:
    """Return the BhashiniClient attached to app.state at startup."""
    return request.app.state.bhashini  # type: ignore[no-any-return]


BhashiniDep = Annotated[BhashiniClient, Depends(get_bhashini)]


async def get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    factory = make_session_factory(request.app.state.engine)
    async with factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
