"""Convert product_capabilities.capability_type from PG enum to taxonomy_capabilities FK.

Phase 5: CapabilityType → DB-Managed Taxonomy Table

Changes:
  1. CREATE TABLE taxonomy_capabilities — standard taxonomy schema with 7 seed rows.
  2. ALTER TABLE product_capabilities
       ADD COLUMN capability_code varchar(100)
  3. UPDATE product_capabilities
       SET capability_code = capability_type::text   ← copy existing enum values
  4. ALTER TABLE product_capabilities
       ALTER COLUMN capability_code SET NOT NULL
  5. ADD FK CONSTRAINT capability_code → taxonomy_capabilities.code ON DELETE RESTRICT
  6. ALTER TABLE product_capabilities DROP COLUMN capability_type
  7. DROP TYPE capabilitytype  ← outside transaction (ingestion/CLAUDE.md Rule #2)

taxonomy_capabilities is a shared platform taxonomy table — no TenantScopedMixin,
no RLS. Follows the exact schema of taxonomy_delivery_methods (reference pattern).

Revision ID: p59a1b2c3d4e5
Revises: p58a1b2c3d4e5
Create Date: 2026-04-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p59a1b2c3d4e5"
down_revision: str | tuple | None = "p58a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Step 1: Create taxonomy_capabilities table ────────────────────────────
    op.create_table(
        "taxonomy_capabilities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    # Seed 7 capability values — ON CONFLICT DO NOTHING for idempotent re-runs.
    op.execute(sa.text("""
        INSERT INTO taxonomy_capabilities (id, code, label, display_order, is_active, created_at, updated_at)
        VALUES
            (gen_random_uuid(), 'CUSTOM_ALERTS',   'Custom Alerts',   1, true, now(), now()),
            (gen_random_uuid(), 'PORTFOLIO_TOOLS', 'Portfolio Tools', 2, true, now(), now()),
            (gen_random_uuid(), 'COLLABORATION',   'Collaboration',   3, true, now(), now()),
            (gen_random_uuid(), 'EXPORT_FORMATS',  'Export Formats',  4, true, now(), now()),
            (gen_random_uuid(), 'WHITE_LABELING',  'White Labeling',  5, true, now(), now()),
            (gen_random_uuid(), 'CHARTING',        'Charting',        6, true, now(), now()),
            (gen_random_uuid(), 'SCREENING',       'Screening',       7, true, now(), now())
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Step 2: Add capability_code varchar column ────────────────────────────
    op.add_column(
        "product_capabilities",
        sa.Column("capability_code", sa.String(100), nullable=True),
    )

    # ── Step 3: Copy existing enum values to the new varchar column ───────────
    # The ENUM values are uppercase strings matching the taxonomy codes exactly.
    op.execute(sa.text("""
        UPDATE product_capabilities
        SET capability_code = capability_type::text
        WHERE capability_code IS NULL
    """))

    # ── Step 4: Set capability_code NOT NULL ──────────────────────────────────
    op.alter_column("product_capabilities", "capability_code", nullable=False)

    # ── Step 5: Add FK constraint → taxonomy_capabilities.code ───────────────
    op.create_foreign_key(
        "fk_product_capabilities_capability_code",
        "product_capabilities", "taxonomy_capabilities",
        ["capability_code"], ["code"],
        ondelete="RESTRICT",
    )

    # ── Step 6: Drop the old capability_type enum column ─────────────────────
    op.drop_column("product_capabilities", "capability_type")

    # ── Step 7: Drop the capabilitytype Postgres enum type ───────────────────
    # Must run outside Alembic's implicit transaction (ingestion/CLAUDE.md Rule #2).
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text("DROP TYPE IF EXISTS capabilitytype"))


def downgrade() -> None:
    # Recreate the capabilitytype PG enum.
    # Note: must run outside transaction to CREATE TYPE.
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text("""
        CREATE TYPE capabilitytype AS ENUM (
            'CUSTOM_ALERTS',
            'PORTFOLIO_TOOLS',
            'COLLABORATION',
            'EXPORT_FORMATS',
            'WHITE_LABELING',
            'CHARTING',
            'SCREENING'
        )
    """))

    # Re-add capability_type enum column.
    op.add_column(
        "product_capabilities",
        sa.Column(
            "capability_type",
            sa.Enum(
                "CUSTOM_ALERTS", "PORTFOLIO_TOOLS", "COLLABORATION",
                "EXPORT_FORMATS", "WHITE_LABELING", "CHARTING", "SCREENING",
                name="capabilitytype",
            ),
            nullable=True,
        ),
    )

    # Copy data back.
    op.execute(sa.text("""
        UPDATE product_capabilities
        SET capability_type = capability_code::capabilitytype
    """))

    op.alter_column("product_capabilities", "capability_type", nullable=False)

    # Drop FK and new column.
    op.drop_constraint("fk_product_capabilities_capability_code", "product_capabilities", type_="foreignkey")
    op.drop_column("product_capabilities", "capability_code")

    # Drop the taxonomy table.
    op.drop_table("taxonomy_capabilities")
