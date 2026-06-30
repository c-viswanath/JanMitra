"""officers + officer_otps tables (Phase 5 schema addition)

Revision ID: 0002_officers
Revises: 0001_initial
Create Date: 2026-06-13

Adds:
  * officers       — pilot officer roster with role / district / block scoping
  * officer_otps   — SHA-256-hashed 6-digit OTP records for email+OTP login
  * idx_officer_otps_officer — covering index for login-OTP lookup by officer
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

# revision identifiers used by Alembic
revision: str = "0002_officers"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_UPGRADE_SQL = """
CREATE TABLE officers (
    officer_id     UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email          TEXT UNIQUE NOT NULL,
    phone_e164     TEXT UNIQUE NOT NULL,
    name           TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('officer','admin','supervisor')),
    district       TEXT,
    block          TEXT,
    department_id  TEXT REFERENCES departments(department_id),
    active         BOOLEAN DEFAULT TRUE,
    created_at     TIMESTAMPTZ DEFAULT now(),
    last_login_at  TIMESTAMPTZ
);

CREATE TABLE officer_otps (
    otp_id         UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    officer_id     UUID NOT NULL REFERENCES officers(officer_id),
    code_hash      TEXT NOT NULL,
    expires_at     TIMESTAMPTZ NOT NULL,
    used_at        TIMESTAMPTZ,
    created_at     TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_officer_otps_officer ON officer_otps(officer_id, expires_at);
"""

_DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_officer_otps_officer;
DROP TABLE IF EXISTS officer_otps;
DROP TABLE IF EXISTS officers;
"""


def upgrade() -> None:
    conn = op.get_bind()
    for stmt in _UPGRADE_SQL.strip().split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(text(stmt))


def downgrade() -> None:
    conn = op.get_bind()
    for stmt in _DOWNGRADE_SQL.strip().split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(text(stmt))
