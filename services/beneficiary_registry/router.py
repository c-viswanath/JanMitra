"""API routes for beneficiary-registry-service."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from shared.security.pii import ConsentRequiredError

from .deps import PiiKeyDep, SessionDep
from .service import (
    create_beneficiary,
    create_entitlement,
    create_id_mapping,
    get_beneficiary,
    get_entitlement,
    get_household_with_members,
    list_beneficiaries_for_citizen,
    lookup_id_mapping,
    patch_ekyc_status,
    read_ration_card_with_consent,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class BeneficiaryCreateRequest(BaseModel):
    citizen_id: uuid.UUID
    program_id: uuid.UUID
    enrolment_source: str | None = None
    status: Literal["pending", "active", "suspended", "exited", "rejected"] = "pending"


class BeneficiaryResponse(BaseModel):
    beneficiary_id: uuid.UUID
    citizen_id: uuid.UUID
    program_id: uuid.UUID
    enrolment_date: date
    enrolment_source: str | None = None
    status: str
    rejection_reason: str | None = None
    ekyc_status: str | None = None
    ekyc_done_at: Any | None = None
    last_verified_at: Any | None = None
    metadata: dict[str, Any] = {}

    model_config = {"from_attributes": True}


class BeneficiaryWithProgramResponse(BeneficiaryResponse):
    program_code: str | None = None
    program_name_en: str | None = None


class EkycPatchRequest(BaseModel):
    status: Literal["done", "failed", "expired"]


class EntitlementCreateRequest(BaseModel):
    beneficiary_id: uuid.UUID
    installment_no: int | None = None
    due_date: date | None = None
    amount: Decimal | None = None


class EntitlementResponse(BaseModel):
    entitlement_id: uuid.UUID
    beneficiary_id: uuid.UUID
    installment_no: int | None = None
    due_date: date | None = None
    amount: Decimal | None = None
    status: str
    metadata: dict[str, Any] = {}
    created_at: Any

    model_config = {"from_attributes": True}


class HouseholdMemberResponse(BaseModel):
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
    gram_panchayat: str | None = None
    pincode: str | None = None
    monthly_income: Decimal | None = None
    house_type: str | None = None
    created_at: Any
    members: list[HouseholdMemberResponse]

    model_config = {"from_attributes": True}


class RationCardRequest(BaseModel):
    purpose: str
    requester: str
    actor_type: Literal["citizen", "agent_ai", "officer", "system"] = "agent_ai"
    actor_id: str | None = None
    # head_citizen_id is required to gate the consent check.
    head_citizen_id: uuid.UUID


class RationCardResponse(BaseModel):
    ration_card_no: str
    ration_card_type: str | None = None


class IdMappingCreateRequest(BaseModel):
    citizen_id: uuid.UUID
    id_type: Literal[
        "aadhaar", "voter", "ration", "msk", "pan", "driving_license", "mosip"
    ]
    id_value: str
    verified: bool = False
    verification_source: str | None = None


class IdMappingResponse(BaseModel):
    mapping_id: uuid.UUID
    citizen_id: uuid.UUID
    id_type: str
    id_value_hash: str
    verified: bool
    verified_at: Any | None = None
    verification_source: str | None = None
    created_at: Any

    model_config = {"from_attributes": True}


class IdLookupRequest(BaseModel):
    id_type: Literal[
        "aadhaar", "voter", "ration", "msk", "pan", "driving_license", "mosip"
    ]
    id_value: str


class IdLookupResponse(BaseModel):
    mapping_id: uuid.UUID
    citizen_id: uuid.UUID
    verified: bool


# ---------------------------------------------------------------------------
# Beneficiary endpoints
# ---------------------------------------------------------------------------


@router.post("/beneficiaries", response_model=BeneficiaryResponse, status_code=201)
async def enrol_beneficiary(
    body: BeneficiaryCreateRequest, session: SessionDep
) -> Any:
    try:
        row = await create_beneficiary(
            session,
            citizen_id=body.citizen_id,
            program_id=body.program_id,
            enrolment_source=body.enrolment_source,
            status=body.status,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=422, detail=f"referential integrity error: {exc.orig}"
        ) from exc
    return row


@router.get("/beneficiaries/{beneficiary_id}", response_model=BeneficiaryResponse)
async def get_beneficiary_endpoint(
    beneficiary_id: uuid.UUID, session: SessionDep
) -> Any:
    row = await get_beneficiary(session, beneficiary_id)
    if row is None:
        raise HTTPException(status_code=404, detail="beneficiary not found")
    return row


@router.get(
    "/citizens/{citizen_id}/beneficiaries",
    response_model=list[BeneficiaryWithProgramResponse],
)
async def list_citizen_beneficiaries(
    citizen_id: uuid.UUID, session: SessionDep
) -> Any:
    return await list_beneficiaries_for_citizen(session, citizen_id)


@router.patch(
    "/beneficiaries/{beneficiary_id}/ekyc", response_model=BeneficiaryResponse
)
async def update_ekyc(
    beneficiary_id: uuid.UUID,
    body: EkycPatchRequest,
    session: SessionDep,
) -> Any:
    row = await patch_ekyc_status(session, beneficiary_id, body.status)
    if row is None:
        raise HTTPException(status_code=404, detail="beneficiary not found")
    await session.commit()
    return row


# ---------------------------------------------------------------------------
# Entitlement endpoints
# ---------------------------------------------------------------------------


@router.post("/entitlements", response_model=EntitlementResponse, status_code=201)
async def create_entitlement_endpoint(
    body: EntitlementCreateRequest, session: SessionDep
) -> Any:
    try:
        row = await create_entitlement(
            session,
            beneficiary_id=body.beneficiary_id,
            installment_no=body.installment_no,
            due_date=body.due_date,
            amount=body.amount,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=422, detail=f"referential integrity error: {exc.orig}"
        ) from exc
    return row


@router.get("/entitlements/{entitlement_id}", response_model=EntitlementResponse)
async def get_entitlement_endpoint(
    entitlement_id: uuid.UUID, session: SessionDep
) -> Any:
    row = await get_entitlement(session, entitlement_id)
    if row is None:
        raise HTTPException(status_code=404, detail="entitlement not found")
    return row


# ---------------------------------------------------------------------------
# Household endpoints
# ---------------------------------------------------------------------------


@router.get("/households/{household_id}", response_model=HouseholdResponse)
async def get_household_endpoint(
    household_id: uuid.UUID, session: SessionDep
) -> Any:
    row = await get_household_with_members(session, household_id)
    if row is None:
        raise HTTPException(status_code=404, detail="household not found")
    return row


@router.post(
    "/households/{household_id}/ration-card",
    response_model=RationCardResponse,
)
async def get_ration_card(
    household_id: uuid.UUID,
    body: RationCardRequest,
    session: SessionDep,
    pii_key: PiiKeyDep,
    request: Request,
) -> Any:
    """Consent-gated ration card number decrypt.

    The caller must supply the household's head_citizen_id (used to look up
    consent_records) plus a valid purpose + requester. A 403 is returned when
    no matching consent exists; 404 when the household doesn't exist.
    """
    # Verify household exists first to give a clean 404.
    hh = await get_household_with_members(session, household_id)
    if hh is None:
        raise HTTPException(status_code=404, detail="household not found")
    if hh.get("ration_card_no_enc") is None and hh.get("ration_card_type") is None:
        # Household has no ration card on file — return empty gracefully.
        return RationCardResponse(ration_card_no="", ration_card_type=None)

    ip_address = request.client.host if request.client else None

    try:
        result = await read_ration_card_with_consent(
            session,
            household_id=household_id,
            head_citizen_id=body.head_citizen_id,
            purpose=body.purpose,
            requester=body.requester,
            actor_type=body.actor_type,
            actor_id=body.actor_id,
            ip_address=ip_address,
            pii_key=pii_key,
        )
        await session.commit()
    except ConsentRequiredError as exc:
        await session.rollback()
        raise HTTPException(status_code=403, detail="consent_required") from exc
    except Exception as exc:
        await session.rollback()
        raise HTTPException(status_code=500, detail="pii_read_failed") from exc

    return RationCardResponse(
        ration_card_no=result["ration_card_no"],
        ration_card_type=result.get("ration_card_type") or None,
    )


# ---------------------------------------------------------------------------
# ID mapping endpoints
# ---------------------------------------------------------------------------


@router.post("/id-mappings", response_model=IdMappingResponse, status_code=201)
async def create_id_mapping_endpoint(
    body: IdMappingCreateRequest,
    session: SessionDep,
    pii_key: PiiKeyDep,
) -> Any:
    try:
        row = await create_id_mapping(
            session,
            citizen_id=body.citizen_id,
            id_type=body.id_type,
            id_value=body.id_value,
            verified=body.verified,
            verification_source=body.verification_source,
            pii_key=pii_key,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        detail = str(exc.orig) if exc.orig else str(exc)
        if "unique" in detail.lower() or "duplicate" in detail.lower():
            raise HTTPException(
                status_code=409, detail="id mapping already exists for this id_type + id_value"
            ) from exc
        raise HTTPException(
            status_code=422, detail=f"referential integrity error: {exc.orig}"
        ) from exc
    return row


@router.post("/id-mappings/lookup", response_model=IdLookupResponse)
async def lookup_id_mapping_endpoint(
    body: IdLookupRequest,
    session: SessionDep,
    request: Request,
) -> Any:
    """Hash id_value server-side and look up the mapping. Returns 404 if not found.

    POST (not GET) so plaintext Aadhaar/voter/ration values are never placed
    in URL query strings — which would be captured by uvicorn access logs and
    any TLS-terminating proxy. An audit_log row is written on every successful
    lookup.
    """
    ip_address = request.client.host if request.client else None
    row = await lookup_id_mapping(
        session,
        id_type=body.id_type,
        id_value=body.id_value,
        actor_type="system",
        actor_id=None,
        ip_address=ip_address,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="id mapping not found")
    await session.commit()
    return IdLookupResponse(
        mapping_id=row["mapping_id"],
        citizen_id=row["citizen_id"],
        verified=row["verified"],
    )
