"""Pydantic v2 schemas for Tenant, BusinessUnit, UserAccount, TenantConfiguration."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.shared.enums import (
    AlertAssigneeStrategy,
    AlertChannel,
    BusinessUnitType,
    CostVisibilityLevel,
    FxRateSource,
    IngestionMode,
    OnboardingStatus,
    SubscriptionTier,
)
from app.shared.schemas import ReadBaseModel


# ─── Tenant ──────────────────────────────────────────────────────────────────


class TenantCreate(BaseModel):
    tenant_name: str = Field(..., min_length=1, max_length=255)
    display_name: str = Field(..., min_length=1, max_length=255)
    industry_sector: str | None = Field(None, max_length=100)
    reporting_currency: str = Field(default="USD", min_length=3, max_length=3)
    timezone: str = Field(default="UTC", max_length=50)
    subscription_tier: SubscriptionTier
    max_users: int = Field(..., ge=1)
    max_tracked_subscriptions: int | None = Field(None, ge=1)
    onboarding_status: OnboardingStatus = OnboardingStatus.PROVISIONING
    contract_start_date: date
    contract_end_date: date
    billing_email: str | None = Field(None, max_length=255)
    data_retention_months: int = Field(default=36, ge=1)


class TenantUpdate(BaseModel):
    display_name: str | None = Field(None, min_length=1, max_length=255)
    timezone: str | None = Field(None, max_length=50)
    reporting_currency: str | None = Field(None, min_length=3, max_length=3)


class TenantAdminUpdate(BaseModel):
    """PLATFORM_ADMIN can update more fields."""

    display_name: str | None = Field(None, min_length=1, max_length=255)
    industry_sector: str | None = Field(None, max_length=100)
    reporting_currency: str | None = Field(None, min_length=3, max_length=3)
    timezone: str | None = Field(None, max_length=50)
    subscription_tier: SubscriptionTier | None = None
    max_users: int | None = Field(None, ge=1)
    max_tracked_subscriptions: int | None = Field(None, ge=1)
    onboarding_status: OnboardingStatus | None = None
    contract_start_date: date | None = None
    contract_end_date: date | None = None
    billing_email: str | None = Field(None, max_length=255)
    data_retention_months: int | None = Field(None, ge=1)


class TenantRead(ReadBaseModel):

    tenant_id: UUID
    tenant_name: str
    display_name: str
    industry_sector: str | None
    reporting_currency: str
    timezone: str
    subscription_tier: SubscriptionTier
    max_users: int
    max_tracked_subscriptions: int | None
    onboarding_status: OnboardingStatus
    contract_start_date: date
    contract_end_date: date
    billing_email: str | None
    data_retention_months: int
    created_at: datetime
    updated_at: datetime


# ─── TenantConfiguration ────────────────────────────────────────────────────


class TenantConfigurationUpdate(BaseModel):
    renewal_window_days: list[int] | None = None
    notice_deadline_alert_days: list[int] | None = None
    alert_channel: AlertChannel | None = None
    alert_assignee_strategy: AlertAssigneeStrategy | None = None
    under_utilised_threshold_pct: int | None = Field(None, ge=10, le=90)
    dormant_threshold_months: int | None = Field(None, ge=1, le=12)
    usage_decline_alert_pct: int | None = Field(None, ge=10, le=50)
    overlap_commodity_weight: Decimal | None = Field(None, ge=Decimal("0.1"), le=Decimal("0.8"))
    overlap_market_weight: Decimal | None = Field(None, ge=Decimal("0.1"), le=Decimal("0.8"))
    overlap_datatype_weight: Decimal | None = Field(None, ge=Decimal("0.1"), le=Decimal("0.8"))
    overlap_critical_threshold: int | None = Field(None, ge=1, le=100)
    overlap_high_threshold: int | None = Field(None, ge=1, le=100)
    overlap_high_cost_threshold: Decimal | None = Field(None, ge=Decimal("0"))
    escalation_days: int | None = Field(None, ge=3, le=30)
    survey_notification_channel: str | None = None

    @field_validator("survey_notification_channel")
    @classmethod
    def validate_survey_notification_channel(cls, v: str | None) -> str | None:
        if v is not None and v not in ("IN_APP", "EMAIL", "BOTH"):
            raise ValueError("Must be one of: IN_APP, EMAIL, BOTH")
        return v

    tco_retraining_pct: Decimal | None = Field(None, ge=Decimal("0.05"), le=Decimal("0.50"))
    tco_expansion_premium_pct: Decimal | None = Field(None, ge=Decimal("0.05"), le=Decimal("0.50"))
    cpi_estimate_pct: Decimal | None = Field(None, ge=Decimal("0.50"), le=Decimal("10.00"))
    fx_rate_source: FxRateSource | None = None
    cost_visibility_executive: CostVisibilityLevel | None = None
    data_ingestion_default_mode: IngestionMode | None = None
    annual_savings_goal: Decimal | None = None

    @model_validator(mode="after")
    def _validate_overlap_weights_sum(self):
        """Spec requires overlap weights must sum to 1.00.

        Only validate when at least one weight is provided. If a partial
        update supplies only some weights, the validator cannot check the
        sum (the remaining weights live in the DB). The service layer
        performs a runtime check after merging with existing config.
        """
        weights = [
            self.overlap_commodity_weight,
            self.overlap_market_weight,
            self.overlap_datatype_weight,
        ]
        provided = [w for w in weights if w is not None]
        if len(provided) == 3:
            total = sum(provided)
            if not (Decimal("0.99") <= total <= Decimal("1.01")):
                raise ValueError(
                    f"Overlap weights must sum to 1.00 (got {total})"
                )
        return self


class TenantConfigurationRead(ReadBaseModel):

    tenant_id: UUID
    renewal_window_days: list[int]
    notice_deadline_alert_days: list[int]
    alert_channel: AlertChannel
    alert_assignee_strategy: AlertAssigneeStrategy
    under_utilised_threshold_pct: int
    dormant_threshold_months: int
    usage_decline_alert_pct: int
    overlap_commodity_weight: Decimal
    overlap_market_weight: Decimal
    overlap_datatype_weight: Decimal
    overlap_critical_threshold: int
    overlap_high_threshold: int
    overlap_high_cost_threshold: Decimal
    escalation_days: int
    survey_notification_channel: str
    tco_retraining_pct: Decimal
    tco_expansion_premium_pct: Decimal
    cpi_estimate_pct: Decimal
    fx_rate_source: FxRateSource
    cost_visibility_executive: CostVisibilityLevel
    data_ingestion_default_mode: IngestionMode
    annual_savings_goal: Decimal | None = None
    created_at: datetime
    updated_at: datetime


# ─── Business Unit ──────────────────────────────────────────────────────────


class BusinessUnitCreate(BaseModel):
    unit_name: str = Field(..., min_length=1, max_length=255)
    unit_code: str | None = Field(None, max_length=50)
    unit_type: BusinessUnitType
    parent_unit_id: UUID | None = None


class BusinessUnitUpdate(BaseModel):
    unit_name: str | None = Field(None, min_length=1, max_length=255)
    unit_code: str | None = Field(None, max_length=50)
    unit_type: BusinessUnitType | None = None
    parent_unit_id: UUID | None = None
    is_active: bool | None = None


class BusinessUnitRead(ReadBaseModel):

    business_unit_id: UUID
    tenant_id: UUID
    parent_unit_id: UUID | None
    unit_name: str
    unit_code: str | None
    unit_type: BusinessUnitType
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BusinessUnitTree(BusinessUnitRead):
    children: list["BusinessUnitTree"] = []


class BusinessUnitDetailRead(BusinessUnitRead):
    """BusinessUnitRead with parent name and direct children for detail views."""

    parent_name: str | None = None
    children: list[BusinessUnitRead] = []


class BusinessUnitCostRollUp(BaseModel):
    """Aggregated cost roll-up for a business unit and its descendants."""

    business_unit_id: UUID
    unit_name: str
    direct_annual_cost: Decimal
    rollup_annual_cost: Decimal
    subscription_count: int
    rollup_subscription_count: int


# ─── Role ───────────────────────────────────────────────────────────────────


class RoleRead(ReadBaseModel):

    role_id: UUID
    role_name: str
    role_description: str | None
    is_system_role: bool


# ─── User ───────────────────────────────────────────────────────────────────


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=255)
    job_title: str | None = Field(None, max_length=255)
    office_location: str | None = Field(None, max_length=255)
    role_id: UUID
    assigned_business_units: list[UUID] | None = None
    password: str = Field(..., min_length=8, max_length=128)


class UserUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=255)
    job_title: str | None = Field(None, max_length=255)
    office_location: str | None = Field(None, max_length=255)
    role_id: UUID | None = None
    assigned_business_units: list[UUID] | None = None
    is_active: bool | None = None


class UserRead(ReadBaseModel):

    user_id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    job_title: str | None
    office_location: str | None
    role_id: UUID
    role_name: str | None = None
    assigned_business_units: list[UUID] | None
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime
