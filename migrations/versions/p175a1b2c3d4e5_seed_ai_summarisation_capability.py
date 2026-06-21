"""Seed AI_SUMMARISATION capability code for ICIS Ask ICIS feature.

STEP 5A taxonomy gap fix — ICIS vendor seeding.

Gap identified during ICIS product seeding: no capability code exists for
generative AI-powered summarisation. The Ask ICIS feature on the News and
Analysis product page explicitly describes this capability.

Verbatim web text (News and analysis product page,
https://www.icis.com/explore/services/news-and-analysis/):

  "Make sense of complex commodity markets in an instant with comprehensive
  insights just the way you need them. Harnessing the power of Gen AI, Ask
  ICIS distils the breadth and depth of ICIS news and analysis, backed by
  over 150 years of trusted expertise, to deliver short summaries or detailed
  reports in the language of your choice."

Problem: The closest existing codes (SCREENING, CHARTING) are not appropriate
for Gen AI summarisation. A new taxonomy code is required.

Follows the p51 ON CONFLICT (code) DO NOTHING pattern per taxonomy/CLAUDE.md.
display_order=15 (next after EXCEL_INTEGRATION at 14).

Revision ID: p175a1b2c3d4e5
Revises: p174a1b2c3d4e5
Create Date: 2026-06-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p175a1b2c3d4e5"
down_revision: str | tuple | None = "p174a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(
        sa.text("""
            INSERT INTO taxonomy_capabilities
                (id, code, label, description, display_order, is_active,
                 created_at, updated_at)
            VALUES
                (gen_random_uuid(), 'AI_SUMMARISATION', 'AI Summarisation',
                 'Generative AI-powered summarisation and report generation from underlying data and news',
                 15, true, NOW(), NOW())
            ON CONFLICT (code) DO NOTHING
        """)
    )


def downgrade() -> None:
    op.execute(
        sa.text("""
            UPDATE taxonomy_capabilities
               SET deleted_at = NOW(), is_active = false, updated_at = NOW()
             WHERE code = 'AI_SUMMARISATION'
               AND deleted_at IS NULL
        """)
    )
