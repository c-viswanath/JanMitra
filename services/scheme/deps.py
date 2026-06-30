"""Dependency injection for scheme-service."""
from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from shared.clients.db import make_session_factory


async def get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    factory = make_session_factory(request.app.state.engine)
    async with factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
