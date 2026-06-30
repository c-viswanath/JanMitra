"""API routes for audit-service."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import structlog
from fastapi import APIRouter, Query
from pydantic import BaseModel

from .deps import RedisDep, SessionDep
from .service import (
    get_audit_by_citizen,
    get_audit_by_resource,
    get_audit_feed,
    get_recent_audit,
    get_sla_breach_stats,
    get_sla_breaches,
    publish_sla_breaches,
)

log = structlog.get_logger(__name__)
router = APIRouter()


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class AuditLogEntry(BaseModel):
    audit_id: int
    actor_type: str
    actor_id: str | None = None
    action: str
    resource_type: str
    resource_id: str
    purpose: str | None = None
    consent_id: uuid.UUID | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    payload: dict[str, Any] | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SlaBreachRow(BaseModel):
    grievance_id: uuid.UUID
    tracking_no: str
    citizen_id: uuid.UUID
    department_id: str
    status: str
    sla_resolution_by: datetime
    hours_overdue: float

    model_config = {"from_attributes": True}


class SlaBreachStat(BaseModel):
    department_id: str
    breach_count: int
    avg_hours_overdue: float | None = None

    model_config = {"from_attributes": True}


class AlertCheckResponse(BaseModel):
    published: int
    channel: str


class AuditFeedResponse(BaseModel):
    items: list[AuditLogEntry]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Audit endpoints
# ---------------------------------------------------------------------------


@router.get("/audit/by-resource", response_model=list[AuditLogEntry])
async def audit_by_resource(
    resource_type: str = Query(..., description="e.g. social_registry, grievances"),
    resource_id: str = Query(..., description="UUID or text ID of the resource"),
    include_payload: bool = Query(False, description="Include JSONB payload column"),
    limit: int = Query(100, ge=1, le=1000),
    session: SessionDep = ...,  # type: ignore[assignment]
) -> Any:
    return await get_audit_by_resource(
        session,
        resource_type=resource_type,
        resource_id=resource_id,
        include_payload=include_payload,
        limit=limit,
    )


@router.get("/audit/recent", response_model=list[AuditLogEntry])
async def audit_recent(
    limit: int = Query(50, ge=1, le=500),
    session: SessionDep = ...,  # type: ignore[assignment]
) -> Any:
    return await get_recent_audit(session, limit=limit)


@router.get("/audit/by-citizen/{citizen_id}", response_model=list[AuditLogEntry])
async def audit_by_citizen(
    citizen_id: uuid.UUID,
    limit: int = Query(100, ge=1, le=1000),
    session: SessionDep = ...,  # type: ignore[assignment]
) -> Any:
    return await get_audit_by_citizen(session, citizen_id=str(citizen_id), limit=limit)


@router.get("/audit/feed", response_model=AuditFeedResponse)
async def audit_feed(
    session: SessionDep,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    actor_type: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    citizen_id: uuid.UUID | None = None,
    include_payload: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Any:
    """Paginated, filterable audit log feed for the compliance UI.

    All filters are optional and may be combined.  Results ordered newest-first.
    citizen_id convenience filter is equivalent to resource_type=social_registry + resource_id.
    """
    items, total = await get_audit_feed(
        session,
        from_ts=from_ts,
        to_ts=to_ts,
        actor_type=actor_type,
        action=action,
        resource_type=resource_type,
        citizen_id=str(citizen_id) if citizen_id else None,
        include_payload=include_payload,
        limit=limit,
        offset=offset,
    )
    return AuditFeedResponse(
        items=[AuditLogEntry(**r) for r in items],
        total=total,
        limit=limit,
        offset=offset,
    )


# ---------------------------------------------------------------------------
# SLA endpoints
# ---------------------------------------------------------------------------


@router.get("/sla/breach-stats", response_model=list[SlaBreachStat])
async def sla_breach_stats(session: SessionDep) -> Any:
    return await get_sla_breach_stats(session)


@router.get("/sla/breaches", response_model=list[SlaBreachRow])
async def sla_breaches(session: SessionDep) -> Any:
    return await get_sla_breaches(session)


# ---------------------------------------------------------------------------
# Alert endpoints
# ---------------------------------------------------------------------------


@router.post("/alerts/check-sla", response_model=AlertCheckResponse)
async def check_sla_alert(session: SessionDep, redis: RedisDep) -> AlertCheckResponse:  # type: ignore[type-arg]
    published = await publish_sla_breaches(session, redis)
    log.info("alerts.check_sla", published=published)
    return AlertCheckResponse(published=published, channel="sla.breaches")
