"""ApprovalService — approval workflow business logic (Phase 9A).

Implements:
- submit_for_approval: find matching chain, create request
- record_decision: advance workflow step by step
- get_pending_approvals: what the current user needs to approve
- get_approval_status: current state for a given entity
- CRUD for ApprovalChain configuration
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.approvals import repository as repo
from app.domains.approvals.models import ApprovalChain, ApprovalDecision, ApprovalRequest
from app.domains.approvals.schemas import (
    ApprovalChainCreate,
    ApprovalChainUpdate,
    RecordDecisionRequest,
    SubmitForApprovalRequest,
)
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import (
    ApprovalDecisionType,
    ApprovalEntityType,
    ApprovalStatus,
)
from app.domains.approvals.schemas import PendingApprovalRead


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ─── ApprovalChain CRUD ─────────────────────────────────────────────────────


async def list_chains(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    entity_type: ApprovalEntityType | None = None,
    active_only: bool = True,
) -> list[ApprovalChain]:
    return await repo.list_chains(
        session, current_user.tenant_id,
        entity_type=entity_type, active_only=active_only,
    )


async def get_chain(session: AsyncSession, chain_id: UUID) -> ApprovalChain:
    chain = await repo.get_chain_by_id(session, chain_id)
    if not chain:
        raise EntityNotFound("ApprovalChain", chain_id)
    return chain


async def create_chain(
    session: AsyncSession,
    data: ApprovalChainCreate,
    current_user: CurrentUser,
) -> ApprovalChain:
    chain = ApprovalChain(
        tenant_id=current_user.tenant_id,
        chain_name=data.chain_name,
        entity_type=data.entity_type,
        value_threshold_min=data.value_threshold_min,
        value_threshold_max=data.value_threshold_max,
        is_active=data.is_active,
        steps=data.steps,
    )
    chain = await repo.create_chain(session, chain)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="approval_chain.create",
        entity_type="APPROVAL_CHAIN",
        entity_id=chain.chain_id,
        new_values=model_to_dict(chain),
    )
    return chain


async def update_chain(
    session: AsyncSession,
    chain_id: UUID,
    data: ApprovalChainUpdate,
    current_user: CurrentUser,
) -> ApprovalChain:
    chain = await get_chain(session, chain_id)
    old = model_to_dict(chain)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return chain
    chain = await repo.update_chain(session, chain, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="approval_chain.update",
        entity_type="APPROVAL_CHAIN",
        entity_id=chain_id,
        old_values=old,
        new_values=model_to_dict(chain),
    )
    return chain


async def delete_chain(
    session: AsyncSession, chain_id: UUID, current_user: CurrentUser
) -> None:
    chain = await get_chain(session, chain_id)
    old = model_to_dict(chain)
    await repo.delete_chain(session, chain)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="approval_chain.delete",
        entity_type="APPROVAL_CHAIN",
        entity_id=chain_id,
        old_values=old,
    )


# ─── Approval Workflow ──────────────────────────────────────────────────────


async def submit_for_approval(
    session: AsyncSession,
    data: SubmitForApprovalRequest,
    current_user: CurrentUser,
) -> ApprovalRequest:
    """Find the matching chain for the entity and create an approval request."""
    # Check there isn't already an active request
    existing = await repo.get_active_request_for_entity(
        session,
        current_user.tenant_id,
        data.entity_type.value,
        data.entity_id,
    )
    if existing:
        raise BusinessRuleViolation(
            "APPROVAL-ALREADY-ACTIVE",
            f"An active approval request (ID: {existing.request_id}) already exists "
            f"for this {data.entity_type.value}.",
        )

    # Find the best-matching chain
    chain = await repo.find_matching_chain(
        session,
        current_user.tenant_id,
        data.entity_type,
    )
    if not chain:
        raise BusinessRuleViolation(
            "APPROVAL-NO-CHAIN",
            f"No active approval chain configured for entity type '{data.entity_type.value}'. "
            "Please configure an approval chain first.",
        )

    request = ApprovalRequest(
        tenant_id=current_user.tenant_id,
        chain_id=chain.chain_id,
        entity_type=data.entity_type.value,
        entity_id=data.entity_id,
        requested_by=current_user.user_id,
        current_step=1,
        overall_status=ApprovalStatus.PENDING,
        submitted_at=_utcnow(),
        notes=data.notes,
    )
    request = await repo.create_request(session, request)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="approval_request.submit",
        entity_type="APPROVAL_REQUEST",
        entity_id=request.request_id,
        new_values={
            "entity_type": data.entity_type.value,
            "entity_id": str(data.entity_id),
            "chain_id": str(chain.chain_id),
        },
    )
    return request


async def record_decision(
    session: AsyncSession,
    request_id: UUID,
    data: RecordDecisionRequest,
    current_user: CurrentUser,
) -> ApprovalRequest:
    """Record an approver's decision and advance (or complete) the workflow."""
    request = await repo.get_request_by_id(session, request_id)
    if not request:
        raise EntityNotFound("ApprovalRequest", request_id)

    if request.overall_status not in {ApprovalStatus.PENDING, ApprovalStatus.IN_PROGRESS}:
        raise BusinessRuleViolation(
            "APPROVAL-NOT-ACTIONABLE",
            f"Approval request is in status '{request.overall_status.value}' "
            "and cannot accept new decisions.",
        )

    if data.decision == ApprovalDecisionType.APPROVED_WITH_CONDITIONS and not data.conditions:
        raise BusinessRuleViolation(
            "APPROVAL-CONDITIONS-REQUIRED",
            "conditions field is required when decision is APPROVED_WITH_CONDITIONS.",
        )

    # Record the decision
    decision = ApprovalDecision(
        tenant_id=current_user.tenant_id,
        request_id=request_id,
        step_order=request.current_step,
        approver_id=current_user.user_id,
        decision=data.decision,
        conditions=data.conditions,
        comments=data.comments,
        decided_at=_utcnow(),
    )
    await repo.create_decision(session, decision)

    # Determine next state
    chain = request.chain
    steps = chain.steps if chain else []
    # Sort by step_order so we can find the next step by position, not by +1 arithmetic.
    sorted_steps = sorted(steps, key=lambda s: s.get("step_order", 0))
    step_orders = [s.get("step_order") for s in sorted_steps]

    try:
        current_idx = step_orders.index(request.current_step)
    except ValueError:
        # current_step not found in the chain's step_orders — treat as final step.
        current_idx = len(step_orders) - 1

    if data.decision == ApprovalDecisionType.REJECTED:
        new_status = ApprovalStatus.REJECTED
        new_step = request.current_step
        completed_at = _utcnow()
    elif current_idx >= len(sorted_steps) - 1:
        # Current step is the last step → workflow complete
        new_status = ApprovalStatus.APPROVED
        new_step = request.current_step
        completed_at = _utcnow()
    else:
        # Advance to the next step using its actual step_order value
        new_status = ApprovalStatus.IN_PROGRESS
        new_step = step_orders[current_idx + 1]
        completed_at = None

    update_data: dict = {
        "overall_status": new_status,
        "current_step": new_step,
    }
    if completed_at:
        update_data["completed_at"] = completed_at

    request = await repo.update_request(session, request, update_data)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="approval_request.decision",
        entity_type="APPROVAL_REQUEST",
        entity_id=request_id,
        new_values={
            "decision": data.decision.value,
            "step_order": decision.step_order,
            "new_status": new_status.value,
        },
    )
    return request


async def get_approval_request(session: AsyncSession, request_id: UUID) -> ApprovalRequest:
    request = await repo.get_request_by_id(session, request_id)
    if not request:
        raise EntityNotFound("ApprovalRequest", request_id)
    return request


async def list_approval_requests(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    status: ApprovalStatus | None = None,
    entity_type: ApprovalEntityType | None = None,
    entity_id: UUID | None = None,
    requested_by: UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[ApprovalRequest], int]:
    """List approval requests for the tenant with optional filters."""
    return await repo.list_approval_requests(
        session,
        current_user.tenant_id,
        status=status,
        entity_type=entity_type,
        entity_id=entity_id,
        requested_by=requested_by,
        limit=limit,
        offset=offset,
    )


async def get_pending_approvals(
    session: AsyncSession,
    current_user: CurrentUser,
) -> list[PendingApprovalRead]:
    """Return approval requests where the current user has a pending step.

    Filters by matching the user's role_name against the approver_role defined
    for the request's current_step in the chain's steps configuration.
    """
    from sqlalchemy import select
    from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency

    all_pending = await repo.list_pending_approvals_for_user(
        session, current_user.tenant_id, current_user.user_id,
    )
    relevant = []
    for request in all_pending:
        steps = request.chain.steps if request.chain else []
        for step in steps:
            if (
                step.get("step_order") == request.current_step
                and step.get("approver_role") == current_user.role_name
            ):
                relevant.append(request)
                break

    if not relevant:
        return []

    user_ids = list({r.requested_by for r in relevant})
    user_rows = (await session.execute(
        select(UserAccount.user_id, UserAccount.full_name)
        .where(UserAccount.user_id.in_(user_ids))
    )).all()
    name_map = {row.user_id: row.full_name for row in user_rows}

    return [
        PendingApprovalRead(
            request_id=r.request_id,
            chain_name=r.chain_name,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            current_step=r.current_step,
            overall_status=r.overall_status,
            submitted_at=r.submitted_at,
            requester_name=name_map.get(r.requested_by),
            notes=r.notes,
        )
        for r in relevant
    ]


async def check_chain_exists(
    session: AsyncSession,
    current_user: CurrentUser,
    entity_type: ApprovalEntityType,
) -> dict:
    """Return whether an active approval chain is configured for the given entity type."""
    chain = await repo.find_matching_chain(session, current_user.tenant_id, entity_type)
    return {
        "entity_type": entity_type.value,
        "has_active_chain": chain is not None,
        "chain_name": chain.chain_name if chain else None,
    }


async def get_approval_status(
    session: AsyncSession,
    current_user: CurrentUser,
    entity_type: ApprovalEntityType,
    entity_id: UUID,
) -> dict:
    """Return the current approval state for a given entity."""
    request = await repo.get_active_request_for_entity(
        session,
        current_user.tenant_id,
        entity_type.value,
        entity_id,
    )
    return {
        "entity_type": entity_type.value,
        "entity_id": entity_id,
        "has_active_request": request is not None,
        "request": request,
    }
