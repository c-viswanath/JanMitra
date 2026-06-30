"""Core auth-service logic: OTP generation/verification + JWT lifecycle.

Security invariants:
  - OTPs are stored as SHA-256 hex digests ONLY. The plaintext never touches
    the DB or any log line.
  - JWT claims carry officer_id/email/role/district/block/department_id only.
    phone_e164 is NEVER included (PII).
  - Log lines include otp_id + officer_id, never the OTP plaintext.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from jose import JWTError, jwt
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# JWT configuration
# ---------------------------------------------------------------------------

_JWT_ALGORITHM = "HS256"
_JWT_EXPIRY_SECONDS = 86_400  # 24 hours


def _jwt_secret() -> str:
    secret = os.environ.get("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET environment variable is required but not set")
    return secret


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hash_otp(code: str) -> str:
    """Return the SHA-256 hex digest of a 6-digit OTP code."""
    return hashlib.sha256(code.encode()).hexdigest()


def _generate_otp() -> str:
    """Return a cryptographically random 6-digit numeric OTP."""
    return str(secrets.randbelow(1_000_000)).zfill(6)


# ---------------------------------------------------------------------------
# DB operations
# ---------------------------------------------------------------------------


async def get_officer_by_email(session: AsyncSession, email: str) -> dict[str, Any] | None:
    """Return officer row as dict or None if not found / inactive."""
    result = await session.execute(
        text(
            "SELECT officer_id, email, name, role, district, block, "
            "department_id, active, last_login_at "
            "FROM officers WHERE email = :email"
        ),
        {"email": email},
    )
    row = result.mappings().first()
    if row is None:
        return None
    data: dict[str, Any] = dict(row)
    if not data.get("active", False):
        return None
    return data


async def create_otp(
    session: AsyncSession,
    officer_id: uuid.UUID,
    *,
    ttl_seconds: int = 600,
) -> tuple[uuid.UUID, str]:
    """Insert a new OTP row. Returns (otp_id, plaintext_code).

    The plaintext_code is returned ONLY to be sent to the officer via SMS.
    It must NOT be logged. Only otp_id is safe to log.
    """
    code = _generate_otp()
    code_hash = _hash_otp(code)
    otp_id = uuid.uuid4()
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)

    await session.execute(
        text(
            "INSERT INTO officer_otps (otp_id, officer_id, code_hash, expires_at) "
            "VALUES (:otp_id, :officer_id, :code_hash, :expires_at)"
        ),
        {
            "otp_id": str(otp_id),
            "officer_id": str(officer_id),
            "code_hash": code_hash,
            "expires_at": expires_at,
        },
    )
    await session.commit()

    log.info("auth.otp.created", otp_id=str(otp_id), officer_id=str(officer_id))
    return otp_id, code


async def verify_otp(
    session: AsyncSession,
    officer_id: uuid.UUID,
    code: str,
) -> bool:
    """Check if the most recent unused non-expired OTP matches code.

    Marks OTP used_at on success. Returns True on valid, False otherwise.
    """
    now = datetime.now(UTC)
    code_hash = _hash_otp(code)

    result = await session.execute(
        text(
            "SELECT otp_id, expires_at "
            "FROM officer_otps "
            "WHERE officer_id = :officer_id "
            "  AND code_hash = :code_hash "
            "  AND used_at IS NULL "
            "  AND expires_at > :now "
            "ORDER BY created_at DESC "
            "LIMIT 1"
        ),
        {
            "officer_id": str(officer_id),
            "code_hash": code_hash,
            "now": now,
        },
    )
    row = result.mappings().first()
    if row is None:
        return False

    otp_id = row["otp_id"]
    await session.execute(
        text("UPDATE officer_otps SET used_at = :now WHERE otp_id = :otp_id"),
        {"now": now, "otp_id": str(otp_id)},
    )
    await session.commit()
    log.info("auth.otp.used", otp_id=str(otp_id), officer_id=str(officer_id))
    return True


async def update_last_login(session: AsyncSession, officer_id: uuid.UUID) -> None:
    """Update officers.last_login_at to now()."""
    await session.execute(
        text("UPDATE officers SET last_login_at = :now WHERE officer_id = :officer_id"),
        {"now": datetime.now(UTC), "officer_id": str(officer_id)},
    )
    await session.commit()


# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------


def issue_jwt(officer: dict[str, Any]) -> str:
    """Issue a signed HS256 JWT with 24h expiry.

    Claims: sub, email, name, role, district, block, department_id, jti, iat, exp.
    phone_e164 is deliberately excluded — it is PII.
    """
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(officer["officer_id"]),
        "email": officer["email"],
        "name": officer.get("name", ""),
        "role": officer["role"],
        "district": officer.get("district"),
        "block": officer.get("block"),
        "department_id": officer.get("department_id"),
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=_JWT_EXPIRY_SECONDS)).timestamp()),
    }
    encoded: str = jwt.encode(payload, _jwt_secret(), algorithm=_JWT_ALGORITHM)
    return encoded


def verify_jwt(token: str) -> dict[str, Any]:
    """Decode and validate a JWT. Raises JWTError on failure."""
    return dict(
        jwt.decode(
            token,
            _jwt_secret(),
            algorithms=[_JWT_ALGORITHM],
        )
    )


# ---------------------------------------------------------------------------
# Re-export JWTError so router can catch it without importing jose
# ---------------------------------------------------------------------------

__all__ = [
    "JWTError",
    "create_otp",
    "get_officer_by_email",
    "issue_jwt",
    "update_last_login",
    "verify_jwt",
    "verify_otp",
]
