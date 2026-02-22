"""Fix 4 audit gaps: timestamps on tenant_configurations + coverage tables,
audit FKs on coverage tables + product_capabilities, and scenario_type enum
on negotiation_playbooks.

GAP 1 — tenant_configurations missing created_at / updated_at
GAP 2 — product_*_coverages missing all 4 audit fields
GAP 3 — product_capabilities missing created_by / updated_by
GAP 4 — negotiation_playbooks.scenario_type is VARCHAR not ENUM

Revision ID: p21a1b2c3d4e5
Revises: p20a1b2c3d4e5
Create Date: 2026-02-22
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "p21a1b2c3d4e5"
down_revision = "p20a1b2c3d4e5"
branch_labels = None
depends_on = None

COVERAGE_TABLES = [
    "product_commodity_coverages",
    "product_geography_coverages",
    "product_datatype_coverages",
]


def upgrade() -> None:
    # ── GAP 1 — tenant_configurations: add created_at, updated_at ────────────
    for col in ["created_at", "updated_at"]:
        op.add_column("tenant_configurations", sa.Column(
            col, sa.DateTime(timezone=True),
            nullable=False, server_default=sa.text("NOW()"),
        ))

    # ── GAP 2 — three coverage tables: add all 4 audit fields ─────────────────
    for table in COVERAGE_TABLES:
        for col in ["created_at", "updated_at"]:
            op.add_column(table, sa.Column(
                col, sa.DateTime(timezone=True),
                nullable=False, server_default=sa.text("NOW()"),
            ))
        for col in ["created_by", "updated_by"]:
            op.add_column(table, sa.Column(
                col, postgresql.UUID(as_uuid=True), nullable=True,
            ))
            op.create_foreign_key(
                f"fk_{table}_{col}", table,
                "user_accounts", [col], ["user_id"],
            )

    # ── GAP 3 — product_capabilities: add created_by, updated_by only ─────────
    for col in ["created_by", "updated_by"]:
        op.add_column("product_capabilities", sa.Column(
            col, postgresql.UUID(as_uuid=True), nullable=True,
        ))
        op.create_foreign_key(
            f"fk_product_capabilities_{col}", "product_capabilities",
            "user_accounts", [col], ["user_id"],
        )

    # ── GAP 4 — negotiation_playbooks.scenario_type VARCHAR → ENUM ────────────
    # 4a: coerce any non-conforming rows to GENERIC first
    valid = ("'SEAT_REDUCTION','VENDOR_CONSOLIDATION','PRODUCT_SUBSTITUTION',"
             "'CONTRACT_RENEGOTIATION','LICENSE_DOWNGRADE','MIXED','GENERIC'")
    op.execute(f"""
        UPDATE negotiation_playbooks
        SET scenario_type = 'GENERIC'
        WHERE scenario_type NOT IN ({valid})
    """)
    # 4b: create the PostgreSQL enum type
    op.execute("""
        CREATE TYPE playbookscenariotype AS ENUM (
            'SEAT_REDUCTION','VENDOR_CONSOLIDATION','PRODUCT_SUBSTITUTION',
            'CONTRACT_RENEGOTIATION','LICENSE_DOWNGRADE','MIXED','GENERIC'
        )
    """)
    # 4c: alter column using USING cast
    op.execute("""
        ALTER TABLE negotiation_playbooks
        ALTER COLUMN scenario_type TYPE playbookscenariotype
        USING scenario_type::playbookscenariotype
    """)


def downgrade() -> None:
    # ── Reverse GAP 4 ─────────────────────────────────────────────────────────
    op.execute("""
        ALTER TABLE negotiation_playbooks
        ALTER COLUMN scenario_type TYPE VARCHAR(100)
        USING scenario_type::text
    """)
    op.execute("DROP TYPE IF EXISTS playbookscenariotype")

    # ── Reverse GAP 3 ─────────────────────────────────────────────────────────
    for col in ["updated_by", "created_by"]:
        op.drop_constraint(f"fk_product_capabilities_{col}",
                           "product_capabilities", type_="foreignkey")
        op.drop_column("product_capabilities", col)

    # ── Reverse GAP 2 ─────────────────────────────────────────────────────────
    for table in reversed(COVERAGE_TABLES):
        for col in ["updated_by", "created_by"]:
            op.drop_constraint(f"fk_{table}_{col}", table, type_="foreignkey")
            op.drop_column(table, col)
        for col in ["updated_at", "created_at"]:
            op.drop_column(table, col)

    # ── Reverse GAP 1 ─────────────────────────────────────────────────────────
    for col in ["updated_at", "created_at"]:
        op.drop_column("tenant_configurations", col)
