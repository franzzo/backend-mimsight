"""Fix CSV taxonomy gaps (Gaps 1-4 only).

Pure data migration — no schema changes. Taxonomy reference data only.

  Gap 1 — taxonomy_segments:
      INSERT METALS_MINING (parent for METALS_COST_CURVES subsegment).

  Gap 2 — taxonomy_subsegments: fix orphaned segment_code values:
      METALS_COST_CURVES  → METALS_MINING
      CARBON_MARKETS      → CHEMICALS_DOWNSTREAM

  Gap 3 — taxonomy_product_categories: INSERT 5 missing Layer C data types:
      FORWARD_CURVES, SATELLITE_DERIVED_METRICS, COST_CURVES,
      TRANSACTION_DATA, AI_ANALYTICS

  Gap 4 — taxonomy_pricing_models:
      INSERT USAGE_BASED (CSV Layer E "Usage-Based").

Gaps 5-7 (vendor pricing columns, switching conditions, secondary segments)
were removed — per the Three-Tier Data Architecture, vendor catalogue data
belongs in Tier 2 (ingestion pipeline), not Tier 1 (Alembic).

Taxonomy inserts use ON CONFLICT (code) DO NOTHING — safe to re-run.
Not tenant-scoped — taxonomy_* tables have no RLS.

Merges two existing heads: p29a1b2c3d4e5 + p6b_vendor_catalog_pc.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p30a1b2c3d4e5"
down_revision: str | tuple | None = ("p29a1b2c3d4e5", "p6b_vendor_catalog_pc")
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT METALS_MINING segment ──────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_segments
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'METALS_MINING',
            'Metals & Mining',
            'Deep industry cost curves, supply/demand modeling, metals price intelligence, and mining market analytics.',
            100,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2: Fix orphaned subsegment segment_codes ──────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_subsegments
        SET segment_code = 'METALS_MINING', updated_at = now()
        WHERE code = 'METALS_COST_CURVES' AND deleted_at IS NULL
    """))

    op.execute(sa.text("""
        UPDATE taxonomy_subsegments
        SET segment_code = 'CHEMICALS_DOWNSTREAM', updated_at = now()
        WHERE code = 'CARBON_MARKETS' AND deleted_at IS NULL
    """))

    # ── Gap 3: INSERT 5 missing product categories (Layer C data types) ───────
    op.execute(sa.text("""
        INSERT INTO taxonomy_product_categories
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'FORWARD_CURVES',
                'Forward Curves',
                'Forward price curves and historical curve libraries for commodities analysis, structuring, and backtesting.',
                100, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'SATELLITE_DERIVED_METRICS',
                'Satellite-Derived Metrics',
                'Geospatial and satellite-derived measurements including storage levels, activity monitoring, and emissions detection.',
                110, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'COST_CURVES',
                'Cost Curves',
                'Industry-level production cost curves, marginal cost analysis, and mine or refinery economics.',
                120, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'TRANSACTION_DATA',
                'Transaction Data',
                'Cleared and reported transaction data including trade flows, deal volumes, and settlement records.',
                130, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'AI_ANALYTICS',
                'AI Analytics',
                'Machine learning and AI-driven analytics including pattern recognition, predictive signals, and automated intelligence.',
                140, true, now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 4: INSERT USAGE_BASED pricing model ───────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_models
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'USAGE_BASED',
            'Usage Based',
            'Pricing determined by volume of usage such as API calls, data queries, or consumption metrics.',
            100,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # Gaps 5-7 (vendor pricing columns, switching conditions, secondary segments)
    # removed — vendor catalogue data belongs in Tier 2 (ingestion pipeline).


def downgrade() -> None:
    # ── Reverse Gap 4 ─────────────────────────────────────────────────────────
    op.execute(sa.text(
        "DELETE FROM taxonomy_pricing_models WHERE code = 'USAGE_BASED'"
    ))

    # ── Reverse Gap 3 ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        DELETE FROM taxonomy_product_categories
        WHERE code IN (
            'FORWARD_CURVES',
            'SATELLITE_DERIVED_METRICS',
            'COST_CURVES',
            'TRANSACTION_DATA',
            'AI_ANALYTICS'
        )
    """))

    # ── Reverse Gap 2 ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_subsegments
        SET segment_code = NULL, updated_at = now()
        WHERE code IN ('METALS_COST_CURVES', 'CARBON_MARKETS')
          AND deleted_at IS NULL
    """))

    # ── Reverse Gap 1 ─────────────────────────────────────────────────────────
    op.execute(sa.text(
        "DELETE FROM taxonomy_segments WHERE code = 'METALS_MINING'"
    ))
