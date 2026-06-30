"""Tool definitions and async execution for the JanMitra orchestrator.

Four tools matching the Phase 1 spec:
  search_schemes, check_eligibility, file_grievance, check_disbursement_status.

All cross-service HTTP calls go through fetch_with_retry so that transient
upstream failures (500/502/503/504, ConnectError, ReadTimeout) are retried
with exponential backoff before surfacing an error to the agent.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

from shared.clients.http_retry import fetch_with_retry

SCHEME_URL = os.getenv("SCHEME_SERVICE_URL", "http://localhost:8002")
GRIEVANCE_URL = os.getenv("GRIEVANCE_SERVICE_URL", "http://localhost:8003")
SPAR_URL = os.getenv("SPAR_SERVICE_URL", "http://localhost:8005")
SOCIAL_URL = os.getenv("SOCIAL_REGISTRY_SERVICE_URL", "http://localhost:8001")

# ---------------------------------------------------------------------------
# Anthropic-format tool definitions (input_schema = JSON Schema).
# ---------------------------------------------------------------------------
TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_citizen_profile",
        "description": (
            "Fetch the current citizen's demographic profile (age, gender, caste "
            "category, district, household income, BPL status) from the social "
            "registry. Call this BEFORE recommending schemes or checking eligibility, "
            "so you can verify what the citizen actually qualifies for instead of "
            "guessing. Requires the citizen's UUID (you already have it in context)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "citizen_id": {
                    "type": "string",
                    "format": "uuid",
                    "description": "UUID of the citizen in the social registry",
                },
            },
            "required": ["citizen_id"],
        },
    },
    {
        "name": "search_schemes",
        "description": (
            "Search the Odisha scheme CATALOGUE by keyword. This returns schemes that "
            "match the text query — it does NOT check whether the citizen is eligible. "
            "Use it only to discover candidate scheme codes; then call check_eligibility "
            "for each candidate before recommending it to the citizen."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query — any language, e.g. 'health insurance', 'farmer cash support', 'ସ୍ୱାସ୍ଥ୍ୟ'",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "check_eligibility",
        "description": (
            "Check whether a citizen qualifies for a specific government scheme. "
            "Returns a pass/fail result for each eligibility rule."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "program_code": {
                    "type": "string",
                    "description": "Scheme code, e.g. KALIA, BSKY, SUBHADRA, KHUSHI, OSFSS, AKANKSHYA",
                },
                "citizen_profile": {
                    "type": "object",
                    "description": "Citizen attributes relevant to eligibility, e.g. {'age': 45, 'land_acres': 1.5, 'income': 80000}",
                    "additionalProperties": True,
                },
            },
            "required": ["program_code", "citizen_profile"],
        },
    },
    {
        "name": "file_grievance",
        "description": (
            "File a formal grievance with the Odisha government via the e-Abhijoga system. "
            "Returns a tracking number the citizen can use to follow up. "
            "Always confirm the details with the citizen before filing."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "citizen_id": {
                    "type": "string",
                    "description": "UUID of the citizen in the social registry",
                },
                "department_id": {
                    "type": "string",
                    "description": "Department code, e.g. AGRI, HEALTH, WCD, FCS, SME, ST_SC, LABOUR, ENERGY",
                },
                "title": {"type": "string", "description": "Short title for the grievance (under 100 chars)"},
                "description": {"type": "string", "description": "Full description of the problem"},
                "channel": {
                    "type": "string",
                    "enum": ["voice", "whatsapp", "sms", "web"],
                    "description": "Channel through which the citizen is contacting us. Must match the grievances.channel CHECK constraint.",
                },
            },
            "required": ["citizen_id", "department_id", "title", "description"],
        },
    },
    {
        "name": "check_disbursement_status",
        "description": (
            "Check pending government payment or disbursement status for a citizen. "
            "Queries the SPAR service for any outstanding payments (scheme disbursements, "
            "KALIA cash transfers, Subhadra payments, etc.). Requires the citizen's UUID."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "citizen_id": {
                    "type": "string",
                    "format": "uuid",
                    "description": "UUID of the citizen in the social registry",
                },
            },
            "required": ["citizen_id"],
        },
    },
]

# Quick name → definition lookup (used for validation).
_TOOL_NAMES = {t["name"] for t in TOOL_DEFINITIONS}


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

async def execute_tool(name: str, args: dict[str, Any]) -> tuple[str, int]:
    """Execute a tool by name.  Returns ``(json_output, latency_ms)``.

    Never raises — errors are captured inside the JSON result so the agent
    can communicate them back to the citizen gracefully.

    All downstream HTTP calls go through fetch_with_retry (3 attempts,
    exponential backoff) before a failure is surfaced.
    """
    if name not in _TOOL_NAMES:
        return json.dumps({"error": f"unknown tool: {name}"}), 0

    t0 = time.monotonic()
    try:
        if name == "get_citizen_profile":
            result = await _get_citizen_profile(args)
        elif name == "search_schemes":
            result = await _search_schemes(args)
        elif name == "check_eligibility":
            result = await _check_eligibility(args)
        elif name == "file_grievance":
            result = await _file_grievance(args)
        else:  # check_disbursement_status
            result = await _check_disbursement_status(args)
    except httpx.HTTPStatusError as exc:
        result = {
            "error": f"service_error_{exc.response.status_code}",
            "detail": exc.response.text[:300],
        }
    except httpx.RequestError as exc:
        result = {"error": "service_unreachable", "detail": type(exc).__name__}
    except Exception as exc:
        result = {"error": "unexpected_error", "detail": type(exc).__name__}

    latency_ms = int((time.monotonic() - t0) * 1000)
    return json.dumps(result), latency_ms


# ---------------------------------------------------------------------------
# Individual tool implementations (async, with retry)
# ---------------------------------------------------------------------------

def _age_from_dob(dob: str | None) -> int | None:
    """Compute integer age from an ISO date string. Returns None if unparseable."""
    if not dob:
        return None
    try:
        import datetime as _dt

        d = _dt.date.fromisoformat(dob[:10])
        today = _dt.date.today()
        return today.year - d.year - ((today.month, today.day) < (d.month, d.day))
    except (ValueError, TypeError):
        return None


async def _get_citizen_profile(args: dict[str, Any]) -> Any:
    """Fetch demographics needed for eligibility checks. No decrypted PII."""
    citizen_id = args["citizen_id"]
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await fetch_with_retry(client, "GET", f"{SOCIAL_URL}/citizens/{citizen_id}")
        resp.raise_for_status()
        citizen = resp.json()

        household_income: float | None = None
        hh_id = citizen.get("household_id")
        if hh_id:
            try:
                hh_resp = await fetch_with_retry(
                    client, "GET", f"{SOCIAL_URL}/households/{hh_id}"
                )
                hh_resp.raise_for_status()
                hh = hh_resp.json()
                monthly = hh.get("monthly_income")
                if monthly is not None:
                    household_income = float(monthly) * 12  # annualize for eligibility rules
            except Exception:
                household_income = None

    age = _age_from_dob(citizen.get("date_of_birth"))
    return {
        "citizen_id": citizen_id,
        "age": age,
        "gender": citizen.get("gender"),
        "caste_category": citizen.get("caste_category"),
        "district": citizen.get("district"),
        "state": "Odisha",
        "household_income": household_income,
        "bpl_status": citizen.get("bpl_status"),
        "disability_status": citizen.get("disability_status"),
    }


async def _search_schemes(args: dict[str, Any]) -> Any:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await fetch_with_retry(
            client, "GET",
            f"{SCHEME_URL}/schemes/search",
            params={"q": args["query"], "limit": 5},
        )
    resp.raise_for_status()
    results = resp.json()
    if not results:
        return {"schemes": [], "message": "No matching schemes found."}
    return {
        "schemes": [
            {
                "code": r["code"],
                "name": r["name_en"],
                "benefit_type": r.get("benefit_type"),
                "benefit_amount": str(r["benefit_amount"]) if r.get("benefit_amount") else None,
                "target_population": r.get("target_population"),
            }
            for r in results
        ]
    }


async def _check_eligibility(args: dict[str, Any]) -> Any:
    code = str(args["program_code"]).upper()
    profile = args.get("citizen_profile") or {}
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await fetch_with_retry(
            client, "POST",
            f"{SCHEME_URL}/schemes/{code}/eligibility",
            json={"citizen_profile": profile},
        )
    resp.raise_for_status()
    return resp.json()


async def _file_grievance(args: dict[str, Any]) -> Any:
    payload = {
        "citizen_id": args["citizen_id"],
        "department_id": args["department_id"],
        "title": args["title"],
        "description": args["description"],
        "channel": args.get("channel", "voice"),
        "language": "or",
    }
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await fetch_with_retry(
            client, "POST",
            f"{GRIEVANCE_URL}/grievances",
            json=payload,
        )
    resp.raise_for_status()
    data = resp.json()
    return {
        "tracking_no": data["tracking_no"],
        "grievance_id": str(data["grievance_id"]),
        "status": data["status"],
        "message": f"Grievance filed. Tracking number: {data['tracking_no']}",
    }


async def _check_disbursement_status(args: dict[str, Any]) -> Any:
    citizen_id = args["citizen_id"]
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await fetch_with_retry(
            client, "GET",
            f"{SPAR_URL}/citizens/{citizen_id}/pending-payments",
        )
    resp.raise_for_status()
    rows: list[dict[str, Any]] = resp.json()
    if not rows:
        return {"pending_payments": [], "message": "No pending payments found."}
    # v_pending_payments columns: citizen_id, scheme, entitlement_id, due_date,
    # amount, disbursement_status, failure_reason.
    return {
        "pending_payments": [
            {
                "entitlement_id": str(r.get("entitlement_id", "")),
                "scheme": r.get("scheme", ""),
                "amount": str(r["amount"]) if r.get("amount") is not None else None,
                "due_date": r.get("due_date"),
                "disbursement_status": r.get("disbursement_status"),
                "failure_reason": r.get("failure_reason"),
            }
            for r in rows
        ]
    }
