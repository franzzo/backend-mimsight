"""NegotiationPlaybook, NegotiationEvent, NegotiationOutcome, and InstantiatedPlaybook models."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    BatnaStrength,
    NegotiationEventType,
    OutcomeAssessment,
    PlaybookInstanceStatus,
    PlaybookScenarioType,
    StepOutcomeRating,
)
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid


class NegotiationPlaybook(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Structured negotiation playbook with ordered action steps.

    Can be a system-provided template (is_template=True) or a tenant-created
    custom playbook. Steps are stored as a JSONB list of milestone-relative actions.
    A null vendor_id indicates a generic playbook applicable to any vendor.
    """
    __tablename__ = "negotiation_playbooks"

    playbook_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id"), nullable=True, index=True,
    )
    scenario_type: Mapped[PlaybookScenarioType] = mapped_column(nullable=False)
    playbook_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    description: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    is_template: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    steps: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list,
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

    vendor: Mapped["Vendor | None"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name (None for generic playbooks)."""
        return self.vendor.vendor_name if self.vendor else None


class NegotiationEvent(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Individual event in a contract negotiation lifecycle.

    Tracks each significant interaction — offers, counter-offers, escalations,
    walk-aways — with financial details and leverage tactics used.
    """
    __tablename__ = "negotiation_events"

    event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("contracts.contract_id"), nullable=False, index=True,
    )
    event_type: Mapped[NegotiationEventType] = mapped_column(
        nullable=False,
    )
    event_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    conducted_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    vendor_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("vendor_contacts.contact_id"), nullable=True,
    )
    vendor_initial_ask: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    our_target: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    agreed_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    discount_achieved_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    leverage_used: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), nullable=False, default=list,
    )
    outcome_assessment: Mapped[OutcomeAssessment | None] = mapped_column(
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    lessons_learned: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    linked_scenario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("optimisation_scenarios.scenario_id"), nullable=True,
    )
    # p17/p05: ERM §1.1 — monetary values must carry explicit currency_code (NOT NULL)
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    contract: Mapped["Contract"] = relationship(lazy="selectin")  # noqa: F821
    conductor: Mapped["UserAccount"] = relationship(  # noqa: F821
        foreign_keys=[conducted_by], lazy="selectin",
    )
    vendor_contact: Mapped["VendorContact | None"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def contract_reference(self) -> str | None:
        """Denormalized contract reference."""
        return self.contract.contract_reference

    @hybrid_property
    def vendor_name(self) -> str:
        """Denormalized vendor name via contract."""
        return self.contract.vendor_name

    @hybrid_property
    def conducted_by_name(self) -> str | None:
        """Denormalized conductor full name."""
        return self.conductor.full_name if self.conductor else None

    @hybrid_property
    def vendor_contact_name(self) -> str | None:
        """Denormalized vendor contact name."""
        return self.vendor_contact.contact_name if self.vendor_contact else None


class NegotiationOutcome(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Summary of a complete negotiation cycle for a contract in a given year.

    Captures the headline result — financial positions, discount achieved,
    tactics used, BATNA strength, and lessons learned — for benchmarking
    future negotiations and building institutional knowledge.
    """
    __tablename__ = "negotiation_outcomes"

    outcome_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("contracts.contract_id"), nullable=False, index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id"), nullable=False, index=True,
    )
    negotiation_year: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    starting_position: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    target_position: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    final_outcome: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    discount_from_ask_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    discount_from_list_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    tactics_used: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), nullable=False, default=list,
    )
    vendor_concessions: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    duration_days: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    batna_strength_at_start: Mapped[BatnaStrength | None] = mapped_column(
        nullable=True,
    )
    outcome_rating: Mapped[OutcomeAssessment] = mapped_column(
        nullable=False,
    )
    conducted_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    playbook_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("negotiation_playbooks.playbook_id"), nullable=True,
    )
    lessons_learned: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # p17/p05: ERM §1.1 — monetary values must carry explicit currency_code (NOT NULL)
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    contract: Mapped["Contract"] = relationship(lazy="selectin")  # noqa: F821
    vendor: Mapped["Vendor"] = relationship(lazy="selectin")  # noqa: F821
    conductor: Mapped["UserAccount"] = relationship(  # noqa: F821
        foreign_keys=[conducted_by], lazy="selectin",
    )
    playbook: Mapped["NegotiationPlaybook | None"] = relationship(lazy="selectin")

    @hybrid_property
    def vendor_name(self) -> str:
        """Denormalized vendor name."""
        return self.vendor.vendor_name

    @hybrid_property
    def contract_reference(self) -> str | None:
        """Denormalized contract reference."""
        return self.contract.contract_reference

    @hybrid_property
    def conducted_by_name(self) -> str | None:
        """Denormalized conductor full name."""
        return self.conductor.full_name if self.conductor else None

    @hybrid_property
    def playbook_name(self) -> str | None:
        """Denormalized playbook name."""
        return self.playbook.playbook_name if self.playbook else None


class InstantiatedPlaybook(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """A persisted playbook instance applied to a specific contract.

    Snapshots the playbook steps at instantiation time so edits to the source
    playbook do not affect already-instantiated copies.
    """
    __tablename__ = "instantiated_playbooks"

    instantiated_playbook_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    playbook_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("negotiation_playbooks.playbook_id"), nullable=False, index=True,
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("contracts.contract_id"), nullable=False, index=True,
    )
    playbook_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    scenario_type: Mapped[PlaybookScenarioType] = mapped_column(nullable=False)
    contract_reference: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    contract_end_date: Mapped[date | None] = mapped_column(
        Date, nullable=True,
    )
    status: Mapped[PlaybookInstanceStatus] = mapped_column(
        nullable=False, default=PlaybookInstanceStatus.NOT_STARTED,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    playbook: Mapped["NegotiationPlaybook"] = relationship(lazy="selectin")
    contract: Mapped["Contract"] = relationship(lazy="selectin")  # noqa: F821
    steps: Mapped[list["InstantiatedPlaybookStep"]] = relationship(
        back_populates="instantiated_playbook",
        order_by="InstantiatedPlaybookStep.step_order",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    creator: Mapped["UserAccount | None"] = relationship(  # noqa: F821
        foreign_keys=[created_by], lazy="selectin",
    )

    @hybrid_property
    def created_by_name(self) -> str | None:
        return self.creator.full_name if self.creator else None

    @hybrid_property
    def total_steps(self) -> int:
        return len(self.steps) if self.steps else 0

    @hybrid_property
    def completed_steps(self) -> int:
        return sum(1 for s in self.steps if s.is_completed) if self.steps else 0


class InstantiatedPlaybookStep(TimestampMixin, Base):
    """A single step in an instantiated playbook with completion tracking.

    Stores a snapshot of the original step data plus completion state.
    Tenant isolation is inherited from the parent InstantiatedPlaybook via RLS.
    """
    __tablename__ = "instantiated_playbook_steps"

    step_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    instantiated_playbook_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("instantiated_playbooks.instantiated_playbook_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.tenant_id"), nullable=False, index=True,
    )
    step_order: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    # Snapshot of original step data
    milestone_offset_days: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    action_date: Mapped[date | None] = mapped_column(
        Date, nullable=True,
    )
    action: Mapped[str] = mapped_column(
        Text, nullable=False,
    )
    responsible_role: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    deliverable: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # Completion tracking
    is_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    outcome: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    outcome_rating: Mapped[StepOutcomeRating | None] = mapped_column(
        nullable=True,
    )

    instantiated_playbook: Mapped["InstantiatedPlaybook"] = relationship(
        back_populates="steps",
    )
    completer: Mapped["UserAccount | None"] = relationship(  # noqa: F821
        foreign_keys=[completed_by], lazy="selectin",
    )

    @hybrid_property
    def completed_by_name(self) -> str | None:
        return self.completer.full_name if self.completer else None
