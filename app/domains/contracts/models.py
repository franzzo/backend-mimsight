"""Contract, Subscription, SubscriptionCostHistory, SubscriptionUserAssignment models."""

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
    UniqueConstraint,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    AccessFrequency,
    ClauseType,
    ContractStatus,
    CostAllocationMethod,
    CostChangeReason,
    CostComponentType,
    Criticality,
    DependencyType,
    EscalationFlag,
    EscalationType,
    OwnershipRole,
    PaymentFrequency,
    RenewalRelevance,
    SubscriptionStatus,
)
from app.shared.models import (
    SoftDeleteMixin,
    TenantScopedMixin,
    TimestampMixin,
    new_uuid,
    utcnow,
)


class Contract(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "contracts"

    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id"), nullable=False, index=True,
    )
    contract_reference: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    contract_status: Mapped[ContractStatus] = mapped_column(
        nullable=False,
    )
    contract_start_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    contract_end_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    total_contract_value: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    annual_contract_value: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    payment_frequency: Mapped[PaymentFrequency | None] = mapped_column(
        nullable=True,
    )
    auto_renewal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    auto_renewal_term_months: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    notice_period_days: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    notice_deadline_date: Mapped[date | None] = mapped_column(
        Date, nullable=True,
    )
    price_escalation_clause: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    contract_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    internal_owner_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    # Phase 9A: structured contract ownership
    backup_owner_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    ownership_role: Mapped[OwnershipRole] = mapped_column(
        nullable=False, default=OwnershipRole.RESPONSIBLE,
    )
    owner_name_legacy: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    vendor: Mapped["Vendor"] = relationship(lazy="selectin")  # noqa: F821
    subscriptions: Mapped[list["Subscription"]] = relationship(
        back_populates="contract",
        lazy="selectin",
        primaryjoin="and_(Contract.contract_id == Subscription.contract_id, Subscription.deleted_at == None)",
    )
    renewal_milestones: Mapped[list["RenewalMilestone"]] = relationship(  # noqa: F821
        back_populates="contract", lazy="selectin",
    )
    backup_owner: Mapped["UserAccount | None"] = relationship(  # noqa: F821
        foreign_keys=[backup_owner_id], lazy="selectin",
    )

    @hybrid_property
    def vendor_name(self) -> str:
        """Denormalized vendor name."""
        return self.vendor.vendor_name

    @hybrid_property
    def subscription_count(self) -> int:
        """Count of subscriptions under this contract."""
        return len(self.subscriptions) if self.subscriptions else 0

    @hybrid_property
    def total_subscription_cost(self) -> Decimal:
        """Total annual cost of all subscriptions under this contract."""
        if not self.subscriptions:
            return Decimal("0")
        return sum(sub.annual_cost for sub in self.subscriptions)

    @hybrid_property
    def backup_owner_name(self) -> str | None:
        """Denormalized name of backup owner."""
        return self.backup_owner.full_name if self.backup_owner else None


class Subscription(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "subscriptions"

    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("contracts.contract_id"), nullable=False, index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    business_unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("business_units.business_unit_id"), nullable=False, index=True,
    )
    subscription_status: Mapped[SubscriptionStatus] = mapped_column(
        nullable=False,
    )
    licensed_seats: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    actual_users: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    annual_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    cost_allocation_method: Mapped[CostAllocationMethod] = mapped_column(
        nullable=False, default=CostAllocationMethod.DIRECT,
    )
    per_seat_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    start_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    end_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    internal_owner_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    business_justification: Mapped[str | None] = mapped_column(
        Text, nullable=True,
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

    contract: Mapped["Contract"] = relationship(back_populates="subscriptions", lazy="selectin")
    product: Mapped["VendorProduct"] = relationship(lazy="selectin")  # noqa: F821
    business_unit: Mapped["BusinessUnit"] = relationship(lazy="selectin")  # noqa: F821
    cost_history: Mapped[list["SubscriptionCostHistory"]] = relationship(
        back_populates="subscription", lazy="selectin",
    )
    usage_records: Mapped[list["UsageRecord"]] = relationship(  # noqa: F821
        back_populates="subscription", lazy="selectin",
    )
    dependencies: Mapped[list["SubscriptionDependency"]] = relationship(
        "SubscriptionDependency",
        foreign_keys="[SubscriptionDependency.subscription_id]",
        back_populates="subscription",
        lazy="selectin",
    )

    _CRITICALITY_ORDER = [Criticality.MISSION_CRITICAL, Criticality.IMPORTANT, Criticality.NICE_TO_HAVE]

    @hybrid_property
    def highest_criticality(self) -> Criticality | None:
        """Highest dependency criticality across all dependencies for this subscription."""
        if not self.dependencies:
            return None
        dep_levels = {d.criticality for d in self.dependencies}
        for level in self._CRITICALITY_ORDER:
            if level in dep_levels:
                return level
        return None

    @hybrid_property
    def vendor_id(self) -> uuid.UUID:
        """Denormalized vendor ID via product relationship."""
        return self.product.vendor_id

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name via product relationship."""
        if self.product and self.product.vendor:
            return self.product.vendor.vendor_name
        return None

    @hybrid_property
    def product_name(self) -> str | None:
        """Denormalized product name."""
        return self.product.product_name if self.product else None

    @hybrid_property
    def business_unit_name(self) -> str | None:
        """Denormalized business unit name."""
        return self.business_unit.unit_name if self.business_unit else None

    @hybrid_property
    def contract_reference(self) -> str | None:
        """Denormalized contract reference via contract relationship."""
        return self.contract.contract_reference if self.contract else None

    @hybrid_property
    def contract_end_date(self) -> date | None:
        """Denormalized contract end date via contract relationship."""
        return self.contract.contract_end_date if self.contract else None

    @hybrid_property
    def auto_renewal(self) -> bool | None:
        """Denormalized auto renewal flag via contract relationship."""
        return self.contract.auto_renewal if self.contract else None


class SubscriptionCostHistory(TenantScopedMixin, Base):
    __tablename__ = "subscription_cost_histories"

    cost_history_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False, index=True,
    )
    period_start: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    period_end: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    annual_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    change_reason: Mapped[CostChangeReason | None] = mapped_column(
        nullable=True,
    )
    change_percentage: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    # p16: persist escalation classification at cost-change time for
    # negotiation intelligence (ABOVE_MARKET >5%, SIGNIFICANT >10%)
    escalation_flag: Mapped[EscalationFlag | None] = mapped_column(
        nullable=True,
    )
    # p19: audit field (created_by only — cost history is append-only)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    subscription: Mapped["Subscription"] = relationship(
        back_populates="cost_history",
        lazy="selectin",
    )


class SubscriptionUserAssignment(
    TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base
):
    """Links individual users to subscriptions for granular usage tracking.

    Enables identification of specific users, their access patterns, and
    dormant seat analysis for procurement optimization.
    """
    __tablename__ = "subscription_user_assignments"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "subscription_id",
            "user_identifier",
            name="uq_subscription_user_assignment",
        ),
    )

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("subscriptions.subscription_id"),
        nullable=False,
        index=True,
    )
    user_identifier: Mapped[str] = mapped_column(
        String(255), nullable=False, index=True,
    )
    user_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    user_email: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    user_department: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    business_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("business_units.business_unit_id"),
        nullable=True,
        index=True,
    )
    assigned_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    removed_date: Mapped[date | None] = mapped_column(
        Date, nullable=True,
    )
    last_access_date: Mapped[date | None] = mapped_column(
        Date, nullable=True,
    )
    access_frequency: Mapped[AccessFrequency] = mapped_column(
        nullable=False, default=AccessFrequency.NEVER,
    )
    is_primary_user: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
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

    subscription: Mapped["Subscription"] = relationship(lazy="selectin")
    business_unit: Mapped["BusinessUnit"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def subscription_product_name(self) -> str | None:
        """Denormalized product name via subscription relationship."""
        if self.subscription and self.subscription.product:
            return self.subscription.product.product_name
        return None

    @hybrid_property
    def business_unit_name(self) -> str | None:
        """Denormalized business unit name."""
        return self.business_unit.unit_name if self.business_unit else None


class ContractEscalationTerm(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    """Structured escalation terms for a contract — replaces free-text price_escalation_clause."""

    __tablename__ = "contract_escalation_terms"

    escalation_term_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("contracts.contract_id"), nullable=False, index=True,
    )
    escalation_type: Mapped[EscalationType] = mapped_column(
        nullable=False,
    )
    fixed_rate_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    cpi_spread_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    cap_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    floor_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    applies_from_year: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1,
    )
    applies_until_year: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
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

    contract: Mapped["Contract"] = relationship(lazy="selectin")

    @hybrid_property
    def vendor_id(self) -> uuid.UUID:
        """Denormalized vendor ID via contract relationship."""
        return self.contract.vendor_id

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name via contract relationship."""
        if self.contract and self.contract.vendor:
            return self.contract.vendor.vendor_name
        return None

    @hybrid_property
    def contract_reference(self) -> str | None:
        """Denormalized contract reference."""
        return self.contract.contract_reference if self.contract else None


class ContractClause(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    """Key contract clauses relevant to procurement and renewal negotiations."""

    __tablename__ = "contract_clauses"

    clause_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("contracts.contract_id"), nullable=False, index=True,
    )
    clause_type: Mapped[ClauseType] = mapped_column(
        nullable=False,
    )
    clause_summary: Mapped[str] = mapped_column(
        Text, nullable=False,
    )
    is_favorable: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True,
    )
    renewal_relevance: Mapped[RenewalRelevance] = mapped_column(
        nullable=False, default=RenewalRelevance.INFORMATIONAL,
    )
    source_reference: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    contract: Mapped["Contract"] = relationship(lazy="selectin")

    @hybrid_property
    def vendor_id(self) -> uuid.UUID:
        """Denormalized vendor ID via contract relationship."""
        return self.contract.vendor_id

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name via contract relationship."""
        if self.contract and self.contract.vendor:
            return self.contract.vendor.vendor_name
        return None

    @hybrid_property
    def contract_reference(self) -> str | None:
        """Denormalized contract reference."""
        return self.contract.contract_reference if self.contract else None


class SubscriptionCostComponent(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    """Decomposes a subscription's cost into individual line items."""

    __tablename__ = "subscription_cost_components"

    component_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False, index=True,
    )
    component_type: Mapped[CostComponentType] = mapped_column(
        nullable=False,
    )
    description: Mapped[str] = mapped_column(
        String(500), nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    is_recurring: Mapped[bool] = mapped_column(
        Boolean, nullable=False,
    )
    list_price: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    discount_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    effective_from: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    effective_until: Mapped[date | None] = mapped_column(
        Date, nullable=True,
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

    subscription: Mapped["Subscription"] = relationship(lazy="selectin")

    @hybrid_property
    def vendor_id(self) -> uuid.UUID:
        """Denormalized vendor ID via subscription → product relationship."""
        return self.subscription.product.vendor_id

    @hybrid_property
    def product_name(self) -> str | None:
        """Denormalized product name via subscription relationship."""
        if self.subscription and self.subscription.product:
            return self.subscription.product.product_name
        return None

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name via subscription relationship."""
        if self.subscription and self.subscription.product and self.subscription.product.vendor:
            return self.subscription.product.vendor.vendor_name
        return None


# ─── SubscriptionDependency (Phase 4) ─────────────────────────────────────────


class SubscriptionDependency(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Subscription dependency tracking for impact analysis.

    Tracks how subscriptions are used in business processes, enabling
    cancellation impact assessment and switchover cost estimation.
    Critical for the Coverage-Gap-Aware Rationalisation moat.
    """
    __tablename__ = "subscription_dependencies"

    dependency_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False, index=True,
    )
    dependency_type: Mapped[DependencyType] = mapped_column(
        nullable=False,
    )
    criticality: Mapped[Criticality] = mapped_column(
        nullable=False,
    )
    dependent_process: Mapped[str] = mapped_column(
        String(500), nullable=False,
    )
    dependent_business_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("business_units.business_unit_id"), nullable=True, index=True,
    )
    switchover_time_days: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    switchover_cost_estimate: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    alternative_subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=True,
    )
    last_assessed_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    assessed_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    regulatory_reference: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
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

    subscription: Mapped["Subscription"] = relationship(
        foreign_keys=[subscription_id], back_populates="dependencies", lazy="selectin",
    )
    business_unit: Mapped["BusinessUnit"] = relationship(  # noqa: F821
        foreign_keys=[dependent_business_unit_id], lazy="selectin",
    )
    alternative_subscription: Mapped["Subscription"] = relationship(
        foreign_keys=[alternative_subscription_id], lazy="selectin",
    )
    assessor: Mapped["UserAccount"] = relationship(  # noqa: F821
        foreign_keys=[assessed_by], lazy="selectin",
    )

    @hybrid_property
    def subscription_name(self) -> str | None:
        """Denormalized subscription product name."""
        if self.subscription and self.subscription.product:
            return self.subscription.product.product_name
        return None

    @hybrid_property
    def business_unit_name(self) -> str | None:
        """Denormalized business unit name."""
        return self.business_unit.unit_name if self.business_unit else None

    @hybrid_property
    def alternative_subscription_name(self) -> str | None:
        """Denormalized alternative subscription product name."""
        if self.alternative_subscription and self.alternative_subscription.product:
            return self.alternative_subscription.product.product_name
        return None

    @hybrid_property
    def assessor_name(self) -> str | None:
        """Denormalized assessor full name."""
        return self.assessor.full_name if self.assessor else None
