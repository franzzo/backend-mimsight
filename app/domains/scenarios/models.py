"""OptimisationScenario and ScenarioAction models."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    ImplementationRisk,
    SavingsConfidence,
    ScenarioActionType,
    ScenarioStatus,
    ScenarioType,
)
from app.shared.models import TenantScopedMixin, new_uuid, utcnow


class OptimisationScenario(TenantScopedMixin, Base):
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
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow,
    )

    actions: Mapped[list["ScenarioAction"]] = relationship(
        back_populates="scenario", lazy="selectin",
    )


class ScenarioAction(TenantScopedMixin, Base):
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

    scenario: Mapped["OptimisationScenario"] = relationship(
        back_populates="actions",
        lazy="selectin",
    )
