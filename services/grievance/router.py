"""API routes for grievance-service."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from shared.models.grievances import GrievanceChannel, GrievanceStatus, Priority

from .deps import RedisDep, SessionDep
from .service import (
    add_event,
    file_grievance,
    get_events,
    get_grievance,
    get_grievance_by_tracking,
    get_sla_breaches,
    list_grievances,
    officer_escalate,
    officer_resolve,
    officer_respond,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class GrievanceFileRequest(BaseModel):
    citizen_id: uuid.UUID
    department_id: str
    title: str
    description: str
    channel: GrievanceChannel
    category_id: str | None = None
    program_id: uuid.UUID | None = None
    priority: Priority = "normal"
    language: str = "or"
    description_en: str | None = None
    metadata: dict[str, Any] | None = None


class GrievanceFiledResponse(BaseModel):
    grievance_id: uuid.UUID
    tracking_no: str
    eabhijoga_ref: str
    citizen_id: uuid.UUID
    department_id: str
    category_id: str | None = None
    title: str
    status: GrievanceStatus
    filed_at: datetime
    sla_first_response_by: datetime
    sla_resolution_by: datetime


class GrievanceResponse(BaseModel):
    grievance_id: uuid.UUID
    tracking_no: str
    eabhijoga_ref: str | None = None
    citizen_id: uuid.UUID
    program_id: uuid.UUID | None = None
    department_id: str
    category_id: str | None = None
    title: str
    description: str
    description_en: str | None = None
    language: str | None = None
    channel: GrievanceChannel
    priority: Priority
    status: GrievanceStatus
    filed_at: datetime
    sla_first_response_by: datetime | None = None
    sla_resolution_by: datetime | None = None
    first_response_at: datetime | None = None
    resolved_at: datetime | None = None
    resolution_notes: str | None = None
    citizen_rating: int | None = None
    metadata: dict[str, Any] | None = None

    model_config = {"from_attributes": True}


class EventCreateRequest(BaseModel):
    event_type: str
    actor_type: Literal["citizen", "agent_ai", "officer", "system"] = "agent_ai"
    actor_id: str | None = None
    from_status: GrievanceStatus | None = None
    to_status: GrievanceStatus | None = None
    notes: str | None = None
    metadata: dict[str, Any] | None = None


class EventResponse(BaseModel):
    event_id: uuid.UUID
    grievance_id: uuid.UUID
    event_type: str
    actor_type: str | None = None
    actor_id: str | None = None
    from_status: str | None = None
    to_status: str | None = None
    notes: str | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SlaBreachResponse(BaseModel):
    grievance_id: uuid.UUID
    tracking_no: str
    citizen_id: uuid.UUID
    department_id: str
    status: str
    sla_resolution_by: datetime
    hours_overdue: float

    model_config = {"from_attributes": True}


class GrievanceListItem(BaseModel):
    grievance_id: uuid.UUID
    tracking_no: str
    filed_at: datetime
    department_id: str
    category_id: str | None = None
    title: str
    status: GrievanceStatus
    sla_resolution_by: datetime | None = None
    hours_until_sla: float | None = None
    last_event_at: datetime | None = None
    citizen_id: uuid.UUID  # UUID only — no PII


class GrievanceListResponse(BaseModel):
    items: list[GrievanceListItem]
    total: int
    limit: int
    offset: int


class OfficerRespondRequest(BaseModel):
    officer_id: str
    response_text: str
    send_sms: bool = False


class OfficerEscalateRequest(BaseModel):
    officer_id: str
    escalation_level: Literal[1, 2]
    reason: str


class OfficerResolveRequest(BaseModel):
    officer_id: str
    resolution_notes: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/grievances", response_model=GrievanceListResponse)
async def list_grievances_endpoint(
    session: SessionDep,
    # Accept the full canonical grievances.status enum (open/acknowledged/
    # in_progress/resolved/closed/escalated/reopened) plus 'all', and allow a
    # comma-separated list (e.g. "open,in_progress"). Validation of individual
    # tokens happens in the service layer; unknown tokens simply match no rows.
    status: str = Query("all"),
    department_id: list[str] | None = None,
    sla_state: str | None = Query(None, pattern="^(on_track|approaching|breached)$"),
    assigned_officer_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Any:
    """Paginated grievance list with SLA state filtering.

    hours_until_sla is negative when the SLA has been breached.
    district and block filters are accepted but currently no-op (not stored
    as top-level columns on grievances — stored in metadata if present).
    """
    items, total = await list_grievances(
        session,
        status=status,
        department_ids=department_id,
        sla_state=sla_state,
        assigned_officer_id=assigned_officer_id,
        limit=limit,
        offset=offset,
    )
    list_items = [
        GrievanceListItem(
            grievance_id=r["grievance_id"],
            tracking_no=r["tracking_no"],
            filed_at=r["filed_at"],
            department_id=r["department_id"],
            category_id=r["category_id"],
            title=r["title"],
            status=r["status"],
            sla_resolution_by=r["sla_resolution_by"],
            hours_until_sla=(
                float(r["hours_until_sla"]) if r["hours_until_sla"] is not None else None
            ),
            last_event_at=r["last_event_at"],
            citizen_id=r["citizen_id"],
        )
        for r in items
    ]
    return GrievanceListResponse(
        items=list_items, total=total, limit=limit, offset=offset
    )


@router.post(
    "/grievances/{grievance_id}/respond",
    response_model=GrievanceResponse,
)
async def respond_to_grievance(
    grievance_id: uuid.UUID,
    body: OfficerRespondRequest,
    session: SessionDep,
    redis: RedisDep,  # type: ignore[type-arg]
) -> Any:
    """Record an officer response; optionally trigger SMS via Redis pub/sub."""
    updated = await officer_respond(
        session,
        grievance_id=grievance_id,
        officer_id=body.officer_id,
        response_text=body.response_text,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="grievance not found")

    if body.send_sms:
        payload = json.dumps(
            {
                "event": "officer_response",
                "grievance_id": str(grievance_id),
                "officer_id": body.officer_id,
            }
        )
        await redis.publish("grievance.events", payload)

    await session.commit()
    return updated


@router.post(
    "/grievances/{grievance_id}/escalate",
    response_model=GrievanceResponse,
)
async def escalate_grievance(
    grievance_id: uuid.UUID,
    body: OfficerEscalateRequest,
    session: SessionDep,
) -> Any:
    """Escalate a grievance to a higher level."""
    try:
        updated = await officer_escalate(
            session,
            grievance_id=grievance_id,
            officer_id=body.officer_id,
            escalation_level=body.escalation_level,
            reason=body.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="grievance not found")
    await session.commit()
    return updated


@router.post(
    "/grievances/{grievance_id}/resolve",
    response_model=GrievanceResponse,
)
async def resolve_grievance(
    grievance_id: uuid.UUID,
    body: OfficerResolveRequest,
    session: SessionDep,
) -> Any:
    """Resolve a grievance with officer notes."""
    try:
        updated = await officer_resolve(
            session,
            grievance_id=grievance_id,
            officer_id=body.officer_id,
            resolution_notes=body.resolution_notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="grievance not found")
    await session.commit()
    return updated


@router.post("/grievances", response_model=GrievanceFiledResponse, status_code=201)
async def file_grievance_endpoint(
    body: GrievanceFileRequest, session: SessionDep
) -> Any:
    try:
        result = await file_grievance(
            session,
            citizen_id=body.citizen_id,
            department_id=body.department_id,
            title=body.title,
            description=body.description,
            channel=body.channel,
            category_id=body.category_id,
            program_id=body.program_id,
            priority=body.priority,
            language=body.language,
            description_en=body.description_en,
            metadata=body.metadata,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=422, detail=f"referential integrity error: {exc.orig}"
        ) from exc
    return result


@router.get("/grievances/track/{tracking_no}")
async def get_by_tracking(tracking_no: str, session: SessionDep) -> Any:
    row = await get_grievance_by_tracking(session, tracking_no)
    if row is None:
        raise HTTPException(status_code=404, detail="grievance not found")
    return row


@router.get("/grievances/{grievance_id}", response_model=GrievanceResponse)
async def get_grievance_endpoint(
    grievance_id: uuid.UUID, session: SessionDep
) -> Any:
    row = await get_grievance(session, grievance_id)
    if row is None:
        raise HTTPException(status_code=404, detail="grievance not found")
    return row


@router.get("/grievances/{grievance_id}/events", response_model=list[EventResponse])
async def list_events(grievance_id: uuid.UUID, session: SessionDep) -> Any:
    return await get_events(session, grievance_id)


@router.post(
    "/grievances/{grievance_id}/events",
    response_model=dict[str, str],
    status_code=201,
)
async def add_event_endpoint(
    grievance_id: uuid.UUID, body: EventCreateRequest, session: SessionDep
) -> dict[str, str]:
    # Verify grievance exists.
    row = await get_grievance(session, grievance_id)
    if row is None:
        raise HTTPException(status_code=404, detail="grievance not found")

    event_id = await add_event(
        session,
        grievance_id=grievance_id,
        event_type=body.event_type,
        actor_type=body.actor_type,
        actor_id=body.actor_id,
        from_status=body.from_status,
        to_status=body.to_status,
        notes=body.notes,
        metadata=body.metadata,
    )
    await session.commit()
    return {"event_id": str(event_id)}


@router.get("/sla/breaches", response_model=list[SlaBreachResponse])
async def sla_breaches(session: SessionDep) -> Any:
    return await get_sla_breaches(session)


class StatDelta(BaseModel):
    current: int
    delta_24h: int


class OfficerSummaryResponse(BaseModel):
    awaiting_reply: StatDelta
    sla_breaches: StatDelta
    filed_today: StatDelta


@router.get("/stats/officer-summary", response_model=OfficerSummaryResponse)
async def officer_summary(
    session: SessionDep,
    officer_id: str | None = None,
    block: str | None = None,
    district: str | None = None,
) -> Any:
    """Return live stat-card deltas for the officer home page.

    awaiting_reply: open grievances with no officer comment yet.
    sla_breaches:   count from v_sla_breaches view.
    filed_today:    grievances filed today vs same window yesterday.
    Each delta_24h is (current - count_24h_ago).
    """
    conditions: list[str] = []
    params: dict[str, Any] = {}

    if district:
        conditions.append("g.metadata->>'district' = :district")
        params["district"] = district
    if block:
        conditions.append("g.metadata->>'block' = :block")
        params["block"] = block
    if officer_id:
        conditions.append("g.metadata->>'assigned_officer_id' = :officer_id")
        params["officer_id"] = officer_id

    base_where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    # --- awaiting_reply: open grievances with no officer comment ---
    awaiting_now_result = await session.execute(
        text(
            f"""
            SELECT COUNT(DISTINCT g.grievance_id)
            FROM grievances g
            {base_where}
            {"AND" if base_where else "WHERE"} g.status = 'open'
              AND NOT EXISTS (
                  SELECT 1 FROM grievance_events ge
                  WHERE ge.grievance_id = g.grievance_id
                    AND ge.event_type = 'comment'
                    AND ge.actor_type = 'officer'
              )
            """
        ),
        params,
    )
    awaiting_now: int = awaiting_now_result.scalar() or 0

    awaiting_24h_result = await session.execute(
        text(
            f"""
            SELECT COUNT(DISTINCT g.grievance_id)
            FROM grievances g
            {base_where}
            {"AND" if base_where else "WHERE"} g.status = 'open'
              AND g.filed_at <= now() - INTERVAL '24 hours'
              AND NOT EXISTS (
                  SELECT 1 FROM grievance_events ge
                  WHERE ge.grievance_id = g.grievance_id
                    AND ge.event_type = 'comment'
                    AND ge.actor_type = 'officer'
                    AND ge.created_at <= now() - INTERVAL '24 hours'
              )
            """
        ),
        params,
    )
    awaiting_24h: int = awaiting_24h_result.scalar() or 0

    # --- sla_breaches: current count from view ---
    sla_now_result = await session.execute(
        text("SELECT COUNT(*) FROM v_sla_breaches")
    )
    sla_now: int = sla_now_result.scalar() or 0

    sla_24h_result = await session.execute(
        text(
            """
            SELECT COUNT(*)
            FROM grievances g
            WHERE g.status NOT IN ('resolved', 'closed')
              AND g.sla_resolution_by <= now() - INTERVAL '24 hours'
            """
        )
    )
    sla_24h: int = sla_24h_result.scalar() or 0

    # --- filed_today: count filed today vs yesterday same time ---
    # Compute the day boundary entirely in SQL so the comparison is consistent
    # with how grievances.filed_at (TIMESTAMPTZ) is stored. Using Python's
    # date.today() returns the local-process date which can differ from the
    # Postgres-session UTC date and would silently miss rows near midnight.
    filed_today_result = await session.execute(
        text(
            f"""
            SELECT COUNT(*)
            FROM grievances g
            {base_where}
            {"AND" if base_where else "WHERE"} g.filed_at >= date_trunc('day', now())
              AND g.filed_at < date_trunc('day', now()) + INTERVAL '1 day'
            """
        ),
        params,
    )
    filed_today_count: int = filed_today_result.scalar() or 0

    filed_yesterday_result = await session.execute(
        text(
            f"""
            SELECT COUNT(*)
            FROM grievances g
            {base_where}
            {"AND" if base_where else "WHERE"} g.filed_at >= date_trunc('day', now()) - INTERVAL '1 day'
              AND g.filed_at < date_trunc('day', now())
            """
        ),
        params,
    )
    filed_yesterday_count: int = filed_yesterday_result.scalar() or 0

    return OfficerSummaryResponse(
        awaiting_reply=StatDelta(current=awaiting_now, delta_24h=awaiting_now - awaiting_24h),
        sla_breaches=StatDelta(current=sla_now, delta_24h=sla_now - sla_24h),
        filed_today=StatDelta(
            current=filed_today_count, delta_24h=filed_today_count - filed_yesterday_count
        ),
    )
