"""Structured JSON logging via structlog.

All JanMitra services emit JSON to stdout. The configuration here keeps a
single canonical processor chain so logs from any service round-trip
through the same shape (timestamp, level, contextvars, exception info,
``service`` binding) without per-service drift.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog

from shared.observability.redaction import redact_processor


def configure_logging(level: str = "INFO", service: str = "janmitra") -> None:
    """Configure structlog + stdlib logging for JSON output to stdout.

    Safe to call more than once; the structlog configuration is replaced
    on each call, which is convenient for tests and for entrypoints that
    re-bind the ``service`` tag.
    """

    numeric_level = getattr(logging, level.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=numeric_level,
        force=True,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.dict_tracebacks,
            redact_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )

    # Bind the service name as a default context value on every log line.
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(service=service)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structlog logger bound with ``logger=name``."""

    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger


@asynccontextmanager
async def request_context(
    request_id: str, route: str
) -> AsyncIterator[None]:
    """Bind ``request_id`` and ``route`` to all log lines inside the block."""

    with structlog.contextvars.bound_contextvars(
        request_id=request_id, route=route
    ):
        yield
