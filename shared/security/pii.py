"""
PII security boundary for JanMitra.

This module is the ONLY sanctioned entry point for reading encrypted PII columns.
Every decryption goes through `read_pii_with_consent`, which:
  1. Verifies a non-revoked, unexpired `consent_records` row covering the requested
     purpose and fields exists for the citizen.
  2. Decrypts the requested columns via `pgp_sym_decrypt` using JANMITRA_PII_KEY.
  3. Writes an `audit_log` row recording the access (actor, purpose, consent_id).
  4. Increments Prometheus metrics.

Direct decryption is forbidden. Plaintext PII must never appear in logs, traces,
exception messages, or metric labels. See CLAUDE.md §2 for the full rule set.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from prometheus_client import Counter
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ConsentRequiredError(Exception):
    """Raised when a PII read is attempted without a valid consent_records row."""


class PiiKeyMissingError(Exception):
    """Raised when the JANMITRA_PII_KEY env var is missing."""


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------


PII_KEY_ENV_VAR: Final[str] = "JANMITRA_PII_KEY"

# Map of (table -> {logical_field -> encrypted_column}). Only logical field
# names listed here may be requested through `read_pii_with_consent`.
_TABLE_FIELD_MAP: Final[dict[str, dict[str, str]]] = {
    "social_registry": {
        "full_name": "full_name_enc",
        "phone": "phone_enc",
    },
    "id_mappings": {
        "id_value": "id_value_enc",
    },
    "households": {
        "ration_card_no": "ration_card_no_enc",
    },
    "financial_addresses": {
        "account_no": "account_no_enc",
    },
}

# Primary-key column for each PII-bearing table.
_TABLE_PK_MAP: Final[dict[str, str]] = {
    "social_registry": "citizen_id",
    "id_mappings": "citizen_id",  # not the PK, but the lookup key in Phase 1
    "households": "household_id",
    "financial_addresses": "address_id",
}

_PHASE_1_TABLES: Final[frozenset[str]] = frozenset({"social_registry", "id_mappings"})


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


# Label values are restricted to NON-PII dimensions: purpose, table, status.
pii_decrypt_total: Final[Counter] = Counter(
    "pii_decrypt_total",
    "Number of PII decryption attempts through the security boundary.",
    labelnames=("purpose", "table", "status"),
)


# ---------------------------------------------------------------------------
# Request dataclass
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PiiReadRequest:
    """A request to read one or more encrypted PII fields for a single citizen.

    `fields` are LOGICAL names (without the ``_enc`` suffix) — e.g.
    ``("full_name", "phone")`` — not raw column names.
    """

    citizen_id: uuid.UUID
    table: Literal[
        "social_registry", "households", "id_mappings", "financial_addresses"
    ]
    fields: tuple[str, ...]
    purpose: str
    requester: str
    actor_type: Literal["citizen", "agent_ai", "officer", "system"]
    actor_id: str | None
    ip_address: str | None = None
    id_type: str | None = None  # required when table == "id_mappings"


# ---------------------------------------------------------------------------
# Hashing helpers
# ---------------------------------------------------------------------------


def normalize_phone(phone: str) -> str:
    """Return the 10-digit Indian mobile form of *phone*.

    Strips whitespace, a leading ``+`` and the country code ``91`` if present.
    The result must be exactly 10 digits and start with 6/7/8/9 — otherwise
    a :class:`ValueError` is raised.

    NOTE: The raw input is intentionally NOT included in the exception message
    because phone numbers are PII.
    """

    if not isinstance(phone, str):
        raise ValueError("phone must be a string")

    # Strip whitespace and a leading '+'.
    cleaned = phone.strip()
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]

    # Keep digits only (drops hyphens, spaces, parentheses).
    digits = "".join(ch for ch in cleaned if ch.isdigit())

    # Strip leading country code 91 if present and length is 12.
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        # Old-style trunk prefix '0' — drop it.
        digits = digits[1:]

    if len(digits) != 10:
        raise ValueError("phone must normalize to 10 digits")
    if digits[0] not in {"6", "7", "8", "9"}:
        raise ValueError("phone must start with 6, 7, 8 or 9")

    return digits


def hash_phone(phone: str) -> str:
    """SHA-256 hex of the phone normalized to a 10-digit Indian mobile number."""

    normalized = normalize_phone(phone)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def hash_id(id_value: str) -> str:
    """SHA-256 hex of an ID value (Aadhaar, voter, ration, etc.).

    Strips surrounding whitespace before hashing. The raw value is not logged.
    """

    if not isinstance(id_value, str):
        raise ValueError("id_value must be a string")
    stripped = id_value.strip()
    if not stripped:
        raise ValueError("id_value must be non-empty")
    return hashlib.sha256(stripped.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Encryption
# ---------------------------------------------------------------------------


def _require_key(key: str | None) -> str:
    if key is None or key == "":
        raise PiiKeyMissingError(
            f"{PII_KEY_ENV_VAR} is not set; cannot perform PII encryption/decryption"
        )
    return key


def _resolve_key(key: str | SecretStr | None) -> str:
    """Use the passed key if given; otherwise fall back to the env var.

    Accepts both plain str and pydantic SecretStr so callers using
    pydantic-settings don't need to unwrap the key before passing it.
    """
    if key:
        if isinstance(key, SecretStr):
            return key.get_secret_value()
        return key
    return _require_key(os.environ.get(PII_KEY_ENV_VAR))


async def encrypt_pii(session: AsyncSession, plaintext: str, key: str | SecretStr) -> bytes:
    """Encrypt *plaintext* using ``pgp_sym_encrypt`` with the JANMITRA PII key.

    Returns the raw encrypted bytes suitable for storage in a ``BYTEA`` column.
    """

    resolved_key = _resolve_key(key)
    stmt = text("SELECT pgp_sym_encrypt(:plaintext, :key) AS enc")
    result = await session.execute(
        stmt, {"plaintext": plaintext, "key": resolved_key}
    )
    row = result.first()
    if row is None or row.enc is None:
        # Defensive: pgp_sym_encrypt should always return a row.
        raise RuntimeError("pgp_sym_encrypt returned no row")
    enc: bytes = bytes(row.enc)
    return enc


# ---------------------------------------------------------------------------
# Consent check
# ---------------------------------------------------------------------------


async def check_consent(
    session: AsyncSession,
    citizen_id: uuid.UUID,
    purpose: str,
    fields: Sequence[str],
) -> uuid.UUID | None:
    """Return a matching ``consent_id`` if every requested field is covered.

    A row matches when:
      * ``citizen_id`` matches
      * ``purpose`` matches
      * ``granted`` is TRUE
      * ``revoked_at`` IS NULL
      * ``expires_at`` IS NULL OR ``expires_at`` > now()
      * ``data_fields`` is a superset of the requested fields

    Returns the most recently granted matching consent's ``consent_id``, or
    ``None`` if no row qualifies.
    """

    if not fields:
        # An empty field list cannot be authorized — fail closed.
        return None

    stmt = text(
        """
        SELECT consent_id
        FROM   consent_records
        WHERE  citizen_id = :citizen_id
          AND  purpose    = :purpose
          AND  granted    = TRUE
          AND  revoked_at IS NULL
          AND  (expires_at IS NULL OR expires_at > now())
          AND  data_fields @> CAST(:fields AS TEXT[])
        ORDER BY granted_at DESC
        LIMIT 1
        """
    )
    result = await session.execute(
        stmt,
        {
            "citizen_id": str(citizen_id),
            "purpose": purpose,
            "fields": list(fields),
        },
    )
    row = result.first()
    if row is None:
        return None
    consent_id: uuid.UUID = row.consent_id
    return consent_id


# ---------------------------------------------------------------------------
# The one and only PII read entry point
# ---------------------------------------------------------------------------


def _validate_request(request: PiiReadRequest) -> dict[str, str]:
    """Validate the request and return the {logical_field -> encrypted_column} map."""

    if request.table not in _TABLE_FIELD_MAP:
        raise ValueError(f"unsupported table: {request.table}")
    if request.table not in _PHASE_1_TABLES:
        # households / financial_addresses are intentionally out of scope in
        # Phase 1 because their primary key is NOT citizen_id and we don't
        # want to silently mis-route the lookup.
        raise NotImplementedError("Phase 2")

    if not request.fields:
        raise ValueError("fields must be non-empty")

    column_map = _TABLE_FIELD_MAP[request.table]
    unknown = [f for f in request.fields if f not in column_map]
    if unknown:
        # Field names are non-PII metadata; safe to include in the message.
        raise ValueError(
            f"unknown fields for table {request.table}: {sorted(unknown)}"
        )
    return column_map


async def _write_audit_row(
    session: AsyncSession,
    request: PiiReadRequest,
    consent_id: uuid.UUID,
) -> None:
    """Insert a single append-only ``audit_log`` row for a successful read.

    The ``payload`` JSONB contains ONLY field names — never plaintext values.
    """

    payload = {
        "fields": list(request.fields),
        "requester": request.requester,
    }
    stmt = text(
        """
        INSERT INTO audit_log (
            actor_type, actor_id, action, resource_type, resource_id,
            purpose, consent_id, ip_address, payload
        ) VALUES (
            :actor_type, :actor_id, 'read', :resource_type, :resource_id,
            :purpose, :consent_id,
            CAST(:ip_address AS INET),
            CAST(:payload AS JSONB)
        )
        """
    )
    await session.execute(
        stmt,
        {
            "actor_type": request.actor_type,
            "actor_id": request.actor_id,
            "resource_type": request.table,
            "resource_id": str(request.citizen_id),
            "purpose": request.purpose,
            "consent_id": str(consent_id),
            "ip_address": request.ip_address or None,
            "payload": json.dumps(payload),
        },
    )


async def read_pii_with_consent(
    session: AsyncSession,
    request: PiiReadRequest,
    key: str | SecretStr,
) -> dict[str, str]:
    """The ONLY supported way to decrypt PII.

    Workflow:
      1. Validate the request shape (table + field names).
      2. :func:`check_consent` — raise :class:`ConsentRequiredError` if no row.
      3. ``SELECT pgp_sym_decrypt(...)`` for each requested column.
      4. Insert an ``audit_log`` row (``action='read'``) referencing the
         consent that authorised the read.
      5. Increment ``pii_decrypt_total{status="success"}``.
      6. Return a ``{field: plaintext}`` mapping.

    On any failure after step 1, ``pii_decrypt_total{status="error"}`` is
    incremented and no audit row claiming success is written. Plaintext PII
    is never put into log records, exception messages, or metric labels.
    """

    # Step 1 — request validation. This is intentionally OUTSIDE the
    # try/except below: malformed requests are programmer errors, not
    # decrypt failures, and should not bump the "error" counter.
    column_map = _validate_request(request)
    resolved_key = _resolve_key(key)

    try:
        # Step 2 — consent gate.
        consent_id = await check_consent(
            session, request.citizen_id, request.purpose, request.fields
        )
        if consent_id is None:
            # The lack of consent IS a security event; record it as an error
            # metric and fail closed. The error message intentionally contains
            # no PII.
            pii_decrypt_total.labels(
                purpose=request.purpose, table=request.table, status="error"
            ).inc()
            raise ConsentRequiredError(
                f"no valid consent for purpose={request.purpose!r} "
                f"on table={request.table!r}"
            )

        # Step 3 — audit log row. Written BEFORE decryption so that if
        # the INSERT fails no plaintext is ever returned (the caller's
        # transaction rolls back and the decrypt never executes). An audit
        # row for a read that then fails decrypt is acceptable; a decrypt
        # with no audit trail is not.
        await _write_audit_row(session, request, consent_id)

        # Step 4 — decrypt the requested columns in a single SELECT.
        # We build the SELECT list dynamically from a hard-coded allow-list
        # (column_map), so there's no path for user input to reach the SQL.
        pk_col = _TABLE_PK_MAP[request.table]
        select_clauses = ", ".join(
            f"pgp_sym_decrypt({column_map[f]}, :key) AS {f}"
            for f in request.fields
        )
        if request.table == "id_mappings":
            # id_mappings has one row per (citizen_id, id_type); without the
            # id_type filter the SELECT is non-deterministic. Callers must
            # supply id_type when reading from this table.
            if not request.id_type:
                raise ValueError(
                    "id_type must be specified when reading from id_mappings"
                )
            stmt = text(
                f"SELECT {select_clauses} "
                f"FROM {request.table} "
                f"WHERE {pk_col} = CAST(:citizen_id AS UUID) "
                f"AND id_type = :id_type"
            )
            params: dict[str, object] = {
                "key": resolved_key,
                "citizen_id": str(request.citizen_id),
                "id_type": request.id_type,
            }
        else:
            stmt = text(
                f"SELECT {select_clauses} "
                f"FROM {request.table} "
                f"WHERE {pk_col} = CAST(:citizen_id AS UUID)"
            )
            params = {
                "key": resolved_key,
                "citizen_id": str(request.citizen_id),
            }
        result = await session.execute(stmt, params)
        row = result.first()
        if row is None:
            pii_decrypt_total.labels(
                purpose=request.purpose, table=request.table, status="error"
            ).inc()
            raise ConsentRequiredError(
                f"no row found in {request.table} for the requested citizen"
            )

        plaintext_map: dict[str, str] = {}
        for field in request.fields:
            value = getattr(row, field)
            if value is None:
                plaintext_map[field] = ""
            elif isinstance(value, (bytes, bytearray, memoryview)):
                plaintext_map[field] = bytes(value).decode("utf-8")
            else:
                plaintext_map[field] = str(value)

        # Step 5 — success metric. No PII in labels.
        pii_decrypt_total.labels(
            purpose=request.purpose, table=request.table, status="success"
        ).inc()

        # Step 6 — return decrypted values. We deliberately do NOT log
        # these. Callers that need them should propagate via return value
        # only.
        return plaintext_map

    except ConsentRequiredError:
        # Already counted above.
        raise
    except Exception:
        pii_decrypt_total.labels(
            purpose=request.purpose, table=request.table, status="error"
        ).inc()
        # Log without any PII — only structural context.
        logger.exception(
            "pii_decrypt_failed",
            extra={
                "table": request.table,
                "purpose": request.purpose,
                "requester": request.requester,
                "fields": list(request.fields),
            },
        )
        raise
