"""Pydantic v2 schemas for UsageRecord and utilisation analysis."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.shared.enums import (
    ConfidenceLevel,
    DataSource,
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
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.period_end <= self.period_start:
            raise ValueError("period_end must be after period_start")
        return self


class UsageRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
    notes: str | None
    created_at: datetime


# ─── Utilisation Summary ────────────────────────────────────────────────────


class UtilisationSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    subscription_id: UUID
    product_name: str
    vendor_name: str
    business_unit_name: str
    annual_cost: Decimal
    utilisation_method: UtilisationMethod
    utilisation_pct: Decimal | None
    confidence_level: ConfidenceLevel
    licensed_seats: int | None
    actual_users: int | None
    latest_usage_date: datetime | None
    is_stale: bool


# ─── Under-Utilised ────────────────────────────────────────────────────────


class UnderUtilisedRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    subscription_id: UUID
    product_name: str
    vendor_name: str
    business_unit_name: str
    annual_cost: Decimal
    utilisation_pct: Decimal
    waste_cost: Decimal
    confidence_level: ConfidenceLevel
    licensed_seats: int | None
    actual_users: int | None


# ─── Dormant Subscription ──────────────────────────────────────────────────


class DormantSubscriptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    subscription_id: UUID
    product_name: str
    vendor_name: str
    business_unit_name: str
    annual_cost: Decimal
    waste_cost: Decimal  # 100% waste for dormant subscriptions
    months_dormant: int
    last_usage_date: date | None
    licensed_seats: int | None


# ─── MoM Usage Decline ───────────────────────────────────────────────────


class UsageDeclineAlertRead(BaseModel):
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
