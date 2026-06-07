"""Pivot product_market_coverages from geographic_markets to market_hubs.

Completes the Market Hub taxonomy migration started in p150:
- Drops the old FK, index, and unique partial index on geographic_market_code
- Renames the column geographic_market_code → market_hub_code
- Adds new FK → taxonomy_market_hubs(code) ON DELETE RESTRICT
- Adds new index and unique partial index on market_hub_code
- Drops the now-unused taxonomy_geographic_markets table

No data migration required — DB is always recreated fresh before this runs.
taxonomy_geographic_markets data was seeded by p97–p149 and is superseded by
the 153-entry taxonomy_market_hubs table seeded in p150.

Revision ID: p151a1b2c3d4e5
Revises:     p150a1b2c3d4e5
Create Date: 2026-06-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p151a1b2c3d4e5"
down_revision: str | tuple | None = "p150a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Step 1: drop objects that reference geographic_market_code ────────────
    op.execute(sa.text(
        "DROP INDEX IF EXISTS uq_pmc_product_market_active"
    ))
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "DROP CONSTRAINT IF EXISTS fk_pmc_geographic_market_code"
    ))
    op.execute(sa.text(
        "DROP INDEX IF EXISTS ix_product_market_coverages_geographic_market_code"
    ))

    # ── Step 2: rename column ─────────────────────────────────────────────────
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "RENAME COLUMN geographic_market_code TO market_hub_code"
    ))

    # ── Step 3: add new FK, index, and unique partial index ───────────────────
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "ADD CONSTRAINT fk_pmc_market_hub_code "
        "FOREIGN KEY (market_hub_code) "
        "REFERENCES taxonomy_market_hubs(code) ON DELETE RESTRICT"
    ))
    op.execute(sa.text(
        "CREATE INDEX ix_product_market_coverages_market_hub_code "
        "ON product_market_coverages (market_hub_code)"
    ))
    op.execute(sa.text(
        "CREATE UNIQUE INDEX uq_pmc_product_market_hub_active "
        "ON product_market_coverages (product_id, market_hub_code) "
        "WHERE deleted_at IS NULL"
    ))

    # ── Step 4: drop the now-unused taxonomy_geographic_markets table ─────────
    op.execute(sa.text("DROP TABLE IF EXISTS taxonomy_geographic_markets"))


def downgrade() -> None:
    # ── Step 1: recreate taxonomy_geographic_markets ──────────────────────────
    op.execute(sa.text("""
        CREATE TABLE taxonomy_geographic_markets (
            id            UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            code          VARCHAR(100) NOT NULL UNIQUE,
            label         VARCHAR(255) NOT NULL,
            description   TEXT,
            region_code   VARCHAR(100) NOT NULL
                REFERENCES taxonomy_regions(code) ON DELETE RESTRICT,
            display_order INTEGER      NOT NULL DEFAULT 0,
            is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
            deleted_at    TIMESTAMPTZ,
            created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
        )
    """))

    # ── Step 2: drop new objects on market_hub_code ───────────────────────────
    op.execute(sa.text(
        "DROP INDEX IF EXISTS uq_pmc_product_market_hub_active"
    ))
    op.execute(sa.text(
        "DROP INDEX IF EXISTS ix_product_market_coverages_market_hub_code"
    ))
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "DROP CONSTRAINT IF EXISTS fk_pmc_market_hub_code"
    ))

    # ── Step 3: rename column back ────────────────────────────────────────────
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "RENAME COLUMN market_hub_code TO geographic_market_code"
    ))

    # ── Step 4: restore original FK, index, and unique partial index ──────────
    op.execute(sa.text(
        "ALTER TABLE product_market_coverages "
        "ADD CONSTRAINT fk_pmc_geographic_market_code "
        "FOREIGN KEY (geographic_market_code) "
        "REFERENCES taxonomy_geographic_markets(code) ON DELETE RESTRICT"
    ))
    op.execute(sa.text(
        "CREATE INDEX ix_product_market_coverages_geographic_market_code "
        "ON product_market_coverages (geographic_market_code)"
    ))
    op.execute(sa.text(
        "CREATE UNIQUE INDEX uq_pmc_product_market_active "
        "ON product_market_coverages (product_id, geographic_market_code) "
        "WHERE deleted_at IS NULL"
    ))
