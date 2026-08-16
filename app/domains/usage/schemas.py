"""Pydantic v2 schemas for UsageRecord, UsageMetric and utilisation analysis."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.shared.schemas import ApiResponseModel, ReadBaseModel

from typing import Literal

from app.shared.enums import (
    ConfidenceLevel,
    DataSource,
    PeriodType,
    UsageType,
    UtilisationMethod,
)


# ─── UsageRecord ────────────────────────────────────────────────────────────


class UsageRecordCreate(BaseModel):
    subscription_id: UUID
    period_start: date
    period_end: date
    usage_type: UsageType
    usage_value: Decimal = Field(..., ge=Decimal("0"))
    licensed_capacity: Decimal | None = Field(None, ge=Decimal("0"))
    data_source: DataSource
    confidence_level: ConfidenceLevel = ConfidenceLevel.MEDIUM
    confidence_reason: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.period_end <= self.period_start:
            raise ValueError("period_end must be after period_start")
        return self


class UsageRecordRead(ReadBaseModel):
    usage_record_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    period_start: date
    period_end: date
    usage_type: UsageType
    usage_value: Decimal
    licensed_capacity: Decimal | None
    utilisation_pct: Decimal | None
    data_source: DataSource
    confidence_level: ConfidenceLevel
    confidence_reason: str | None
    notes: str | None
    created_at: datetime


# ─── Utilisation Summary ────────────────────────────────────────────────────


class UtilisationSummaryRead(ReadBaseModel):
    subscription_id: UUID
    product_name: str
    vendor_id: UUID | None = None
    vendor_name: str
    business_unit_name: str
    annual_cost: Decimal | None
    utilisation_method: UtilisationMethod
    utilisation_pct: Decimal | None
    confidence_level: ConfidenceLevel
    confidence_reason: str | None
    licensed_seats: int | None
    actual_users: int | None
    latest_usage_date: datetime | None
    is_stale: bool
    pricing_model: str | None = None
    license_structure: str | None = None
    delivery_method: list[str] | None = None
    product_criticality: str | None = None
    embeddedness_label: str | None = None  # HIGH | MEDIUM | LOW from tenant_subscription_embeddedness
    # Phase 5: Attestation source label for frontend display
    data_source_label: str | None = None  # "Attestation Survey" | "System Tracked" | "Manual Entry" | None
    # Gap 7: user-perceived criticality from attestation responses
    user_criticality: str | None = None
    criticality_divergence: bool = False


# ─── Under-Utilised ────────────────────────────────────────────────────────


class UnderUtilisedRead(ReadBaseModel):
    subscription_id: UUID
    product_name: str
    vendor_id: UUID | None = None
    vendor_name: str
    vendor_logo_url: str | None = None
    business_unit_name: str
    annual_cost: Decimal
    utilisation_pct: Decimal
    waste_cost: Decimal
    confidence_level: ConfidenceLevel
    confidence_reason: str | None
    licensed_seats: int | None
    actual_users: int | None
    delivery_method: list[str] | None = None
    product_criticality: str | None = None
    embeddedness_label: str | None = None  # HIGH | MEDIUM | LOW from tenant_subscription_embeddedness
    contract_reference: str | None = None
    pricing_model: str | None = None
    license_structure: str | None = None
    vendor_switching_difficulty: Decimal | None = None
    cancellation_friction_level: str | None = None  # LOW | MEDIUM | HIGH


# ─── Dormant Subscription ──────────────────────────────────────────────────


class DormantSubscriptionRead(ReadBaseModel):
    subscription_id: UUID
    product_name: str
    vendor_id: UUID | None = None
    vendor_name: str
    business_unit_name: str
    annual_cost: Decimal
    waste_cost: Decimal  # 100% waste for dormant subscriptions
    months_dormant: int
    last_usage_date: date | None
    licensed_seats: int | None
    pricing_model: str | None = None
    license_structure: str | None = None
    delivery_method: list[str] | None = None
    product_criticality: str | None = None
    embeddedness_label: str | None = None  # HIGH | MEDIUM | LOW from tenant_subscription_embeddedness


# ─── MoM Usage Decline ───────────────────────────────────────────────────


class UsageDeclineAlertRead(ApiResponseModel):
    subscription_id: UUID
    product_name: str
    vendor_name: str
    business_unit_name: str
    current_period_end: date
    current_usage_value: Decimal
    prior_period_end: date
    prior_usage_value: Decimal
    decline_pct: Decimal
    threshold_pct: int
    pricing_model: str | None = None
    license_structure: str | None = None
    delivery_method: list[str] | None = None
    product_criticality: str | None = None
    embeddedness_label: str | None = None  # HIGH | MEDIUM | LOW from tenant_subscription_embeddedness


# ─── UsageMetric ────────────────────────────────────────────────────────────


# ─── KPI Comparison (QoQ) ───────────────────────────────────────────────────


class KpiComparisonRead(ApiResponseModel):
    current_avg_util_pct: Decimal | None
    current_under_utilised_count: int
    current_dormant_count: int
    current_estimated_waste: Decimal
    prior_avg_util_pct: Decimal | None
    prior_under_utilised_count: int
    prior_dormant_count: int
    prior_estimated_waste: Decimal
    avg_util_delta_pct: Decimal | None
    under_utilised_delta: int
    dormant_delta: int
    waste_delta: Decimal
    reporting_currency: str
    data_as_of_date: date | None
    active_subscription_count: int


# ─── Usage Insight Cards ────────────────────────────────────────────────────


class UsageInsightCard(ApiResponseModel):
    insight_type: str  # dormant_alert | under_utilised_opportunity | well_utilised | decline_alert
    severity: str  # danger | warning | success | info
    title: str
    body: str
    action_label: str | None = None
    action_url: str | None = None
    subscription_id: str | None = None


# ─── UsageMetric ────────────────────────────────────────────────────────────


class UsageMetricCreate(BaseModel):
    subscription_id: UUID
    user_assignment_id: UUID | None = None
    metric_type: UsageType
    period_type: PeriodType
    period_date: date
    metric_value: Decimal = Field(..., ge=Decimal("0"))
    breakdown_dimension: str | None = Field(None, max_length=100)
    breakdown_value: str | None = Field(None, max_length=255)
    data_source: DataSource
    confidence_level: ConfidenceLevel = ConfidenceLevel.MEDIUM
    confidence_reason: str | None = None


class UsageMetricUpdate(BaseModel):
    metric_value: Decimal | None = Field(None, ge=Decimal("0"))
    breakdown_dimension: str | None = Field(None, max_length=100)
    breakdown_value: str | None = Field(None, max_length=255)
    data_source: DataSource | None = None
    confidence_level: ConfidenceLevel | None = None
    confidence_reason: str | None = None


class UsageMetricRead(ReadBaseModel):
    metric_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    product_name: str | None
    user_assignment_id: UUID | None
    user_name: str | None
    metric_type: UsageType
    period_type: PeriodType
    period_date: date
    metric_value: Decimal
    breakdown_dimension: str | None
    breakdown_value: str | None
    data_source: DataSource
    confidence_level: ConfidenceLevel
    confidence_reason: str | None
    created_at: datetime
    updated_at: datetime
