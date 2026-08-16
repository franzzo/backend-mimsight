"""Pydantic v2 schemas for Cost Engine: FX rates, cost summaries, per-user metrics, optimisation."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.shared.enums import FxRateProviderSource
from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── FX Rate ───────────────────────────────────────────────────────────────


class FxRateCreate(BaseModel):
    from_currency: str = Field(..., min_length=3, max_length=3)
    to_currency: str = Field(..., min_length=3, max_length=3)
    rate: Decimal = Field(..., gt=Decimal("0"))
    effective_date: date
    effective_until: date | None = None
    source: FxRateProviderSource = FxRateProviderSource.BUDGET
    is_locked: bool = False


class FxRateRead(ReadBaseModel):
    fx_rate_id: UUID
    tenant_id: UUID
    from_currency: str
    to_currency: str
    rate: Decimal
    effective_date: date
    effective_until: date | None
    source: FxRateProviderSource
    is_locked: bool
    created_at: datetime


# ─── Spend Breakdown ───────────────────────────────────────────────────────


class SpendSummaryByVendor(ApiResponseModel):
    vendor_id: UUID
    vendor_name: str
    total_annual_cost: Decimal
    subscription_count: int
    normalised_cost: Decimal | None = None
    reporting_currency: str | None = None
    value_for_money_score: int | None = None
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None


class SpendSummaryByBU(ApiResponseModel):
    business_unit_id: UUID
    unit_name: str
    total_annual_cost: Decimal
    subscription_count: int


class SpendSummaryByPricingModel(ApiResponseModel):
    pricing_model: str
    total_annual_cost: Decimal
    subscription_count: int
    reporting_currency: str


class SpendSummaryByLicenseStructure(ApiResponseModel):
    license_structure: str
    total_annual_cost: Decimal
    subscription_count: int
    reporting_currency: str


class CostSummaryRead(ApiResponseModel):
    total_annual_spend: Decimal
    reporting_currency: str
    annual_savings_goal: Decimal | None = None
    fx_rate_source: str
    # Flat summary fields (frontend compatibility)
    vendor_count: int
    subscription_count: int
    average_cost_per_subscription: Decimal
    average_cost_per_vendor: Decimal
    average_cost_per_seat: Decimal | None = None
    optimisation_opportunity_pct: Decimal
    # YoY % change vs prior year (None when no history exists yet)
    yoy_total_spend_pct: Decimal | None = None   # +8.3 means +8.3%
    yoy_avg_per_vendor_pct: Decimal | None = None
    yoy_avg_per_seat_pct: Decimal | None = None
    # Detailed breakdowns (backend native format)
    vendor_breakdown: list[SpendSummaryByVendor]
    bu_breakdown: list[SpendSummaryByBU]
    pricing_model_breakdown: list[SpendSummaryByPricingModel] = []
    license_structure_breakdown: list[SpendSummaryByLicenseStructure] = []
    # R-CST-01: Track subscriptions that could not be normalised (missing FX rate)
    unconverted_count: int = 0
    unconverted_currencies: list[str] = []


# ─── Per-User Cost Metrics (R-CST-02) ─────────────────────────────────────


class PerUserCostRead(ApiResponseModel):
    subscription_id: UUID
    vendor_id: UUID | None = None
    product_name: str
    vendor_name: str
    business_unit_name: str
    annual_cost: Decimal
    currency_code: str
    licensed_seats: int
    actual_users: int | None
    cost_per_licensed_seat: Decimal
    cost_per_active_user: Decimal | None = None
    cost_premium_pct: Decimal | None = None
    premium_flag: str | None = None
    pricing_model: str | None = None
    license_structure: str | None = None


# ─── Normalised Cost (R-CST-01 per subscription) ──────────────────────────


class NormalisedCostRead(ApiResponseModel):
    subscription_id: UUID
    vendor_id: UUID | None = None
    product_name: str
    vendor_name: str
    business_unit_name: str
    original_cost: Decimal
    original_currency: str
    normalised_cost: Decimal
    reporting_currency: str
    fx_rate: Decimal
    pct_of_total: Decimal
    pricing_model: str | None = None
    license_structure: str | None = None
    payment_frequency: str | None = None
    # Annualised 1-year realised FX vol (STDDEV_POP of daily log-returns * sqrt(252)).
    # None when < 90 ECB history rows exist — frontend falls back to 5% stress scenario.
    fx_1y_vol: Decimal | None = None


# ─── Optimisation Opportunity (R-CST-05) ──────────────────────────────────


class DiscountBandAlert(ApiResponseModel):
    """Flags a vendor whose tenant discount is below the typical market band."""
    vendor_id: UUID
    vendor_name: str
    pricing_model: str | None = None
    actual_discount_pct: Decimal
    typical_discount_range_low: Decimal
    typical_discount_range_high: Decimal
    gap_pct: Decimal  # how far below the low end


class OptimisationOpportunityRead(ApiResponseModel):
    total_annual_spend: Decimal
    total_potential_savings: Decimal
    optimisation_opportunity_pct: Decimal
    seat_reduction_savings: Decimal
    consolidation_savings: Decimal
    dormant_subscription_savings: Decimal
    benchmark_category: str
    reporting_currency: str
    discount_band_alerts: list[DiscountBandAlert] = []
    # R-CST-01: Track subscriptions that could not be normalised (missing FX rate)
    unconverted_count: int = 0
    unconverted_currencies: list[str] = []


# ─── Cost Forecast (Phase 3) ─────────────────────────────────────────────


class SubscriptionForecastRead(ApiResponseModel):
    subscription_id: UUID
    vendor_id: UUID | None = None
    product_name: str
    vendor_name: str
    # Optional: None when the subscription's fee hasn't been itemized yet — there
    # is nothing to forecast forward from an unknown current cost.
    current_annual_cost: Decimal | None
    currency_code: str
    reporting_currency: str | None = None
    normalised_projected_cost: Decimal | None = None
    fx_rate: Decimal | None = None
    target_year: int
    projected_cost: Decimal | None
    escalation_rate_pct: Decimal | None
    escalation_type: str | None
    escalation_history: list[dict] = []
    notes: str | None = None
    vendor_typical_uplift_low: Decimal | None = None
    vendor_typical_uplift_high: Decimal | None = None
    pricing_model: str | None = None
    license_structure: str | None = None
    forecast_note: str | None = None


class ContractForecastRead(ApiResponseModel):
    contract_id: UUID
    vendor_id: UUID | None = None
    contract_reference: str | None
    vendor_name: str | None
    target_year: int
    current_total_cost: Decimal
    projected_total_cost: Decimal
    currency_code: str
    reporting_currency: str | None = None
    normalised_projected_total_cost: Decimal | None = None
    fx_rate: Decimal | None = None
    subscription_forecasts: list[SubscriptionForecastRead]


class TenantSpendForecastRead(ApiResponseModel):
    tenant_id: UUID
    fiscal_year: int
    current_total_spend: Decimal
    projected_total_spend: Decimal
    reporting_currency: str
    contract_forecasts: list[ContractForecastRead]


# ─── Escalation Benchmark (Phase 3) ──────────────────────────────────────


class EscalationComparisonItem(ApiResponseModel):
    contract_id: UUID
    contract_reference: str | None
    vendor_name: str | None
    escalation_type: str
    fixed_rate_pct: Decimal | None
    cpi_spread_pct: Decimal | None
    cap_pct: Decimal | None
    floor_pct: Decimal | None
    effective_rate_pct: Decimal | None


class EscalationComparisonRead(ApiResponseModel):
    items: list[EscalationComparisonItem]
    average_rate_pct: Decimal | None
    min_rate_pct: Decimal | None
    max_rate_pct: Decimal | None


class UncappedEscalationRead(ApiResponseModel):
    contract_id: UUID
    contract_reference: str | None
    vendor_name: str | None
    escalation_type: str
    fixed_rate_pct: Decimal | None
    cpi_spread_pct: Decimal | None
    risk_note: str
