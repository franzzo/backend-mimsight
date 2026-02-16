"""Phase 4: Subscription Dependency & Overlap Deep Analytics

Creates:
- Adds coverage_depth to product_datatype_coverages table
- product_capabilities table
- overlap_coverage_details table
- overlap_clusters table
- subscription_dependencies table

Revision ID: p4a1b2c3d4e5
Revises: p3a1b2c3d4e5
Create Date: 2026-02-16 14:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, JSONB, UUID

# revision identifiers, used by Alembic
revision: str = 'p4a1b2c3d4e5'
down_revision: Union[str, None] = 'p3a1b2c3d4e5'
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

    create_enum_if_not_exists("datatypecoveragedepth", [
        "BASIC", "STANDARD", "ADVANCED", "COMPREHENSIVE",
    ])

    create_enum_if_not_exists("capabilitytype", [
        "FORWARD_CURVE", "HISTORICAL_ARCHIVE", "EXCEL_INTEGRATION", "API_ACCESS",
        "CUSTOM_ALERTS", "PORTFOLIO_TOOLS", "MOBILE_ACCESS", "COLLABORATION",
        "EXPORT_FORMATS", "WHITE_LABELING", "REAL_TIME_DATA", "CHARTING",
        "SCREENING", "ANALYTICS",
    ])

    create_enum_if_not_exists("overlapdimension", [
        "COMMODITY", "GEOGRAPHY", "DATATYPE",
    ])

    create_enum_if_not_exists("depthcomparison", [
        "A_DEEPER", "B_DEEPER", "EQUAL", "NOT_COMPARABLE",
    ])

    create_enum_if_not_exists("dependencytype", [
        "PRICING_BENCHMARK", "REGULATORY_REQUIREMENT", "TRADING_WORKFLOW",
        "RISK_MODEL_INPUT", "REPORTING_REQUIREMENT", "CLIENT_DELIVERABLE",
        "VALUATION_SOURCE", "AUDIT_REQUIREMENT",
    ])

    create_enum_if_not_exists("criticality", [
        "MISSION_CRITICAL", "IMPORTANT", "NICE_TO_HAVE",
    ])

    # ── Add coverage_depth to product_datatype_coverages ─────────────────

    op.add_column(
        "product_datatype_coverages",
        sa.Column(
            "coverage_depth",
            ENUM("BASIC", "STANDARD", "ADVANCED", "COMPREHENSIVE", name="datatypecoveragedepth", create_type=False),
            nullable=False,
            server_default="STANDARD",
        ),
    )

    # ── Create product_capabilities table ────────────────────────────────

    op.create_table(
        "product_capabilities",
        sa.Column("capability_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", UUID(as_uuid=True), sa.ForeignKey("vendor_products.product_id"), nullable=False, index=True),
        sa.Column("capability_type", ENUM("FORWARD_CURVE", "HISTORICAL_ARCHIVE", "EXCEL_INTEGRATION", "API_ACCESS", "CUSTOM_ALERTS", "PORTFOLIO_TOOLS", "MOBILE_ACCESS", "COLLABORATION", "EXPORT_FORMATS", "WHITE_LABELING", "REAL_TIME_DATA", "CHARTING", "SCREENING", "ANALYTICS", name="capabilitytype", create_type=False), nullable=False),
        sa.Column("capability_detail", sa.Text(), nullable=True),
        sa.Column("is_included", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("add_on_cost", sa.Numeric(15, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # ── Create overlap_coverage_details table ────────────────────────────

    op.create_table(
        "overlap_coverage_details",
        sa.Column("detail_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("overlap_id", UUID(as_uuid=True), sa.ForeignKey("overlap_analyses.overlap_id"), nullable=False, index=True),
        sa.Column("dimension", ENUM("COMMODITY", "GEOGRAPHY", "DATATYPE", name="overlapdimension", create_type=False), nullable=False),
        sa.Column("item_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("item_name", sa.String(255), nullable=False),
        sa.Column("depth_product_a", sa.String(50), nullable=True),
        sa.Column("depth_product_b", sa.String(50), nullable=True),
        sa.Column("depth_comparison", ENUM("A_DEEPER", "B_DEEPER", "EQUAL", "NOT_COMPARABLE", name="depthcomparison", create_type=False), nullable=False, server_default="NOT_COMPARABLE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # ── Create overlap_clusters table ────────────────────────────────────

    op.create_table(
        "overlap_clusters",
        sa.Column("cluster_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False, index=True),
        sa.Column("cluster_name", sa.String(255), nullable=True),
        sa.Column("cluster_commodity_ids", ARRAY(UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("subscription_ids", ARRAY(UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("unique_coverage_by_subscription", JSONB(), nullable=False, server_default="{}"),
        sa.Column("full_redundancy_pct", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("partial_redundancy_pct", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("total_combined_cost", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("minimum_cost_to_maintain_coverage", sa.Numeric(15, 2), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # ── Create subscription_dependencies table ───────────────────────────

    op.create_table(
        "subscription_dependencies",
        sa.Column("dependency_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.tenant_id"), nullable=False, index=True),
        sa.Column("subscription_id", UUID(as_uuid=True), sa.ForeignKey("subscriptions.subscription_id"), nullable=False, index=True),
        sa.Column("dependency_type", ENUM("PRICING_BENCHMARK", "REGULATORY_REQUIREMENT", "TRADING_WORKFLOW", "RISK_MODEL_INPUT", "REPORTING_REQUIREMENT", "CLIENT_DELIVERABLE", "VALUATION_SOURCE", "AUDIT_REQUIREMENT", name="dependencytype", create_type=False), nullable=False),
        sa.Column("criticality", ENUM("MISSION_CRITICAL", "IMPORTANT", "NICE_TO_HAVE", name="criticality", create_type=False), nullable=False),
        sa.Column("dependent_process", sa.String(500), nullable=False),
        sa.Column("dependent_business_unit_id", UUID(as_uuid=True), sa.ForeignKey("business_units.business_unit_id"), nullable=True, index=True),
        sa.Column("switchover_time_days", sa.Integer(), nullable=True),
        sa.Column("switchover_cost_estimate", sa.Numeric(15, 2), nullable=True),
        sa.Column("alternative_subscription_id", UUID(as_uuid=True), sa.ForeignKey("subscriptions.subscription_id"), nullable=True),
        sa.Column("last_assessed_date", sa.Date(), nullable=False),
        sa.Column("assessed_by", UUID(as_uuid=True), sa.ForeignKey("user_accounts.user_id"), nullable=False),
        sa.Column("regulatory_reference", sa.String(500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # ── Create indexes for performance ───────────────────────────────────

    op.create_index(
        "ix_overlap_coverage_details_dimension",
        "overlap_coverage_details",
        ["dimension"],
    )

    op.create_index(
        "ix_subscription_dependencies_criticality",
        "subscription_dependencies",
        ["criticality"],
    )


def downgrade() -> None:
    # Drop indexes
    op.drop_index("ix_subscription_dependencies_criticality")
    op.drop_index("ix_overlap_coverage_details_dimension")

    # Drop tables
    op.drop_table("subscription_dependencies")
    op.drop_table("overlap_clusters")
    op.drop_table("overlap_coverage_details")
    op.drop_table("product_capabilities")

    # Remove coverage_depth column
    op.drop_column("product_datatype_coverages", "coverage_depth")

    # Note: We don't drop ENUMs as they might be used elsewhere or cause issues
    # They can be dropped manually if needed
