"""Routers for ApprovalChain, ApprovalRequest, and ApprovalDecision (Phase 9A + p139 fixes).

Fixes applied:
- GAP-BL-1 / GAP-BR-3: GET /approvals/pending now returns full ApprovalRequestRead list
  (role-filtered by current user). The list endpoint no longer misroutes assignee_id→requested_by.
- GAP-BL-2: POST /{request_id}/withdraw endpoint added.
- GAP-CL-3: GET /approvals/kpi-counts endpoint added.
- GAP-UI-8: GET /approval-requests/export endpoint added (CSV audit log).
"""

import csv
import io
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.approvals import service
from app.domains.approvals.schemas import (
    ApprovalChainCreate,
    ApprovalChainExistsRead,
    ApprovalChainRead,
    ApprovalChainUpdate,
    ApprovalCommentCreate,
    ApprovalKPIRead,
    ApprovalRequestRead,
    ApprovalStatusRead,
    RecordDecisionRequest,
    SubmitForApprovalRequest,
)
from app.shared.enums import ApprovalEntityType, ApprovalStatus
from app.shared.schemas import MessageResponse, PaginatedResponse

approval_router = APIRouter(prefix="/approvals", tags=["approvals"])
approval_chain_router = APIRouter(prefix="/approval-chains", tags=["approval-chains"])
approval_request_router = APIRouter(prefix="/approval-requests", tags=["approval-requests"])


# ─── Approval Workflow Endpoints ─────────────────────────────────────────────


@approval_router.post("/submit", response_model=ApprovalRequestRead, status_code=201)
async def submit_for_approval(
    body: SubmitForApprovalRequest,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Submit an entity for approval through its configured chain."""
    request = await service.submit_for_approval(session, body, current_user)
    await session.commit()
    return await service._request_to_read(session, request)


@approval_router.post("/{request_id}/decide", response_model=ApprovalRequestRead)
async def record_decision(
    request_id: UUID,
    body: RecordDecisionRequest,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Record an approver decision and advance the workflow."""
    request = await service.record_decision(session, request_id, body, current_user)
    await session.commit()
    return await service._request_to_read(session, request)


@approval_router.post("/{request_id}/withdraw", response_model=ApprovalRequestRead)
async def withdraw_approval_request(
    request_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Withdraw a pending or in-progress approval request (GAP-BL-2).

    Only the original submitter or a TENANT_ADMIN may withdraw.
    """
    request = await service.withdraw_approval_request(session, request_id, current_user)
    await session.commit()
    return await service._request_to_read(session, request)


@approval_router.post("/{request_id}/comment", response_model=ApprovalRequestRead)
async def add_comment(
    request_id: UUID,
    body: ApprovalCommentCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Post a standalone discussion comment on an approval request (UI-GAP-5).

    Any authenticated user may comment — no manage:approvals permission required.
    Stores the comment as an ApprovalDecision(COMMENTED) without changing workflow status.
    """
    request = await service.add_comment(session, request_id, body, current_user)
    await session.commit()
    return await service._request_to_read(session, request)


@approval_router.get("/pending", response_model=list[ApprovalRequestRead])
async def get_pending_approvals(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List approval requests awaiting the current user's decision (role-matched).

    Fixes GAP-BL-1: returns requests where the current step's approver_role
    matches the logged-in user's role — not requests they submitted.
    """
    requests = await service.get_pending_approvals(session, current_user)
    return await service._requests_to_read(session, requests)


@approval_router.get("/kpi-counts", response_model=ApprovalKPIRead)
async def get_kpi_counts(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return aggregated KPI counts for the approval inbox strip (GAP-CL-3)."""
    return await service.get_kpi_counts(session, current_user)


@approval_router.get(
    "/status/{entity_type}/{entity_id}", response_model=ApprovalStatusRead
)
async def get_approval_status(
    entity_type: ApprovalEntityType,
    entity_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get the current approval status for a specific entity."""
    result = await service.get_approval_status(
        session, current_user, entity_type, entity_id
    )
    return ApprovalStatusRead(**result)


# ─── Approval Chain CRUD ─────────────────────────────────────────────────────


@approval_chain_router.get("", response_model=list[ApprovalChainRead])
async def list_chains(
    entity_type: ApprovalEntityType | None = None,
    active_only: bool = Query(True),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List approval chains for the current tenant."""
    return await service.list_chains(
        session, current_user,
        entity_type=entity_type, active_only=active_only,
    )


@approval_chain_router.post("", response_model=ApprovalChainRead, status_code=201)
async def create_chain(
    body: ApprovalChainCreate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create a new approval chain configuration (TENANT_ADMIN only)."""
    chain = await service.create_chain(session, body, current_user)
    await session.commit()
    return chain


@approval_chain_router.get("/exists", response_model=ApprovalChainExistsRead)
async def check_chain_exists(
    entity_type: ApprovalEntityType,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Check whether an active approval chain is configured for the given entity type."""
    result = await service.check_chain_exists(session, current_user, entity_type)
    return ApprovalChainExistsRead(**result)


@approval_chain_router.get("/{chain_id}", response_model=ApprovalChainRead)
async def get_chain(
    chain_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get a single approval chain by ID."""
    return await service.get_chain(session, chain_id)


@approval_chain_router.put("/{chain_id}", response_model=ApprovalChainRead)
async def update_chain(
    chain_id: UUID,
    body: ApprovalChainUpdate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update an approval chain (TENANT_ADMIN only)."""
    chain = await service.update_chain(session, chain_id, body, current_user)
    await session.commit()
    return chain


@approval_chain_router.delete("/{chain_id}", response_model=MessageResponse)
async def delete_chain(
    chain_id: UUID,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Delete an approval chain (TENANT_ADMIN only)."""
    await service.delete_chain(session, chain_id, current_user)
    await session.commit()
    return MessageResponse(detail="Approval chain deleted")


# ─── Approval Requests ────────────────────────────────────────────────────────


@approval_request_router.get("/export")
async def export_approval_log(
    status: ApprovalStatus | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Export approval decisions as a CSV audit log (GAP-UI-8 / Spec #10)."""
    items, _ = await service.list_approval_requests(
        session, current_user, status=status, limit=1000, offset=0,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "request_id", "entity_type", "entity_name", "entity_id",
        "chain_name", "status", "submitted_at", "completed_at",
        "requested_by", "current_step", "total_steps",
        "estimated_savings", "deadline", "urgency",
    ])
    for req in items:
        writer.writerow([
            str(req.request_id),
            req.entity_type,
            req.entity_name or "",
            str(req.entity_id),
            req.chain_name or "",
            req.overall_status.value,
            req.submitted_at.isoformat() if req.submitted_at else "",
            req.completed_at.isoformat() if req.completed_at else "",
            str(req.requested_by),
            req.current_step,
            req.total_steps,
            str(req.entity_estimated_savings or ""),
            req.deadline.isoformat() if req.deadline else "",
            req.urgency or "",
        ])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=approval-log.csv"},
    )


@approval_request_router.get("/{request_id}", response_model=ApprovalRequestRead)
async def get_approval_request(
    request_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get a single approval request by ID."""
    request = await service.get_approval_request(session, request_id)
    return await service._request_to_read(session, request)


@approval_request_router.get("", response_model=PaginatedResponse[ApprovalRequestRead])
async def list_approval_requests(
    status: ApprovalStatus | None = None,
    entity_type: ApprovalEntityType | None = None,
    entity_id: UUID | None = None,
    requested_by: UUID | None = None,
    limit: int = Query(100, le=500),
    offset: int = 0,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List approval requests for the tenant with optional filters.

    GAP-BR-3 fix: parameter is now correctly named `requested_by` (the submitter).
    For inbox (requests awaiting current user's action), use GET /approvals/pending.
    """
    items, total = await service.list_approval_requests(
        session,
        current_user,
        status=status,
        entity_type=entity_type,
        entity_id=entity_id,
        requested_by=requested_by,
        limit=limit,
        offset=offset,
    )
    enriched = await service._requests_to_read(session, items)
    return PaginatedResponse(items=enriched, total=total, limit=limit, offset=offset)
