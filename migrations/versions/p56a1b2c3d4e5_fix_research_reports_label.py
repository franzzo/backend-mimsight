"""Fix RESEARCH_REPORTS data type label to match CSV master source.

CSV defines: "Research Reports"
DB had:      "Research & Reports"

Revision ID:  p56a1b2c3d4e5
Revises:      p55a1b2c3d4e5
Create Date:  2026-04-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p56a1b2c3d4e5"
down_revision: str | tuple | None = "p55a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        UPDATE taxonomy_data_types
        SET label = 'Research Reports', updated_at = now()
        WHERE code = 'RESEARCH_REPORTS'
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        UPDATE taxonomy_data_types
        SET label = 'Research & Reports', updated_at = now()
        WHERE code = 'RESEARCH_REPORTS'
    """))
