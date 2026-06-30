"""Database operations for beneficiary-registry-service.

All PII reads go through shared.security.pii.read_pii_with_consent.
All PII writes use pgp_sym_encrypt via raw SQL.

NOTE on households PII: read_pii_with_consent._PHASE_1_TABLES does NOT include
'households' (it raises NotImplementedError for Phase 2). For the ration-card
endpoint we therefore inline the same consent-check + decrypt + audit_log
pattern manually, using the household_id as the resource_id.
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from shared.security.pii import (
    ConsentRequiredError,
    check_consent,
    encrypt_pii,
    hash_id,
    pii_decrypt_total,
)

# ---------------------------------------------------------------------------
# beneficiary_registry
# ---------------------------------------------------------------------------


async def create_beneficiary(
    session: AsyncSession,
    *,
    citizen_id: uuid.UUID,
    program_id: uuid.UUID,
    enrolment_source: str | None,
    status: str = "pending",
) -> dict[str, Any]:
    """Insert a new beneficiary row; return the inserted record."""
    bid = uuid.uuid4()
    stmt = text(
        """
        INSERT INTO beneficiary_registry (
            beneficiary_id, citizen_id, program_id,
            enrolment_date, enrolment_source, status
        ) VALUES (
            :bid, CAST(:cid AS UUID), CAST(:pid AS UUID),
            CURRENT_DATE, :src, :status
        )
        RETURNING beneficiary_id, citizen_id, program_id,
                  enrolment_date, enrolment_source, status,
                  rejection_reason, ekyc_status, ekyc_done_at,
                  last_verified_at, metadata
        """
    )
    result = await session.execute(
        stmt,
        {
            "bid": str(bid),
            "cid": str(citizen_id),
            "pid": str(program_id),
            "src": enrolment_source,
            "status": status,
        },
    )
    row = result.mappings().first()
    return dict(row) if row else {}


async def get_beneficiary(
    session: AsyncSession, beneficiary_id: uuid.UUID
) -> dict[str, Any] | None:
    result = await session.execute(
        text(
            """
            SELECT beneficiary_id, citizen_id, program_id,
                   enrolment_date, enrolment_source, status,
                   rejection_reason, ekyc_status, ekyc_done_at,
                   last_verified_at, metadata
            FROM beneficiary_registry
            WHERE beneficiary_id = CAST(:bid AS UUID)
            """
        ),
        {"bid": str(beneficiary_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def list_beneficiaries_for_citizen(
    session: AsyncSession, citizen_id: uuid.UUID
) -> list[dict[str, Any]]:
    """Return all beneficiary rows for a citizen, joined with program code + name_en."""
    result = await session.execute(
        text(
            """
            SELECT b.beneficiary_id, b.citizen_id, b.program_id,
                   b.enrolment_date, b.enrolment_source, b.status,
                   b.rejection_reason, b.ekyc_status, b.ekyc_done_at,
                   b.last_verified_at, b.metadata,
                   p.code AS program_code, p.name_en AS program_name_en
            FROM beneficiary_registry b
            JOIN programs p ON p.program_id = b.program_id
            WHERE b.citizen_id = CAST(:cid AS UUID)
            ORDER BY b.enrolment_date DESC
            """
        ),
        {"cid": str(citizen_id)},
    )
    return [dict(r) for r in result.mappings().all()]


async def patch_ekyc_status(
    session: AsyncSession,
    beneficiary_id: uuid.UUID,
    ekyc_status: Literal["done", "failed", "expired"],
) -> dict[str, Any] | None:
    """Update ekyc_status; set ekyc_done_at = now() when status is 'done'."""
    now_val: datetime | None = datetime.now(UTC) if ekyc_status == "done" else None
    result = await session.execute(
        text(
            """
            UPDATE beneficiary_registry
               SET ekyc_status = :ekyc_status,
                   ekyc_done_at = CASE WHEN :ekyc_status = 'done'
                                       THEN CAST(:now AS TIMESTAMPTZ)
                                       ELSE ekyc_done_at END,
                   last_verified_at = CAST(:now AS TIMESTAMPTZ)
             WHERE beneficiary_id = CAST(:bid AS UUID)
            RETURNING beneficiary_id, citizen_id, program_id,
                      enrolment_date, enrolment_source, status,
                      rejection_reason, ekyc_status, ekyc_done_at,
                      last_verified_at, metadata
            """
        ),
        {"ekyc_status": ekyc_status, "now": now_val, "bid": str(beneficiary_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# entitlements
# ---------------------------------------------------------------------------


async def create_entitlement(
    session: AsyncSession,
    *,
    beneficiary_id: uuid.UUID,
    installment_no: int | None,
    due_date: date | None,
    amount: Decimal | None,
) -> dict[str, Any]:
    eid = uuid.uuid4()
    result = await session.execute(
        text(
            """
            INSERT INTO entitlements (
                entitlement_id, beneficiary_id, installment_no, due_date, amount
            ) VALUES (
                :eid, CAST(:bid AS UUID), :installment_no, :due_date, :amount
            )
            RETURNING entitlement_id, beneficiary_id, installment_no,
                      due_date, amount, status, metadata, created_at
            """
        ),
        {
            "eid": str(eid),
            "bid": str(beneficiary_id),
            "installment_no": installment_no,
            "due_date": due_date,
            "amount": amount,
        },
    )
    row = result.mappings().first()
    return dict(row) if row else {}


async def get_entitlement(
    session: AsyncSession, entitlement_id: uuid.UUID
) -> dict[str, Any] | None:
    result = await session.execute(
        text(
            """
            SELECT entitlement_id, beneficiary_id, installment_no,
                   due_date, amount, status, metadata, created_at
            FROM entitlements
            WHERE entitlement_id = CAST(:eid AS UUID)
            """
        ),
        {"eid": str(entitlement_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# households (read-only; no PII decrypted here except via ration-card endpoint)
# ---------------------------------------------------------------------------


async def get_household_with_members(
    session: AsyncSession, household_id: uuid.UUID
) -> dict[str, Any] | None:
    """Return household basic info + member list. No encrypted fields are decrypted."""
    h_result = await session.execute(
        text(
            """
            SELECT household_id, head_citizen_id, ration_card_type,
                   address_line1, address_line2, district, block,
                   gram_panchayat, pincode, monthly_income, house_type, created_at
            FROM households
            WHERE household_id = CAST(:hid AS UUID)
            """
        ),
        {"hid": str(household_id)},
    )
    h_row = h_result.mappings().first()
    if not h_row:
        return None

    m_result = await session.execute(
        text(
            """
            SELECT citizen_id, relationship_to_head
            FROM household_members
            WHERE household_id = CAST(:hid AS UUID)
            ORDER BY relationship_to_head
            """
        ),
        {"hid": str(household_id)},
    )
    members = [dict(r) for r in m_result.mappings().all()]
    return {**dict(h_row), "members": members}


async def read_ration_card_with_consent(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    head_citizen_id: uuid.UUID,
    purpose: str,
    requester: str,
    actor_type: Literal["citizen", "agent_ai", "officer", "system"],
    actor_id: str | None,
    ip_address: str | None,
    pii_key: SecretStr,
) -> dict[str, str]:
    """Consent-gated decrypt of ration_card_no_enc for a household.

    Inlines the consent-check + decrypt + audit_log pattern because
    read_pii_with_consent._PHASE_1_TABLES does not cover 'households'
    (Phase 2 boundary). The consent check uses head_citizen_id as the
    citizen identity.

    Raises ConsentRequiredError if no valid consent exists.
    """
    fields = ("ration_card_no",)

    # Step 1 — consent gate on head_citizen_id.
    consent_id = await check_consent(session, head_citizen_id, purpose, fields)
    if consent_id is None:
        pii_decrypt_total.labels(
            purpose=purpose, table="households", status="error"
        ).inc()
        raise ConsentRequiredError(
            f"no valid consent for purpose={purpose!r} on table='households'"
        )

    # Step 2 — audit log row (before decrypt; see pii.py §3 rationale).
    await _write_household_audit_row(
        session,
        household_id=household_id,
        consent_id=consent_id,
        purpose=purpose,
        requester=requester,
        actor_type=actor_type,
        actor_id=actor_id,
        ip_address=ip_address,
        fields=fields,
    )

    # Step 3 — decrypt.
    resolved_key = pii_key.get_secret_value()
    result = await session.execute(
        text(
            """
            SELECT pgp_sym_decrypt(ration_card_no_enc, :key) AS ration_card_no,
                   ration_card_type
            FROM households
            WHERE household_id = CAST(:hid AS UUID)
            """
        ),
        {"key": resolved_key, "hid": str(household_id)},
    )
    row = result.first()
    if row is None:
        pii_decrypt_total.labels(
            purpose=purpose, table="households", status="error"
        ).inc()
        raise ConsentRequiredError("no households row found for household_id")

    pii_decrypt_total.labels(
        purpose=purpose, table="households", status="success"
    ).inc()

    raw_val = row.ration_card_no
    if raw_val is None:
        ration_card_no = ""
    elif isinstance(raw_val, (bytes, bytearray, memoryview)):
        ration_card_no = bytes(raw_val).decode("utf-8")
    else:
        ration_card_no = str(raw_val)

    return {
        "ration_card_no": ration_card_no,
        "ration_card_type": row.ration_card_type or "",
    }


async def _write_household_audit_row(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    consent_id: uuid.UUID,
    purpose: str,
    requester: str,
    actor_type: str,
    actor_id: str | None,
    ip_address: str | None,
    fields: tuple[str, ...],
) -> None:
    payload = {"fields": list(fields), "requester": requester}
    stmt = text(
        """
        INSERT INTO audit_log (
            actor_type, actor_id, action, resource_type, resource_id,
            purpose, consent_id, ip_address, payload
        ) VALUES (
            :actor_type, :actor_id, 'read', 'households', :resource_id,
            :purpose, :consent_id,
            CAST(:ip_address AS INET),
            CAST(:payload AS JSONB)
        )
        """
    )
    await session.execute(
        stmt,
        {
            "actor_type": actor_type,
            "actor_id": actor_id,
            "resource_id": str(household_id),
            "purpose": purpose,
            "consent_id": str(consent_id),
            "ip_address": ip_address or None,
            "payload": json.dumps(payload),
        },
    )


# ---------------------------------------------------------------------------
# id_mappings
# ---------------------------------------------------------------------------


async def create_id_mapping(
    session: AsyncSession,
    *,
    citizen_id: uuid.UUID,
    id_type: str,
    id_value: str,
    verified: bool,
    verification_source: str | None,
    pii_key: SecretStr,
) -> dict[str, Any]:
    """Encrypt id_value and insert into id_mappings. Return the new row."""
    mid = uuid.uuid4()
    id_value_hash = hash_id(id_value)
    id_value_enc = await encrypt_pii(session, id_value, pii_key)

    result = await session.execute(
        text(
            """
            INSERT INTO id_mappings (
                mapping_id, citizen_id, id_type,
                id_value_enc, id_value_hash,
                verified, verification_source
            ) VALUES (
                :mid, CAST(:cid AS UUID), :id_type,
                :enc, :hash,
                :verified, :vsrc
            )
            RETURNING mapping_id, citizen_id, id_type,
                      id_value_enc, id_value_hash,
                      verified, verified_at, verification_source, created_at
            """
        ),
        {
            "mid": str(mid),
            "cid": str(citizen_id),
            "id_type": id_type,
            "enc": id_value_enc,
            "hash": id_value_hash,
            "verified": verified,
            "vsrc": verification_source,
        },
    )
    row = result.mappings().first()
    return dict(row) if row else {}


async def lookup_id_mapping(
    session: AsyncSession,
    *,
    id_type: str,
    id_value: str,
    actor_type: str,
    actor_id: str | None,
    ip_address: str | None,
) -> dict[str, Any] | None:
    """Look up an id_mapping by (id_type, sha256(id_value)).

    On success, writes an audit_log row (no consent gate required for lookup —
    the caller only learns citizen_id + mapping_id + verified flag, not the
    decrypted id_value). Returns None if not found.
    """
    id_value_hash = hash_id(id_value)
    result = await session.execute(
        text(
            """
            SELECT mapping_id, citizen_id, id_type,
                   id_value_hash, verified, verified_at,
                   verification_source, created_at
            FROM id_mappings
            WHERE id_type = :id_type AND id_value_hash = :hash
            """
        ),
        {"id_type": id_type, "hash": id_value_hash},
    )
    row = result.mappings().first()
    if row is None:
        return None

    mapping = dict(row)

    # Write audit row for the lookup (non-decrypting, structural access).
    payload = {"id_type": id_type, "lookup": True}
    await session.execute(
        text(
            """
            INSERT INTO audit_log (
                actor_type, actor_id, action, resource_type, resource_id,
                purpose, consent_id, ip_address, payload
            ) VALUES (
                :actor_type, :actor_id, 'lookup', 'id_mappings', :resource_id,
                'id_lookup', NULL,
                CAST(:ip_address AS INET),
                CAST(:payload AS JSONB)
            )
            """
        ),
        {
            "actor_type": actor_type,
            "actor_id": actor_id,
            "resource_id": str(mapping["citizen_id"]),
            "ip_address": ip_address or None,
            "payload": json.dumps(payload),
        },
    )
    return mapping
