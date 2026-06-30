"""PII-redaction structlog processor for JanMitra.

Scrubs Aadhaar, phone numbers (Indian), email, PAN, voter ID, and ration-card
patterns from all string values before they reach any log sink.  Disabled at
runtime by setting ``JANMITRA_REDACT_LOGS=0`` in the environment (useful for
local debugging; NEVER disable in production).

Drop the :func:`redact_processor` into structlog's processor chain **just
before** the final renderer so that every enrichment step (timestamps, context
vars, exc_info formatting) has already run and the renderer only sees scrubbed
text.
"""

from __future__ import annotations

import os
import re
from collections.abc import MutableMapping
from typing import Any

# ---------------------------------------------------------------------------
# Compiled patterns — ordered from most-specific to least-specific so that a
# hyphenated Aadhaar is caught before the plain-digit phone pattern can grab
# the first 10 digits.
# ---------------------------------------------------------------------------

AADHAAR_PATTERN: re.Pattern[str] = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
# Tolerant Indian-mobile pattern. Matches every variant the redaction review
# flagged as leaking through the old narrow pattern:
#   9000123456                             (bare 10 digits, starts 6-9)
#   +919000123456                          (no separator)
#   +91 9000 123456 / +91-9000-123456
#   (+91) 9000123456 / (+91)-9000-123456
#   091-9000123456 / 09000123456
# Anchored by digit boundaries (\b at end) so it can't latch onto a longer run.
PHONE_PATTERN_INTL: re.Pattern[str] = re.compile(
    r"(?:\(?\+?91\)?|\(?0?91\)?)[\s\-]*[6-9](?:[\s\-]*\d){9}\b"
)
PHONE_PATTERN_PLAIN: re.Pattern[str] = re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)")
EMAIL_PATTERN: re.Pattern[str] = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)
PAN_PATTERN: re.Pattern[str] = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
VOTER_PATTERN: re.Pattern[str] = re.compile(r"\b[A-Z]{3}\d{7}\b")
RATION_PATTERN: re.Pattern[str] = re.compile(r"\b[A-Z]{3}-\d{11}\b")

# Substitution strings — PHONE_INTL must precede AADHAAR because a +91
# prefixed number contains 12 digits that the Aadhaar pattern would otherwise
# match first.  Within each group, more-specific patterns come first.
REPLACEMENTS: dict[re.Pattern[str], str] = {
    PHONE_PATTERN_INTL: "+91-XXX-XXX-XXXX",
    AADHAAR_PATTERN: "XXXX-XXXX-XXXX",
    PHONE_PATTERN_PLAIN: "XXXXXXXXXX",
    EMAIL_PATTERN: "XXXXX@XXXXX.XXX",
    PAN_PATTERN: "XXXXX9999X",
    VOTER_PATTERN: "XXXNNNNNNN",
    RATION_PATTERN: "XXX-XXXXXXXXXXX",
}

# ---------------------------------------------------------------------------
# Feature flag — checked once at import time, but also re-evaluated inside
# the processor so that monkeypatching ``os.environ`` in tests takes effect.
# ---------------------------------------------------------------------------

REDACTION_ENABLED: bool = os.getenv("JANMITRA_REDACT_LOGS", "1") == "1"


# ---------------------------------------------------------------------------
# Core helpers
# ---------------------------------------------------------------------------


def redact_text(s: str) -> str:
    """Return *s* with all recognised PII patterns replaced.

    Patterns are applied in definition order; no pattern sees the
    substitution strings written by an earlier pass.
    """
    for pattern, replacement in REPLACEMENTS.items():
        s = pattern.sub(replacement, s)
    return s


def redact_value(v: Any) -> Any:
    """Recursively scrub *v*.

    * ``str`` → apply :func:`redact_text`
    * ``dict`` → scrub every value (keys are kept as-is; they are never PII
      in our log schema)
    * ``list`` / ``tuple`` → scrub every element; tuples become lists (fine
      for log dicts)
    * Anything else (``int``, ``float``, ``datetime``, ``None``, …) →
      returned unchanged.
    """
    if isinstance(v, str):
        return redact_text(v)
    if isinstance(v, dict):
        return {k: redact_value(val) for k, val in v.items()}
    if isinstance(v, (list, tuple)):
        return [redact_value(item) for item in v]
    return v


# ---------------------------------------------------------------------------
# structlog processor
# ---------------------------------------------------------------------------


def redact_processor(
    logger: Any,  # structlog passes the bound logger instance
    name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """structlog processor that scrubs PII from every field in *event_dict*.

    Install this as the last processor before the renderer::

        structlog.configure(
            processors=[
                ...,
                redact_processor,
                structlog.processors.JSONRenderer(),
            ]
        )

    When ``JANMITRA_REDACT_LOGS=0`` the processor is a transparent no-op so
    that local debugging sessions can see raw values without changing
    configuration code.
    """
    if os.getenv("JANMITRA_REDACT_LOGS", "1") != "1":
        return event_dict

    return {k: redact_value(v) for k, v in event_dict.items()}
