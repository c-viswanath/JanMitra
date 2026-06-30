"""Generate synthetic citizens, households, IDs, and consent records.

Run-of-the-day Phase-1 seed script. Produces ``--count`` citizens
(default 10000) across the three pilot districts using Census-2011
weights, asks a local open-source LLM (Qwen2.5 7B via Ollama) for the
flavor fields (English + Odia names, address, village), validates each
record against the Pydantic write-models in ``shared/models/identity.py``,
and INSERTs into Postgres using ``pgp_sym_encrypt`` for every encrypted
column.

CLI
---
    uv run python -m db.synthetic.generate_citizens \\
        --count 10000 \\
        --seed 42 \\
        --ollama-url http://localhost:11434 \\
        --ollama-model gemma3:4b \\
        --batch-size 8

Default model is ``gemma3:4b`` (4B params, ~3 GB, fast on M-series). The
prompts and Ollama structured-output (JSON Schema) format are tuned for
this size. For higher-fidelity Odia transliteration, set
``--ollama-model qwen2.5:7b --batch-size 50``.

Flags
~~~~~
    --dry-run     Build everything in memory; do NOT touch the database.
    --no-ollama   Skip the LLM entirely; use fallback names. Useful in CI.

Idempotency
-----------
The script is intended to be run once on an empty database. If any
rows already exist in ``social_registry`` we abort. A future
``--continue`` flag will allow resuming.

Logging
-------
We log district counts, batch latencies, retry counts and fallback
counts using ``structlog``. We NEVER log decrypted names, phone
numbers, Aadhaars, or any other PII payload. Only field NAMES, hashes,
and counts.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import hashlib
import math
import os
import random
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Final

import asyncpg
import structlog
import typer
from pydantic import ValidationError
from rich.progress import (
    BarColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

# Pydantic models — canonical mirror of janmitra_schema.sql.
from shared.models.identity import (
    ConsentRecordCreate,
    HouseholdMemberCreate,
    IdMappingCreate,
    SocialRegistryCreate,
)

from .census_distributions import (
    DISTRICTS,
    GENDER_RATIO,
    HOUSE_TYPE_WEIGHTS,
    HOUSE_TYPE_WEIGHTS_TRIBAL,
    HOUSE_TYPES,
    LANGUAGE_POSITIONAL_WEIGHTS,
    RATION_CARD_TYPES_WEIGHTS,
)
from .odia_seed_names import (
    make_fallback_name,
    make_phone,
    make_pincode,
    make_village,
)
from .ollama_client import OllamaClient, OllamaError
from .prompts import RECORDS_JSON_SCHEMA, SYSTEM_PROMPT, build_user_prompt

logger = structlog.get_logger(__name__)

app = typer.Typer(add_completion=False, no_args_is_help=False)


# ---------------------------------------------------------------------------
# Internal dataclasses (in-memory plan before INSERT)
# ---------------------------------------------------------------------------


@dataclass
class CitizenSpec:
    """Demographic envelope handed to the LLM and to fallback generators."""

    district: str
    gender: str
    age: int
    caste_category: str
    preferred_language: str
    bpl_status: bool
    block: str

    def llm_dict(self) -> dict[str, Any]:
        return {
            "district": self.district,
            "gender": self.gender,
            "age": self.age,
            "caste_category": self.caste_category,
            "preferred_language": self.preferred_language,
        }


@dataclass
class CitizenPlan:
    """A fully-resolved citizen record ready to INSERT.

    UUIDs are assigned client-side so we can wire households and ID
    mappings together before we hit the DB.
    """

    citizen_id: uuid.UUID
    spec: CitizenSpec
    full_name_en: str
    full_name_odia: str | None
    village: str
    pincode: str
    phone: str | None  # plaintext (90% of citizens)
    aadhaar: str  # plaintext 12-digit
    date_of_birth: _dt.date
    fallback_used: bool = False


@dataclass
class HouseholdPlan:
    household_id: uuid.UUID
    citizen_ids: list[uuid.UUID]
    head_citizen_id: uuid.UUID
    address_line1: str
    address_line2: str | None
    district: str
    block: str
    pincode: str
    house_type: str
    ration_card_type: str
    ration_card_no: str | None
    member_relationships: dict[uuid.UUID, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# Use the shared normalize_phone from pii.py so hashing is consistent.
from shared.security.pii import (  # noqa: E402
    normalize_phone as _normalize_phone,
)


def _phone_hash(p: str) -> str:
    return _sha256_hex(_normalize_phone(p))


# ---------------------------------------------------------------------------
# Verhoeff algorithm tables — used to ensure synthetic Aadhaars FAIL the
# checksum check so no synthetic number can ever be mistaken for a real one.
# ---------------------------------------------------------------------------
_V_D: Final[list[list[int]]] = [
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
_V_P: Final[list[list[int]]] = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def _verhoeff_valid(n: str) -> bool:
    c = 0
    for i, d in enumerate(reversed(n)):
        c = _V_D[c][_V_P[i % 8][int(d)]]
    return c == 0


def _make_aadhaar(rng: random.Random) -> str:
    """Synthetic 12-digit Aadhaar that is GUARANTEED to fail Verhoeff validation.

    First digit is never 0 or 1 per UIDAI format. If the random value
    accidentally passes Verhoeff, we flip the last digit so it always fails —
    preventing any synthetic Aadhaar from being mistaken for a real one.
    """
    first = rng.choice("23456789")
    rest = "".join(rng.choices("0123456789", k=11))
    candidate = first + rest
    if _verhoeff_valid(candidate):
        # Increment last digit mod 10 to break the checksum.
        candidate = candidate[:-1] + str((int(candidate[-1]) + 1) % 10)
    return candidate


def _make_ration_card_no(rng: random.Random) -> str:
    """12-character alpha-numeric synthetic ration card number."""
    return "".join(rng.choices("ABCDEFGHJKMNPQRSTUVWXYZ23456789", k=12))


def _dob_from_age(age: int, rng: random.Random, today: _dt.date) -> _dt.date:
    """Synthesise a plausible DOB such that the person is exactly `age` years old today.

    `year = today.year - age` is only correct if the birthday has already
    occurred this year. We pick a random month/day and subtract an extra year
    when the generated date falls after today (birthday not yet reached).
    """
    year = today.year - age
    month = rng.randint(1, 12)
    if month == 2:
        day = rng.randint(1, 28)
    elif month in (4, 6, 9, 11):
        day = rng.randint(1, 30)
    else:
        day = rng.randint(1, 31)
    candidate = _dt.date(year, month, day)
    if candidate > today:
        # Birthday hasn't occurred yet this year — subtract one more year so
        # the person is truly `age` years old, not `age - 1`.
        try:
            candidate = candidate.replace(year=year - 1)
        except ValueError:
            # Feb 29 on a non-leap year — clamp to Feb 28.
            candidate = _dt.date(year - 1, month, 28)
    return candidate


def _weighted_sample(
    rng: random.Random,
    choices: list[str],
    weights: list[float],
) -> str:
    return rng.choices(choices, weights=weights, k=1)[0]


# ---------------------------------------------------------------------------
# Spec generation (deterministic from --seed)
# ---------------------------------------------------------------------------


def _district_counts(total: int) -> dict[str, int]:
    """Split ``total`` across pilot districts by census weight.

    The largest fractional remainder picks up the rounding leftover so
    the counts sum exactly to ``total``.
    """
    raw = {d: total * meta["weight"] for d, meta in DISTRICTS.items()}
    floors = {d: math.floor(v) for d, v in raw.items()}
    leftover = total - sum(floors.values())
    fracs = sorted(
        ((d, raw[d] - floors[d]) for d in raw),
        key=lambda kv: kv[1],
        reverse=True,
    )
    for i in range(leftover):
        floors[fracs[i % len(fracs)][0]] += 1
    return floors


def _make_specs(count: int, rng: random.Random) -> list[CitizenSpec]:
    """Build the full list of CitizenSpec envelopes.

    Adults only (18-75). The schema treats social_registry as an
    adult-citizen registry; minor household members are not generated.
    """
    today = _dt.date.today()  # noqa: F841  # used implicitly via _dob_from_age caller
    counts = _district_counts(count)
    specs: list[CitizenSpec] = []
    for district, n in counts.items():
        meta = DISTRICTS[district]
        languages = meta["languages"]
        lang_weights = LANGUAGE_POSITIONAL_WEIGHTS[: len(languages)]
        # Normalize in case the district has only 2 langs.
        total_w = sum(lang_weights)
        lang_weights = [w / total_w for w in lang_weights]

        caste_keys = list(meta["caste"].keys())
        caste_weights = [meta["caste"][k] for k in caste_keys]

        gender_keys = list(GENDER_RATIO.keys())
        gender_weights = [GENDER_RATIO[k] for k in gender_keys]

        blocks = meta["blocks"]
        bpl_pct = meta["bpl_pct"]

        for _ in range(n):
            specs.append(
                CitizenSpec(
                    district=district,
                    gender=_weighted_sample(rng, gender_keys, gender_weights),
                    age=rng.randint(18, 75),
                    caste_category=_weighted_sample(rng, caste_keys, caste_weights),
                    preferred_language=_weighted_sample(rng, languages, lang_weights),
                    bpl_status=rng.random() < bpl_pct,
                    block=rng.choice(blocks),
                )
            )
    # Shuffle so the per-district blocks don't dominate the head of the list.
    rng.shuffle(specs)
    return specs


# ---------------------------------------------------------------------------
# Filling in the flavor fields (LLM + fallback)
# ---------------------------------------------------------------------------


async def _fill_with_ollama(
    client: OllamaClient,
    specs: list[CitizenSpec],
    batch_size: int,
    rng: random.Random,
    seed: int,
) -> tuple[list[dict[str, Any]], int, int]:
    """Run the LLM in batches; return (filled, retry_count, fallback_count).

    Each filled entry is a dict with keys
    ``full_name_en / full_name_odia / address_line1 / address_line2 / village``.
    On batch failure (LLM error or per-record validation failure) the
    individual records fall back to ``make_fallback_name`` / ``make_village``.
    """
    filled: list[dict[str, Any] | None] = [None] * len(specs)
    retry_count = 0
    fallback_count = 0

    for start in range(0, len(specs), batch_size):
        batch = specs[start : start + batch_size]
        user_prompt = build_user_prompt([s.llm_dict() for s in batch])
        t0 = time.perf_counter()
        try:
            records = await client.generate_records(
                system=SYSTEM_PROMPT,
                user=user_prompt,
                count=len(batch),
                seed=seed + start,
                # Structured-output enforcement (Ollama >= 0.5). Required for
                # small models like gemma3:4b that drift without it.
                json_schema=RECORDS_JSON_SCHEMA,
            )
        except OllamaError as e:
            logger.warning(
                "ollama.batch.failed",
                batch_start=start,
                batch_size=len(batch),
                error=str(e)[:200],
            )
            records = None

        latency_ms = int((time.perf_counter() - t0) * 1000)
        logger.info(
            "ollama.batch.done",
            batch_start=start,
            batch_size=len(batch),
            latency_ms=latency_ms,
            ok=records is not None,
        )

        if records is None:
            # Whole batch fell back.
            for i, spec in enumerate(batch):
                filled[start + i] = _fallback_record(spec, rng)
                fallback_count += 1
            continue

        for i, (spec, rec) in enumerate(zip(batch, records, strict=True)):
            ok = _validate_llm_record(rec)
            if not ok:
                retry_count += 1
                filled[start + i] = _fallback_record(spec, rng)
                fallback_count += 1
            else:
                # Make sure the village makes sense for the district; if
                # the LLM emitted an obviously empty value, repair it.
                if not rec.get("village"):
                    rec["village"] = make_village(spec.district, rng)
                filled[start + i] = {
                    "full_name_en": rec["full_name_en"],
                    "full_name_odia": rec.get("full_name_odia") or None,
                    "address_line1": rec.get("address_line1") or "House",
                    "address_line2": rec.get("address_line2") or None,
                    "village": rec["village"],
                }

    # ``filled`` is now fully populated.
    return [r for r in filled if r is not None], retry_count, fallback_count


def _validate_llm_record(rec: dict[str, Any]) -> bool:
    """Cheap structural check before we hand to Pydantic.

    The Pydantic model validates the full SocialRegistryCreate row later;
    here we only care that the LLM gave us the required string fields.
    """
    if not isinstance(rec, dict):
        return False
    name_en = rec.get("full_name_en")
    if not isinstance(name_en, str) or not name_en.strip():
        return False
    addr1 = rec.get("address_line1")
    return isinstance(addr1, str)


def _fallback_record(spec: CitizenSpec, rng: random.Random) -> dict[str, Any]:
    name_en, name_or = make_fallback_name(spec.district, spec.gender, rng)
    village = make_village(spec.district, rng)
    return {
        "full_name_en": name_en,
        "full_name_odia": name_or,
        "address_line1": f"House {rng.randint(1, 999)}, {village}",
        "address_line2": None,
        "village": village,
    }


def _fill_no_ollama(
    specs: list[CitizenSpec],
    rng: random.Random,
) -> list[dict[str, Any]]:
    return [_fallback_record(s, rng) for s in specs]


# ---------------------------------------------------------------------------
# Building CitizenPlans + HouseholdPlans
# ---------------------------------------------------------------------------


def _build_citizen_plans(
    specs: list[CitizenSpec],
    filled: list[dict[str, Any]],
    rng: random.Random,
) -> list[CitizenPlan]:
    today = _dt.date.today()
    plans: list[CitizenPlan] = []
    for spec, rec in zip(specs, filled, strict=True):
        phone = make_phone(rng) if rng.random() < 0.90 else None
        plan = CitizenPlan(
            citizen_id=uuid.uuid4(),
            spec=spec,
            full_name_en=rec["full_name_en"].strip(),
            full_name_odia=(rec.get("full_name_odia") or None),
            village=rec["village"],
            pincode=make_pincode(spec.district, rng),
            phone=phone,
            aadhaar=_make_aadhaar(rng),
            date_of_birth=_dob_from_age(spec.age, rng, today),
            fallback_used=False,
        )
        # Validate before grouping so we don't waste time on broken rows.
        try:
            SocialRegistryCreate(
                citizen_id=plan.citizen_id,
                full_name=plan.full_name_en,
                full_name_odia=plan.full_name_odia,
                date_of_birth=plan.date_of_birth,
                gender=plan.spec.gender,
                phone=plan.phone,
                preferred_language=plan.spec.preferred_language,
                district=plan.spec.district,
                block=plan.spec.block,
                village=plan.village,
                pincode=plan.pincode,
                caste_category=plan.spec.caste_category,
                bpl_status=plan.spec.bpl_status,
            )
        except ValidationError as e:
            # Fall back to a clean name and retry once.
            name_en, name_or = make_fallback_name(spec.district, spec.gender, rng)
            plan.full_name_en = name_en
            plan.full_name_odia = name_or
            plan.fallback_used = True
            logger.warning(
                "pydantic.fallback",
                citizen_id=str(plan.citizen_id),
                errors=len(e.errors()),
            )
        plans.append(plan)
    return plans


def _group_into_households(
    plans: list[CitizenPlan],
    rng: random.Random,
) -> list[HouseholdPlan]:
    """Group every ~4 adjacent citizens (same district) into one household."""
    # Sort by district so households share a district.
    plans_by_district: dict[str, list[CitizenPlan]] = {}
    for p in plans:
        plans_by_district.setdefault(p.spec.district, []).append(p)

    households: list[HouseholdPlan] = []
    ration_keys = list(RATION_CARD_TYPES_WEIGHTS.keys())
    ration_weights = list(RATION_CARD_TYPES_WEIGHTS.values())

    for district, group in plans_by_district.items():
        # Tribal districts: ST share > 0.3 → kutcha-skewed weights.
        st_share = DISTRICTS[district]["caste"]["ST"]
        house_weights = (
            HOUSE_TYPE_WEIGHTS_TRIBAL if st_share > 0.30 else HOUSE_TYPE_WEIGHTS
        )

        for i in range(0, len(group), 4):
            members = group[i : i + 4]
            if not members:
                continue
            head = max(members, key=lambda p: p.spec.age)
            household_id = uuid.uuid4()
            ration_type = rng.choices(ration_keys, weights=ration_weights, k=1)[0]
            ration_no = None if ration_type == "NONE" else _make_ration_card_no(rng)

            relationships: dict[uuid.UUID, str] = {}
            non_head = [p for p in members if p.citizen_id != head.citizen_id]
            spouse_assigned = False
            for member in non_head:
                if (
                    not spouse_assigned
                    and member.spec.gender != head.spec.gender
                    and abs(member.spec.age - head.spec.age) <= 15
                ):
                    relationships[member.citizen_id] = "spouse"
                    spouse_assigned = True
                elif member.spec.age + 18 <= head.spec.age:
                    relationships[member.citizen_id] = (
                        "son" if member.spec.gender == "M" else "daughter"
                    )
                elif member.spec.age >= head.spec.age + 18:
                    relationships[member.citizen_id] = (
                        "father" if member.spec.gender == "M" else "mother"
                    )
                else:
                    relationships[member.citizen_id] = (
                        "brother" if member.spec.gender == "M" else "sister"
                    )
            relationships[head.citizen_id] = "self"

            address_line1 = (
                f"House {rng.randint(1, 999)}, {head.village}"
            )

            households.append(
                HouseholdPlan(
                    household_id=household_id,
                    citizen_ids=[p.citizen_id for p in members],
                    head_citizen_id=head.citizen_id,
                    address_line1=address_line1,
                    address_line2=None,
                    district=district,
                    block=head.spec.block,
                    pincode=head.pincode,
                    house_type=rng.choices(
                        HOUSE_TYPES, weights=house_weights, k=1
                    )[0],
                    ration_card_type=ration_type,
                    ration_card_no=ration_no,
                    member_relationships=relationships,
                )
            )

            # Stitch household_id onto each member so the social_registry
            # insert knows it.
            for member in members:
                member.spec_household_id = household_id  # type: ignore[attr-defined]

    return households


# ---------------------------------------------------------------------------
# Database inserts
# ---------------------------------------------------------------------------


_INSERT_HOUSEHOLD = """
INSERT INTO households (
    household_id, head_citizen_id, ration_card_no_enc, ration_card_type,
    address_line1, address_line2, district, block, pincode, house_type
) VALUES (
    $1, NULL,
    CASE WHEN $2::text IS NULL THEN NULL ELSE pgp_sym_encrypt($2, $3) END,
    $4, $5, $6, $7, $8, $9, $10
)
"""

_INSERT_SOCIAL_REGISTRY = """
INSERT INTO social_registry (
    citizen_id, full_name_enc, full_name_odia, date_of_birth, gender,
    phone_enc, phone_hash, preferred_language, district, block, village,
    pincode, caste_category, bpl_status, household_id
) VALUES (
    $1, pgp_sym_encrypt($2, $3), $4, $5, $6,
    CASE WHEN $7::text IS NULL THEN NULL ELSE pgp_sym_encrypt($7, $3) END,
    $8, $9, $10, $11, $12, $13, $14, $15, $16
)
"""

_UPDATE_HOUSEHOLD_HEAD = """
UPDATE households SET head_citizen_id = $1 WHERE household_id = $2
"""

_INSERT_HOUSEHOLD_MEMBER = """
INSERT INTO household_members (household_id, citizen_id, relationship_to_head)
VALUES ($1, $2, $3)
"""

_INSERT_ID_MAPPING = """
INSERT INTO id_mappings (
    mapping_id, citizen_id, id_type, id_value_enc, id_value_hash
) VALUES (uuid_generate_v4(), $1, $2, pgp_sym_encrypt($3, $4), $5)
"""

_INSERT_CONSENT = """
INSERT INTO consent_records (
    consent_id, citizen_id, purpose, data_fields, requester, granted,
    granted_at, expires_at
) VALUES (
    uuid_generate_v4(), $1, $2, $3::text[], $4, TRUE, now(), $5
)
"""


async def _insert_all(
    conn: asyncpg.Connection,
    plans: list[CitizenPlan],
    households: list[HouseholdPlan],
    pii_key: str,
) -> None:
    """Run inserts inside a single transaction, in dependency order."""
    five_years = _dt.timedelta(days=365 * 5)
    expires_at = _dt.datetime.now(_dt.UTC) + five_years

    async with conn.transaction():
        # 1. households (no head_citizen_id yet — FK is nullable)
        await conn.executemany(
            _INSERT_HOUSEHOLD,
            [
                (
                    h.household_id,
                    h.ration_card_no,
                    pii_key,
                    h.ration_card_type,
                    h.address_line1,
                    h.address_line2,
                    h.district,
                    h.block,
                    h.pincode,
                    h.house_type,
                )
                for h in households
            ],
        )

        # 2. social_registry (now FK to households exists)
        await conn.executemany(
            _INSERT_SOCIAL_REGISTRY,
            [
                (
                    p.citizen_id,
                    p.full_name_en,
                    pii_key,
                    p.full_name_odia,
                    p.date_of_birth,
                    p.spec.gender,
                    p.phone,  # may be None
                    _phone_hash(p.phone) if p.phone else None,
                    p.spec.preferred_language,
                    p.spec.district,
                    p.spec.block,
                    p.village,
                    p.pincode,
                    p.spec.caste_category,
                    p.spec.bpl_status,
                    getattr(p.spec, "spec_household_id", None)
                    or _find_household_id_for(p, households),
                )
                for p in plans
            ],
        )

        # 3. households.head_citizen_id = ...
        await conn.executemany(
            _UPDATE_HOUSEHOLD_HEAD,
            [(h.head_citizen_id, h.household_id) for h in households],
        )

        # 4. household_members
        member_rows: list[tuple[uuid.UUID, uuid.UUID, str]] = []
        for h in households:
            for cid in h.citizen_ids:
                # Validate via the Pydantic write-model. Cheap call but
                # documents intent.
                rel = h.member_relationships[cid]
                HouseholdMemberCreate(
                    household_id=h.household_id,
                    citizen_id=cid,
                    relationship_to_head=rel,
                )
                member_rows.append((h.household_id, cid, rel))
        await conn.executemany(_INSERT_HOUSEHOLD_MEMBER, member_rows)

        # 5. id_mappings — Aadhaar per citizen, ration_card per household head.
        aadhaar_rows: list[tuple[uuid.UUID, str, str, str, str]] = []
        for p in plans:
            IdMappingCreate(
                citizen_id=p.citizen_id,
                id_type="aadhaar",
                id_value=p.aadhaar,
            )
            aadhaar_rows.append(
                (
                    p.citizen_id,
                    "aadhaar",
                    p.aadhaar,
                    pii_key,
                    _sha256_hex(p.aadhaar),
                )
            )
        await conn.executemany(_INSERT_ID_MAPPING, aadhaar_rows)

        ration_rows: list[tuple[uuid.UUID, str, str, str, str]] = []
        for h in households:
            if not h.ration_card_no:
                continue
            IdMappingCreate(
                citizen_id=h.head_citizen_id,
                id_type="ration",
                id_value=h.ration_card_no,
            )
            ration_rows.append(
                (
                    h.head_citizen_id,
                    "ration",
                    h.ration_card_no,
                    pii_key,
                    _sha256_hex(h.ration_card_no),
                )
            )
        if ration_rows:
            await conn.executemany(_INSERT_ID_MAPPING, ration_rows)

        # 6. consent_records:
        #    a) 'service_operation' — covers phone + full_name (basic service calls)
        #    b) 'identity_verification' — covers id_value (Aadhaar / ration reads)
        #    Without (b), any read of id_mappings via read_pii_with_consent will
        #    raise ConsentRequiredError even though we just inserted the data.
        consent_rows: list[tuple[uuid.UUID, str, list[str], str, _dt.datetime]] = []
        for p in plans:
            ConsentRecordCreate(
                citizen_id=p.citizen_id,
                purpose="service_operation",
                data_fields=["phone", "full_name"],
                requester="janmitra-platform",
                granted=True,
                expires_at=expires_at,
            )
            consent_rows.append(
                (p.citizen_id, "service_operation", ["phone", "full_name"],
                 "janmitra-platform", expires_at)
            )
            ConsentRecordCreate(
                citizen_id=p.citizen_id,
                purpose="identity_verification",
                data_fields=["id_value"],
                requester="janmitra-platform",
                granted=True,
                expires_at=expires_at,
            )
            consent_rows.append(
                (p.citizen_id, "identity_verification", ["id_value"],
                 "janmitra-platform", expires_at)
            )
        await conn.executemany(_INSERT_CONSENT, consent_rows)


def _find_household_id_for(
    plan: CitizenPlan, households: list[HouseholdPlan]
) -> uuid.UUID:
    """Linear fallback if ``spec_household_id`` wasn't stitched on.

    Used only as a defensive backstop — ``_group_into_households``
    sets ``spec_household_id`` on every citizen's spec.
    """
    for h in households:
        if plan.citizen_id in h.citizen_ids:
            return h.household_id
    raise RuntimeError(
        f"citizen {plan.citizen_id} not assigned to any household"
    )


# ---------------------------------------------------------------------------
# Top-level orchestration
# ---------------------------------------------------------------------------


async def _abort_if_not_empty(conn: asyncpg.Connection) -> None:
    n = await conn.fetchval("SELECT count(*) FROM social_registry")
    if n and int(n) > 0:
        raise typer.BadParameter(
            f"social_registry already has {n} rows. Refusing to insert; "
            "use a fresh database or add a --continue flag (not yet "
            "implemented).",
        )


def _dsn_from_env() -> str:
    """Convert SQLAlchemy-style DATABASE_URL to a plain asyncpg DSN."""
    raw = os.environ.get(
        "DATABASE_URL",
        "postgresql://janmitra:janmitra_dev@localhost:5432/janmitra",
    )
    # asyncpg doesn't understand the '+asyncpg' driver suffix.
    return raw.replace("postgresql+asyncpg://", "postgresql://", 1)


async def _run(
    count: int,
    seed: int,
    ollama_url: str,
    ollama_model: str,
    batch_size: int,
    dry_run: bool,
    no_ollama: bool,
) -> None:
    rng = random.Random(seed)
    pii_key = os.environ.get("JANMITRA_PII_KEY")
    if not dry_run and not pii_key:
        raise typer.BadParameter(
            "JANMITRA_PII_KEY must be set (see .env.example)"
        )

    # 1. Build deterministic spec list.
    specs = _make_specs(count, rng)
    district_counts = {d: 0 for d in DISTRICTS}
    for s in specs:
        district_counts[s.district] += 1
    logger.info(
        "synthetic.specs.ready",
        total=len(specs),
        per_district=district_counts,
    )

    # 2. Resolve flavor fields (LLM or fallback).
    retry_count = 0
    fallback_count = 0
    if no_ollama:
        filled = _fill_no_ollama(specs, rng)
        fallback_count = len(filled)
        logger.info("synthetic.llm.skipped", reason="--no-ollama")
    else:
        async with OllamaClient(ollama_url, ollama_model) as client:
            healthy = await client.health()
            if not healthy:
                logger.warning(
                    "ollama.unreachable.using_fallback", url=ollama_url
                )
                filled = _fill_no_ollama(specs, rng)
                fallback_count = len(filled)
            else:
                await client.ensure_model()
                filled, retry_count, fallback_count = await _fill_with_ollama(
                    client, specs, batch_size, rng, seed
                )

    # 3. Build CitizenPlans and group into households.
    plans = _build_citizen_plans(specs, filled, rng)
    households = _group_into_households(plans, rng)
    logger.info(
        "synthetic.plans.ready",
        citizens=len(plans),
        households=len(households),
        retries=retry_count,
        fallbacks=fallback_count,
    )

    if dry_run:
        logger.info("synthetic.dry_run.done")
        return

    # 4. Insert into Postgres.
    dsn = _dsn_from_env()
    conn = await asyncpg.connect(dsn)
    try:
        await _abort_if_not_empty(conn)
        with Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total} citizens"),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
        ) as progress:
            task = progress.add_task("Inserting", total=len(plans))
            t0 = time.perf_counter()
            await _insert_all(conn, plans, households, pii_key or "")
            progress.update(task, completed=len(plans))
            logger.info(
                "synthetic.insert.done",
                citizens=len(plans),
                households=len(households),
                elapsed_s=round(time.perf_counter() - t0, 2),
            )
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
# Typer entry point
# ---------------------------------------------------------------------------


@app.command()
def main(
    count: int = typer.Option(10000, help="Total citizens to generate."),
    seed: int = typer.Option(42, help="Deterministic RNG seed."),
    ollama_url: str = typer.Option(
        "http://localhost:11434",
        envvar="OLLAMA_BASE_URL",
        help="Ollama base URL.",
    ),
    ollama_model: str = typer.Option(
        "gemma3:4b",
        envvar="OLLAMA_MODEL",
        help="Ollama model tag. Default gemma3:4b (4B params, fast on M-series). "
             "Override to qwen2.5:7b for better Odia-script transliteration if available.",
    ),
    batch_size: int = typer.Option(
        8,
        help="Citizens per LLM batch (specs per chat call). 8 is tuned for "
             "gemma3:4b's 4K context; raise to ~50 for 7B+ models.",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Build everything in memory; skip DB writes."
    ),
    no_ollama: bool = typer.Option(
        False,
        "--no-ollama",
        help="Skip Ollama entirely; use fallback names only. CI-safe.",
    ),
) -> None:
    """Generate a deterministic synthetic citizen corpus and load it."""
    if count <= 0:
        raise typer.BadParameter("count must be > 0")
    if batch_size <= 0:
        raise typer.BadParameter("batch_size must be > 0")

    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ]
    )

    try:
        asyncio.run(
            _run(
                count=count,
                seed=seed,
                ollama_url=ollama_url,
                ollama_model=ollama_model,
                batch_size=batch_size,
                dry_run=dry_run,
                no_ollama=no_ollama,
            )
        )
    except typer.BadParameter:
        raise
    except KeyboardInterrupt:
        logger.warning("synthetic.interrupted")
        sys.exit(130)


if __name__ == "__main__":
    app()
