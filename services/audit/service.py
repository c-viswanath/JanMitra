"""Database operations and business logic for audit-service."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import structlog
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = structlog.get_logger(__name__)


async def get_audit_by_resource(
    session: AsyncSession,
    resource_type: str,
    resource_id: str,
    include_payload: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return audit_log rows for a specific resource, newest first."""
    cols = (
        "audit_id, actor_type, actor_id, action, resource_type, resource_id, "
        "purpose, consent_id, ip_address::text AS ip_address, user_agent, created_at"
    )
    if include_payload:
        cols += ", payload"
    result = await session.execute(
        text(
            f"""
            SELECT {cols}
            FROM audit_log
            WHERE resource_type = :resource_type
              AND resource_id    = :resource_id
            ORDER BY created_at DESC
            LIMIT :limit
            """
        ),
        {"resource_type": resource_type, "resource_id": resource_id, "limit": limit},
    )
    rows = result.mappings().all()
    log.debug(
        "audit.by_resource",
        resource_type=resource_type,
        resource_id=resource_id,
        count=len(rows),
    )
    return [dict(r) for r in rows]


async def get_audit_by_citizen(
    session: AsyncSession,
    citizen_id: str,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return audit_log rows where resource_type='social_registry' and resource_id=citizen_id."""
    result = await session.execute(
        text(
            """
            SELECT audit_id, actor_type, actor_id, action, resource_type, resource_id,
                   purpose, consent_id, ip_address::text AS ip_address, user_agent, created_at
            FROM audit_log
            WHERE resource_type = 'social_registry'
              AND resource_id    = :citizen_id
            ORDER BY created_at DESC
            LIMIT :limit
            """
        ),
        {"citizen_id": str(citizen_id), "limit": limit},
    )
    rows = result.mappings().all()
    log.debug("audit.by_citizen", citizen_id=citizen_id, count=len(rows))
    return [dict(r) for r in rows]


async def get_recent_audit(
    session: AsyncSession,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Return the N most recent audit_log rows globally."""
    result = await session.execute(
        text(
            """
            SELECT audit_id, actor_type, actor_id, action, resource_type, resource_id,
                   purpose, consent_id, ip_address::text AS ip_address, user_agent, created_at
            FROM audit_log
            ORDER BY created_at DESC
            LIMIT :limit
            """
        ),
        {"limit": limit},
    )
    rows = result.mappings().all()
    log.debug("audit.recent", count=len(rows))
    return [dict(r) for r in rows]


async def get_sla_breach_stats(session: AsyncSession) -> list[dict[str, Any]]:
    """Aggregate v_sla_breaches by department."""
    result = await session.execute(
        text(
            """
            SELECT department_id,
                   COUNT(*)::int          AS breach_count,
                   AVG(hours_overdue)     AS avg_hours_overdue
            FROM v_sla_breaches
            GROUP BY department_id
            ORDER BY breach_count DESC
            """
        )
    )
    rows = result.mappings().all()
    log.debug("sla.breach_stats", rows=len(rows))
    return [dict(r) for r in rows]


async def get_sla_breaches(session: AsyncSession) -> list[dict[str, Any]]:
    """Return all rows from v_sla_breaches."""
    result = await session.execute(
        text(
            """
            SELECT grievance_id, tracking_no, citizen_id, department_id,
                   status, sla_resolution_by, hours_overdue
            FROM v_sla_breaches
            ORDER BY hours_overdue DESC
            """
        )
    )
    rows = result.mappings().all()
    log.debug("sla.breaches", count=len(rows))
    return [dict(r) for r in rows]


async def get_audit_feed(
    session: AsyncSession,
    *,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    actor_type: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    citizen_id: str | None = None,
    include_payload: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Return paginated audit_log rows with optional filters.

    Returns (items, total).  Ordered by created_at DESC.
    citizen_id filter matches rows where resource_type='social_registry'
    AND resource_id = citizen_id.
    """
    conditions: list[str] = []
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    if from_ts is not None:
        conditions.append("created_at >= :from_ts")
        params["from_ts"] = from_ts
    if to_ts is not None:
        conditions.append("created_at <= :to_ts")
        params["to_ts"] = to_ts
    if actor_type is not None:
        conditions.append("actor_type = :actor_type")
        params["actor_type"] = actor_type
    if action is not None:
        conditions.append("action = :action")
        params["action"] = action
    if resource_type is not None:
        conditions.append("resource_type = :resource_type")
        params["resource_type"] = resource_type
    if citizen_id is not None:
        conditions.append("resource_type = 'social_registry' AND resource_id = :citizen_id")
        params["citizen_id"] = citizen_id

    where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    cols = (
        "audit_id, actor_type, actor_id, action, resource_type, resource_id, "
        "purpose, consent_id, ip_address::text AS ip_address, user_agent, created_at"
    )
    if include_payload:
        cols += ", payload"

    count_result = await session.execute(
        text(f"SELECT COUNT(*) FROM audit_log {where_clause}"),
        params,
    )
    total: int = count_result.scalar() or 0

    rows_result = await session.execute(
        text(
            f"""
            SELECT {cols}
            FROM audit_log
            {where_clause}
            ORDER BY created_at DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    )
    rows = rows_result.mappings().all()
    log.debug("audit.feed", filters=conditions, count=len(rows))
    return [dict(r) for r in rows], total


async def publish_sla_breaches(session: AsyncSession, redis: Redis) -> int:  # type: ignore[type-arg]
    """Poll v_sla_breaches and PUBLISH each row to redis channel 'sla.breaches'.

    Returns the number of messages published.
    """
    rows = (
        await session.execute(
            text(
                """
                SELECT grievance_id, tracking_no, citizen_id, department_id, hours_overdue
                FROM v_sla_breaches
                """
            )
        )
    ).mappings().all()

    channel = "sla.breaches"
    for row in rows:
        payload: dict[str, Any] = {
            k: v if isinstance(v, (int, float, str, bool, type(None))) else str(v)
            for k, v in dict(row).items()
        }
        await redis.publish(channel, json.dumps(payload, default=str))

    published = len(rows)
    log.info("sla.breaches.published", channel=channel, count=published)
    return published
