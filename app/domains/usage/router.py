"""Routers for Usage Engine: records, utilisation, under-utilisation, dormancy."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import get_user_business_unit_filter, require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.tenants import repository as tenant_repo
from app.domains.usage import service
from app.domains.usage.schemas import (
    DormantSubscriptionRead,
    UnderUtilisedRead,
    UsageDeclineAlertRead,
    UsageRecordCreate,
    UsageRecordRead,
    UtilisationSummaryRead,
)
from app.shared.schemas import PaginatedResponse

usage_router = APIRouter(prefix="/usage", tags=["usage"])


# ─── Usage Records ─────────────────────────────────────────────────────────


@usage_router.post("/records", response_model=UsageRecordRead, status_code=201)
async def create_usage_record(
    body: UsageRecordCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create a usage record. Auto-computes utilisation_pct and adjusts confidence."""
    record = await service.create_usage_record(session, body, current_user)
    await session.commit()
    return record


@usage_router.get(
    "/subscriptions/{subscription_id}/records",
    response_model=PaginatedResponse[UsageRecordRead],
)
async def list_usage_records(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    sort_by: str | None = None,
    sort_dir: str = Query("asc", pattern="^(asc|desc)$"),
):
    """List usage records for a subscription."""
    items, total = await service.list_usage_records(
        session,
        subscription_id,
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


# ─── Utilisation Analysis ──────────────────────────────────────────────────


@usage_router.get("/utilisation", response_model=list[UtilisationSummaryRead])
async def get_utilisation_summary(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """R-USG-01: Utilisation summary across all active subscriptions. Respects BU scoping."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
    return await service.get_utilisation_summary(
        session, current_user, bu_ids=bu_ids
    )


@usage_router.get("/under-utilised", response_model=list[UnderUtilisedRead])
async def get_under_utilised(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """R-USG-02: Under-utilised subscriptions with waste cost. Respects BU scoping."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
    return await service.get_under_utilised(
        session, current_user, bu_ids=bu_ids
    )


@usage_router.get("/dormant", response_model=list[DormantSubscriptionRead])
async def get_dormant_subscriptions(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """R-USG-02: Dormant subscriptions (no usage for N months). Respects BU scoping."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
    return await service.get_dormant_subscriptions(
        session, current_user, bu_ids=bu_ids
    )


@usage_router.get("/decline-alerts", response_model=list[UsageDeclineAlertRead])
async def get_usage_decline_alerts(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """R-USG-02: MoM usage decline alerts. Flags subscriptions where usage dropped
    more than usage_decline_alert_pct (configurable, default 25%) month-over-month."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
    return await service.get_usage_decline_alerts(
        session, current_user, bu_ids=bu_ids
    )
