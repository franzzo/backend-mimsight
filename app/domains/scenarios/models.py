"""OptimisationScenario and ScenarioAction models."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    ActionStatus,
    ImplementationRisk,
    SavingsConfidence,
    ScenarioActionType,
    ScenarioStatus,
    ScenarioType,
)
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, new_uuid, utcnow


class OptimisationScenario(SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "optimisation_scenarios"

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    scenario_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    scenario_description: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    scenario_status: Mapped[ScenarioStatus] = mapped_column(
        nullable=False,
    )
    scenario_type: Mapped[ScenarioType] = mapped_column(
        nullable=False,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    current_annual_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    projected_annual_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    estimated_annual_savings: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    savings_confidence: Mapped[SavingsConfidence] = mapped_column(
        nullable=False, default=SavingsConfidence.INDICATIVE,
    )
    implementation_risk: Mapped[ImplementationRisk | None] = mapped_column(
        nullable=True,
    )
    implementation_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # p17: ERM §1.1 — monetary values must carry explicit currency_code
    currency_code: Mapped[str | None] = mapped_column(
        String(3), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow,
    )
    # p19: audit field (updated_by; created_by already present above)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    creator: Mapped["UserAccount | None"] = relationship(  # noqa: F821
        foreign_keys=[created_by], lazy="selectin",
    )
    actions: Mapped[list["ScenarioAction"]] = relationship(
        back_populates="scenario", lazy="selectin",
    )

    @hybrid_property
    def created_by_name(self) -> str | None:
        """Denormalized creator name for API responses."""
        return self.creator.full_name if self.creator else None


class ScenarioAction(SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "scenario_actions"

    action_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("optimisation_scenarios.scenario_id"),
        nullable=False,
        index=True,
    )
    action_type: Mapped[ScenarioActionType] = mapped_column(
        nullable=False,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False,
    )
    current_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    proposed_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    savings_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    current_seats: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    proposed_seats: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    substitute_product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=True,
    )
    coverage_gap_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    affected_users_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    affected_business_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("business_units.business_unit_id"), nullable=True,
    )
    action_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow,
    )
    # Phase 9A: implementation tracking & ROI verification
    action_status: Mapped[ActionStatus] = mapped_column(
        nullable=False, default=ActionStatus.PENDING,
    )
    implemented_date: Mapped[date | None] = mapped_column(
        Date, nullable=True,
    )
    implemented_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    actual_savings: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    variance_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # p17: ERM §1.1 — monetary values must carry explicit currency_code
    currency_code: Mapped[str | None] = mapped_column(
        String(3), nullable=True,
    )
    # Session 02: CONSOLIDATE_VENDOR target fields
    target_vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id", ondelete="SET NULL"), nullable=True,
    )
    target_subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id", ondelete="SET NULL"), nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    scenario: Mapped["OptimisationScenario"] = relationship(
        back_populates="actions",
        lazy="selectin",
    )
    subscription: Mapped["Subscription | None"] = relationship(  # noqa: F821
        foreign_keys=[subscription_id], lazy="selectin",
    )
    target_vendor: Mapped["Vendor | None"] = relationship(  # noqa: F821
        foreign_keys=[target_vendor_id], lazy="selectin",
    )
    implementer: Mapped["UserAccount | None"] = relationship(  # noqa: F821
        foreign_keys=[implemented_by], lazy="selectin",
    )

    @hybrid_property
    def product_name(self) -> str | None:
        """Denormalized product name via subscription relationship."""
        if self.subscription and self.subscription.product:
            return self.subscription.product.product_name
        return None

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name via subscription → contract → vendor."""
        if self.subscription and self.subscription.contract and self.subscription.contract.vendor:
            return self.subscription.contract.vendor.vendor_name
        return None

    @hybrid_property
    def vendor_id(self) -> uuid.UUID | None:
        """Denormalized vendor ID via subscription → contract → vendor."""
        if self.subscription and self.subscription.contract:
            return self.subscription.contract.vendor_id
        return None

    @hybrid_property
    def target_vendor_name(self) -> str | None:
        """Denormalized name of the vendor this CONSOLIDATE_VENDOR action consolidates onto."""
        return self.target_vendor.vendor_name if self.target_vendor else None

    @hybrid_property
    def implementer_name(self) -> str | None:
        """Denormalized name of the user who implemented this action."""
        return self.implementer.full_name if self.implementer else None
