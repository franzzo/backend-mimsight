"""Seed taxonomy gaps identified during Argus Media vendor seeding.

Adds 4 subsegment codes that were absent from the taxonomy but required
to describe Argus's coal, fertilizer, battery-materials, and green-energy
products accurately. All INSERTs use ON CONFLICT (code) DO NOTHING for
idempotency.

Changes:
  Gap 1 — taxonomy_subsegments: Add 4 missing subsegments.
    1a. COAL_BENCHMARKS         → segment BENCHMARK_PRICE_REPORTING (display_order 110)
    1b. FERTILIZER_MARKETS      → segment CHEMICALS_DOWNSTREAM      (display_order 111)
    1c. BATTERY_MATERIALS       → segment METALS_MINING             (display_order 112)
    1d. GREEN_ENERGY_CERTIFICATES → segment FUNDAMENTAL_ENERGY      (display_order 113)

Pre-migration safety checks:
  - taxonomy_subsegments: no existing rows with any of the 4 new codes.
  - segment_code values (BENCHMARK_PRICE_REPORTING, CHEMICALS_DOWNSTREAM,
    METALS_MINING, FUNDAMENTAL_ENERGY) are all valid taxonomy_segments.code
    references that satisfy the FK fk_subsegments_segment_code constraint.
  - No vendor_products rows reference these codes (they are new).

Revision ID: p143a1b2c3d4e5
Revises:     p142a1b2c3d4e5
Create Date: 2026-06-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p143a1b2c3d4e5"
down_revision: str | tuple | None = "p142a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT 4 missing subsegments ──────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active, segment_code, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'COAL_BENCHMARKS',
                'Coal Benchmarks',
                'Price assessments, indexes, and benchmarks for thermal and metallurgical coal '
                'across global import and export markets (API 2, API 4, API 5, API 8, ICI, PRB).',
                110, true, 'BENCHMARK_PRICE_REPORTING', now(), now()
            ),
            (
                gen_random_uuid(),
                'FERTILIZER_MARKETS',
                'Fertilizer Markets',
                'Price assessments and market intelligence for the global fertilizer supply chain, '
                'covering nitrogen (urea, UAN, AN), phosphates (DAP, MAP, TSP), potash (MOP, SOP), '
                'ammonia, and sulphur.',
                111, true, 'CHEMICALS_DOWNSTREAM', now(), now()
            ),
            (
                gen_random_uuid(),
                'BATTERY_MATERIALS',
                'Battery Materials',
                'Pricing, supply-demand forecasts, and market intelligence for battery and EV raw '
                'material feedstocks including lithium, cobalt, nickel, graphite, and manganese.',
                112, true, 'METALS_MINING', now(), now()
            ),
            (
                gen_random_uuid(),
                'GREEN_ENERGY_CERTIFICATES',
                'Green Energy Certificates',
                'Price assessments and indexes for green energy premium instruments including '
                'renewable energy certificates (RECs), guarantees of origin (GOs), and '
                'sustainability certificates traded globally.',
                113, true, 'FUNDAMENTAL_ENERGY', now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    # ── Reverse Gap 1: Remove the 4 inserted subsegments ─────────────────────────
    # Safe only if no vendor_products rows reference these codes.
    op.execute(sa.text("""
        DELETE FROM taxonomy_subsegments
        WHERE code IN (
            'COAL_BENCHMARKS',
            'FERTILIZER_MARKETS',
            'BATTERY_MATERIALS',
            'GREEN_ENERGY_CERTIFICATES'
        )
    """))
