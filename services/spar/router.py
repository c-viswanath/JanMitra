"""API routes for spar-service."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from shared.security.pii import ConsentRequiredError

from .deps import PiiKeyDep, SessionDep
from .service import (
    create_disbursement,
    create_financial_address,
    get_disbursement,
    get_pending_payments,
    list_financial_addresses,
    read_account_no_with_consent,
    update_disbursement_status,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class FinancialAddressCreateRequest(BaseModel):
    citizen_id: uuid.UUID
    address_type: Literal["bank_account", "upi", "mobile_wallet"]
    account_no: str | None = None
    ifsc: str | None = None
    bank_name: str | None = None
    upi_id: str | None = None
    is_primary: bool = False


class FinancialAddressResponse(BaseModel):
    address_id: uuid.UUID
    citizen_id: uuid.UUID
    address_type: str
    account_no_last4: str | None = None
    ifsc: str | None = None
    bank_name: str | None = None
    upi_id: str | None = None
    npci_mapped: bool = False
    npci_mapped_at: datetime | None = None
    is_primary: bool = False
    active: bool = True
    created_at: datetime

    model_config = {"from_attributes": True}


class AccountNoReadRequest(BaseModel):
    purpose: str
    requester: str
    actor_type: Literal["citizen", "agent_ai", "officer", "system"] = "agent_ai"
    actor_id: str | None = None


class DisbursementCreateRequest(BaseModel):
    entitlement_id: uuid.UUID
    financial_address_id: uuid.UUID | None = None
    amount: Decimal
    status: Literal[
        "initiated", "processing", "success", "failed", "reversed", "on-hold"
    ] = "initiated"


class DisbursementResponse(BaseModel):
    disbursement_id: uuid.UUID
    entitlement_id: uuid.UUID
    financial_address_id: uuid.UUID | None = None
    amount: Decimal
    initiated_at: datetime
    completed_at: datetime | None = None
    pfms_ref: str | None = None
    npci_ref: str | None = None
    status: str
    failure_reason: str | None = None
    retry_count: int = 0
    metadata: dict[str, Any] = {}

    model_config = {"from_attributes": True}


class DisbursementStatusPatchRequest(BaseModel):
    status: Literal[
        "initiated", "processing", "success", "failed", "reversed", "on-hold"
    ]
    failure_reason: str | None = None
    pfms_ref: str | None = None
    npci_ref: str | None = None
    completed_at: datetime | None = None


class PendingPaymentResponse(BaseModel):
    citizen_id: uuid.UUID
    scheme: str
    entitlement_id: uuid.UUID
    due_date: Any | None = None   # date or None
    amount: Decimal | None = None
    disbursement_status: str | None = None
    failure_reason: str | None = None

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# financial_addresses endpoints
# ---------------------------------------------------------------------------


@router.post("/financial-addresses", response_model=FinancialAddressResponse, status_code=201)
async def create_financial_address_endpoint(
    body: FinancialAddressCreateRequest,
    session: SessionDep,
    pii_key: PiiKeyDep,
) -> Any:
    try:
        row = await create_financial_address(
            session,
            citizen_id=body.citizen_id,
            address_type=body.address_type,
            account_no=body.account_no,
            ifsc=body.ifsc,
            bank_name=body.bank_name,
            upi_id=body.upi_id,
            is_primary=body.is_primary,
            pii_key=pii_key,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=422, detail=f"referential integrity error: {exc.orig}"
        ) from exc
    return row


@router.get(
    "/financial-addresses/citizen/{citizen_id}",
    response_model=list[FinancialAddressResponse],
)
async def list_citizen_financial_addresses(
    citizen_id: uuid.UUID, session: SessionDep
) -> Any:
    return await list_financial_addresses(session, citizen_id)


@router.post(
    "/financial-addresses/{address_id}/account-no",
    response_model=dict[str, str],
)
async def read_account_no(
    address_id: uuid.UUID,
    body: AccountNoReadRequest,
    session: SessionDep,
    pii_key: PiiKeyDep,
) -> dict[str, str]:
    """Consent-gated decrypt of account_no_enc.

    Returns {"account_no": "<plaintext>"} on success.
    403 if no valid consent record exists.
    404 if the address_id does not exist.
    """
    try:
        return await read_account_no_with_consent(
            session,
            address_id=address_id,
            purpose=body.purpose,
            requester=body.requester,
            actor_type=body.actor_type,
            actor_id=body.actor_id,
            pii_key=pii_key,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="financial_address not found") from exc
    except ConsentRequiredError as exc:
        raise HTTPException(status_code=403, detail="consent_required") from exc
    except Exception as exc:
        msg = str(exc)
        if "consent" in msg.lower():
            raise HTTPException(status_code=403, detail="consent_required") from exc
        raise HTTPException(status_code=500, detail="pii_read_failed") from exc


# ---------------------------------------------------------------------------
# disbursements endpoints
# ---------------------------------------------------------------------------


@router.post("/disbursements", response_model=DisbursementResponse, status_code=201)
async def create_disbursement_endpoint(
    body: DisbursementCreateRequest,
    session: SessionDep,
) -> Any:
    try:
        row = await create_disbursement(
            session,
            entitlement_id=body.entitlement_id,
            financial_address_id=body.financial_address_id,
            amount=body.amount,
            status=body.status,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=422, detail=f"referential integrity error: {exc.orig}"
        ) from exc
    return row


@router.get("/disbursements/{disbursement_id}", response_model=DisbursementResponse)
async def get_disbursement_endpoint(
    disbursement_id: uuid.UUID, session: SessionDep
) -> Any:
    row = await get_disbursement(session, disbursement_id)
    if row is None:
        raise HTTPException(status_code=404, detail="disbursement not found")
    return row


@router.patch("/disbursements/{disbursement_id}/status", response_model=DisbursementResponse)
async def patch_disbursement_status(
    disbursement_id: uuid.UUID,
    body: DisbursementStatusPatchRequest,
    session: SessionDep,
) -> Any:
    try:
        row = await update_disbursement_status(
            session,
            disbursement_id,
            status=body.status,
            failure_reason=body.failure_reason,
            pfms_ref=body.pfms_ref,
            npci_ref=body.npci_ref,
            completed_at=body.completed_at,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=422, detail=f"referential integrity error: {exc.orig}"
        ) from exc
    if row is None:
        raise HTTPException(status_code=404, detail="disbursement not found")
    return row


# ---------------------------------------------------------------------------
# v_pending_payments endpoint
# ---------------------------------------------------------------------------


@router.get(
    "/citizens/{citizen_id}/pending-payments",
    response_model=list[PendingPaymentResponse],
)
async def citizen_pending_payments(
    citizen_id: uuid.UUID, session: SessionDep
) -> Any:
    """Return pending/failed entitlement payments for a citizen.

    Reads from v_pending_payments view. Used by the orchestrator diagnostic agent.
    disbursement_status and failure_reason may be None when no disbursement row
    exists yet for an entitlement.
    """
    return await get_pending_payments(session, citizen_id)
