"""Pydantic v2 models for Phase 5: officers + officer_otps tables.

Mirrors the two tables added by migration 0002_officers.

Conventions:
- ``Officer`` / ``OfficerOtp``  — full read models (all DB columns).
- ``OfficerCreate`` / ``OfficerOtpCreate`` — write models excluding
  server-computed fields (officer_id, created_at, last_login_at, otp_id).
- ``OfficerRole`` — Literal type matching the CHECK constraint in the SQL.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

UUID = uuid.UUID

OfficerRole = Literal["officer", "admin", "supervisor"]


# ---------------------------------------------------------------------------
# officers table
# ---------------------------------------------------------------------------


class OfficerCreate(BaseModel):
    """Fields required to INSERT a new officer row."""

    email: EmailStr
    phone_e164: str = Field(
        ...,
        pattern=r"^\+91[6-9]\d{9}$",
        description="E.164-format Indian mobile number, e.g. +919000000001",
    )
    name: str
    role: OfficerRole
    district: str | None = None
    block: str | None = None
    department_id: str | None = None
    active: bool = True


class Officer(OfficerCreate):
    """Full read model for the ``officers`` table."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    officer_id: UUID
    created_at: datetime
    last_login_at: datetime | None = None


# ---------------------------------------------------------------------------
# officer_otps table
# ---------------------------------------------------------------------------


class OfficerOtpCreate(BaseModel):
    """Fields required to INSERT a new OTP record.

    ``code_hash`` is the hex-encoded SHA-256 digest of the 6-digit OTP.
    The plain-text OTP is never stored.
    """

    officer_id: UUID
    code_hash: str = Field(..., description="hex SHA-256 of the 6-digit OTP")
    expires_at: datetime


class OfficerOtp(OfficerOtpCreate):
    """Full read model for the ``officer_otps`` table."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    otp_id: UUID
    used_at: datetime | None = None
    created_at: datetime
