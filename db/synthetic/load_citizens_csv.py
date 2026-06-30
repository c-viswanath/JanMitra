"""Load citizens.csv (produced by the standalone generator) into Postgres.

Reads the 27-column CSV emitted by ``db/synthetic/generate_citizens_standalone.py``
and populates five tables in one transaction:

  1. ``households``                  — one row per unique household_id
                                        (encrypts ration_card_no_enc via pgp_sym_encrypt)
  2. ``social_registry``             — one row per citizen
                                        (encrypts full_name_enc + phone_enc, computes
                                         SHA-256 phone_hash for lookup)
  3. ``household_members``           — link rows (household_id, citizen_id, relationship)
  4. ``id_mappings``                 — aadhaar + voter_id per citizen
                                        (encrypts id_value_enc, SHA-256 hash for lookup)
  5. ``consent_records``             — one row per citizen marking the data_provision
                                        purpose was granted at sign-up

CLI
---
    uv run --env-file .env python -m db.synthetic.load_citizens_csv \\
        --csv db/synthetic/citizens.csv \\
        [--truncate] [--batch-size 500]

NEVER LOGS DECRYPTED PII
------------------------
The loader logs only counts, hashes, and timing — never names, phones, Aadhaars,
or addresses. The CSV itself contains synthetic-but-PII-shaped values; treat the
file the same way you would treat real citizen data on disk.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import datetime as dt
import hashlib
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import asyncpg
import structlog
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

# Project helpers — we import only the small, pure functions; nothing that
# pulls in the FastAPI / Pydantic stack at import time.
from shared.security.pii import hash_phone

logger = structlog.get_logger(__name__)
console = Console()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hash_id_value(s: str) -> str:
    """SHA-256 hex of a stripped ID value (Aadhaar / voter / ration)."""
    return hashlib.sha256(s.strip().encode("utf-8")).hexdigest()


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _chunks(lst: list[Any], n: int) -> Iterator[list[Any]]:
    for i in range(0, len(lst), n):
        yield lst[i : i + n]


def _none_if_blank(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, str) and v.strip() == "":
        return None
    return v


# ---------------------------------------------------------------------------
# Main loader
# ---------------------------------------------------------------------------


async def load_csv(
    csv_path: Path,
    db_url: str,
    pii_key: str,
    truncate: bool,
    batch_size: int,
) -> dict[str, int]:
    """Run the full 5-table load. Returns a counts dict."""

    t0 = time.perf_counter()

    # asyncpg accepts only postgresql:// URLs (no +asyncpg dialect prefix).
    if db_url.startswith("postgresql+asyncpg://"):
        db_url = "postgresql://" + db_url[len("postgresql+asyncpg://") :]

    rows = _read_csv(csv_path)
    console.print(f"[cyan]Loaded {len(rows)} rows from {csv_path}[/]")

    # Group by household_id; pick the seq=0 row as the "head" carrying
    # household-level fields (ration card, address, monthly income, house type).
    households: dict[str, dict[str, str]] = {}
    for r in rows:
        hh_id = r["household_id"]
        if r["household_seq"] == "0" or hh_id not in households:
            households[hh_id] = r

    console.print(
        f"[cyan]{len(households)} households, {len(rows)} citizens to insert[/]"
    )

    conn = await asyncpg.connect(db_url)
    try:
        if truncate:
            console.print(
                "[yellow]Truncating households + social_registry CASCADE...[/]"
            )
            # social_registry has the FK to households (and households' head_citizen_id
            # → social_registry is nullable). CASCADE through child tables.
            await conn.execute("TRUNCATE TABLE households CASCADE")
            await conn.execute("TRUNCATE TABLE social_registry CASCADE")

        counts = {
            "households": 0,
            "social_registry": 0,
            "household_members": 0,
            "id_mappings": 0,
            "consent_records": 0,
        }

        async with conn.transaction():
            counts["households"] = await _insert_households(
                conn, list(households.values()), pii_key, batch_size
            )
            counts["social_registry"] = await _insert_social_registry(
                conn, rows, pii_key, batch_size
            )
            counts["household_members"] = await _insert_household_members(
                conn, rows, batch_size
            )
            # After social_registry rows exist, point each household's
            # head_citizen_id at the seq=0 citizen.
            await _link_household_heads(conn, list(households.values()))
            counts["id_mappings"] = await _insert_id_mappings(
                conn, rows, pii_key, batch_size
            )
            counts["consent_records"] = await _insert_consent_records(
                conn, rows, batch_size
            )

    finally:
        await conn.close()

    elapsed = time.perf_counter() - t0
    console.print(f"[green]Load finished in {elapsed:.1f}s[/]")
    return counts


# ---------------------------------------------------------------------------
# Per-table inserts
# ---------------------------------------------------------------------------


async def _insert_households(
    conn: asyncpg.Connection,
    heads: list[dict[str, str]],
    pii_key: str,
    batch_size: int,
) -> int:
    """One row per unique household, head_citizen_id deferred (set later)."""
    sql = """
        INSERT INTO households (
            household_id, head_citizen_id, ration_card_no_enc, ration_card_type,
            address_line1, address_line2, district, block, gram_panchayat,
            pincode, monthly_income, house_type
        ) VALUES (
            $1::uuid, NULL,
            CASE WHEN $2::text IS NULL THEN NULL ELSE pgp_sym_encrypt($2::text, $12::text) END,
            $3, $4, $5, $6, $7, $8, $9, $10::numeric, $11
        )
        ON CONFLICT (household_id) DO NOTHING
    """
    tuples = []
    for h in heads:
        ration_card_no = _none_if_blank(h.get("ration_card_no"))
        tuples.append(
            (
                h["household_id"],
                ration_card_no,
                _none_if_blank(h.get("ration_card_type")),
                _none_if_blank(h.get("address_line1")),
                _none_if_blank(h.get("address_line2")),
                h["district"],
                _none_if_blank(h.get("block")),
                _none_if_blank(h.get("gram_panchayat")),
                _none_if_blank(h.get("pincode")),
                float(h["monthly_income"]) if h.get("monthly_income") else None,
                _none_if_blank(h.get("house_type")),
                pii_key,
            )
        )

    inserted = 0
    with _progress("households") as bar:
        task = bar.add_task("households", total=len(tuples))
        for chunk in _chunks(tuples, batch_size):
            await conn.executemany(sql, chunk)
            inserted += len(chunk)
            bar.update(task, advance=len(chunk))
    return inserted


async def _insert_social_registry(
    conn: asyncpg.Connection,
    rows: list[dict[str, str]],
    pii_key: str,
    batch_size: int,
) -> int:
    """One row per citizen with encrypted name + phone and SHA-256 phone_hash."""
    sql = """
        INSERT INTO social_registry (
            citizen_id, full_name_enc, full_name_odia, date_of_birth, gender,
            phone_enc, phone_hash, preferred_language, district, block,
            gram_panchayat, village, pincode, caste_category, household_id,
            source
        ) VALUES (
            $1::uuid,
            pgp_sym_encrypt($2::text, $17::text),
            $3, $4, $5,
            pgp_sym_encrypt($6::text, $17::text),
            $7, $8, $9, $10, $11, $12, $13, $14, $15::uuid, $16
        )
        ON CONFLICT (citizen_id) DO NOTHING
    """
    tuples = []
    for r in rows:
        phone = r["phone"].strip()
        try:
            ph_hash = hash_phone(phone)
        except ValueError:
            # Synthetic generator should always emit valid +91 9000XXXXXX, but
            # be defensive — skip the hash, not the row.
            ph_hash = None
        tuples.append(
            (
                r["citizen_id"],
                r["full_name_en"],          # plaintext → encrypted in SQL
                _none_if_blank(r.get("full_name_odia")),
                dt.date.fromisoformat(r["date_of_birth"]),
                r["gender"],
                phone,                       # plaintext → encrypted in SQL
                ph_hash,
                r["preferred_language"],
                r["district"],
                _none_if_blank(r.get("block")),
                _none_if_blank(r.get("gram_panchayat")),
                _none_if_blank(r.get("village")),
                _none_if_blank(r.get("pincode")),
                _none_if_blank(r.get("caste_category")),
                r["household_id"],
                "synthetic-csv-load",
                pii_key,
            )
        )

    inserted = 0
    with _progress("social_registry") as bar:
        task = bar.add_task("social_registry", total=len(tuples))
        for chunk in _chunks(tuples, batch_size):
            await conn.executemany(sql, chunk)
            inserted += len(chunk)
            bar.update(task, advance=len(chunk))
    return inserted


async def _insert_household_members(
    conn: asyncpg.Connection,
    rows: list[dict[str, str]],
    batch_size: int,
) -> int:
    sql = """
        INSERT INTO household_members (
            household_id, citizen_id, relationship_to_head
        ) VALUES (
            $1::uuid, $2::uuid, $3
        )
        ON CONFLICT (household_id, citizen_id) DO NOTHING
    """
    tuples = [
        (r["household_id"], r["citizen_id"], r["relationship_to_head"])
        for r in rows
    ]

    inserted = 0
    with _progress("household_members") as bar:
        task = bar.add_task("household_members", total=len(tuples))
        for chunk in _chunks(tuples, batch_size):
            await conn.executemany(sql, chunk)
            inserted += len(chunk)
            bar.update(task, advance=len(chunk))
    return inserted


async def _link_household_heads(
    conn: asyncpg.Connection, heads: list[dict[str, str]]
) -> None:
    """After social_registry is populated, set households.head_citizen_id."""
    sql = """
        UPDATE households
        SET head_citizen_id = $2::uuid
        WHERE household_id = $1::uuid
    """
    tuples = [(h["household_id"], h["citizen_id"]) for h in heads]
    await conn.executemany(sql, tuples)


async def _insert_id_mappings(
    conn: asyncpg.Connection,
    rows: list[dict[str, str]],
    pii_key: str,
    batch_size: int,
) -> int:
    """Two id_mappings per citizen: aadhaar + voter_id (when present)."""
    sql = """
        INSERT INTO id_mappings (
            citizen_id, id_type, id_value_enc, id_value_hash,
            verified, verification_source
        ) VALUES (
            $1::uuid, $2,
            pgp_sym_encrypt($3::text, $5::text),
            $4, FALSE, 'synthetic'
        )
        ON CONFLICT (id_type, id_value_hash) DO NOTHING
    """
    tuples = []
    for r in rows:
        aadhaar = (r.get("aadhaar") or "").strip()
        if aadhaar:
            tuples.append(
                (
                    r["citizen_id"],
                    "aadhaar",
                    aadhaar,
                    _hash_id_value(aadhaar),
                    pii_key,
                )
            )
        voter = (r.get("voter_id") or "").strip()
        if voter:
            tuples.append(
                (
                    r["citizen_id"],
                    "voter",
                    voter,
                    _hash_id_value(voter),
                    pii_key,
                )
            )

    inserted = 0
    with _progress("id_mappings") as bar:
        task = bar.add_task("id_mappings", total=len(tuples))
        for chunk in _chunks(tuples, batch_size):
            await conn.executemany(sql, chunk)
            inserted += len(chunk)
            bar.update(task, advance=len(chunk))
    return inserted


async def _insert_consent_records(
    conn: asyncpg.Connection,
    rows: list[dict[str, str]],
    batch_size: int,
) -> int:
    """One consent_records row per citizen: data_provision purpose granted at sign-up.

    Defaults: granted=TRUE, expires_at = now() + 365 days, requester='self-service'.
    """
    sql = """
        INSERT INTO consent_records (
            citizen_id, purpose, data_fields, requester, granted, expires_at
        ) VALUES (
            $1::uuid, $2, $3::text[], $4, TRUE, now() + INTERVAL '365 days'
        )
    """
    tuples = []
    for r in rows:
        fields = [
            f.strip() for f in (r.get("consent_fields") or "").split("|") if f.strip()
        ]
        if not fields:
            fields = ["full_name", "phone", "address", "date_of_birth"]
        purpose = r.get("consent_purpose") or "data_provision"
        tuples.append((r["citizen_id"], purpose, fields, "self-service"))

    inserted = 0
    with _progress("consent_records") as bar:
        task = bar.add_task("consent_records", total=len(tuples))
        for chunk in _chunks(tuples, batch_size):
            await conn.executemany(sql, chunk)
            inserted += len(chunk)
            bar.update(task, advance=len(chunk))
    return inserted


# ---------------------------------------------------------------------------
# UI: Rich progress bars
# ---------------------------------------------------------------------------


def _progress(label: str) -> Progress:
    return Progress(
        TextColumn(f"  [{label:<18}]"),
        BarColumn(bar_width=30),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
        transient=False,
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description="Load citizens.csv into Postgres.")
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path(__file__).parent / "citizens.csv",
        help="Path to the citizens CSV (default: db/synthetic/citizens.csv).",
    )
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="TRUNCATE social_registry + households CASCADE before loading.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Rows per executemany batch (default: 500).",
    )
    args = parser.parse_args()

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise SystemExit("DATABASE_URL is not set. Source your .env first.")
    pii_key = os.getenv("JANMITRA_PII_KEY")
    if not pii_key:
        raise SystemExit("JANMITRA_PII_KEY is not set. Source your .env first.")
    if not args.csv.exists():
        raise SystemExit(f"CSV not found: {args.csv}")

    counts = asyncio.run(
        load_csv(
            csv_path=args.csv,
            db_url=db_url,
            pii_key=pii_key,
            truncate=args.truncate,
            batch_size=args.batch_size,
        )
    )

    console.print()
    console.print("[bold green]Final row counts:[/]")
    for table, n in counts.items():
        console.print(f"  {table:<18} {n}")


if __name__ == "__main__":
    main()
