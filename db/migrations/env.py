"""Alembic environment for JanMitra — async (asyncpg) configuration.

The DATABASE_URL environment variable is the source of truth for the database
connection. The placeholder in alembic.ini is intentionally not used.

target_metadata is None on purpose: the initial migration applies
janmitra_schema.sql verbatim (it is the canonical data model — see CLAUDE.md
section 2). We do not use Alembic's autogenerate feature; future migrations
will be hand-authored to keep the SQL file as the single source of truth.
"""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# Load .env from repo root on local dev. In production/Docker the env vars
# come from the container environment and load_dotenv is a no-op (override=False).
load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

# Alembic Config object — gives access to .ini values.
config = context.config

# Configure Python logging from the .ini file (loggers/handlers/formatters).
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _get_database_url() -> str:
    """Resolve DATABASE_URL from env, coercing to an asyncpg driver URL.

    Accepts ``postgresql://`` or ``postgres://`` (common shorthand) and
    rewrites them to ``postgresql+asyncpg://`` so the async engine works.
    """

    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Alembic needs it to connect; the value "
            "in alembic.ini is a placeholder and is intentionally ignored."
        )

    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    return url


# We don't use autogenerate — the schema is applied verbatim from SQL.
target_metadata = None


def run_migrations_offline() -> None:
    """Emit SQL to stdout/script without connecting to a database."""

    url = _get_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Build an async engine and run migrations against it."""

    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = _get_database_url()

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Entry point for ``alembic upgrade`` — drives the async runner."""

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
