"""Phase 6: Budget, Financial Planning & Cost Intelligence

Creates:
- budget_allocations table (BudgetAllocation)
- spend_forecasts table (SpendForecast)
- New ENUMs: budgetstatus, forecastbasis

Merges branches: p4a1b2c3d4e5 and p3fix01

Revision ID: p6a1b2c3d4e5
Revises: p4a1b2c3d4e5, p3fix01
Create Date: 2026-02-19 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, UUID

revision: str = 'p6a1b2c3d4e5'
down_revision: Union[str, tuple, None] = ('p4a1b2c3d4e5', 'p3fix01')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    connection = op.get_bind()

    def create_enum_if_not_exists(enum_name: str, enum_values: list[str]) -> None:
        from sqlalchemy import text
        result = connection.execute(
            text("SELECT 1 FROM pg_type WHERE typname = :name"),
            {"name": enum_name},
        )
        if not result.fetchone():
            enum_type = ENUM(*enum_values, name=enum_name, create_type=False)
            enum_type.create(connection)

    # ── Create new ENUM types ────────────────────────────────────────────

    create_enum_if_not_exists("budgetstatus", ["DRAFT", "APPROVED", "LOCKED"])

    create_enum_if_not_exists("forecastbasis", [
        "CONTRACTUAL", "ESTIMATED", "BUDGET_PLACEHOLDER",
    ])

    # ── Create budget_allocations table ──────────────────────────────────

    op.create_table(
        "budget_allocations",
        sa.Column("budget_id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            UUID(as_uuid=True),
            sa.ForeignKey("tenants.tenant_id"),
            nullable=False,
            index=True,
        ),
        sa.Column("fiscal_year", sa.Integer(), nullable=False, index=True),
        sa.Column(
            "business_unit_id",
            UUID(as_uuid=True),
            sa.ForeignKey("business_units.business_unit_id"),
            nullable=True,
            index=True,
        ),
        sa.Column("budget_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("currency_code", sa.String(3), nullable=False),
        sa.Column(
            "budget_status",
            ENUM("DRAFT", "APPROVED", "LOCKED", name="budgetstatus", create_type=False),
            nullable=False,
            server_default="DRAFT",
        ),
        sa.Column(
            "approved_by",
            UUID(as_uuid=True),
            sa.ForeignKey("user_accounts.user_id"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    # Standard UNIQUE cannot enforce uniqueness when business_unit_id IS NULL in PostgreSQL
    # (NULL != NULL in UNIQUE constraints).  Use two partial unique indexes instead.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_budget_alloc_company_wide
            ON budget_allocations (tenant_id, fiscal_year)
            WHERE business_unit_id IS NULL AND deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_budget_alloc_bu
            ON budget_allocations (tenant_id, fiscal_year, business_unit_id)
            WHERE business_unit_id IS NOT NULL AND deleted_at IS NULL
        """
    )

    # ── Create spend_forecasts table ─────────────────────────────────────

    op.create_table(
        "spend_forecasts",
        sa.Column("forecast_id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            UUID(as_uuid=True),
            sa.ForeignKey("tenants.tenant_id"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "subscription_id",
            UUID(as_uuid=True),
            sa.ForeignKey("subscriptions.subscription_id"),
            nullable=False,
            index=True,
        ),
        sa.Column("fiscal_year", sa.Integer(), nullable=False, index=True),
        sa.Column("forecast_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("currency_code", sa.String(3), nullable=False),
        sa.Column(
            "forecast_basis",
            ENUM(
                "CONTRACTUAL",
                "ESTIMATED",
                "BUDGET_PLACEHOLDER",
                name="forecastbasis",
                create_type=False,
            ),
            nullable=False,
            server_default="ESTIMATED",
        ),
        sa.Column(
            "confidence",
            ENUM(
                "HIGH",
                "MEDIUM",
                "LOW",
                "ESTIMATED",
                "NONE",
                name="confidencelevel",
                create_type=False,
            ),
            nullable=False,
            server_default="MEDIUM",
        ),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "subscription_id",
            "fiscal_year",
            name="uq_spend_forecast_tenant_sub_year",
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_budget_alloc_bu", table_name="budget_allocations")
    op.drop_index("uq_budget_alloc_company_wide", table_name="budget_allocations")
    op.drop_table("spend_forecasts")
    op.drop_table("budget_allocations")

    connection = op.get_bind()
    from sqlalchemy import text

    for enum_name in ("forecastbasis", "budgetstatus"):
        result = connection.execute(
            text("SELECT 1 FROM pg_type WHERE typname = :name"),
            {"name": enum_name},
        )
        if result.fetchone():
            connection.execute(text(f"DROP TYPE {enum_name}"))
