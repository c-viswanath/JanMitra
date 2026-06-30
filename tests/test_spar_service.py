"""Tests for spar-service (port 8005).

Covers:
  - POST /financial-addresses       (create, encrypt account_no)
  - GET  /financial-addresses/citizen/{id}  (list, last4 only)
  - POST /financial-addresses/{id}/account-no  (consent-gated decrypt)
  - POST /disbursements             (create, defaults status='initiated')
  - PATCH /disbursements/{id}/status  (success sets completed_at; failed sets reason)
  - GET  /citizens/{id}/pending-payments  (v_pending_payments view)
  - POST /disbursements with unknown entitlement → 422
"""

from __future__ import annotations

import datetime
import uuid

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.spar.deps import get_pii_key, get_session
from services.spar.main import create_app

TEST_PII_KEY = "test-pii-key-32chars-padding-here"


# ---------------------------------------------------------------------------
# ASGI client fixture
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def spar_client(engine, session_factory) -> httpx.AsyncClient:
    """ASGI test client wired to the shared test Postgres container."""
    app = create_app()

    async def _override_session():
        async with session_factory() as s:
            yield s

    def _override_pii_key() -> SecretStr:
        return SecretStr(TEST_PII_KEY)

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_pii_key] = _override_pii_key
    app.state.engine = engine
    app.state.pii_key = SecretStr(TEST_PII_KEY)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _insert_citizen(session: AsyncSession) -> uuid.UUID:
    """Insert a minimal social_registry row and return citizen_id."""
    from shared.security.pii import encrypt_pii

    cid = uuid.uuid4()
    enc = await encrypt_pii(session, "Test Citizen", TEST_PII_KEY)
    await session.execute(
        text(
            "INSERT INTO social_registry "
            "(citizen_id, full_name_enc, date_of_birth, preferred_language, district) "
            "VALUES (:cid, :enc, :dob, 'or', 'Mayurbhanj')"
        ),
        {"cid": str(cid), "enc": enc, "dob": datetime.date(1985, 6, 15)},
    )
    await session.commit()
    return cid


async def _insert_program(session: AsyncSession) -> uuid.UUID:
    """Insert a minimal programs row and return program_id."""
    pid = uuid.uuid4()
    await session.execute(
        text(
            "INSERT INTO programs "
            "(program_id, code, name_en, department_id, benefit_type, "
            " benefit_amount, target_population, launch_date) "
            "VALUES (:pid, :code, :name, 'WCD', 'cash', 5000.00, 'all', '2024-01-01')"
        ),
        {"pid": str(pid), "code": f"TST-{pid.hex[:8]}", "name": "Test Program"},
    )
    await session.commit()
    return pid


async def _insert_beneficiary(
    session: AsyncSession, citizen_id: uuid.UUID, program_id: uuid.UUID
) -> uuid.UUID:
    bid = uuid.uuid4()
    await session.execute(
        text(
            "INSERT INTO beneficiary_registry "
            "(beneficiary_id, citizen_id, program_id, status) "
            "VALUES (:bid, :cid, :pid, 'active')"
        ),
        {"bid": str(bid), "cid": str(citizen_id), "pid": str(program_id)},
    )
    await session.commit()
    return bid


async def _insert_entitlement(
    session: AsyncSession,
    beneficiary_id: uuid.UUID,
    status: str = "pending",
    amount: str = "2500.00",
) -> uuid.UUID:
    eid = uuid.uuid4()
    await session.execute(
        text(
            "INSERT INTO entitlements "
            "(entitlement_id, beneficiary_id, installment_no, "
            " due_date, amount, status) "
            "VALUES (:eid, :bid, 1, :due, :amount, :status)"
        ),
        {
            "eid": str(eid),
            "bid": str(beneficiary_id),
            "due": datetime.date.today(),
            "amount": amount,
            "status": status,
        },
    )
    await session.commit()
    return eid


async def _insert_consent(
    session: AsyncSession,
    citizen_id: uuid.UUID,
    purpose: str,
    fields: list[str],
) -> uuid.UUID:
    """Insert a valid, non-expired consent_records row."""
    cid = uuid.uuid4()
    await session.execute(
        text(
            "INSERT INTO consent_records "
            "(consent_id, citizen_id, purpose, data_fields, requester, granted) "
            "VALUES (:cid, :citizen, :purpose, :fields, 'test-requester', TRUE)"
        ),
        {
            "cid": str(cid),
            "citizen": str(citizen_id),
            "purpose": purpose,
            "fields": fields,
        },
    )
    await session.commit()
    return cid


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_financial_address_encrypts_account_no(
    spar_client: httpx.AsyncClient, session_factory: async_sessionmaker
) -> None:
    """POST /financial-addresses with account_no → last4 in response, no plaintext."""
    async with session_factory() as s:
        cid = await _insert_citizen(s)

    payload = {
        "citizen_id": str(cid),
        "address_type": "bank_account",
        "account_no": "1234567890",
        "ifsc": "SBIN0001234",
        "bank_name": "State Bank of India",
        "is_primary": True,
    }
    resp = await spar_client.post("/financial-addresses", json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()

    # last4 must be present and correct.
    assert body["account_no_last4"] == "7890"
    # Plaintext full account number must NOT appear anywhere in the response.
    assert "1234567890" not in str(body)
    # address_id, citizen_id and structural fields should be present.
    assert "address_id" in body
    assert body["citizen_id"] == str(cid)
    assert body["bank_name"] == "State Bank of India"
    assert body["ifsc"] == "SBIN0001234"
    assert body["is_primary"] is True


@pytest.mark.asyncio
async def test_list_addresses_for_citizen(
    spar_client: httpx.AsyncClient, session_factory: async_sessionmaker
) -> None:
    """Two POSTs → GET /financial-addresses/citizen/{id} returns both with last4 only."""
    async with session_factory() as s:
        cid = await _insert_citizen(s)

    addr1 = {
        "citizen_id": str(cid),
        "address_type": "bank_account",
        "account_no": "9876543210",
        "ifsc": "UTIB0001234",
        "bank_name": "Axis Bank",
        "is_primary": True,
    }
    addr2 = {
        "citizen_id": str(cid),
        "address_type": "upi",
        "upi_id": "citizen@oksbi",
        "is_primary": False,
    }

    r1 = await spar_client.post("/financial-addresses", json=addr1)
    r2 = await spar_client.post("/financial-addresses", json=addr2)
    assert r1.status_code == 201
    assert r2.status_code == 201

    resp = await spar_client.get(f"/financial-addresses/citizen/{cid}")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 2

    # Verify no plaintext account numbers in any response item.
    for item in items:
        assert "9876543210" not in str(item)
        assert "account_no_enc" not in item

    last4_values = {i["account_no_last4"] for i in items if i["account_no_last4"]}
    assert "3210" in last4_values


@pytest.mark.asyncio
async def test_account_no_decrypt_requires_consent(
    spar_client: httpx.AsyncClient, session_factory: async_sessionmaker
) -> None:
    """Without consent → 403; after inserting consent → 200 returns plaintext."""
    async with session_factory() as s:
        cid = await _insert_citizen(s)

    # Create a financial address with an account number.
    create_resp = await spar_client.post(
        "/financial-addresses",
        json={
            "citizen_id": str(cid),
            "address_type": "bank_account",
            "account_no": "1111222233334444",
            "ifsc": "HDFC0001234",
            "bank_name": "HDFC Bank",
        },
    )
    assert create_resp.status_code == 201
    address_id = create_resp.json()["address_id"]

    purpose = "spar_account_display"
    decrypt_body = {
        "purpose": purpose,
        "requester": "test-requester",
        "actor_type": "officer",
    }

    # Without consent → 403.
    no_consent_resp = await spar_client.post(
        f"/financial-addresses/{address_id}/account-no", json=decrypt_body
    )
    assert no_consent_resp.status_code == 403

    # Insert a valid consent record.
    async with session_factory() as s:
        await _insert_consent(s, cid, purpose, ["account_no"])

    # With consent → 200 and plaintext returned.
    with_consent_resp = await spar_client.post(
        f"/financial-addresses/{address_id}/account-no", json=decrypt_body
    )
    assert with_consent_resp.status_code == 200, with_consent_resp.text
    data = with_consent_resp.json()
    assert data["account_no"] == "1111222233334444"


@pytest.mark.asyncio
async def test_create_disbursement_returns_initiated(
    spar_client: httpx.AsyncClient, session_factory: async_sessionmaker
) -> None:
    """POST /disbursements defaults status='initiated'."""
    async with session_factory() as s:
        cid = await _insert_citizen(s)
        pid = await _insert_program(s)
        bid = await _insert_beneficiary(s, cid, pid)
        eid = await _insert_entitlement(s, bid)

    payload = {
        "entitlement_id": str(eid),
        "amount": "2500.00",
    }
    resp = await spar_client.post("/disbursements", json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "initiated"
    assert body["entitlement_id"] == str(eid)
    assert float(body["amount"]) == 2500.0
    assert body["completed_at"] is None
    assert "disbursement_id" in body


@pytest.mark.asyncio
async def test_patch_disbursement_success_sets_completed_at(
    spar_client: httpx.AsyncClient, session_factory: async_sessionmaker
) -> None:
    """PATCH /disbursements/{id}/status with status='success' → completed_at non-null."""
    async with session_factory() as s:
        cid = await _insert_citizen(s)
        pid = await _insert_program(s)
        bid = await _insert_beneficiary(s, cid, pid)
        eid = await _insert_entitlement(s, bid)

    create_resp = await spar_client.post(
        "/disbursements",
        json={"entitlement_id": str(eid), "amount": "1000.00"},
    )
    assert create_resp.status_code == 201
    did = create_resp.json()["disbursement_id"]

    patch_resp = await spar_client.patch(
        f"/disbursements/{did}/status",
        json={"status": "success", "pfms_ref": "PFMS-2026-0001"},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    body = patch_resp.json()
    assert body["status"] == "success"
    assert body["completed_at"] is not None
    assert body["pfms_ref"] == "PFMS-2026-0001"


@pytest.mark.asyncio
async def test_patch_disbursement_failed_with_reason(
    spar_client: httpx.AsyncClient, session_factory: async_sessionmaker
) -> None:
    """PATCH status='failed' + failure_reason='account_dormant' → GET reflects both."""
    async with session_factory() as s:
        cid = await _insert_citizen(s)
        pid = await _insert_program(s)
        bid = await _insert_beneficiary(s, cid, pid)
        eid = await _insert_entitlement(s, bid)

    create_resp = await spar_client.post(
        "/disbursements",
        json={"entitlement_id": str(eid), "amount": "750.00"},
    )
    assert create_resp.status_code == 201
    did = create_resp.json()["disbursement_id"]

    patch_resp = await spar_client.patch(
        f"/disbursements/{did}/status",
        json={"status": "failed", "failure_reason": "account_dormant"},
    )
    assert patch_resp.status_code == 200, patch_resp.text

    get_resp = await spar_client.get(f"/disbursements/{did}")
    assert get_resp.status_code == 200
    body = get_resp.json()
    assert body["status"] == "failed"
    assert body["failure_reason"] == "account_dormant"


@pytest.mark.asyncio
async def test_pending_payments_view(
    spar_client: httpx.AsyncClient, session_factory: async_sessionmaker
) -> None:
    """Insert citizen + beneficiary + pending entitlement → GET returns it in view."""
    async with session_factory() as s:
        cid = await _insert_citizen(s)
        pid = await _insert_program(s)
        bid = await _insert_beneficiary(s, cid, pid)
        await _insert_entitlement(s, bid, status="pending", amount="3000.00")

    resp = await spar_client.get(f"/citizens/{cid}/pending-payments")
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert len(items) >= 1

    item = items[0]
    assert item["citizen_id"] == str(cid)
    assert float(item["amount"]) == 3000.0
    # disbursement_status is None because no disbursement row exists yet.
    assert item["disbursement_status"] is None


@pytest.mark.asyncio
async def test_disbursement_unknown_entitlement_returns_422(
    spar_client: httpx.AsyncClient,
) -> None:
    """FK violation on entitlement_id → 422 (not 500)."""
    payload = {
        "entitlement_id": str(uuid.uuid4()),  # does not exist
        "amount": "100.00",
    }
    resp = await spar_client.post("/disbursements", json=payload)
    assert resp.status_code == 422
