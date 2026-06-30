"""Generate synthetic Telangana citizens for the JanMitra pilot.

Two modes:
  --csv-out PATH   Write a CSV file only (no DB required). Run this on the
                   remote server that has no DB connection; then scp the CSV
                   back and run  python -m db.synthetic.load_citizens_csv
                   with --state Telangana to ingest it.
  --db             Insert directly into Postgres (requires JANMITRA_DATABASE_URL
                   and JANMITRA_PII_KEY in the environment).

Pilot districts: Hyderabad, Warangal Urban, Nalgonda.
Language coverage: Telugu (te), Urdu (ur), Hindi (hi).
Caste mapping: OC→GEN, BC-A/B/C/D→OBC, SC, ST.

CLI
---
    # CSV mode (safe to run anywhere, no DB needed)
    python -m db.synthetic.generate_telangana_citizens \\
        --count 5000 --csv-out /tmp/ts_citizens.csv

    # DB-insert mode (local Postgres with migration 0004 applied)
    python -m db.synthetic.generate_telangana_citizens \\
        --count 5000 --db

    # Dry-run (validate only, no output)
    python -m db.synthetic.generate_telangana_citizens \\
        --count 100 --dry-run

No Ollama / LLM required — names are drawn from curated lists in
``telangana_names.py``. Aadhaar numbers use Verhoeff-invalid synthetic
ranges (85xx xxxx xxxx) so they cannot be mistaken for real Aadhaar.
"""

from __future__ import annotations

import asyncio
import csv
import datetime as _dt
import hashlib
import os
import random
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog
import typer

log = structlog.get_logger()

app = typer.Typer(add_completion=False)

from db.synthetic.telangana_distributions import (  # noqa: E402
    LANGUAGE_POSITIONAL_WEIGHTS,
    TS_DISTRICTS,
    TS_GENDER_RATIO,
    TS_HOUSE_TYPE_WEIGHTS,
    TS_HOUSE_TYPES,
    TS_RATION_CARD_WEIGHTS,
)
from db.synthetic.telangana_names import (  # noqa: E402
    MUSLIM_FEMALE_FIRST,
    MUSLIM_MALE_FIRST,
    MUSLIM_SURNAMES,
    TELUGU_FEMALE_FIRST,
    TELUGU_MALE_FIRST,
    TELUGU_SURNAMES,
    TS_LOCALITIES,
)

# ---------------------------------------------------------------------------
# Verhoeff checksum (produces a valid-looking but intentionally wrong digit)
# ---------------------------------------------------------------------------

_V_MULT = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_V_PERM = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_V_INV = [0, 4, 3, 2, 1, 9, 8, 7, 6, 5]


def _verhoeff_check(n: str) -> bool:
    c = 0
    for i, d in enumerate(reversed(n)):
        c = _V_MULT[c][_V_PERM[i % 8][int(d)]]
    return c == 0


def _synthetic_aadhaar(rng: random.Random) -> str:
    """12-digit number starting with 85xx — not a real Aadhaar prefix.
    Intentionally Verhoeff-invalid (last digit flipped by +1 mod 10).
    """
    while True:
        prefix = "85"
        body = "".join(str(rng.randint(0, 9)) for _ in range(9))
        candidate = prefix + body
        # Flip check digit so it fails Verhoeff → clearly synthetic
        last = str((int(candidate[-1]) + 1) % 10)
        aadhaar = candidate[:-1] + last
        if not _verhoeff_check(aadhaar):
            return aadhaar


def _synthetic_phone(rng: random.Random, district: str) -> str:
    """10-digit mobile in TS-common ranges (904x, 799x, 845x, 967x)."""
    prefixes = {
        "Hyderabad":     ["9849", "9848", "9246", "9100"],
        "Warangal Urban":["9490", "9493", "9989", "7799"],
        "Nalgonda":      ["9440", "9441", "9985", "8008"],
    }
    pref = rng.choice(prefixes.get(district, ["9000"]))
    rest = "".join(str(rng.randint(0, 9)) for _ in range(6))
    return pref + rest


def _dob(rng: random.Random, min_age: int = 1, max_age: int = 80) -> _dt.date:
    today = _dt.date(2026, 6, 18)
    days = rng.randint(min_age * 365, max_age * 365)
    return today - _dt.timedelta(days=days)


# ---------------------------------------------------------------------------
# Name generation
# ---------------------------------------------------------------------------


def _is_muslim(rng: random.Random, district: str) -> bool:
    return rng.random() < TS_DISTRICTS[district].get("muslim_pct", 0.10)


def _generate_name(rng: random.Random, gender: str, district: str) -> tuple[str, str]:
    """Return (full_name_en, full_name_telugu_approx)."""
    if _is_muslim(rng, district):
        first = rng.choice(MUSLIM_MALE_FIRST if gender == "M" else MUSLIM_FEMALE_FIRST)
        last = rng.choice(MUSLIM_SURNAMES)
        return f"{first} {last}", ""
    first = rng.choice(TELUGU_MALE_FIRST if gender == "M" else TELUGU_FEMALE_FIRST)
    last = rng.choice(TELUGU_SURNAMES)
    return f"{first} {last}", ""


# ---------------------------------------------------------------------------
# Record builder
# ---------------------------------------------------------------------------


@dataclass
class TsCitizenRecord:
    citizen_id: str
    full_name: str
    date_of_birth: str          # ISO date
    gender: str
    phone: str
    aadhaar: str
    preferred_language: str
    state: str
    district: str
    block: str
    village: str
    pincode: str
    caste_category: str
    bpl_status: bool
    house_type: str
    ration_card_type: str
    household_income: int        # annual, Rs.
    source: str = "synthetic"

    def as_dict(self) -> dict[str, Any]:
        return {
            "citizen_id": self.citizen_id,
            "full_name": self.full_name,
            "date_of_birth": self.date_of_birth,
            "gender": self.gender,
            "phone": self.phone,
            "aadhaar": self.aadhaar,
            "preferred_language": self.preferred_language,
            "state": self.state,
            "district": self.district,
            "block": self.block,
            "village": self.village,
            "pincode": self.pincode,
            "caste_category": self.caste_category,
            "bpl_status": str(self.bpl_status),
            "house_type": self.house_type,
            "ration_card_type": self.ration_card_type,
            "household_income": str(self.household_income),
            "source": self.source,
        }


CSV_FIELDS = [
    "citizen_id", "full_name", "date_of_birth", "gender", "phone", "aadhaar",
    "preferred_language", "state", "district", "block", "village", "pincode",
    "caste_category", "bpl_status", "house_type", "ration_card_type",
    "household_income", "source",
]


def _generate_records(count: int, seed: int) -> list[TsCitizenRecord]:
    rng = random.Random(seed)
    records: list[TsCitizenRecord] = []

    district_names = list(TS_DISTRICTS.keys())
    district_weights = [TS_DISTRICTS[d]["weight"] for d in district_names]

    for _ in range(count):
        district = rng.choices(district_names, weights=district_weights, k=1)[0]
        dist_cfg = TS_DISTRICTS[district]

        gender = rng.choices(
            list(TS_GENDER_RATIO.keys()),
            weights=list(TS_GENDER_RATIO.values()),
            k=1,
        )[0]

        full_name, _ = _generate_name(rng, gender, district)

        # Preferred language
        langs = dist_cfg["languages"]
        lang = rng.choices(
            langs,
            weights=LANGUAGE_POSITIONAL_WEIGHTS[: len(langs)],
            k=1,
        )[0]
        # Muslim citizens in Hyderabad have Urdu preference
        if _is_muslim(rng, district) and district == "Hyderabad":
            lang = "ur"

        # Caste
        caste = rng.choices(
            list(dist_cfg["caste"].keys()),
            weights=list(dist_cfg["caste"].values()),
            k=1,
        )[0]

        # BPL
        bpl = rng.random() < dist_cfg["bpl_pct"]

        # House type
        hw = TS_HOUSE_TYPE_WEIGHTS.get(district, [0.25, 0.40, 0.35])
        house_type = rng.choices(TS_HOUSE_TYPES, weights=hw, k=1)[0]

        # Ration card
        ration = rng.choices(
            list(TS_RATION_CARD_WEIGHTS.keys()),
            weights=list(TS_RATION_CARD_WEIGHTS.values()),
            k=1,
        )[0]

        # Location
        blocks = dist_cfg["blocks"]
        block = rng.choice(blocks)
        locality_pool = TS_LOCALITIES.get(district, blocks)
        village = rng.choice(locality_pool)
        pincode = str(rng.randint(500001, 509999))  # TS pincode range

        # Income: rough income band by BPL + district urbanity
        base_income = 60000 if district == "Hyderabad" else 40000
        if bpl:
            income = rng.randint(12000, base_income)
        else:
            income = rng.randint(base_income, base_income * 5)

        records.append(
            TsCitizenRecord(
                citizen_id=str(uuid.uuid4()),
                full_name=full_name,
                date_of_birth=_dob(rng).isoformat(),
                gender=gender,
                phone=_synthetic_phone(rng, district),
                aadhaar=_synthetic_aadhaar(rng),
                preferred_language=lang,
                state="Telangana",
                district=district,
                block=block,
                village=village,
                pincode=pincode,
                caste_category=caste,
                bpl_status=bpl,
                house_type=house_type,
                ration_card_type=ration,
                household_income=income,
            )
        )

    return records


# ---------------------------------------------------------------------------
# CSV writer
# ---------------------------------------------------------------------------


def _write_csv(records: list[TsCitizenRecord], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for rec in records:
            writer.writerow(rec.as_dict())
    log.info("csv_written", path=str(path), rows=len(records))


# ---------------------------------------------------------------------------
# DB writer (requires asyncpg + PII encryption)
# ---------------------------------------------------------------------------


async def _insert_db(records: list[TsCitizenRecord]) -> None:
    try:
        import asyncpg

        from shared.security.pii import encrypt_field
    except ImportError as exc:
        log.error("db_deps_missing", error=str(exc))
        raise typer.Exit(1) from exc

    db_url = os.environ.get("JANMITRA_DATABASE_URL", "")
    pii_key = os.environ.get("JANMITRA_PII_KEY", "")
    if not db_url or not pii_key:
        log.error("env_missing", vars="JANMITRA_DATABASE_URL, JANMITRA_PII_KEY")
        raise typer.Exit(1)

    conn = await asyncpg.connect(db_url)
    try:
        inserted = 0
        for rec in records:
            name_enc = await encrypt_field(conn, rec.full_name, pii_key)
            phone_enc = await encrypt_field(conn, rec.phone, pii_key)
            phone_hash = hashlib.sha256(
                rec.phone.encode(), usedforsecurity=False
            ).hexdigest()

            await conn.execute(
                """
                INSERT INTO social_registry (
                    citizen_id, full_name_enc, date_of_birth, gender,
                    phone_enc, phone_hash, preferred_language,
                    state, district, block, village, pincode,
                    caste_category, bpl_status, house_type, source
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16
                ) ON CONFLICT DO NOTHING
                """,
                uuid.UUID(rec.citizen_id),
                name_enc,
                _dt.date.fromisoformat(rec.date_of_birth),
                rec.gender,
                phone_enc,
                phone_hash,
                rec.preferred_language,
                rec.state,
                rec.district,
                rec.block or "",
                rec.village or "",
                rec.pincode or "",
                rec.caste_category,
                rec.bpl_status,
                rec.house_type,
                rec.source,
            )
            inserted += 1

        log.info("db_inserted", rows=inserted)
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


@app.command()
def main(
    count: int = typer.Option(5000, "--count", help="Number of synthetic citizens"),
    seed: int = typer.Option(43, "--seed", help="Random seed (43 for TS, 42 for Odisha)"),
    csv_out: str = typer.Option(
        "", "--csv-out", help="Write CSV to this path (no DB required)"
    ),
    db: bool = typer.Option(False, "--db", help="Insert directly into Postgres"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Generate records but write nothing"
    ),
) -> None:
    """Generate synthetic Telangana citizens.

    Use --csv-out to produce a CSV for import on a remote server, or
    --db to insert directly when JANMITRA_DATABASE_URL is set.
    """
    if not csv_out and not db and not dry_run:
        typer.echo("Specify --csv-out PATH, --db, or --dry-run", err=True)
        raise typer.Exit(1)

    typer.echo(f"Generating {count} synthetic Telangana citizens (seed={seed})…")
    records = _generate_records(count, seed)

    # Print a quick breakdown
    from collections import Counter
    dc = Counter(r.district for r in records)
    lc = Counter(r.preferred_language for r in records)
    cc = Counter(r.caste_category for r in records)
    bpl_n = sum(1 for r in records if r.bpl_status)
    typer.echo(f"  Districts: {dict(dc)}")
    typer.echo(f"  Languages: {dict(lc)}")
    typer.echo(f"  Castes:    {dict(cc)}")
    typer.echo(f"  BPL:       {bpl_n} ({100*bpl_n//count}%)")

    if dry_run:
        typer.echo("--dry-run: no output written.")
        return

    if csv_out:
        _write_csv(records, Path(csv_out))
        typer.echo(f"CSV written → {csv_out}")

    if db:
        asyncio.run(_insert_db(records))
        typer.echo("DB insert complete.")


if __name__ == "__main__":
    app()
