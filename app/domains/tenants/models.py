"""Tenant, BusinessUnit, UserAccount, Role, TenantConfiguration models."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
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
from app.shared.models import (
    SoftDeleteMixin,
    TenantScopedMixin,
    TimestampMixin,
    new_uuid,
)


class Tenant(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "tenants"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    tenant_name: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False,
    )
    display_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    industry_sector: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    reporting_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="USD",
    )
    timezone: Mapped[str] = mapped_column(
        String(50), nullable=False, default="UTC",
    )
    subscription_tier: Mapped[SubscriptionTier] = mapped_column(
        nullable=False,
    )
    max_users: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    max_tracked_subscriptions: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    onboarding_status: Mapped[OnboardingStatus] = mapped_column(
        nullable=False,
    )
    contract_start_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    contract_end_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    billing_email: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    data_retention_months: Mapped[int] = mapped_column(
        Integer, nullable=False, default=36,
    )

    # Relationships
    business_units: Mapped[list["BusinessUnit"]] = relationship(
        back_populates="tenant", lazy="selectin",
    )
    users: Mapped[list["UserAccount"]] = relationship(
        back_populates="tenant",
        foreign_keys="UserAccount.tenant_id",
        lazy="selectin",
    )
    configuration: Mapped["TenantConfiguration | None"] = relationship(
        back_populates="tenant", uselist=False, lazy="selectin",
    )


class BusinessUnit(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "business_units"

    business_unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    parent_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("business_units.business_unit_id"),
        nullable=True,
    )
    unit_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    unit_code: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )
    unit_type: Mapped[BusinessUnitType] = mapped_column(
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    tenant: Mapped["Tenant"] = relationship(
        back_populates="business_units",
        lazy="selectin",
    )
    parent: Mapped["BusinessUnit | None"] = relationship(
        remote_side="BusinessUnit.business_unit_id",
        lazy="selectin",
    )


class Role(Base):
    __tablename__ = "roles"

    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    role_name: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False,
    )
    role_description: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    is_system_role: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )


class UserAccount(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "user_accounts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    email: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    full_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    job_title: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    office_location: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("roles.role_id"), nullable=False,
    )
    assigned_business_units: Mapped[list[uuid.UUID] | None] = mapped_column(
        ARRAY(Uuid), nullable=True,
    )
    password_hash: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    tenant: Mapped["Tenant"] = relationship(
        back_populates="users",
        foreign_keys="[UserAccount.tenant_id]",
        lazy="selectin",
    )
    role: Mapped["Role"] = relationship(lazy="selectin")


class TenantConfiguration(TimestampMixin, Base):
    """Per-tenant configurable parameters (Section 4.3 of spec)."""

    __tablename__ = "tenant_configurations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("tenants.tenant_id"),
        primary_key=True,
    )

    # Renewal management (R-REN-01)
    renewal_window_days: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), nullable=False, default=[90, 60, 30],
    )
    notice_deadline_alert_days: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), nullable=False, default=[30, 14, 7, 0],
    )
    alert_channel: Mapped[AlertChannel] = mapped_column(
        nullable=False, default=AlertChannel.IN_APP,
    )
    alert_assignee_strategy: Mapped[AlertAssigneeStrategy] = mapped_column(
        nullable=False, default=AlertAssigneeStrategy.CONTRACT_OWNER,
    )

    # Usage thresholds (R-USG-02)
    under_utilised_threshold_pct: Mapped[int] = mapped_column(
        Integer, nullable=False, default=40,
    )
    dormant_threshold_months: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3,
    )
    usage_decline_alert_pct: Mapped[int] = mapped_column(
        Integer, nullable=False, default=25,
    )

    # Overlap detection (R-OVL-01, R-OVL-02)
    overlap_commodity_weight: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.45"),
    )
    overlap_market_weight: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.30"),
    )
    overlap_datatype_weight: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.25"),
    )
    overlap_critical_threshold: Mapped[int] = mapped_column(
        Integer, nullable=False, default=75,
    )
    overlap_high_threshold: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60,
    )
    overlap_high_cost_threshold: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("100000.00"),
    )

    overlap_critical_cost_threshold: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("50000.00"),
    )
    overlap_medium_threshold: Mapped[int] = mapped_column(
        Integer, nullable=False, default=40,
    )

    # Renewal risk score weights (R-REN-03)
    risk_weight_value: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.25"),
    )
    risk_weight_urgency: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.25"),
    )
    risk_weight_notice: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.20"),
    )
    risk_weight_dependency: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.15"),
    )
    risk_weight_alternative: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.15"),
    )

    # Cost analysis (R-CST-03)
    volume_discount_impact_factor: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.85"),
    )
    annual_savings_goal: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 2), nullable=True, default=None,
    )

    # Notifications (R-NOT-03)
    escalation_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=7,
    )
    # Survey / attestation notification channel — controls how campaign
    # invitations and reminders are delivered. Default: IN_APP only.
    survey_notification_channel: Mapped[str] = mapped_column(
        String(10), default="IN_APP", server_default="IN_APP",
    )

    # TCO heuristic rates (tenant-configurable, industry-validated defaults)
    # Retraining cost = switchover_cost * tco_retraining_pct (Prosci range: 10–40%)
    # Expansion premium = target_sub.annual_cost * tco_expansion_premium_pct (Forrester range: 15–20%)
    tco_retraining_pct: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), nullable=False, default=Decimal("0.100"), server_default="0.100",
    )
    tco_expansion_premium_pct: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), nullable=False, default=Decimal("0.150"), server_default="0.150",
    )

    # CPI assumption for escalation forecasting (configurable per tenant)
    cpi_estimate_pct: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), nullable=False, default=Decimal("2.50"), server_default="2.50",
    )

    # Cost & FX (R-CST-01)
    fx_rate_source: Mapped[FxRateSource] = mapped_column(
        nullable=False, default=FxRateSource.SYSTEM,
    )
    cost_visibility_executive: Mapped[CostVisibilityLevel] = mapped_column(
        nullable=False, default=CostVisibilityLevel.SUMMARY_ONLY,
    )

    # Ingestion (R-ING-04)
    data_ingestion_default_mode: Mapped[IngestionMode] = mapped_column(
        nullable=False, default=IngestionMode.APPEND,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    tenant: Mapped["Tenant"] = relationship(
        back_populates="configuration",
        lazy="selectin",
    )
