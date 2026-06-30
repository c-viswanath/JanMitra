"""Database operations for social-registry-service.

All PII reads go through shared.security.pii.read_pii_with_consent.
All PII writes use pgp_sym_encrypt via raw SQL (same pattern as generate_citizens.py).
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from shared.security.pii import (
    PiiReadRequest,
    hash_phone,
    normalize_phone,
    read_pii_with_consent,
)


async def create_citizen(
    session: AsyncSession,
    *,
    full_name: str,
    full_name_odia: str | None,
    date_of_birth: date,
    gender: str,
    phone: str | None,
    preferred_language: str,
    district: str,
    block: str | None,
    gram_panchayat: str | None = None,
    village: str | None,
    pincode: str | None,
    caste_category: str,
    bpl_status: bool,
    household_id: uuid.UUID | None,
    citizen_id: uuid.UUID | None,
    pii_key: SecretStr,
) -> uuid.UUID:
    """Insert a new citizen row; return the assigned citizen_id."""
    cid = citizen_id or uuid.uuid4()
    key = pii_key.get_secret_value()

    phone_hash: str | None = None
    if phone:
        phone_hash = hash_phone(normalize_phone(phone))

    stmt = text(
        """
        INSERT INTO social_registry (
            citizen_id, full_name_enc, full_name_odia, date_of_birth, gender,
            phone_enc, phone_hash, preferred_language, district, block,
            gram_panchayat, village, pincode, caste_category, bpl_status, household_id
        ) VALUES (
            :cid,
            pgp_sym_encrypt(CAST(:full_name AS TEXT), :key),
            :full_name_odia,
            :dob, :gender,
            CASE WHEN CAST(:phone AS TEXT) IS NULL THEN NULL
                 ELSE pgp_sym_encrypt(CAST(:phone AS TEXT), :key) END,
            :phone_hash,
            :lang, :district, :block,
            :gram_panchayat, :village,
            :pincode, :caste, :bpl, :hid
        )
        """
    )
    await session.execute(
        stmt,
        {
            "cid": str(cid),
            "full_name": full_name,
            "key": key,
            "full_name_odia": full_name_odia,
            "dob": date_of_birth,
            "gender": gender,
            "phone": phone,
            "phone_hash": phone_hash,
            "lang": preferred_language,
            "district": district,
            "block": block,
            "gram_panchayat": gram_panchayat,
            "village": village,
            "pincode": pincode,
            "caste": caste_category,
            "bpl": bpl_status,
            "hid": str(household_id) if household_id else None,
        },
    )
    return cid


async def get_citizen(
    session: AsyncSession, citizen_id: uuid.UUID
) -> dict[str, Any] | None:
    """Return non-PII fields for a citizen. Encrypted columns are excluded."""
    result = await session.execute(
        text(
            """
            SELECT citizen_id, full_name_odia, date_of_birth, gender,
                   phone_hash, preferred_language, district, block,
                   gram_panchayat, village, pincode, caste_category,
                   disability_status, pwd_certificate_no, bpl_status,
                   household_id, created_at, updated_at, source
            FROM social_registry
            WHERE citizen_id = CAST(:cid AS UUID)
            """
        ),
        {"cid": str(citizen_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def find_by_phone_hash(
    session: AsyncSession, phone_hash: str
) -> dict[str, Any] | None:
    """Lookup a citizen by their phone SHA-256 hash."""
    result = await session.execute(
        text(
            """
            SELECT citizen_id, full_name_odia, date_of_birth, gender,
                   phone_hash, preferred_language, district, block,
                   gram_panchayat, village, pincode, caste_category,
                   disability_status, pwd_certificate_no, bpl_status,
                   household_id, created_at, updated_at, source
            FROM social_registry
            WHERE phone_hash = :ph
            """
        ),
        {"ph": phone_hash},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def read_pii(
    session: AsyncSession,
    *,
    citizen_id: uuid.UUID,
    table: str,
    fields: list[str],
    purpose: str,
    requester: str,
    actor_type: str,
    pii_key: SecretStr,
    id_type: str | None = None,
) -> dict[str, str]:
    """Consent-gated PII read; delegates entirely to shared.security.pii."""
    request = PiiReadRequest(
        citizen_id=citizen_id,
        table=table,  # type: ignore[arg-type]
        fields=tuple(fields),
        purpose=purpose,
        requester=requester,
        actor_type=actor_type,  # type: ignore[arg-type]
        actor_id=None,
        id_type=id_type,
    )
    return await read_pii_with_consent(session, request, pii_key)


async def get_household(
    session: AsyncSession, household_id: uuid.UUID
) -> dict[str, Any] | None:
    """Return household row + member list (no PII fields)."""
    h_result = await session.execute(
        text(
            """
            SELECT household_id, head_citizen_id, ration_card_type,
                   address_line1, address_line2, district, block,
                   pincode, house_type, created_at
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
            """
        ),
        {"hid": str(household_id)},
    )
    members = [dict(r) for r in m_result.mappings().all()]
    return {**dict(h_row), "members": members}
