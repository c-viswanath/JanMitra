"""voice_turn_events + message_audio tables for step-by-step voice tracing

Revision ID: 0003_voice_tracing
Revises: 0002_officers
Create Date: 2026-06-15

Adds:
  * voice_turn_events  — one row per pipeline stage (gateway.received,
                         asr.sarvam.start/ok, orchestrator.start/ok, tts.openai.*,
                         gateway.respond). Indexed by (conversation_id, turn_no).
  * message_audio      — BYTEA storage for citizen+agent audio per turn.
                         Sized for pilot demos; production should move to GCS
                         and replace BYTEA with `audio_uri TEXT`.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "0003_voice_tracing"
down_revision: str | Sequence[str] | None = "0002_officers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_UPGRADE_SQL = """
CREATE TABLE voice_turn_events (
    event_id        UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    turn_no         INT  NOT NULL,
    stage           TEXT NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    duration_ms     INT,
    ok              BOOLEAN NOT NULL,
    error_type      TEXT,
    error_message   TEXT,
    metadata        JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_voice_turn_events_conv ON voice_turn_events (conversation_id, turn_no, started_at);
CREATE INDEX idx_voice_turn_events_stage ON voice_turn_events (stage);

CREATE TABLE message_audio (
    audio_id        UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    turn_no         INT  NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('citizen','agent')),
    mime_type       TEXT NOT NULL,
    audio_bytes     BYTEA NOT NULL,
    bytes_len       INT  NOT NULL,
    sample_rate_hz  INT,
    duration_ms     INT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_message_audio_conv ON message_audio (conversation_id, turn_no, role);
"""

_DOWNGRADE_SQL = """
DROP TABLE IF EXISTS message_audio;
DROP TABLE IF EXISTS voice_turn_events;
"""


def upgrade() -> None:
    for stmt in filter(None, (s.strip() for s in _UPGRADE_SQL.split(";"))):
        op.execute(text(stmt))


def downgrade() -> None:
    for stmt in filter(None, (s.strip() for s in _DOWNGRADE_SQL.split(";"))):
        op.execute(text(stmt))
