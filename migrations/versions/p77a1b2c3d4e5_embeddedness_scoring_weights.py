"""Embeddedness scoring weights + tenant override table.

- Adds numeric_value (0–100 scoring weight) to taxonomy_embeddedness_indicators,
  matching the pattern already used by taxonomy_criticalities.
- Seeds platform default weights for all 8 stakeholder-defined indicator codes.
- Soft-retires STANDALONE (not in stakeholder definition — set deleted_at + is_active=false).
- Inserts USED_IN_DAILY_OPERATIONS and USED_AS_REFERENCE (missing from DB).
- Creates tenant_embeddedness_weight_overrides for the two-tier weight override pattern.
- Adds CHECK constraint enforcing 0–100 range on numeric_value.

Revision ID: p77a1b2c3d4e5
Revises: p76a1b2c3d4e5
"""

from alembic import op
import sqlalchemy as sa

revision = "p77a1b2c3d4e5"
down_revision = "p76a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. Add numeric_value column (nullable first for backfill) ─────────────
    op.add_column(
        "taxonomy_embeddedness_indicators",
        sa.Column("numeric_value", sa.Numeric(5, 2), nullable=True),
    )

    # ── 2. Backfill scoring weights for all existing active codes ─────────────
    op.execute("""
        UPDATE taxonomy_embeddedness_indicators
        SET numeric_value = CASE code
            WHEN 'COUNTERPARTY_CONTRACT'   THEN 30
            WHEN 'API_INTEGRATED'          THEN 20
            WHEN 'USED_IN_TRADING_MODEL'   THEN 20
            WHEN 'USED_IN_RISK_REPORTING'  THEN 15
            WHEN 'USED_IN_ERP'             THEN 10
            WHEN 'USED_IN_BOARD_REPORTING' THEN  5
            WHEN 'STANDALONE'              THEN  0
            ELSE 0
        END
        WHERE deleted_at IS NULL
    """)

    # ── 3. Soft-retire STANDALONE — not in stakeholder embeddedness definition ─
    op.execute("""
        UPDATE taxonomy_embeddedness_indicators
        SET is_active  = false,
            deleted_at = NOW(),
            updated_at = NOW()
        WHERE code = 'STANDALONE'
          AND deleted_at IS NULL
    """)

    # ── 4. Insert the two missing stakeholder codes ────────────────────────────
    op.execute("""
        INSERT INTO taxonomy_embeddedness_indicators
            (id, code, label, description, display_order, is_active,
             numeric_value, created_at, updated_at)
        VALUES
            (gen_random_uuid(), 'USED_IN_DAILY_OPERATIONS',
             'Used in daily operations', NULL, 7, true, 3, NOW(), NOW()),
            (gen_random_uuid(), 'USED_AS_REFERENCE',
             'Used as reference', NULL, 8, true, 2, NOW(), NOW())
        ON CONFLICT (code) DO NOTHING
    """)

    # ── 5. Now enforce NOT NULL (all rows have a value after backfill) ─────────
    op.alter_column(
        "taxonomy_embeddedness_indicators",
        "numeric_value",
        nullable=False,
    )

    # ── 6. Enforce 0–100 range ─────────────────────────────────────────────────
    op.create_check_constraint(
        "ck_embeddedness_numeric_value_range",
        "taxonomy_embeddedness_indicators",
        "numeric_value >= 0 AND numeric_value <= 100",
    )

    # ── 7. Create tenant_embeddedness_weight_overrides (tenant-scoped) ─────────
    op.create_table(
        "tenant_embeddedness_weight_overrides",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "indicator_code",
            sa.String(100),
            sa.ForeignKey(
                "taxonomy_embeddedness_indicators.code",
                ondelete="RESTRICT",
                name="fk_tenant_embed_weight_indicator_code",
            ),
            nullable=False,
        ),
        sa.Column("numeric_value", sa.Numeric(5, 2), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_embeddedness_weight_overrides"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.tenant_id"],
            ondelete="CASCADE",
            name="fk_tenant_embed_weight_tenant_id",
        ),
        sa.UniqueConstraint(
            "tenant_id", "indicator_code",
            name="uq_tenant_embeddedness_weight_active",
        ),
        sa.CheckConstraint(
            "numeric_value >= 0 AND numeric_value <= 100",
            name="ck_tenant_embed_weight_range",
        ),
    )

    # ── 8. RLS — mandatory for every TenantScopedMixin table ──────────────────
    for table in ["tenant_embeddedness_weight_overrides"]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"""
            CREATE POLICY tenant_isolation_policy ON {table}
                USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
                WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
        """)
        op.execute(f"""
            CREATE POLICY superuser_bypass_policy ON {table}
                FOR ALL TO mktintel USING (true) WITH CHECK (true);
        """)


def downgrade() -> None:
    # ── RLS teardown ───────────────────────────────────────────────────────────
    for table in ["tenant_embeddedness_weight_overrides"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    op.drop_table("tenant_embeddedness_weight_overrides")

    op.drop_constraint(
        "ck_embeddedness_numeric_value_range",
        "taxonomy_embeddedness_indicators",
        type_="check",
    )
    op.alter_column(
        "taxonomy_embeddedness_indicators",
        "numeric_value",
        nullable=True,
    )
    op.drop_column("taxonomy_embeddedness_indicators", "numeric_value")

    # Restore STANDALONE (re-activate)
    op.execute("""
        UPDATE taxonomy_embeddedness_indicators
        SET is_active  = true,
            deleted_at = NULL,
            updated_at = NOW()
        WHERE code = 'STANDALONE'
    """)

    # Remove new codes added in upgrade
    op.execute("""
        DELETE FROM taxonomy_embeddedness_indicators
        WHERE code IN ('USED_IN_DAILY_OPERATIONS', 'USED_AS_REFERENCE')
    """)
