"""Pydantic models for GROUP 6: AUDIT & OBSERVABILITY.

Mirrors janmitra_schema.sql tables:
  - audit_log   (append-only — no Update model by design)
  - eval_runs

All datetime fields are timezone-aware (UTC by convention).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.networks import IPvAnyAddress

# ---------------------------------------------------------------------------
# 6.1  audit_log (append-only)
# ---------------------------------------------------------------------------


class AuditLog(BaseModel):
    """Read model for `audit_log`.

    Append-only by design. There is no Update model.
    `action` and `resource_type` are free-text strings (e.g.
    'read', 'write', 'consent.grant'); the schema does not
    constrain them with a CHECK clause.
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    audit_id: int
    actor_type: str
    actor_id: str | None = None
    action: str
    resource_type: str
    resource_id: str
    purpose: str | None = None
    consent_id: uuid.UUID | None = None
    ip_address: IPvAnyAddress | None = None
    user_agent: str | None = None
    payload: dict[str, Any] | None = None
    created_at: datetime


class AuditLogCreate(BaseModel):
    """Create model for `audit_log`.

    `audit_id` is BIGSERIAL — never supplied by callers.
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    actor_type: str
    actor_id: str | None = None
    action: str
    resource_type: str
    resource_id: str
    purpose: str | None = None
    consent_id: uuid.UUID | None = None
    ip_address: IPvAnyAddress | None = None
    user_agent: str | None = None
    payload: dict[str, Any] | None = None
    created_at: datetime | None = None


# ---------------------------------------------------------------------------
# 6.2  eval_runs
# ---------------------------------------------------------------------------


class EvalRun(BaseModel):
    """Read model for `eval_runs`."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    run_id: uuid.UUID
    run_at: datetime
    git_sha: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    scenario_count: int | None = None
    passed: int | None = None
    failed: int | None = None
    avg_latency_ms: int | None = None
    total_cost_inr: Decimal | None = Field(
        default=None, max_digits=10, decimal_places=2
    )
    faithfulness: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    answer_relevance: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    tool_success_rate: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    report: dict[str, Any] | None = None


class EvalRunCreate(BaseModel):
    """Create model for `eval_runs`."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    run_id: uuid.UUID | None = None
    run_at: datetime | None = None
    git_sha: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    scenario_count: int | None = None
    passed: int | None = None
    failed: int | None = None
    avg_latency_ms: int | None = None
    total_cost_inr: Decimal | None = Field(
        default=None, max_digits=10, decimal_places=2
    )
    faithfulness: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    answer_relevance: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    tool_success_rate: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    report: dict[str, Any] | None = None
