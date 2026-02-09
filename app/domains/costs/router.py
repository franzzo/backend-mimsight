"""Routers for Cost Engine: summary, per-user metrics, normalised costs, optimisation."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import can_view_detailed_costs, get_user_business_unit_filter
from app.core.security import CurrentUser, get_current_user
from app.domains.costs import service
from app.domains.costs.schemas import (
    CostSummaryRead,
    FxRateCreate,
    FxRateRead,
    NormalisedCostRead,
    OptimisationOpportunityRead,
    PerUserCostRead,
)
from app.domains.tenants import repository as tenant_repo

router = APIRouter(prefix="/costs", tags=["costs"])


async def _resolve_bu_ids(
    session: AsyncSession,
    current_user: CurrentUser,
) -> list | None:
    """Resolve the user's BU scope from their assigned_business_units."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
    return bu_ids


# ─── Cost Summary ──────────────────────────────────────────────────────────


@router.get("/summary", response_model=CostSummaryRead)
async def get_cost_summary(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return total spend summary with vendor and BU breakdowns.

    R-CST-01 normalisation is applied. All authenticated users can access.
    """
    bu_ids = await _resolve_bu_ids(session, current_user)
    return await service.get_cost_summary(session, current_user, bu_ids=bu_ids)


# ─── Per-User Cost Metrics ─────────────────────────────────────────────────


@router.get("/per-user", response_model=list[PerUserCostRead])
async def get_per_user_costs(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return per-user cost metrics for subscriptions with seat data.

    R-CST-02. Requires detailed cost visibility (R-ACC-03).
    """
    if not can_view_detailed_costs(current_user.role_name):
        raise HTTPException(
            status_code=403,
            detail="Your role does not have access to detailed cost data",
        )
    bu_ids = await _resolve_bu_ids(session, current_user)
    return await service.get_per_user_costs(session, current_user, bu_ids=bu_ids)


# ─── Normalised Costs ─────────────────────────────────────────────────────


@router.get("/normalised", response_model=list[NormalisedCostRead])
async def get_normalised_costs(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return each subscription's cost normalised to the tenant's reporting currency.

    R-CST-01. All authenticated users can access.
    """
    bu_ids = await _resolve_bu_ids(session, current_user)
    return await service.get_normalised_costs(session, current_user, bu_ids=bu_ids)


# ─── Optimisation Opportunity ──────────────────────────────────────────────


@router.get("/optimisation-opportunity", response_model=OptimisationOpportunityRead)
async def get_optimisation_opportunity(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Compute total optimisation opportunity across seat reduction,
    consolidation savings, and dormant subscription costs.

    R-CST-05. All authenticated users can access.
    """
    return await service.get_optimisation_opportunity(session, current_user)


# ─── FX Rate Management ───────────────────────────────────────────────────


@router.get("/fx-rates", response_model=list[FxRateRead])
async def list_fx_rates(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List all custom FX rates for the current tenant."""
    from app.domains.costs import repository as cost_repo

    return await cost_repo.get_all_fx_rates(session)


@router.post("/fx-rates", response_model=FxRateRead, status_code=201)
async def create_fx_rate(
    body: FxRateCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create a custom FX rate entry. Audit-logged."""
    rate = await service.create_fx_rate(session, body, current_user)
    await session.commit()
    return rate
