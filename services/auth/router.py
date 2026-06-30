"""API routes for auth-service (port 8010).

Endpoints:
  POST /auth/login/request  — issue an OTP (rate-limited; no enumeration)
  POST /auth/login/verify   — verify OTP, return JWT
  POST /auth/login/demo     — skip OTP for localhost demo (JANMITRA_AUTH_DEMO_MODE=1 only)
  GET  /auth/me             — decode Bearer token, return officer claims
  POST /auth/logout         — revoke JWT jti via Redis blocklist
"""

from __future__ import annotations

import hashlib
import os
import uuid
from typing import Annotated, Any

import httpx
import structlog
from fastapi import APIRouter, Depends, HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from pydantic import BaseModel

from .deps import RedisDep, SessionDep
from .middleware import OfficerClaims, get_current_officer
from .service import (
    create_otp,
    get_officer_by_email,
    issue_jwt,
    update_last_login,
    verify_jwt,
    verify_otp,
)

OfficerDep = Annotated[OfficerClaims, Depends(get_current_officer)]

log = structlog.get_logger(__name__)

router = APIRouter()

# ---------------------------------------------------------------------------
# Demo-mode startup warning
# ---------------------------------------------------------------------------

if os.environ.get("JANMITRA_AUTH_DEMO_MODE") == "1":
    log.warning(
        "auth.demo_bypass_enabled",
        message="JANMITRA_AUTH_DEMO_MODE=1 — OTP bypass active. DO NOT USE IN PRODUCTION.",
    )

_bearer = HTTPBearer(auto_error=False)

# ---------------------------------------------------------------------------
# Rate-limit constants
# ---------------------------------------------------------------------------

_OTP_RATE_KEY_PREFIX = "auth:otp_rate:"
_OTP_RATE_WINDOW = 3600  # 1 hour
_OTP_RATE_MAX = 3

# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class LoginRequestBody(BaseModel):
    email: str


class LoginRequestResponse(BaseModel):
    sent: bool
    expires_in_seconds: int


class LoginVerifyBody(BaseModel):
    email: str
    code: str


class OfficerPublic(BaseModel):
    officer_id: str
    email: str
    name: str
    role: str
    district: str | None
    block: str | None
    department_id: str | None


class LoginVerifyResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    officer: OfficerPublic


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _send_otp_via_notification(
    officer: dict[str, Any],
    otp_code: str,
    otp_id: uuid.UUID,
) -> None:
    """Fire-and-forget POST to notification service stub.

    Uses officer_id (not phone) as citizen_id so we stay within the
    notification service's existing API shape. The notification service
    is a stub for Phase 5 — it just logs to its ring buffer.
    The OTP code is passed in vars; only keys are logged by that service.
    """
    payload = {
        "channel": "sms",
        "citizen_id": str(officer["officer_id"]),
        "template_key": "officer_login_otp",
        "vars": {"otp": otp_code},
    }
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.post("http://localhost:8006/notifications/send", json=payload)
            resp.raise_for_status()
    except Exception:
        # Best-effort. If notification service is down we still issue the OTP.
        log.warning("auth.otp.notify_failed", otp_id=str(otp_id))


# ---------------------------------------------------------------------------
# POST /auth/login/request
# ---------------------------------------------------------------------------


@router.post(
    "/auth/login/request",
    response_model=LoginRequestResponse,
    summary="Request an OTP for officer login",
)
async def login_request(
    body: LoginRequestBody,
    session: SessionDep,
    redis: RedisDep,  # type: ignore[type-arg]
) -> LoginRequestResponse:
    """Issue a 6-digit OTP for the given email.

    Always returns 200 with sent=True regardless of whether the email
    is known — prevents account enumeration.

    Rate-limited to 3 requests per email per hour via Redis SETEX.
    """
    # Rate-limit check
    rate_key = f"{_OTP_RATE_KEY_PREFIX}{body.email}"
    count_str: str | None = await redis.get(rate_key)
    count = int(count_str) if count_str else 0
    if count >= _OTP_RATE_MAX:
        # Still return 200 to avoid timing-based enumeration, but don't send.
        log.warning(
            "auth.otp.rate_limited",
            email_hash=hashlib.sha256(body.email.encode("utf-8")).hexdigest()[:16],
        )
        return LoginRequestResponse(sent=True, expires_in_seconds=600)

    # Increment rate counter
    pipe = redis.pipeline()
    await pipe.incr(rate_key)
    await pipe.expire(rate_key, _OTP_RATE_WINDOW)
    await pipe.execute()

    # Look up officer — silently skip if not found
    officer = await get_officer_by_email(session, body.email)
    if officer is None:
        # No officer found — return success anyway (no enumeration)
        return LoginRequestResponse(sent=True, expires_in_seconds=600)

    officer_id: uuid.UUID = uuid.UUID(str(officer["officer_id"]))
    otp_id, otp_code = await create_otp(session, officer_id, ttl_seconds=600)

    # Send OTP via notification service (best-effort, non-blocking).
    # Store task reference to satisfy RUF006; result is intentionally ignored.
    import asyncio

    _task = asyncio.create_task(  # noqa: RUF006
        _send_otp_via_notification(officer, otp_code, otp_id)
    )

    return LoginRequestResponse(sent=True, expires_in_seconds=600)


# ---------------------------------------------------------------------------
# POST /auth/login/verify
# ---------------------------------------------------------------------------


@router.post(
    "/auth/login/verify",
    response_model=LoginVerifyResponse,
    summary="Verify OTP and receive a JWT",
)
async def login_verify(
    body: LoginVerifyBody,
    session: SessionDep,
) -> LoginVerifyResponse:
    """Verify the 6-digit OTP and issue a 24h JWT on success.

    Returns 401 on bad/expired code or unknown email.
    """
    officer = await get_officer_by_email(session, body.email)
    if officer is None:
        raise HTTPException(status_code=401, detail="invalid credentials")

    officer_id = uuid.UUID(str(officer["officer_id"]))
    valid = await verify_otp(session, officer_id, body.code)
    if not valid:
        raise HTTPException(status_code=401, detail="invalid or expired OTP")

    await update_last_login(session, officer_id)

    # Re-fetch to get updated last_login_at
    officer = await get_officer_by_email(session, body.email) or officer

    token = issue_jwt(officer)

    return LoginVerifyResponse(
        access_token=token,
        token_type="bearer",
        expires_in=86400,
        officer=OfficerPublic(
            officer_id=str(officer["officer_id"]),
            email=officer["email"],
            name=officer["name"],
            role=officer["role"],
            district=officer.get("district"),
            block=officer.get("block"),
            department_id=officer.get("department_id"),
        ),
    )


# ---------------------------------------------------------------------------
# GET /auth/me
# ---------------------------------------------------------------------------


@router.get(
    "/auth/me",
    response_model=OfficerPublic,
    summary="Return claims for the current JWT",
)
async def auth_me(officer: OfficerDep) -> OfficerPublic:
    return OfficerPublic(
        officer_id=officer.officer_id,
        email=officer.email,
        name=officer.name,
        role=officer.role,
        district=officer.district,
        block=officer.block,
        department_id=officer.department_id,
    )


# ---------------------------------------------------------------------------
# POST /auth/login/demo
# ---------------------------------------------------------------------------


@router.post(
    "/auth/login/demo",
    response_model=LoginVerifyResponse,
    summary="Demo login — skips OTP (JANMITRA_AUTH_DEMO_MODE=1 only)",
)
async def login_demo(
    body: LoginRequestBody,
    session: SessionDep,
) -> LoginVerifyResponse:
    """Issue a JWT immediately, without an OTP round-trip.

    Gated behind JANMITRA_AUTH_DEMO_MODE=1.  Returns 404 when disabled so
    the endpoint is effectively invisible in production.  Intended for
    localhost laptop demos only.
    """
    if os.environ.get("JANMITRA_AUTH_DEMO_MODE") != "1":
        raise HTTPException(status_code=404, detail="demo mode disabled")

    officer = await get_officer_by_email(session, body.email)
    if officer is None:
        raise HTTPException(status_code=404, detail="officer not found")

    officer_id = uuid.UUID(str(officer["officer_id"]))
    await update_last_login(session, officer_id)

    # Re-fetch to get updated last_login_at
    officer = await get_officer_by_email(session, body.email) or officer

    token = issue_jwt(officer)

    log.warning(
        "auth.demo_login_issued",
        officer_id=str(officer_id),
        email=officer["email"],
    )

    return LoginVerifyResponse(
        access_token=token,
        token_type="bearer",
        expires_in=86400,
        officer=OfficerPublic(
            officer_id=str(officer["officer_id"]),
            email=officer["email"],
            name=officer["name"],
            role=officer["role"],
            district=officer.get("district"),
            block=officer.get("block"),
            department_id=officer.get("department_id"),
        ),
    )


# ---------------------------------------------------------------------------
# POST /auth/logout
# ---------------------------------------------------------------------------


@router.post(
    "/auth/logout",
    status_code=204,
    summary="Revoke the current JWT (add jti to Redis blocklist)",
)
async def auth_logout(
    redis: RedisDep,  # type: ignore[type-arg]
    credentials: HTTPAuthorizationCredentials | None = Security(_bearer),  # noqa: B008
) -> None:
    if credentials is None:
        return  # Nothing to revoke

    try:
        claims = verify_jwt(credentials.credentials)
    except JWTError:
        return  # Already invalid; nothing to revoke

    jti: str | None = claims.get("jti")
    exp: int | None = claims.get("exp")
    if jti and exp:
        import time

        ttl = max(1, exp - int(time.time()))
        await redis.setex(f"auth:blocklist:{jti}", ttl, "1")
        log.info("auth.logout", jti=jti)
