"""Tests for shared/security/pii.py — consent gate, audit log, decrypt.

Per CLAUDE.md §2: there MUST be a test for every PII read that:
  1. Verifies ConsentRequiredError when no consent exists.
  2. Verifies ConsentRequiredError when consent is revoked.
  3. Verifies ConsentRequiredError when consent is expired.
  4. Verifies ConsentRequiredError when consent covers fewer fields.
  5. Verifies happy path returns decrypted values AND writes an audit_log row.
"""

from __future__ import annotations

import datetime
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from shared.security.pii import (
    ConsentRequiredError,
    PiiReadRequest,
    encrypt_pii,
    hash_phone,
    read_pii_with_consent,
)

TEST_PII_KEY = "test-pii-key-32chars-padding-here"
NOW = datetime.datetime.now(datetime.UTC)
FIVE_YEARS = datetime.timedelta(days=5 * 365)


# ---------------------------------------------------------------------------
# Helpers to seed a minimal citizen into the test DB
# ---------------------------------------------------------------------------


async def _insert_citizen(
    session: AsyncSession,
    pii_key: str = TEST_PII_KEY,
    phone: str | None = "9000123456",
) -> uuid.UUID:
    citizen_id = uuid.uuid4()
    phone_hash = hash_phone(phone) if phone else None
    name_bytes = await encrypt_pii(session, "Test Citizen", pii_key)
    phone_bytes = await encrypt_pii(session, phone, pii_key) if phone else None

    await session.execute(
        text(
            "INSERT INTO social_registry "
            "(citizen_id, full_name_enc, date_of_birth, preferred_language, district, phone_hash, phone_enc) "
            "VALUES (:cid, :name_enc, :dob, 'or', 'Khordha', :ph, :phone_enc)"
        ),
        {
            "cid": str(citizen_id),
            "name_enc": name_bytes,
            "dob": datetime.date(1985, 6, 15),
            "ph": phone_hash,
            "phone_enc": phone_bytes,
        },
    )
    return citizen_id


async def _insert_consent(
    session: AsyncSession,
    citizen_id: uuid.UUID,
    *,
    purpose: str = "eligibility_check.subhadra",
    fields: list[str] | None = None,
    granted: bool = True,
    revoked_at: datetime.datetime | None = None,
    expires_at: datetime.datetime | None = None,
) -> uuid.UUID:
    consent_id = uuid.uuid4()
    if fields is None:
        fields = ["full_name", "phone"]
    await session.execute(
        text(
            "INSERT INTO consent_records "
            "(consent_id, citizen_id, purpose, data_fields, requester, granted, revoked_at, expires_at) "
            "VALUES (:cid_r, :cid, :purpose, :fields, 'test-service', :granted, :revoked_at, :expires_at)"
        ),
        {
            "cid_r": str(consent_id),
            "cid": str(citizen_id),
            "purpose": purpose,
            "fields": fields,
            "granted": granted,
            "revoked_at": revoked_at,
            "expires_at": expires_at,
        },
    )
    return consent_id


def _make_request(citizen_id: uuid.UUID, fields: tuple[str, ...] = ("full_name",)) -> PiiReadRequest:
    return PiiReadRequest(
        citizen_id=citizen_id,
        table="social_registry",
        fields=fields,
        purpose="eligibility_check.subhadra",
        requester="test-service",
        actor_type="agent_ai",
        actor_id="test-actor",
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_no_consent_raises(session: AsyncSession) -> None:
    """ConsentRequiredError when no consent_records row exists."""
    cid = await _insert_citizen(session)
    req = _make_request(cid)
    with pytest.raises(ConsentRequiredError):
        await read_pii_with_consent(session, req, TEST_PII_KEY)


@pytest.mark.asyncio
async def test_revoked_consent_raises(session: AsyncSession) -> None:
    """ConsentRequiredError when consent is revoked (revoked_at IS NOT NULL)."""
    cid = await _insert_citizen(session)
    await _insert_consent(
        session, cid, revoked_at=NOW - datetime.timedelta(hours=1)
    )
    req = _make_request(cid)
    with pytest.raises(ConsentRequiredError):
        await read_pii_with_consent(session, req, TEST_PII_KEY)


@pytest.mark.asyncio
async def test_expired_consent_raises(session: AsyncSession) -> None:
    """ConsentRequiredError when consent is past expires_at."""
    cid = await _insert_citizen(session)
    await _insert_consent(
        session, cid, expires_at=NOW - datetime.timedelta(seconds=1)
    )
    req = _make_request(cid)
    with pytest.raises(ConsentRequiredError):
        await read_pii_with_consent(session, req, TEST_PII_KEY)


@pytest.mark.asyncio
async def test_insufficient_fields_raises(session: AsyncSession) -> None:
    """ConsentRequiredError when consent covers fewer fields than requested."""
    cid = await _insert_citizen(session)
    # Consent covers only 'full_name', but we ask for 'full_name' + 'phone'
    await _insert_consent(session, cid, fields=["full_name"])
    req = _make_request(cid, fields=("full_name", "phone"))
    with pytest.raises(ConsentRequiredError):
        await read_pii_with_consent(session, req, TEST_PII_KEY)


@pytest.mark.asyncio
async def test_happy_path_returns_decrypted_and_writes_audit(session: AsyncSession) -> None:
    """Happy path: returns decrypted PII and writes an audit_log row."""
    cid = await _insert_citizen(session)
    await _insert_consent(session, cid, fields=["full_name", "phone"])

    req = _make_request(cid, fields=("full_name",))
    result = await read_pii_with_consent(session, req, TEST_PII_KEY)

    assert "full_name" in result
    assert result["full_name"] == "Test Citizen"

    # Verify audit_log row was written
    row = await session.execute(
        text(
            "SELECT resource_id, purpose, action FROM audit_log "
            "WHERE resource_type = 'social_registry' AND resource_id = :rid "
            "ORDER BY created_at DESC LIMIT 1"
        ),
        {"rid": str(cid)},
    )
    audit = row.mappings().one()
    assert audit["purpose"] == "eligibility_check.subhadra"
    assert audit["action"] == "read"


@pytest.mark.asyncio
async def test_audit_not_logged_in_plaintext(session: AsyncSession) -> None:
    """Audit log payload must never contain plaintext PII values."""
    cid = await _insert_citizen(session)
    await _insert_consent(session, cid, fields=["full_name", "phone"])

    req = _make_request(cid, fields=("full_name",))
    await read_pii_with_consent(session, req, TEST_PII_KEY)

    row = await session.execute(
        text(
            "SELECT payload FROM audit_log "
            "WHERE resource_type = 'social_registry' AND resource_id = :rid "
            "ORDER BY created_at DESC LIMIT 1"
        ),
        {"rid": str(cid)},
    )
    payload = row.scalar_one()
    assert payload is not None
    # payload must contain field names, not plaintext values
    assert "Test Citizen" not in str(payload)
    assert "full_name" in str(payload)


# ---------------------------------------------------------------------------
# Odia round-trip test (CLAUDE.md §2 — UTF-8 everywhere)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_odia_name_roundtrip(session: AsyncSession) -> None:
    """Odia script must survive encrypt → store → decrypt → compare unchanged."""
    odia_name = "ସୁଭଦ୍ରା ପ୍ରଧାନ"  # Subhadra Pradhan in Odia script
    citizen_id = uuid.uuid4()

    name_bytes = await encrypt_pii(session, odia_name, TEST_PII_KEY)
    await session.execute(
        text(
            "INSERT INTO social_registry "
            "(citizen_id, full_name_enc, date_of_birth, preferred_language, district) "
            "VALUES (:cid, :enc, :dob, 'or', 'Mayurbhanj')"
        ),
        {
            "cid": str(citizen_id),
            "enc": name_bytes,
            "dob": datetime.date(1990, 3, 21),
        },
    )

    await _insert_consent(session, citizen_id, fields=["full_name"])
    req = _make_request(citizen_id, fields=("full_name",))
    result = await read_pii_with_consent(session, req, TEST_PII_KEY)

    assert result["full_name"] == odia_name, (
        f"Odia round-trip failed: got {result['full_name']!r}, expected {odia_name!r}"
    )


# ---------------------------------------------------------------------------
# hash_phone tests
# ---------------------------------------------------------------------------


def test_hash_phone_normalizes_country_code() -> None:
    """Phones with +91 prefix and without should hash to the same value."""
    assert hash_phone("+919000123456") == hash_phone("9000123456")


def test_hash_phone_rejects_invalid() -> None:
    with pytest.raises(ValueError):
        hash_phone("12345")  # too short / starts with 1
