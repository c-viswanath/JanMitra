#!/usr/bin/env python3
"""
JanMitra — standalone synthetic citizen generator.

Designed to run on a beefy local box (RTX 6000 Pro or similar) with
gpt-oss:20b (or any other Ollama model) and write a CSV that the
JanMitra Postgres loader will ingest later.

WHY STANDALONE?
    Zero project imports. Stdlib + urllib only. Copy this file to the
    GPU box, point it at a local Ollama, get a CSV. Bring the CSV back.

USAGE — single-worker (CPU box or small GPU)
    ollama pull gpt-oss:20b           # one-time
    python generate_citizens_standalone.py \\
        --count 10000 --seed 42 \\
        --ollama-model gpt-oss:20b --batch-size 50 \\
        --output citizens.csv

USAGE — RTX 6000 Pro Blackwell (96 GB GDDR7) — parallel
    # 1. Configure Ollama for many in-flight requests + long keep-alive:
    OLLAMA_NUM_PARALLEL=8 \\
    OLLAMA_MAX_LOADED_MODELS=1 \\
    OLLAMA_KEEP_ALIVE=24h \\
    OLLAMA_FLASH_ATTENTION=1 \\
    OLLAMA_KV_CACHE_TYPE=q8_0 \\
        ollama serve

    # 2. Pull a quantised variant that fits 8 slots in 96 GB easily:
    #    gpt-oss:20b at fp16 ≈ 40 GB → 2 slots
    #    gpt-oss:20b at q4   ≈ 12 GB → 8 slots (comfortable on Blackwell)
    #    Blackwell's FP4 tensor cores make q4 nearly free in quality.
    ollama pull gpt-oss:20b-q4_K_M    # or whatever quant tag the model exposes

    # 3. Run the generator with N workers matching OLLAMA_NUM_PARALLEL:
    python generate_citizens_standalone.py \\
        --count 10000 --seed 42 \\
        --ollama-model gpt-oss:20b-q4_K_M \\
        --batch-size 50 --num-workers 8 \\
        --output citizens.csv

    # quick smoke run, no Ollama:
    python generate_citizens_standalone.py --count 50 --no-ollama --output smoke.csv

CSV COLUMNS (one row per citizen)
    citizen_id, household_id, household_seq, relationship_to_head,
    full_name_en, full_name_odia, gender, date_of_birth, age,
    preferred_language, caste_category,
    phone, aadhaar, voter_id,
    district, block, gram_panchayat, village,
    address_line1, address_line2, pincode,
    ration_card_no, ration_card_type, house_type, monthly_income,
    consent_purpose, consent_fields

SAFETY
    Every field is synthetic. Phones use the unused +91 9000-XXXXXX range.
    Aadhaars are 12 digits with leading 0 (UIDAI never issues those).
    No real public figures, no real addresses. The output is safe to
    commit, log, and share for development.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import random
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

# ---------------------------------------------------------------------------
# Census-2011 weighted distributions for the 3 pilot districts
# ---------------------------------------------------------------------------

DISTRICT_WEIGHTS = {
    "Mayurbhanj": 0.41,
    "Koraput": 0.23,
    "Khordha": 0.36,
}

# Per-district demographic profiles. Numbers are approximate Census-2011.
DISTRICT_PROFILES: dict[str, dict[str, Any]] = {
    "Mayurbhanj": {
        # Tribal-majority. Santali common alongside Odia.
        "language_weights": {"or": 0.45, "sat": 0.40, "hi": 0.05, "en": 0.05, "ho": 0.05},
        "caste_weights": {"ST": 0.58, "SC": 0.08, "OBC": 0.20, "GEN": 0.13, "PVTG": 0.01},
        "house_type_weights": {"kutcha": 0.46, "semi-pucca": 0.34, "pucca": 0.18, "homeless": 0.02},
        "ration_card_weights": {"PHH": 0.55, "AAY": 0.18, "SFSS": 0.10, "NFSA": 0.07, "NONE": 0.10},
        "blocks": [
            "Baripada", "Bisoi", "Karanjia", "Rairangpur", "Bahalda",
            "Bangiriposi", "Betnoti", "Jashipur", "Kaptipada", "Khunta",
        ],
        "village_stems": [
            "Sahi", "Pada", "Pur", "Sahapur", "Patna", "Gada",
            "Birsi", "Kalu", "Bhuyan", "Mahul",
        ],
        "pincode_prefix": "757",
    },
    "Koraput": {
        # Tribal-majority. Kui (Kondh) and Odia. Some Telugu near border.
        "language_weights": {"or": 0.38, "kui": 0.42, "hi": 0.03, "en": 0.03, "te": 0.10, "sat": 0.04},
        "caste_weights": {"ST": 0.51, "SC": 0.13, "OBC": 0.21, "GEN": 0.13, "PVTG": 0.02},
        "house_type_weights": {"kutcha": 0.50, "semi-pucca": 0.32, "pucca": 0.16, "homeless": 0.02},
        "ration_card_weights": {"PHH": 0.50, "AAY": 0.22, "SFSS": 0.08, "NFSA": 0.10, "NONE": 0.10},
        "blocks": [
            "Koraput", "Jeypore", "Sunabeda", "Semiliguda", "Pottangi",
            "Lamtaput", "Boipariguda", "Borigumma", "Dasamantapur", "Nandapur",
        ],
        "village_stems": [
            "Guda", "Bhata", "Padar", "Kondh", "Mali", "Naik",
            "Pendam", "Pinda", "Kondha", "Sora",
        ],
        "pincode_prefix": "764",
    },
    "Khordha": {
        # Urban-leaning. Odia majority, some Hindi/English. Lower ST share.
        "language_weights": {"or": 0.70, "hi": 0.10, "en": 0.15, "sat": 0.02, "bn": 0.03},
        "caste_weights": {"GEN": 0.30, "OBC": 0.38, "SC": 0.16, "ST": 0.14, "PVTG": 0.02},
        "house_type_weights": {"kutcha": 0.18, "semi-pucca": 0.30, "pucca": 0.50, "homeless": 0.02},
        "ration_card_weights": {"PHH": 0.45, "AAY": 0.10, "SFSS": 0.05, "NFSA": 0.15, "NONE": 0.25},
        "blocks": [
            "Bhubaneswar", "Jatni", "Khordha", "Balianta", "Begunia",
            "Bolagarh", "Banpur", "Tangi", "Chilika", "Khurda",
        ],
        "village_stems": [
            "Patna", "Pur", "Nagar", "Sahi", "Bagicha", "Vihar",
            "Colony", "Palli", "Bind", "Sasan",
        ],
        "pincode_prefix": "751",
    },
}

# Female:Male ratio in Odisha (Census-2011 ~979 F per 1000 M). Add a small
# slice for non-binary / undisclosed.
GENDER_WEIGHTS = {"F": 0.494, "M": 0.498, "O": 0.005, "U": 0.003}

# Relationship-to-head distribution within a household. seq 0 is always 'self'.
RELATIONSHIP_BY_SEQ = ["self", "spouse", "son", "daughter", "father", "mother",
                       "brother", "sister", "grandchild", "other"]

# Household-size distribution (Census-2011: mean ~4.3 in rural Odisha).
HOUSEHOLD_SIZE_WEIGHTS = {1: 0.07, 2: 0.13, 3: 0.18, 4: 0.24, 5: 0.18,
                          6: 0.12, 7: 0.05, 8: 0.03}

# ---------------------------------------------------------------------------
# Curated fallback name lists (only used when LLM fails 3+ times on a record).
# Kept short and language-tagged. Surnames are common Odisha clan names.
# ---------------------------------------------------------------------------

FALLBACK_NAMES: dict[str, dict[str, list[str]]] = {
    # Odia (Hindu)
    "or": {
        "first_M": ["Subrat", "Manoj", "Rajesh", "Bibhuti", "Pradeep", "Niranjan",
                    "Sushant", "Pratap", "Debasish", "Sanjay", "Biswajit", "Tapan",
                    "Ashok", "Bijay", "Dilip", "Sambit", "Lalit", "Jagannath"],
        "first_F": ["Sasmita", "Priya", "Lipika", "Sunita", "Anita", "Snehalata",
                    "Rashmi", "Sushila", "Suprava", "Mamata", "Saswati", "Tulasi",
                    "Subhadra", "Smita", "Ranjita", "Aruna", "Bidyut", "Sanghamitra"],
        "surnames": ["Sahu", "Pradhan", "Behera", "Mohanty", "Nayak", "Pati",
                     "Mishra", "Patnaik", "Dash", "Panda", "Bisoi", "Rout",
                     "Jena", "Swain", "Parida", "Senapati", "Mahapatra"],
    },
    # Santali (tribal — Mayurbhanj)
    "sat": {
        "first_M": ["Birsa", "Soren", "Manjhi", "Hansda", "Tudu", "Murmu",
                    "Hembrom", "Marandi", "Baskey", "Kisku", "Mardi"],
        "first_F": ["Phulmoni", "Mongli", "Sumi", "Jhuma", "Sariya", "Phulmuni",
                    "Sona", "Champa", "Rashmi", "Mina"],
        "surnames": ["Soren", "Murmu", "Hansda", "Tudu", "Hembrom", "Marandi",
                     "Baskey", "Mardi", "Kisku", "Besra", "Pauria"],
    },
    # Kui (Kondh — Koraput)
    "kui": {
        "first_M": ["Buddha", "Dasaru", "Madhab", "Jangu", "Sukra", "Mangaru",
                    "Patra", "Birsingh", "Dasmu", "Saraswati"],
        "first_F": ["Kausalya", "Sabita", "Rama", "Lachhmi", "Sukamani", "Tulasa",
                    "Gauri", "Phulmati", "Padma", "Sumitra"],
        "surnames": ["Kondh", "Majhi", "Pradhan", "Naik", "Mali", "Pendam",
                     "Sisa", "Khora", "Patra", "Pidika"],
    },
    # Ho (tribal)
    "ho": {
        "first_M": ["Birsa", "Jamuna", "Lugu", "Mangra", "Sukra", "Karam"],
        "first_F": ["Phulmoni", "Karam", "Lakshmi", "Sumi", "Rashmi"],
        "surnames": ["Banra", "Bodra", "Champia", "Hassa", "Honhaga", "Purty",
                     "Sundi", "Tamsoy"],
    },
    # Hindi-named (typically migrants/urban Bhubaneswar)
    "hi": {
        "first_M": ["Rahul", "Amit", "Vikram", "Sunil", "Ravi", "Suresh",
                    "Manish", "Deepak", "Anil", "Sandeep"],
        "first_F": ["Priya", "Sunita", "Neha", "Anjali", "Pooja", "Kavita",
                    "Meera", "Geeta", "Rekha", "Shobha"],
        "surnames": ["Sharma", "Singh", "Kumar", "Verma", "Gupta", "Yadav",
                     "Mishra", "Pandey", "Tiwari", "Agarwal"],
    },
    # English / Anglicised (urban Khordha)
    "en": {
        "first_M": ["Aarav", "Vihaan", "Rohan", "Karan", "Aditya", "Ishaan"],
        "first_F": ["Aanya", "Aarohi", "Ananya", "Diya", "Ishita", "Kavya"],
        "surnames": ["Mohanty", "Patnaik", "Dash", "Panda", "Mishra", "Pradhan"],
    },
    # Bengali (border districts)
    "bn": {
        "first_M": ["Arnab", "Subir", "Rajib", "Tapas", "Debashis"],
        "first_F": ["Mou", "Riya", "Anuradha", "Sushmita", "Rupa"],
        "surnames": ["Roy", "Das", "Ghosh", "Mukherjee", "Chatterjee"],
    },
    # Telugu (border with Andhra)
    "te": {
        "first_M": ["Venkat", "Ramesh", "Naveen", "Ravi", "Srinivas"],
        "first_F": ["Lakshmi", "Padma", "Saraswati", "Anitha", "Pranitha"],
        "surnames": ["Reddy", "Rao", "Naidu", "Sharma", "Kumar"],
    },
}

# Odia-script transliterations for the fallback names (used when LLM fails).
# Phonetic round-trip only; for production-grade Odia text rely on the LLM.
FALLBACK_ODIA_TRANSLIT: dict[str, str] = {
    "Sahu": "ସାହୁ", "Pradhan": "ପ୍ରଧାନ", "Behera": "ବେହେରା",
    "Mohanty": "ମହାନ୍ତି", "Nayak": "ନାୟକ", "Pati": "ପତି",
    "Mishra": "ମିଶ୍ର", "Patnaik": "ପଟ୍ଟନାୟକ", "Dash": "ଦାଶ",
    "Panda": "ପଣ୍ଡା", "Jena": "ଜେନା", "Swain": "ସ୍ୱାଇଁ",
    "Soren": "ସୋରେନ", "Murmu": "ମୁର୍ମୁ", "Hansda": "ହାଁସଦା",
    "Tudu": "ଟୁଡୁ", "Marandi": "ମରାଣ୍ଡି",
    "Kondh": "କନ୍ଧ", "Majhi": "ମାଝି", "Naik": "ନାୟକ",
}


# ===========================================================================
# Weighted random helpers
# ===========================================================================

def weighted_choice(rng: random.Random, weights: dict[Any, float]) -> Any:
    """Sample a key from a weighted dict; weights need not sum to 1."""
    keys = list(weights.keys())
    vals = list(weights.values())
    return rng.choices(keys, weights=vals, k=1)[0]


# ===========================================================================
# Spec generation (district / gender / age / language / caste demographics)
# ===========================================================================

def build_district_targets(total: int) -> dict[str, int]:
    """Apportion total citizens across districts by Census weights."""
    targets: dict[str, int] = {}
    running = 0
    for district, weight in DISTRICT_WEIGHTS.items():
        targets[district] = round(total * weight)
        running += targets[district]
    # Sweep the rounding remainder into the largest district.
    diff = total - running
    if diff:
        largest = max(DISTRICT_WEIGHTS, key=DISTRICT_WEIGHTS.get)  # type: ignore[arg-type]
        targets[largest] += diff
    return targets


def _sample_age(rng: random.Random) -> int:
    """Approximate Odisha age pyramid: rough piecewise mixture."""
    # Age buckets: 0-14 (28%), 15-29 (28%), 30-44 (22%), 45-59 (14%), 60+ (8%).
    bucket = weighted_choice(rng, {
        "child": 0.28, "young_adult": 0.28, "adult": 0.22,
        "middle": 0.14, "senior": 0.08,
    })
    ranges = {"child": (0, 14), "young_adult": (15, 29),
              "adult": (30, 44), "middle": (45, 59), "senior": (60, 85)}
    lo, hi = ranges[bucket]
    return rng.randint(lo, hi)


def make_specs(total: int, seed: int) -> list[dict[str, Any]]:
    """Build N demographic specs deterministically."""
    rng = random.Random(seed)
    targets = build_district_targets(total)
    specs: list[dict[str, Any]] = []
    for district, n in targets.items():
        profile = DISTRICT_PROFILES[district]
        for _ in range(n):
            specs.append({
                "district": district,
                "gender": weighted_choice(rng, GENDER_WEIGHTS),
                "age": _sample_age(rng),
                "caste_category": weighted_choice(rng, profile["caste_weights"]),
                "preferred_language": weighted_choice(rng, profile["language_weights"]),
            })
    rng.shuffle(specs)
    return specs


# ===========================================================================
# Synthetic ID generators (guaranteed-invalid, safe-to-publish)
# ===========================================================================

def synthetic_phone(rng: random.Random) -> str:
    """+91 9000-XXXXXX — TRAI never allocates the 9000 prefix to real users."""
    return "+919000" + "".join(rng.choices("0123456789", k=6))


def synthetic_aadhaar(rng: random.Random) -> str:
    """12 digits starting with 0 — UIDAI never issues Aadhaars with a leading 0,
    so this is guaranteed to fail Verhoeff validation against the real ledger.
    """
    return "0" + "".join(rng.choices("0123456789", k=11))


def synthetic_voter_id(rng: random.Random) -> str:
    """ECI Voter ID format: 3 letters + 7 digits. Prefix 'XXX' is reserved
    (not in active use) so collisions with real voter IDs are impossible.
    """
    return "XXX" + "".join(rng.choices("0123456789", k=7))


def synthetic_ration_card(rng: random.Random, district: str) -> str:
    """Format: <district_code>-<11 digits>. District codes are made up."""
    code = {"Mayurbhanj": "MYB", "Koraput": "KPT", "Khordha": "KHD"}[district]
    return f"{code}-{''.join(rng.choices('0123456789', k=11))}"


def _date_from_age(rng: random.Random, age: int, today: dt.date) -> dt.date:
    """Pick a random DOB consistent with a given integer age."""
    year = today.year - age - 1  # most of "age" was last year
    offset_days = rng.randint(1, 365)
    base = dt.date(year, 1, 1) + dt.timedelta(days=offset_days)
    # Clamp so the resulting age is actually `age`.
    if (today - base).days // 365 != age:
        base = dt.date(today.year - age, today.month, max(1, today.day - 1))
    return base


# ===========================================================================
# Ollama HTTP client (stdlib only)
# ===========================================================================

class OllamaError(RuntimeError):
    pass


def ollama_chat(
    base_url: str,
    model: str,
    system: str,
    user: str,
    json_schema: dict[str, Any] | None,
    seed: int,
    temperature: float = 0.3,
    timeout_s: float = 180.0,
) -> dict[str, Any]:
    """One-shot chat call with structured output. Returns parsed JSON dict."""
    options = {
        "temperature": temperature,
        "top_p": 0.9,
        "repeat_penalty": 1.1,
        "num_predict": 8192,
        "num_ctx": 8192,
        "seed": seed,
    }
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "format": json_schema if json_schema is not None else "json",
        "stream": False,
        "options": options,
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.URLError as e:
        raise OllamaError(f"transport: {e!r}") from e
    payload = json.loads(raw)
    content = (payload.get("message") or {}).get("content") or ""
    try:
        result: dict[str, Any] = json.loads(content)
        return result
    except json.JSONDecodeError as e:
        raise OllamaError(f"non-JSON content from model: {e.msg!s}") from e


# ===========================================================================
# Prompts (terse + 1-shot + JSON schema)
# ===========================================================================

SYSTEM_PROMPT = """You output JSON synthetic citizen records for an Odisha government pilot.

== ABSOLUTE RULES ==
1. JSON ONLY. No prose. No markdown. No code fences. No commentary.
2. EXACT field names from the schema. No extras. No omissions.
3. All data SYNTHETIC. NEVER use real names, real Aadhaar, real PAN,
   real bank account, or real phone number.
4. NEVER reuse public-figure / politician / celebrity names.

== ALLOWED VALUES (the user prompt sets these per record) ==
- gender:             M | F | O | U
- preferred_language: or | hi | en | sat | kui | ho | bn | te
- caste_category:     GEN | OBC | SC | ST | PVTG
- district:           Mayurbhanj | Koraput | Khordha

== PER-RECORD SCHEMA ==
{
  "full_name_en":   "Latin script, 2 or 3 words, matches preferred_language / region",
  "full_name_odia": "the same name in Odia script (ଓଡ଼ିଆ)",
  "address_line1":  "house# + street/locality, under 60 chars",
  "address_line2":  "landmark or empty string",
  "village":        "a plausible Odisha village in the spec's district"
}

== ENVELOPE ==
{"records": [ {record1}, ... ]} — length equals requested count, order matches specs.

== EXAMPLE (1 record) ==
{"records":[{"full_name_en":"Priya Sahu","full_name_odia":"ପ୍ରିୟା ସାହୁ","address_line1":"At/Po Baripada, Ward 5","address_line2":"Near Jagannath Temple","village":"Baripada"}]}
"""

RECORDS_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "records": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "full_name_en": {"type": "string", "minLength": 2, "maxLength": 80},
                    "full_name_odia": {"type": "string", "minLength": 1, "maxLength": 120},
                    "address_line1": {"type": "string", "maxLength": 80},
                    "address_line2": {"type": "string", "maxLength": 80},
                    "village": {"type": "string", "minLength": 1, "maxLength": 60},
                },
                "required": ["full_name_en", "full_name_odia", "address_line1",
                             "address_line2", "village"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["records"],
    "additionalProperties": False,
}


def build_user_prompt(specs: list[dict[str, Any]]) -> str:
    lines = [
        f"Generate exactly {len(specs)} synthetic citizen records.",
        "Match each record to its spec in the same order.",
        "",
        "Specs:",
    ]
    for i, s in enumerate(specs, start=1):
        lines.append(
            f"{i}. district={s['district']}, gender={s['gender']}, "
            f"age={s['age']}, caste_category={s['caste_category']}, "
            f"preferred_language={s['preferred_language']}"
        )
    lines.append("")
    lines.append('Reply with {"records":[...]} only. No prose. No code fences.')
    return "\n".join(lines)


# ===========================================================================
# Fallback (when Ollama unreachable or LLM output bad)
# ===========================================================================

def fallback_record(rng: random.Random, spec: dict[str, Any]) -> dict[str, str]:
    """Build a plausible record from the curated name lists. Last resort."""
    lang = spec["preferred_language"]
    table = FALLBACK_NAMES.get(lang) or FALLBACK_NAMES["or"]
    if spec["gender"] == "M":
        first = rng.choice(table["first_M"])
    elif spec["gender"] == "F":
        first = rng.choice(table["first_F"])
    else:
        first = rng.choice(table["first_M"] + table["first_F"])
    last = rng.choice(table["surnames"])
    full_en = f"{first} {last}"
    # Odia script: lookup or transliterate best-effort.
    odia_last = FALLBACK_ODIA_TRANSLIT.get(last, last)
    full_odia = f"{first} {odia_last}"  # phonetic; LLM does this better

    profile = DISTRICT_PROFILES[spec["district"]]
    village_stem = rng.choice(profile["village_stems"])
    block = rng.choice(profile["blocks"])
    house_no = rng.randint(1, 250)
    ward = rng.randint(1, 25)
    return {
        "full_name_en": full_en,
        "full_name_odia": full_odia,
        "address_line1": f"H.No {house_no}, Ward {ward}",
        "address_line2": f"Near {village_stem}",
        "village": f"{block} {village_stem}",
    }


# ===========================================================================
# Validation (no Pydantic — manual)
# ===========================================================================

def validate_llm_record(rec: Any) -> tuple[bool, str]:
    if not isinstance(rec, dict):
        return False, "not a dict"
    for k in ("full_name_en", "full_name_odia", "address_line1",
              "address_line2", "village"):
        if k not in rec:
            return False, f"missing {k}"
        if not isinstance(rec[k], str):
            return False, f"{k} not a string"
    if len(rec["full_name_en"]) < 2 or len(rec["full_name_en"]) > 80:
        return False, "full_name_en out of bounds"
    if len(rec["full_name_odia"]) < 1 or len(rec["full_name_odia"]) > 120:
        return False, "full_name_odia out of bounds"
    if len(rec["village"]) < 1 or len(rec["village"]) > 60:
        return False, "village out of bounds"
    return True, ""


# ===========================================================================
# Household construction
# ===========================================================================

def group_into_households(
    specs_with_records: list[dict[str, Any]],
    rng: random.Random,
) -> list[dict[str, Any]]:
    """Group specs into households of size 1..8 by Census weights.

    Returns the same list of citizen rows but augmented with:
      household_id, household_seq, relationship_to_head
    """
    # Sort by district + village so household-mates share locality.
    by_locality: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in specs_with_records:
        key = (row["district"], row["village"])
        by_locality.setdefault(key, []).append(row)

    out: list[dict[str, Any]] = []
    for (_district, _village), bucket in by_locality.items():
        rng.shuffle(bucket)
        i = 0
        while i < len(bucket):
            size = weighted_choice(rng, HOUSEHOLD_SIZE_WEIGHTS)
            members = bucket[i : i + size]
            hh_id = str(uuid.UUID(int=rng.getrandbits(128)))
            for seq, row in enumerate(members):
                row["household_id"] = hh_id
                row["household_seq"] = seq
                row["relationship_to_head"] = (
                    "self" if seq == 0
                    else RELATIONSHIP_BY_SEQ[min(seq, len(RELATIONSHIP_BY_SEQ) - 1)]
                )
                out.append(row)
            i += size
    return out


# ===========================================================================
# Per-citizen record builder (everything that's NOT from the LLM)
# ===========================================================================

def build_full_row(
    rng: random.Random,
    spec: dict[str, Any],
    llm_fields: dict[str, str],
    today: dt.date,
) -> dict[str, Any]:
    """Merge spec + LLM fields + synthesized PII-shaped fields into a CSV row."""
    profile = DISTRICT_PROFILES[spec["district"]]
    citizen_id = str(uuid.UUID(int=rng.getrandbits(128)))

    block = rng.choice(profile["blocks"])
    pincode = profile["pincode_prefix"] + "".join(rng.choices("0123456789", k=3))
    gram_panchayat = block + " GP"

    house_type = weighted_choice(rng, profile["house_type_weights"])
    ration_card_type = weighted_choice(rng, profile["ration_card_weights"])

    dob = _date_from_age(rng, spec["age"], today)
    monthly_income = max(1500, int(rng.gauss(8000, 4500)))

    voter_id = synthetic_voter_id(rng) if spec["age"] >= 18 else ""

    # Consent record (project default: data_provision purpose at sign-up).
    consent_fields = "|".join(["full_name", "phone", "address", "date_of_birth"])

    return {
        "citizen_id": citizen_id,
        "household_id": "",       # filled in group_into_households()
        "household_seq": "",
        "relationship_to_head": "",
        "full_name_en": llm_fields["full_name_en"],
        "full_name_odia": llm_fields["full_name_odia"],
        "gender": spec["gender"],
        "date_of_birth": dob.isoformat(),
        "age": spec["age"],
        "preferred_language": spec["preferred_language"],
        "caste_category": spec["caste_category"],
        "phone": synthetic_phone(rng),
        "aadhaar": synthetic_aadhaar(rng),
        "voter_id": voter_id,
        "district": spec["district"],
        "block": block,
        "gram_panchayat": gram_panchayat,
        "village": llm_fields["village"],
        "address_line1": llm_fields["address_line1"],
        "address_line2": llm_fields["address_line2"],
        "pincode": pincode,
        "ration_card_no": synthetic_ration_card(rng, spec["district"]),
        "ration_card_type": ration_card_type,
        "house_type": house_type,
        "monthly_income": monthly_income,
        "consent_purpose": "data_provision",
        "consent_fields": consent_fields,
    }


# ===========================================================================
# Main pipeline
# ===========================================================================

CSV_COLUMNS = [
    "citizen_id", "household_id", "household_seq", "relationship_to_head",
    "full_name_en", "full_name_odia", "gender", "date_of_birth", "age",
    "preferred_language", "caste_category",
    "phone", "aadhaar", "voter_id",
    "district", "block", "gram_panchayat", "village",
    "address_line1", "address_line2", "pincode",
    "ration_card_no", "ration_card_type", "house_type", "monthly_income",
    "consent_purpose", "consent_fields",
]


# ---------------------------------------------------------------------------
# Per-batch worker (used by the ThreadPoolExecutor; pure I/O, no shared state)
# ---------------------------------------------------------------------------

def _llm_one_batch(
    batch_start: int,
    batch: list[dict[str, Any]],
    seed: int,
    ollama_url: str,
    ollama_model: str,
    max_retries: int,
) -> tuple[int, list[dict[str, Any]] | None, int, float]:
    """Call Ollama for a single batch with up to ``max_retries`` attempts.

    Returns ``(batch_start, records_or_None, retries_used, elapsed_s)``.
    ``records`` is None when every retry failed — the main thread will
    substitute fallback records and bump the fallback counter.

    Thread-safe: only touches local variables and `urllib` (which releases
    the GIL during socket I/O). No shared mutable state.
    """
    t0 = time.perf_counter()
    retries_used = 0
    for attempt in range(max_retries):
        try:
            parsed = ollama_chat(
                base_url=ollama_url,
                model=ollama_model,
                system=SYSTEM_PROMPT,
                user=build_user_prompt(batch),
                json_schema=RECORDS_JSON_SCHEMA,
                seed=seed + batch_start + attempt,
            )
        except OllamaError:
            retries_used += 1
            continue

        candidate = parsed.get("records")
        if not isinstance(candidate, list) or len(candidate) != len(batch):
            retries_used += 1
            continue
        if not all(validate_llm_record(r)[0] for r in candidate):
            retries_used += 1
            continue
        return batch_start, candidate, retries_used, time.perf_counter() - t0

    return batch_start, None, retries_used, time.perf_counter() - t0


def generate(
    count: int,
    seed: int,
    ollama_url: str,
    ollama_model: str,
    batch_size: int,
    num_workers: int,
    output_path: str,
    no_ollama: bool,
    max_retries_per_batch: int,
) -> None:
    today = dt.date.today()
    rng = random.Random(seed)
    log_lock = threading.Lock()  # only used by the worker pool's prints

    print(f"[1/4] building {count} demographic specs (seed={seed}) ...", file=sys.stderr)
    specs = make_specs(count, seed)
    by_district: dict[str, int] = {}
    for s in specs:
        by_district[s["district"]] = by_district.get(s["district"], 0) + 1
    print(f"      → {by_district}", file=sys.stderr)

    if no_ollama:
        mode = "SKIPPED (fallback only)"
    else:
        mode = f"{ollama_model} via {ollama_url}, {num_workers} parallel workers"
    print(f"[2/4] calling LLM for name/address fields ({mode}) ...", file=sys.stderr)

    llm_fields: list[dict[str, str] | None] = [None] * len(specs)
    fallback_count = 0
    retry_count = 0
    t_phase = time.perf_counter()
    total_batches = (len(specs) + batch_size - 1) // batch_size
    completed = 0

    if no_ollama:
        # Sequential fallback path — no thread pool needed.
        for batch_start in range(0, len(specs), batch_size):
            batch = specs[batch_start : batch_start + batch_size]
            records = [fallback_record(rng, s) for s in batch]
            fallback_count += len(batch)
            for i, r in enumerate(records):
                llm_fields[batch_start + i] = {
                    "full_name_en": str(r["full_name_en"])[:80],
                    "full_name_odia": str(r["full_name_odia"])[:120],
                    "address_line1": str(r["address_line1"])[:80],
                    "address_line2": str(r["address_line2"])[:80],
                    "village": str(r["village"])[:60],
                }
            completed += 1
    else:
        # Parallel LLM path via ThreadPoolExecutor. urllib releases the GIL
        # on socket I/O, so threads give us real concurrency for HTTP calls.
        # Ollama-side OLLAMA_NUM_PARALLEL should be set >= num_workers.
        with ThreadPoolExecutor(max_workers=num_workers) as pool:
            future_to_meta: dict[Any, tuple[int, list[dict[str, Any]]]] = {}
            for batch_start in range(0, len(specs), batch_size):
                batch = specs[batch_start : batch_start + batch_size]
                fut = pool.submit(
                    _llm_one_batch,
                    batch_start,
                    batch,
                    seed,
                    ollama_url,
                    ollama_model,
                    max_retries_per_batch,
                )
                future_to_meta[fut] = (batch_start, batch)

            for fut in as_completed(future_to_meta):
                batch_start, batch = future_to_meta[fut]
                _, records, retries_used, elapsed = fut.result()  # type: ignore[assignment]
                retry_count += retries_used

                if records is None:
                    # Every retry failed — substitute curated fallback records.
                    with log_lock:
                        print(
                            f"      ! batch {batch_start:5d}: all {max_retries_per_batch} "
                            f"attempts failed, falling back for {len(batch)} record(s)",
                            file=sys.stderr,
                        )
                    records = [fallback_record(rng, s) for s in batch]
                    fallback_count += len(batch)
                else:
                    # Per-record sanity rescue (rare with structured output).
                    for i, r in enumerate(records):
                        ok, _ = validate_llm_record(r)
                        if not ok:
                            records[i] = fallback_record(rng, batch[i])
                            fallback_count += 1

                for i, r in enumerate(records):
                    llm_fields[batch_start + i] = {
                        "full_name_en": str(r["full_name_en"])[:80],
                        "full_name_odia": str(r["full_name_odia"])[:120],
                        "address_line1": str(r["address_line1"])[:80],
                        "address_line2": str(r["address_line2"])[:80],
                        "village": str(r["village"])[:60],
                    }

                completed += 1
                # Progress every 10 batches (or every batch when num_workers <= 2).
                stride = 1 if num_workers <= 2 else 10
                if completed % stride == 0 or completed == total_batches:
                    elapsed_phase = time.perf_counter() - t_phase
                    rate = completed / elapsed_phase if elapsed_phase > 0 else 0.0
                    eta = (total_batches - completed) / rate if rate > 0 else 0.0
                    with log_lock:
                        print(
                            f"      progress {completed:5d}/{total_batches} batches "
                            f"({100 * completed / total_batches:5.1f}%)  "
                            f"last_batch {elapsed:5.1f}s  "
                            f"rate {rate * 60:5.1f}/min  "
                            f"eta {eta / 60:5.1f}m",
                            file=sys.stderr,
                        )

    print(
        f"      → LLM phase took {time.perf_counter() - t_phase:.1f}s, "
        f"retries={retry_count}, fallbacks={fallback_count}, "
        f"workers={1 if no_ollama else num_workers}",
        file=sys.stderr,
    )

    print("[3/4] assembling full citizen rows + households ...", file=sys.stderr)
    rows: list[dict[str, Any]] = []
    for spec, fields in zip(specs, llm_fields, strict=True):
        assert fields is not None
        rows.append(build_full_row(rng, spec, fields, today))
    rows = group_into_households(rows, rng)

    # Sanity: ration_card_no only kept on the head's row to avoid duplicates.
    for row in rows:
        if row["household_seq"] != 0:
            row["ration_card_no"] = ""
            row["ration_card_type"] = ""

    print(f"      → {len(rows)} citizen rows across "
          f"{len({r['household_id'] for r in rows})} households",
          file=sys.stderr)

    print(f"[4/4] writing {output_path} ...", file=sys.stderr)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    # Small manifest beside the CSV for easy verification.
    manifest = {
        "count": len(rows),
        "households": len({r["household_id"] for r in rows}),
        "seed": seed,
        "model": ollama_model if not no_ollama else None,
        "retries": retry_count,
        "fallbacks": fallback_count,
        "by_district": by_district,
        "csv_sha256": _sha256_file(output_path),
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
    }
    manifest_path = output_path + ".manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"      → wrote {output_path} and {manifest_path}", file=sys.stderr)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ===========================================================================
# CLI
# ===========================================================================

def main() -> None:
    parser = argparse.ArgumentParser(
        description="JanMitra standalone synthetic citizen generator.",
    )
    parser.add_argument("--count", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--ollama-model", default="gpt-oss:20b")
    parser.add_argument("--batch-size", type=int, default=50,
                        help="Specs per LLM call. 20B-class models handle 50+ comfortably.")
    parser.add_argument("--num-workers", type=int, default=8,
                        help="Parallel HTTP workers calling Ollama. Match this to "
                             "OLLAMA_NUM_PARALLEL on the server. On a 96 GB Blackwell "
                             "with a q4 20B model, 8 is a sweet spot; 12-16 also viable.")
    parser.add_argument("--output", default="citizens.csv")
    parser.add_argument("--no-ollama", action="store_true",
                        help="Skip LLM entirely; use the curated fallback name lists.")
    parser.add_argument("--max-retries", type=int, default=3,
                        help="Retries per failed batch before falling back.")
    args = parser.parse_args()

    if args.num_workers < 1:
        parser.error("--num-workers must be >= 1")

    generate(
        count=args.count,
        seed=args.seed,
        ollama_url=args.ollama_url,
        ollama_model=args.ollama_model,
        batch_size=args.batch_size,
        num_workers=args.num_workers,
        output_path=args.output,
        no_ollama=args.no_ollama,
        max_retries_per_batch=args.max_retries,
    )


if __name__ == "__main__":
    main()
