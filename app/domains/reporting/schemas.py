"""Pydantic v2 schemas for dashboards, executive summary, and report export."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.shared.enums import ReportFormat, ReportStatus, ReportType


# ─── Overview Dashboard ──────────────────────────────────────────────────────


class SpendByVendorItem(BaseModel):
    vendor_id: UUID | None = None
    vendor_name: str
    total_annual_cost: Decimal
    subscription_count: int


class SpendByBUItem(BaseModel):
    business_unit_id: UUID
    unit_name: str
    total_annual_cost: Decimal


class SpendByCategoryItem(BaseModel):
    category_name: str
    total_annual_cost: Decimal
    subscription_count: int


class SubscriptionCountByStatus(BaseModel):
    status: str
    count: int


class DashboardOverviewRead(BaseModel):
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


class ExpiryByMonthItem(BaseModel):
    month: str
    contract_count: int
    total_value_at_risk: Decimal


class RiskCategoryCount(BaseModel):
    risk_level: str
    count: int


class DashboardRenewalsRead(BaseModel):
    expiring_by_month: list[ExpiryByMonthItem]
    risk_category_counts: list[RiskCategoryCount]
    notice_deadlines_30d: int
    notice_deadlines_60d: int
    notice_deadlines_90d: int
    auto_renewing_requiring_action: int
    reporting_currency: str  # NEW-13 fix: currency context for value_at_risk


# ─── Usage Dashboard ─────────────────────────────────────────────────────────


class UtilisationByVendorItem(BaseModel):
    vendor_name: str
    avg_utilisation_pct: Decimal
    subscription_count: int


class UtilisationByBUItem(BaseModel):
    unit_name: str
    avg_utilisation_pct: Decimal
    subscription_count: int


class DashboardUsageRead(BaseModel):
    overall_utilisation_rate: Decimal
    under_utilised_count: int
    under_utilised_waste_cost: Decimal
    dormant_count: int
    dormant_cost: Decimal
    utilisation_by_vendor: list[UtilisationByVendorItem]
    utilisation_by_bu: list[UtilisationByBUItem]
    reporting_currency: str  # NEW-12 fix: currency context for cost values


# ─── Costs Dashboard ─────────────────────────────────────────────────────────


class QuarterlySpendItem(BaseModel):
    quarter: str
    total_spend: Decimal


class VendorSpendTrendItem(BaseModel):
    vendor_name: str
    quarterly_spend: list[QuarterlySpendItem]


class VendorAvgSeatCostItem(BaseModel):
    vendor_name: str
    avg_cost_per_seat: Decimal


class CostEscalationItem(BaseModel):
    quarter: str
    avg_change_pct: Decimal


class FxImpactSummary(BaseModel):
    total_original_cost: Decimal
    total_normalised_cost: Decimal
    fx_impact_amount: Decimal


class DashboardCostsRead(BaseModel):
    total_spend_trend: list[QuarterlySpendItem]
    spend_by_vendor_trend: list[VendorSpendTrendItem]
    avg_cost_per_seat_by_vendor: list[VendorAvgSeatCostItem]
    cost_escalation_trends: list[CostEscalationItem]
    fx_impact: FxImpactSummary
    reporting_currency: str


# ─── Optimisation Dashboard ──────────────────────────────────────────────────


class SavingsByTypeItem(BaseModel):
    saving_type: str
    amount_low: Decimal
    amount_high: Decimal


class IndustryBenchmark(BaseModel):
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


class DashboardOptimisationRead(BaseModel):
    total_identified_savings_low: Decimal
    total_identified_savings_high: Decimal
    savings_by_type: list[SavingsByTypeItem]
    active_scenario_count: int
    scenarios_by_status: dict[str, int]
    optimisation_opportunity_pct: Decimal
    industry_benchmarks: list[IndustryBenchmark] = [b.model_copy() for b in INDUSTRY_BENCHMARKS]


# ─── Executive Summary ───────────────────────────────────────────────────────


class ExecutiveSummaryRead(BaseModel):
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


# ─── Report Export ───────────────────────────────────────────────────────────


class ReportExportRequest(BaseModel):
    report_type: ReportType
    format: ReportFormat


class ReportExportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    export_id: UUID
    report_type: ReportType
    report_format: ReportFormat
    status: ReportStatus
    download_url: str | None
    file_size_bytes: int | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None
