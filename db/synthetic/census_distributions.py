"""Census-2011-derived demographic weights for the JanMitra pilot districts.

These weights drive the synthetic citizen generator
(``db/synthetic/generate_citizens.py``). They are intentionally rough —
they shape the sample so it broadly resembles real Mayurbhanj / Koraput /
Khordha demographics without claiming statistical fidelity. All numbers
are sourced from public Census 2011 / SECC tables.

Conventions
-----------
* Caste-category weights for each district sum to 1.0 (within rounding).
* ``weight`` per district is the share of total synthetic population to
  assign there. With three districts these weights sum to 1.0.
* Block lists come from the Odisha District Statistical Handbooks. They
  are used as the canonical ``block`` strings written into
  ``social_registry.block`` and ``households.block``.
* ``languages`` lists the locally-spoken languages in priority order;
  the generator picks ``preferred_language`` from this list with the
  first language carrying the highest weight.

All keys here match the SQL CHECK enums exactly:
    caste_category ∈ {'GEN','OBC','SC','ST','PVTG'}
    house_type     ∈ {'kutcha','semi-pucca','pucca','homeless'}
    ration_card_type ∈ {'AAY','PHH','SFSS','NFSA','NONE'}
"""

from __future__ import annotations

from typing import Any, Final

DISTRICTS: Final[dict[str, Any]] = {
    "Mayurbhanj": {
        "weight": 0.41,
        "population": 2519738,
        "languages": ["sat", "or", "hi"],
        "caste": {
            "ST": 0.58,
            "SC": 0.07,
            "OBC": 0.20,
            "GEN": 0.15,
            "PVTG": 0.00,
        },
        "bpl_pct": 0.32,
        "blocks": [
            "Baripada",
            "Betnoti",
            "Karanjia",
            "Bisoi",
            "Bahalda",
            "Bangiriposi",
            "Jashipur",
            "Rairangpur",
            "Kaptipada",
            "Khunta",
            "Kuliana",
            "Kusumi",
            "Morada",
            "Saraskana",
            "Suliapada",
            "Sukruli",
            "Thakurmunda",
            "Tiring",
            "Udala",
            "Badasahi",
            "Gopabandhunagar",
            "Raruan",
            "Bijatala",
            "Khairipal",
            "Samakhunta",
            "Rasgovindpur",
        ],
    },
    "Koraput": {
        "weight": 0.23,
        "population": 1379647,
        "languages": ["kui", "or", "hi"],
        "caste": {
            "ST": 0.51,
            "SC": 0.14,
            "OBC": 0.20,
            "GEN": 0.13,
            "PVTG": 0.02,
        },
        "bpl_pct": 0.36,
        "blocks": [
            "Koraput",
            "Jeypore",
            "Kotpad",
            "Borigumma",
            "Boipariguda",
            "Bandhugaon",
            "Lamtaput",
            "Laxmipur",
            "Nandapur",
            "Narayanpatna",
            "Pottangi",
            "Semiliguda",
            "Dasamantapur",
            "Kundura",
        ],
    },
    "Khordha": {
        "weight": 0.36,
        "population": 2251673,
        "languages": ["or", "hi", "en"],
        "caste": {
            "ST": 0.05,
            "SC": 0.16,
            "OBC": 0.30,
            "GEN": 0.49,
            "PVTG": 0.00,
        },
        "bpl_pct": 0.18,
        "blocks": [
            "Bhubaneswar",
            "Jatni",
            "Khordha",
            "Banpur",
            "Begunia",
            "Bolagarh",
            "Chilika",
            "Tangi",
        ],
    },
}

# Odisha census ratio (~972 females per 1000 males rounded for simplicity).
GENDER_RATIO: Final[dict[str, float]] = {"M": 0.51, "F": 0.49}

# Order of HOUSE_TYPES matches HOUSE_TYPE_WEIGHTS for use with random.choices.
HOUSE_TYPES: Final[list[str]] = ["kutcha", "semi-pucca", "pucca"]
HOUSE_TYPE_WEIGHTS: Final[list[float]] = [0.35, 0.40, 0.25]

# Tribal districts skew kutcha — used by the generator when district has
# high ST share. Same keys as HOUSE_TYPES so caller can reuse the order.
HOUSE_TYPE_WEIGHTS_TRIBAL: Final[list[float]] = [0.55, 0.32, 0.13]

# Ration card mix — broadly matches Odisha NFSA + State Food Security
# Scheme coverage (~85% of households hold at least one card).
RATION_CARD_TYPES_WEIGHTS: Final[dict[str, float]] = {
    "AAY": 0.10,
    "PHH": 0.55,
    "NFSA": 0.15,
    "SFSS": 0.10,
    "NONE": 0.10,
}

# Preferred-language sampling weights by position in the district's
# ``languages`` list. First (local) language dominates, the rest fall off.
LANGUAGE_POSITIONAL_WEIGHTS: Final[list[float]] = [0.70, 0.22, 0.08]


__all__ = [
    "DISTRICTS",
    "GENDER_RATIO",
    "HOUSE_TYPES",
    "HOUSE_TYPE_WEIGHTS",
    "HOUSE_TYPE_WEIGHTS_TRIBAL",
    "LANGUAGE_POSITIONAL_WEIGHTS",
    "RATION_CARD_TYPES_WEIGHTS",
]
