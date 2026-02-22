"""ApprovalChain, ApprovalRequest, and ApprovalDecision models (Phase 9A)."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    ApprovalDecisionType,
    ApprovalEntityType,
    ApprovalStatus,
)
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow
from decimal import Decimal
from sqlalchemy import Numeric


class ApprovalChain(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Configurable approval chain with threshold-based routing.

    Defines which steps (and which approver roles at each step) are required
    to approve a given entity type. Multiple chains can exist — the system
    matches the right chain based on entity_type and value thresholds.

    Steps JSONB format:
    [
      {"step_order": 1, "approver_role": "PROCUREMENT_LEAD", "is_required": true},
      {"step_order": 2, "approver_role": "BU_HEAD", "is_required": true},
      {"step_order": 3, "approver_role": "FINANCE_CONTROLLER", "is_required": false}
    ]
    """
    __tablename__ = "approval_chains"

    chain_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    chain_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    entity_type: Mapped[ApprovalEntityType] = mapped_column(
        nullable=False,
    )
    value_threshold_min: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    value_threshold_max: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    steps: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list,
    )
    # p17: ISO 4217 currency for value_threshold_min/max
    threshold_currency: Mapped[str | None] = mapped_column(
        String(3), nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )


class ApprovalRequest(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """An instance of an entity being submitted through an approval chain.

    Tracks the current step number and overall status as approvers make decisions.
    """
    __tablename__ = "approval_requests"

    request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    chain_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("approval_chains.chain_id"), nullable=False, index=True,
    )
    entity_type: Mapped[str] = mapped_column(
        String(50), nullable=False,
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False, index=True,
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    current_step: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1,
    )
    overall_status: Mapped[ApprovalStatus] = mapped_column(
        nullable=False, default=ApprovalStatus.PENDING,
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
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

    chain: Mapped["ApprovalChain"] = relationship(lazy="selectin")
    requester: Mapped["UserAccount"] = relationship(  # noqa: F821
        foreign_keys=[requested_by], lazy="selectin",
    )
    decisions: Mapped[list["ApprovalDecision"]] = relationship(
        back_populates="request", lazy="selectin",
    )

    @hybrid_property
    def chain_name(self) -> str | None:
        """Denormalized chain name."""
        return self.chain.chain_name if self.chain else None

    @hybrid_property
    def requester_name(self) -> str | None:
        """Denormalized requester full name."""
        return self.requester.full_name if self.requester else None

    @hybrid_property
    def total_steps(self) -> int:
        """Total number of steps in the approval chain."""
        if self.chain and self.chain.steps:
            return len(self.chain.steps)
        return 0


class ApprovalDecision(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """A single approver's decision at a specific step in a request."""
    __tablename__ = "approval_decisions"

    decision_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("approval_requests.request_id"), nullable=False, index=True,
    )
    step_order: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    approver_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    decision: Mapped[ApprovalDecisionType] = mapped_column(
        nullable=False,
    )
    conditions: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    comments: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    request: Mapped["ApprovalRequest"] = relationship(
        back_populates="decisions", lazy="selectin",
    )
    approver: Mapped["UserAccount"] = relationship(  # noqa: F821
        foreign_keys=[approver_id], lazy="selectin",
    )

    @hybrid_property
    def approver_name(self) -> str | None:
        """Denormalized approver full name."""
        return self.approver.full_name if self.approver else None
