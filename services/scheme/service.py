"""Database operations for scheme-service."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def list_programs(
    session: AsyncSession, state: str | None = None
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {}
    state_clause = ""
    if state:
        state_clause = "AND state = :state"
        params["state"] = state
    result = await session.execute(
        text(
            f"""
            SELECT program_id, code, name_en, name_or, department_id,
                   benefit_type, benefit_amount, benefit_frequency,
                   target_population, launch_date, portal_url,
                   description_en, description_or, status, state
            FROM programs
            WHERE status = 'active'
            {state_clause}
            ORDER BY state, code
            """
        ),
        params,
    )
    return [dict(r) for r in result.mappings().all()]


async def get_program(session: AsyncSession, code: str) -> dict[str, Any] | None:
    result = await session.execute(
        text(
            """
            SELECT program_id, code, name_en, name_or, department_id,
                   benefit_type, benefit_amount, benefit_frequency,
                   target_population, launch_date, portal_url,
                   description_en, description_or, status, state
            FROM programs WHERE code = :code AND status = 'active'
            """
        ),
        {"code": code.upper()},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def search_programs(
    session: AsyncSession, query: str, limit: int = 5, state: str | None = None
) -> list[dict[str, Any]]:
    """Full-text + trigram search. Falls back gracefully when embeddings absent.

    Uses pg_trgm similarity on name_en + description_en for fast text match.
    When program embeddings are populated (after `make embed`), the orchestrator
    can call the /schemes/semantic-search endpoint that uses pgvector.
    Pass state='Odisha' or state='Telangana' to restrict results to one state.
    """
    params: dict[str, Any] = {"q": query, "like_q": f"%{query}%", "lim": limit}
    state_clause = ""
    if state:
        state_clause = "AND state = :state"
        params["state"] = state
    result = await session.execute(
        text(
            f"""
            SELECT program_id, code, name_en, name_or, department_id,
                   benefit_type, benefit_amount, benefit_frequency,
                   target_population, portal_url, state,
                   GREATEST(
                       similarity(name_en, :q),
                       similarity(COALESCE(description_en, ''), :q)
                   ) AS score
            FROM programs
            WHERE status = 'active'
              {state_clause}
              AND (
                  name_en ILIKE :like_q
                  OR COALESCE(description_en, '') ILIKE :like_q
                  OR similarity(name_en, :q) > 0.15
                  OR similarity(COALESCE(description_en, ''), :q) > 0.15
              )
            ORDER BY score DESC
            LIMIT :lim
            """
        ),
        params,
    )
    return [dict(r) for r in result.mappings().all()]


async def get_eligibility_rules(
    session: AsyncSession, code: str
) -> list[dict[str, Any]]:
    """Return eligibility rules for a program sorted by priority."""
    result = await session.execute(
        text(
            """
            SELECT r.rule_id, r.rule_name, r.rule_expression, r.priority, r.active
            FROM eligibility_rules r
            JOIN programs p ON p.program_id = r.program_id
            WHERE p.code = :code AND r.active = TRUE
            ORDER BY r.priority
            """
        ),
        {"code": code.upper()},
    )
    return [dict(r) for r in result.mappings().all()]


def evaluate_eligibility(
    rules: list[dict[str, Any]], citizen_profile: dict[str, Any]
) -> list[dict[str, Any]]:
    """Run every rule against the citizen profile; return per-rule results.

    Uses json_logic_qubit for rule evaluation. An empty rule list means the
    program has no restrictions and the citizen is eligible by default.
    """
    try:
        from json_logic import jsonLogic  # type: ignore[import-untyped]
    except ImportError:
        return [{"rule_name": "error", "passed": False, "reason": "json_logic not available"}]

    results: list[dict[str, Any]] = []
    for rule in rules:
        expr = rule.get("rule_expression")
        if isinstance(expr, str):
            try:
                expr = json.loads(expr)
            except json.JSONDecodeError:
                results.append(
                    {"rule_name": rule["rule_name"], "passed": False, "reason": "invalid_json"}
                )
                continue
        try:
            passed = bool(jsonLogic(expr, citizen_profile))
        except Exception as exc:
            results.append(
                {"rule_name": rule["rule_name"], "passed": False, "reason": str(exc)[:120]}
            )
            continue
        results.append({"rule_name": rule["rule_name"], "passed": passed, "reason": None})

    return results
