"""API routes for scheme-service."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from .deps import SessionDep
from .service import (
    evaluate_eligibility,
    get_eligibility_rules,
    get_program,
    list_programs,
    search_programs,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class ProgramResponse(BaseModel):
    program_id: uuid.UUID
    code: str
    name_en: str
    name_or: str | None = None
    department_id: str
    benefit_type: str | None = None
    benefit_amount: Decimal | None = None
    benefit_frequency: str | None = None
    target_population: str | None = None
    launch_date: date | None = None
    portal_url: str | None = None
    description_en: str | None = None
    description_or: str | None = None
    status: str = "active"
    state: str = "Odisha"

    model_config = {"from_attributes": True}


class RuleResult(BaseModel):
    rule_name: str
    passed: bool
    reason: str | None = None


class EligibilityResponse(BaseModel):
    program_code: str
    all_passed: bool
    results: list[RuleResult]


class EligibilityRequest(BaseModel):
    citizen_profile: dict[str, Any]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/schemes", response_model=list[ProgramResponse])
async def list_schemes(
    state: str | None = Query(None, description="Filter by state: Odisha | Telangana"),
    session: SessionDep = ...,  # type: ignore[assignment]
) -> Any:
    return await list_programs(session, state=state)


@router.get("/schemes/search", response_model=list[dict[str, Any]])
async def search_schemes(
    q: str = Query(..., min_length=2, description="Natural-language search query"),
    limit: int = Query(5, ge=1, le=20),
    state: str | None = Query(None, description="Filter by state: Odisha | Telangana"),
    session: SessionDep = ...,  # type: ignore[assignment]
) -> Any:
    return await search_programs(session, q, limit, state=state)


@router.get("/schemes/{code}", response_model=ProgramResponse)
async def get_scheme(code: str, session: SessionDep) -> Any:
    row = await get_program(session, code)
    if row is None:
        raise HTTPException(status_code=404, detail="scheme not found")
    return row


@router.post("/schemes/{code}/eligibility", response_model=EligibilityResponse)
async def check_eligibility(
    code: str,
    body: EligibilityRequest,
    session: SessionDep,
) -> EligibilityResponse:
    program = await get_program(session, code)
    if program is None:
        raise HTTPException(status_code=404, detail="scheme not found")

    rules = await get_eligibility_rules(session, code)
    results = evaluate_eligibility(rules, body.citizen_profile)

    all_passed = all(r["passed"] for r in results) if results else True
    return EligibilityResponse(
        program_code=code.upper(),
        all_passed=all_passed,
        results=[RuleResult(**r) for r in results],
    )
