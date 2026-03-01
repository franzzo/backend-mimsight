"""phase5_business_engines — add Phase 5 engine support columns and tables

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-02-09 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic
revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- Add RENEWAL_WINDOW to milestonetype enum ---
    # PostgreSQL requires ALTER TYPE ADD VALUE outside a transaction block
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text("ALTER TYPE milestonetype ADD VALUE IF NOT EXISTS 'RENEWAL_WINDOW'"))

    # --- Add window_days column to renewal_milestones ---
    op.add_column(
        "renewal_milestones",
        sa.Column("window_days", sa.Integer(), nullable=True),
    )

    # --- Add overlap_critical_cost_threshold to tenant_configurations ---
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "overlap_critical_cost_threshold",
            sa.Numeric(precision=15, scale=2),
            nullable=False,
            server_default="50000.00",
        ),
    )

    # --- Create tenant_fx_rates table ---
    op.create_table(
        "tenant_fx_rates",
        sa.Column("fx_rate_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("from_currency", sa.String(length=3), nullable=False),
        sa.Column("to_currency", sa.String(length=3), nullable=False),
        sa.Column("rate", sa.Numeric(precision=15, scale=6), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=50), nullable=False, server_default="BUDGET"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.tenant_id"]),
        sa.PrimaryKeyConstraint("fx_rate_id"),
    )
    op.create_index(
        "ix_tenant_fx_rates_tenant_id",
        "tenant_fx_rates",
        ["tenant_id"],
    )

    # --- Enable RLS on new table (canonical pattern) ---
    op.execute("ALTER TABLE tenant_fx_rates ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE tenant_fx_rates FORCE ROW LEVEL SECURITY;")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON tenant_fx_rates
            USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
    """)
    op.execute("""
        CREATE POLICY superuser_bypass_policy ON tenant_fx_rates
            FOR ALL TO mktintel
            USING (true) WITH CHECK (true);
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON tenant_fx_rates;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON tenant_fx_rates;")
    op.execute("ALTER TABLE tenant_fx_rates NO FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE tenant_fx_rates DISABLE ROW LEVEL SECURITY;")
    op.drop_index("ix_tenant_fx_rates_tenant_id", table_name="tenant_fx_rates")
    op.drop_table("tenant_fx_rates")
    op.drop_column("tenant_configurations", "overlap_critical_cost_threshold")
    op.drop_column("renewal_milestones", "window_days")
    # Note: Cannot remove enum value in PostgreSQL; RENEWAL_WINDOW remains
