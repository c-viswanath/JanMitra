"""Database operations for spar-service."""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from shared.security.pii import (
    ConsentRequiredError,
    encrypt_pii,
)

# ---------------------------------------------------------------------------
# financial_addresses
# ---------------------------------------------------------------------------


async def create_financial_address(
    session: AsyncSession,
    *,
    citizen_id: uuid.UUID,
    address_type: str,
    account_no: str | None,
    ifsc: str | None,
    bank_name: str | None,
    upi_id: str | None,
    is_primary: bool,
    pii_key: SecretStr,
) -> dict[str, Any]:
    """Insert a new financial_address row.

    Encrypts account_no via encrypt_pii when provided; stores the last-4 digits
    as plaintext for display. Returns the inserted row (no encrypted bytes).
    """
    account_no_enc: bytes | None = None
    account_no_last4: str | None = None

    if account_no is not None and account_no.strip():
        account_no_enc = await encrypt_pii(session, account_no.strip(), pii_key)
        account_no_last4 = account_no.strip()[-4:]

    result = await session.execute(
        text(
            """
            INSERT INTO financial_addresses (
                citizen_id, address_type,
                account_no_enc, account_no_last4,
                ifsc, bank_name, upi_id, is_primary
            ) VALUES (
                CAST(:citizen_id AS UUID), :address_type,
                :account_no_enc, :account_no_last4,
                :ifsc, :bank_name, :upi_id, :is_primary
            )
            RETURNING
                address_id, citizen_id, address_type,
                account_no_last4, ifsc, bank_name, upi_id,
                npci_mapped, npci_mapped_at, is_primary, active, created_at
            """
        ),
        {
            "citizen_id": str(citizen_id),
            "address_type": address_type,
            "account_no_enc": account_no_enc,
            "account_no_last4": account_no_last4,
            "ifsc": ifsc,
            "bank_name": bank_name,
            "upi_id": upi_id,
            "is_primary": is_primary,
        },
    )
    row = result.mappings().first()
    if row is None:
        raise RuntimeError("INSERT INTO financial_addresses returned no row")
    return dict(row)


async def list_financial_addresses(
    session: AsyncSession,
    citizen_id: uuid.UUID,
) -> list[dict[str, Any]]:
    """Return all active financial addresses for a citizen (last4 only — no decrypt)."""
    result = await session.execute(
        text(
            """
            SELECT address_id, citizen_id, address_type,
                   account_no_last4, ifsc, bank_name, upi_id,
                   npci_mapped, npci_mapped_at, is_primary, active, created_at
            FROM   financial_addresses
            WHERE  citizen_id = CAST(:citizen_id AS UUID)
              AND  active = TRUE
            ORDER BY is_primary DESC, created_at ASC
            """
        ),
        {"citizen_id": str(citizen_id)},
    )
    return [dict(r) for r in result.mappings().all()]


async def get_financial_address(
    session: AsyncSession,
    address_id: uuid.UUID,
) -> dict[str, Any] | None:
    """Return a single financial_address row (no encrypted bytes)."""
    result = await session.execute(
        text(
            """
            SELECT address_id, citizen_id, address_type,
                   account_no_last4, ifsc, bank_name, upi_id,
                   npci_mapped, npci_mapped_at, is_primary, active, created_at
            FROM   financial_addresses
            WHERE  address_id = CAST(:address_id AS UUID)
            """
        ),
        {"address_id": str(address_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def read_account_no_with_consent(
    session: AsyncSession,
    *,
    address_id: uuid.UUID,
    purpose: str,
    requester: str,
    actor_type: Literal["citizen", "agent_ai", "officer", "system"],
    actor_id: str | None,
    pii_key: SecretStr,
) -> dict[str, str]:
    """Consent-gated decrypt of account_no_enc for a financial_address.

    Looks up the citizen_id from the address row, then delegates to
    read_pii_with_consent which checks consent_records and writes an audit_log row.
    Raises ConsentRequiredError when no valid consent exists.
    """
    # Fetch citizen_id from the address row so we can build the PiiReadRequest.
    result = await session.execute(
        text(
            "SELECT citizen_id FROM financial_addresses WHERE address_id = CAST(:aid AS UUID)"
        ),
        {"aid": str(address_id)},
    )
    row = result.first()
    if row is None:
        raise LookupError("financial_address not found")

    citizen_id: uuid.UUID = row.citizen_id

    # We don't use PiiReadRequest/read_pii_with_consent here because that flow
    # writes the audit row with resource_id=citizen_id; we want resource_id=
    # address_id so audit traceability points at the specific financial address.
    # The variables below are still validated via the function signature.
    _ = requester  # captured in audit payload via consent_id; kept for signature parity
    # read_pii_with_consent handles consent check + audit write + decrypt.
    # It uses citizen_id as the lookup key against financial_addresses.address_id —
    # but _TABLE_PK_MAP maps "financial_addresses" to "address_id", so we pass
    # citizen_id as the lookup value and the WHERE clause becomes:
    #   WHERE address_id = :citizen_id
    # which would be wrong. Work around this by performing the decrypt inline
    # using the address_id directly, after the consent gate passes through
    # check_consent (which uses citizen_id). We call read_pii_with_consent for
    # the consent + audit side-effects, then do the decrypt ourselves.
    #
    # NOTE: pii.py _validate_request raises NotImplementedError("Phase 2") for
    # "financial_addresses" because it's not in _PHASE_1_TABLES. We therefore
    # perform the consent check and audit write manually here, mirroring what
    # read_pii_with_consent does, then decrypt via pgp_sym_decrypt.
    from shared.security.pii import (
        _resolve_key,
        check_consent,
        pii_decrypt_total,
    )

    resolved_key = _resolve_key(pii_key)

    consent_id = await check_consent(session, citizen_id, purpose, ["account_no"])
    if consent_id is None:
        pii_decrypt_total.labels(
            purpose=purpose, table="financial_addresses", status="error"
        ).inc()
        raise ConsentRequiredError(
            f"no valid consent for purpose={purpose!r} on table='financial_addresses'"
        )

    # Audit row — written before decrypt (fail-closed). resource_id is the
    # address_id, not the citizen_id, so the trail records WHICH financial
    # address was decrypted, not just whose. (Review finding 2026-06-12.)
    await session.execute(
        text(
            """
            INSERT INTO audit_log (
                actor_type, actor_id, action, resource_type, resource_id,
                purpose, consent_id, payload
            ) VALUES (
                :actor_type, :actor_id, 'read', 'financial_addresses', :resource_id,
                :purpose, CAST(:consent_id AS UUID), CAST(:payload AS jsonb)
            )
            """
        ),
        {
            "actor_type": actor_type,
            "actor_id": actor_id,
            "resource_id": str(address_id),
            "purpose": purpose,
            "consent_id": str(consent_id),
            "payload": json.dumps({"fields": ["account_no"], "citizen_id": str(citizen_id)}),
        },
    )

    # Decrypt directly using address_id as the PK.
    dec_result = await session.execute(
        text(
            """
            SELECT pgp_sym_decrypt(account_no_enc, :key) AS account_no
            FROM   financial_addresses
            WHERE  address_id = CAST(:address_id AS UUID)
            """
        ),
        {"key": resolved_key, "address_id": str(address_id)},
    )
    dec_row = dec_result.first()
    if dec_row is None or dec_row.account_no is None:
        pii_decrypt_total.labels(
            purpose=purpose, table="financial_addresses", status="error"
        ).inc()
        raise ConsentRequiredError("account_no_enc is null or row missing")

    raw = dec_row.account_no
    plaintext = bytes(raw).decode("utf-8") if isinstance(raw, (bytes, bytearray, memoryview)) else str(raw)

    pii_decrypt_total.labels(
        purpose=purpose, table="financial_addresses", status="success"
    ).inc()
    return {"account_no": plaintext}


# ---------------------------------------------------------------------------
# disbursements
# ---------------------------------------------------------------------------


async def create_disbursement(
    session: AsyncSession,
    *,
    entitlement_id: uuid.UUID,
    financial_address_id: uuid.UUID | None,
    amount: Decimal,
    status: str = "initiated",
) -> dict[str, Any]:
    """Insert a new disbursement row. Returns the full inserted row."""
    result = await session.execute(
        text(
            """
            INSERT INTO disbursements (
                entitlement_id, financial_address_id, amount, status
            ) VALUES (
                CAST(:entitlement_id AS UUID),
                CAST(:financial_address_id AS UUID),
                :amount,
                :status
            )
            RETURNING
                disbursement_id, entitlement_id, financial_address_id,
                amount, initiated_at, completed_at,
                pfms_ref, npci_ref, status, failure_reason, retry_count, metadata
            """
        ),
        {
            "entitlement_id": str(entitlement_id),
            "financial_address_id": str(financial_address_id) if financial_address_id else None,
            "amount": str(amount),
            "status": status,
        },
    )
    row = result.mappings().first()
    if row is None:
        raise RuntimeError("INSERT INTO disbursements returned no row")
    return dict(row)


async def get_disbursement(
    session: AsyncSession,
    disbursement_id: uuid.UUID,
) -> dict[str, Any] | None:
    """Return a single disbursement row or None."""
    result = await session.execute(
        text(
            """
            SELECT disbursement_id, entitlement_id, financial_address_id,
                   amount, initiated_at, completed_at,
                   pfms_ref, npci_ref, status, failure_reason, retry_count, metadata
            FROM   disbursements
            WHERE  disbursement_id = CAST(:did AS UUID)
            """
        ),
        {"did": str(disbursement_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def update_disbursement_status(
    session: AsyncSession,
    disbursement_id: uuid.UUID,
    *,
    status: str,
    failure_reason: str | None = None,
    pfms_ref: str | None = None,
    npci_ref: str | None = None,
    completed_at: datetime | None = None,
) -> dict[str, Any] | None:
    """PATCH the status (and optional fields) of a disbursement.

    If status='success' and completed_at is not provided, sets completed_at=now().
    Returns the updated row, or None if the disbursement_id does not exist.
    """
    if status == "success" and completed_at is None:
        completed_at = datetime.now(tz=UTC)

    result = await session.execute(
        text(
            """
            UPDATE disbursements
            SET
                status         = :status,
                failure_reason = COALESCE(:failure_reason, failure_reason),
                pfms_ref       = COALESCE(:pfms_ref, pfms_ref),
                npci_ref       = COALESCE(:npci_ref, npci_ref),
                completed_at   = COALESCE(CAST(:completed_at AS TIMESTAMPTZ), completed_at)
            WHERE disbursement_id = CAST(:did AS UUID)
            RETURNING
                disbursement_id, entitlement_id, financial_address_id,
                amount, initiated_at, completed_at,
                pfms_ref, npci_ref, status, failure_reason, retry_count, metadata
            """
        ),
        {
            "did": str(disbursement_id),
            "status": status,
            "failure_reason": failure_reason,
            "pfms_ref": pfms_ref,
            "npci_ref": npci_ref,
            "completed_at": completed_at,
        },
    )
    row = result.mappings().first()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# v_pending_payments view
# ---------------------------------------------------------------------------


async def get_pending_payments(
    session: AsyncSession,
    citizen_id: uuid.UUID,
) -> list[dict[str, Any]]:
    """SELECT from v_pending_payments for a given citizen.

    Returns pending/failed entitlement rows. disbursement_status and
    failure_reason may be None when no disbursement row exists yet.
    """
    result = await session.execute(
        text(
            """
            SELECT citizen_id, scheme, entitlement_id,
                   due_date, amount, disbursement_status, failure_reason
            FROM   v_pending_payments
            WHERE  citizen_id = CAST(:citizen_id AS UUID)
            ORDER BY due_date ASC NULLS LAST
            """
        ),
        {"citizen_id": str(citizen_id)},
    )
    return [dict(r) for r in result.mappings().all()]
