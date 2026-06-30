"""Pydantic models mirroring JanMitra SQL VIEWS.

These models are READ-ONLY. They mirror the Postgres views defined in
`janmitra_schema.sql`:

    - v_sla_breaches    -> SlaBreachView
    - v_pending_payments -> PendingPaymentView

SQL views are not writable. There are intentionally NO `Create` variants
here, and code MUST NOT attempt INSERT / UPDATE / DELETE against these
views. Writes belong on the underlying base tables (grievances,
entitlements, disbursements, etc.) via their own models.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

UUID = uuid.UUID


class SlaBreachView(BaseModel):
    """Mirror of `v_sla_breaches` — active grievances whose SLA has lapsed.

    Powers the EscalationAgent. The `hours_overdue` value is computed as
    EXTRACT(EPOCH FROM (now() - sla_resolution_by)) / 3600 in Postgres,
    so it arrives as a float.
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    grievance_id: UUID
    tracking_no: str
    citizen_id: UUID
    department_id: str
    status: str
    sla_resolution_by: datetime
    hours_overdue: float


class PendingPaymentView(BaseModel):
    """Mirror of `v_pending_payments` — pending/failed entitlement payouts.

    Powers the diagnostic agent. `scheme` is `programs.code` (e.g. PMKISAN,
    MDM). `disbursement_status` and `failure_reason` come from a LEFT JOIN
    on `disbursements`, so both may be NULL when no disbursement row exists
    yet for an entitlement.
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    citizen_id: UUID
    scheme: str
    entitlement_id: UUID
    due_date: date | None = None
    amount: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    disbursement_status: (
        Literal[
            "initiated",
            "processing",
            "success",
            "failed",
            "reversed",
            "on-hold",
        ]
        | None
    ) = None
    failure_reason: str | None = None
