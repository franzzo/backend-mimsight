"""Phase 10: Benchmark Pricing Network models.

Three models support the data network-effect moat:
- BenchmarkContribution: anonymised pricing data from one tenant for one product
- BenchmarkAggregate:    cross-tenant statistical aggregates (≥5 contributors)
- TenantBenchmarkProfile: per-tenant opt-in configuration and consent tracking
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import CompanySizeBand
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow


class BenchmarkContribution(SoftDeleteMixin, TimestampMixin, Base):
    """Anonymised pricing contribution from one tenant for one product.

    Deliberately does NOT extend TenantScopedMixin — tenant_id is stored
    manually as a FK so that queries can filter by contributor but the RLS
    middleware does NOT auto-scope this table (aggregation must be global).

    Privacy invariants enforced at service layer:
      - tenant name is NEVER stored here
      - only aggregate data (≥5 contributors) is ever exposed via API
      - tenant can set is_opted_in=False to exclude their data immediately
    """
    __tablename__ = "benchmark_contributions"

    contribution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.tenant_id"), nullable=False, index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    # Normalised to USD for cross-tenant comparison
    annual_cost_normalised: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    per_seat_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    seat_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    # Anonymised tenant profile (no identifying information)
    industry_sector: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    company_size_band: Mapped[CompanySizeBand | None] = mapped_column(
        nullable=True,
    )
    region: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    # Coverage-normalised costs — expose thin-coverage premium
    per_commodity_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    per_geography_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    contributed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    contract_duration_months: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    has_multi_year_discount: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True,
    )
    is_opted_in: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    # Contract term data — sourced during contribution, aggregated per product
    escalation_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    discount_from_list: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id", name="uq_benchmark_contribution_tenant_product"),
    )
    # p19: audit fields (FK to user_accounts; nullable for system-generated records)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    product: Mapped["VendorProduct"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def product_name(self) -> str | None:
        """Denormalized product name for display."""
        return self.product.product_name if self.product else None

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name via product relationship."""
        if self.product and self.product.vendor:
            return self.product.vendor.vendor_name
        return None


class BenchmarkAggregate(SoftDeleteMixin, TimestampMixin, Base):
    """Cross-tenant statistical aggregate for one product in one time period.

    Only created/exposed when contributor_count ≥ 5 (anonymity threshold).
    This is platform-global data — no tenant_id.
    """
    __tablename__ = "benchmark_aggregates"
    __table_args__ = (
        UniqueConstraint("product_id", "time_period", name="uq_benchmark_aggregate_product_period"),
    )

    aggregate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    time_period: Mapped[str] = mapped_column(
        String(10), nullable=False,  # e.g., "2025-Q4"
    )
    # Anonymity guard — MUST be ≥ 5 before this row is ever returned to clients
    contributor_count: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    # Per-seat statistics
    median_per_seat_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    p25_per_seat_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    p75_per_seat_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    # Annual cost statistics
    median_annual_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    avg_discount_from_list: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    avg_escalation_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    # Coverage-normalised statistics
    median_per_commodity_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    median_per_geography_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    # JSONB: most common durations, payment frequencies
    common_contract_terms: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    product: Mapped["VendorProduct"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def product_name(self) -> str | None:
        """Denormalized product name."""
        return self.product.product_name if self.product else None

    @hybrid_property
    def vendor_id(self) -> uuid.UUID | None:
        """Denormalized vendor ID via product."""
        return self.product.vendor_id if self.product else None

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name via product."""
        if self.product and self.product.vendor:
            return self.product.vendor.vendor_name
        return None


class TenantBenchmarkProfile(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Per-tenant opt-in configuration and contribution consent.

    One row per tenant. Tracks what the tenant has consented to share and
    their anonymised profile attributes used in contribution records.
    """
    __tablename__ = "tenant_benchmark_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_tenant_benchmark_profile"),
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    is_contributor: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    industry_sector: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    company_size_band: Mapped[CompanySizeBand | None] = mapped_column(
        nullable=True,
    )
    primary_region: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    # UUIDs of subscriptions the tenant has opted in to contribute
    contributed_subscriptions: Mapped[list | None] = mapped_column(
        ARRAY(Uuid), nullable=True,
    )
    last_contribution_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    contribution_consent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
