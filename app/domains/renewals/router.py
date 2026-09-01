"""Routers for the Renewal Engine."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.renewals import service
from app.domains.reporting.schemas import DashboardFilters
from app.domains.renewals.schemas import (
    CalendarContractRead,
    ComputeResponse,
    EscalationTrackingRead,
    MilestoneDetailRead,
    MilestoneRead,
    MilestoneUpdate,
    RiskScoreRead,
    UpcomingContractRead,
)
from app.shared.schemas import PaginatedResponse


renewal_router = APIRouter(prefix="/renewals", tags=["renewals"])


# ─── POST /renewals/compute ─────────────────────────────────────────────────


@renewal_router.post("/compute", response_model=ComputeResponse)
async def compute_milestones(
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Trigger recomputation of renewal milestones for all approaching contracts.

    Creates RENEWAL_WINDOW, CONTRACT_EXPIRY, and NOTICE_DEADLINE milestones
    based on tenant configuration. Idempotent — does not duplicate existing milestones.
    """
    result = await service.compute_milestones(session, current_user)
    await session.commit()
    return result


# ─── GET /renewals/milestones ────────────────────────────────────────────────


@renewal_router.get("/milestones", response_model=PaginatedResponse[MilestoneRead])
async def list_milestones(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    contract_id: UUID | None = None,
    milestone_type: str | None = None,
    alert_status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    assigned_to: UUID | None = None,
    sort_by: str | None = None,
    sort_dir: str = Query("asc", pattern="^(asc|desc)$"),
):
    """List renewal milestones with filtering and pagination."""
    items, total = await service.list_milestones(
        session,
        limit=limit,
        offset=offset,
        contract_id=contract_id,
        milestone_type=milestone_type,
        alert_status=alert_status,
        date_from=date_from,
        date_to=date_to,
        assigned_to=assigned_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


# ─── GET /renewals/milestones/{id} ──────────────────────────────────────────


@renewal_router.get(
    "/milestones/{milestone_id}", response_model=MilestoneDetailRead
)
async def get_milestone(
    milestone_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get milestone detail with embedded contract information."""
    return await service.get_milestone(session, milestone_id)


# ─── PATCH /renewals/milestones/{id} ────────────────────────────────────────


@renewal_router.patch(
    "/milestones/{milestone_id}", response_model=MilestoneRead
)
async def update_milestone(
    milestone_id: UUID,
    body: MilestoneUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Acknowledge, snooze, or add notes to a milestone."""
    milestone = await service.update_milestone(
        session, milestone_id, body, current_user
    )
    await session.commit()
    return milestone


# ─── GET /renewals/risk-scores ───────────────────────────────────────────────


@renewal_router.get(
    "/risk-scores", response_model=PaginatedResponse[RiskScoreRead]
)
async def get_risk_scores(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    within_days: int | None = Query(default=None, ge=1, le=730),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    vendor_id: UUID | None = Query(default=None),
    business_unit_id: UUID | None = Query(default=None),
    market_sector: str | None = Query(default=None),
    office_location: str | None = Query(default=None),
    search: str | None = Query(default=None),
    renewal_year: int | None = Query(default=None, ge=2000, le=2100),
    quarter: str | None = Query(default=None, pattern="^Q[1-4]$"),
    pricing_model: str | None = Query(default=None),
    license_structure: str | None = Query(default=None),
):
    """Compute and return renewal risk scores for approaching contracts.

    5-factor weighted composite: contract value (25%), days to expiry (25%),
    auto-renewal notice proximity (20%), dependent users (15%),
    alternative availability (15%).

    All dashboard filter params are supported: vendor_id, business_unit_id,
    market_sector, office_location, search, renewal_year, quarter,
    pricing_model, license_structure.
    """
    filters = DashboardFilters(
        vendor_id=vendor_id,
        business_unit_id=business_unit_id,
        market_sector=market_sector,
        office_location=office_location,
        search=search,
        renewal_year=renewal_year,
        quarter=quarter,
        pricing_model=pricing_model,
        license_structure=license_structure,
    )
    items, total = await service.compute_risk_scores(
        session, current_user,
        within_days=within_days,
        limit=limit,
        offset=offset,
        filters=filters,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


# ─── GET /renewals/calendar ─────────────────────────────────────────────────


@renewal_router.get("/calendar", response_model=list[CalendarContractRead])
async def get_calendar_contracts(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    start_date: date | None = Query(default=None),
):
    """Contracts expiring within a 12-month window for the renewal calendar view.

    `start_date` (defaults to today) anchors the window, letting the frontend
    page the calendar backward/forward a year at a time.
    """
    return await service.get_calendar_contracts(session, current_user, start_date=start_date)


# ─── GET /renewals/upcoming ─────────────────────────────────────────────────


@renewal_router.get(
    "/upcoming", response_model=PaginatedResponse[UpcomingContractRead]
)
async def get_upcoming_contracts(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    days: int | None = Query(default=None, ge=1, le=730),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List contracts with summary data, optionally bounded to N days from expiry."""
    items, total = await service.get_upcoming_contracts(
        session, days=days, limit=limit, offset=offset,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


# ─── GET /renewals/escalation-tracking ───────────────────────────────────────


@renewal_router.get(
    "/escalation-tracking",
    response_model=PaginatedResponse[EscalationTrackingRead],
)
async def get_escalation_tracking(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    within_days: int | None = Query(default=None, ge=1, le=730),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Escalation analysis for contracts approaching renewal.

    Computes average and max escalation percentages from cost history
    where change_reason is RENEWAL or ESCALATION.
    Flags: >5% ABOVE_MARKET, >10% SIGNIFICANT.
    """
    items, total = await service.get_escalation_tracking(
        session, within_days=within_days, limit=limit, offset=offset,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)
