"""Routers for ApprovalChain, ApprovalRequest, and ApprovalDecision (Phase 9A)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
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
    ApprovalRequestRead,
    ApprovalStatusRead,
    PendingApprovalRead,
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
    """Phase 9A: Submit an entity for approval through its configured chain."""
    request = await service.submit_for_approval(session, body, current_user)
    await session.commit()
    return request


@approval_router.post("/{request_id}/decide", response_model=ApprovalRequestRead)
async def record_decision(
    request_id: UUID,
    body: RecordDecisionRequest,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Record an approver decision and advance the workflow."""
    request = await service.record_decision(session, request_id, body, current_user)
    await session.commit()
    return request


@approval_router.get("/pending", response_model=list[ApprovalRequestRead])
async def get_pending_approvals(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: List all approval requests pending the current user's decision."""
    return await service.get_pending_approvals(session, current_user)


@approval_router.get(
    "/status/{entity_type}/{entity_id}", response_model=ApprovalStatusRead
)
async def get_approval_status(
    entity_type: ApprovalEntityType,
    entity_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Get the current approval status for a specific entity."""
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
    """Phase 9A: List approval chains for the current tenant."""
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
    """Phase 9A: Create a new approval chain configuration (TENANT_ADMIN only)."""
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
    """Phase 9A: Get a single approval chain by ID."""
    return await service.get_chain(session, chain_id)


@approval_chain_router.put("/{chain_id}", response_model=ApprovalChainRead)
async def update_chain(
    chain_id: UUID,
    body: ApprovalChainUpdate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Update an approval chain (TENANT_ADMIN only)."""
    chain = await service.update_chain(session, chain_id, body, current_user)
    await session.commit()
    return chain


@approval_chain_router.delete("/{chain_id}", response_model=MessageResponse)
async def delete_chain(
    chain_id: UUID,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Delete an approval chain (TENANT_ADMIN only)."""
    await service.delete_chain(session, chain_id, current_user)
    await session.commit()
    return MessageResponse(detail="Approval chain deleted")


# ─── Approval Requests List ───────────────────────────────────────────────────


@approval_request_router.get("/{request_id}", response_model=ApprovalRequestRead)
async def get_approval_request(
    request_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get a single approval request by ID."""
    return await service.get_approval_request(session, request_id)


@approval_request_router.get("", response_model=PaginatedResponse[ApprovalRequestRead])
async def list_approval_requests(
    status: ApprovalStatus | None = None,
    entity_type: ApprovalEntityType | None = None,
    entity_id: UUID | None = None,
    assignee_id: UUID | None = None,
    limit: int = Query(100, le=500),
    offset: int = 0,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List approval requests for the tenant with optional filters."""
    items, total = await service.list_approval_requests(
        session,
        current_user,
        status=status,
        entity_type=entity_type,
        entity_id=entity_id,
        requested_by=assignee_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)
