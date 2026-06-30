"""Exportable JWT middleware for other services.

Usage in any service:
    from services.auth.middleware import get_current_officer, OfficerClaims

    @router.get("/my-endpoint")
    async def my_endpoint(officer: OfficerClaims = Depends(get_current_officer)):
        print(officer.officer_id, officer.role)

The dependency reads the Bearer token from the Authorization header,
validates it with HS256 using JWT_SECRET, and checks the Redis blocklist
for revoked tokens (set by /auth/logout).
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from pydantic import BaseModel
from redis.asyncio import Redis

from .service import verify_jwt

_bearer = HTTPBearer(auto_error=False)


class OfficerClaims(BaseModel):
    """Decoded JWT claims for an authenticated officer."""

    officer_id: str
    email: str
    name: str = ""
    role: str
    district: str | None = None
    block: str | None = None
    department_id: str | None = None
    jti: str | None = None

    @classmethod
    def from_claims(cls, claims: dict[str, Any]) -> OfficerClaims:
        return cls(
            officer_id=claims["sub"],
            email=claims["email"],
            name=claims.get("name", ""),
            role=claims["role"],
            district=claims.get("district"),
            block=claims.get("block"),
            department_id=claims.get("department_id"),
            jti=claims.get("jti"),
        )


def _get_redis_optional(request: Request) -> Redis | None:  # type: ignore[type-arg]
    """Return app.state.redis if available, else None (for services without Redis)."""
    return getattr(request.app.state, "redis", None)


async def get_current_officer(
    credentials: HTTPAuthorizationCredentials | None = Security(_bearer),  # noqa: B008
    redis: Redis | None = Depends(_get_redis_optional),  # type: ignore[type-arg]  # noqa: B008
) -> OfficerClaims:
    """FastAPI dependency: decode Bearer JWT, check Redis blocklist, return OfficerClaims.

    Raises HTTP 401 on missing/invalid/expired/revoked token.
    """
    if credentials is None:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = verify_jwt(credentials.credentials)
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="invalid token") from exc

    jti: str | None = claims.get("jti")
    if jti and redis is not None:
        revoked: str | None = await redis.get(f"auth:blocklist:{jti}")
        if revoked is not None:
            raise HTTPException(status_code=401, detail="token revoked")

    return OfficerClaims.from_claims(claims)


__all__ = ["OfficerClaims", "get_current_officer"]
