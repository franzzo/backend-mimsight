"""Routers for Usage Engine: records, utilisation, under-utilisation, dormancy."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import get_user_business_unit_filter, require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.tenants import repository as tenant_repo
from app.domains.usage import service
from app.domains.contracts import service as contracts_service
from app.domains.contracts.schemas import BUAllocationMatrixRead, OfficeLocationMatrixRead
from app.domains.usage.schemas import (
    DormantSubscriptionRead,
    KpiComparisonRead,
    UnderUtilisedRead,
    UsageDeclineAlertRead,
    UsageInsightCard,
    UsageRecordCreate,
    UsageRecordRead,
    UsageMetricCreate,
    UsageMetricRead,
    UsageMetricUpdate,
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
    contract_id: UUID | None = None,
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
        session, current_user, bu_ids=bu_ids, contract_id=contract_id
    )


@usage_router.get("/under-utilised", response_model=list[UnderUtilisedRead])
async def get_under_utilised(
    contract_id: UUID | None = None,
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
        session, current_user, bu_ids=bu_ids, contract_id=contract_id
    )


@usage_router.get("/dormant", response_model=list[DormantSubscriptionRead])
async def get_dormant_subscriptions(
    contract_id: UUID | None = None,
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
        session, current_user, bu_ids=bu_ids, contract_id=contract_id
    )


@usage_router.get("/kpi-comparison", response_model=KpiComparisonRead)
async def get_kpi_comparison(
    contract_id: UUID | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return current KPIs alongside a 90-day-ago snapshot for QoQ trend lines."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(current_user, user.assigned_business_units)
    return await service.get_kpi_comparison(
        session, current_user, bu_ids=bu_ids, contract_id=contract_id
    )


@usage_router.get("/insights", response_model=list[UsageInsightCard])
async def get_usage_insights(
    contract_id: UUID | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Generate up to 3 smart insight cards for the Usage Insights overview."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(current_user, user.assigned_business_units)
    return await service.generate_insights(
        session, current_user, bu_ids=bu_ids, contract_id=contract_id
    )


@usage_router.get("/decline-alerts", response_model=list[UsageDeclineAlertRead])
async def get_usage_decline_alerts(
    contract_id: UUID | None = None,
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
        session, current_user, bu_ids=bu_ids, contract_id=contract_id
    )


# ─── Usage Metrics ──────────────────────────────────────────────────────────


@usage_router.post("/metrics", response_model=UsageMetricRead, status_code=201)
async def create_usage_metric(
    body: UsageMetricCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create a usage metric with granular tracking (daily/weekly/monthly)."""
    metric = await service.create_usage_metric(session, body, current_user)
    await session.commit()
    return await service._usage_metric_to_read(session, metric)


@usage_router.get("/metrics", response_model=PaginatedResponse[UsageMetricRead])
async def list_usage_metrics(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    subscription_id: UUID | None = None,
    user_assignment_id: UUID | None = None,
    period_type: str | None = None,
    from_date: str | None = Query(None, description="Filter from date (YYYY-MM-DD)"),
    to_date: str | None = Query(None, description="Filter to date (YYYY-MM-DD)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List usage metrics with optional filters."""
    from datetime import date as date_type
    from_date_parsed = date_type.fromisoformat(from_date) if from_date else None
    to_date_parsed = date_type.fromisoformat(to_date) if to_date else None

    items, total = await service.list_usage_metrics(
        session,
        subscription_id=subscription_id,
        user_assignment_id=user_assignment_id,
        period_type=period_type,
        from_date=from_date_parsed,
        to_date=to_date_parsed,
        limit=limit,
        offset=offset,
    )
    enriched = [await service._usage_metric_to_read(session, m) for m in items]
    return PaginatedResponse(items=enriched, total=total, limit=limit, offset=offset)


@usage_router.get("/metrics/{metric_id}", response_model=UsageMetricRead)
async def get_usage_metric(
    metric_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get a single usage metric by ID."""
    metric = await service.get_usage_metric(session, metric_id)
    return await service._usage_metric_to_read(session, metric)


@usage_router.patch("/metrics/{metric_id}", response_model=UsageMetricRead)
async def update_usage_metric(
    metric_id: UUID,
    body: UsageMetricUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a usage metric."""
    metric = await service.update_usage_metric(session, metric_id, body, current_user)
    await session.commit()
    return await service._usage_metric_to_read(session, metric)


# ─── BU Allocation Matrix ──────────────────────────────────────────────────


@usage_router.get("/bu-allocation-matrix", response_model=list[BUAllocationMatrixRead])
async def get_bu_allocation_matrix(
    commodity_category: str | None = Query(None),
    vendor_name: str | None = Query(None),
    product_category: str | None = Query(None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get subscription × business unit allocation matrix.

    Returns which business units are paying for the same subscriptions/products.
    Each entry shows: subscription_id, business_unit_id, and user_count.

    This helps identify cross-BU shared subscriptions and cost allocation patterns.
    """
    return await contracts_service.get_bu_allocation_matrix(
        session, current_user.tenant_id,
        commodity_category=commodity_category,
        vendor_name=vendor_name,
        product_category=product_category,
    )


@usage_router.get("/office-location-matrix", response_model=list[OfficeLocationMatrixRead])
async def get_office_location_matrix(
    commodity_category: str | None = Query(None),
    vendor_name: str | None = Query(None),
    product_category: str | None = Query(None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get subscription × office location allocation matrix.

    Returns which office locations are using the same subscriptions/products.
    Each entry shows: subscription_id, office_location, and user_count.
    """
    return await contracts_service.get_office_location_matrix(
        session, current_user.tenant_id,
        commodity_category=commodity_category,
        vendor_name=vendor_name,
        product_category=product_category,
    )
