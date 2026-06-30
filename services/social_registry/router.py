"""API routes for social-registry-service."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from shared.security.pii import hash_phone, normalize_phone

from .deps import PiiKeyDep, SessionDep
from .service import (
    create_citizen,
    find_by_phone_hash,
    get_citizen,
    get_household,
    read_pii,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class CitizenCreateRequest(BaseModel):
    citizen_id: uuid.UUID | None = None
    full_name: str
    full_name_odia: str | None = None
    date_of_birth: date
    gender: Literal["M", "F", "O"]
    phone: str | None = None
    preferred_language: str = "or"
    district: str
    block: str | None = None
    gram_panchayat: str | None = None
    village: str | None = None
    pincode: str | None = None
    caste_category: str = "GEN"
    bpl_status: bool = False
    household_id: uuid.UUID | None = None


class CitizenResponse(BaseModel):
    citizen_id: uuid.UUID
    full_name_odia: str | None = None
    date_of_birth: date
    gender: str | None = None
    phone_hash: str | None = None
    preferred_language: str | None = None
    district: str
    block: str | None = None
    gram_panchayat: str | None = None
    village: str | None = None
    pincode: str | None = None
    caste_category: str | None = None
    disability_status: bool = False
    pwd_certificate_no: str | None = None
    bpl_status: bool = False
    household_id: uuid.UUID | None = None
    created_at: datetime
    source: str | None = None

    model_config = {"from_attributes": True}


class PiiReadRequest(BaseModel):
    fields: list[str]
    purpose: str
    requester: str
    actor_type: Literal["citizen", "agent_ai", "officer", "system"] = "agent_ai"
    id_type: str | None = None


class HouseholdMember(BaseModel):
    citizen_id: uuid.UUID
    relationship_to_head: str | None = None

    model_config = {"from_attributes": True}


class HouseholdResponse(BaseModel):
    household_id: uuid.UUID
    head_citizen_id: uuid.UUID | None = None
    ration_card_type: str | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    district: str
    block: str | None = None
    pincode: str | None = None
    house_type: str | None = None
    created_at: datetime
    members: list[HouseholdMember]

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/citizens", response_model=dict[str, str], status_code=201)
async def create_citizen_endpoint(
    body: CitizenCreateRequest,
    session: SessionDep,
    pii_key: PiiKeyDep,
) -> dict[str, str]:
    cid = await create_citizen(
        session,
        full_name=body.full_name,
        full_name_odia=body.full_name_odia,
        date_of_birth=body.date_of_birth,
        gender=body.gender,
        phone=body.phone,
        preferred_language=body.preferred_language,
        district=body.district,
        block=body.block,
        gram_panchayat=body.gram_panchayat,
        village=body.village,
        pincode=body.pincode,
        caste_category=body.caste_category,
        bpl_status=body.bpl_status,
        household_id=body.household_id,
        citizen_id=body.citizen_id,
        pii_key=pii_key,
    )
    await session.commit()
    return {"citizen_id": str(cid)}


@router.get("/citizens/{citizen_id}", response_model=CitizenResponse)
async def get_citizen_endpoint(
    citizen_id: uuid.UUID, session: SessionDep
) -> Any:
    row = await get_citizen(session, citizen_id)
    if row is None:
        raise HTTPException(status_code=404, detail="citizen not found")
    return row


@router.get("/citizens/lookup", response_model=CitizenResponse)
async def lookup_by_phone(
    phone: str = Query(..., description="Plaintext phone; hashed server-side"),
    session: SessionDep = ...,  # type: ignore[assignment]
) -> Any:
    try:
        ph = hash_phone(normalize_phone(phone))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid phone format") from exc
    row = await find_by_phone_hash(session, ph)
    if row is None:
        raise HTTPException(status_code=404, detail="citizen not found")
    return row


@router.post("/citizens/{citizen_id}/pii", response_model=dict[str, str])
async def read_citizen_pii(
    citizen_id: uuid.UUID,
    body: PiiReadRequest,
    session: SessionDep,
    pii_key: PiiKeyDep,
) -> dict[str, str]:
    """Consent-gated PII read. Returns decrypted field values for authorised callers."""
    try:
        return await read_pii(
            session,
            citizen_id=citizen_id,
            table="social_registry",
            fields=body.fields,
            purpose=body.purpose,
            requester=body.requester,
            actor_type=body.actor_type,
            pii_key=pii_key,
            id_type=body.id_type,
        )
    except Exception as exc:
        msg = str(exc)
        if "consent" in msg.lower():
            raise HTTPException(status_code=403, detail="consent_required") from exc
        raise HTTPException(status_code=500, detail="pii_read_failed") from exc


@router.get("/households/{household_id}", response_model=HouseholdResponse)
async def get_household_endpoint(
    household_id: uuid.UUID, session: SessionDep
) -> Any:
    row = await get_household(session, household_id)
    if row is None:
        raise HTTPException(status_code=404, detail="household not found")
    return row
