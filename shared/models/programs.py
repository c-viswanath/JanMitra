"""Pydantic models mirroring GROUP 2 of janmitra_schema.sql.

Tables covered:
  - departments
  - programs
  - eligibility_rules
  - beneficiary_registry
  - entitlements

These models mirror the SQL schema EXACTLY. Column names, nullability,
enum values, and types are canonical per ``janmitra_schema.sql``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

UUID = uuid.UUID

# ---------------------------------------------------------------------------
# Enum literals (mirror CHECK constraints in schema)
# ---------------------------------------------------------------------------

BenefitType = Literal["cash", "in-kind", "service", "subsidy", "insurance"]
BenefitFrequency = Literal[
    "one-time", "monthly", "quarterly", "annual", "installment"
]
ProgramStatus = Literal["active", "paused", "closed"]
BeneficiaryStatus = Literal[
    "pending", "active", "suspended", "exited", "rejected"
]
EkycStatus = Literal["pending", "done", "failed", "expired"]
EntitlementStatus = Literal["pending", "disbursed", "failed", "clawed-back"]


# ---------------------------------------------------------------------------
# 2.1  departments
# ---------------------------------------------------------------------------


class Department(BaseModel):
    """Read model for ``departments``.

    PK is the TEXT ``department_id`` (e.g. 'WCD', 'AGRI').
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    department_id: str
    name_en: str
    name_or: str | None = None
    parent_department_id: str | None = None
    contact_email: str | None = None
    helpline: str | None = None
    eabhijoga_dept_code: str | None = None
    state: str = "Odisha"
    created_at: datetime


class DepartmentCreate(BaseModel):
    """Write model for ``departments``."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    department_id: str
    name_en: str
    name_or: str | None = None
    parent_department_id: str | None = None
    contact_email: str | None = None
    helpline: str | None = None
    eabhijoga_dept_code: str | None = None
    state: str = "Odisha"
    # created_at omitted: DB default now()


# ---------------------------------------------------------------------------
# 2.2  programs
# ---------------------------------------------------------------------------


class Program(BaseModel):
    """Read model for ``programs``.

    ``embedding`` is a ``vector(1024)`` from pgvector — when present, the list
    must have exactly 1024 floats. The ``multilingual-e5-large`` model is the
    project standard.
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    program_id: UUID
    code: str
    name_en: str
    name_or: str | None = None
    department_id: str | None = None
    description_en: str | None = None
    description_or: str | None = None
    benefit_type: BenefitType | None = None
    benefit_amount: Decimal | None = Field(
        default=None, max_digits=12, decimal_places=2
    )
    benefit_frequency: BenefitFrequency | None = None
    target_population: str | None = None
    launch_date: date | None = None
    status: ProgramStatus = "active"
    portal_url: str | None = None
    grievance_url: str | None = None
    state: str = "Odisha"
    embedding: list[float] | None = Field(default=None, min_length=1024, max_length=1024)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ProgramCreate(BaseModel):
    """Write model for ``programs``."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    program_id: UUID | None = None  # DB default uuid_generate_v4()
    code: str
    name_en: str
    name_or: str | None = None
    department_id: str | None = None
    description_en: str | None = None
    description_or: str | None = None
    benefit_type: BenefitType | None = None
    benefit_amount: Decimal | None = Field(
        default=None, max_digits=12, decimal_places=2
    )
    benefit_frequency: BenefitFrequency | None = None
    target_population: str | None = None
    launch_date: date | None = None
    status: ProgramStatus = "active"
    portal_url: str | None = None
    grievance_url: str | None = None
    state: str = "Odisha"
    embedding: list[float] | None = Field(default=None, min_length=1024, max_length=1024)
    metadata: dict[str, Any] = Field(default_factory=dict)
    # created_at omitted: DB default now()


# ---------------------------------------------------------------------------
# 2.3  eligibility_rules
# ---------------------------------------------------------------------------


class EligibilityRule(BaseModel):
    """Read model for ``eligibility_rules``.

    ``rule_expression`` holds a JSON Logic dictionary, e.g.
    ``{">=":[{"var":"age"},21]}``.
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    rule_id: UUID
    program_id: UUID
    rule_name: str
    rule_expression: dict[str, Any]
    priority: int = 0
    active: bool = True
    created_at: datetime


class EligibilityRuleCreate(BaseModel):
    """Write model for ``eligibility_rules``."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    rule_id: UUID | None = None  # DB default uuid_generate_v4()
    program_id: UUID
    rule_name: str
    rule_expression: dict[str, Any]
    priority: int = 0
    active: bool = True
    # created_at omitted: DB default now()


# ---------------------------------------------------------------------------
# 2.4  beneficiary_registry
# ---------------------------------------------------------------------------


class Beneficiary(BaseModel):
    """Read model for ``beneficiary_registry``.

    Per-program enrolment with minimal PII. ``enrolment_source`` is free text
    in the schema (no CHECK constraint) — e.g. 'msk', 'self', 'agent', 'odk'.
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    beneficiary_id: UUID
    citizen_id: UUID
    program_id: UUID
    enrolment_date: date
    enrolment_source: str | None = None
    status: BeneficiaryStatus = "active"
    rejection_reason: str | None = None
    ekyc_status: EkycStatus | None = None
    ekyc_done_at: datetime | None = None
    last_verified_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class BeneficiaryCreate(BaseModel):
    """Write model for ``beneficiary_registry``."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    beneficiary_id: UUID | None = None  # DB default uuid_generate_v4()
    citizen_id: UUID
    program_id: UUID
    enrolment_date: date | None = None  # DB default CURRENT_DATE
    enrolment_source: str | None = None
    status: BeneficiaryStatus = "active"
    rejection_reason: str | None = None
    ekyc_status: EkycStatus | None = None
    ekyc_done_at: datetime | None = None
    last_verified_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 2.5  entitlements
# ---------------------------------------------------------------------------


class Entitlement(BaseModel):
    """Read model for ``entitlements``."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    entitlement_id: UUID
    beneficiary_id: UUID
    installment_no: int | None = None
    due_date: date | None = None
    amount: Decimal | None = Field(
        default=None, max_digits=12, decimal_places=2
    )
    status: EntitlementStatus = "pending"
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class EntitlementCreate(BaseModel):
    """Write model for ``entitlements``."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    entitlement_id: UUID | None = None  # DB default uuid_generate_v4()
    beneficiary_id: UUID
    installment_no: int | None = None
    due_date: date | None = None
    amount: Decimal | None = Field(
        default=None, max_digits=12, decimal_places=2
    )
    status: EntitlementStatus = "pending"
    metadata: dict[str, Any] = Field(default_factory=dict)
    # created_at omitted: DB default now()


__all__ = [
    "Beneficiary",
    "BeneficiaryCreate",
    "BeneficiaryStatus",
    "BenefitFrequency",
    "BenefitType",
    "Department",
    "DepartmentCreate",
    "EkycStatus",
    "EligibilityRule",
    "EligibilityRuleCreate",
    "Entitlement",
    "EntitlementCreate",
    "EntitlementStatus",
    "Program",
    "ProgramCreate",
    "ProgramStatus",
]
