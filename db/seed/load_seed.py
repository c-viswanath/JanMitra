"""Idempotent Odisha seed-data loader.

Mirrors the SEED DATA section of ``janmitra_schema.sql`` (the canonical
data model). The Alembic migration also inserts these rows via the
schema's seed section, so on a freshly-migrated database this script is
a no-op. It exists for non-migration environments and re-runs.

Usage::

    python -m db.seed.load_seed [--dry-run]

The script is strictly idempotent: every INSERT uses ``ON CONFLICT
DO NOTHING`` (or an equivalent ``NOT EXISTS`` guard for tables whose
natural-key uniqueness is enforced via composite logic) and a post-load
``SELECT count(*)`` is logged per table.
"""

from __future__ import annotations

import asyncio
import datetime
from typing import Any

import typer
from rich import print as rprint
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from db.seed.telangana_seed import (
    TS_DEPARTMENTS,
    TS_ELIGIBILITY_RULES,
    TS_PROGRAMS,
    TS_SLA_POLICIES,
)
from shared.clients.db import make_engine

app = typer.Typer(add_completion=False, help="Load pilot seed data (Odisha and/or Telangana).")


# ---------------------------------------------------------------------------
# Seed payloads — copied verbatim from janmitra_schema.sql
# ---------------------------------------------------------------------------

DEPARTMENTS: list[dict[str, Any]] = [
    {
        "department_id": "WCD",
        "name_en": "Women & Child Development",
        "name_or": "ମହିଳା ଓ ଶିଶୁ ବିକାଶ ବିଭାଗ",
        "helpline": "181",
        "eabhijoga_dept_code": "WCD",
    },
    {
        "department_id": "AGRI",
        "name_en": "Agriculture & Farmers Empowerment",
        "name_or": "କୃଷି ଓ କୃଷକ ସଶକ୍ତିକରଣ ବିଭାଗ",
        "helpline": "155333",
        "eabhijoga_dept_code": "AGRI",
    },
    {
        "department_id": "HEALTH",
        "name_en": "Health & Family Welfare",
        "name_or": "ସ୍ୱାସ୍ଥ୍ୟ ଓ ପରିବାର କଲ୍ୟାଣ ବିଭାଗ",
        "helpline": "104",
        "eabhijoga_dept_code": "HFW",
    },
    {
        "department_id": "FCS",
        "name_en": "Food Supplies & Consumer Welfare",
        "name_or": "ଖାଦ୍ୟ ଯୋଗାଣ ଓ ଉପଭୋକ୍ତା କଲ୍ୟାଣ",
        "helpline": "1967",
        "eabhijoga_dept_code": "FSCW",
    },
    {
        "department_id": "SME",
        "name_en": "School & Mass Education",
        "name_or": "ବିଦ୍ୟାଳୟ ଓ ଗଣଶିକ୍ଷା ବିଭାଗ",
        "helpline": "155335",
        "eabhijoga_dept_code": "SME",
    },
    {
        "department_id": "ST_SC",
        "name_en": "ST & SC Development",
        "name_or": "ଅନୁସୂଚିତ ଜାତି ଓ ଜନଜାତି ବିକାଶ",
        "helpline": "1800-345-6724",
        "eabhijoga_dept_code": "SSD",
    },
    {
        "department_id": "REV",
        "name_en": "Revenue & Disaster Management",
        "name_or": "ରାଜସ୍ୱ ଓ ବିପର୍ଯ୍ୟୟ ପରିଚାଳନା",
        "helpline": "1070",
        "eabhijoga_dept_code": "RDM",
    },
    {
        "department_id": "GA",
        "name_en": "General Administration",
        "name_or": "ସାଧାରଣ ପ୍ରଶାସନ",
        "helpline": "1800-345-6770",
        "eabhijoga_dept_code": "GA",
    },
]


PROGRAMS: list[dict[str, Any]] = [
    {
        "code": "SUBHADRA",
        "name_en": "Subhadra Yojana",
        "name_or": "ସୁଭଦ୍ରା ଯୋଜନା",
        "department_id": "WCD",
        "benefit_type": "cash",
        "benefit_amount": 50000,
        "benefit_frequency": "installment",
        "target_population": "Women aged 21-60 in Odisha, income < 2.5L",
        "launch_date": "2024-09-17",
        "portal_url": "https://subhadra.odisha.gov.in",
    },
    {
        "code": "KALIA",
        "name_en": "KALIA Scheme",
        "name_or": "କାଳିଆ ଯୋଜନା",
        "department_id": "AGRI",
        "benefit_type": "cash",
        "benefit_amount": 10000,
        "benefit_frequency": "annual",
        "target_population": "Small & marginal farmers in Odisha",
        "launch_date": "2018-12-21",
        "portal_url": "https://kalia.odisha.gov.in",
    },
    {
        "code": "BSKY",
        "name_en": "Biju Swasthya Kalyana Yojana",
        "name_or": "ବିଜୁ ସ୍ୱାସ୍ଥ୍ୟ କଲ୍ୟାଣ ଯୋଜନା",
        "department_id": "HEALTH",
        "benefit_type": "service",
        "benefit_amount": 500000,
        "benefit_frequency": "annual",
        "target_population": "All Odisha residents (cashless health cover)",
        "launch_date": "2018-08-15",
        "portal_url": "https://bsky.odisha.gov.in",
    },
    {
        "code": "KHUSHI",
        "name_en": "Khushi Scheme",
        "name_or": "ଖୁସି ଯୋଜନା",
        "department_id": "SME",
        "benefit_type": "in-kind",
        "benefit_amount": None,
        "benefit_frequency": "monthly",
        "target_population": "Girl students Class 6-12 in govt schools",
        "launch_date": "2018-02-26",
        "portal_url": None,
    },
    {
        "code": "AKANKSHYA",
        "name_en": "Akankshya Yojana",
        "name_or": "ଆକାଙ୍କ୍ଷା ଯୋଜନା",
        "department_id": "ST_SC",
        "benefit_type": "service",
        "benefit_amount": None,
        "benefit_frequency": "annual",
        "target_population": "SC/ST students pursuing higher education",
        "launch_date": "2015-01-01",
        "portal_url": None,
    },
    {
        "code": "OSFSS",
        "name_en": "Odisha State Food Security",
        "name_or": "ଓଡ଼ିଶା ରାଜ୍ୟ ଖାଦ୍ୟ ସୁରକ୍ଷା",
        "department_id": "FCS",
        "benefit_type": "in-kind",
        "benefit_amount": None,
        "benefit_frequency": "monthly",
        "target_population": "Families excluded from NFSA",
        "launch_date": "2018-10-01",
        "portal_url": None,
    },
]


# Eligibility rules for SUBHADRA — JSONB DSL evaluated by json-logic-qubit.
SUBHADRA_RULES: list[dict[str, Any]] = [
    {
        "rule_name": "age_range",
        "rule_expression": '{"and":[{">=":[{"var":"age"},21]},{"<=":[{"var":"age"},60]}]}',
        "priority": 1,
    },
    {
        "rule_name": "gender_female",
        "rule_expression": '{"==":[{"var":"gender"},"F"]}',
        "priority": 2,
    },
    {
        "rule_name": "income_cap",
        "rule_expression": '{"<":[{"var":"household_income"},250000]}',
        "priority": 3,
    },
    {
        "rule_name": "odisha_resident",
        "rule_expression": '{"==":[{"var":"state"},"Odisha"]}',
        "priority": 4,
    },
]


GRIEVANCE_CATEGORIES: list[dict[str, Any]] = [
    {
        "category_id": "PAYMENT_FAILURE",
        "name_en": "Payment / disbursement failure",
        "name_or": "ପଇଠ ବିଫଳ",
        "department_id": None,
    },
    {
        "category_id": "EKYC_PENDING",
        "name_en": "E-KYC pending / failed",
        "name_or": "ଇ-କେୱାଇସି ବାକି",
        "department_id": None,
    },
    {
        "category_id": "ELIGIBILITY_REJECT",
        "name_en": "Wrongly rejected for eligibility",
        "name_or": "ଯୋଗ୍ୟତା ଭୁଲ ଭାବେ ଅସ୍ୱୀକୃତ",
        "department_id": None,
    },
    {
        "category_id": "DOC_MISSING",
        "name_en": "Document missing / mismatch",
        "name_or": "ଦଲିଲ ଅନୁପସ୍ଥିତ",
        "department_id": None,
    },
    {
        "category_id": "RATION_NOT_RECEIVED",
        "name_en": "Ration not received",
        "name_or": "ରାସନ ମିଳିନାହିଁ",
        "department_id": "FCS",
    },
    {
        "category_id": "SCHEME_INFO",
        "name_en": "Need scheme information",
        "name_or": "ଯୋଜନା ତଥ୍ୟ ଦରକାର",
        "department_id": None,
    },
    {
        "category_id": "STATUS_INQUIRY",
        "name_en": "Application / payment status",
        "name_or": "ସ୍ଥିତି ଅନୁସନ୍ଧାନ",
        "department_id": None,
    },
    {
        "category_id": "CORRUPTION",
        "name_en": "Corruption / bribery report",
        "name_or": "ଭ୍ରଷ୍ଟାଚାର ରିପୋର୍ଟ",
        "department_id": "GA",
    },
]


SLA_POLICIES: list[dict[str, Any]] = [
    {
        "department_id": "WCD",
        "category_id": "PAYMENT_FAILURE",
        "first_response_hours": 24,
        "resolution_hours": 336,
        "escalation_level_1_h": 168,
        "escalation_level_2_h": 240,
    },
    {
        "department_id": "WCD",
        "category_id": "EKYC_PENDING",
        "first_response_hours": 24,
        "resolution_hours": 168,
        "escalation_level_1_h": 72,
        "escalation_level_2_h": 120,
    },
    {
        "department_id": "AGRI",
        "category_id": "PAYMENT_FAILURE",
        "first_response_hours": 24,
        "resolution_hours": 336,
        "escalation_level_1_h": 168,
        "escalation_level_2_h": 240,
    },
    {
        "department_id": "FCS",
        "category_id": "RATION_NOT_RECEIVED",
        "first_response_hours": 12,
        "resolution_hours": 168,
        "escalation_level_1_h": 48,
        "escalation_level_2_h": 96,
    },
    {
        "department_id": "HEALTH",
        "category_id": "STATUS_INQUIRY",
        "first_response_hours": 6,
        "resolution_hours": 72,
        "escalation_level_1_h": 24,
        "escalation_level_2_h": 48,
    },
    {
        "department_id": "GA",
        "category_id": "CORRUPTION",
        "first_response_hours": 24,
        "resolution_hours": 720,
        "escalation_level_1_h": 240,
        "escalation_level_2_h": 480,
    },
]


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------


async def _count(conn: AsyncConnection, table: str) -> int:
    result = await conn.execute(text(f"SELECT count(*) FROM {table}"))
    return int(result.scalar_one())


async def load_departments(conn: AsyncConnection) -> tuple[int, int]:
    before = await _count(conn, "departments")
    stmt = text(
        """
        INSERT INTO departments
            (department_id, name_en, name_or, helpline, eabhijoga_dept_code)
        VALUES
            (:department_id, :name_en, :name_or, :helpline, :eabhijoga_dept_code)
        ON CONFLICT (department_id) DO NOTHING
        """
    )
    for row in DEPARTMENTS:
        await conn.execute(stmt, row)
    after = await _count(conn, "departments")
    return before, after


async def load_programs(conn: AsyncConnection) -> tuple[int, int]:
    before = await _count(conn, "programs")
    stmt = text(
        """
        INSERT INTO programs
            (code, name_en, name_or, department_id,
             benefit_type, benefit_amount, benefit_frequency,
             target_population, launch_date, portal_url)
        VALUES
            (:code, :name_en, :name_or, :department_id,
             :benefit_type, :benefit_amount, :benefit_frequency,
             :target_population, :launch_date, :portal_url)
        ON CONFLICT (code) DO NOTHING
        """
    )
    for row in PROGRAMS:
        row_copy = dict(row)
        if isinstance(row_copy.get("launch_date"), str):
            row_copy["launch_date"] = datetime.date.fromisoformat(row_copy["launch_date"])
        await conn.execute(stmt, row_copy)
    after = await _count(conn, "programs")
    return before, after


async def load_subhadra_eligibility(conn: AsyncConnection) -> tuple[int, int]:
    """Insert 4 SUBHADRA rules; guarded by NOT EXISTS on (program, rule_name)."""

    before_q = await conn.execute(
        text(
            """
            SELECT count(*) FROM eligibility_rules r
            JOIN programs p ON p.program_id = r.program_id
            WHERE p.code = 'SUBHADRA'
            """
        )
    )
    before = int(before_q.scalar_one())

    stmt = text(
        """
        INSERT INTO eligibility_rules (program_id, rule_name, rule_expression, priority)
        SELECT p.program_id, :rule_name, CAST(:rule_expression AS jsonb), :priority
        FROM programs p
        WHERE p.code = 'SUBHADRA'
          AND NOT EXISTS (
              SELECT 1 FROM eligibility_rules r
              WHERE r.program_id = p.program_id
                AND r.rule_name  = :rule_name
          )
        """
    )
    for row in SUBHADRA_RULES:
        await conn.execute(stmt, row)

    after_q = await conn.execute(
        text(
            """
            SELECT count(*) FROM eligibility_rules r
            JOIN programs p ON p.program_id = r.program_id
            WHERE p.code = 'SUBHADRA'
            """
        )
    )
    after = int(after_q.scalar_one())
    return before, after


async def load_grievance_categories(conn: AsyncConnection) -> tuple[int, int]:
    before = await _count(conn, "grievance_categories")
    stmt = text(
        """
        INSERT INTO grievance_categories
            (category_id, name_en, name_or, department_id)
        VALUES
            (:category_id, :name_en, :name_or, :department_id)
        ON CONFLICT (category_id) DO NOTHING
        """
    )
    for row in GRIEVANCE_CATEGORIES:
        await conn.execute(stmt, row)
    after = await _count(conn, "grievance_categories")
    return before, after


async def load_sla_policies(
    conn: AsyncConnection,
    policies: list[dict[str, Any]] | None = None,
) -> tuple[int, int]:
    before = await _count(conn, "sla_policies")
    stmt = text(
        """
        INSERT INTO sla_policies
            (department_id, category_id, first_response_hours,
             resolution_hours, escalation_level_1_h, escalation_level_2_h)
        VALUES
            (:department_id, :category_id, :first_response_hours,
             :resolution_hours, :escalation_level_1_h, :escalation_level_2_h)
        ON CONFLICT (department_id, category_id) DO NOTHING
        """
    )
    for row in (policies or SLA_POLICIES):
        await conn.execute(stmt, row)
    after = await _count(conn, "sla_policies")
    return before, after


# ---------------------------------------------------------------------------
# Telangana loaders
# ---------------------------------------------------------------------------


async def load_ts_departments(conn: AsyncConnection) -> tuple[int, int]:
    before = await _count(conn, "departments")
    stmt = text(
        """
        INSERT INTO departments
            (department_id, name_en, name_or, helpline, eabhijoga_dept_code, state)
        VALUES
            (:department_id, :name_en, :name_or, :helpline, :eabhijoga_dept_code, :state)
        ON CONFLICT (department_id) DO NOTHING
        """
    )
    for row in TS_DEPARTMENTS:
        await conn.execute(stmt, row)
    after = await _count(conn, "departments")
    return before, after


async def load_ts_programs(conn: AsyncConnection) -> tuple[int, int]:
    before = await _count(conn, "programs")
    stmt = text(
        """
        INSERT INTO programs
            (code, name_en, name_or, department_id,
             benefit_type, benefit_amount, benefit_frequency,
             target_population, description_en, launch_date, portal_url, state)
        VALUES
            (:code, :name_en, :name_or, :department_id,
             :benefit_type, :benefit_amount, :benefit_frequency,
             :target_population, :description_en, :launch_date, :portal_url, :state)
        ON CONFLICT (code) DO NOTHING
        """
    )
    for row in TS_PROGRAMS:
        row_copy = dict(row)
        if isinstance(row_copy.get("launch_date"), str):
            row_copy["launch_date"] = datetime.date.fromisoformat(row_copy["launch_date"])
        await conn.execute(stmt, row_copy)
    after = await _count(conn, "programs")
    return before, after


async def load_ts_eligibility(conn: AsyncConnection) -> tuple[int, int]:
    """Insert eligibility rules for the TS schemes that have them defined."""
    before_q = await conn.execute(
        text(
            """
            SELECT count(*) FROM eligibility_rules r
            JOIN programs p ON p.program_id = r.program_id
            WHERE p.state = 'Telangana'
            """
        )
    )
    before = int(before_q.scalar_one())

    stmt = text(
        """
        INSERT INTO eligibility_rules (program_id, rule_name, rule_expression, priority)
        SELECT p.program_id, :rule_name, CAST(:rule_expression AS jsonb), :priority
        FROM programs p
        WHERE p.code = :code
          AND NOT EXISTS (
              SELECT 1 FROM eligibility_rules r
              WHERE r.program_id = p.program_id
                AND r.rule_name  = :rule_name
          )
        """
    )
    for code, rules in TS_ELIGIBILITY_RULES.items():
        for rule in rules:
            await conn.execute(stmt, {"code": code, **rule})

    after_q = await conn.execute(
        text(
            """
            SELECT count(*) FROM eligibility_rules r
            JOIN programs p ON p.program_id = r.program_id
            WHERE p.state = 'Telangana'
            """
        )
    )
    after = int(after_q.scalar_one())
    return before, after


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


async def _run(dry_run: bool, state: str) -> None:
    engine = make_engine()
    try:
        async with engine.begin() as conn:
            rprint("[bold cyan]JanMitra seed loader[/bold cyan]")
            rprint(f"  state={state!r}  dry_run={dry_run}")

            steps: list[tuple[str, Any, int]] = []
            if state in ("odisha", "all"):
                steps += [
                    ("departments (Odisha)", load_departments, len(DEPARTMENTS)),
                    ("programs (Odisha)", load_programs, len(PROGRAMS)),
                    ("eligibility_rules (SUBHADRA)", load_subhadra_eligibility, len(SUBHADRA_RULES)),
                    ("grievance_categories", load_grievance_categories, len(GRIEVANCE_CATEGORIES)),
                    ("sla_policies (Odisha)", load_sla_policies, len(SLA_POLICIES)),
                ]
            if state in ("telangana", "all"):
                steps += [
                    ("departments (Telangana)", load_ts_departments, len(TS_DEPARTMENTS)),
                    ("programs (Telangana)", load_ts_programs, len(TS_PROGRAMS)),
                    ("eligibility_rules (Telangana)", load_ts_eligibility,
                     sum(len(r) for r in TS_ELIGIBILITY_RULES.values())),
                    ("sla_policies (Telangana)",
                     lambda c: load_sla_policies(c, TS_SLA_POLICIES),
                     len(TS_SLA_POLICIES)),
                ]
                if state == "telangana":
                    # grievance categories are shared; load if not already done
                    steps.insert(0, (
                        "grievance_categories", load_grievance_categories, len(GRIEVANCE_CATEGORIES)
                    ))

            for label, loader, expected in steps:
                before, after = await loader(conn)
                inserted = after - before
                if inserted == 0 and before >= expected:
                    rprint(f"  [green]{label}[/green]: {before} already present (no-op)")
                else:
                    rprint(
                        f"  [green]{label}[/green]: inserted {inserted} "
                        f"(before={before}, after={after}, expected_total>={expected})"
                    )

            if dry_run:
                rprint("[yellow]--dry-run set: rolling back transaction[/yellow]")
                raise _DryRunRollback
    except _DryRunRollback:
        rprint("[yellow]Dry run complete; no changes persisted.[/yellow]")
    finally:
        await engine.dispose()


class _DryRunRollback(Exception):
    """Sentinel exception used to roll back the seed transaction on --dry-run."""


@app.command()
def main(
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Run inserts inside a transaction but roll back at the end.",
    ),
    state: str = typer.Option(
        "all",
        "--state",
        help="Which state to seed: odisha | telangana | all",
    ),
) -> None:
    """Load pilot seed data (Odisha, Telangana, or both) idempotently."""
    if state not in ("odisha", "telangana", "all"):
        rprint(f"[red]Unknown --state '{state}'. Use: odisha | telangana | all[/red]")
        raise typer.Exit(1)
    asyncio.run(_run(dry_run=dry_run, state=state))


if __name__ == "__main__":
    app()
