"""Public API for the JanMitra PII security boundary.

All decryption of PII MUST flow through :func:`read_pii_with_consent`. Direct
use of ``pgp_sym_decrypt`` outside this module is forbidden.
"""

from shared.security.pii import (
    ConsentRequiredError,
    PiiKeyMissingError,
    PiiReadRequest,
    check_consent,
    encrypt_pii,
    hash_id,
    hash_phone,
    normalize_phone,
    read_pii_with_consent,
)

__all__ = [
    "ConsentRequiredError",
    "PiiKeyMissingError",
    "PiiReadRequest",
    "check_consent",
    "encrypt_pii",
    "hash_id",
    "hash_phone",
    "normalize_phone",
    "read_pii_with_consent",
]
