"""Census-2011-derived demographic weights for the JanMitra Telangana pilot districts.

Pilot districts: Hyderabad, Warangal Urban, Nalgonda.
Sources: Census 2011 District Census Handbooks; Telangana SECC 2011;
         Telangana Budget Documents 2023-24.

Conventions mirror ``census_distributions.py`` for the Odisha pilot.
  * caste_category ∈ {'GEN','OBC','SC','ST','PVTG'}  (no PVTG in TS)
  * house_type     ∈ {'kutcha','semi-pucca','pucca','homeless'}
  * ration_card_type ∈ {'AAY','PHH','SFSS','NFSA','NONE'}
  * preferred_language first in each district's list carries highest weight

Note on caste mapping:
  Telangana uses OC (Open Category) for general, BC-A/B/C/D for backward
  classes. For JanMitra we map OC → GEN, BC-A/B/C/D → OBC to match the
  CHECK constraint.
"""

from __future__ import annotations

from typing import Any, Final

TS_DISTRICTS: Final[dict[str, Any]] = {
    "Hyderabad": {
        "weight": 0.40,
        "population": 3943323,
        "state": "Telangana",
        "languages": ["te", "ur", "hi"],  # ur = Urdu (significant Muslim population)
        "caste": {
            "GEN": 0.29,   # OC (Open Category)
            "OBC": 0.46,   # BC-A, BC-B, BC-C, BC-D combined
            "SC": 0.15,
            "ST": 0.04,
            "PVTG": 0.00,  # No significant PVTG in urban Hyderabad
        },
        "bpl_pct": 0.14,   # Urban BPL
        "muslim_pct": 0.30,  # Used to weight Urdu preference
        "blocks": [
            "Secunderabad",
            "Begumpet",
            "Himayatnagar",
            "Musheerabad",
            "Nampally",
            "Charminar",
            "Saidabad",
            "Asif Nagar",
            "Rajendranagar",
            "Kukatpally",
            "Uppal",
            "LB Nagar",
            "Malakpet",
            "Amberpet",
            "Ameerpet",
        ],
    },
    "Warangal Urban": {
        "weight": 0.30,
        "population": 795498,
        "state": "Telangana",
        "languages": ["te", "hi"],
        "caste": {
            "GEN": 0.22,
            "OBC": 0.48,
            "SC": 0.18,
            "ST": 0.10,
            "PVTG": 0.00,
        },
        "bpl_pct": 0.22,
        "muslim_pct": 0.08,
        "blocks": [
            "Warangal",
            "Hanamkonda",
            "Kazipet",
            "Elkathurthi",
            "Narsampet",
            "Parkal",
            "Dharmasagar",
            "Shayampet",
            "Atmakur",
            "Geesugonda",
        ],
    },
    "Nalgonda": {
        "weight": 0.30,
        "population": 1739671,
        "state": "Telangana",
        "languages": ["te", "hi"],
        "caste": {
            "GEN": 0.20,
            "OBC": 0.52,
            "SC": 0.19,
            "ST": 0.07,
            "PVTG": 0.00,
        },
        "bpl_pct": 0.28,
        "muslim_pct": 0.06,
        "blocks": [
            "Nalgonda",
            "Miryalaguda",
            "Bhongir",
            "Suryapet",
            "Huzurnagar",
            "Kodad",
            "Devarakonda",
            "Mothkur",
            "Nakrekal",
            "Chandur",
            "Thungathurthi",
            "Ramannapeta",
        ],
    },
}

# Telangana sex ratio: ~988 females per 1000 males (2011 Census)
TS_GENDER_RATIO: Final[dict[str, float]] = {"M": 0.50, "F": 0.50}

# Telangana urban has better housing than Odisha tribal districts
TS_HOUSE_TYPES: Final[list[str]] = ["kutcha", "semi-pucca", "pucca"]
TS_HOUSE_TYPE_WEIGHTS: Final[dict[str, list[float]]] = {
    "Hyderabad":     [0.08, 0.28, 0.64],
    "Warangal Urban":[0.18, 0.40, 0.42],
    "Nalgonda":      [0.30, 0.42, 0.28],
}

# Ration card mix — Telangana White Card = PHH, Pink Card = APL ~ NONE
TS_RATION_CARD_WEIGHTS: Final[dict[str, float]] = {
    "AAY":  0.08,
    "PHH":  0.48,   # White Card (BPL) in TS terminology
    "NFSA": 0.18,
    "SFSS": 0.06,
    "NONE": 0.20,
}

LANGUAGE_POSITIONAL_WEIGHTS: Final[list[float]] = [0.70, 0.22, 0.08]

__all__ = [
    "LANGUAGE_POSITIONAL_WEIGHTS",
    "TS_DISTRICTS",
    "TS_GENDER_RATIO",
    "TS_HOUSE_TYPES",
    "TS_HOUSE_TYPE_WEIGHTS",
    "TS_RATION_CARD_WEIGHTS",
]
