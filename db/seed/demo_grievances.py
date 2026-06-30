"""Demo grievance seeder — populates realistic grievance data for dashboard demos.

Inserts N grievances across departments with varied statuses, SLA states,
officer comments, and resolutions so the admin UI displays meaningful charts.

Usage::

    uv run --env-file .env python -m db.seed.demo_grievances [--count 50] [--reset]

Behavior
--------
* Picks N random citizens from ``social_registry``.
* Files grievances across WCD / AGRI / HEALTH / FCS in realistic proportions.
* Backdates ~20 % by 1-3 days (filed_at override via direct UPDATE).
* Marks ~10 % as SLA-breached: filed_at = now() - 5 days, status stays open.
* Resolves ~20 % (resolution_notes written, status = resolved).
* Adds officer comment on ~20 % (grievance_events event_type='comment').
* ``--reset`` truncates grievances CASCADE before inserting (idempotent re-runs).
"""

from __future__ import annotations

import asyncio
import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import typer
from rich import print as rprint
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from shared.clients.db import make_engine

app = typer.Typer(add_completion=False, help="Seed demo grievances for dashboard demos.")

# ---------------------------------------------------------------------------
# Templates (English + Odia) — no real names used
# ---------------------------------------------------------------------------

TEMPLATES: list[dict[str, Any]] = [
    {
        "dept": "WCD",
        "category": "PAYMENT_FAILURE",
        "title": "Subhadra installment not received",
        "title_or": "ସୁଭଦ୍ରା କିସ୍ତି ମିଳିନାହିଁ",
        "desc": "I enrolled in Subhadra Yojana six months ago but have not received the first installment. My e-KYC was completed successfully.",
        "desc_en": "Enrolled in Subhadra Yojana; first installment pending for 6 months post e-KYC.",
        "priority": "high",
        "channel": "voice",
        "language": "or",
    },
    {
        "dept": "WCD",
        "category": "EKYC_PENDING",
        "title": "E-KYC not updating on portal",
        "title_or": "ପୋର୍ଟାଲରେ ଇ-କେୱାଇସି ଅପଡ଼େଟ ହୁଉନାହିଁ",
        "desc": "I visited the CSC centre and completed biometric verification two weeks ago, but the portal still shows e-KYC as pending.",
        "desc_en": "Biometric e-KYC completed at CSC; portal status stuck on pending for 2 weeks.",
        "priority": "normal",
        "channel": "web",
        "language": "or",
    },
    {
        "dept": "WCD",
        "category": "ELIGIBILITY_REJECT",
        "title": "Application rejected incorrectly",
        "title_or": "ଆବେଦନ ଭୁଲ ଭାବେ ଅଗ୍ରାହ୍ୟ",
        "desc": "My Subhadra application was rejected citing income above limit, but our household income is below 2.5 lakh as per ration card.",
        "desc_en": "Subhadra application rejected for income limit; household income actually below threshold per ration card.",
        "priority": "normal",
        "channel": "voice",
        "language": "hi",
    },
    {
        "dept": "AGRI",
        "category": "PAYMENT_FAILURE",
        "title": "KALIA benefit not credited",
        "title_or": "KALIA ଲାଭ ଜମା ହୋଇନାହିଁ",
        "desc": "I am a registered KALIA beneficiary. This year's first instalment of Rs 2,000 has not been credited to my bank account.",
        "desc_en": "KALIA beneficiary; first instalment of Rs 2,000 not credited this season.",
        "priority": "high",
        "channel": "voice",
        "language": "or",
    },
    {
        "dept": "AGRI",
        "category": "STATUS_INQUIRY",
        "title": "KALIA application status unknown",
        "title_or": "KALIA ଆବେଦନ ସ୍ଥିତି ଅଜ୍ଞାତ",
        "desc": "I applied for KALIA last year. The helpline says my application is under verification, but no updates since 3 months.",
        "desc_en": "KALIA application under verification for 3 months with no status update.",
        "priority": "normal",
        "channel": "whatsapp",
        "language": "hi",
    },
    {
        "dept": "HEALTH",
        "category": "STATUS_INQUIRY",
        "title": "BSKY card not issued",
        "title_or": "BSKY କାର୍ଡ ଜାରି ହୋଇନାହିଁ",
        "desc": "I registered for Biju Swasthya Kalyana Yojana at the CHC three months ago. The health card has not been issued yet.",
        "desc_en": "BSKY registration completed at CHC 3 months ago; health card not issued.",
        "priority": "normal",
        "channel": "voice",
        "language": "or",
    },
    {
        "dept": "HEALTH",
        "category": "EKYC_PENDING",
        "title": "Hospital claim pending approval",
        "title_or": "ଡ଼ାକ୍ତରଖାନା ଦାବି ଅପ୍ରୁଭ ଅଟକି ଅଛି",
        "desc": "I was admitted to the district hospital under BSKY in September. The claim of Rs 45,000 is still pending approval after 6 weeks.",
        "desc_en": "BSKY hospital claim of Rs 45,000 pending for 6 weeks post discharge.",
        "priority": "high",
        "channel": "voice",
        "language": "or",
    },
    {
        "dept": "FCS",
        "category": "RATION_NOT_RECEIVED",
        "title": "Ration not distributed this month",
        "title_or": "ଏ ମାସ ରାସନ ବଣ୍ଟା ହୋଇନାହିଁ",
        "desc": "Our village fair-price shop has not distributed rice and wheat under NFSA for the current month. The shop owner says stocks are not received.",
        "desc_en": "NFSA ration not distributed at village FPS this month; stock non-arrival reported.",
        "priority": "high",
        "channel": "voice",
        "language": "or",
    },
    {
        "dept": "FCS",
        "category": "RATION_NOT_RECEIVED",
        "title": "Name missing from ration card list",
        "title_or": "ରାସନ କାର୍ଡ ତାଲିକାରୁ ନାମ ଅଦୃଶ୍ୟ",
        "desc": "My name was removed from the family ration card without any notice. I visited the block office but they said the list was revised.",
        "desc_en": "Name deleted from ration card in recent list revision; no prior notice received.",
        "priority": "critical",
        "channel": "voice",
        "language": "or",
    },
    {
        "dept": "FCS",
        "category": "STATUS_INQUIRY",
        "title": "Enquiry about OSFSS enrollment",
        "title_or": "OSFSS ନାମଭର୍ତ୍ତି ବିଷୟରେ ଅନୁସନ୍ଧାନ",
        "desc": "Our family was not included in NFSA but we need food support. We want to know if we qualify for OSFSS and how to apply.",
        "desc_en": "Family excluded from NFSA; enquiring about OSFSS eligibility and application process.",
        "priority": "low",
        "channel": "web",
        "language": "hi",
    },
    {
        "dept": "WCD",
        "category": "STATUS_INQUIRY",
        "title": "Subhadra enrollment status check",
        "title_or": "ସୁଭଦ୍ରା ନାମଭର୍ତ୍ତି ସ୍ଥିତି ଯାଞ୍ଚ",
        "desc": "I submitted my Subhadra Yojana application online one month ago. The portal shows 'under review' but I need a clearer status.",
        "desc_en": "Subhadra online application submitted 1 month ago; portal shows under review with no further detail.",
        "priority": "low",
        "channel": "whatsapp",
        "language": "or",
    },
    {
        "dept": "AGRI",
        "category": "ELIGIBILITY_REJECT",
        "title": "Wrongly excluded from KALIA list",
        "title_or": "KALIA ତାଲିକାରୁ ଭୁଲ ଭାବେ ବାଦ ଦିଆଗଲା",
        "desc": "I have 1.5 acres of irrigated land and cultivate it personally. I was excluded from KALIA list citing 'non-cultivator' — this is incorrect.",
        "desc_en": "Personal cultivator with 1.5 acres excluded from KALIA list as non-cultivator; incorrect classification.",
        "priority": "high",
        "channel": "voice",
        "language": "or",
    },
    {
        "dept": "HEALTH",
        "category": "ELIGIBILITY_REJECT",
        "title": "BSKY claim rejected for technical reason",
        "title_or": "ଟେକ୍ନିକାଲ କାରଣ ଦ୍ୱାରା BSKY ଦାବି ଅସ୍ୱୀକୃତ",
        "desc": "My BSKY claim was rejected with error code E-419 (duplicate Aadhaar). My Aadhaar is unique and I have never filed a claim before.",
        "desc_en": "BSKY claim rejected with E-419 duplicate Aadhaar error; first-time claimant with unique Aadhaar.",
        "priority": "high",
        "channel": "voice",
        "language": "hi",
    },
    {
        "dept": "FCS",
        "category": "PAYMENT_FAILURE",
        "title": "DBT amount not reaching account",
        "title_or": "DBT ରାଶି ଖାତାରେ ପହଞ୍ଚୁ ନାହିଁ",
        "desc": "Food subsidy DBT for three months has not been credited to my linked bank account even though my Aadhaar seeding is complete.",
        "desc_en": "Food subsidy DBT credit missing for 3 months despite complete Aadhaar bank seeding.",
        "priority": "normal",
        "channel": "voice",
        "language": "or",
    },
    {
        "dept": "WCD",
        "category": "PAYMENT_FAILURE",
        "title": "Second Subhadra installment overdue",
        "title_or": "ଦ୍ୱିତୀୟ ସୁଭଦ୍ରା କିସ୍ତି ବିଳମ୍ବ",
        "desc": "I received the first Subhadra installment but the second installment of Rs 25,000 due in March has not arrived despite the portal showing 'initiated'.",
        "desc_en": "Second Subhadra instalment of Rs 25,000 not received; portal shows initiated status.",
        "priority": "high",
        "channel": "web",
        "language": "or",
    },
]

# Department weights for realistic distribution
DEPT_WEIGHTS = {"WCD": 0.35, "AGRI": 0.25, "FCS": 0.25, "HEALTH": 0.15}

OFFICER_RESPONSES = [
    "We have received your complaint and our team is investigating. You will be contacted within 48 hours.",
    "Your application has been forwarded to the district nodal officer for further verification.",
    "Please visit the nearest block office with your ration card and Aadhaar card for document re-verification.",
    "Our technical team is checking the payment records. Please allow 3-5 working days for resolution.",
    "The matter has been escalated to the department head. We will update you with the resolution shortly.",
    "We have raised a ticket with the NPCI grievance cell regarding the DBT credit failure.",
    "Your e-KYC mismatch has been identified. The CSC operator will contact you for re-verification.",
    "We have verified your enrollment status. Your benefit will be credited in the next disbursement cycle.",
]

RESOLUTION_NOTES = [
    "Payment re-initiated via PFMS. Beneficiary confirmed credit received on callback.",
    "e-KYC error corrected at backend. Application moved to approved status. Benefit will be credited next cycle.",
    "Ration card name restored in state FPS database after verification with block records.",
    "Eligibility criteria re-evaluated by district nodal officer. Application approved and benefit initiated.",
    "DBT seeding corrected in NPCI mapper. Amount will be credited within 2 working days.",
    "Hospital claim approved after duplicate Aadhaar flag cleared at RSBY helpdesk.",
    "KALIA enrollment verified with tehsildar records. Beneficiary added to next payment cycle.",
    "BSKY card issued and dispatched by registered post. Tracking number communicated to beneficiary.",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_tracking_no() -> str:
    today = datetime.now(UTC).strftime("%Y%m%d")
    suffix = "".join(random.choices("ABCDEFGHJKMNPQRSTUVWXYZ23456789", k=6))
    return f"GRIV-{today}-{suffix}"


def _pick_template(dept: str) -> dict[str, Any]:
    candidates = [t for t in TEMPLATES if t["dept"] == dept]
    return random.choice(candidates)


async def _get_citizens(conn: AsyncConnection, n: int) -> list[str]:
    result = await conn.execute(
        text("SELECT citizen_id FROM social_registry ORDER BY random() LIMIT :n"),
        {"n": n},
    )
    return [str(row[0]) for row in result.fetchall()]


async def _get_officer_id(conn: AsyncConnection) -> str | None:
    result = await conn.execute(
        text("SELECT officer_id FROM officers WHERE role = 'officer' LIMIT 1")
    )
    row = result.first()
    return str(row[0]) if row else None


async def _get_sla_hours(
    conn: AsyncConnection,
    department_id: str,
    category_id: str,
) -> tuple[int, int]:
    result = await conn.execute(
        text(
            """
            SELECT first_response_hours, resolution_hours
            FROM sla_policies
            WHERE department_id = :dept AND category_id = :cat
            LIMIT 1
            """
        ),
        {"dept": department_id, "cat": category_id},
    )
    row = result.first()
    if row:
        return int(row[0]), int(row[1])
    # Generic fallback — also try dept-only
    result2 = await conn.execute(
        text(
            "SELECT first_response_hours, resolution_hours FROM sla_policies "
            "WHERE department_id = :dept LIMIT 1"
        ),
        {"dept": department_id},
    )
    row2 = result2.first()
    if row2:
        return int(row2[0]), int(row2[1])
    return 24, 360


# ---------------------------------------------------------------------------
# Core seeder
# ---------------------------------------------------------------------------


async def _seed(count: int, reset: bool) -> None:
    engine: AsyncEngine = make_engine()
    try:
        async with engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")

            if reset:
                rprint("[yellow]--reset: truncating grievances CASCADE ...[/yellow]")
                await conn.execute(text("TRUNCATE grievances CASCADE"))
                rprint("[yellow]Truncated.[/yellow]")

            # Fetch citizens
            citizen_ids = await _get_citizens(conn, count)
            if not citizen_ids:
                rprint("[red]No citizens found in social_registry. Run seed-citizens first.[/red]")
                return

            # Ensure we have at least `count` by repeating if DB has fewer citizens
            while len(citizen_ids) < count:
                citizen_ids = citizen_ids + citizen_ids
            citizen_ids = citizen_ids[:count]

            officer_id = await _get_officer_id(conn)
            if officer_id is None:
                rprint(
                    "[yellow]No officer found in officers table — "
                    "officer comments will be skipped.[/yellow]"
                )

            now = datetime.now(UTC)
            dept_choices = list(DEPT_WEIGHTS.keys())
            dept_weights_list = list(DEPT_WEIGHTS.values())

            stats: dict[str, int] = {
                "open": 0,
                "in_progress": 0,
                "resolved": 0,
                "breached": 0,
                "officer_commented": 0,
            }

            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
            ) as progress:
                task_id = progress.add_task("Seeding grievances", total=count)

                for i, citizen_id in enumerate(citizen_ids):
                    dept = random.choices(dept_choices, weights=dept_weights_list, k=1)[0]
                    tmpl = _pick_template(dept)
                    category = tmpl["category"]

                    grievance_id = uuid.uuid4()
                    tracking_no = _make_tracking_no()
                    eabhijoga_ref = f"DEMO-{uuid.uuid4().hex[:8].upper()}"

                    # Determine timing strategy for this grievance
                    roll = random.random()
                    is_sla_breached = roll < 0.10
                    is_backdated = (not is_sla_breached) and (roll < 0.30)  # ~20% of remaining
                    is_resolved = (not is_sla_breached) and (random.random() < 0.20)
                    needs_officer_comment = (not is_sla_breached) and (random.random() < 0.20)

                    first_h, resolution_h = await _get_sla_hours(conn, dept, category)

                    if is_sla_breached:
                        filed_at = now - timedelta(days=5)
                    elif is_backdated:
                        days_back = random.randint(1, 3)
                        filed_at = now - timedelta(days=days_back)
                    else:
                        # Filed sometime in the last 12 hours
                        filed_at = now - timedelta(hours=random.randint(0, 12))

                    sla_first = filed_at + timedelta(hours=first_h)
                    sla_res = filed_at + timedelta(hours=resolution_h)

                    status: str
                    if is_sla_breached:
                        status = "open"
                        stats["breached"] += 1
                        stats["open"] += 1
                    elif is_resolved:
                        status = "resolved"
                        stats["resolved"] += 1
                    elif needs_officer_comment:
                        status = "in_progress"
                        stats["in_progress"] += 1
                    else:
                        status = "open"
                        stats["open"] += 1

                    resolved_at: datetime | None = None
                    resolution_notes: str | None = None
                    first_response_at: datetime | None = None

                    if status == "resolved":
                        # Resolved some time after filing
                        resolved_at = filed_at + timedelta(hours=random.randint(2, resolution_h - 1))
                        first_response_at = filed_at + timedelta(hours=random.randint(1, first_h))
                        resolution_notes = random.choice(RESOLUTION_NOTES)
                    elif status == "in_progress":
                        first_response_at = filed_at + timedelta(hours=random.randint(1, first_h))

                    # Insert grievance
                    await conn.execute(
                        text(
                            """
                            INSERT INTO grievances (
                                grievance_id, tracking_no, eabhijoga_ref, citizen_id,
                                department_id, category_id, title, description,
                                description_en, language, channel, priority, status,
                                filed_at, sla_first_response_by, sla_resolution_by,
                                first_response_at, resolved_at, resolution_notes,
                                metadata
                            ) VALUES (
                                :gid, :tno, :eref, CAST(:cid AS UUID),
                                :dept, :cat, :title, :desc,
                                :desc_en, :lang, :chan, :prio, :status,
                                :filed_at, :sla_first, :sla_res,
                                :first_response_at, :resolved_at, :resolution_notes,
                                CAST(:meta AS JSONB)
                            )
                            """
                        ),
                        {
                            "gid": str(grievance_id),
                            "tno": tracking_no,
                            "eref": eabhijoga_ref,
                            "cid": citizen_id,
                            "dept": dept,
                            "cat": category,
                            "title": tmpl["title"],
                            "desc": tmpl["desc"],
                            "desc_en": tmpl["desc_en"],
                            "lang": tmpl["language"],
                            "chan": tmpl["channel"],
                            "prio": tmpl["priority"],
                            "status": status,
                            "filed_at": filed_at,
                            "sla_first": sla_first,
                            "sla_res": sla_res,
                            "first_response_at": first_response_at,
                            "resolved_at": resolved_at,
                            "resolution_notes": resolution_notes,
                            "meta": json.dumps({"demo": True, "seed_index": i}),
                        },
                    )

                    # Insert initial 'filed' event
                    await conn.execute(
                        text(
                            """
                            INSERT INTO grievance_events (
                                event_id, grievance_id, event_type, actor_type,
                                to_status, metadata
                            ) VALUES (
                                uuid_generate_v4(), :gid, 'filed', 'citizen',
                                'open', CAST(:meta AS JSONB)
                            )
                            """
                        ),
                        {
                            "gid": str(grievance_id),
                            "meta": json.dumps({"filed_at": filed_at.isoformat()}),
                        },
                    )

                    # Officer comment if applicable
                    if needs_officer_comment and officer_id is not None:
                        response_text = random.choice(OFFICER_RESPONSES)
                        await conn.execute(
                            text(
                                """
                                INSERT INTO grievance_events (
                                    event_id, grievance_id, event_type, actor_type,
                                    actor_id, from_status, to_status, notes, metadata
                                ) VALUES (
                                    uuid_generate_v4(), :gid, 'comment', 'officer',
                                    :officer_id, 'open', 'in_progress', :notes,
                                    CAST(:meta AS JSONB)
                                )
                                """
                            ),
                            {
                                "gid": str(grievance_id),
                                "officer_id": officer_id,
                                "notes": response_text,
                                "meta": json.dumps({"response_text": response_text}),
                            },
                        )
                        stats["officer_commented"] += 1

                    # Resolved event
                    if status == "resolved":
                        await conn.execute(
                            text(
                                """
                                INSERT INTO grievance_events (
                                    event_id, grievance_id, event_type, actor_type,
                                    actor_id, from_status, to_status, notes, metadata
                                ) VALUES (
                                    uuid_generate_v4(), :gid, 'resolved', 'officer',
                                    :officer_id, 'in_progress', 'resolved', :notes,
                                    CAST(:meta AS JSONB)
                                )
                                """
                            ),
                            {
                                "gid": str(grievance_id),
                                "officer_id": officer_id if officer_id else "system",
                                "notes": resolution_notes,
                                "meta": json.dumps({"resolution_notes": resolution_notes}),
                            },
                        )

                    progress.advance(task_id)

        rprint("\n[bold green]Demo grievances seeded successfully.[/bold green]")
        rprint(f"  Total:            [cyan]{count}[/cyan]")
        rprint(f"  open:             [white]{stats['open']}[/white]")
        rprint(f"  in_progress:      [white]{stats['in_progress']}[/white]")
        rprint(f"  resolved:         [white]{stats['resolved']}[/white]")
        rprint(f"  SLA-breached:     [red]{stats['breached']}[/red]  (subset of open)")
        rprint(f"  officer comments: [yellow]{stats['officer_commented']}[/yellow]")

    finally:
        await engine.dispose()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


@app.command()
def main(
    count: int = typer.Option(50, "--count", help="Number of grievances to seed."),
    reset: bool = typer.Option(
        False,
        "--reset",
        help="TRUNCATE grievances CASCADE before seeding (idempotent re-runs).",
    ),
) -> None:
    """Seed demo grievances with realistic statuses for dashboard demos."""
    asyncio.run(_seed(count=count, reset=reset))


if __name__ == "__main__":
    app()
