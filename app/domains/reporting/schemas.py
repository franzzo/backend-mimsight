"""Pydantic v2 schemas for dashboards, executive summary, and report export."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel

from app.shared.enums import ReportFormat, ReportStatus, ReportType
from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── Overview Dashboard ──────────────────────────────────────────────────────


class SpendByVendorItem(ApiResponseModel):
    vendor_id: UUID | None = None
    vendor_name: str
    logo_url: str | None = None
    total_annual_cost: Decimal
    subscription_count: int


class DataTypeBreakdownItem(ApiResponseModel):
    data_type: str
    annual_cost: Decimal


class SpendByBUItem(ApiResponseModel):
    business_unit_id: UUID
    unit_name: str
    total_annual_cost: Decimal
    data_type_breakdown: list[DataTypeBreakdownItem] = []


class SpendByCategoryItem(ApiResponseModel):
    category_name: str
    total_annual_cost: Decimal
    subscription_count: int
    data_type_breakdown: list[DataTypeBreakdownItem] = []


class SubscriptionCountByStatus(ApiResponseModel):
    status: str
    count: int


class DashboardOverviewRead(ApiResponseModel):
    total_active_subscriptions: int
    total_annual_spend: Decimal
    reporting_currency: str
    vendor_count: int
    spend_by_vendor: list[SpendByVendorItem]
    spend_by_business_unit: list[SpendByBUItem]
    spend_by_commodity_category: list[SpendByCategoryItem]
    subscription_count_by_status: list[SubscriptionCountByStatus]
    average_cost_per_subscription: Decimal


# ─── Renewals Dashboard ──────────────────────────────────────────────────────


class ExpiryByMonthItem(ApiResponseModel):
    month: str
    contract_count: int
    total_value_at_risk: Decimal


class RiskCategoryCount(ApiResponseModel):
    risk_level: str
    count: int


class DashboardRenewalsRead(ApiResponseModel):
    expiring_by_month: list[ExpiryByMonthItem]
    risk_category_counts: list[RiskCategoryCount]
    notice_deadlines_30d: int
    notice_deadlines_60d: int
    notice_deadlines_90d: int
    auto_renewing_requiring_action: int
    reporting_currency: str  # NEW-13 fix: currency context for value_at_risk


# ─── Usage Dashboard ─────────────────────────────────────────────────────────


class UtilisationByVendorItem(ApiResponseModel):
    vendor_name: str
    avg_utilisation_pct: Decimal
    subscription_count: int


class UtilisationByBUItem(ApiResponseModel):
    unit_name: str
    avg_utilisation_pct: Decimal
    subscription_count: int


class DashboardUsageRead(ApiResponseModel):
    overall_utilisation_rate: Decimal
    under_utilised_count: int
    under_utilised_waste_cost: Decimal
    dormant_count: int
    dormant_cost: Decimal
    utilisation_by_vendor: list[UtilisationByVendorItem]
    utilisation_by_bu: list[UtilisationByBUItem]
    reporting_currency: str  # NEW-12 fix: currency context for cost values


# ─── Costs Dashboard ─────────────────────────────────────────────────────────


class QuarterlySpendItem(ApiResponseModel):
    quarter: str
    total_spend: Decimal


class MonthlySpendItem(ApiResponseModel):
    month: str
    total_spend: Decimal
    budget: Decimal | None = None


class VendorSpendTrendItem(ApiResponseModel):
    vendor_name: str
    quarterly_spend: list[QuarterlySpendItem]


class VendorAvgSeatCostItem(ApiResponseModel):
    vendor_name: str
    avg_cost_per_seat: Decimal


class CostEscalationItem(ApiResponseModel):
    quarter: str
    avg_change_pct: Decimal


class FxImpactSummary(ApiResponseModel):
    total_original_cost: Decimal
    total_normalised_cost: Decimal
    fx_impact_amount: Decimal


class DashboardCostsRead(ApiResponseModel):
    total_spend_trend: list[MonthlySpendItem]
    spend_by_vendor_trend: list[VendorSpendTrendItem]
    avg_cost_per_seat_by_vendor: list[VendorAvgSeatCostItem]
    cost_escalation_trends: list[CostEscalationItem]
    fx_impact: FxImpactSummary
    reporting_currency: str


# ─── Optimisation Dashboard ──────────────────────────────────────────────────


class SavingsByTypeItem(ApiResponseModel):
    saving_type: str
    amount_low: Decimal
    amount_high: Decimal


class IndustryBenchmark(ApiResponseModel):
    """R-CST-05: Industry benchmark context for optimisation opportunity %."""
    range_label: str
    range_min_pct: Decimal
    range_max_pct: Decimal | None
    description: str


INDUSTRY_BENCHMARKS = [
    IndustryBenchmark(
        range_label="5-10%",
        range_min_pct=Decimal("5"),
        range_max_pct=Decimal("10"),
        description="Typical for well-managed portfolios",
    ),
    IndustryBenchmark(
        range_label="10-20%",
        range_min_pct=Decimal("10"),
        range_max_pct=Decimal("20"),
        description="Common for organisations that haven't rationalised recently",
    ),
    IndustryBenchmark(
        range_label="20%+",
        range_min_pct=Decimal("20"),
        range_max_pct=None,
        description="Significant optimisation opportunity — likely fragmented procurement history",
    ),
]


class DashboardOptimisationRead(ApiResponseModel):
    reporting_currency: str
    total_identified_savings_low: Decimal
    total_identified_savings_high: Decimal
    savings_by_type: list[SavingsByTypeItem]
    active_scenario_count: int
    scenarios_by_status: dict[str, int]
    optimisation_opportunity_pct: Decimal
    industry_benchmarks: list[IndustryBenchmark] = [b.model_copy() for b in INDUSTRY_BENCHMARKS]


# ─── Executive Summary ───────────────────────────────────────────────────────


class ExecutiveSummaryRead(ApiResponseModel):
    total_annual_spend: Decimal
    reporting_currency: str
    vendor_count: int
    active_subscription_count: int
    renewal_risk_value: Decimal
    contracts_expiring_90d: int
    optimisation_opportunity_pct: Decimal
    total_potential_savings_low: Decimal
    total_potential_savings_high: Decimal
    top_vendor_spend: list[SpendByVendorItem]


# ─── Dashboard Filter Parameters ─────────────────────────────────────────────


class DashboardFilters(BaseModel):
    """Dashboard filter parameters flowing from router → service → repository.

    All fields are optional.  An empty (all-None) instance is equivalent to
    "no filters": the dashboard returns the full tenant/BU-scoped dataset.

    Semantics
    ---------
    business_unit_id  Narrows the effective BU scope to a single BU (always
                      intersected with the caller's assigned-BU access scope).
    vendor_id         Restricts all subscription aggregates to one vendor.
    market_sector     Restricts to subscriptions whose product.market_sector
                      matches this taxonomy code.
    office_location   Resolved server-side to the BU IDs of users located at
                      that office, then intersected with the caller's BU scope.
    renewal_year      Calendar year filter applied to contract end-dates
                      (renewals) and cost-history period starts (costs).
    quarter           "Q1"–"Q4" filter applied alongside renewal_year on the
                      same date columns.
    search            Case-insensitive vendor name ILIKE filter.
    """

    business_unit_id: UUID | None = None
    vendor_id: UUID | None = None
    market_sector: str | None = None
    office_location: str | None = None
    renewal_year: int | None = None
    quarter: str | None = None   # "Q1" | "Q2" | "Q3" | "Q4"
    search: str | None = None
    pricing_model: str | None = None
    license_structure: str | None = None

    @property
    def has_filters(self) -> bool:
        return any(v is not None for v in (
            self.business_unit_id, self.vendor_id, self.market_sector,
            self.office_location, self.renewal_year, self.quarter, self.search,
            self.pricing_model, self.license_structure,
        ))


# ─── Report Types ────────────────────────────────────────────────────────────


class ReportTypeOption(ApiResponseModel):
    value: str
    label: str


# ─── Report Export ───────────────────────────────────────────────────────────


class ReportExportRequest(BaseModel):
    report_type: ReportType
    format: ReportFormat


class ReportExportRead(ReadBaseModel):
    export_id: UUID
    report_type: ReportType
    report_format: ReportFormat
    status: ReportStatus
    download_url: str | None
    file_size_bytes: int | None
    error_message: str | None
    created_at: datetime


# ─── Admin: Job Health ────────────────────────────────────────────────────────


class JobRunRead(ApiResponseModel):
    run_id: str
    job_key: str
    task_name: str
    tenant_id: str | None = None
    status: str
    attempt: int
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_msg: str | None = None
    duration_seconds: float | None = None


class JobTaskSummary(ApiResponseModel):
    task_name: str
    last_run_at: datetime | None = None
    last_status: str | None = None
    last_error_msg: str | None = None
    last_duration_seconds: float | None = None
    total_runs_24h: int
    failed_runs_24h: int


class JobHealthResponse(ApiResponseModel):
    task_summaries: list[JobTaskSummary]
    recent_runs: list[JobRunRead]
