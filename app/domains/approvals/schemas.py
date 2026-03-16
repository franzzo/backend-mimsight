"""Pydantic v2 schemas for ApprovalChain, ApprovalRequest, ApprovalDecision (Phase 9A)."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.shared.schemas import ReadBaseModel
from app.shared.enums import (
    ApprovalDecisionType,
    ApprovalEntityType,
    ApprovalStatus,
)


# ─── ApprovalChain ──────────────────────────────────────────────────────────


class ApprovalChainCreate(BaseModel):
    chain_name: str = Field(..., min_length=1, max_length=255)
    entity_type: ApprovalEntityType
    value_threshold_min: Decimal | None = Field(None, ge=Decimal("0"))
    value_threshold_max: Decimal | None = Field(None, ge=Decimal("0"))
    is_active: bool = True
    steps: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "Ordered list of approval steps. "
            "Each step: {step_order: int, approver_role: str, is_required: bool}"
        ),
    )


class ApprovalChainUpdate(BaseModel):
    chain_name: str | None = Field(None, min_length=1, max_length=255)
    value_threshold_min: Decimal | None = None
    value_threshold_max: Decimal | None = None
    is_active: bool | None = None
    steps: list[dict[str, Any]] | None = None


class ApprovalChainRead(ReadBaseModel):
    chain_id: UUID
    tenant_id: UUID
    chain_name: str
    entity_type: ApprovalEntityType
    threshold_amount: Decimal | None = Field(None, validation_alias='value_threshold_min')
    threshold_currency: str | None = None
    is_active: bool
    steps: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime


# ─── ApprovalRequest ────────────────────────────────────────────────────────


class SubmitForApprovalRequest(BaseModel):
    """Submit an entity for approval."""
    entity_type: ApprovalEntityType
    entity_id: UUID
    notes: str | None = None


class ApprovalDecisionRead(ReadBaseModel):
    decision_id: UUID
    request_id: UUID
    step_order: int
    decided_by_id: UUID = Field(validation_alias='approver_id')
    decided_by_name: str | None = Field(None, validation_alias='approver_name')
    decision: ApprovalDecisionType
    comment: str | None = Field(None, validation_alias='comments')
    decided_at: datetime


class ApprovalRequestRead(ReadBaseModel):
    request_id: UUID
    tenant_id: UUID
    chain_id: UUID | None
    chain_name: str | None
    entity_type: str
    entity_id: UUID
    entity_name: str | None = None
    requested_by_id: UUID = Field(validation_alias='requested_by')
    requested_by_name: str | None = Field(None, validation_alias='requester_name')
    current_step: int
    total_steps: int
    status: str = Field(validation_alias='overall_status')
    expires_at: str | None = None
    decisions: list[ApprovalDecisionRead] = []
    created_at: datetime
    updated_at: datetime


# ─── Decision Submission ────────────────────────────────────────────────────


class RecordDecisionRequest(BaseModel):
    """Record an approver's decision on a pending request."""
    decision: ApprovalDecisionType
    comments: str | None = None
    conditions: str | None = Field(
        None,
        description="Required when decision is APPROVED_WITH_CONDITIONS",
    )


# ─── Approval Status ────────────────────────────────────────────────────────


class ApprovalStatusRead(ReadBaseModel):
    """Current approval state for a specific entity."""
    entity_type: str
    entity_id: UUID
    has_active_request: bool
    request: ApprovalRequestRead | None = None


# ─── Pending Approval Item ──────────────────────────────────────────────────


class PendingApprovalRead(ReadBaseModel):
    """An approval request awaiting action from the current user."""
    request_id: UUID
    chain_name: str | None
    entity_type: str
    entity_id: UUID
    current_step: int
    overall_status: ApprovalStatus
    submitted_at: datetime
    requester_name: str | None
    notes: str | None


# ─── Chain Existence Check ───────────────────────────────────────────────────


class ApprovalChainExistsRead(ReadBaseModel):
    """Whether an active approval chain is configured for a given entity type."""
    entity_type: str
    has_active_chain: bool
    chain_name: str | None = None
