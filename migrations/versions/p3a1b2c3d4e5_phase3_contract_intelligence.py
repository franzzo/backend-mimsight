"""Phase 3: Contract Intelligence — Escalation Terms, Clauses & Cost Components

Creates:
- contract_escalation_terms table
- contract_clauses table
- subscription_cost_components table
- Recreates tenant_fx_rates table (dropped by 8b4addfce097) with new columns

Revision ID: p3a1b2c3d4e5
Revises: 01302064d6f2
Create Date: 2026-02-16 12:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, UUID

# revision identifiers, used by Alembic
revision: str = 'p3a1b2c3d4e5'
down_revision: Union[str, None] = '01302064d6f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    connection = op.get_bind()

    # Helper function to create enum if not exists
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

    create_enum_if_not_exists("escalationtype", [
        "FIXED_PERCENTAGE", "CPI_PLUS", "CPI_ONLY", "NEGOTIATED", "NONE", "CUSTOM",
    ])

    create_enum_if_not_exists("clausetype", [
        "TERMINATION_FOR_CONVENIENCE", "MFN", "AUDIT_RIGHTS", "DATA_RIGHTS",
        "EXCLUSIVITY", "VOLUME_COMMITMENT", "BENCHMARK_CLAUSE", "SLA",
        "AUTO_RENEWAL", "PRICE_PROTECTION", "LIABILITY_CAP", "OTHER",
    ])

    create_enum_if_not_exists("renewalrelevance", [
        "CRITICAL", "IMPORTANT", "INFORMATIONAL",
    ])

    create_enum_if_not_exists("costcomponenttype", [
        "BASE_LICENSE", "PER_SEAT", "DATA_FEED", "SUPPORT",
        "TRAINING", "IMPLEMENTATION", "CUSTOM",
    ])

    create_enum_if_not_exists("fxrateprovidersource", [
        "ECB", "FED", "BLOOMBERG", "MANUAL", "BUDGET",
    ])

    # ── Create contract_escalation_terms table ───────────────────────────

    op.create_table(
        "contract_escalation_terms",
        sa.Column("escalation_term_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False, index=True),
        sa.Column("contract_id", UUID(as_uuid=True), sa.ForeignKey("contracts.contract_id"), nullable=False, index=True),
        sa.Column("escalation_type", ENUM("FIXED_PERCENTAGE", "CPI_PLUS", "CPI_ONLY", "NEGOTIATED", "NONE", "CUSTOM", name="escalationtype", create_type=False), nullable=False),
        sa.Column("fixed_rate_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("cpi_spread_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("cap_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("floor_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("applies_from_year", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("applies_until_year", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── Create contract_clauses table ────────────────────────────────────

    op.create_table(
        "contract_clauses",
        sa.Column("clause_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False, index=True),
        sa.Column("contract_id", UUID(as_uuid=True), sa.ForeignKey("contracts.contract_id"), nullable=False, index=True),
        sa.Column("clause_type", ENUM("TERMINATION_FOR_CONVENIENCE", "MFN", "AUDIT_RIGHTS", "DATA_RIGHTS", "EXCLUSIVITY", "VOLUME_COMMITMENT", "BENCHMARK_CLAUSE", "SLA", "AUTO_RENEWAL", "PRICE_PROTECTION", "LIABILITY_CAP", "OTHER", name="clausetype", create_type=False), nullable=False),
        sa.Column("clause_summary", sa.Text(), nullable=False),
        sa.Column("is_favorable", sa.Boolean(), nullable=True),
        sa.Column("renewal_relevance", ENUM("CRITICAL", "IMPORTANT", "INFORMATIONAL", name="renewalrelevance", create_type=False), nullable=False, server_default="INFORMATIONAL"),
        sa.Column("source_reference", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── Create subscription_cost_components table ────────────────────────

    op.create_table(
        "subscription_cost_components",
        sa.Column("component_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False, index=True),
        sa.Column("subscription_id", UUID(as_uuid=True), sa.ForeignKey("subscriptions.subscription_id"), nullable=False, index=True),
        sa.Column("component_type", ENUM("BASE_LICENSE", "PER_SEAT", "DATA_FEED", "SUPPORT", "TRAINING", "IMPLEMENTATION", "CUSTOM", name="costcomponenttype", create_type=False), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("currency_code", sa.String(3), nullable=False),
        sa.Column("is_recurring", sa.Boolean(), nullable=False),
        sa.Column("list_price", sa.Numeric(15, 2), nullable=True),
        sa.Column("discount_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── Recreate tenant_fx_rates table ───────────────────────────────────
    # (Was dropped by migration 8b4addfce097; recreate with new schema)

    op.create_table(
        "tenant_fx_rates",
        sa.Column("fx_rate_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False, index=True),
        sa.Column("from_currency", sa.String(3), nullable=False),
        sa.Column("to_currency", sa.String(3), nullable=False),
        sa.Column("rate", sa.Numeric(15, 6), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("source", ENUM("ECB", "FED", "BLOOMBERG", "MANUAL", "BUDGET", name="fxrateprovidersource", create_type=False), nullable=False, server_default="BUDGET"),
        sa.Column("is_locked", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    # ── Drop tenant_fx_rates (recreated in upgrade) ───────────────────────
    op.drop_table("tenant_fx_rates")

    # ── Drop new tables ──────────────────────────────────────────────────
    op.drop_table("subscription_cost_components")
    op.drop_table("contract_clauses")
    op.drop_table("contract_escalation_terms")

    # ── Drop new ENUM types ──────────────────────────────────────────────
    from sqlalchemy import text
    connection = op.get_bind()
    for enum_name in ["fxrateprovidersource", "costcomponenttype", "renewalrelevance", "clausetype", "escalationtype"]:
        connection.execute(text(f"DROP TYPE IF EXISTS {enum_name}"))
