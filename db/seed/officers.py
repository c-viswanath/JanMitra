"""Idempotent officer seed loader for the Phase 5 pilot.

Seeds 7 officers:
  * 2 per pilot district (1 officer + 1 admin) across Mayurbhanj, Koraput,
    and Khordha.
  * 1 state-level supervisor (no district/block).

All emails use @odisha.gov.in; phones use the +91 9000-... synthetic range
(matching db/synthetic/odia_seed_names.py conventions — never real TRAI
prefixes).

Run::

    python -m db.seed.officers [--dry-run]

The script is strictly idempotent: every INSERT uses ``ON CONFLICT DO
NOTHING`` on the ``email`` UNIQUE constraint. A post-load ``SELECT
count(*)`` is logged.
"""

from __future__ import annotations

import asyncio
from typing import Any

import typer
from rich import print as rprint
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from shared.clients.db import make_engine

app = typer.Typer(add_completion=False, help="Load Phase 5 pilot officer seed data.")


# ---------------------------------------------------------------------------
# Seed data — 7 officers across 3 districts + 1 state supervisor
# ---------------------------------------------------------------------------

OFFICERS: list[dict[str, Any]] = [
    # ── Mayurbhanj district ──────────────────────────────────────────────────
    {
        "email": "rk.patra@odisha.gov.in",
        "phone_e164": "+919000100001",
        "name": "Rajesh Kumar Patra",
        "role": "officer",
        "district": "Mayurbhanj",
        "block": "Baripada",
        "department_id": "WCD",
    },
    {
        "email": "sm.dash@odisha.gov.in",
        "phone_e164": "+919000100002",
        "name": "Sunita Meher Dash",
        "role": "admin",
        "district": "Mayurbhanj",
        "block": None,
        "department_id": "GA",
    },
    # ── Koraput district ─────────────────────────────────────────────────────
    {
        "email": "bp.majhi@odisha.gov.in",
        "phone_e164": "+919000200001",
        "name": "Bikash Prasad Majhi",
        "role": "officer",
        "district": "Koraput",
        "block": "Koraput",
        "department_id": "AGRI",
    },
    {
        "email": "lk.nayak@odisha.gov.in",
        "phone_e164": "+919000200002",
        "name": "Lalitha Kumari Nayak",
        "role": "admin",
        "district": "Koraput",
        "block": None,
        "department_id": "GA",
    },
    # ── Khordha district ─────────────────────────────────────────────────────
    {
        "email": "pd.mohanty@odisha.gov.in",
        "phone_e164": "+919000300001",
        "name": "Prasant Das Mohanty",
        "role": "officer",
        "district": "Khordha",
        "block": "Bhubaneswar",
        "department_id": "FCS",
    },
    {
        "email": "ar.sahoo@odisha.gov.in",
        "phone_e164": "+919000300002",
        "name": "Anuradha Rani Sahoo",
        "role": "admin",
        "district": "Khordha",
        "block": None,
        "department_id": "GA",
    },
    # ── State-level supervisor (read-only, all districts) ────────────────────
    {
        "email": "supervisor@odisha.gov.in",
        "phone_e164": "+919000000001",
        "name": "Odisha Pilot Supervisor",
        "role": "supervisor",
        "district": None,
        "block": None,
        "department_id": None,
    },
    # ── Demo supervisor (localhost demo bypass — OTP skipped) ─────────────────
    # Used by the /auth/login/demo endpoint when JANMITRA_AUTH_DEMO_MODE=1.
    # This officer has no real phone; it exists purely for laptop demos.
    {
        "email": "demo@odisha.gov.in",
        "phone_e164": "+919000000099",
        "name": "Demo Supervisor",
        "role": "supervisor",
        "district": None,
        "block": None,
        "department_id": None,
    },
]


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


async def _count(conn: AsyncConnection, table: str) -> int:
    result = await conn.execute(text(f"SELECT count(*) FROM {table}"))
    return int(result.scalar_one())


async def load_officers(conn: AsyncConnection) -> tuple[int, int]:
    before = await _count(conn, "officers")
    stmt = text(
        """
        INSERT INTO officers
            (email, phone_e164, name, role, district, block, department_id, active)
        VALUES
            (:email, :phone_e164, :name, :role, :district, :block, :department_id, TRUE)
        ON CONFLICT (email) DO NOTHING
        """
    )
    for row in OFFICERS:
        await conn.execute(stmt, row)
    after = await _count(conn, "officers")
    return before, after


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


async def _run(dry_run: bool) -> None:
    engine = make_engine()
    try:
        async with engine.begin() as conn:
            rprint("[bold cyan]JanMitra officer seed loader[/bold cyan]")
            rprint(f"  dry_run = {dry_run}")

            before, after = await load_officers(conn)
            inserted = after - before
            if inserted == 0 and before >= len(OFFICERS):
                rprint(f"  [green]officers[/green]: {before} already present (no-op)")
            else:
                rprint(
                    f"  [green]officers[/green]: inserted {inserted} "
                    f"(before={before}, after={after}, expected_total>={len(OFFICERS)})"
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
) -> None:
    """Load Phase 5 pilot officer seed data idempotently."""

    asyncio.run(_run(dry_run=dry_run))


if __name__ == "__main__":
    app()
