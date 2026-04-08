"""Promote vendor_products.delivery_method[] to product_delivery_methods junction table.

Adds is_included and add_on_cost metadata per delivery method, required for
embedded risk potential scoring in the overlap engine and procurement negotiation
intelligence.

Also shrinks the CapabilityType postgres enum by removing 7 values that either
duplicate product_datatype_coverages data (FORWARD_CURVE, HISTORICAL_ARCHIVE,
REAL_TIME_DATA, ANALYTICS) or duplicate taxonomy_delivery_methods entries
(API_ACCESS, EXCEL_INTEGRATION, MOBILE_ACCESS).

Revision ID: p58a1b2c3d4e5
Revises: p57a1b2c3d4e5
Create Date: 2026-04-08
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

revision: str = "p58a1b2c3d4e5"
down_revision: Union[str, None] = "p57a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── 1. Create product_delivery_methods junction table ────────────────────

    op.create_table(
        "product_delivery_methods",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("delivery_method_code", sa.String(100), nullable=False),
        sa.Column("is_included", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("add_on_cost", sa.Numeric(15, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_product_delivery_methods"),
        sa.ForeignKeyConstraint(
            ["product_id"], ["vendor_products.product_id"],
            name="fk_pdm_product_id", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["delivery_method_code"], ["taxonomy_delivery_methods.code"],
            name="fk_pdm_delivery_method_code", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["user_accounts.user_id"],
            name="fk_pdm_created_by", ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["user_accounts.user_id"],
            name="fk_pdm_updated_by", ondelete="SET NULL",
        ),
    )

    op.create_index("ix_pdm_product_id", "product_delivery_methods", ["product_id"])

    # Partial unique index: one active row per (product_id, delivery_method_code)
    op.execute(text("""
        CREATE UNIQUE INDEX uq_pdm_product_delivery_active
        ON product_delivery_methods (product_id, delivery_method_code)
        WHERE deleted_at IS NULL
    """))

    # ── 2. Migrate existing array data → junction rows ───────────────────────
    # Rows from unnest get is_included=TRUE, add_on_cost=NULL (no metadata existed).
    # gen_random_uuid() requires pgcrypto — use uuid_generate_v4() or gen_random_uuid()
    # which is available in PostgreSQL 13+.
    op.execute(text("""
        INSERT INTO product_delivery_methods (
            id, product_id, delivery_method_code, is_included, add_on_cost,
            created_at, updated_at
        )
        SELECT
            gen_random_uuid(),
            vp.product_id,
            dm_code,
            TRUE,
            NULL,
            now(),
            now()
        FROM vendor_products vp
        CROSS JOIN LATERAL unnest(vp.delivery_method) AS dm_code
        WHERE vp.delivery_method IS NOT NULL
          AND array_length(vp.delivery_method, 1) > 0
          AND vp.deleted_at IS NULL
        ON CONFLICT DO NOTHING
    """))

    # ── 3. Drop the delivery_method array column from vendor_products ─────────
    op.drop_column("vendor_products", "delivery_method")

    # ── 4. Update the trigger to remove delivery_method validation ────────────
    # embeddedness_indicators still uses ARRAY — keep the trigger but remove
    # the delivery_method check. Only validate embeddedness_indicators now.
    op.execute(text("""
        CREATE OR REPLACE FUNCTION validate_vendor_product_taxonomy_arrays()
        RETURNS TRIGGER AS $$
        DECLARE
            invalid_embed text[];
        BEGIN
            -- Validate embeddedness_indicators (delivery_method is now a junction table)
            IF NEW.embeddedness_indicators IS NOT NULL
               AND array_length(NEW.embeddedness_indicators, 1) > 0
            THEN
                SELECT ARRAY(
                    SELECT unnest(NEW.embeddedness_indicators)
                    EXCEPT
                    SELECT code
                    FROM   taxonomy_embeddedness_indicators
                    WHERE  is_active = true
                      AND  deleted_at IS NULL
                ) INTO invalid_embed;

                IF array_length(invalid_embed, 1) > 0 THEN
                    RAISE EXCEPTION
                        'Invalid embeddedness_indicators code(s): [%]. '
                        'Valid codes are in taxonomy_embeddedness_indicators.',
                        array_to_string(invalid_embed, ', ');
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))

    # ── 5. Shrink CapabilityType postgres enum ────────────────────────────────
    # PostgreSQL cannot drop enum values — must DROP and RECREATE the type.
    # Must run outside a transaction block (COMMIT first).
    op.execute(sa.text("COMMIT"))

    # Create replacement type with only the 7 valid capability values.
    op.execute(sa.text("""
        CREATE TYPE capabilitytype_new AS ENUM (
            'CUSTOM_ALERTS',
            'PORTFOLIO_TOOLS',
            'COLLABORATION',
            'EXPORT_FORMATS',
            'WHITE_LABELING',
            'CHARTING',
            'SCREENING'
        )
    """))

    # Migrate product_capabilities column to the new type.
    # Cast: old enum → text → new enum. Rows with removed values will fail —
    # soft-delete any such rows before altering the column.
    op.execute(sa.text("""
        UPDATE product_capabilities
        SET deleted_at = now()
        WHERE capability_type::text NOT IN (
            'CUSTOM_ALERTS', 'PORTFOLIO_TOOLS', 'COLLABORATION',
            'EXPORT_FORMATS', 'WHITE_LABELING', 'CHARTING', 'SCREENING'
        )
        AND deleted_at IS NULL
    """))

    op.execute(sa.text("""
        ALTER TABLE product_capabilities
            ALTER COLUMN capability_type TYPE capabilitytype_new
            USING capability_type::text::capabilitytype_new
    """))

    op.execute(sa.text("DROP TYPE capabilitytype"))
    op.execute(sa.text("ALTER TYPE capabilitytype_new RENAME TO capabilitytype"))


def downgrade() -> None:
    # ── 5 (reverse): Recreate full CapabilityType enum with all 14 values ─────
    op.execute(sa.text("COMMIT"))

    op.execute(sa.text("""
        CREATE TYPE capabilitytype_old AS ENUM (
            'FORWARD_CURVE',
            'HISTORICAL_ARCHIVE',
            'EXCEL_INTEGRATION',
            'API_ACCESS',
            'CUSTOM_ALERTS',
            'PORTFOLIO_TOOLS',
            'MOBILE_ACCESS',
            'COLLABORATION',
            'EXPORT_FORMATS',
            'WHITE_LABELING',
            'REAL_TIME_DATA',
            'CHARTING',
            'SCREENING',
            'ANALYTICS'
        )
    """))

    op.execute(sa.text("""
        ALTER TABLE product_capabilities
            ALTER COLUMN capability_type TYPE capabilitytype_old
            USING capability_type::text::capabilitytype_old
    """))

    op.execute(sa.text("DROP TYPE capabilitytype"))
    op.execute(sa.text("ALTER TYPE capabilitytype_old RENAME TO capabilitytype"))

    # ── 4 (reverse): Restore trigger with delivery_method validation ──────────
    op.execute(text("""
        CREATE OR REPLACE FUNCTION validate_vendor_product_taxonomy_arrays()
        RETURNS TRIGGER AS $$
        DECLARE
            invalid_delivery  text[];
            invalid_embed     text[];
        BEGIN
            IF NEW.delivery_method IS NOT NULL
               AND array_length(NEW.delivery_method, 1) > 0
            THEN
                SELECT ARRAY(
                    SELECT unnest(NEW.delivery_method)
                    EXCEPT
                    SELECT code
                    FROM   taxonomy_delivery_methods
                    WHERE  is_active = true
                      AND  deleted_at IS NULL
                ) INTO invalid_delivery;

                IF array_length(invalid_delivery, 1) > 0 THEN
                    RAISE EXCEPTION
                        'Invalid delivery_method code(s): [%]. '
                        'Valid codes are in taxonomy_delivery_methods.',
                        array_to_string(invalid_delivery, ', ');
                END IF;
            END IF;

            IF NEW.embeddedness_indicators IS NOT NULL
               AND array_length(NEW.embeddedness_indicators, 1) > 0
            THEN
                SELECT ARRAY(
                    SELECT unnest(NEW.embeddedness_indicators)
                    EXCEPT
                    SELECT code
                    FROM   taxonomy_embeddedness_indicators
                    WHERE  is_active = true
                      AND  deleted_at IS NULL
                ) INTO invalid_embed;

                IF array_length(invalid_embed, 1) > 0 THEN
                    RAISE EXCEPTION
                        'Invalid embeddedness_indicators code(s): [%]. '
                        'Valid codes are in taxonomy_embeddedness_indicators.',
                        array_to_string(invalid_embed, ', ');
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))

    # ── 3 (reverse): Restore delivery_method column from junction table ───────
    op.add_column(
        "vendor_products",
        sa.Column("delivery_method", sa.ARRAY(sa.String(50)), nullable=True),
    )
    op.execute(text("""
        UPDATE vendor_products vp
        SET delivery_method = sub.codes
        FROM (
            SELECT product_id, array_agg(delivery_method_code) AS codes
            FROM product_delivery_methods
            WHERE deleted_at IS NULL
            GROUP BY product_id
        ) sub
        WHERE vp.product_id = sub.product_id
    """))
    op.alter_column("vendor_products", "delivery_method", nullable=False)

    # ── 2 (reverse): Drop junction table ─────────────────────────────────────
    op.execute(text("DROP INDEX IF EXISTS uq_pdm_product_delivery_active"))
    op.drop_index("ix_pdm_product_id", table_name="product_delivery_methods")
    op.drop_table("product_delivery_methods")
