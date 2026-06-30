"""Pydantic v2 models for GROUP 3: PAYMENTS (SPAR — Social Payments Account Registry).

Mirrors `financial_addresses` and `disbursements` in `janmitra_schema.sql`.

Conventions:
- ``Read`` models mirror the on-disk row (encrypted BYTEA stays as ``bytes``).
- ``Create`` models accept plaintext input where applicable; the service layer
  is responsible for encrypting via ``pgp_sym_encrypt`` before INSERT.
- Timestamps with DB ``DEFAULT now()`` are optional on Create, required on Read.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

UUID = uuid.UUID

AddressType = Literal["bank_account", "upi", "mobile_wallet"]
DisbursementStatus = Literal[
    "initiated",
    "processing",
    "success",
    "failed",
    "reversed",
    "on-hold",
]


# ---------------------------------------------------------------------------
# 3.1  financial_addresses
# ---------------------------------------------------------------------------


class FinancialAddress(BaseModel):
    """Read model for ``financial_addresses`` rows (encrypted account stays bytes)."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    address_id: UUID
    citizen_id: UUID
    address_type: AddressType
    account_no_enc: bytes | None = None
    account_no_last4: str | None = None
    ifsc: str | None = None
    bank_name: str | None = None
    upi_id: str | None = None
    npci_mapped: bool = False
    npci_mapped_at: datetime | None = None
    is_primary: bool = False
    active: bool = True
    created_at: datetime


class FinancialAddressCreate(BaseModel):
    """Create model. ``account_no`` is plaintext; service encrypts to ``account_no_enc``."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    citizen_id: UUID
    address_type: AddressType
    account_no: str | None = None  # plaintext; service computes account_no_enc + last4
    account_no_last4: str | None = None
    ifsc: str | None = None
    bank_name: str | None = None
    upi_id: str | None = None
    npci_mapped: bool | None = False
    npci_mapped_at: datetime | None = None
    is_primary: bool | None = False
    active: bool | None = True
    created_at: datetime | None = None  # DB default now()


# ---------------------------------------------------------------------------
# 3.2  disbursements
# ---------------------------------------------------------------------------


class Disbursement(BaseModel):
    """Read model for ``disbursements`` rows."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    disbursement_id: UUID
    entitlement_id: UUID
    financial_address_id: UUID | None = None
    amount: Decimal = Field(max_digits=12, decimal_places=2)
    initiated_at: datetime
    completed_at: datetime | None = None
    pfms_ref: str | None = None
    npci_ref: str | None = None
    status: DisbursementStatus = "initiated"
    failure_reason: str | None = None
    retry_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class DisbursementCreate(BaseModel):
    """Create model for a new disbursement row."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    entitlement_id: UUID
    financial_address_id: UUID | None = None
    amount: Decimal = Field(max_digits=12, decimal_places=2)
    initiated_at: datetime | None = None  # DB default now()
    completed_at: datetime | None = None
    pfms_ref: str | None = None
    npci_ref: str | None = None
    status: DisbursementStatus = "initiated"
    failure_reason: str | None = None
    retry_count: int | None = 0
    metadata: dict[str, Any] | None = None
