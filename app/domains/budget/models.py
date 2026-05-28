"""BudgetAllocation and SpendForecast models — Phase 6."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text as sa_text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.enums import BudgetStatus, ConfidenceLevel, ForecastBasis
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow


class BudgetAllocation(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    """Annual budget allocation — optionally scoped to a business unit and/or
    a specific pricing_model + license_structure combination.

    A null business_unit_id represents a company-wide budget.
    Null pricing_model + license_structure represents a total/undifferentiated budget.

    Four partial unique indexes replace the original two (migration p123):
      base cases   (PM IS NULL AND LS IS NULL) — one per tenant+year+(BU?)
      segmented    (PM IS NOT NULL AND LS IS NOT NULL) — one per tenant+year+(BU?)+PM+LS
    Managed via raw DDL in p123 because they mix column refs with IS NULL predicates
    on the new columns; autogenerate cannot reproduce them correctly.
    """

    __tablename__ = "budget_allocations"
    __table_args__ = (
        Index(
            "uq_budget_alloc_company_wide_base",
            "tenant_id",
            "fiscal_year",
            unique=True,
            postgresql_where=sa_text(
                "business_unit_id IS NULL AND pricing_model IS NULL AND license_structure IS NULL AND deleted_at IS NULL"
            ),
        ),
        Index(
            "uq_budget_alloc_bu_base",
            "tenant_id",
            "fiscal_year",
            "business_unit_id",
            unique=True,
            postgresql_where=sa_text(
                "business_unit_id IS NOT NULL AND pricing_model IS NULL AND license_structure IS NULL AND deleted_at IS NULL"
            ),
        ),
        Index(
            "uq_budget_alloc_company_wide_segmented",
            "tenant_id",
            "fiscal_year",
            "pricing_model",
            "license_structure",
            unique=True,
            postgresql_where=sa_text(
                "business_unit_id IS NULL AND pricing_model IS NOT NULL AND license_structure IS NOT NULL AND deleted_at IS NULL"
            ),
        ),
        Index(
            "uq_budget_alloc_bu_segmented",
            "tenant_id",
            "fiscal_year",
            "business_unit_id",
            "pricing_model",
            "license_structure",
            unique=True,
            postgresql_where=sa_text(
                "business_unit_id IS NOT NULL AND pricing_model IS NOT NULL AND license_structure IS NOT NULL AND deleted_at IS NULL"
            ),
        ),
    )

    budget_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    fiscal_year: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True,
    )
    business_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("business_units.business_unit_id"), nullable=True, index=True,
    )
    budget_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    # p123: optional pricing model / license structure scoping for segmented budget lines
    pricing_model: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("taxonomy_pricing_models.code", ondelete="RESTRICT"), nullable=True,
    )
    license_structure: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("taxonomy_license_structures.code", ondelete="RESTRICT"), nullable=True,
    )
    budget_status: Mapped[BudgetStatus] = mapped_column(
        nullable=False, default=BudgetStatus.DRAFT,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )



class SpendForecast(SoftDeleteMixin, TimestampMixin, TenantScopedMixin, Base):
    """Per-subscription spend forecast for a fiscal year.

    Computed from contract escalation terms or estimated manually.
    One record per (tenant_id, subscription_id, fiscal_year).
    """

    __tablename__ = "spend_forecasts"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "subscription_id",
            "fiscal_year",
            name="uq_spend_forecast_tenant_sub_year",
        ),
    )

    forecast_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False, index=True,
    )
    fiscal_year: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True,
    )
    forecast_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    forecast_basis: Mapped[ForecastBasis] = mapped_column(
        nullable=False, default=ForecastBasis.ESTIMATED,
    )
    confidence: Mapped[ConfidenceLevel] = mapped_column(
        nullable=False, default=ConfidenceLevel.MEDIUM,
    )
    # p123: snapshot of effective pricing_model/license_structure at compute time
    # (subscription override ?? product default) — SET NULL if the taxonomy code is deleted
    pricing_model: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("taxonomy_pricing_models.code", ondelete="SET NULL"), nullable=True,
    )
    license_structure: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("taxonomy_license_structures.code", ondelete="SET NULL"), nullable=True,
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

