"""Add taxonomy_dependency_types table and migrate subscription_dependencies
dependency_type + criticality columns from PG ENUM to VARCHAR FK (Item 1c).

Step 1: Create taxonomy_dependency_types table + seed 8 codes.
Step 2: Migrate dependency_type ENUM → VARCHAR FK → taxonomy_dependency_types.
Step 3: Migrate criticality ENUM → VARCHAR FK → taxonomy_criticalities.

Revision ID: p80a1b2c3d4e5
Revises: p79a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p80a1b2c3d4e5"
down_revision = "p79a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Step 1: Create taxonomy_dependency_types ──────────────────────────────
    op.create_table(
        "taxonomy_dependency_types",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    # ── Step 2: Seed 8 initial dependency type codes ──────────────────────────
    op.execute(
        sa.text("""
            INSERT INTO taxonomy_dependency_types (id, code, label, display_order, is_active, created_at, updated_at)
            VALUES
              (gen_random_uuid(), 'PRICING_BENCHMARK', 'Pricing Benchmark', 1, true, NOW(), NOW()),
              (gen_random_uuid(), 'REGULATORY_REQUIREMENT', 'Regulatory Requirement', 2, true, NOW(), NOW()),
              (gen_random_uuid(), 'TRADING_WORKFLOW', 'Trading Workflow', 3, true, NOW(), NOW()),
              (gen_random_uuid(), 'RISK_MODEL_INPUT', 'Risk Model Input', 4, true, NOW(), NOW()),
              (gen_random_uuid(), 'REPORTING_REQUIREMENT', 'Reporting Requirement', 5, true, NOW(), NOW()),
              (gen_random_uuid(), 'CLIENT_DELIVERABLE', 'Client Deliverable', 6, true, NOW(), NOW()),
              (gen_random_uuid(), 'VALUATION_SOURCE', 'Valuation Source', 7, true, NOW(), NOW()),
              (gen_random_uuid(), 'AUDIT_REQUIREMENT', 'Audit Requirement', 8, true, NOW(), NOW())
            ON CONFLICT (code) DO NOTHING
        """)
    )

    # ── Step 3: Migrate dependency_type ENUM → VARCHAR FK ────────────────────
    op.add_column(
        "subscription_dependencies",
        sa.Column("dependency_type_new", sa.String(100), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE subscription_dependencies SET dependency_type_new = dependency_type::text"
        )
    )
    op.alter_column(
        "subscription_dependencies",
        "dependency_type_new",
        nullable=False,
        server_default=None,
    )
    op.create_foreign_key(
        "fk_sub_dep_dependency_type",
        "subscription_dependencies",
        "taxonomy_dependency_types",
        ["dependency_type_new"],
        ["code"],
        ondelete="RESTRICT",
    )
    op.drop_column("subscription_dependencies", "dependency_type")
    op.alter_column(
        "subscription_dependencies",
        "dependency_type_new",
        new_column_name="dependency_type",
    )

    # ── Step 4: Migrate criticality ENUM → VARCHAR FK ─────────────────────────
    op.add_column(
        "subscription_dependencies",
        sa.Column("criticality_new", sa.String(100), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE subscription_dependencies SET criticality_new = criticality::text"
        )
    )
    op.alter_column(
        "subscription_dependencies",
        "criticality_new",
        nullable=False,
        server_default=None,
    )
    op.create_foreign_key(
        "fk_sub_dep_criticality",
        "subscription_dependencies",
        "taxonomy_criticalities",
        ["criticality_new"],
        ["code"],
        ondelete="RESTRICT",
    )
    op.drop_column("subscription_dependencies", "criticality")
    op.alter_column(
        "subscription_dependencies",
        "criticality_new",
        new_column_name="criticality",
    )


def downgrade() -> None:
    # ── Restore criticality VARCHAR → ENUM ────────────────────────────────────
    op.drop_constraint("fk_sub_dep_criticality", "subscription_dependencies", type_="foreignkey")
    op.add_column(
        "subscription_dependencies",
        sa.Column("criticality_old", sa.Text(), nullable=True),
    )
    op.execute(
        sa.text("UPDATE subscription_dependencies SET criticality_old = criticality")
    )
    op.drop_column("subscription_dependencies", "criticality")
    op.execute(
        sa.text(
            "ALTER TABLE subscription_dependencies "
            "ADD COLUMN criticality criticality USING criticality_old::criticality"
        )
    )
    op.drop_column("subscription_dependencies", "criticality_old")
    op.alter_column("subscription_dependencies", "criticality", nullable=False)

    # ── Restore dependency_type VARCHAR → ENUM ────────────────────────────────
    op.drop_constraint("fk_sub_dep_dependency_type", "subscription_dependencies", type_="foreignkey")
    op.add_column(
        "subscription_dependencies",
        sa.Column("dependency_type_old", sa.Text(), nullable=True),
    )
    op.execute(
        sa.text("UPDATE subscription_dependencies SET dependency_type_old = dependency_type")
    )
    op.drop_column("subscription_dependencies", "dependency_type")
    op.execute(
        sa.text(
            "ALTER TABLE subscription_dependencies "
            "ADD COLUMN dependency_type dependencytype USING dependency_type_old::dependencytype"
        )
    )
    op.drop_column("subscription_dependencies", "dependency_type_old")
    op.alter_column("subscription_dependencies", "dependency_type", nullable=False)

    # ── Drop taxonomy_dependency_types ────────────────────────────────────────
    op.drop_table("taxonomy_dependency_types")
