"""Tests for the PII-redaction structlog processor.

Covers redact_text (unit), redact_value (recursive), the structlog
integration, the REDACTION_ENABLED kill-switch, and preservation of
non-string values.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from typing import Any

import pytest
import structlog

from shared.observability.redaction import (
    redact_processor,
    redact_text,
    redact_value,
)

# ---------------------------------------------------------------------------
# Fixture: restore structlog configuration after each test that mutates it.
# structlog.configure() is a global mutation; tests that call it must restore
# the previous config to avoid breaking subsequent tests (PrintLoggerFactory
# holds a reference to the capsys-captured stdout which is closed after the
# test, causing "ValueError: I/O operation on closed file" in later tests).
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _restore_structlog_config() -> Any:
    """Restore structlog global config after each test.

    structlog.configure() is a global mutation; tests that call it must
    restore the previous config to avoid breaking subsequent tests.
    PrintLoggerFactory holds a reference to the capsys-captured stdout
    which is closed after the test, causing "ValueError: I/O operation
    on closed file" in later tests.
    """
    yield
    # Restore by reconfiguring with the canonical service logging setup.
    # This resets structlog to the default (PrintLoggerFactory bound to
    # real sys.stdout, not any capsys buffer).
    from shared.observability.logging import configure_logging
    configure_logging()

# ---------------------------------------------------------------------------
# redact_text — unit tests
# ---------------------------------------------------------------------------


def test_redact_aadhaar_plain() -> None:
    """12-digit Aadhaar (no separators) is masked."""
    result = redact_text("citizen aadhaar: 123456789012 on file")
    assert "123456789012" not in result
    assert "XXXX-XXXX-XXXX" in result


def test_redact_aadhaar_with_hyphens() -> None:
    """Hyphenated Aadhaar '1234-5678-9012' is masked."""
    result = redact_text("ref: 1234-5678-9012")
    assert "1234-5678-9012" not in result
    assert "XXXX-XXXX-XXXX" in result


def test_redact_phone_intl() -> None:
    """+91 prefixed phone number is masked."""
    result = redact_text("call +919000123456 back")
    assert "+919000123456" not in result
    assert "+91-XXX-XXX-XXXX" in result


def test_redact_phone_plain_indian_mobile() -> None:
    """Plain Indian mobile number starting with 9 is masked."""
    result = redact_text("mobile 9000123456 registered")
    assert "9000123456" not in result
    assert "XXXXXXXXXX" in result


def test_redact_email() -> None:
    """Email address is masked."""
    result = redact_text("email: user@example.com for contact")
    assert "user@example.com" not in result
    assert "XXXXX@XXXXX.XXX" in result


def test_redact_pan() -> None:
    """PAN card number 'ABCDE1234F' is masked."""
    result = redact_text("PAN ABCDE1234F submitted")
    assert "ABCDE1234F" not in result
    assert "XXXXX9999X" in result


def test_redact_clean_text_unchanged() -> None:
    """Clean text without any PII patterns passes through unmodified."""
    clean = "Grievance filed for road repair in Mayurbhanj district."
    assert redact_text(clean) == clean


# ---------------------------------------------------------------------------
# redact_value — recursive tests
# ---------------------------------------------------------------------------


def test_redact_value_nested_dict() -> None:
    """PII inside a nested dict is scrubbed at any depth."""
    data: dict[str, Any] = {"user": {"phone": "+919000123456", "name": "Ramesh"}}
    scrubbed = redact_value(data)
    assert isinstance(scrubbed, dict)
    assert "+919000123456" not in str(scrubbed)
    assert scrubbed["user"]["name"] == "Ramesh"  # non-PII preserved


def test_redact_value_list_of_dicts() -> None:
    """PII inside a list of dicts is scrubbed."""
    data: list[Any] = [{"aadhaar": "123456789012"}, {"safe": "ok"}]
    scrubbed = redact_value(data)
    assert isinstance(scrubbed, list)
    assert "123456789012" not in str(scrubbed)
    assert scrubbed[1]["safe"] == "ok"


def test_redact_value_preserves_non_string_types() -> None:
    """ints, floats, datetimes, and None are returned unchanged."""
    now = datetime.now(tz=UTC)
    data: dict[str, Any] = {
        "count": 42,
        "score": 3.14,
        "ts": now,
        "nothing": None,
    }
    scrubbed = redact_value(data)
    assert scrubbed["count"] == 42
    assert scrubbed["score"] == 3.14
    assert scrubbed["ts"] is now
    assert scrubbed["nothing"] is None


# ---------------------------------------------------------------------------
# structlog integration
# ---------------------------------------------------------------------------


def test_structlog_integration_aadhaar_absent(capsys: pytest.CaptureFixture[str]) -> None:
    """After configure_logging, a log line containing Aadhaar must not expose it."""
    # Re-configure structlog to write to captured stdout.
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            redact_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(0),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )
    log = structlog.get_logger("test")
    log.info("citizen info", aadhaar="123456789012", note="application received")

    captured = capsys.readouterr().out
    assert "123456789012" not in captured, "Aadhaar must not appear in log output"
    # The redacted placeholder should be present.
    assert "XXXX-XXXX-XXXX" in captured


# ---------------------------------------------------------------------------
# Kill-switch: REDACTION_ENABLED=0
# ---------------------------------------------------------------------------


def test_redaction_disabled_no_scrubbing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """When JANMITRA_REDACT_LOGS=0, PII passes through unmodified."""
    monkeypatch.setenv("JANMITRA_REDACT_LOGS", "0")

    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            redact_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(0),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )
    log = structlog.get_logger("test_disabled")
    log.info("raw log", phone="9876543210")

    captured = capsys.readouterr().out
    assert "9876543210" in captured, "PII should be unredacted when kill-switch is off"
