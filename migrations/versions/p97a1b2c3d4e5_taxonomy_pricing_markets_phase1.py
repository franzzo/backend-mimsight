"""Phase 1: promote geographies into taxonomy_pricing_markets system.

Structural changes only — column/table renames handled in Phase 2.

1. Adds lifecycle columns to geographies (is_active, description, display_order,
   deleted_at, created_at, updated_at) so the table is governed identically to all
   other taxonomy dimension tables.
2. Adds region_code FK directly onto geographies → taxonomy_regions(code), replacing
   the geography_regions bridge table.
3. Fixes AMERICAS → GLOBAL drift in geography_regions before backfill: Brazil's region
   correctly maps to LATIN_AMERICA, not GLOBAL.
4. Backfills region_code from geography_regions.taxonomy_region_code.
5. Drops geographies.region_id FK column.
6. Drops geography_regions bridge table entirely.

The geographies table retains its current column names (geography_id, geography_code,
geography_name) until Phase 2 renames them to (id, code, label) and renames the table
to taxonomy_pricing_markets.

Revision ID: p97a1b2c3d4e5
Revises: p96a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p97a1b2c3d4e5"
down_revision = "p96a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: add lifecycle columns to geographies ──────────────────────────
    # region_code nullable first — will be backfilled then made NOT NULL below.
    op.add_column("geographies", sa.Column("region_code", sa.String(100), nullable=True))
    op.add_column("geographies", sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"))
    op.add_column("geographies", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("geographies", sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("geographies", sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.add_column("geographies", sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")))
    op.add_column("geographies", sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")))

    # ── Step 2: fix AMERICAS → GLOBAL drift before backfill ──────────────────
    # AMERICAS geography_region incorrectly mapped to GLOBAL. Brazil belongs to
    # LATIN_AMERICA — corrected here before backfill propagates the wrong code.
    op.execute(
        "UPDATE geography_regions SET taxonomy_region_code = 'LATIN_AMERICA' "
        "WHERE region_code = 'AMERICAS'"
    )

    # ── Step 3: backfill region_code from the bridge ──────────────────────────
    op.execute("""
        UPDATE geographies g
        SET region_code = gr.taxonomy_region_code
        FROM geography_regions gr
        WHERE g.region_id = gr.region_id
    """)

    # ── Step 4: enforce NOT NULL + FK on region_code ──────────────────────────
    op.alter_column("geographies", "region_code", nullable=False)
    op.create_foreign_key(
        "fk_geographies_region_code",
        "geographies", "taxonomy_regions",
        ["region_code"], ["code"],
        ondelete="RESTRICT",
    )

    # ── Step 5: drop geographies.region_id FK + column ───────────────────────
    op.drop_constraint("geographies_region_id_fkey", "geographies", type_="foreignkey")
    op.drop_column("geographies", "region_id")

    # ── Step 6: drop geography_regions bridge table ───────────────────────────
    op.drop_constraint("fk_geo_regions_taxonomy_region", "geography_regions", type_="foreignkey")
    op.drop_table("geography_regions")


def downgrade() -> None:
    # Recreate geography_regions bridge table
    op.create_table(
        "geography_regions",
        sa.Column("region_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("region_code", sa.String(50), nullable=False),
        sa.Column("region_name", sa.String(255), nullable=False),
        sa.Column("taxonomy_region_code", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("region_id"),
        sa.UniqueConstraint("region_code"),
    )
    op.create_foreign_key(
        "fk_geo_regions_taxonomy_region",
        "geography_regions", "taxonomy_regions",
        ["taxonomy_region_code"], ["code"],
        ondelete="RESTRICT",
    )

    # Restore region_id column on geographies
    op.add_column(
        "geographies",
        sa.Column("region_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
    )
    # Full data restoration is not attempted — reseed geography_regions from
    # scripts/seed_test_data.py after downgrade.
    op.create_foreign_key(
        "geographies_region_id_fkey",
        "geographies", "geography_regions",
        ["region_id"], ["region_id"],
    )

    op.drop_constraint("fk_geographies_region_code", "geographies", type_="foreignkey")
    op.drop_column("geographies", "region_code")
    op.drop_column("geographies", "is_active")
    op.drop_column("geographies", "description")
    op.drop_column("geographies", "display_order")
    op.drop_column("geographies", "deleted_at")
    op.drop_column("geographies", "created_at")
    op.drop_column("geographies", "updated_at")
