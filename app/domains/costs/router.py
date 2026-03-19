"""Routers for Cost Engine: summary, per-user metrics, normalised costs, optimisation, forecasts."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import can_view_detailed_costs, get_user_business_unit_filter
from app.core.security import CurrentUser, get_current_user
from app.domains.costs import service
from app.domains.costs.schemas import (
    ContractForecastRead,
    CostSummaryRead,
    EscalationComparisonRead,
    FxRateCreate,
    FxRateRead,
    NormalisedCostRead,
    OptimisationOpportunityRead,
    PerUserCostRead,
    SubscriptionForecastRead,
    TenantSpendForecastRead,
    UncappedEscalationRead,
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


# ─── Cost Forecast (Phase 3) ─────────────────────────────────────────────


@router.get("/forecast", response_model=TenantSpendForecastRead)
async def get_tenant_forecast(
    fiscal_year: int = Query(..., ge=2020, le=2040),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Tenant-wide spend forecast for a fiscal year."""
    result = await service.forecast_tenant_spend(session, current_user, fiscal_year)
    return TenantSpendForecastRead(**result)


@router.get(
    "/forecast/subscription/{subscription_id}",
    response_model=SubscriptionForecastRead,
)
async def get_subscription_forecast(
    subscription_id: UUID,
    target_year: int = Query(..., ge=2020, le=2040),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Per-subscription cost forecast."""
    from app.domains.tenants.service import get_tenant, get_configuration
    from app.domains.contracts.repository import get_fx_rate_map

    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    fx_map = await get_fx_rate_map(session, tenant.reporting_currency, current_user.tenant_id)
    result = await service.forecast_subscription_cost(
        session, subscription_id, target_year, config.cpi_estimate_pct,
        reporting_currency=tenant.reporting_currency, fx_map=fx_map,
    )
    return SubscriptionForecastRead(**result)


@router.get(
    "/forecast/contract/{contract_id}",
    response_model=ContractForecastRead,
)
async def get_contract_forecast(
    contract_id: UUID,
    target_year: int = Query(..., ge=2020, le=2040),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Contract-level cost forecast aggregated across subscriptions."""
    from app.domains.tenants.service import get_tenant, get_configuration
    from app.domains.contracts.repository import get_fx_rate_map

    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    fx_map = await get_fx_rate_map(session, tenant.reporting_currency, current_user.tenant_id)
    result = await service.forecast_contract_cost(
        session, contract_id, target_year, config.cpi_estimate_pct,
        reporting_currency=tenant.reporting_currency, fx_map=fx_map,
    )
    return ContractForecastRead(**result)


# ─── Escalation Benchmark (Phase 3) ──────────────────────────────────────


@router.get("/escalation/compare", response_model=EscalationComparisonRead)
async def compare_escalation_terms(
    contract_ids: str = Query(..., description="Comma-separated contract UUIDs"),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Compare escalation terms across contracts/vendors."""
    from app.domains.tenants.service import get_configuration
    config = await get_configuration(session, current_user.tenant_id)
    ids = [UUID(cid.strip()) for cid in contract_ids.split(",")]
    result = await service.compare_escalation_terms(session, ids, config.cpi_estimate_pct)
    return EscalationComparisonRead(**result)


@router.get(
    "/escalation/uncapped",
    response_model=list[UncappedEscalationRead],
)
async def get_uncapped_escalation_contracts(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Flag contracts with escalation terms that have no cap — risk indicator."""
    results = await service.get_uncapped_escalation_contracts(session)
    return [UncappedEscalationRead(**r) for r in results]


# NOTE: clause-analysis endpoint moved to contracts router (Finding #4).
# Was: GET /costs/clause-analysis → now: GET /contracts/clause-analysis
