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
from app.shared.enums import ConfidenceLevel, ForecastBasis
from app.shared.fx import get_fx_rate_map


# ─── BudgetAllocation CRUD ───────────────────────────────────────────────────


async def list_budgets(
    session: AsyncSession,
    fiscal_year: int | None = None,
) -> list[BudgetAllocationRead]:
    return await repository.list_budget_allocations(session, fiscal_year=fiscal_year)


async def get_budget(session: AsyncSession, budget_id: uuid.UUID) -> BudgetAllocation:
    """Return the ORM object — used internally for mutation operations."""
    allocation = await repository.get_budget_allocation(session, budget_id)
    if not allocation:
        raise EntityNotFound("BudgetAllocation", str(budget_id))
    return allocation


async def create_budget(
    session: AsyncSession,
    body: BudgetAllocationCreate,
    current_user: CurrentUser,
) -> BudgetAllocationRead:
    from app.domains.taxonomy.models import TaxonomyLicenseStructure, TaxonomyPricingModel
    from app.domains.taxonomy.service import validate_taxonomy_code as _validate_tax
    if body.pricing_model is not None:
        await _validate_tax(session, TaxonomyPricingModel, body.pricing_model, "pricing_model")
    if body.license_structure is not None:
        await _validate_tax(session, TaxonomyLicenseStructure, body.license_structure, "license_structure")
    return await repository.create_budget_allocation(session, body)


async def update_budget(
    session: AsyncSession,
    budget_id: uuid.UUID,
    body: BudgetAllocationUpdate,
    current_user: CurrentUser,
) -> BudgetAllocationRead:
    from app.domains.taxonomy.models import TaxonomyLicenseStructure, TaxonomyPricingModel
    from app.domains.taxonomy.service import validate_taxonomy_code as _validate_tax
    if body.pricing_model is not None:
        await _validate_tax(session, TaxonomyPricingModel, body.pricing_model, "pricing_model")
    if body.license_structure is not None:
        await _validate_tax(session, TaxonomyLicenseStructure, body.license_structure, "license_structure")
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
    current_user: CurrentUser | None = None,
) -> BudgetVsActualRead:
    """Compute aggregate budget vs. committed spend for the fiscal year."""
    tenant_id = current_user.tenant_id if current_user else None
    allocations = await repository.list_budget_allocations(session, fiscal_year=fiscal_year)
    committed_by_bu = await repository.get_total_committed_spend(
        session, reporting_currency=reporting_currency, tenant_id=tenant_id
    )
    forecast_by_bu = await repository.get_forecast_totals_by_bu(
        session, fiscal_year, reporting_currency=reporting_currency, tenant_id=tenant_id
    )

    # FX-convert allocation budgets to reporting_currency
    # R-CST-01: exclude allocations whose currency has no FX rate — never silently
    # treat unconvertible amounts as 1:1 (that would inflate total_budget).
    fx_map: dict[str, Decimal] = {}
    if tenant_id:
        fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)

    total_budget = 0.0
    unconverted_count = 0
    unconverted_currencies: set[str] = set()
    for a in allocations:
        if a.currency_code == reporting_currency:
            total_budget += float(a.budget_amount)
        else:
            rate = fx_map.get(a.currency_code)
            if rate is None:
                unconverted_count += 1
                unconverted_currencies.add(a.currency_code)
            else:
                total_budget += float(a.budget_amount * rate)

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
        unconverted_count=unconverted_count,
        unconverted_currencies=sorted(unconverted_currencies),
    )


async def get_budget_variance_by_bu(
    session: AsyncSession,
    fiscal_year: int,
    reporting_currency: str = "USD",
    current_user: CurrentUser | None = None,
) -> list[BudgetVarianceByBuRead]:
    """Compute budget variance per business unit for the fiscal year."""
    tenant_id = current_user.tenant_id if current_user else None
    allocations = await repository.list_budget_allocations(session, fiscal_year=fiscal_year)
    committed_by_bu = await repository.get_total_committed_spend(
        session, reporting_currency=reporting_currency, tenant_id=tenant_id
    )
    forecast_by_bu = await repository.get_forecast_totals_by_bu(
        session, fiscal_year, reporting_currency=reporting_currency, tenant_id=tenant_id
    )

    # FX-convert allocation budgets to reporting_currency
    # R-CST-01: exclude allocations whose currency has no FX rate — never silently
    # treat unconvertible amounts as 1:1 (that would inflate per-BU budget figures).
    fx_map: dict[str, Decimal] = {}
    if tenant_id:
        fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)

    # Build BU-keyed map of allocations
    bu_budgets: dict[str | None, BudgetAllocationRead] = {}
    company_wide: BudgetAllocationRead | None = None
    for alloc in allocations:
        bu_key = str(alloc.business_unit_id) if alloc.business_unit_id else None
        if bu_key is None:
            company_wide = alloc
        else:
            bu_budgets[bu_key] = alloc

    # Collect all BU IDs that appear in spending data
    all_bu_ids = set(committed_by_bu.keys()) | set(forecast_by_bu.keys()) | set(bu_budgets.keys())

    rows: list[BudgetVarianceByBuRead] = []
    for bu_id in sorted(all_bu_ids, key=lambda x: x or ""):
        budget_alloc = bu_budgets.get(bu_id) or company_wide
        if budget_alloc:
            if budget_alloc.currency_code == reporting_currency:
                budget_amount = float(budget_alloc.budget_amount)
            else:
                rate = fx_map.get(budget_alloc.currency_code)
                # R-CST-01: if no rate exists, treat budget as 0 (unconvertible)
                budget_amount = float(budget_alloc.budget_amount * rate) if rate is not None else 0.0
        else:
            budget_amount = 0.0
        bu_name = (
            budget_alloc.business_unit_name
            if budget_alloc and budget_alloc.business_unit_id is not None
            else ("Company-Wide" if budget_alloc else "Unknown")
        )

        actual = float(committed_by_bu.get(bu_id or "", Decimal("0")))
        # Distinguish "no forecast record exists" (use actual as proxy) from
        # "forecast record exists but amount is genuinely zero" (use 0, not actual).
        raw_forecast = forecast_by_bu.get(bu_id or "", None)
        forecast = float(raw_forecast) if raw_forecast is not None else actual
        variance = forecast - budget_amount
        variance_pct = (variance / budget_amount * 100) if budget_amount > 0 else 0.0

        # Business rule: ≤0% → under; 0–15% → on_track; >15% → over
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
    current_user: CurrentUser | None = None,
) -> BudgetSummaryRead:
    """Full budget summary with per-BU breakdown."""
    vs_actual = await get_budget_vs_actual(session, fiscal_year, reporting_currency, current_user)
    by_bu = await get_budget_variance_by_bu(session, fiscal_year, reporting_currency, current_user)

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
        unconverted_count=vs_actual.unconverted_count,
        unconverted_currencies=vs_actual.unconverted_currencies,
    )


async def get_chargeback_view(
    session: AsyncSession,
    reporting_currency: str = "USD",
    current_user: CurrentUser | None = None,
) -> list[ChargebackLineRead]:
    """Spend allocated to cost centres (BUs) for finance reporting."""
    from sqlalchemy import func, select
    from app.domains.contracts.models import Subscription
    from app.domains.tenants.models import BusinessUnit
    from app.domains.reporting.repository import _latest_fx_rate_subquery, _normalised_cost_expr

    tenant_id = current_user.tenant_id if current_user else None
    fx = _latest_fx_rate_subquery(reporting_currency, tenant_id=tenant_id)

    q = (
        select(
            Subscription.business_unit_id,
            BusinessUnit.unit_name.label("business_unit_name"),
            func.count(Subscription.subscription_id).label("sub_count"),
            func.sum(_normalised_cost_expr(fx)).label("total_cost"),
        )
        .outerjoin(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .outerjoin(fx, Subscription.currency_code == fx.c.from_currency)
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


# ─── Pricing Model / License Structure Analytics ─────────────────────────────


async def get_chargeback_by_license_structure(
    session: AsyncSession,
    reporting_currency: str = "USD",
    current_user: CurrentUser | None = None,
) -> list[ChargebackByLicenseRead]:
    """Spend per business unit broken down by effective license structure."""
    tenant_id = current_user.tenant_id if current_user else None
    return await repository.get_chargeback_by_license_structure(
        session, reporting_currency=reporting_currency, tenant_id=tenant_id
    )


async def get_budget_by_pricing_model(
    session: AsyncSession,
    fiscal_year: int,
    reporting_currency: str = "USD",
    current_user: CurrentUser | None = None,
) -> list[BudgetByPricingModelRead]:
    """Committed and forecast spend grouped by effective pricing model."""
    tenant_id = current_user.tenant_id if current_user else None
    return await repository.get_committed_spend_by_pricing_model(
        session,
        fiscal_year,
        reporting_currency=reporting_currency,
        tenant_id=tenant_id,
    )


async def get_budget_by_license_structure(
    session: AsyncSession,
    fiscal_year: int,
    reporting_currency: str = "USD",
    current_user: CurrentUser | None = None,
) -> list[BudgetByLicenseStructureRead]:
    """Committed and forecast spend grouped by effective license structure."""
    tenant_id = current_user.tenant_id if current_user else None
    return await repository.get_committed_spend_by_license_structure(
        session,
        fiscal_year,
        reporting_currency=reporting_currency,
        tenant_id=tenant_id,
    )


# ─── SpendForecast Generation ────────────────────────────────────────────────


def _find_budget_escalation_term(terms, contract_year: int):
    """Find the escalation term applicable to a specific contract year.

    Mirrors frontend findBestTerm: prefer bounded terms (applies_until_year set)
    over open-ended, then pick the highest applies_from_year (narrowest match).
    """
    matches = [
        t for t in terms
        if (t.applies_from_year or 1) <= contract_year
        and (t.applies_until_year is None or t.applies_until_year >= contract_year)
    ]
    if not matches:
        return None
    bounded = [t for t in matches if t.applies_until_year is not None]
    pool = bounded if bounded else matches
    return max(pool, key=lambda t: t.applies_from_year or 1)


def _budget_escalation_rate(term, cpi: float) -> float | None:
    """Compute effective escalation rate % for a term.

    Returns None when the rate is indeterminate (NONE type, unknown custom rate,
    unrecognised type) — the caller must skip the year entirely so that cap/floor
    are not applied against a meaningless 0% rate.
    """
    esc_type = term.escalation_type
    if hasattr(esc_type, "value"):
        esc_type = esc_type.value
    if esc_type == "FIXED_PERCENTAGE":
        return float(term.fixed_rate_pct) if term.fixed_rate_pct is not None else None
    if esc_type == "CPI_PLUS":
        return cpi + float(term.cpi_spread_pct or 0)
    if esc_type == "CPI_ONLY":
        return cpi
    if esc_type == "NONE":
        return None
    if esc_type in ("NEGOTIATED", "CUSTOM"):
        return float(term.fixed_rate_pct) if term.fixed_rate_pct is not None else None
    return None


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
    from app.domains.tenants.service import get_configuration

    from sqlalchemy import or_
    from app.domains.vendors.models import VendorProduct  # cross-domain JOIN dependency

    tenant_id = current_user.tenant_id
    config = await get_configuration(session, tenant_id)
    cpi = float(config.cpi_estimate_pct)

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

    # Batch-fetch VendorProduct rows for effective pricing_model / license_structure fallback
    product_ids = list({sub.product_id for sub in subscriptions})
    product_map: dict = {}
    if product_ids:
        prod_rows = (await session.execute(
            select(VendorProduct.product_id, VendorProduct.pricing_model, VendorProduct.license_structure)
            .where(VendorProduct.product_id.in_(product_ids))
        )).all()
        product_map = {row.product_id: row for row in prod_rows}

    # Pricing models where usage/volume drives costs independently of escalation rate —
    # HIGH confidence is not appropriate even when contractual terms exist.
    _VARIABLE_COST_MODELS = frozenset({
        "USAGE_BASED", "PER_API_CALL", "TIERED", "EXCHANGE_REDISTRIBUTOR_FEE",
    })

    from datetime import date
    today_year = date.today().year

    count = 0
    for sub in subscriptions:
        # GAP 2: nothing to forecast without a known current fee — exclude rather
        # than silently treat an unknown fee as zero cost.
        if sub.annual_cost is None:
            continue

        # Effective pricing_model/license_structure: sub override ?? product default
        product = product_map.get(sub.product_id)
        effective_pm = sub.pricing_model or (product.pricing_model if product else None)
        effective_ls = sub.license_structure or (product.license_structure if product else None)

        # Determine contract start year to calculate target year offset
        contract_start_year = sub.contract.contract_start_date.year if sub.contract else fiscal_year
        year_offset = fiscal_year - contract_start_year + 1

        # Current contract year — sub.annual_cost already reflects escalation up to now
        current_contract_year = today_year - contract_start_year + 1

        # Find applicable escalation terms
        escalation_q = (
            select(ContractEscalationTerm)
            .where(
                ContractEscalationTerm.contract_id == sub.contract_id,
                ContractEscalationTerm.deleted_at.is_(None),
                ContractEscalationTerm.applies_from_year <= year_offset,
            )
        )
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
            # Compound forward only from current contract year to target —
            # sub.annual_cost already includes past escalation.
            projected = float(base_cost)
            found_contractual = False
            for yr in range(current_contract_year + 1, year_offset + 1):
                term = _find_budget_escalation_term(escalation_terms, yr)
                if term is None:
                    continue
                rate = _budget_escalation_rate(term, cpi)
                if rate is not None:
                    found_contractual = True
                    step = projected * (1 + rate / 100)
                    if term.cap_pct is not None:
                        max_step = projected * (1 + float(term.cap_pct) / 100)
                        step = min(step, max_step)
                    if term.floor_pct is not None:
                        min_step = projected * (1 + float(term.floor_pct) / 100)
                        step = max(step, min_step)
                    projected = step
            if found_contractual:
                base_cost = Decimal(str(round(projected, 2)))
                forecast_basis = ForecastBasis.CONTRACTUAL
                # Pricing-model-aware confidence: variable-cost models cannot be
                # HIGH even with contractual escalation terms because usage volume
                # drives actual cost independently of the contracted unit-price rate.
                if effective_pm in _VARIABLE_COST_MODELS:
                    confidence = ConfidenceLevel.MEDIUM
                else:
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
            pricing_model=effective_pm,
            license_structure=effective_ls,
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
    from sqlalchemy import select
    from app.domains.contracts.models import Subscription  # cross-domain JOIN dependency
    from app.domains.vendors import service as vendor_service
    from app.domains.vendors.schemas import VendorProcurementIntelRef

    forecasts = await repository.list_forecasts(session, fiscal_year=fiscal_year)
    if not forecasts:
        return []

    # Batch-fetch subscription annual costs for uplift computation
    sub_ids = [f.subscription_id for f in forecasts]
    sub_rows = (await session.execute(
        select(Subscription.subscription_id, Subscription.annual_cost)
        .where(Subscription.subscription_id.in_(sub_ids))
    )).all()
    sub_cost_map = {row.subscription_id: row.annual_cost for row in sub_rows}

    # Collect unique vendor_ids and batch-fetch procurement intel
    vendor_ids: set[uuid.UUID] = set()
    for f in forecasts:
        if f.vendor_id:
            vendor_ids.add(f.vendor_id)

    vendor_intel: dict[uuid.UUID, VendorProcurementIntelRef] = {}
    for vid in vendor_ids:
        intel = await vendor_service.get_vendor_procurement_intel(session, vid)
        if intel:
            vendor_intel[vid] = intel

    enriched: list[SpendForecastRead] = []
    for f in forecasts:
        dto = f  # already a SpendForecastRead from the JOIN-based repo function

        fvid = f.vendor_id
        if fvid and fvid in vendor_intel:
            intel = vendor_intel[fvid]
            dto = dto.model_copy(update={
                "vendor_annual_uplift_low": intel.typical_annual_uplift_low,
                "vendor_annual_uplift_high": intel.typical_annual_uplift_high,
            })

            base_cost = float(sub_cost_map.get(f.subscription_id) or 0)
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
    """Compare projected increase against vendor uplift band.

    Checks each bound independently — a known upper bound should still
    trigger a warning even when the lower bound is unavailable.
    """
    if uplift_low is None and uplift_high is None:
        return None
    low = float(uplift_low) if uplift_low is not None else None
    high = float(uplift_high) if uplift_high is not None else None
    low_label = f"{low}%" if low is not None else "?"
    high_label = f"{high}%" if high is not None else "?"
    if high is not None and increase_pct > high:
        return (
            f"Projected increase ({increase_pct}%) exceeds vendor's "
            f"typical uplift band ({low_label}–{high_label}). "
            f"Budget may be over-provisioned."
        )
    if low is not None and increase_pct < low:
        return (
            f"Projected increase ({increase_pct}%) is below vendor's "
            f"typical uplift band ({low_label}–{high_label}). "
            f"Risk of budget shortfall at renewal."
        )
    return None


async def get_forecast_with_scenario(
    session: AsyncSession,
    fiscal_year: int,
    scenario_id: uuid.UUID,
    reporting_currency: str = "USD",
    current_user: CurrentUser | None = None,
) -> dict:
    """Forecast adjusted for scenario savings projections.

    Returns baseline forecast total and scenario-adjusted total.
    """
    from sqlalchemy import select
    from app.domains.scenarios.models import OptimisationScenario


    tenant_id = current_user.tenant_id if current_user else None
    fx_map: dict[str, Decimal] = {}
    if tenant_id:
        fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)

    forecasts = await repository.list_forecasts(session, fiscal_year=fiscal_year)
    baseline = sum(
        float(f.forecast_amount * fx_map.get(f.currency_code, Decimal("1")))
        for f in forecasts
    )

    # Fetch scenario savings
    q = select(OptimisationScenario).where(
        OptimisationScenario.scenario_id == scenario_id,
        OptimisationScenario.deleted_at.is_(None),
    )
    result = await session.execute(q)
    scenario = result.scalar_one_or_none()

    scenario_savings = 0.0
    if scenario:
        raw_savings = float(scenario.estimated_annual_savings or 0)
        # FX-convert savings to reporting_currency — scenario may be in a
        # different currency than the FX-normalised baseline.
        savings_currency = scenario.currency_code or reporting_currency
        savings_fx = fx_map.get(savings_currency, Decimal("1"))
        scenario_savings = raw_savings * float(savings_fx)

    return {
        "fiscal_year": fiscal_year,
        "reporting_currency": reporting_currency,
        "baseline_forecast": round(baseline, 2),
        "scenario_adjusted_forecast": round(baseline - scenario_savings, 2),
        "scenario_savings": round(scenario_savings, 2),
        "scenario_name": scenario.scenario_name if scenario else None,
    }
