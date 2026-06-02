"""ApprovalService — approval workflow business logic (Phase 9A + p139 fixes).

Implements:
- submit_for_approval: find matching chain, create request (now populates entity snapshot)
- record_decision: advance workflow step by step
- withdraw_approval_request: mark request as WITHDRAWN (GAP-BL-2)
- get_pending_approvals: requests awaiting the current user's step (GAP-BL-1 fix)
- get_kpi_counts: aggregated counts for KPI strip (GAP-CL-3)
- get_approval_status: current state for a given entity
- CRUD for ApprovalChain configuration
"""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.approvals import repository as repo
from app.domains.approvals.models import ApprovalChain, ApprovalDecision, ApprovalRequest
from app.domains.approvals.schemas import (
    ApprovalChainCreate,
    ApprovalChainUpdate,
    ApprovalCommentCreate,
    ApprovalDecisionRead,
    ApprovalKPIRead,
    ApprovalRequestRead,
    RecordDecisionRequest,
    SubmitForApprovalRequest,
)
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import (
    ApprovalDecisionType,
    ApprovalEntityType,
    ApprovalStatus,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _derive_urgency(deadline: datetime | None) -> str:
    """Classify urgency from deadline proximity (GAP-CL-2 partial fix)."""
    if deadline is None:
        return "NO_DEADLINE"
    days_remaining = (deadline - _utcnow()).days
    if days_remaining <= 14:
        return "URGENT"
    return "REVIEW_BY_DATE"


# ─── Enrichment helpers ─────────────────────────────────────────────────────


async def _build_name_map(session: AsyncSession, user_ids: list[UUID]) -> dict[UUID, str]:
    """Bulk-fetch full_name for a set of user UUIDs (cross-domain JOIN helper)."""
    if not user_ids:
        return {}
    from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency

    rows = (await session.execute(
        select(UserAccount.user_id, UserAccount.full_name)
        .where(UserAccount.user_id.in_(user_ids))
    )).all()
    return {row.user_id: row.full_name for row in rows}


async def _request_to_read(
    session: AsyncSession, request: ApprovalRequest
) -> ApprovalRequestRead:
    """Build a fully-enriched ApprovalRequestRead from an ORM object.

    Populates requester_name and decided_by_name via bulk cross-domain user lookup.
    Required because ReadBaseModel.from_attributes cannot traverse cross-domain FKs.
    """
    # Collect all user IDs to resolve in one query
    user_ids: list[UUID] = [request.requested_by]
    for d in request.decisions:
        user_ids.append(d.approver_id)

    name_map = await _build_name_map(session, list(set(user_ids)))

    decisions_read = [
        ApprovalDecisionRead.model_validate({
            **d.__dict__,
            "approver_name": name_map.get(d.approver_id),
        })
        for d in sorted(request.decisions, key=lambda x: (x.step_order, x.decided_at))
    ]

    return ApprovalRequestRead.model_validate({
        **request.__dict__,
        "chain_name": request.chain_name,
        "total_steps": request.total_steps,
        "requester_name": name_map.get(request.requested_by),
        "decisions": decisions_read,
        # UI-GAP-2: include chain step definitions so frontend renders role names
        "chain_steps": request.chain.steps if request.chain else [],
    })


async def _requests_to_read(
    session: AsyncSession, requests: list[ApprovalRequest]
) -> list[ApprovalRequestRead]:
    """Bulk enrich a list of requests with a single user name query."""
    if not requests:
        return []

    all_user_ids: list[UUID] = []
    for req in requests:
        all_user_ids.append(req.requested_by)
        for d in req.decisions:
            all_user_ids.append(d.approver_id)

    name_map = await _build_name_map(session, list(set(all_user_ids)))

    result = []
    for request in requests:
        decisions_read = [
            ApprovalDecisionRead.model_validate({
                **d.__dict__,
                "approver_name": name_map.get(d.approver_id),
            })
            for d in sorted(request.decisions, key=lambda x: (x.step_order, x.decided_at))
        ]
        result.append(ApprovalRequestRead.model_validate({
            **request.__dict__,
            "chain_name": request.chain_name,
            "total_steps": request.total_steps,
            "requester_name": name_map.get(request.requested_by),
            "decisions": decisions_read,
            # UI-GAP-2: include chain step definitions so frontend renders role names
            "chain_steps": request.chain.steps if request.chain else [],
        }))
    return result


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


async def _fetch_scenario_snapshot(
    session: AsyncSession, entity_id: UUID
) -> dict:
    """Cross-domain fetch of scenario context fields for snapshot (GAP-BR-2)."""
    from app.domains.scenarios.models import OptimisationScenario  # cross-domain dependency

    result = await session.execute(
        select(
            OptimisationScenario.scenario_name,
            OptimisationScenario.estimated_annual_savings,
        ).where(OptimisationScenario.scenario_id == entity_id)
    )
    row = result.one_or_none()
    if row is None:
        return {}
    return {
        "entity_name": row.scenario_name,
        "entity_estimated_savings": row.estimated_annual_savings,
        "entity_value": float(row.estimated_annual_savings) if row.estimated_annual_savings is not None else None,
    }


# Dispatch table: every entity type that can be submitted for approval must have
# a snapshot fetcher here.  Adding a new type = one new entry.  submit_for_approval
# itself never changes.  Missing entry → empty snapshot → entity_name stays NULL,
# which triggers the cryptic "TYPE · uuid" fallback in the frontend card.
_ENTITY_SNAPSHOT_FETCHERS = {
    ApprovalEntityType.SCENARIO: _fetch_scenario_snapshot,
    ApprovalEntityType.CONTRACT: repo.fetch_contract_approval_snapshot,
    ApprovalEntityType.BUDGET:   repo.fetch_budget_approval_snapshot,
}


async def submit_for_approval(
    session: AsyncSession,
    data: SubmitForApprovalRequest,
    current_user: CurrentUser,
) -> ApprovalRequest:
    """Find the matching chain for the entity and create an approval request."""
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

    # GAP-BL-3: snapshot the entity and derive entity_value for value-threshold chain selection.
    # Dispatch table guarantees every entity type is handled; no if/elif branches to forget.
    fetcher = _ENTITY_SNAPSHOT_FETCHERS.get(data.entity_type)
    snapshot: dict = await fetcher(session, data.entity_id) if fetcher else {}
    entity_value: float | None = snapshot.get("entity_value")

    chain = await repo.find_matching_chain(
        session,
        current_user.tenant_id,
        data.entity_type,
        entity_value=entity_value,
    )
    if not chain:
        raise BusinessRuleViolation(
            "APPROVAL-NO-CHAIN",
            f"No active approval chain configured for entity type '{data.entity_type.value}'. "
            "Please configure an approval chain first.",
        )

    # BL-GAP-2 fix: switching_cost and deadline don't exist on OptimisationScenario,
    # so the submitter provides them explicitly at submission time.
    effective_switching_cost = data.entity_switching_cost
    effective_deadline = data.deadline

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
        entity_name=snapshot.get("entity_name"),
        entity_estimated_savings=snapshot.get("entity_estimated_savings"),
        entity_switching_cost=effective_switching_cost,
        deadline=effective_deadline,
        urgency=_derive_urgency(effective_deadline),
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

    chain = request.chain
    steps = chain.steps if chain else []
    sorted_steps = sorted(steps, key=lambda s: s.get("step_order", 0))
    step_orders = [s.get("step_order") for s in sorted_steps]

    try:
        current_idx = step_orders.index(request.current_step)
    except ValueError:
        current_idx = len(step_orders) - 1

    if data.decision == ApprovalDecisionType.REJECTED:
        new_status = ApprovalStatus.REJECTED
        new_step = request.current_step
        completed_at = _utcnow()
    elif current_idx >= len(sorted_steps) - 1:
        new_status = ApprovalStatus.APPROVED
        new_step = request.current_step
        completed_at = _utcnow()
    else:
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


async def withdraw_approval_request(
    session: AsyncSession,
    request_id: UUID,
    current_user: CurrentUser,
) -> ApprovalRequest:
    """Withdraw a pending/in-progress approval request (GAP-BL-2).

    Only the original submitter or a TENANT_ADMIN may withdraw.
    """
    request = await repo.get_request_by_id(session, request_id)
    if not request:
        raise EntityNotFound("ApprovalRequest", request_id)

    if request.overall_status not in {ApprovalStatus.PENDING, ApprovalStatus.IN_PROGRESS}:
        raise BusinessRuleViolation(
            "APPROVAL-NOT-WITHDRAWABLE",
            f"Approval request is in status '{request.overall_status.value}' and cannot be withdrawn.",
        )

    is_submitter = request.requested_by == current_user.user_id
    is_admin = current_user.role_name in {"TENANT_ADMIN", "PLATFORM_ADMIN"}
    if not is_submitter and not is_admin:
        raise BusinessRuleViolation(
            "APPROVAL-WITHDRAW-FORBIDDEN",
            "Only the original submitter or a TENANT_ADMIN may withdraw an approval request.",
        )

    request = await repo.update_request(
        session, request,
        {"overall_status": ApprovalStatus.WITHDRAWN, "completed_at": _utcnow()},
    )

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="approval_request.withdraw",
        entity_type="APPROVAL_REQUEST",
        entity_id=request_id,
        new_values={"new_status": ApprovalStatus.WITHDRAWN.value},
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


_URGENCY_PRIORITY = {"URGENT": 0, "REVIEW_BY_DATE": 1, "NO_DEADLINE": 2}


async def get_pending_approvals(
    session: AsyncSession,
    current_user: CurrentUser,
) -> list[ApprovalRequest]:
    """Return requests where the current user has an actionable pending step.

    BL-GAP-1 fix: removed dead approver_id arg from repo call.
    BR-GAP-1 fix: if the step specifies approver_user_id, only that exact user
      may act; otherwise any user with the matching role may act.
    UI-GAP-3 fix: results sorted URGENT → REVIEW_BY_DATE → NO_DEADLINE, then
      by submitted_at asc within the same urgency bucket.
    """
    all_pending = await repo.list_pending_approvals_for_user(
        session, current_user.tenant_id,
    )
    relevant = []
    for request in all_pending:
        steps = request.chain.steps if request.chain else []
        for step in steps:
            if step.get("step_order") != request.current_step:
                continue
            role_matches = step.get("approver_role") == current_user.role_name
            user_id_required = step.get("approver_user_id")
            if user_id_required:
                # Step is bound to a specific user — only they may act
                if str(current_user.user_id) == str(user_id_required):
                    relevant.append(request)
            elif role_matches:
                relevant.append(request)
            break

    relevant.sort(key=lambda r: (
        _URGENCY_PRIORITY.get(r.urgency or "NO_DEADLINE", 2),
        r.submitted_at,
    ))
    return relevant


async def get_kpi_counts(
    session: AsyncSession,
    current_user: CurrentUser,
) -> ApprovalKPIRead:
    """Return aggregated counts for the approval inbox KPI strip (GAP-CL-3).

    - awaiting_my_review: PENDING/IN_PROGRESS requests matching the user's role
    - in_progress: all IN_PROGRESS for the tenant
    - approved_this_month: APPROVED within the current calendar month
    - rejected_this_month: REJECTED within the current calendar month
    - reporting_currency: tenant reporting currency (UI-GAP-6 fix — never hardcode 'USD')
    """
    from app.domains.tenants.service import get_tenant  # cross-domain dependency

    pending_requests = await get_pending_approvals(session, current_user)
    awaiting_my_review = len(pending_requests)

    # IN_PROGRESS for tenant
    _, in_progress_total = await repo.list_approval_requests(
        session,
        current_user.tenant_id,
        status=ApprovalStatus.IN_PROGRESS,
        limit=1,
        offset=0,
    )

    # Approved/rejected this month
    month_start = _utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    _, approved_total = await repo.list_approval_requests(
        session,
        current_user.tenant_id,
        status=ApprovalStatus.APPROVED,
        completed_at_gte=month_start,
        limit=1,
        offset=0,
    )

    _, rejected_total = await repo.list_approval_requests(
        session,
        current_user.tenant_id,
        status=ApprovalStatus.REJECTED,
        completed_at_gte=month_start,
        limit=1,
        offset=0,
    )

    # All-time counts for tab badges (no date boundary)
    _, approved_all_time = await repo.list_approval_requests(
        session,
        current_user.tenant_id,
        status=ApprovalStatus.APPROVED,
        limit=1,
        offset=0,
    )

    _, rejected_all_time = await repo.list_approval_requests(
        session,
        current_user.tenant_id,
        status=ApprovalStatus.REJECTED,
        limit=1,
        offset=0,
    )

    _, withdrawn_all_time = await repo.list_approval_requests(
        session,
        current_user.tenant_id,
        status=ApprovalStatus.WITHDRAWN,
        limit=1,
        offset=0,
    )

    tenant = await get_tenant(session, current_user.tenant_id)

    return ApprovalKPIRead(
        awaiting_my_review=awaiting_my_review,
        in_progress=in_progress_total,
        approved_this_month=approved_total,
        rejected_this_month=rejected_total,
        approved_total=approved_all_time,
        rejected_total=rejected_all_time,
        withdrawn_total=withdrawn_all_time,
        reporting_currency=tenant.reporting_currency,
    )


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


async def add_comment(
    session: AsyncSession,
    request_id: UUID,
    data: ApprovalCommentCreate,
    current_user: CurrentUser,
) -> ApprovalRequest:
    """Post a standalone discussion comment on an approval request (UI-GAP-5).

    Any authenticated user with access to the approval page may comment —
    the comment is stored as an ApprovalDecision with type COMMENTED so it
    appears in the existing discussion thread without changing workflow status.
    """
    request = await repo.get_request_by_id(session, request_id)
    if not request:
        raise EntityNotFound("ApprovalRequest", request_id)

    comment_decision = ApprovalDecision(
        tenant_id=current_user.tenant_id,
        request_id=request_id,
        step_order=request.current_step,
        approver_id=current_user.user_id,
        decision=ApprovalDecisionType.COMMENTED,
        comments=data.comment,
        decided_at=_utcnow(),
    )
    await repo.create_decision(session, comment_decision)
    await session.refresh(request)
    return request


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
