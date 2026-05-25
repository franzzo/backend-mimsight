"""Fix taxonomy contamination: soft-deactivate DATA_FEED_LICENSING and
BENCHMARK_LICENSING from taxonomy_pricing_models; add BENCHMARK_LICENSE
to taxonomy_license_structures.

Background
----------
The original Pricing_Model taxonomy dimension was conflated — it mixed two
orthogonal concepts:
  - Pricing_Model   → HOW the base price is computed (PER_SEAT, TIERED, etc.)
  - License_Structure → WHAT use rights are granted and HOW access is scoped

This migration completes the structural separation started in p106
(ENTERPRISE_LICENSE) by retiring the two remaining contaminating codes:

  DATA_FEED_LICENSING
    A licence-type concept (machine-readable feed access), not a pricing
    formula. Equivalent concept already exists as MACHINE_READABLE_LICENSE
    in taxonomy_license_structures (seeded in p119). The one vendor row
    that referenced this code (ICE Data Services, pricing_by_market_data)
    was corrected directly via SQL as Tier 2 catalogue data.

  BENCHMARK_LICENSING
    A licence-type concept (right to use data as a benchmark or index
    component). No equivalent existed in taxonomy_license_structures —
    added here as BENCHMARK_LICENSE (display_order=9).

Both codes are soft-deactivated (is_active=false), not hard-deleted.
Taxonomy codes are immutable once created per architecture rules.

Pure taxonomy DML — no DDL, no schema changes.
Not tenant-scoped — taxonomy_* tables have no RLS.
Inserts use ON CONFLICT (code) DO NOTHING — safe to re-run.

Revision ID: p123a1b2c3d4e5
Revises: p122a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p123a1b2c3d4e5"
down_revision: str | tuple | None = "p122a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Step 1: Add BENCHMARK_LICENSE to taxonomy_license_structures ──────────
    # Must precede soft-deactivation so the replacement code exists first.
    op.execute(sa.text("""
        INSERT INTO taxonomy_license_structures
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'BENCHMARK_LICENSE',
            'Benchmark License',
            'Licence permitting use of data as a benchmark or index component. Separately negotiated from standard data licences; required by index administrators and firms using data to construct or publish benchmarks (e.g. commodity indices, IOSCO-compliant rate benchmarks).',
            9,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Step 2: Soft-deactivate contaminating codes in taxonomy_pricing_models ─
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_models
        SET is_active  = false,
            updated_at = now()
        WHERE code IN ('DATA_FEED_LICENSING', 'BENCHMARK_LICENSING')
    """))


def downgrade() -> None:
    # ── Reverse Step 2: Re-activate the two codes ─────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_pricing_models
        SET is_active  = true,
            updated_at = now()
        WHERE code IN ('DATA_FEED_LICENSING', 'BENCHMARK_LICENSING')
    """))

    # ── Reverse Step 1: Remove BENCHMARK_LICENSE ──────────────────────────────
    op.execute(sa.text("""
        DELETE FROM taxonomy_license_structures
        WHERE code = 'BENCHMARK_LICENSE'
    """))
