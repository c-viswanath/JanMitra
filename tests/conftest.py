"""Shared pytest fixtures for JanMitra.

Uses testcontainers to spin up a real Postgres 15 (pgvector image) for
every test session. All fixtures are async-compatible via pytest-asyncio
in auto mode.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from testcontainers.postgres import PostgresContainer

# ---------------------------------------------------------------------------
# Session-scoped Postgres container
# ---------------------------------------------------------------------------

POSTGRES_IMAGE = "pgvector/pgvector:pg15"


@pytest.fixture(scope="session")
def pg_container():
    """Start a Postgres container once per test session."""
    with PostgresContainer(
        image=POSTGRES_IMAGE,
        username="janmitra",
        password="janmitra_test",
        dbname="janmitra_test",
    ) as container:
        yield container


@pytest.fixture(scope="session")
def db_url(pg_container: PostgresContainer) -> str:
    return pg_container.get_connection_url().replace(
        "postgresql+psycopg2", "postgresql+asyncpg"
    )


@pytest_asyncio.fixture(scope="session")
async def engine(db_url: str):
    """Async SQLAlchemy engine connected to the test container."""
    eng = create_async_engine(db_url, echo=False)

    # Enable extensions and apply schema
    async with eng.begin() as conn:
        await conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

    # Apply schema via Alembic migration (runs upgrade head)
    import os
    import subprocess
    import sys

    env = dict(os.environ)
    env["DATABASE_URL"] = db_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "db/alembic.ini", "upgrade", "head"],
        capture_output=True,
        text=True,
        env=env,
        cwd="/Users/viswanath/Desktop/ALL/JanMitra",
    )
    assert result.returncode == 0, f"Alembic failed:\n{result.stderr}"

    yield eng
    await eng.dispose()


@pytest_asyncio.fixture(scope="session")
async def session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def session(session_factory) -> AsyncIterator[AsyncSession]:
    """Function-scoped DB session; rolls back after each test."""
    async with session_factory() as s:
        txn = await s.begin()
        try:
            yield s
        finally:
            await txn.rollback()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

TEST_PII_KEY = "test-pii-key-32chars-padding-here"


def make_citizen_id() -> uuid.UUID:
    return uuid.uuid4()
