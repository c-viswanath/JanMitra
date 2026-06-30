"""Database operations for grievance-service."""
from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models.grievances import GrievanceChannel, Priority


def _make_tracking_no() -> str:
    today = datetime.now(UTC).strftime("%Y%m%d")
    suffix = "".join(random.choices("ABCDEFGHJKMNPQRSTUVWXYZ23456789", k=6))
    return f"GRIV-{today}-{suffix}"


async def _get_sla_hours(
    session: AsyncSession,
    department_id: str,
    category_id: str | None,
) -> tuple[int, int]:
    """Return (first_response_h, resolution_h) from sla_policies; defaults otherwise."""
    # Split into two queries to avoid asyncpg's AmbiguousParameterError when
    # a nullable param is used inside both IS NULL and = comparisons.
    if category_id is not None:
        stmt = text(
            """
            SELECT first_response_hours, resolution_hours
            FROM sla_policies
            WHERE department_id = :dept
              AND (category_id = :cat OR category_id IS NULL)
            ORDER BY (category_id IS NOT NULL) DESC
            LIMIT 1
            """
        )
        params: dict[str, Any] = {"dept": department_id, "cat": category_id}
    else:
        stmt = text(
            """
            SELECT first_response_hours, resolution_hours
            FROM sla_policies
            WHERE department_id = :dept
            ORDER BY (category_id IS NOT NULL) DESC
            LIMIT 1
            """
        )
        params = {"dept": department_id}
    result = await session.execute(stmt, params)
    row = result.first()
    if row:
        return int(row.first_response_hours), int(row.resolution_hours)
    return 24, 360  # spec defaults


async def file_grievance(
    session: AsyncSession,
    *,
    citizen_id: uuid.UUID,
    department_id: str,
    title: str,
    description: str,
    channel: GrievanceChannel,
    category_id: str | None = None,
    program_id: uuid.UUID | None = None,
    priority: Priority = "normal",
    language: str = "or",
    description_en: str | None = None,
    eabhijoga_ref: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Insert a grievance row + filed event; return the full ticket dict."""
    grievance_id = uuid.uuid4()
    tracking_no = _make_tracking_no()
    filed_at = datetime.now(UTC)

    first_h, resolution_h = await _get_sla_hours(session, department_id, category_id)
    sla_first = filed_at + timedelta(hours=first_h)
    sla_resolution = filed_at + timedelta(hours=resolution_h)

    # Use FakeEAbhijogaClient ref if none provided (real adapter is Phase 5).
    if eabhijoga_ref is None:
        eabhijoga_ref = f"FAKE-{uuid.uuid4().hex[:8].upper()}"

    await session.execute(
        text(
            """
            INSERT INTO grievances (
                grievance_id, tracking_no, eabhijoga_ref, citizen_id,
                program_id, department_id, category_id, title, description,
                description_en, language, channel, priority, status,
                filed_at, sla_first_response_by, sla_resolution_by, metadata
            ) VALUES (
                :gid, :tno, :eref, :cid,
                :pid, :dept, :cat, :title, :desc,
                :desc_en, :lang, :chan, :prio, 'open',
                :filed_at, :sla_first, :sla_res,
                CAST(:meta AS JSONB)
            )
            """
        ),
        {
            "gid": str(grievance_id),
            "tno": tracking_no,
            "eref": eabhijoga_ref,
            "cid": str(citizen_id),
            "pid": str(program_id) if program_id else None,
            "dept": department_id,
            "cat": category_id,
            "title": title,
            "desc": description,
            "desc_en": description_en,
            "lang": language,
            "chan": channel,
            "prio": priority,
            "filed_at": filed_at,
            "sla_first": sla_first,
            "sla_res": sla_resolution,
            "meta": __import__("json").dumps(metadata or {}),
        },
    )

    # Insert the initial 'filed' event.
    await session.execute(
        text(
            """
            INSERT INTO grievance_events (
                event_id, grievance_id, event_type, actor_type, to_status
            ) VALUES (
                uuid_generate_v4(), :gid, 'filed', 'citizen', 'open'
            )
            """
        ),
        {"gid": str(grievance_id)},
    )

    return {
        "grievance_id": grievance_id,
        "tracking_no": tracking_no,
        "eabhijoga_ref": eabhijoga_ref,
        "citizen_id": citizen_id,
        "department_id": department_id,
        "category_id": category_id,
        "title": title,
        "status": "open",
        "filed_at": filed_at,
        "sla_first_response_by": sla_first,
        "sla_resolution_by": sla_resolution,
    }


async def get_grievance(
    session: AsyncSession, grievance_id: uuid.UUID
) -> dict[str, Any] | None:
    result = await session.execute(
        text(
            """
            SELECT grievance_id, tracking_no, eabhijoga_ref, citizen_id,
                   program_id, department_id, category_id, title, description,
                   description_en, language, channel, priority, status,
                   filed_at, sla_first_response_by, sla_resolution_by,
                   first_response_at, resolved_at, resolution_notes,
                   citizen_rating, metadata
            FROM grievances WHERE grievance_id = CAST(:gid AS UUID)
            """
        ),
        {"gid": str(grievance_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def get_grievance_by_tracking(
    session: AsyncSession, tracking_no: str
) -> dict[str, Any] | None:
    result = await session.execute(
        text(
            """
            SELECT grievance_id, tracking_no, eabhijoga_ref, citizen_id,
                   department_id, category_id, title, status, filed_at,
                   sla_resolution_by, priority
            FROM grievances WHERE tracking_no = :tno
            """
        ),
        {"tno": tracking_no},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def get_events(
    session: AsyncSession, grievance_id: uuid.UUID
) -> list[dict[str, Any]]:
    result = await session.execute(
        text(
            """
            SELECT event_id, grievance_id, event_type, actor_type, actor_id,
                   from_status, to_status, notes, metadata, created_at
            FROM grievance_events
            WHERE grievance_id = CAST(:gid AS UUID)
            ORDER BY created_at
            """
        ),
        {"gid": str(grievance_id)},
    )
    return [dict(r) for r in result.mappings().all()]


async def add_event(
    session: AsyncSession,
    *,
    grievance_id: uuid.UUID,
    event_type: str,
    actor_type: str,
    actor_id: str | None,
    from_status: str | None,
    to_status: str | None,
    notes: str | None,
    metadata: dict[str, Any] | None,
) -> uuid.UUID:
    import json as _json

    event_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO grievance_events (
                event_id, grievance_id, event_type, actor_type, actor_id,
                from_status, to_status, notes, metadata
            ) VALUES (
                :eid, :gid, :etype, :atype, :aid,
                :from_s, :to_s, :notes,
                CAST(:meta AS JSONB)
            )
            """
        ),
        {
            "eid": str(event_id),
            "gid": str(grievance_id),
            "etype": event_type,
            "atype": actor_type,
            "aid": actor_id,
            "from_s": from_status,
            "to_s": to_status,
            "notes": notes,
            "meta": _json.dumps(metadata or {}),
        },
    )

    # Update grievance.status if to_status is provided.
    if to_status:
        await session.execute(
            text(
                """
                UPDATE grievances
                SET status = :s,
                    first_response_at = CASE
                        WHEN first_response_at IS NULL AND :s != 'open' THEN now()
                        ELSE first_response_at END,
                    resolved_at = CASE
                        WHEN :s IN ('resolved','closed') THEN now()
                        ELSE resolved_at END
                WHERE grievance_id = CAST(:gid AS UUID)
                """
            ),
            {"s": to_status, "gid": str(grievance_id)},
        )

    return event_id


async def list_grievances(
    session: AsyncSession,
    *,
    status: str = "all",
    department_ids: list[str] | None = None,
    sla_state: str | None = None,
    assigned_officer_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Return (items, total) for the grievance list view.

    hours_until_sla is negative when the SLA has been breached.
    sla_state filter: 'on_track' (>= 24h remaining), 'approaching' (< 24h, > 0),
                      'breached' (< 0).
    """
    conditions: list[str] = []
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    if status != "all":
        # Support a comma-separated list of statuses ("open,in_progress").
        statuses = [s.strip() for s in status.split(",") if s.strip()]
        if statuses:
            conditions.append("g.status = ANY(:statuses)")
            params["statuses"] = statuses

    if department_ids:
        conditions.append("g.department_id = ANY(:dept_ids)")
        params["dept_ids"] = department_ids

    if assigned_officer_id:
        # assigned_officer_id stored in metadata JSON — filter is a no-op if not present
        conditions.append(
            "g.metadata->>'assigned_officer_id' = :officer_id"
        )
        params["officer_id"] = assigned_officer_id

    # SLA state filter using computed hours_until_sla
    sla_having: str = ""
    if sla_state == "breached":
        sla_having = "HAVING EXTRACT(EPOCH FROM (g.sla_resolution_by - now())) / 3600 < 0"
    elif sla_state == "approaching":
        sla_having = (
            "HAVING EXTRACT(EPOCH FROM (g.sla_resolution_by - now())) / 3600 BETWEEN 0 AND 24"
        )
    elif sla_state == "on_track":
        sla_having = "HAVING EXTRACT(EPOCH FROM (g.sla_resolution_by - now())) / 3600 >= 24"

    where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    # Total count (ignores SLA having — approximate but cheap)
    count_result = await session.execute(
        text(f"SELECT COUNT(*) FROM grievances g {where_clause}"),
        params,
    )
    total: int = count_result.scalar() or 0

    rows_result = await session.execute(
        text(
            f"""
            SELECT
                g.grievance_id,
                g.tracking_no,
                g.filed_at,
                g.department_id,
                g.category_id,
                g.title,
                g.status,
                g.sla_resolution_by,
                g.citizen_id,
                EXTRACT(EPOCH FROM (g.sla_resolution_by - now())) / 3600
                    AS hours_until_sla,
                MAX(ge.created_at) AS last_event_at
            FROM grievances g
            LEFT JOIN grievance_events ge ON ge.grievance_id = g.grievance_id
            {where_clause}
            GROUP BY g.grievance_id
            {sla_having}
            ORDER BY
                CASE WHEN EXTRACT(EPOCH FROM (g.sla_resolution_by - now())) / 3600 < 0
                     THEN 0 ELSE 1 END ASC,
                EXTRACT(EPOCH FROM (g.sla_resolution_by - now())) / 3600 ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    )
    rows = rows_result.mappings().all()
    return [dict(r) for r in rows], total


async def officer_respond(
    session: AsyncSession,
    *,
    grievance_id: uuid.UUID,
    officer_id: str,
    response_text: str,
) -> dict[str, Any] | None:
    """Insert officer_response event; update first_response_at and status."""
    import json as _json

    row = await get_grievance(session, grievance_id)
    if row is None:
        return None

    event_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO grievance_events (
                event_id, grievance_id, event_type, actor_type, actor_id, notes, metadata
            ) VALUES (
                :eid, :gid, 'comment', 'officer', :officer_id, :notes,
                CAST(:meta AS JSONB)
            )
            """
        ),
        {
            "eid": str(event_id),
            "gid": str(grievance_id),
            "officer_id": officer_id,
            "notes": response_text,
            "meta": _json.dumps({"response_text": response_text}),
        },
    )

    # Update first_response_at and status if currently open
    await session.execute(
        text(
            """
            UPDATE grievances
            SET first_response_at = COALESCE(first_response_at, now()),
                status = CASE WHEN status = 'open' THEN 'in_progress' ELSE status END
            WHERE grievance_id = CAST(:gid AS UUID)
            """
        ),
        {"gid": str(grievance_id)},
    )

    return await get_grievance(session, grievance_id)


async def officer_escalate(
    session: AsyncSession,
    *,
    grievance_id: uuid.UUID,
    officer_id: str,
    escalation_level: int,
    reason: str,
) -> dict[str, Any] | None:
    """Insert escalated event; update status to in_progress if not resolved."""
    import json as _json

    row = await get_grievance(session, grievance_id)
    if row is None:
        return None

    current_status = row["status"]
    if current_status in ("resolved", "closed"):
        raise ValueError(
            f"invalid state transition: cannot escalate a grievance with status '{current_status}'"
        )

    event_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO grievance_events (
                event_id, grievance_id, event_type, actor_type, actor_id, notes, metadata
            ) VALUES (
                :eid, :gid, 'escalated', 'officer', :officer_id, :notes,
                CAST(:meta AS JSONB)
            )
            """
        ),
        {
            "eid": str(event_id),
            "gid": str(grievance_id),
            "officer_id": officer_id,
            "notes": reason,
            "meta": _json.dumps(
                {"level": escalation_level, "reason": reason, "by": officer_id}
            ),
        },
    )

    await session.execute(
        text(
            """
            UPDATE grievances
            SET status = CASE
                    WHEN status NOT IN ('resolved', 'closed') THEN 'in_progress'
                    ELSE status
                END
            WHERE grievance_id = CAST(:gid AS UUID)
            """
        ),
        {"gid": str(grievance_id)},
    )

    return await get_grievance(session, grievance_id)


async def officer_resolve(
    session: AsyncSession,
    *,
    grievance_id: uuid.UUID,
    officer_id: str,
    resolution_notes: str,
) -> dict[str, Any] | None:
    """Insert resolved event; update status + resolved_at + resolution_notes."""
    import json as _json

    row = await get_grievance(session, grievance_id)
    if row is None:
        return None

    current_status = row["status"]
    if current_status not in ("open", "acknowledged", "in_progress", "escalated", "reopened"):
        raise ValueError(
            f"invalid state transition: cannot resolve a grievance with status '{current_status}'"
        )

    event_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO grievance_events (
                event_id, grievance_id, event_type, actor_type, actor_id, notes, metadata
            ) VALUES (
                :eid, :gid, 'resolved', 'officer', :officer_id, :notes,
                CAST(:meta AS JSONB)
            )
            """
        ),
        {
            "eid": str(event_id),
            "gid": str(grievance_id),
            "officer_id": officer_id,
            "notes": resolution_notes,
            "meta": _json.dumps({"resolution_notes": resolution_notes, "by": officer_id}),
        },
    )

    await session.execute(
        text(
            """
            UPDATE grievances
            SET status = 'resolved',
                resolved_at = now(),
                resolution_notes = :notes
            WHERE grievance_id = CAST(:gid AS UUID)
            """
        ),
        {"gid": str(grievance_id), "notes": resolution_notes},
    )

    return await get_grievance(session, grievance_id)


async def get_sla_breaches(session: AsyncSession) -> list[dict[str, Any]]:
    result = await session.execute(
        text(
            """
            SELECT grievance_id, tracking_no, citizen_id,
                   department_id, status, sla_resolution_by, hours_overdue
            FROM v_sla_breaches
            ORDER BY hours_overdue DESC
            """
        )
    )
    return [dict(r) for r in result.mappings().all()]
