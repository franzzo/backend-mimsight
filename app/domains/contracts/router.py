"""Routers for Contract, Subscription, and SubscriptionCostHistory."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import enforce_bu_access, get_user_business_unit_filter, require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.tenants import repository as tenant_repo
from app.domains.contracts import service
from app.domains.contracts.schemas import (
    ContractCreate,
    ContractDetailRead,
    ContractRead,
    ContractUpdate,
    CostHistoryCreate,
    CostHistoryRead,
    SubscriptionCreate,
    SubscriptionDetailRead,
    SubscriptionRead,
    SubscriptionUpdate,
    SubscriptionUserAssignmentCreate,
    SubscriptionUserAssignmentRead,
    SubscriptionUserAssignmentUpdate,
)
from app.shared.schemas import MessageResponse, PaginatedResponse


async def _enforce_subscription_bu_scoping(
    session: AsyncSession,
    subscription_id: UUID,
    current_user: CurrentUser,
) -> None:
    """Enforce BU scoping on subscription mutation endpoints."""
    sub = await service.get_subscription(session, subscription_id)
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
        enforce_bu_access(sub.business_unit_id, bu_ids)


# ─── Contract Router ────────────────────────────────────────────────────────

contract_router = APIRouter(prefix="/contracts", tags=["contracts"])


@contract_router.get("", response_model=PaginatedResponse[ContractRead])
async def list_contracts(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    vendor_id: UUID | None = None,
    status: str | None = None,
    end_date_from: date | None = None,
    end_date_to: date | None = None,
    sort_by: str | None = None,
    sort_dir: str = Query("asc", pattern="^(asc|desc)$"),
):
    """List contracts for current tenant. Respects BU scoping."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )

    items, total = await service.list_contracts(
        session,
        limit=limit,
        offset=offset,
        search=search,
        vendor_id=vendor_id,
        status=status,
        end_date_from=end_date_from,
        end_date_to=end_date_to,
        bu_ids=bu_ids,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@contract_router.post("", response_model=ContractRead, status_code=201)
async def create_contract(
    body: ContractCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create contract. Auto-computes notice_deadline_date."""
    contract = await service.create_contract(session, body, current_user)
    await session.commit()
    return contract


@contract_router.get("/{contract_id}", response_model=ContractDetailRead)
async def get_contract(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    contract = await service.get_contract(session, contract_id)
    # BU scoping: ensure user has access to at least one subscription's BU
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
        if bu_ids is not None:
            sub_bu_ids = {s.business_unit_id for s in contract.subscriptions if s.deleted_at is None}
            if not sub_bu_ids or not sub_bu_ids.intersection(bu_ids):
                raise HTTPException(
                    status_code=403,
                    detail="Business-unit scoping restricts access to this resource",
                )
    # Filter out soft-deleted subscriptions from the response
    contract.subscriptions = [s for s in contract.subscriptions if s.deleted_at is None]
    return contract


@contract_router.patch("/{contract_id}", response_model=ContractRead)
async def update_contract(
    contract_id: UUID,
    body: ContractUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update contract. Re-computes notice_deadline_date if dates change."""
    contract = await service.update_contract(session, contract_id, body, current_user)
    await session.commit()
    return contract


@contract_router.delete("/{contract_id}", response_model=MessageResponse)
async def delete_contract(
    contract_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await service.delete_contract(session, contract_id, current_user)
    await session.commit()
    return MessageResponse(detail="Contract deleted")


# ─── Subscription Router ────────────────────────────────────────────────────

subscription_router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@subscription_router.get("", response_model=PaginatedResponse[SubscriptionRead])
async def list_subscriptions(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    vendor_id: UUID | None = None,
    business_unit_id: UUID | None = None,
    status: str | None = None,
    product_id: UUID | None = None,
    contract_id: UUID | None = None,
    sort_by: str | None = None,
    sort_dir: str = Query("asc", pattern="^(asc|desc)$"),
):
    """List subscriptions for current tenant. Respects BU scoping."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )

    items, total = await service.list_subscriptions(
        session,
        limit=limit,
        offset=offset,
        search=search,
        vendor_id=vendor_id,
        business_unit_id=business_unit_id,
        status=status,
        product_id=product_id,
        contract_id=contract_id,
        bu_ids=bu_ids,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@subscription_router.post("", response_model=SubscriptionRead, status_code=201)
async def create_subscription(
    body: SubscriptionCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create subscription. Auto-computes per_seat_cost. Enforces max_tracked_subscriptions."""
    sub = await service.create_subscription(session, body, current_user)
    await session.commit()
    return sub


@subscription_router.get("/{subscription_id}", response_model=SubscriptionDetailRead)
async def get_subscription(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    sub = await service.get_subscription(session, subscription_id)
    # BU scoping on detail endpoint
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
        enforce_bu_access(sub.business_unit_id, bu_ids)
    return sub


@subscription_router.patch("/{subscription_id}", response_model=SubscriptionRead)
async def update_subscription(
    subscription_id: UUID,
    body: SubscriptionUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update subscription. Creates cost history entry if cost changes."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    sub = await service.update_subscription(session, subscription_id, body, current_user)
    await session.commit()
    return sub


@subscription_router.delete("/{subscription_id}", response_model=MessageResponse)
async def delete_subscription(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    await service.delete_subscription(session, subscription_id, current_user)
    await session.commit()
    return MessageResponse(detail="Subscription deleted")


# ─── Cost History ───────────────────────────────────────────────────────────


@subscription_router.get(
    "/{subscription_id}/cost-history",
    response_model=PaginatedResponse[CostHistoryRead],
)
async def list_cost_history(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    items, total = await service.list_cost_history(
        session, subscription_id, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@subscription_router.post(
    "/{subscription_id}/cost-history",
    response_model=CostHistoryRead,
    status_code=201,
)
async def create_cost_history(
    subscription_id: UUID,
    body: CostHistoryCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Manually add a cost history entry."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    entry = await service.create_cost_history(
        session, subscription_id, body, current_user
    )
    await session.commit()
    return entry


# ─── Subscription User Assignment Endpoints ─────────────────────────────────


@subscription_router.get(
    "/{subscription_id}/users",
    response_model=PaginatedResponse[SubscriptionUserAssignmentRead],
)
async def list_subscription_users(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    include_removed: bool = Query(False),
):
    """List all users assigned to this subscription."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    items, total = await service.list_user_assignments(
        session,
        subscription_id,
        limit=limit,
        offset=offset,
        include_removed=include_removed,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@subscription_router.post(
    "/{subscription_id}/users",
    response_model=SubscriptionUserAssignmentRead,
    status_code=201,
)
async def assign_user_to_subscription(
    subscription_id: UUID,
    body: SubscriptionUserAssignmentCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Assign a user to a subscription."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    assignment = await service.create_user_assignment(
        session, subscription_id, body, current_user
    )
    await session.commit()
    return assignment


@subscription_router.patch(
    "/{subscription_id}/users/{assignment_id}",
    response_model=SubscriptionUserAssignmentRead,
)
async def update_user_assignment(
    subscription_id: UUID,
    assignment_id: UUID,
    body: SubscriptionUserAssignmentUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a user assignment (e.g., last_access_date, access_frequency)."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    assignment = await service.update_user_assignment(
        session, assignment_id, body, current_user
    )
    await session.commit()
    return assignment


@subscription_router.delete(
    "/{subscription_id}/users/{assignment_id}",
    response_model=MessageResponse,
)
async def remove_user_assignment(
    subscription_id: UUID,
    assignment_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Soft-delete a user assignment."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    await service.delete_user_assignment(session, assignment_id, current_user)
    await session.commit()
    return MessageResponse(detail="User assignment removed successfully")


@subscription_router.get(
    "/{subscription_id}/users/dormant",
    response_model=list[SubscriptionUserAssignmentRead],
)
async def get_dormant_subscription_users(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    days: int = Query(90, ge=1, description="Days of inactivity threshold"),
):
    """Get users who haven't accessed this subscription in N days."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    dormant_users = await service.get_dormant_users(session, subscription_id, days)
    return dormant_users
