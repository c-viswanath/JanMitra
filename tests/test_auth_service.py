"""Tests for auth-service (port 8010).

11 scenarios:
  1. POST /auth/login/request with unknown email → 200, sent=True (no enumeration)
  2. POST /auth/login/request with known email  → 200, OTP row written
  3. POST /auth/login/verify with bad code      → 401
  4. POST /auth/login/verify with expired code  → 401
  5. POST /auth/login/verify happy path         → 200, JWT returned, last_login_at updated
  6. GET  /auth/me with valid JWT               → 200, claims match (name populated)
  7. GET  /auth/me with bad JWT                 → 401
  8. POST /auth/logout then GET /auth/me        → 401 'token revoked'
  9. POST /auth/login/demo JANMITRA_AUTH_DEMO_MODE=1 → 200, JWT with demo officer claims
 10. POST /auth/login/demo env var unset → 404
 11. JWT from /login/demo verifies correctly via /auth/me
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import fakeredis.aioredis as fakeredis
import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

# Set JWT_SECRET before importing service modules.
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-x")

from services.auth.deps import get_redis, get_session
from services.auth.main import create_app
from services.auth.service import _hash_otp

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def fake_redis():
    """FakeRedis instance (in-memory, no real Redis needed)."""
    r = fakeredis.FakeRedis(decode_responses=True)
    yield r
    await r.aclose()


@pytest_asyncio.fixture
async def auth_client(engine, session_factory, fake_redis) -> httpx.AsyncClient:
    app = create_app()

    async def _override_session():
        async with session_factory() as s:
            yield s

    async def _override_redis():
        return fake_redis

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_redis] = _override_redis
    app.state.engine = engine
    app.state.redis = fake_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


_phone_counter: int = 0


async def _insert_officer(session_factory, email: str = "officer@test.janmitra") -> uuid.UUID:
    """Insert a minimal active officer row. Returns officer_id.

    Generates a unique phone per call to avoid unique-constraint conflicts
    across the shared test database session.
    """
    global _phone_counter
    _phone_counter += 1
    officer_id = uuid.uuid4()
    phone = f"+9190000{_phone_counter:05d}"
    async with session_factory() as s:
        await s.execute(
            text(
                "INSERT INTO officers "
                "(officer_id, email, phone_e164, name, role, district, active) "
                "VALUES (:oid, :email, :phone, :name, 'officer', 'Mayurbhanj', TRUE)"
            ),
            {
                "oid": str(officer_id),
                "email": email,
                "phone": phone,
                "name": "Test Officer",
            },
        )
        await s.commit()
    return officer_id


async def _insert_expired_otp(session_factory, officer_id: uuid.UUID) -> None:
    """Insert an already-expired OTP row for the officer."""
    otp_id = uuid.uuid4()
    expired_at = datetime.now(UTC) - timedelta(seconds=1)
    code_hash = _hash_otp("999999")
    async with session_factory() as s:
        await s.execute(
            text(
                "INSERT INTO officer_otps (otp_id, officer_id, code_hash, expires_at) "
                "VALUES (:otp_id, :officer_id, :code_hash, :expires_at)"
            ),
            {
                "otp_id": str(otp_id),
                "officer_id": str(officer_id),
                "code_hash": code_hash,
                "expires_at": expired_at,
            },
        )
        await s.commit()


# ---------------------------------------------------------------------------
# 1. Unknown email → 200, no enumeration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_request_unknown_email_returns_200(
    auth_client: httpx.AsyncClient,
) -> None:
    resp = await auth_client.post("/auth/login/request", json={"email": "nobody@unknown.tld"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["sent"] is True
    assert body["expires_in_seconds"] == 600


# ---------------------------------------------------------------------------
# 2. Known email → 200, OTP row written
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_request_known_email_writes_otp(
    auth_client: httpx.AsyncClient,
    session_factory,
) -> None:
    officer_id = await _insert_officer(session_factory, "known@test.janmitra")

    resp = await auth_client.post("/auth/login/request", json={"email": "known@test.janmitra"})
    assert resp.status_code == 200
    assert resp.json()["sent"] is True

    # Verify OTP row was written.
    async with session_factory() as s:
        result = await s.execute(
            text("SELECT COUNT(*) FROM officer_otps WHERE officer_id = :oid AND used_at IS NULL"),
            {"oid": str(officer_id)},
        )
        count = result.scalar_one()
    assert count == 1


# ---------------------------------------------------------------------------
# 3. Bad code → 401
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_verify_bad_code_returns_401(
    auth_client: httpx.AsyncClient,
    session_factory,
) -> None:
    await _insert_officer(session_factory, "badcode@test.janmitra")

    # First request an OTP to have a valid row in DB.
    await auth_client.post("/auth/login/request", json={"email": "badcode@test.janmitra"})

    resp = await auth_client.post(
        "/auth/login/verify",
        json={"email": "badcode@test.janmitra", "code": "000000"},
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# 4. Expired code → 401
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_verify_expired_code_returns_401(
    auth_client: httpx.AsyncClient,
    session_factory,
) -> None:
    officer_id = await _insert_officer(session_factory, "expired@test.janmitra")
    await _insert_expired_otp(session_factory, officer_id)

    resp = await auth_client.post(
        "/auth/login/verify",
        json={"email": "expired@test.janmitra", "code": "999999"},
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# 5. Happy path verify → 200 + JWT + last_login_at updated
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_verify_happy_path(
    auth_client: httpx.AsyncClient,
    session_factory,
) -> None:
    officer_id = await _insert_officer(session_factory, "happy@test.janmitra")

    # Manually insert a valid, non-expired OTP with a known code.
    known_code = "123456"
    code_hash = _hash_otp(known_code)
    otp_id = uuid.uuid4()
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    async with session_factory() as s:
        await s.execute(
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
        await s.commit()

    resp = await auth_client.post(
        "/auth/login/verify",
        json={"email": "happy@test.janmitra", "code": known_code},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 86400
    assert body["officer"]["email"] == "happy@test.janmitra"
    assert body["officer"]["role"] == "officer"

    # Verify last_login_at was updated.
    async with session_factory() as s:
        result = await s.execute(
            text("SELECT last_login_at FROM officers WHERE officer_id = :oid"),
            {"oid": str(officer_id)},
        )
        last_login = result.scalar_one()
    assert last_login is not None


# ---------------------------------------------------------------------------
# 6. GET /auth/me with valid JWT → 200, claims match
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auth_me_valid_token(
    auth_client: httpx.AsyncClient,
    session_factory,
) -> None:
    officer_id = await _insert_officer(session_factory, "me@test.janmitra")

    known_code = "654321"
    code_hash = _hash_otp(known_code)
    otp_id = uuid.uuid4()
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    async with session_factory() as s:
        await s.execute(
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
        await s.commit()

    verify_resp = await auth_client.post(
        "/auth/login/verify",
        json={"email": "me@test.janmitra", "code": known_code},
    )
    assert verify_resp.status_code == 200
    token = verify_resp.json()["access_token"]

    me_resp = await auth_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    me = me_resp.json()
    assert me["email"] == "me@test.janmitra"
    assert me["role"] == "officer"
    assert me["officer_id"] == str(officer_id)
    assert me["name"] == "Test Officer"  # name claim now carried in JWT


# ---------------------------------------------------------------------------
# 7. GET /auth/me with bad JWT → 401
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auth_me_bad_token_returns_401(
    auth_client: httpx.AsyncClient,
) -> None:
    resp = await auth_client.get("/auth/me", headers={"Authorization": "Bearer not.a.valid.token"})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# 8. POST /auth/logout then GET /auth/me → 401 'token revoked'
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_logout_revokes_jwt(
    auth_client: httpx.AsyncClient,
    session_factory,
) -> None:
    """Issue JWT, logout, then /auth/me with the same JWT → 401 token revoked."""
    officer_id = await _insert_officer(session_factory, "logout@test.janmitra")

    known_code = "112233"
    code_hash = _hash_otp(known_code)
    otp_id = uuid.uuid4()
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    async with session_factory() as s:
        await s.execute(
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
        await s.commit()

    # Step 1: verify OTP → get JWT.
    verify_resp = await auth_client.post(
        "/auth/login/verify",
        json={"email": "logout@test.janmitra", "code": known_code},
    )
    assert verify_resp.status_code == 200, verify_resp.text
    token = verify_resp.json()["access_token"]
    auth_header = {"Authorization": f"Bearer {token}"}

    # Step 2: confirm /auth/me works before logout.
    me_resp = await auth_client.get("/auth/me", headers=auth_header)
    assert me_resp.status_code == 200

    # Step 3: logout → 204.
    logout_resp = await auth_client.post("/auth/logout", headers=auth_header)
    assert logout_resp.status_code == 204

    # Step 4: /auth/me with the same (now revoked) JWT → 401.
    me_after_resp = await auth_client.get("/auth/me", headers=auth_header)
    assert me_after_resp.status_code == 401
    assert me_after_resp.json()["detail"] == "token revoked"


# ---------------------------------------------------------------------------
# 9. Demo login with JANMITRA_AUTH_DEMO_MODE=1 → 200 + JWT with demo claims
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_demo_login_mode_enabled(
    auth_client: httpx.AsyncClient,
    session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /auth/login/demo returns 200 + JWT when demo mode is on."""
    monkeypatch.setenv("JANMITRA_AUTH_DEMO_MODE", "1")

    # Seed the demo officer.
    await _insert_officer(session_factory, "demo@odisha.gov.in")

    resp = await auth_client.post("/auth/login/demo", json={"email": "demo@odisha.gov.in"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 86400
    assert body["officer"]["email"] == "demo@odisha.gov.in"


# ---------------------------------------------------------------------------
# 10. Demo login with env var unset → 404
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_demo_login_mode_disabled_returns_404(
    auth_client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /auth/login/demo returns 404 when JANMITRA_AUTH_DEMO_MODE is not '1'."""
    monkeypatch.delenv("JANMITRA_AUTH_DEMO_MODE", raising=False)

    resp = await auth_client.post("/auth/login/demo", json={"email": "demo@odisha.gov.in"})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "demo mode disabled"


# ---------------------------------------------------------------------------
# 11. JWT from /login/demo verifies correctly via /auth/me
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_demo_login_jwt_verifies_via_auth_me(
    auth_client: httpx.AsyncClient,
    session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JWT issued by /login/demo is accepted by /auth/me with correct claims."""
    monkeypatch.setenv("JANMITRA_AUTH_DEMO_MODE", "1")

    officer_id = await _insert_officer(session_factory, "demo2@odisha.gov.in")

    demo_resp = await auth_client.post("/auth/login/demo", json={"email": "demo2@odisha.gov.in"})
    assert demo_resp.status_code == 200, demo_resp.text
    token = demo_resp.json()["access_token"]

    me_resp = await auth_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200, me_resp.text
    me = me_resp.json()
    assert me["email"] == "demo2@odisha.gov.in"
    assert me["officer_id"] == str(officer_id)
    assert me["role"] == "officer"
