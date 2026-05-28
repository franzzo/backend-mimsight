"""Budget & Forecast API endpoints — Phase 6."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.budget import service
from app.domains.budget.schemas import (
    BudgetAllocationCreate,
    BudgetAllocationRead,
    BudgetAllocationUpdate,
    BudgetByLicenseStructureRead,
    BudgetByPricingModelRead,
    BudgetSummaryRead,
    BudgetVsActualRead,
    BudgetVarianceByBuRead,
    ChargebackByLicenseRead,
    ChargebackLineRead,
    SpendForecastRead,
)
from app.shared.schemas import MessageResponse

budget_router = APIRouter(prefix="/budgets", tags=["budgets"])
forecast_router = APIRouter(prefix="/costs/forecast", tags=["forecasts"])


# ─── Budget CRUD ─────────────────────────────────────────────────────────────


@budget_router.get("", response_model=list[BudgetAllocationRead])
async def list_budgets(
    fiscal_year: int | None = Query(None, ge=2000, le=2100),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List budget allocations for the tenant, optionally filtered by fiscal year."""
    return await service.list_budgets(session, fiscal_year=fiscal_year)


@budget_router.post("", response_model=BudgetAllocationRead, status_code=201)
async def create_budget(
    body: BudgetAllocationCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create a budget allocation for a fiscal year."""
    allocation = await service.create_budget(session, body, current_user)
    await session.commit()
    return allocation


@budget_router.put("/{budget_id}", response_model=BudgetAllocationRead)
async def update_budget(
    budget_id: UUID,
    body: BudgetAllocationUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a budget allocation (e.g., approve, lock, adjust amount)."""
    allocation = await service.update_budget(session, budget_id, body, current_user)
    await session.commit()
    return allocation


@budget_router.delete("/{budget_id}", response_model=MessageResponse)
async def delete_budget(
    budget_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await service.delete_budget(session, budget_id, current_user)
    await session.commit()
    return MessageResponse(detail="Budget allocation deleted")


# ─── Budget Analytics ────────────────────────────────────────────────────────


@budget_router.get("/summary", response_model=BudgetSummaryRead)
async def get_budget_summary(
    fiscal_year: int = Query(..., ge=2000, le=2100),
    reporting_currency: str = Query("USD", min_length=3, max_length=3),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Budget vs. actual summary with per-BU breakdown for a fiscal year."""
    return await service.get_budget_summary(session, fiscal_year, reporting_currency, current_user)


@budget_router.get("/variance", response_model=list[BudgetVarianceByBuRead])
async def get_budget_variance(
    fiscal_year: int = Query(..., ge=2000, le=2100),
    reporting_currency: str = Query("USD", min_length=3, max_length=3),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Budget variance per business unit for a fiscal year."""
    return await service.get_budget_variance_by_bu(session, fiscal_year, reporting_currency, current_user)


@budget_router.get("/by-pricing-model", response_model=list[BudgetByPricingModelRead])
async def get_budget_by_pricing_model(
    fiscal_year: int = Query(..., ge=2000, le=2100),
    reporting_currency: str = Query("USD", min_length=3, max_length=3),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Committed and forecast spend broken down by effective pricing model."""
    return await service.get_budget_by_pricing_model(session, fiscal_year, reporting_currency, current_user)


@budget_router.get("/by-license-structure", response_model=list[BudgetByLicenseStructureRead])
async def get_budget_by_license_structure(
    fiscal_year: int = Query(..., ge=2000, le=2100),
    reporting_currency: str = Query("USD", min_length=3, max_length=3),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Committed and forecast spend broken down by effective license structure."""
    return await service.get_budget_by_license_structure(session, fiscal_year, reporting_currency, current_user)


@budget_router.get("/chargeback", response_model=list[ChargebackLineRead])
async def get_chargeback_view(
    reporting_currency: str = Query("USD", min_length=3, max_length=3),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Spend allocated to cost centres for finance chargeback reporting."""
    return await service.get_chargeback_view(session, reporting_currency, current_user)


@budget_router.get("/chargeback-by-license-structure", response_model=list[ChargebackByLicenseRead])
async def get_chargeback_by_license_structure(
    reporting_currency: str = Query("USD", min_length=3, max_length=3),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Chargeback spend per business unit broken down by effective license structure.

    Allows finance teams to distinguish ENTERPRISE_WIDE costs (typically pro-rated
    across all BUs) from NAMED_USER / INTERNAL_USE_ONLY costs (charged to the
    owning BU directly).
    """
    return await service.get_chargeback_by_license_structure(session, reporting_currency, current_user)


# ─── Spend Forecasts ─────────────────────────────────────────────────────────


@forecast_router.get("/records", response_model=list[SpendForecastRead])
async def list_forecasts(
    fiscal_year: int | None = Query(None, ge=2000, le=2100),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List spend forecast records enriched with vendor uplift band calibration."""
    return await service.list_forecasts_enriched(session, fiscal_year=fiscal_year)


@forecast_router.post("/generate", response_model=dict, status_code=200)
async def generate_forecasts(
    fiscal_year: int = Query(..., ge=2000, le=2100),
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Trigger batch forecast computation for all active subscriptions.

    Uses ContractEscalationTerm data where available, otherwise falls
    back to current annual_cost as the forecast.
    """
    count = await service.generate_forecasts(session, fiscal_year, current_user)
    await session.commit()
    return {"fiscal_year": fiscal_year, "forecasts_generated": count}


@forecast_router.get("/scenario", response_model=dict)
async def get_forecast_with_scenario(
    fiscal_year: int = Query(..., ge=2000, le=2100),
    scenario_id: UUID = Query(...),
    reporting_currency: str = Query("USD", min_length=3, max_length=3),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Forecast adjusted for a scenario's projected savings."""
    return await service.get_forecast_with_scenario(
        session, fiscal_year, scenario_id, reporting_currency, current_user
    )
