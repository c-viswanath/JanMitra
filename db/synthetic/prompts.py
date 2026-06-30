"""LLM prompts for synthetic citizen generation.

Tuned for **gemma3:4b** (a 4-billion-parameter model) — a small model that
needs tighter constraints than a 7B. The shape of these prompts is
deliberate:

* System prompt is short, banner-delimited, schema-first, and ends with a
  one-shot example. Small models latch onto the most recent example, so
  the example sits at the bottom and is verbatim valid output.
* User prompt restates the count, lists specs as a numbered ledger,
  and ENDS with a one-line directive ("Reply with {...} only.").
* All enums and constraints live in the system prompt. Per-record
  parameters live in the user prompt. That separation keeps each
  message short and on-topic.
* The Ollama client pairs these prompts with a JSON-Schema in the
  ``format`` field — the model is structurally forced to produce the
  right shape. The prompts are belt-and-suspenders.
"""

from __future__ import annotations

import json
from typing import Any

# ---------------------------------------------------------------------------
# One-shot example record. Used in the system prompt and (separately) the
# JSON schema below. Kept in code so we can mutate-test it.
# ---------------------------------------------------------------------------

_EXAMPLE_OUTPUT: dict[str, Any] = {
    "records": [
        {
            "full_name_en": "Priya Sahu",
            "full_name_odia": "ପ୍ରିୟା ସାହୁ",
            "address_line1": "At/Po Baripada, Ward 5",
            "address_line2": "Near Jagannath Temple",
            "village": "Baripada",
        }
    ]
}


SYSTEM_PROMPT = (
    """You output JSON synthetic citizen records for an Odisha government pilot.

== ABSOLUTE RULES ==
1. JSON ONLY. No prose. No markdown. No code fences. No commentary.
2. Use EXACT field names. No extras. No omissions. No renames.
3. All data is SYNTHETIC. NEVER reproduce a real person, real Aadhaar, real PAN,
   real bank account, or real phone number.
4. NEVER reuse names of public figures, politicians, celebrities.

== ALLOWED VALUES (the user prompt sets these per record) ==
- gender:             M | F | O | U
- preferred_language: or | hi | en | sat | kui | ho | bn | te
- caste_category:     GEN | OBC | SC | ST | PVTG
- district:           Mayurbhanj | Koraput | Khordha

== PER-RECORD SCHEMA ==
{
  "full_name_en":   "Latin script, 2 or 3 words",
  "full_name_odia": "the same name in Odia script (ଓଡ଼ିଆ)",
  "address_line1":  "house# + street/locality, under 60 chars",
  "address_line2":  "landmark, or empty string",
  "village":        "a plausible Odisha village in the spec's district"
}

== ENVELOPE ==
{"records": [ {record1}, {record2}, ... ]}
- Length of records MUST equal the requested count.
- Order of records MUST match the order of specs.

== EXAMPLE (1 record) ==
"""
    + json.dumps(_EXAMPLE_OUTPUT, ensure_ascii=False)
    + "\n"
)


def build_user_prompt(specs: list[dict[str, Any]]) -> str:
    """Render a numbered list of demographic specs for the LLM.

    Each spec dict carries: ``district``, ``gender``, ``age``,
    ``caste_category``, ``preferred_language``. Extra keys are ignored.
    The ordering of ``specs`` is preserved in the output.
    """
    lines: list[str] = [
        f"Generate exactly {len(specs)} synthetic citizen records.",
        "Match each record to its spec in the same order.",
        "",
        "Specs:",
    ]
    for i, spec in enumerate(specs, start=1):
        lines.append(
            f"{i}. district={spec['district']}, "
            f"gender={spec['gender']}, "
            f"age={spec['age']}, "
            f"caste_category={spec['caste_category']}, "
            f"preferred_language={spec['preferred_language']}"
        )
    lines.append("")
    lines.append('Reply with {"records":[...]} only. No prose. No code fences.')
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# JSON Schema — passed in Ollama's ``format`` field for structured output.
# Forces the model to emit exactly this shape (Ollama >= 0.5 enforces this
# server-side). This is the strict-mode complement to the SYSTEM_PROMPT.
# ---------------------------------------------------------------------------

RECORD_FIELDS: list[str] = [
    "full_name_en",
    "full_name_odia",
    "address_line1",
    "address_line2",
    "village",
]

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
                "required": RECORD_FIELDS,
                "additionalProperties": False,
            },
        }
    },
    "required": ["records"],
    "additionalProperties": False,
}


__all__ = [
    "RECORDS_JSON_SCHEMA",
    "RECORD_FIELDS",
    "SYSTEM_PROMPT",
    "build_user_prompt",
]
