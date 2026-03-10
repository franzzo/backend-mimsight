"""Pydantic v2 schemas for BudgetAllocation and SpendForecast."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.shared.enums import BudgetStatus, ConfidenceLevel, ForecastBasis
from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── BudgetAllocation ────────────────────────────────────────────────────────


class BudgetAllocationCreate(BaseModel):
    fiscal_year: int = Field(..., ge=2000, le=2100)
    business_unit_id: UUID | None = None
    budget_amount: Decimal = Field(..., ge=Decimal("0"))
    currency_code: str = Field(..., min_length=3, max_length=3)
    budget_status: BudgetStatus = BudgetStatus.DRAFT
    notes: str | None = None


class BudgetAllocationUpdate(BaseModel):
    budget_amount: Decimal | None = Field(None, ge=Decimal("0"))
    currency_code: str | None = Field(None, min_length=3, max_length=3)
    budget_status: BudgetStatus | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    notes: str | None = None


class BudgetAllocationRead(ReadBaseModel):
    budget_id: UUID
    tenant_id: UUID
    fiscal_year: int
    business_unit_id: UUID | None
    business_unit_name: str | None
    budget_amount: Decimal
    currency_code: str
    budget_status: BudgetStatus
    approved_by: UUID | None
    approved_by_name: str | None
    approved_at: datetime | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── SpendForecast ────────────────────────────────────────────────────────────


class SpendForecastRead(ReadBaseModel):
    forecast_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    product_name: str | None
    vendor_id: UUID | None = None
    vendor_name: str | None
    business_unit_name: str | None
    fiscal_year: int
    forecast_amount: Decimal
    currency_code: str
    forecast_basis: ForecastBasis
    confidence: ConfidenceLevel
    computed_at: datetime
    created_at: datetime
    updated_at: datetime
    # Uplift band calibration (enriched by service layer, not ORM)
    vendor_annual_uplift_low: Decimal | None = None
    vendor_annual_uplift_high: Decimal | None = None
    projected_annual_increase_pct: float | None = None
    uplift_deviation_warning: str | None = None


# ─── Budget vs. Actual Analytics ─────────────────────────────────────────────


class BudgetVsActualRead(ApiResponseModel):
    """Budget vs. committed spend for a fiscal year."""

    fiscal_year: int
    reporting_currency: str
    total_budget: float
    total_committed: float
    total_forecast: float
    headroom: float
    variance_pct: float
    is_over_budget: bool


class BudgetVarianceByBuRead(ApiResponseModel):
    """Variance per business unit."""

    business_unit_id: str | None
    business_unit_name: str
    budget_amount: float
    actual_spend: float
    forecast_spend: float
    variance: float
    variance_pct: float
    status: str  # "under", "on_track", "over"


class BudgetSummaryRead(ApiResponseModel):
    """Aggregated budget summary with per-BU breakdown."""

    fiscal_year: int
    reporting_currency: str
    total_budget: float
    total_committed: float
    total_forecast: float
    headroom: float
    variance_pct: float
    is_over_budget: bool
    by_business_unit: list[BudgetVarianceByBuRead]


class ChargebackLineRead(ApiResponseModel):
    """Spend allocated to a cost centre for finance reporting."""

    business_unit_id: str | None
    business_unit_name: str
    subscription_count: int
    total_annual_spend: float
    reporting_currency: str
    pct_of_total: float
