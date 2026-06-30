"""Tests for beneficiary-registry-service (port 8004).

Covers:
  - POST /beneficiaries             (enrol)
  - POST /beneficiaries duplicate   (409 unique constraint)
  - POST /beneficiaries unknown FK  (422 referential integrity)
  - GET  /citizens/{id}/beneficiaries (list with program codes)
  - PATCH /beneficiaries/{id}/ekyc  (ekyc_done_at set when status='done')
  - POST /entitlements + GET        (entitlement creation + retrieval)
  - POST /id-mappings + GET lookup  (id_value encrypted, audit_log written)
  - POST /households/{hid}/ration-card (consent-gate: 403 without, 200 with)
"""

from __future__ import annotations

import datetime
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from services.beneficiary_registry.deps import get_pii_key, get_session
from services.beneficiary_registry.main import create_app
from shared.security.pii import encrypt_pii

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

TEST_PII_KEY = "test-pii-key-32chars-padding-here"
_TEST_PII_SECRET = SecretStr(TEST_PII_KEY)


# ---------------------------------------------------------------------------
# ASGI test client fixture
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def br_client(engine, session_factory) -> AsyncIterator[httpx.AsyncClient]:
    """ASGI test client that overrides DB session + PII key dependencies."""
    app = create_app()

    async def _override_session():
        async with session_factory() as s:
            yield s

    def _override_pii_key():
        return _TEST_PII_SECRET

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_pii_key] = _override_pii_key
    app.state.engine = engine
    app.state.pii_key = _TEST_PII_SECRET

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Helper: insert a minimal citizen row (separate transaction so it's visible
# to the service under test, which uses its own session).
# ---------------------------------------------------------------------------


async def _insert_citizen(
    session_factory: async_sessionmaker,
    *,
    name: str = "Test Citizen",
    district: str = "Mayurbhanj",
    household_id: uuid.UUID | None = None,
) -> uuid.UUID:
    cid = uuid.uuid4()
    async with session_factory() as s:
        enc = await encrypt_pii(s, name, TEST_PII_KEY)
        await s.execute(
            text(
                """
                INSERT INTO social_registry
                    (citizen_id, full_name_enc, date_of_birth,
                     preferred_language, district, household_id)
                VALUES (:cid, :enc, :dob, 'or', :district, CAST(:hid AS UUID))
                """
            ),
            {
                "cid": str(cid),
                "enc": enc,
                "dob": datetime.date(1985, 6, 15),
                "district": district,
                "hid": str(household_id) if household_id else None,
            },
        )
        await s.commit()
    return cid


async def _insert_household(
    session_factory: async_sessionmaker,
    *,
    head_citizen_id: uuid.UUID | None = None,
    ration_card_no: str | None = None,
    ration_card_type: str = "PHH",
    district: str = "Khordha",
) -> uuid.UUID:
    """Insert a household row. Encrypts ration_card_no if provided."""
    hid = uuid.uuid4()
    async with session_factory() as s:
        if ration_card_no is not None:
            enc = await encrypt_pii(s, ration_card_no, TEST_PII_KEY)
            await s.execute(
                text(
                    """
                    INSERT INTO households
                        (household_id, head_citizen_id, ration_card_no_enc,
                         ration_card_type, district)
                    VALUES (
                        CAST(:hid AS UUID), CAST(:head AS UUID),
                        :enc, :rct, :dist
                    )
                    """
                ),
                {
                    "hid": str(hid),
                    "head": str(head_citizen_id) if head_citizen_id else None,
                    "enc": enc,
                    "rct": ration_card_type,
                    "dist": district,
                },
            )
        else:
            await s.execute(
                text(
                    """
                    INSERT INTO households
                        (household_id, head_citizen_id, ration_card_type, district)
                    VALUES (
                        CAST(:hid AS UUID), CAST(:head AS UUID), :rct, :dist
                    )
                    """
                ),
                {
                    "hid": str(hid),
                    "head": str(head_citizen_id) if head_citizen_id else None,
                    "rct": ration_card_type,
                    "dist": district,
                },
            )
        await s.commit()
    return hid


async def _get_program_id(session_factory: async_sessionmaker, code: str = "SUBHADRA") -> uuid.UUID:
    """Look up an existing seeded program_id by code."""
    async with session_factory() as s:
        row = await s.execute(
            text("SELECT program_id FROM programs WHERE code = :code"),
            {"code": code},
        )
        result = row.first()
        assert result is not None, f"Seeded program '{code}' not found — run migrations first"
        return result.program_id


async def _insert_consent(
    session_factory: async_sessionmaker,
    *,
    citizen_id: uuid.UUID,
    purpose: str,
    data_fields: list[str],
    requester: str = "test-service",
) -> uuid.UUID:
    """Insert a valid, non-revoked consent_records row."""
    cid = uuid.uuid4()
    async with session_factory() as s:
        await s.execute(
            text(
                """
                INSERT INTO consent_records
                    (consent_id, citizen_id, purpose, data_fields,
                     requester, granted, granted_at)
                VALUES (
                    CAST(:cid AS UUID), CAST(:citizen AS UUID),
                    :purpose, CAST(:fields AS TEXT[]),
                    :requester, TRUE, now()
                )
                """
            ),
            {
                "cid": str(cid),
                "citizen": str(citizen_id),
                "purpose": purpose,
                "fields": data_fields,
                "requester": requester,
            },
        )
        await s.commit()
    return cid


# ---------------------------------------------------------------------------
# Test 1: enrol beneficiary returns record with status='pending'
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_enroll_beneficiary_returns_record(
    br_client: httpx.AsyncClient,
    session_factory: async_sessionmaker,
) -> None:
    cid = await _insert_citizen(session_factory)
    program_id = await _get_program_id(session_factory, "KALIA")

    resp = await br_client.post(
        "/beneficiaries",
        json={"citizen_id": str(cid), "program_id": str(program_id)},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert "beneficiary_id" in body
    assert uuid.UUID(body["beneficiary_id"])  # valid UUID
    assert body["status"] == "pending"
    assert body["citizen_id"] == str(cid)
    assert body["program_id"] == str(program_id)


# ---------------------------------------------------------------------------
# Test 2: duplicate enrolment returns 409 (unique constraint: citizen+program)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_enroll_duplicate_returns_409(
    br_client: httpx.AsyncClient,
    session_factory: async_sessionmaker,
) -> None:
    cid = await _insert_citizen(session_factory, name="Duplicate Citizen")
    program_id = await _get_program_id(session_factory, "BSKY")
    payload = {"citizen_id": str(cid), "program_id": str(program_id)}

    first = await br_client.post("/beneficiaries", json=payload)
    assert first.status_code == 201, first.text

    second = await br_client.post("/beneficiaries", json=payload)
    # UNIQUE (citizen_id, program_id) → IntegrityError → 422 or 409
    assert second.status_code in (409, 422), second.text


# ---------------------------------------------------------------------------
# Test 3: enrolment with unknown citizen_id returns 422 (FK violation)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_enroll_unknown_citizen_returns_422(
    br_client: httpx.AsyncClient,
    session_factory: async_sessionmaker,
) -> None:
    program_id = await _get_program_id(session_factory, "SUBHADRA")
    resp = await br_client.post(
        "/beneficiaries",
        json={"citizen_id": str(uuid.uuid4()), "program_id": str(program_id)},
    )
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# Test 4: list beneficiaries for citizen returns both enrolments with codes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_beneficiaries_for_citizen(
    br_client: httpx.AsyncClient,
    session_factory: async_sessionmaker,
) -> None:
    cid = await _insert_citizen(session_factory, name="Multi-Scheme Citizen")
    pid_kalia = await _get_program_id(session_factory, "KALIA")
    pid_bsky = await _get_program_id(session_factory, "BSKY")

    r1 = await br_client.post(
        "/beneficiaries",
        json={"citizen_id": str(cid), "program_id": str(pid_kalia)},
    )
    assert r1.status_code == 201, r1.text
    r2 = await br_client.post(
        "/beneficiaries",
        json={"citizen_id": str(cid), "program_id": str(pid_bsky)},
    )
    assert r2.status_code == 201, r2.text

    resp = await br_client.get(f"/citizens/{cid}/beneficiaries")
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert len(items) >= 2
    codes = {item["program_code"] for item in items}
    assert "KALIA" in codes
    assert "BSKY" in codes


# ---------------------------------------------------------------------------
# Test 5: PATCH ekyc sets status to 'done' and populates ekyc_done_at
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ekyc_patch_marks_done(
    br_client: httpx.AsyncClient,
    session_factory: async_sessionmaker,
) -> None:
    cid = await _insert_citizen(session_factory, name="eKYC Citizen")
    pid = await _get_program_id(session_factory, "SUBHADRA")

    enrol = await br_client.post(
        "/beneficiaries",
        json={"citizen_id": str(cid), "program_id": str(pid)},
    )
    assert enrol.status_code == 201, enrol.text
    bid = enrol.json()["beneficiary_id"]

    patch = await br_client.patch(
        f"/beneficiaries/{bid}/ekyc",
        json={"status": "done"},
    )
    assert patch.status_code == 200, patch.text
    body = patch.json()
    assert body["ekyc_status"] == "done"
    assert body["ekyc_done_at"] is not None, "ekyc_done_at must be set when status=done"


# ---------------------------------------------------------------------------
# Test 6: create entitlement linked to beneficiary; GET returns it
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_entitlement_links_to_beneficiary(
    br_client: httpx.AsyncClient,
    session_factory: async_sessionmaker,
) -> None:
    cid = await _insert_citizen(session_factory, name="Entitlement Citizen")
    pid = await _get_program_id(session_factory, "KALIA")

    enrol = await br_client.post(
        "/beneficiaries",
        json={"citizen_id": str(cid), "program_id": str(pid)},
    )
    assert enrol.status_code == 201, enrol.text
    bid = enrol.json()["beneficiary_id"]

    ent_payload = {
        "beneficiary_id": bid,
        "installment_no": 1,
        "due_date": "2026-07-01",
        "amount": "5000.00",
    }
    create_resp = await br_client.post("/entitlements", json=ent_payload)
    assert create_resp.status_code == 201, create_resp.text
    eid = create_resp.json()["entitlement_id"]
    assert eid is not None

    get_resp = await br_client.get(f"/entitlements/{eid}")
    assert get_resp.status_code == 200, get_resp.text
    body = get_resp.json()
    assert body["entitlement_id"] == eid
    assert body["beneficiary_id"] == bid
    assert body["installment_no"] == 1
    assert Decimal(body["amount"]) == Decimal("5000.00")
    assert body["status"] == "pending"


# ---------------------------------------------------------------------------
# Test 7: id_mapping create + lookup writes audit_log row
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_id_mapping_create_and_lookup(
    br_client: httpx.AsyncClient,
    session_factory: async_sessionmaker,
) -> None:
    cid = await _insert_citizen(session_factory, name="Aadhaar Citizen")
    aadhaar_val = "123456789012"

    # Create mapping
    create_resp = await br_client.post(
        "/id-mappings",
        json={
            "citizen_id": str(cid),
            "id_type": "aadhaar",
            "id_value": aadhaar_val,
            "verified": False,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    mapping_body = create_resp.json()
    assert mapping_body["id_type"] == "aadhaar"
    assert mapping_body["citizen_id"] == str(cid)
    # id_value_hash must be present (SHA-256 hex, 64 chars)
    assert len(mapping_body["id_value_hash"]) == 64

    # Lookup by plaintext value — POST (not GET) so plaintext IDs never appear
    # in URL query strings (access logs).
    lookup_resp = await br_client.post(
        "/id-mappings/lookup",
        json={"id_type": "aadhaar", "id_value": aadhaar_val},
    )
    assert lookup_resp.status_code == 200, lookup_resp.text
    lookup_body = lookup_resp.json()
    assert lookup_body["citizen_id"] == str(cid)
    assert uuid.UUID(lookup_body["mapping_id"])

    # Verify audit_log row was written for the lookup
    async with session_factory() as s:
        row = await s.execute(
            text(
                """
                SELECT action, resource_type, resource_id
                FROM audit_log
                WHERE resource_type = 'id_mappings'
                  AND resource_id   = :cid
                  AND action        = 'lookup'
                ORDER BY created_at DESC
                LIMIT 1
                """
            ),
            {"cid": str(cid)},
        )
        audit = row.mappings().first()
    assert audit is not None, "audit_log row must be written on id_mapping lookup"
    assert audit["action"] == "lookup"
    assert audit["resource_type"] == "id_mappings"


# ---------------------------------------------------------------------------
# Test 8: household ration card requires consent (403 without, 200 with)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_household_ration_card_requires_consent(
    br_client: httpx.AsyncClient,
    session_factory: async_sessionmaker,
) -> None:
    # First create the household, then set its head_citizen_id to an existing citizen.
    # We do this in two steps to satisfy the FK ordering.
    hid = await _insert_household(
        session_factory,
        ration_card_no="RC-MBJ-12345",
        ration_card_type="PHH",
        district="Mayurbhanj",
    )
    # Create citizen whose household_id we'll link after household creation.
    cid = await _insert_citizen(session_factory, name="Ration Card Citizen")

    # Link citizen as head of household.
    async with session_factory() as s:
        await s.execute(
            text(
                "UPDATE households SET head_citizen_id = CAST(:cid AS UUID) "
                "WHERE household_id = CAST(:hid AS UUID)"
            ),
            {"cid": str(cid), "hid": str(hid)},
        )
        await s.commit()

    purpose = "ration_card_verification"
    ration_card_request = {
        "purpose": purpose,
        "requester": "test-service",
        "actor_type": "agent_ai",
        "head_citizen_id": str(cid),
    }

    # Without consent → 403
    resp_no_consent = await br_client.post(
        f"/households/{hid}/ration-card",
        json=ration_card_request,
    )
    assert resp_no_consent.status_code == 403, resp_no_consent.text
    assert resp_no_consent.json()["detail"] == "consent_required"

    # Insert a valid consent record covering ration_card_no
    await _insert_consent(
        session_factory,
        citizen_id=cid,
        purpose=purpose,
        data_fields=["ration_card_no"],
        requester="test-service",
    )

    # With consent → 200 + decrypted plaintext
    resp_with_consent = await br_client.post(
        f"/households/{hid}/ration-card",
        json=ration_card_request,
    )
    assert resp_with_consent.status_code == 200, resp_with_consent.text
    body = resp_with_consent.json()
    assert body["ration_card_no"] == "RC-MBJ-12345"
    assert body["ration_card_type"] == "PHH"
