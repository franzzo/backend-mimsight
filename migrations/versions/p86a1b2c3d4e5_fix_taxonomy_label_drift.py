"""Capture 8 taxonomy labels that were updated via the /taxonomy/ API
but never recorded in a migration, making the migration chain an incomplete
source of truth for the running DB state.

taxonomy_segments (5 labels):
  FUNDAMENTAL_ENERGY          "Fundamental Energy"       → "Fundamental Data"
  FLOWS_PHYSICAL_INTELLIGENCE "Flows Physical Intelligence" → "Physical Flows"
  ALTERNATIVE_SATELLITE       "Alternative Satellite"    → "Satellite Analytics"
  DERIVATIVES_RISK_ANALYTICS  "Derivatives Risk Analytics" → "Derivatives & Risk"
  NICHE_REGIONAL              "Niche Regional"           → "Specialised/Alternative"

taxonomy_categories (vendor types — renamed from taxonomy_vendor_types in p52):
  PURE_PLAY_COMMODITY         "Pure Play Commodity"      → "Pure Commodity Play"
  NICHE_SPECIALIST            "Niche Specialist"         → "Niche/Specialized"
  EXCHANGE                    "Exchange"                 → "Exchanges (Direct Data)"

All UPDATEs are WHERE-code targeted and idempotent (re-running produces the
same result). No schema change — pure DML. No RLS impact (taxonomy tables
are platform-scope, no tenant_id column).

Revision ID: p86a1b2c3d4e5
Revises:     p85a1b2c3d4e5
Create Date: 2026-05-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p86a1b2c3d4e5"
down_revision: str | tuple | None = "p85a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── taxonomy_segments — 5 label corrections ───────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Fundamental Data', updated_at = now()
        WHERE code = 'FUNDAMENTAL_ENERGY'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Physical Flows', updated_at = now()
        WHERE code = 'FLOWS_PHYSICAL_INTELLIGENCE'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Satellite Analytics', updated_at = now()
        WHERE code = 'ALTERNATIVE_SATELLITE'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Derivatives & Risk', updated_at = now()
        WHERE code = 'DERIVATIVES_RISK_ANALYTICS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Specialised/Alternative', updated_at = now()
        WHERE code = 'NICHE_REGIONAL'
    """))

    # ── taxonomy_categories — 3 label corrections ─────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_categories
        SET label = 'Pure Commodity Play', updated_at = now()
        WHERE code = 'PURE_PLAY_COMMODITY'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_categories
        SET label = 'Niche/Specialized', updated_at = now()
        WHERE code = 'NICHE_SPECIALIST'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_categories
        SET label = 'Exchanges (Direct Data)', updated_at = now()
        WHERE code = 'EXCHANGE'
    """))


def downgrade() -> None:
    # ── taxonomy_categories — restore seed labels ─────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_categories
        SET label = 'Exchange', updated_at = now()
        WHERE code = 'EXCHANGE'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_categories
        SET label = 'Niche Specialist', updated_at = now()
        WHERE code = 'NICHE_SPECIALIST'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_categories
        SET label = 'Pure Play Commodity', updated_at = now()
        WHERE code = 'PURE_PLAY_COMMODITY'
    """))

    # ── taxonomy_segments — restore seed labels ───────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Niche Regional', updated_at = now()
        WHERE code = 'NICHE_REGIONAL'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Derivatives Risk Analytics', updated_at = now()
        WHERE code = 'DERIVATIVES_RISK_ANALYTICS'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Alternative Satellite', updated_at = now()
        WHERE code = 'ALTERNATIVE_SATELLITE'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Flows Physical Intelligence', updated_at = now()
        WHERE code = 'FLOWS_PHYSICAL_INTELLIGENCE'
    """))
    op.execute(sa.text("""
        UPDATE taxonomy_segments
        SET label = 'Fundamental Energy', updated_at = now()
        WHERE code = 'FUNDAMENTAL_ENERGY'
    """))
