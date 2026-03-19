"""Database queries for BudgetAllocation and SpendForecast."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.budget.models import BudgetAllocation, SpendForecast
from app.domains.budget.schemas import BudgetAllocationCreate, BudgetAllocationUpdate
from app.domains.costs.models import TenantFxRate  # cross-domain JOIN dependency
from app.domains.reporting.repository import _latest_fx_rate_subquery, _normalised_cost_expr


# ─── BudgetAllocation CRUD ───────────────────────────────────────────────────


async def list_budget_allocations(
    session: AsyncSession,
    fiscal_year: int | None = None,
) -> list[BudgetAllocation]:
    """List all budget allocations for the session tenant."""
    q = select(BudgetAllocation).where(BudgetAllocation.deleted_at.is_(None))
    if fiscal_year is not None:
        q = q.where(BudgetAllocation.fiscal_year == fiscal_year)
    q = q.order_by(BudgetAllocation.fiscal_year.desc(), BudgetAllocation.created_at)
    result = await session.execute(q)
    return list(result.scalars().all())


async def get_budget_allocation(
    session: AsyncSession, budget_id: uuid.UUID
) -> BudgetAllocation | None:
    q = select(BudgetAllocation).where(
        BudgetAllocation.budget_id == budget_id,
        BudgetAllocation.deleted_at.is_(None),
    )
    result = await session.execute(q)
    return result.scalar_one_or_none()


async def create_budget_allocation(
    session: AsyncSession, body: BudgetAllocationCreate
) -> BudgetAllocation:
    allocation = BudgetAllocation(**body.model_dump())
    session.add(allocation)
    await session.flush()
    result = await session.execute(select(BudgetAllocation).where(BudgetAllocation.budget_id == allocation.budget_id))
    return result.scalar_one()


async def update_budget_allocation(
    session: AsyncSession,
    allocation: BudgetAllocation,
    body: BudgetAllocationUpdate,
) -> BudgetAllocation:
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(allocation, field, value)
    allocation.updated_at = datetime.now(timezone.utc)
    await session.flush()
    await session.refresh(allocation)
    return allocation


async def delete_budget_allocation(
    session: AsyncSession, allocation: BudgetAllocation
) -> None:
    allocation.deleted_at = datetime.now(timezone.utc)
    await session.flush()


# ─── SpendForecast CRUD ───────────────────────────────────────────────────────


async def list_forecasts(
    session: AsyncSession,
    fiscal_year: int | None = None,
) -> list[SpendForecast]:
    """List all spend forecasts for the session tenant."""
    q = select(SpendForecast)
    if fiscal_year is not None:
        q = q.where(SpendForecast.fiscal_year == fiscal_year)
    q = q.order_by(SpendForecast.fiscal_year.desc(), SpendForecast.computed_at.desc())
    result = await session.execute(q)
    return list(result.scalars().all())


async def upsert_forecast(
    session: AsyncSession,
    subscription_id: uuid.UUID,
    fiscal_year: int,
    forecast_amount: Decimal,
    currency_code: str,
    forecast_basis,
    confidence,
    tenant_id: uuid.UUID,
) -> SpendForecast:
    """Insert or update a forecast for a subscription/fiscal_year pair."""
    q = select(SpendForecast).where(
        SpendForecast.subscription_id == subscription_id,
        SpendForecast.fiscal_year == fiscal_year,
        SpendForecast.tenant_id == tenant_id,
    )
    result = await session.execute(q)
    forecast = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if forecast is None:
        forecast = SpendForecast(
            subscription_id=subscription_id,
            fiscal_year=fiscal_year,
            forecast_amount=forecast_amount,
            currency_code=currency_code,
            forecast_basis=forecast_basis,
            confidence=confidence,
            computed_at=now,
            tenant_id=tenant_id,
        )
        session.add(forecast)
    else:
        forecast.forecast_amount = forecast_amount
        forecast.currency_code = currency_code
        forecast.forecast_basis = forecast_basis
        forecast.confidence = confidence
        forecast.computed_at = now

    await session.flush()
    await session.refresh(forecast)
    return forecast


# ─── Aggregation Queries ─────────────────────────────────────────────────────


async def get_total_committed_spend(
    session: AsyncSession,
    *,
    reporting_currency: str,
    tenant_id: "UUID | None" = None,
) -> dict[str, Decimal]:
    """Get total committed spend per BU (current annual_cost of active subscriptions).

    Costs are FX-normalised to ``reporting_currency`` via TenantFxRate.

    Returns: {business_unit_id_str: total_annual_cost}
    """
    from app.domains.contracts.models import Subscription

    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    q = (
        select(
            Subscription.business_unit_id,
            func.sum(_normalised_cost_expr(fx)).label("total_cost"),
        )
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
        .where(Subscription.deleted_at.is_(None))
        .group_by(Subscription.business_unit_id)
    )
    result = await session.execute(q)
    return {
        str(row.business_unit_id): row.total_cost or Decimal("0")
        for row in result.all()
    }


async def get_forecast_totals_by_bu(
    session: AsyncSession,
    fiscal_year: int,
    *,
    reporting_currency: str,
    tenant_id: "UUID | None" = None,
) -> dict[str, Decimal]:
    """Get total forecast spend per BU for a fiscal year.

    Forecast amounts are FX-normalised to ``reporting_currency`` via TenantFxRate.
    """
    from app.domains.contracts.models import Subscription

    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)
    q = (
        select(
            Subscription.business_unit_id,
            func.sum(_normalised_cost_expr(fx, SpendForecast.forecast_amount)).label("total_forecast"),
        )
        .join(SpendForecast, SpendForecast.subscription_id == Subscription.subscription_id)
        .outerjoin(fx, SpendForecast.currency_code == fx.c.from_currency)
        .where(
            SpendForecast.fiscal_year == fiscal_year,
            Subscription.deleted_at.is_(None),
        )
        .group_by(Subscription.business_unit_id)
    )
    result = await session.execute(q)
    return {
        str(row.business_unit_id): row.total_forecast or Decimal("0")
        for row in result.all()
    }
