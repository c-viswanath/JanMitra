"""Add state column to departments, programs, social_registry; expand language CHECK.

Revision ID: 0004_multi_state
Revises: 0003_voice_tracing
Create Date: 2026-06-18

Adds:
  * departments.state    TEXT NOT NULL DEFAULT 'Odisha'
  * programs.state       TEXT NOT NULL DEFAULT 'Odisha'
  * social_registry.state TEXT NOT NULL DEFAULT 'Odisha'
  * Expands preferred_language CHECK to include 'ur' (Urdu, Hyderabad urban)
  * Indexes on (programs.state) and (social_registry.state)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_multi_state"
down_revision: str | Sequence[str] | None = "0003_voice_tracing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add state column to all three tables (existing rows get 'Odisha')
    op.add_column("departments",
        sa.Column("state", sa.Text(), nullable=False, server_default="Odisha"))
    op.add_column("programs",
        sa.Column("state", sa.Text(), nullable=False, server_default="Odisha"))
    op.add_column("social_registry",
        sa.Column("state", sa.Text(), nullable=False, server_default="Odisha"))

    op.create_index("idx_programs_state", "programs", ["state"])
    op.create_index("idx_sr_state", "social_registry", ["state"])

    # Expand preferred_language CHECK to add 'ur' (Urdu spoken in Hyderabad)
    # Postgres can't ALTER a CHECK in-place; drop and recreate.
    op.execute(
        "ALTER TABLE social_registry "
        "DROP CONSTRAINT IF EXISTS social_registry_preferred_language_check"
    )
    op.execute(
        "ALTER TABLE social_registry "
        "ADD CONSTRAINT social_registry_preferred_language_check "
        "CHECK (preferred_language IN "
        "('or','hi','en','sat','kui','ho','bn','te','ur'))"
    )


def downgrade() -> None:
    # Restore old CHECK
    op.execute(
        "ALTER TABLE social_registry "
        "DROP CONSTRAINT IF EXISTS social_registry_preferred_language_check"
    )
    op.execute(
        "ALTER TABLE social_registry "
        "ADD CONSTRAINT social_registry_preferred_language_check "
        "CHECK (preferred_language IN "
        "('or','hi','en','sat','kui','ho','bn','te'))"
    )

    op.drop_index("idx_sr_state", "social_registry")
    op.drop_index("idx_programs_state", "programs")
    op.drop_column("social_registry", "state")
    op.drop_column("programs", "state")
    op.drop_column("departments", "state")
