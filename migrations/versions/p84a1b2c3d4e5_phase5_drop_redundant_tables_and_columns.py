"""Phase 5: Drop redundant tables and columns.

Removes all artifacts that became redundant once Phases 1–4 were validated:

1. DROP 8 legacy columns from tenant_subscription_embeddedness
     (4 override + 4 resolved — replaced by tenant_embeddedness_subscription_overrides)
2. DATA MIGRATION: unpivot product_embeddedness_profiles into product_embeddedness_ratings
     (4 known indicator codes; the 4 new indicators are intentionally omitted per
      Decision 2 Option B — PLATFORM_ADMIN must rate them before tenant scoring resumes)
3. DROP TABLE product_embeddedness_profiles
4. DROP TABLE vendor_switching_difficulty_conditions
5. ALTER TABLE vendors DROP COLUMN switching_difficulty, switching_difficulty_notes
6. DROP TYPE switchingdifficulty

Revision ID: p84a1b2c3d4e5
Revises: p83a1b2c3d4e5
"""

from alembic import op
import sqlalchemy as sa

revision = "p84a1b2c3d4e5"
down_revision = "p83a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. Drop 8 legacy columns from tenant_subscription_embeddedness ─────────
    op.drop_column("tenant_subscription_embeddedness", "api_integrated_override")
    op.drop_column("tenant_subscription_embeddedness", "used_in_model_override")
    op.drop_column("tenant_subscription_embeddedness", "benchmark_dependency_override")
    op.drop_column("tenant_subscription_embeddedness", "reporting_dependency_override")
    op.drop_column("tenant_subscription_embeddedness", "resolved_api_integrated")
    op.drop_column("tenant_subscription_embeddedness", "resolved_used_in_model")
    op.drop_column("tenant_subscription_embeddedness", "resolved_benchmark_dependency")
    op.drop_column("tenant_subscription_embeddedness", "resolved_reporting_dependency")

    # ── 2. Migrate product_embeddedness_profiles → product_embeddedness_ratings ─
    # Unpivots 4 fixed columns into 4 rows per product for the 4 historically known
    # indicator codes.  ON CONFLICT ... DO NOTHING ensures idempotency on redeploy.
    op.execute(sa.text("""
        INSERT INTO product_embeddedness_ratings
            (id, product_id, indicator_code, rating_code, created_at, updated_at)
        SELECT gen_random_uuid(), product_id, 'API_INTEGRATED',       api_integrated,       now(), now()
          FROM product_embeddedness_profiles WHERE deleted_at IS NULL
        UNION ALL
        SELECT gen_random_uuid(), product_id, 'USED_IN_TRADING_MODEL', used_in_model,        now(), now()
          FROM product_embeddedness_profiles WHERE deleted_at IS NULL
        UNION ALL
        SELECT gen_random_uuid(), product_id, 'COUNTERPARTY_CONTRACT', benchmark_dependency, now(), now()
          FROM product_embeddedness_profiles WHERE deleted_at IS NULL
        UNION ALL
        SELECT gen_random_uuid(), product_id, 'USED_IN_RISK_REPORTING', reporting_dependency, now(), now()
          FROM product_embeddedness_profiles WHERE deleted_at IS NULL
        ON CONFLICT (product_id, indicator_code) DO NOTHING
    """))

    # ── 3. Drop product_embeddedness_profiles (data migrated above) ────────────
    op.drop_table("product_embeddedness_profiles")

    # ── 4. Drop vendor_switching_difficulty_conditions ─────────────────────────
    op.drop_table("vendor_switching_difficulty_conditions")

    # ── 5. Drop switching_difficulty columns from vendors ──────────────────────
    op.drop_column("vendors", "switching_difficulty")
    op.drop_column("vendors", "switching_difficulty_notes")

    # ── 6. Drop switchingdifficulty PG ENUM type ───────────────────────────────
    # Both columns that used this type are now gone; the type can be safely removed.
    op.execute(sa.text("DROP TYPE IF EXISTS switchingdifficulty"))


def downgrade() -> None:
    # ── 6. Recreate switchingdifficulty PG ENUM ────────────────────────────────
    op.execute(sa.text("COMMIT"))  # exit Alembic transaction — required for CREATE TYPE
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE switchingdifficulty AS ENUM (
                'LOW', 'MEDIUM', 'HIGH', 'VERY_HIGH', 'LOW_MEDIUM', 'MEDIUM_HIGH'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$
    """))

    # ── 5. Restore switching_difficulty columns on vendors ─────────────────────
    op.add_column("vendors", sa.Column(
        "switching_difficulty",
        sa.Enum("LOW", "MEDIUM", "HIGH", "VERY_HIGH", "LOW_MEDIUM", "MEDIUM_HIGH",
                name="switchingdifficulty"),
        nullable=True,
    ))
    op.add_column("vendors", sa.Column("switching_difficulty_notes", sa.Text(), nullable=True))

    # ── 4. Recreate vendor_switching_difficulty_conditions ─────────────────────
    op.create_table(
        "vendor_switching_difficulty_conditions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(),
                  sa.ForeignKey("vendors.vendor_id"), nullable=False),
        sa.Column("usage_context", sa.String(100), nullable=False),
        sa.Column(
            "switching_difficulty",
            sa.Enum("LOW", "MEDIUM", "HIGH", "VERY_HIGH", "LOW_MEDIUM", "MEDIUM_HIGH",
                    name="switchingdifficulty"),
            nullable=False,
        ),
        sa.Column("context_notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    # ── 3. Recreate product_embeddedness_profiles ──────────────────────────────
    # Data cannot be recovered from product_embeddedness_ratings automatically
    # (the 4-column format is not identical to the junction table format).
    op.create_table(
        "product_embeddedness_profiles",
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(),
                  sa.ForeignKey("vendor_products.product_id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("usage_context", sa.String(100),
                  sa.ForeignKey("taxonomy_usage_contexts.code", ondelete="RESTRICT"),
                  nullable=True),
        sa.Column("api_integrated", sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("used_in_model", sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("benchmark_dependency", sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("reporting_dependency", sa.String(20),
                  sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("last_reviewed_at", sa.Date(), nullable=False),
        sa.Column("last_reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("profile_id"),
    )

    # ── 1. Restore 8 legacy columns on tenant_subscription_embeddedness ────────
    for col, nullable in [
        ("api_integrated_override", True),
        ("used_in_model_override", True),
        ("benchmark_dependency_override", True),
        ("reporting_dependency_override", True),
    ]:
        op.add_column("tenant_subscription_embeddedness", sa.Column(
            col,
            sa.String(20),
            sa.ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"),
            nullable=nullable,
        ))
    for col in [
        "resolved_api_integrated",
        "resolved_used_in_model",
        "resolved_benchmark_dependency",
        "resolved_reporting_dependency",
    ]:
        op.add_column("tenant_subscription_embeddedness", sa.Column(
            col, sa.String(20), nullable=False, server_default="LOW",
        ))
