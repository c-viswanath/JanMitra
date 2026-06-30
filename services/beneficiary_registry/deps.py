"""Dependency injection for beneficiary-registry-service."""
from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Request
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from shared.clients.db import make_session_factory


async def get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    factory = make_session_factory(request.app.state.engine)
    async with factory() as session:
        yield session


def get_pii_key(request: Request) -> SecretStr:
    return request.app.state.pii_key  # type: ignore[no-any-return]


SessionDep = Annotated[AsyncSession, Depends(get_session)]
PiiKeyDep = Annotated[SecretStr, Depends(get_pii_key)]
