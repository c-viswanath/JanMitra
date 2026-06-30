"""Identity & Social Registry models (schema GROUP 1).

Mirrors ``janmitra_schema.sql`` tables:
    * social_registry
    * households
    * household_members
    * id_mappings
    * consent_records

Conventions
-----------
* Read models expose the raw on-disk columns, including encrypted BYTEA
  payloads and SHA-256 hashes. They never carry decrypted plaintext.
* Create models take plaintext for sensitive fields (``full_name``,
  ``phone``, ``id_value``). The service layer is responsible for
  ``pgp_sym_encrypt(...)`` and SHA-256 hashing before INSERT. Hash
  columns therefore do not appear on Create models.
* Columns whose SQL default is ``now()`` are optional on Create models
  (DB fills them) and required on Read models.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

UUID = uuid.UUID

# ----------------------------------------------------------------------------
# Shared enum literal aliases (match CHECK constraints exactly)
# ----------------------------------------------------------------------------

Gender = Literal["M", "F", "O", "U"]
PreferredLanguage = Literal["or", "hi", "en", "sat", "kui", "ho", "bn", "te", "ur"]
CasteCategory = Literal["GEN", "OBC", "SC", "ST", "PVTG"]
RationCardType = Literal["AAY", "PHH", "SFSS", "NFSA", "NONE"]
HouseType = Literal["kutcha", "semi-pucca", "pucca", "homeless"]
RelationshipToHead = Literal[
    "self",
    "spouse",
    "son",
    "daughter",
    "father",
    "mother",
    "brother",
    "sister",
    "grandchild",
    "other",
]
IdType = Literal[
    "aadhaar",
    "voter",
    "ration",
    "msk",
    "pan",
    "driving_license",
    "mosip",
]


_MODEL_CONFIG = ConfigDict(
    from_attributes=True,
    populate_by_name=True,
    str_strip_whitespace=False,
)


# ============================================================================
# 1.1  social_registry
# ============================================================================


class SocialRegistry(BaseModel):
    """Read model for ``social_registry``. Encrypted columns stay as bytes."""

    model_config = _MODEL_CONFIG

    citizen_id: UUID
    full_name_enc: bytes
    full_name_odia: str | None = None
    date_of_birth: date
    gender: Gender | None = None
    phone_enc: bytes | None = None
    phone_hash: str | None = None
    preferred_language: PreferredLanguage = "or"
    state: str = "Odisha"
    district: str
    block: str | None = None
    gram_panchayat: str | None = None
    village: str | None = None
    pincode: str | None = None
    caste_category: CasteCategory | None = None
    disability_status: bool = False
    pwd_certificate_no: str | None = None
    bpl_status: bool = False
    household_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    source: str = "self-registration"


class SocialRegistryCreate(BaseModel):
    """Write input for ``social_registry``.

    Plaintext ``full_name`` / ``phone`` are accepted here; the service
    layer encrypts to ``full_name_enc`` / ``phone_enc`` and computes
    ``phone_hash`` (SHA-256 of the normalized 10-digit Indian mobile)
    before INSERT. ``phone_hash`` is therefore NOT exposed on this
    model.
    """

    model_config = _MODEL_CONFIG

    citizen_id: UUID | None = None  # DB default uuid_generate_v4()
    full_name: str  # plaintext, will be encrypted server-side
    full_name_odia: str | None = None
    date_of_birth: date
    gender: Gender | None = None
    phone: str | None = None  # plaintext, will be encrypted + hashed server-side
    preferred_language: PreferredLanguage = "or"
    state: str = "Odisha"
    district: str
    block: str | None = None
    gram_panchayat: str | None = None
    village: str | None = None
    pincode: str | None = None
    caste_category: CasteCategory | None = None
    disability_status: bool = False
    pwd_certificate_no: str | None = None
    bpl_status: bool = False
    household_id: UUID | None = None
    created_at: datetime | None = None  # DB default now()
    updated_at: datetime | None = None  # DB default now()
    source: str = "self-registration"


# ============================================================================
# 1.2  households
# ============================================================================


class Household(BaseModel):
    """Read model for ``households``."""

    model_config = _MODEL_CONFIG

    household_id: UUID
    head_citizen_id: UUID | None = None
    ration_card_no_enc: bytes | None = None
    ration_card_type: RationCardType | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    district: str
    block: str | None = None
    gram_panchayat: str | None = None
    pincode: str | None = None
    monthly_income: Decimal | None = Field(default=None, max_digits=10, decimal_places=2)
    house_type: HouseType | None = None
    created_at: datetime


class HouseholdCreate(BaseModel):
    """Write input for ``households``.

    ``ration_card_no`` is plaintext; service layer encrypts to
    ``ration_card_no_enc`` before INSERT.
    """

    model_config = _MODEL_CONFIG

    household_id: UUID | None = None  # DB default uuid_generate_v4()
    head_citizen_id: UUID | None = None
    ration_card_no: str | None = None  # plaintext, encrypted server-side
    ration_card_type: RationCardType | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    district: str
    block: str | None = None
    gram_panchayat: str | None = None
    pincode: str | None = None
    monthly_income: Decimal | None = Field(default=None, max_digits=10, decimal_places=2)
    house_type: HouseType | None = None
    created_at: datetime | None = None  # DB default now()


# ============================================================================
# 1.3  household_members
# ============================================================================


class HouseholdMember(BaseModel):
    """Read model for ``household_members`` (composite PK).

    The same shape is used for inserts — there are no server-computed
    columns on this link table. A separate ``HouseholdMemberCreate``
    alias is exported for symmetry with the rest of the module.
    """

    model_config = _MODEL_CONFIG

    household_id: UUID
    citizen_id: UUID
    relationship_to_head: RelationshipToHead | None = None


class HouseholdMemberCreate(BaseModel):
    """Write input for ``household_members``. Identical fields to the read model."""

    model_config = _MODEL_CONFIG

    household_id: UUID
    citizen_id: UUID
    relationship_to_head: RelationshipToHead | None = None


# ============================================================================
# 1.4  id_mappings
# ============================================================================


class IdMapping(BaseModel):
    """Read model for ``id_mappings``. Encrypted ID stays as bytes."""

    model_config = _MODEL_CONFIG

    mapping_id: UUID
    citizen_id: UUID
    id_type: IdType
    id_value_enc: bytes
    id_value_hash: str
    verified: bool = False
    verified_at: datetime | None = None
    verification_source: str | None = None
    created_at: datetime


class IdMappingCreate(BaseModel):
    """Write input for ``id_mappings``.

    ``id_value`` is plaintext; the service layer encrypts to
    ``id_value_enc`` and computes ``id_value_hash`` (SHA-256) before
    INSERT. ``id_value_hash`` is therefore NOT exposed here.
    """

    model_config = _MODEL_CONFIG

    mapping_id: UUID | None = None  # DB default uuid_generate_v4()
    citizen_id: UUID
    id_type: IdType
    id_value: str  # plaintext, encrypted + hashed server-side
    verified: bool = False
    verified_at: datetime | None = None
    verification_source: str | None = None
    created_at: datetime | None = None  # DB default now()


# ============================================================================
# 1.5  consent_records
# ============================================================================


class ConsentRecord(BaseModel):
    """Read model for ``consent_records`` (DEPA-style granular consent)."""

    model_config = _MODEL_CONFIG

    consent_id: UUID
    citizen_id: UUID
    purpose: str
    data_fields: list[str]
    requester: str
    granted: bool
    granted_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    consent_artifact: dict[str, Any] | None = None


class ConsentRecordCreate(BaseModel):
    """Write input for ``consent_records``."""

    model_config = _MODEL_CONFIG

    consent_id: UUID | None = None  # DB default uuid_generate_v4()
    citizen_id: UUID
    purpose: str
    data_fields: list[str]
    requester: str
    granted: bool
    granted_at: datetime | None = None  # DB default now()
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    consent_artifact: dict[str, Any] | None = None


__all__ = [  # noqa: RUF022 — grouped by table, not sorted
    # Enum aliases
    "Gender",
    "PreferredLanguage",
    "CasteCategory",
    "RationCardType",
    "HouseType",
    "RelationshipToHead",
    "IdType",
    # social_registry
    "SocialRegistry",
    "SocialRegistryCreate",
    # households
    "Household",
    "HouseholdCreate",
    # household_members
    "HouseholdMember",
    "HouseholdMemberCreate",
    # id_mappings
    "IdMapping",
    "IdMappingCreate",
    # consent_records
    "ConsentRecord",
    "ConsentRecordCreate",
]
