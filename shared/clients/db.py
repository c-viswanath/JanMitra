"""Database settings, async engine/session factory, and health check helpers.

Centralises configuration loaded from environment / .env files via
pydantic-settings and exposes the small surface area the rest of the
codebase needs for Postgres connectivity.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables / .env.

    Field names are lower-cased counterparts of the environment variables
    documented in the project conventions.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core infra
    database_url: str
    redis_url: str

    # Secrets / API keys
    janmitra_pii_key: SecretStr
    anthropic_api_key: SecretStr | None = None
    google_api_key: SecretStr | None = None

    # Logging
    log_level: str = "INFO"

    # Local model / embedding stack
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    embedding_model: str = "intfloat/multilingual-e5-large"

    # Service URLs (local defaults)
    social_registry_url: str = "http://localhost:8001"
    scheme_url: str = "http://localhost:8002"
    grievance_url: str = "http://localhost:8003"
    orchestrator_url: str = "http://localhost:8000"

    # Environment tag (local / staging / prod)
    env: str = "local"

    # Langfuse (optional)
    langfuse_host: str | None = None
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None

    # MinIO / object storage (optional)
    minio_endpoint: str | None = None
    minio_access_key: SecretStr | None = None
    minio_secret_key: SecretStr | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached :class:`Settings` instance."""

    return Settings()


def make_engine(database_url: str | None = None) -> AsyncEngine:
    """Create an :class:`AsyncEngine` with project-standard pool settings."""

    settings = get_settings()
    url = database_url if database_url is not None else settings.database_url
    echo = settings.log_level.upper() == "DEBUG"
    return create_async_engine(
        url,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
        echo=echo,
    )


def make_session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Return an :class:`async_sessionmaker` bound to ``engine``."""

    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )


@asynccontextmanager
async def session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Yield an :class:`AsyncSession`, commit on success, rollback on error."""

    session = factory()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def healthcheck(engine: AsyncEngine) -> bool:
    """Return True if ``SELECT 1`` succeeds on ``engine``."""

    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            value = result.scalar_one()
            return bool(value == 1)
    except Exception:
        return False
