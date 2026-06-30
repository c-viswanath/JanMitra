"""Pydantic v2 models for GROUP 4: GRIEVANCE REDRESSAL (e-Abhijoga aligned).

Mirrors ``grievance_categories``, ``sla_policies``, ``grievances`` and
``grievance_events`` in ``janmitra_schema.sql``.

Conventions:
- ``Read`` models mirror the on-disk row.
- ``Create`` models exclude service-computed fields (``tracking_no``,
  ``filed_at``, ``sla_first_response_by``, ``sla_resolution_by``).
- Timestamps with DB ``DEFAULT now()`` are optional on Create, required on Read.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

UUID = uuid.UUID

GrievanceChannel = Literal["voice", "whatsapp", "sms", "web", "msk", "agent"]
Priority = Literal["low", "normal", "high", "critical"]
GrievanceStatus = Literal[
    "open",
    "acknowledged",
    "in_progress",
    "resolved",
    "closed",
    "escalated",
    "reopened",
]
EventType = Literal[
    "filed",
    "acknowledged",
    "assigned",
    "comment",
    "status_change",
    "escalated",
    "resolved",
    "reopened",
    "sla_breached",
    "callback_scheduled",
    "callback_done",
]
ActorType = Literal["citizen", "agent_ai", "officer", "system"]


# ---------------------------------------------------------------------------
# 4.1  grievance_categories
# ---------------------------------------------------------------------------


class GrievanceCategory(BaseModel):
    """Read model for ``grievance_categories`` (TEXT primary key)."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    category_id: str
    name_en: str
    name_or: str | None = None
    department_id: str | None = None
    parent_category_id: str | None = None
    description: str | None = None


class GrievanceCategoryCreate(BaseModel):
    """Create model for a new grievance category."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    category_id: str
    name_en: str
    name_or: str | None = None
    department_id: str | None = None
    parent_category_id: str | None = None
    description: str | None = None


# ---------------------------------------------------------------------------
# 4.2  sla_policies
# ---------------------------------------------------------------------------


class SlaPolicy(BaseModel):
    """Read model for ``sla_policies`` (per department + category)."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    policy_id: UUID
    department_id: str | None = None
    category_id: str | None = None
    first_response_hours: int = 24
    resolution_hours: int = 360
    escalation_level_1_h: int | None = None
    escalation_level_2_h: int | None = None


class SlaPolicyCreate(BaseModel):
    """Create model for a new SLA policy."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    department_id: str | None = None
    category_id: str | None = None
    first_response_hours: int | None = 24
    resolution_hours: int | None = 360
    escalation_level_1_h: int | None = None
    escalation_level_2_h: int | None = None


# ---------------------------------------------------------------------------
# 4.3  grievances
# ---------------------------------------------------------------------------


class Grievance(BaseModel):
    """Read model for ``grievances`` ticket rows."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    grievance_id: UUID
    tracking_no: str
    eabhijoga_ref: str | None = None
    citizen_id: UUID
    program_id: UUID | None = None
    department_id: str
    category_id: str | None = None
    title: str
    description: str
    description_en: str | None = None
    language: str | None = "or"
    channel: GrievanceChannel
    priority: Priority = "normal"
    status: GrievanceStatus = "open"
    filed_at: datetime
    sla_first_response_by: datetime | None = None
    sla_resolution_by: datetime | None = None
    first_response_at: datetime | None = None
    resolved_at: datetime | None = None
    resolution_notes: str | None = None
    citizen_rating: int | None = Field(default=None, ge=1, le=5)
    metadata: dict[str, Any] = Field(default_factory=dict)


class GrievanceCreate(BaseModel):
    """Create model. ``tracking_no``, ``filed_at`` and the SLA deadline columns
    are computed by the grievance-service and must NOT be supplied by callers."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    eabhijoga_ref: str | None = None
    citizen_id: UUID
    program_id: UUID | None = None
    department_id: str
    category_id: str | None = None
    title: str
    description: str
    description_en: str | None = None
    language: str | None = "or"
    channel: GrievanceChannel
    priority: Priority = "normal"
    status: GrievanceStatus = "open"
    metadata: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# 4.4  grievance_events
# ---------------------------------------------------------------------------


class GrievanceEvent(BaseModel):
    """Read model for ``grievance_events`` (audit/state transitions)."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    event_id: UUID
    grievance_id: UUID
    event_type: EventType
    actor_type: ActorType | None = None
    actor_id: str | None = None
    from_status: str | None = None
    to_status: str | None = None
    notes: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class GrievanceEventCreate(BaseModel):
    """Create model for a grievance event row."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    grievance_id: UUID
    event_type: EventType
    actor_type: ActorType | None = None
    actor_id: str | None = None
    from_status: str | None = None
    to_status: str | None = None
    notes: str | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime | None = None  # DB default now()
