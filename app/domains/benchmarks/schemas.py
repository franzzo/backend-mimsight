"""Pydantic v2 schemas for the Phase 10 Benchmark Pricing Network domain."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.shared.enums import CompanySizeBand
from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── TenantBenchmarkProfile ──────────────────────────────────────────────────


class TenantBenchmarkProfileUpdate(BaseModel):
    """Input schema for creating or updating a tenant benchmark profile."""
    is_contributor: bool | None = None
    industry_sector: str | None = Field(None, max_length=100)
    company_size_band: CompanySizeBand | None = None
    primary_region: str | None = Field(None, max_length=100)
    contributed_subscriptions: list[UUID] | None = None


class TenantBenchmarkProfileRead(ReadBaseModel):
    """Read schema for a tenant's benchmark profile."""
    profile_id: UUID
    tenant_id: UUID
    is_contributor: bool
    industry_sector: str | None
    company_size_band: str | None
    primary_region: str | None
    contributed_subscriptions: list[UUID] | None
    last_contribution_at: datetime | None
    contribution_consent_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ─── BenchmarkContribution ───────────────────────────────────────────────────


class BenchmarkContributionRead(ReadBaseModel):
    """Read schema for a single benchmark contribution (tenant's own data only)."""
    contribution_id: UUID
    tenant_id: UUID
    product_id: UUID
    product_name: str | None
    vendor_name: str | None
    annual_cost_normalised: Decimal
    per_seat_cost: Decimal | None
    seat_count: int | None
    per_commodity_cost: Decimal | None
    per_market_cost: Decimal | None
    contributed_at: datetime
    is_active: bool
    is_opted_in: bool
    contract_duration_months: int | None
    has_multi_year_discount: bool | None
    pricing_model: str | None
    license_structure: str | None


# ─── BenchmarkAggregate ──────────────────────────────────────────────────────


class BenchmarkAggregateRead(ReadBaseModel):
    """Read schema for a cross-tenant benchmark aggregate.

    Only returned when contributor_count >= 5 (enforced in service layer).
    All monetary values are normalised to USD for cross-tenant comparison.
    """
    normalisation_currency: str = "USD"
    aggregate_id: UUID
    product_id: UUID
    product_name: str | None
    vendor_id: UUID | None
    vendor_name: str | None
    time_period: str
    contributor_count: int
    median_per_seat_cost: Decimal | None
    p25_per_seat_cost: Decimal | None
    p75_per_seat_cost: Decimal | None
    median_annual_cost: Decimal | None
    avg_discount_from_list: Decimal | None
    avg_escalation_rate: Decimal | None
    median_per_commodity_cost: Decimal | None
    median_per_market_cost: Decimal | None
    common_contract_terms: dict | None
    pricing_model: str | None
    license_structure: str | None
    computed_at: datetime


# ─── Tenant Position ─────────────────────────────────────────────────────────


class TenantPositionRead(ApiResponseModel):
    """Where the tenant sits in the benchmark distribution for one product.

    All monetary values are normalised to USD for cross-tenant comparison.
    Example:
      "Your per-seat cost is $14,200. Median is $11,800. You're in the 78th percentile."
    """
    normalisation_currency: str = "USD"
    product_id: UUID
    product_name: str | None
    vendor_name: str | None
    time_period: str
    tenant_per_seat_cost: Decimal | None
    tenant_annual_cost: Decimal | None
    tenant_per_commodity_cost: Decimal | None
    tenant_per_market_cost: Decimal | None
    market_median_per_seat: Decimal | None
    market_p25_per_seat: Decimal | None
    market_p75_per_seat: Decimal | None
    percentile_position: int | None  # 0-100; None = insufficient data
    position_label: str | None  # "below market", "at market", "above market"
    contributor_count: int
    has_benchmark: bool  # False when contributor_count < 5
    # Lock-in pricing tax: above-market AND high switching difficulty
    lock_in_pricing_tax: bool = False
    lock_in_context: str | None = None
    pricing_model: str | None = None
    license_structure: str | None = None


# ─── Benchmark Trend ─────────────────────────────────────────────────────────


class BenchmarkTrendPointRead(ApiResponseModel):
    """One data point in a historical benchmark trend chart.
    All monetary values are normalised to USD for cross-tenant comparison."""
    normalisation_currency: str = "USD"
    time_period: str       # e.g., "2024-Q1"
    median_per_seat_cost: Decimal | None
    p25_per_seat_cost: Decimal | None
    p75_per_seat_cost: Decimal | None
    median_annual_cost: Decimal | None
    median_per_commodity_cost: Decimal | None
    median_per_market_cost: Decimal | None
    contributor_count: int


class BenchmarkTrendRead(ApiResponseModel):
    """Historical price trend benchmark for one product."""
    product_id: UUID
    product_name: str | None
    vendor_name: str | None
    data_points: list[BenchmarkTrendPointRead]


# ─── Vendor Escalation Benchmark ─────────────────────────────────────────────


class VendorEscalationBenchmarkRead(ApiResponseModel):
    """Average escalation rate across all of a vendor's benchmarked products.

    Includes a vendor uplift reference band (typical_annual_uplift_low/high)
    and an assessment of whether the observed market escalation rate falls
    within, below, or above that band. Also includes switching_difficulty
    context — high-difficulty vendors may command premium pricing.
    """
    vendor_id: UUID
    vendor_name: str | None
    avg_escalation_rate: Decimal | None  # Cross-product average
    product_count: int  # Number of products with benchmark data
    time_period: str    # Most recent period used
    # Vendor uplift reference band from vendor procurement intel
    vendor_uplift_low: Decimal | None
    vendor_uplift_high: Decimal | None
    uplift_assessment: str | None  # "below_vendor_range" | "within_vendor_range" | "above_vendor_range"
    # Optional filters applied
    product_criticality_filter: str | None
    pricing_model_filter: str | None
    license_structure_filter: str | None


# ─── Contribution Batch Response ─────────────────────────────────────────────


class ContributionBatchResponse(ApiResponseModel):
    """Result of a batch contribution trigger."""
    contributed_count: int
    skipped_count: int
    detail: str


# ─── Subscription Benchmark Summary (for subscription detail page) ────────────


class SubscriptionBenchmarkSummary(ApiResponseModel):
    """Lightweight benchmark summary surfaced on subscription detail pages.
    Monetary values are normalised to USD for cross-tenant comparison."""
    normalisation_currency: str = "USD"
    product_id: UUID
    has_benchmark: bool
    # Populated only when has_benchmark is False; tells the UI *why* there is
    # no benchmark so it can show an actionable, accurate message:
    #   "not_contributor"   — this tenant has not opted in for this product
    #   "insufficient_data" — tenant has contributed but fewer than 5 peers exist
    no_data_reason: str | None
    percentile_position: int | None
    position_label: str | None
    market_median_per_seat: Decimal | None
    tenant_per_seat_cost: Decimal | None
    contributor_count: int
    time_period: str | None
    pricing_model: str | None
    license_structure: str | None
