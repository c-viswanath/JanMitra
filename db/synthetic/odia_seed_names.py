"""Fallback name and address fragments for synthetic citizen generation.

These lists are used when:
    * the operator passes ``--no-ollama`` (CI / offline runs), OR
    * the Ollama LLM returns an invalid record after the retry budget is
      exhausted in ``generate_citizens.py``.

CRITICAL: every entry below is a generic, common Indian/Odia name part.
NONE of these are real people. We deliberately avoid any name that
matches a known public figure, politician, celebrity, or historical
person. Surnames are common community surnames (e.g., Sahu, Soren,
Majhi) which are statistically widespread and not identifying.

The Odia-script transliteration is intentionally not maintained here.
Fallback records use the English-Latin name in ``full_name_en`` and a
best-effort lightweight Devanagari-style transliteration is *skipped*:
``full_name_odia`` is set to ``None`` by the fallback path so the
schema's nullable ``full_name_odia TEXT`` column accepts the row. The
LLM path (when available) supplies the Odia script.
"""

from __future__ import annotations

import random
from typing import Final

# ----------------------------------------------------------------------------
# First names
# ----------------------------------------------------------------------------

ODIA_MALE_NAMES: Final[list[str]] = [
    "Ranjan", "Bijay", "Sushant", "Pradip", "Niranjan", "Sanjay", "Manoj",
    "Dilip", "Pratap", "Sushanta", "Bhabani", "Prafulla", "Subash",
    "Prasanta", "Tapan", "Hemanta", "Sushil", "Saroj", "Akhil", "Rabindra",
    "Susanta", "Susen", "Asit", "Khirod", "Pintu", "Bibhuti", "Trilochan",
    "Tilak", "Brundaban", "Lalit", "Manmath", "Debasis", "Kailash", "Gokul",
    "Madhab", "Naresh",
]

ODIA_FEMALE_NAMES: Final[list[str]] = [
    "Sasmita", "Ranjita", "Asha", "Sushila", "Sumitra", "Pranati", "Sunita",
    "Tapaswini", "Mamita", "Rekha", "Sabita", "Sandhya", "Kabita",
    "Bishnupriya", "Premaleena", "Aparajita", "Subhalaxmi", "Annapurna",
    "Manorama", "Saraswati", "Jharana", "Sushree", "Gita", "Nirupama",
    "Mamata", "Pravati", "Champa", "Bidyut", "Sunanda", "Madhusmita",
    "Rojalin",
]

# ----------------------------------------------------------------------------
# Surnames
# ----------------------------------------------------------------------------

ODIA_SURNAMES: Final[list[str]] = [
    "Sahu", "Patra", "Behera", "Mohanty", "Pradhan", "Das", "Mishra", "Pati",
    "Nayak", "Dash", "Rout", "Swain", "Sethi", "Panda", "Sahoo", "Parida",
    "Mahapatra", "Jena", "Tripathy", "Senapati", "Acharya", "Kar", "Khatua",
    "Bhoi", "Padhi",
]

# Santali surnames common in Mayurbhanj.
SANTALI_NAMES: Final[list[str]] = [
    "Murmu", "Hembram", "Soren", "Marandi", "Tudu", "Hansda", "Kisku",
    "Baskey", "Besra", "Mardi",
]

# Kui / Kondh surnames common in Koraput.
KUI_NAMES: Final[list[str]] = [
    "Majhi", "Pradhan", "Saunta", "Pidika", "Kirsani", "Khilo", "Mandinga",
    "Khora",
]

# ----------------------------------------------------------------------------
# Village name stems (per pilot district)
# ----------------------------------------------------------------------------

VILLAGE_STEMS: Final[dict[str, list[str]]] = {
    "Mayurbhanj": [
        "Bada", "Sana", "Jharan", "Kanaka", "Sundar", "Mahara", "Khaira",
        "Sapua", "Jhar", "Tala",
    ],
    "Koraput": [
        "Konda", "Pottu", "Bori", "Onkar", "Padar", "Kanta", "Damana",
        "Kura",
    ],
    "Khordha": [
        "Patia", "Naranpur", "Bada", "Sana", "Begunia", "Jagar", "Pipili",
        "Phulnakhara", "Argul",
    ],
}

# Suffix attached to a stem to form a plausible village name.
_VILLAGE_SUFFIXES: Final[list[str]] = [
    "pur", "gaon", "sahi", "pada", "patna", "nagar", "palli", "guda",
]

# ----------------------------------------------------------------------------
# Phone / pincode
# ----------------------------------------------------------------------------

# Synthetic phone prefix block. All generated numbers follow the pattern
# 9000-XXXXXX (i.e. 9000 + 6 random digits = 10 digits total). This prefix
# block is used exclusively for synthetic/test data in this codebase; no
# real subscriber numbers are generated. The 9000-XXXXXX range is unlikely
# to match live TRAI-allocated numbers but is structurally valid (starts with
# 9) so it passes format checks. Never use real operator 2-digit prefixes
# (63/70/73/81-99) for synthetic data to avoid matching real subscribers.
PHONE_PREFIXES: Final[list[str]] = ["9000"]

# Three-digit Odisha PIN code prefixes per pilot district. The remaining
# three digits are generated randomly.
PINCODE_PREFIXES: Final[dict[str, list[str]]] = {
    "Mayurbhanj": ["757", "758"],
    "Koraput": ["764", "765"],
    "Khordha": ["751", "752"],
}


# ----------------------------------------------------------------------------
# Generators
# ----------------------------------------------------------------------------


def make_phone(rng: random.Random) -> str:
    """Return a 10-digit synthetic mobile number in the 9000-XXXXXX block.

    See ``PHONE_PREFIXES`` for why this range is chosen for synthetic data.
    """
    prefix = rng.choice(PHONE_PREFIXES)
    rest = "".join(rng.choices("0123456789", k=10 - len(prefix)))
    return prefix + rest


def make_pincode(district: str, rng: random.Random) -> str:
    """Return a 6-digit PIN code with the correct district prefix."""
    if district not in PINCODE_PREFIXES:
        # Generic fallback so the function never crashes on a new district;
        # the generator should always pass a known pilot district.
        return "751" + "".join(rng.choices("0123456789", k=3))
    prefix = rng.choice(PINCODE_PREFIXES[district])
    return prefix + "".join(rng.choices("0123456789", k=3))


def make_village(district: str, rng: random.Random) -> str:
    """Return a plausible village name for the given district."""
    stems = VILLAGE_STEMS.get(district) or VILLAGE_STEMS["Khordha"]
    return rng.choice(stems) + rng.choice(_VILLAGE_SUFFIXES)


def make_fallback_name(
    district: str,
    gender: str,
    rng: random.Random,
) -> tuple[str, str | None]:
    """Build a fallback English name and (optional) Odia-script name.

    Parameters
    ----------
    district:
        Pilot district. Drives the surname pool — Mayurbhanj biases to
        Santali surnames, Koraput biases to Kui surnames, Khordha uses
        general Odia surnames.
    gender:
        ``'M'`` / ``'F'`` / other. For non-binary / unknown we randomly
        pick from either name pool.
    rng:
        Deterministic ``random.Random`` instance.

    Returns
    -------
    (name_en, name_or)
        ``name_en`` is always populated. ``name_or`` is ``None`` here
        because the fallback path doesn't transliterate — the caller
        should treat ``None`` as "Odia script unknown" and let the SQL
        nullable column accept it.
    """
    if gender == "M":
        first = rng.choice(ODIA_MALE_NAMES)
    elif gender == "F":
        first = rng.choice(ODIA_FEMALE_NAMES)
    else:
        first = rng.choice(ODIA_MALE_NAMES + ODIA_FEMALE_NAMES)

    if district == "Mayurbhanj":
        # Bias to Santali surnames in tribal Mayurbhanj.
        surname_pool = SANTALI_NAMES * 2 + ODIA_SURNAMES
    elif district == "Koraput":
        # Bias to Kui surnames in tribal Koraput.
        surname_pool = KUI_NAMES * 2 + ODIA_SURNAMES
    else:
        surname_pool = ODIA_SURNAMES

    surname = rng.choice(surname_pool)
    return f"{first} {surname}", None


__all__ = [
    "KUI_NAMES",
    "ODIA_FEMALE_NAMES",
    "ODIA_MALE_NAMES",
    "ODIA_SURNAMES",
    "PHONE_PREFIXES",
    "PINCODE_PREFIXES",
    "SANTALI_NAMES",
    "VILLAGE_STEMS",
    "make_fallback_name",
    "make_phone",
    "make_pincode",
    "make_village",
]
