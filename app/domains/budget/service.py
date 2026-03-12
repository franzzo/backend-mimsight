"""Business logic for BudgetAllocation and SpendForecast."""

import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFound
from app.core.security import CurrentUser
from app.domains.budget import repository
from app.domains.budget.models import BudgetAllocation
from app.domains.budget.schemas import (
    BudgetAllocationCreate,
    BudgetAllocationUpdate,
    BudgetSummaryRead,
    BudgetVsActualRead,
    BudgetVarianceByBuRead,
    ChargebackLineRead,
    SpendForecastRead,
)
from app.shared.enums import ConfidenceLevel, ForecastBasis


# ─── BudgetAllocation CRUD ───────────────────────────────────────────────────


async def list_budgets(
    session: AsyncSession,
    fiscal_year: int | None = None,
) -> list[BudgetAllocation]:
    return await repository.list_budget_allocations(session, fiscal_year=fiscal_year)


async def get_budget(session: AsyncSession, budget_id: uuid.UUID) -> BudgetAllocation:
    allocation = await repository.get_budget_allocation(session, budget_id)
    if not allocation:
        raise EntityNotFound("BudgetAllocation", str(budget_id))
    return allocation


async def create_budget(
    session: AsyncSession,
    body: BudgetAllocationCreate,
    current_user: CurrentUser,
) -> BudgetAllocation:
    return await repository.create_budget_allocation(session, body)


async def update_budget(
    session: AsyncSession,
    budget_id: uuid.UUID,
    body: BudgetAllocationUpdate,
    current_user: CurrentUser,
) -> BudgetAllocation:
    allocation = await get_budget(session, budget_id)
    return await repository.update_budget_allocation(session, allocation, body)


async def delete_budget(
    session: AsyncSession,
    budget_id: uuid.UUID,
    current_user: CurrentUser,
) -> None:
    allocation = await get_budget(session, budget_id)
    await repository.delete_budget_allocation(session, allocation)


# ─── Budget vs. Actual Analytics ─────────────────────────────────────────────


async def get_budget_vs_actual(
    session: AsyncSession,
    fiscal_year: int,
    reporting_currency: str = "USD",
) -> BudgetVsActualRead:
    """Compute aggregate budget vs. committed spend for the fiscal year."""
    allocations = await repository.list_budget_allocations(session, fiscal_year=fiscal_year)
    committed_by_bu = await repository.get_total_committed_spend(session)
    forecast_by_bu = await repository.get_forecast_totals_by_bu(session, fiscal_year)

    total_budget = sum(float(a.budget_amount) for a in allocations)
    total_committed = sum(float(v) for v in committed_by_bu.values())
    total_forecast = sum(float(v) for v in forecast_by_bu.values()) or total_committed

    headroom = total_budget - total_forecast
    variance_pct = (
        ((total_forecast - total_budget) / total_budget * 100)
        if total_budget > 0
        else 0.0
    )

    return BudgetVsActualRead(
        fiscal_year=fiscal_year,
        reporting_currency=reporting_currency,
        total_budget=total_budget,
        total_committed=total_committed,
        total_forecast=total_forecast,
        headroom=headroom,
        variance_pct=round(variance_pct, 2),
        is_over_budget=total_forecast > total_budget,
    )


async def get_budget_variance_by_bu(
    session: AsyncSession,
    fiscal_year: int,
    reporting_currency: str = "USD",
) -> list[BudgetVarianceByBuRead]:
    """Compute budget variance per business unit for the fiscal year."""
    allocations = await repository.list_budget_allocations(session, fiscal_year=fiscal_year)
    committed_by_bu = await repository.get_total_committed_spend(session)
    forecast_by_bu = await repository.get_forecast_totals_by_bu(session, fiscal_year)

    # Build BU-keyed map of allocations
    bu_budgets: dict[str | None, BudgetAllocation] = {}
    company_wide: BudgetAllocation | None = None
    for alloc in allocations:
        bu_key = str(alloc.business_unit_id) if alloc.business_unit_id else None
        if bu_key is None:
            company_wide = alloc
        else:
            bu_budgets[bu_key] = alloc

    # Collect all BU IDs that appear in spending data
    all_bu_ids = set(committed_by_bu.keys()) | set(forecast_by_bu.keys()) | set(bu_budgets.keys())

    rows: list[BudgetVarianceByBuRead] = []
    for bu_id in sorted(all_bu_ids):
        budget_alloc = bu_budgets.get(bu_id) or company_wide
        budget_amount = float(budget_alloc.budget_amount) if budget_alloc else 0.0
        bu_name = (
            budget_alloc.business_unit_name
            if budget_alloc and budget_alloc.business_unit_id is not None
            else ("Company-Wide" if budget_alloc else "Unknown")
        )

        actual = float(committed_by_bu.get(bu_id, Decimal("0")))
        forecast = float(forecast_by_bu.get(bu_id, Decimal("0"))) or actual
        variance = forecast - budget_amount
        variance_pct = (variance / budget_amount * 100) if budget_amount > 0 else 0.0

        if variance_pct <= 0:
            status = "under"
        elif variance_pct <= 15:
            status = "on_track"
        else:
            status = "over"

        rows.append(
            BudgetVarianceByBuRead(
                business_unit_id=bu_id,
                business_unit_name=bu_name or "Unknown",
                budget_amount=budget_amount,
                actual_spend=actual,
                forecast_spend=forecast,
                variance=round(variance, 2),
                variance_pct=round(variance_pct, 2),
                status=status,
            )
        )
    return rows


async def get_budget_summary(
    session: AsyncSession,
    fiscal_year: int,
    reporting_currency: str = "USD",
) -> BudgetSummaryRead:
    """Full budget summary with per-BU breakdown."""
    vs_actual = await get_budget_vs_actual(session, fiscal_year, reporting_currency)
    by_bu = await get_budget_variance_by_bu(session, fiscal_year, reporting_currency)

    return BudgetSummaryRead(
        fiscal_year=vs_actual.fiscal_year,
        reporting_currency=vs_actual.reporting_currency,
        total_budget=vs_actual.total_budget,
        total_committed=vs_actual.total_committed,
        total_forecast=vs_actual.total_forecast,
        headroom=vs_actual.headroom,
        variance_pct=vs_actual.variance_pct,
        is_over_budget=vs_actual.is_over_budget,
        by_business_unit=by_bu,
    )


async def get_chargeback_view(
    session: AsyncSession,
    reporting_currency: str = "USD",
) -> list[ChargebackLineRead]:
    """Spend allocated to cost centres (BUs) for finance reporting."""
    from sqlalchemy import func, select
    from app.domains.contracts.models import Subscription
    from app.domains.tenants.models import BusinessUnit

    q = (
        select(
            Subscription.business_unit_id,
            BusinessUnit.unit_name.label("business_unit_name"),
            func.count(Subscription.subscription_id).label("sub_count"),
            func.sum(Subscription.annual_cost).label("total_cost"),
        )
        .outerjoin(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .where(Subscription.deleted_at.is_(None))
        .group_by(Subscription.business_unit_id, BusinessUnit.unit_name)
    )
    result = await session.execute(q)
    rows_raw = result.all()

    total_all = sum(float(r.total_cost or 0) for r in rows_raw)

    rows: list[ChargebackLineRead] = []
    for row in sorted(rows_raw, key=lambda r: float(r.total_cost or 0), reverse=True):
        total_cost = float(row.total_cost or 0)
        rows.append(
            ChargebackLineRead(
                business_unit_id=str(row.business_unit_id) if row.business_unit_id else None,
                business_unit_name=row.business_unit_name or "Unassigned",
                subscription_count=row.sub_count or 0,
                total_annual_spend=total_cost,
                reporting_currency=reporting_currency,
                pct_of_total=round((total_cost / total_all * 100) if total_all > 0 else 0.0, 2),
            )
        )
    return rows


# ─── SpendForecast Generation ────────────────────────────────────────────────


async def generate_forecasts(
    session: AsyncSession,
    fiscal_year: int,
    current_user: CurrentUser,
) -> int:
    """Batch-compute spend forecasts for all active subscriptions.

    Uses ContractEscalationTerm data when available (CONTRACTUAL),
    otherwise falls back to current annual_cost (ESTIMATED).

    Returns the number of forecast records created/updated.
    """
    from sqlalchemy import select
    from app.domains.contracts.models import Contract, ContractEscalationTerm, Subscription
    from app.shared.enums import SubscriptionStatus

    tenant_id = current_user.tenant_id

    # Fetch all active subscriptions with their contracts
    q = (
        select(Subscription)
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status == SubscriptionStatus.ACTIVE,
        )
    )
    result = await session.execute(q)
    subscriptions = list(result.scalars().all())

    count = 0
    for sub in subscriptions:
        # Determine contract start year to calculate target year offset
        contract_start_year = sub.contract.contract_start_date.year if sub.contract else fiscal_year
        year_offset = fiscal_year - contract_start_year + 1

        # Find applicable escalation terms
        escalation_q = (
            select(ContractEscalationTerm)
            .where(
                ContractEscalationTerm.contract_id == sub.contract_id,
                ContractEscalationTerm.deleted_at.is_(None),
                ContractEscalationTerm.applies_from_year <= year_offset,
            )
        )
        # Filter where applies_until_year is null OR >= year_offset
        from sqlalchemy import or_
        escalation_q = escalation_q.where(
            or_(
                ContractEscalationTerm.applies_until_year.is_(None),
                ContractEscalationTerm.applies_until_year >= year_offset,
            )
        )
        esc_result = await session.execute(escalation_q)
        escalation_terms = list(esc_result.scalars().all())

        base_cost = sub.annual_cost
        forecast_basis = ForecastBasis.ESTIMATED
        confidence = ConfidenceLevel.MEDIUM

        if escalation_terms:
            term = escalation_terms[0]
            from app.shared.enums import EscalationType
            if term.escalation_type == EscalationType.FIXED_PERCENTAGE and term.fixed_rate_pct:
                rate = float(term.fixed_rate_pct) / 100
                escalated = float(base_cost) * (1 + rate) ** (year_offset - 1)
                if term.cap_pct:
                    max_rate = float(term.cap_pct) / 100
                    max_cost = float(base_cost) * (1 + max_rate) ** (year_offset - 1)
                    escalated = min(escalated, max_cost)
                if term.floor_pct:
                    floor_rate = float(term.floor_pct) / 100
                    min_cost = float(base_cost) * (1 + floor_rate) ** (year_offset - 1)
                    escalated = max(escalated, min_cost)
                base_cost = Decimal(str(round(escalated, 2)))
                forecast_basis = ForecastBasis.CONTRACTUAL
                confidence = ConfidenceLevel.HIGH
            elif term.escalation_type == EscalationType.NONE:
                forecast_basis = ForecastBasis.CONTRACTUAL
                confidence = ConfidenceLevel.HIGH

        await repository.upsert_forecast(
            session=session,
            subscription_id=sub.subscription_id,
            fiscal_year=fiscal_year,
            forecast_amount=base_cost,
            currency_code=sub.currency_code,
            forecast_basis=forecast_basis,
            confidence=confidence,
            tenant_id=tenant_id,
        )
        count += 1

    return count


async def list_forecasts_enriched(
    session: AsyncSession,
    fiscal_year: int | None = None,
) -> list[SpendForecastRead]:
    """List spend forecasts enriched with vendor uplift band calibration.

    For each forecast, computes the projected annual increase vs. the
    subscription's current annual_cost and compares it against the
    vendor's typical_annual_uplift_low/high band.
    """
    from app.domains.vendors import service as vendor_service
    from app.domains.vendors.schemas import VendorProcurementIntelRef

    forecasts = await repository.list_forecasts(session, fiscal_year=fiscal_year)
    if not forecasts:
        return []

    # Collect unique vendor_ids and batch-fetch procurement intel
    vendor_ids: set[uuid.UUID] = set()
    for f in forecasts:
        vid = f.vendor_id
        if vid:
            vendor_ids.add(vid)

    vendor_intel: dict[uuid.UUID, VendorProcurementIntelRef] = {}
    for vid in vendor_ids:
        intel = await vendor_service.get_vendor_procurement_intel(session, vid)
        if intel:
            vendor_intel[vid] = intel

    enriched: list[SpendForecastRead] = []
    for f in forecasts:
        dto = SpendForecastRead.model_validate(f)

        vid = f.vendor_id
        if vid and vid in vendor_intel:
            intel = vendor_intel[vid]
            dto = dto.model_copy(update={
                "vendor_annual_uplift_low": intel.typical_annual_uplift_low,
                "vendor_annual_uplift_high": intel.typical_annual_uplift_high,
            })

            # Compute projected increase % from subscription base cost
            base_cost = (
                float(f.subscription.annual_cost)
                if f.subscription and f.subscription.annual_cost
                else 0.0
            )
            if base_cost > 0:
                increase_pct = round(
                    (float(f.forecast_amount) - base_cost) / base_cost * 100, 2
                )
                warning = _compute_uplift_warning(
                    increase_pct,
                    intel.typical_annual_uplift_low,
                    intel.typical_annual_uplift_high,
                )
                dto = dto.model_copy(update={
                    "projected_annual_increase_pct": increase_pct,
                    "uplift_deviation_warning": warning,
                })

        enriched.append(dto)

    return enriched


def _compute_uplift_warning(
    increase_pct: float,
    uplift_low: Decimal | None,
    uplift_high: Decimal | None,
) -> str | None:
    """Compare projected increase against vendor uplift band."""
    if uplift_low is None or uplift_high is None:
        return None
    low = float(uplift_low)
    high = float(uplift_high)
    if increase_pct > high:
        return (
            f"Projected increase ({increase_pct}%) exceeds vendor's "
            f"typical uplift band ({low}%–{high}%)"
        )
    if increase_pct < low:
        return (
            f"Projected increase ({increase_pct}%) is below vendor's "
            f"typical uplift band ({low}%–{high}%)"
        )
    return None


async def get_forecast_with_scenario(
    session: AsyncSession,
    fiscal_year: int,
    scenario_id: uuid.UUID,
    reporting_currency: str = "USD",
) -> dict:
    """Forecast adjusted for scenario savings projections.

    Returns baseline forecast total and scenario-adjusted total.
    """
    from sqlalchemy import select
    from app.domains.scenarios.models import OptimisationScenario

    forecasts = await repository.list_forecasts(session, fiscal_year=fiscal_year)
    baseline = sum(float(f.forecast_amount) for f in forecasts)

    # Fetch scenario savings
    q = select(OptimisationScenario).where(
        OptimisationScenario.scenario_id == scenario_id,
        OptimisationScenario.deleted_at.is_(None),
    )
    result = await session.execute(q)
    scenario = result.scalar_one_or_none()

    scenario_savings = 0.0
    if scenario:
        scenario_savings = float(scenario.estimated_annual_savings or 0)

    return {
        "fiscal_year": fiscal_year,
        "reporting_currency": reporting_currency,
        "baseline_forecast": round(baseline, 2),
        "scenario_adjusted_forecast": round(baseline - scenario_savings, 2),
        "scenario_savings": round(scenario_savings, 2),
        "scenario_name": scenario.scenario_name if scenario else None,
    }
