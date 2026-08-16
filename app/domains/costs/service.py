"""Service layer for the Cost Engine.

Business rules implemented:
- R-CST-01: Cost normalisation (SYSTEM or CUSTOM FX rates, A->USD->B conversion)
- R-CST-02: Cost per user metrics (per-licensed-seat, per-active-user, premium %)
- R-CST-03: Seat reduction savings (simple + volume-discount-adjusted)
- R-CST-05: Total optimisation opportunity (seat + consolidation + dormant)
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.core.security import CurrentUser

logger = get_logger(__name__)
from app.domains.costs import repository as repo
from app.domains.vendors import service as vendor_service
from app.domains.costs.models import TenantFxRate
from app.domains.costs.schemas import (
    CostSummaryRead,
    DiscountBandAlert,
    FxRateCreate,
    NormalisedCostRead,
    OptimisationOpportunityRead,
    PerUserCostRead,
    SpendSummaryByBU,
    SpendSummaryByLicenseStructure,
    SpendSummaryByPricingModel,
    SpendSummaryByVendor,
)
from app.domains.tenants.models import TenantConfiguration
from app.core.cache import invalidate_dashboard
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import FxRateSource
from app.shared.fx import get_fx_rate_map, get_fx_vol_map

# ---------------------------------------------------------------------------
# R-CST-01  Cost Normalisation (Phase 3: temporal range lookups, no hardcoded fallbacks)
# ---------------------------------------------------------------------------


async def normalise_cost(
    session: AsyncSession,
    amount: Decimal | None,
    from_currency: str,
    to_currency: str,
    config: TenantConfiguration,
) -> tuple[Decimal | None, Decimal | None, str]:
    """Convert *amount* from one currency to another.

    Returns ``(normalised_amount, fx_rate_used, rate_source_label)``.
    If the conversion cannot be performed (missing rate), returns ``(None, None, source)``.

    Phase 3: Uses temporal range lookup via repository (no hardcoded fallback rates).
    Conversion path: direct rate first, then from_currency -> USD -> to_currency.

    GAP 2: amount may be None (subscription fee not itemized yet) — there is
    nothing to normalise, so this returns (None, None, source) immediately rather
    than letting None flow into arithmetic below.
    """
    if amount is None:
        return None, None, config.fx_rate_source.value

    if from_currency == to_currency:
        return amount, Decimal("1.000000"), config.fx_rate_source.value

    rate_source = config.fx_rate_source.value

    # Try direct rate first (temporal range lookup via repository)
    direct = await repo.get_fx_rate(session, from_currency, to_currency)
    if direct:
        normalised = (amount * direct.rate).quantize(Decimal("0.01"))
        return normalised, direct.rate, rate_source

    # Fallback: from_currency -> USD -> to_currency via composite rates
    rate_from_to_usd = await repo.get_fx_rate(session, from_currency, "USD")
    rate_usd_to_target = await repo.get_fx_rate(session, "USD", to_currency)
    if rate_from_to_usd and rate_usd_to_target:
        composite_rate = (rate_from_to_usd.rate * rate_usd_to_target.rate).quantize(
            Decimal("0.000001")
        )
        normalised = (amount * composite_rate).quantize(Decimal("0.01"))
        return normalised, composite_rate, rate_source

    # No rate found — raise explicit failure (Phase 3: no hardcoded fallbacks)
    logger.warning(
        "FX conversion failed: no rate found for %s -> %s (or via USD composite)",
        from_currency, to_currency,
    )
    return None, None, rate_source


# ---------------------------------------------------------------------------
# Cost Summary (R-CST-01 with vendor/BU breakdowns)
# ---------------------------------------------------------------------------


async def get_cost_summary(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> CostSummaryRead:
    """Build a cost summary with vendor and BU breakdowns, normalised to reporting currency.

    R-CST-01: Each subscription's cost is normalised individually before aggregation
    to avoid mixing currencies (e.g. summing USD + EUR raw values).
    """
    from app.domains.tenants.service import get_configuration, get_tenant

    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    reporting_currency = tenant.reporting_currency

    # Fetch all active subscriptions and normalise each ONCE
    all_subs = await repo.get_all_active_subscriptions(session, bu_ids=bu_ids)

    from app.domains.contracts import repository as contract_repo
    sub_names = await contract_repo.get_subscription_names_batch(
        session, [s.subscription_id for s in all_subs]
    )

    # Pre-compute normalised costs to avoid calling normalise_cost() twice per sub.
    # R-CST-01: Exclude subscriptions that fail FX conversion from the normalised
    # aggregates — NEVER silently mix unconverted amounts with normalised amounts.
    normalised_costs: dict[UUID, Decimal] = {}
    unconverted_currencies: set[str] = set()
    unconverted_count = 0
    for sub in all_subs:
        normalised, _rate, _src = await normalise_cost(
            session, sub.annual_cost, sub.currency_code, reporting_currency, config
        )
        if normalised is not None:
            normalised_costs[sub.subscription_id] = normalised
        else:
            unconverted_count += 1
            unconverted_currencies.add(sub.currency_code)
            logger.warning(
                "FX conversion failed: %s %s -> %s (missing rate), excluding from aggregates",
                sub.currency_code, sub.annual_cost, reporting_currency
            )

    # Aggregate by vendor (only successfully normalised subscriptions)
    vendor_agg: dict[UUID, dict] = {}
    total_annual_spend = Decimal("0")

    for sub in all_subs:
        if sub.subscription_id not in normalised_costs:
            continue
        vendor_id = sub.vendor_id
        vendor_name = sub_names.get(sub.subscription_id, {}).get("vendor_name") or "Unknown"
        cost_for_agg = normalised_costs[sub.subscription_id]

        if vendor_id not in vendor_agg:
            vendor_agg[vendor_id] = {
                "vendor_id": vendor_id,
                "vendor_name": vendor_name,
                "normalised_total": Decimal("0"),
                "subscription_count": 0,
            }
        vendor_agg[vendor_id]["normalised_total"] += cost_for_agg
        vendor_agg[vendor_id]["subscription_count"] += 1
        total_annual_spend += cost_for_agg

    # Enrich vendor breakdown with procurement intel and relationship scores
    vendor_breakdown: list[SpendSummaryByVendor] = []
    for v in vendor_agg.values():
        vid = v["vendor_id"]
        value_for_money_score: int | None = None
        typical_discount_low: Decimal | None = None
        typical_discount_high: Decimal | None = None

        if vid is not None:
            rel_score = await vendor_service.get_latest_vendor_relationship_score(
                session, vid, current_user.tenant_id,
            )
            if rel_score:
                value_for_money_score = rel_score.value_for_money_score

            procurement_intel = await vendor_service.get_vendor_procurement_intel(
                session, vid,
            )
            if procurement_intel:
                typical_discount_low = procurement_intel.typical_discount_range_low
                typical_discount_high = procurement_intel.typical_discount_range_high

        vendor_breakdown.append(
            SpendSummaryByVendor(
                vendor_id=vid,
                vendor_name=v["vendor_name"],
                total_annual_cost=v["normalised_total"],
                subscription_count=v["subscription_count"],
                normalised_cost=v["normalised_total"],
                reporting_currency=reporting_currency,
                value_for_money_score=value_for_money_score,
                typical_discount_range_low=typical_discount_low,
                typical_discount_range_high=typical_discount_high,
            )
        )

    # BU breakdown (reuses pre-computed normalised costs, skipping unconverted)
    bu_agg: dict[UUID, dict] = {}
    for sub in all_subs:
        if sub.subscription_id not in normalised_costs:
            continue
        bu_id = sub.business_unit_id
        bu_name = sub_names.get(sub.subscription_id, {}).get("business_unit_name") or "Unknown"
        cost_for_agg = normalised_costs[sub.subscription_id]

        if bu_id not in bu_agg:
            bu_agg[bu_id] = {
                "business_unit_id": bu_id,
                "unit_name": bu_name,
                "total": Decimal("0"),
                "count": 0,
            }
        bu_agg[bu_id]["total"] += cost_for_agg
        bu_agg[bu_id]["count"] += 1

    bu_breakdown: list[SpendSummaryByBU] = [
        SpendSummaryByBU(
            business_unit_id=b["business_unit_id"],
            unit_name=b["unit_name"],
            total_annual_cost=b["total"],
            subscription_count=b["count"],
        )
        for b in bu_agg.values()
    ]

    # Calculate flat summary fields for frontend compatibility
    vendor_count = len(vendor_agg)
    subscription_count = len(normalised_costs)  # Only successfully normalised subscriptions

    average_cost_per_subscription = (
        (total_annual_spend / subscription_count).quantize(Decimal("0.01"))
        if subscription_count > 0
        else Decimal("0")
    )

    average_cost_per_vendor = (
        (total_annual_spend / vendor_count).quantize(Decimal("0.01"))
        if vendor_count > 0
        else Decimal("0")
    )

    # Calculate average cost per seat — PER_SEAT subscriptions only.
    # Including MODULE_BASED or PER_DATASET blends $/module and $/feed into
    # the denominator, producing a semantically undefined KPI.
    total_seats = 0
    total_cost_with_seats = Decimal("0")
    for sub in all_subs:
        if (
            sub.subscription_id in normalised_costs
            and sub.pricing_model == "PER_SEAT"
            and sub.licensed_seats is not None
            and sub.licensed_seats > 0
        ):
            total_seats += sub.licensed_seats
            total_cost_with_seats += normalised_costs[sub.subscription_id]

    average_cost_per_seat = (
        (total_cost_with_seats / total_seats).quantize(Decimal("0.01"))
        if total_seats > 0
        else None
    )

    # Aggregate by pricing_model (normalised spend per model)
    pricing_model_agg: dict[str, dict] = {}
    for sub in all_subs:
        if sub.subscription_id not in normalised_costs:
            continue
        pm = sub.pricing_model or "UNKNOWN"
        cost_for_agg = normalised_costs[sub.subscription_id]
        if pm not in pricing_model_agg:
            pricing_model_agg[pm] = {"total": Decimal("0"), "count": 0}
        pricing_model_agg[pm]["total"] += cost_for_agg
        pricing_model_agg[pm]["count"] += 1

    pricing_model_breakdown: list[SpendSummaryByPricingModel] = [
        SpendSummaryByPricingModel(
            pricing_model=pm,
            total_annual_cost=v["total"],
            subscription_count=v["count"],
            reporting_currency=reporting_currency,
        )
        for pm, v in sorted(pricing_model_agg.items(), key=lambda x: x[1]["total"], reverse=True)
    ]

    # Aggregate by license_structure (normalised spend per license type)
    license_structure_agg: dict[str, dict] = {}
    for sub in all_subs:
        if sub.subscription_id not in normalised_costs:
            continue
        ls = sub.license_structure or "UNKNOWN"
        cost_for_agg = normalised_costs[sub.subscription_id]
        if ls not in license_structure_agg:
            license_structure_agg[ls] = {"total": Decimal("0"), "count": 0}
        license_structure_agg[ls]["total"] += cost_for_agg
        license_structure_agg[ls]["count"] += 1

    license_structure_breakdown: list[SpendSummaryByLicenseStructure] = [
        SpendSummaryByLicenseStructure(
            license_structure=ls,
            total_annual_cost=v["total"],
            subscription_count=v["count"],
            reporting_currency=reporting_currency,
        )
        for ls, v in sorted(license_structure_agg.items(), key=lambda x: x[1]["total"], reverse=True)
    ]

    # Get optimisation opportunity percentage
    optimisation_result = await get_optimisation_opportunity(session, current_user)
    optimisation_opportunity_pct = optimisation_result.optimisation_opportunity_pct

    # ── YoY % change vs prior year (R-CST-01 exclusion rule applies) ──────────
    yoy_total_spend_pct: Decimal | None = None
    yoy_avg_per_vendor_pct: Decimal | None = None
    yoy_avg_per_seat_pct: Decimal | None = None

    prior_rows = await repo.get_prior_year_cost_snapshot(session)
    if prior_rows:
        fx_map = await get_fx_rate_map(session, reporting_currency, current_user.tenant_id)
        prior_total = Decimal("0")
        prior_vendors: set = set()
        prior_seat_count = 0
        prior_seat_cost = Decimal("0")

        for row in prior_rows:
            annual_cost, currency_code, vendor_id, pricing_model, licensed_seats = row
            rate = fx_map.get(currency_code)
            if rate is None and currency_code != reporting_currency:
                continue  # R-CST-01: exclude unconvertible rows from prior-year aggregate
            normalised = annual_cost * (rate or Decimal("1"))
            prior_total += normalised
            if vendor_id:
                prior_vendors.add(vendor_id)
            if pricing_model == "PER_SEAT" and licensed_seats and licensed_seats > 0:
                prior_seat_count += licensed_seats
                prior_seat_cost += normalised

        if prior_total > 0:
            yoy_total_spend_pct = (
                (total_annual_spend - prior_total) / prior_total * 100
            ).quantize(Decimal("0.01"))

        prior_vendor_count = len(prior_vendors)
        if prior_vendor_count > 0 and vendor_count > 0 and prior_total > 0:
            prior_avg_vendor = prior_total / prior_vendor_count
            current_avg_vendor = total_annual_spend / vendor_count
            if prior_avg_vendor > 0:
                yoy_avg_per_vendor_pct = (
                    (current_avg_vendor - prior_avg_vendor) / prior_avg_vendor * 100
                ).quantize(Decimal("0.01"))

        if prior_seat_count > 0 and average_cost_per_seat is not None:
            prior_avg_seat = prior_seat_cost / prior_seat_count
            if prior_avg_seat > 0:
                yoy_avg_per_seat_pct = (
                    (average_cost_per_seat - prior_avg_seat) / prior_avg_seat * 100
                ).quantize(Decimal("0.01"))

    annual_savings_goal = getattr(config, "annual_savings_goal", None) if config else None

    return CostSummaryRead(
        total_annual_spend=total_annual_spend,
        reporting_currency=reporting_currency,
        annual_savings_goal=annual_savings_goal,
        fx_rate_source=config.fx_rate_source.value,
        vendor_count=vendor_count,
        subscription_count=subscription_count,
        average_cost_per_subscription=average_cost_per_subscription,
        average_cost_per_vendor=average_cost_per_vendor,
        average_cost_per_seat=average_cost_per_seat,
        optimisation_opportunity_pct=optimisation_opportunity_pct,
        yoy_total_spend_pct=yoy_total_spend_pct,
        yoy_avg_per_vendor_pct=yoy_avg_per_vendor_pct,
        yoy_avg_per_seat_pct=yoy_avg_per_seat_pct,
        vendor_breakdown=vendor_breakdown,
        bu_breakdown=bu_breakdown,
        pricing_model_breakdown=pricing_model_breakdown,
        license_structure_breakdown=license_structure_breakdown,
        unconverted_count=unconverted_count,
        unconverted_currencies=sorted(unconverted_currencies),
    )


# ---------------------------------------------------------------------------
# R-CST-02  Per-User Cost Metrics
# ---------------------------------------------------------------------------


async def get_per_user_costs(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[PerUserCostRead]:
    """Compute per-user cost metrics for each subscription with seat data."""
    subscriptions = await repo.get_subscriptions_with_seat_data(session, bu_ids=bu_ids)
    results: list[PerUserCostRead] = []

    from app.domains.contracts import repository as contract_repo
    seat_sub_names = await contract_repo.get_subscription_names_batch(
        session, [s.subscription_id for s in subscriptions]
    )

    for sub in subscriptions:
        # get_subscriptions_with_seat_data() already filters annual_cost IS NOT NULL —
        # this narrows the type for the divisions below.
        if sub.annual_cost is None:
            continue

        _names = seat_sub_names.get(sub.subscription_id, {})
        product_name = _names.get("product_name") or "Unknown"
        vendor_name = _names.get("vendor_name") or "Unknown"
        business_unit_name = _names.get("business_unit_name") or "Unknown"

        cost_per_licensed_seat = (sub.annual_cost / Decimal(sub.licensed_seats)).quantize(
            Decimal("0.01")
        )

        cost_per_active_user: Decimal | None = None
        cost_premium_pct: Decimal | None = None
        premium_flag: str | None = None

        # cost_per_active_user and cost_premium_pct are only valid for PER_SEAT pricing.
        # For MODULE_BASED, cost_per_licensed_seat is $/module (not $/user), so dividing
        # annual_cost by actual_users produces a dimensionally invalid ratio. The filter
        # on get_subscriptions_with_seat_data() already restricts to PER_SEAT, so this
        # guard is a belt-and-suspenders defence against future caller changes.
        if sub.pricing_model == "PER_SEAT" and sub.actual_users and sub.actual_users > 0:
            cost_per_active_user = (sub.annual_cost / Decimal(sub.actual_users)).quantize(
                Decimal("0.01")
            )
            if cost_per_licensed_seat > 0:
                cost_premium_pct = (
                    ((cost_per_active_user / cost_per_licensed_seat) - 1) * 100
                ).quantize(Decimal("0.01"))
                if cost_premium_pct > 100:
                    premium_flag = "CRITICAL"
                elif cost_premium_pct > 50:
                    premium_flag = "WARNING"

        results.append(
            PerUserCostRead(
                subscription_id=sub.subscription_id,
                vendor_id=sub.vendor_id,
                product_name=product_name,
                vendor_name=vendor_name,
                business_unit_name=business_unit_name,
                annual_cost=sub.annual_cost,
                currency_code=sub.currency_code,
                licensed_seats=sub.licensed_seats,
                actual_users=sub.actual_users,
                cost_per_licensed_seat=cost_per_licensed_seat,
                cost_per_active_user=cost_per_active_user,
                cost_premium_pct=cost_premium_pct,
                premium_flag=premium_flag,
                pricing_model=sub.pricing_model,
                license_structure=sub.license_structure,
            )
        )

    return results


# ---------------------------------------------------------------------------
# R-CST-01  Normalised Costs (per subscription)
# ---------------------------------------------------------------------------


async def get_normalised_costs(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[NormalisedCostRead]:
    """Return each subscription's cost normalised to the tenant's reporting currency."""
    from app.domains.tenants.service import get_configuration, get_tenant

    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    reporting_currency = tenant.reporting_currency

    subscriptions = await repo.get_all_active_subscriptions(session, bu_ids=bu_ids)

    from app.domains.contracts import repository as contract_repo
    sub_ids = [s.subscription_id for s in subscriptions]
    norm_sub_names = await contract_repo.get_subscription_names_batch(session, sub_ids)
    payment_frequencies = await contract_repo.get_payment_frequencies_batch(session, sub_ids)

    # Pre-fetch vol map once — None entries mean < 90 ECB observations (frontend falls back)
    vol_map = await get_fx_vol_map(session, reporting_currency, current_user.tenant_id)

    # First pass: normalise all costs and calculate total
    normalised_items = []
    total_normalised = Decimal("0")
    unconverted_count = 0
    unconverted_currencies: set[str] = set()

    for sub in subscriptions:
        _names = norm_sub_names.get(sub.subscription_id, {})
        product_name = _names.get("product_name") or "Unknown"
        vendor_name = _names.get("vendor_name") or "Unknown"
        business_unit_name = _names.get("business_unit_name") or "Unknown"

        normalised_cost, fx_rate, rate_source = await normalise_cost(
            session,
            sub.annual_cost,
            sub.currency_code,
            reporting_currency,
            config,
        )

        if normalised_cost is not None:
            # Attach 1-year realised vol for cross-currency subscriptions only.
            # Same-currency subs have fx_rate=1 and no meaningful vol exposure.
            fx_1y_vol: Decimal | None = None
            if sub.currency_code != reporting_currency:
                fx_1y_vol = vol_map.get(sub.currency_code)

            normalised_items.append({
                "subscription_id": sub.subscription_id,
                "vendor_id": sub.vendor_id,
                "product_name": product_name,
                "vendor_name": vendor_name,
                "business_unit_name": business_unit_name,
                "original_cost": sub.annual_cost,
                "original_currency": sub.currency_code,
                "normalised_cost": normalised_cost,
                "reporting_currency": reporting_currency,
                "fx_rate": fx_rate,
                "pricing_model": sub.pricing_model,
                "license_structure": sub.license_structure,
                "payment_frequency": payment_frequencies.get(sub.subscription_id),
                "fx_1y_vol": fx_1y_vol,
            })
            total_normalised += normalised_cost
        else:
            unconverted_count += 1
            unconverted_currencies.add(sub.currency_code)
            logger.warning(
                "FX conversion failed: %s %s -> %s (missing rate), excluding from normalised costs",
                sub.currency_code, sub.annual_cost, reporting_currency,
            )

    # Second pass: calculate percentages and build response
    results: list[NormalisedCostRead] = []
    for item in normalised_items:
        pct_of_total = (
            (item["normalised_cost"] / total_normalised * 100).quantize(Decimal("0.01"))
            if total_normalised > 0
            else Decimal("0")
        )

        results.append(
            NormalisedCostRead(
                subscription_id=item["subscription_id"],
                vendor_id=item["vendor_id"],
                product_name=item["product_name"],
                vendor_name=item["vendor_name"],
                business_unit_name=item["business_unit_name"],
                original_cost=item["original_cost"],
                original_currency=item["original_currency"],
                normalised_cost=item["normalised_cost"],
                reporting_currency=item["reporting_currency"],
                fx_rate=item["fx_rate"],
                pct_of_total=pct_of_total,
                pricing_model=item["pricing_model"],
                license_structure=item["license_structure"],
                payment_frequency=item["payment_frequency"],
                fx_1y_vol=item["fx_1y_vol"],
            )
        )

    return results


# ---------------------------------------------------------------------------
# R-CST-05  Total Optimisation Opportunity
# ---------------------------------------------------------------------------

_DEFAULT_VOLUME_DISCOUNT_IMPACT_FACTOR = Decimal("0.85")


async def _normalise_sub_cost(
    session: AsyncSession,
    sub,
    reporting_currency: str,
    config,
    unconverted_currencies: set[str] | None = None,
) -> tuple[Decimal | None, bool]:
    """Normalise a single subscription's annual_cost to the reporting currency.

    Returns (normalised_amount, success). When conversion fails, logs a warning
    and returns (None, False) so callers can handle it explicitly rather than
    silently mixing unconverted amounts (R-CST-01).
    """
    normalised, _rate, _src = await normalise_cost(
        session, sub.annual_cost, sub.currency_code, reporting_currency, config
    )
    if normalised is not None:
        return normalised, True
    logger.warning("FX conversion failed: %s -> %s (missing rate)", sub.currency_code, reporting_currency)
    if unconverted_currencies is not None:
        unconverted_currencies.add(sub.currency_code)
    return None, False


async def get_optimisation_opportunity(
    session: AsyncSession,
    current_user: CurrentUser,
) -> OptimisationOpportunityRead:
    """Compute the total optimisation opportunity across all active subscriptions.

    All costs are normalised to the tenant's reporting_currency before aggregation
    to avoid mixing currencies (R-CST-01).

    Components:
    - seat_reduction_savings (R-CST-03): (licensed - actual) * per_seat * volume_discount_impact_factor
    - consolidation_savings: sum of overlap potential_savings_low from overlap analyses
    - dormant_subscription_savings: annual_cost of subscriptions with no recent usage
    """
    from app.domains.tenants.service import get_configuration, get_tenant
    from app.domains.usage.repository import get_dormant_subscriptions

    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    reporting_currency = tenant.reporting_currency

    # R-CST-03: Read volume_discount_impact_factor from TenantConfiguration
    _vdf = getattr(config, "volume_discount_impact_factor", None)
    volume_discount_factor = _vdf if _vdf is not None else _DEFAULT_VOLUME_DISCOUNT_IMPACT_FACTOR

    # ── Seat reduction savings (R-CST-03) — PER_SEAT only, normalised ──────
    # get_subscriptions_with_seat_data() already filters to PER_SEAT + non-ENTERPRISE_WIDE.
    # The guards below are belt-and-suspenders: (licensed_seats − actual_users) is only a
    # valid surplus count when both quantities measure individual people (PER_SEAT). For
    # MODULE_BASED the subtraction mixes modules with users (incommensurable units). For
    # ENTERPRISE_WIDE there is no per-seat ceiling to reduce against.
    seat_subs = await repo.get_subscriptions_with_seat_data(session)
    seat_reduction_savings = Decimal("0")

    for sub in seat_subs:
        if sub.pricing_model != "PER_SEAT":
            continue
        if sub.license_structure == "ENTERPRISE_WIDE":
            continue
        actual = sub.actual_users or 0
        if sub.licensed_seats > actual and sub.per_seat_cost is not None:
            normalised_per_seat, _rate, _src = await normalise_cost(
                session, sub.per_seat_cost, sub.currency_code, reporting_currency, config
            )
            if normalised_per_seat is None:
                continue  # skip — cannot mix unconverted currency into reporting total
            effective_per_seat = normalised_per_seat
            simple_savings = Decimal(sub.licensed_seats - actual) * effective_per_seat
            adjusted_savings = (simple_savings * volume_discount_factor).quantize(
                Decimal("0.01")
            )
            seat_reduction_savings += adjusted_savings

    # ── Consolidation savings (from overlap analysis) — normalised ──────────
    # Overlap savings are derived from min(cost_a, cost_b) in the engine, which
    # may be in different currencies. We normalise each overlap's savings to the
    # reporting currency before aggregation (R-CST-01 + R-CST-05).
    from app.domains.contracts.models import Subscription as SubModel
    from app.domains.overlaps.repository import get_non_excluded_overlaps_with_savings

    consolidation_savings = Decimal("0")
    overlap_records = await get_non_excluded_overlaps_with_savings(
        session, tenant_id=current_user.tenant_id,
    )

    if overlap_records:
        # Build a map of subscription_id -> (annual_cost, currency_code)
        overlap_sub_ids: set[UUID] = set()
        for ov in overlap_records:
            overlap_sub_ids.add(ov.subscription_a_id)
            overlap_sub_ids.add(ov.subscription_b_id)

        sub_currency_q = select(
            SubModel.subscription_id, SubModel.annual_cost, SubModel.currency_code
        ).where(SubModel.subscription_id.in_(overlap_sub_ids))
        sub_rows = (await session.execute(sub_currency_q)).all()
        sub_info: dict[UUID, tuple[Decimal, str]] = {
            row[0]: (row[1], row[2]) for row in sub_rows
        }

        for ov in overlap_records:
            info_a = sub_info.get(ov.subscription_a_id)
            info_b = sub_info.get(ov.subscription_b_id)
            if not info_a or not info_b:
                continue

            # Savings are based on min(cost_a, cost_b), so the currency is
            # whichever subscription had the lower cost
            cost_a, currency_a = info_a
            cost_b, currency_b = info_b
            savings_currency = currency_a if cost_a <= cost_b else currency_b

            normalised_savings, _rate, _src = await normalise_cost(
                session, ov.potential_savings_low, savings_currency,
                reporting_currency, config,
            )
            if normalised_savings is None:
                continue  # skip — cannot mix unconverted currency into reporting total
            consolidation_savings += normalised_savings

    # ── Dormant subscription costs — normalised ────────────────────────────
    dormant_subs = await get_dormant_subscriptions(
        session, config.dormant_threshold_months
    )
    dormant_costs = Decimal("0")
    unconverted_currencies: set[str] = set()
    unconverted_count = 0
    for sub in dormant_subs:
        normalised, ok = await _normalise_sub_cost(
            session, sub, reporting_currency, config, unconverted_currencies,
        )
        if ok:
            dormant_costs += normalised
        else:
            unconverted_count += 1

    # ── Total optimisation ─────────────────────────────────────────────────
    total_potential_savings = seat_reduction_savings + consolidation_savings + dormant_costs

    # Total annual spend across all active subscriptions — normalised
    all_subs = await repo.get_all_active_subscriptions(session)
    total_annual_spend = Decimal("0")
    for sub in all_subs:
        normalised, ok = await _normalise_sub_cost(
            session, sub, reporting_currency, config, unconverted_currencies,
        )
        if ok:
            total_annual_spend += normalised
        else:
            unconverted_count += 1

    if total_annual_spend > 0:
        optimisation_pct = (
            (total_potential_savings / total_annual_spend) * 100
        ).quantize(Decimal("0.01"))
    else:
        optimisation_pct = Decimal("0")

    # R-CST-05: Benchmark categorisation (per spec)
    if optimisation_pct < 10:
        benchmark = "Well-managed"
    elif optimisation_pct < 20:
        benchmark = "Needs rationalisation"
    else:
        benchmark = "Fragmented"

    # ── Discount band alerts (Phase 1B) — segmented by pricing_model ────────
    # Grouping by (vendor, pricing_model) surfaces per-model discount gaps: a vendor
    # may give 30% off PER_SEAT but 5% on PER_DATASET. Averaging across models hides
    # this and can mask actionable negotiation opportunities.
    discount_band_alerts: list[DiscountBandAlert] = []
    avg_discounts = await repo.get_avg_discount_pct_by_vendor(session)
    for vendor_id, vendor_name, pricing_model, avg_discount in avg_discounts:
        intel = await vendor_service.get_vendor_procurement_intel(session, vendor_id)
        if not intel or intel.typical_discount_range_low is None:
            continue
        if avg_discount < intel.typical_discount_range_low:
            gap = (intel.typical_discount_range_low - avg_discount).quantize(Decimal("0.01"))
            discount_band_alerts.append(
                DiscountBandAlert(
                    vendor_id=vendor_id,
                    vendor_name=vendor_name,
                    pricing_model=pricing_model,
                    actual_discount_pct=Decimal(avg_discount).quantize(Decimal("0.01")),
                    typical_discount_range_low=intel.typical_discount_range_low,
                    typical_discount_range_high=intel.typical_discount_range_high or intel.typical_discount_range_low,
                    gap_pct=gap,
                )
            )

    return OptimisationOpportunityRead(
        total_annual_spend=total_annual_spend,
        total_potential_savings=total_potential_savings,
        optimisation_opportunity_pct=optimisation_pct,
        seat_reduction_savings=seat_reduction_savings,
        consolidation_savings=consolidation_savings,
        dormant_subscription_savings=dormant_costs,
        benchmark_category=benchmark,
        reporting_currency=reporting_currency,
        discount_band_alerts=discount_band_alerts,
        unconverted_count=unconverted_count,
        unconverted_currencies=sorted(unconverted_currencies),
    )


# ---------------------------------------------------------------------------
# FX Rate management (create with audit logging)
# ---------------------------------------------------------------------------


async def create_fx_rate(
    session: AsyncSession,
    data: FxRateCreate,
    current_user: CurrentUser,
) -> TenantFxRate:
    """Create a custom FX rate for the tenant. Audit-logged."""
    rate = TenantFxRate(
        tenant_id=current_user.tenant_id,
        from_currency=data.from_currency,
        to_currency=data.to_currency,
        rate=data.rate,
        effective_date=data.effective_date,
        effective_until=data.effective_until,
        source=data.source,
        is_locked=data.is_locked,
    )
    rate = await repo.create_fx_rate(session, rate)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="fx_rate.create",
        entity_type="TENANT_FX_RATE",
        entity_id=rate.fx_rate_id,
        new_values=model_to_dict(rate),
    )
    return rate


# ---------------------------------------------------------------------------
# Cost Forecast Service (Phase 3)
# ---------------------------------------------------------------------------


def _normalise_cost(
    cost: Decimal | None,
    currency_code: str,
    reporting_currency: str | None,
    fx_map: dict[str, Decimal] | None,
) -> tuple[Decimal | None, Decimal | None]:
    """Return (normalised_cost, fx_rate) or (None, None) when cost or FX context unavailable."""
    if cost is None or reporting_currency is None or fx_map is None:
        return None, None
    rate = fx_map.get(currency_code, Decimal("1"))
    return (cost * rate).quantize(Decimal("0.01")), rate


async def forecast_subscription_cost(
    session: AsyncSession,
    subscription_id: UUID,
    target_year: int,
    cpi_pct: Decimal,
    reporting_currency: str | None = None,
    fx_map: dict[str, Decimal] | None = None,
) -> dict:
    """Compute projected cost for a subscription using structured escalation terms.

    Looks at the contract's escalation terms, applies the applicable rate for the
    target_year, and returns the projected cost.
    """
    from app.domains.contracts import repository as contract_repo

    sub = await contract_repo.get_subscription_by_id(session, subscription_id)
    if not sub:
        from app.core.exceptions import EntityNotFound
        raise EntityNotFound("Subscription", subscription_id)

    contract = sub.contract
    vendor_id = sub.vendor_id

    # Fetch vendor uplift band for calibration context
    vendor_uplift_low: Decimal | None = None
    vendor_uplift_high: Decimal | None = None
    if vendor_id:
        procurement_intel = await vendor_service.get_vendor_procurement_intel(
            session, vendor_id,
        )
        if procurement_intel:
            vendor_uplift_low = procurement_intel.typical_annual_uplift_low
            vendor_uplift_high = procurement_intel.typical_annual_uplift_high

    esc_sub_names = await contract_repo.get_subscription_cross_domain_names(session, subscription_id)

    # GAP 2: nothing to forecast without a known current fee.
    if sub.annual_cost is None:
        return {
            "subscription_id": subscription_id,
            "vendor_id": vendor_id,
            "product_name": esc_sub_names.get("product_name") or "Unknown",
            "vendor_name": esc_sub_names.get("vendor_name") or "Unknown",
            "current_annual_cost": None,
            "currency_code": sub.currency_code,
            "reporting_currency": reporting_currency,
            "normalised_projected_cost": None,
            "fx_rate": None,
            "target_year": target_year,
            "projected_cost": None,
            "escalation_rate_pct": None,
            "escalation_type": None,
            "notes": "Fee not itemized — cannot forecast",
            "vendor_typical_uplift_low": vendor_uplift_low,
            "vendor_typical_uplift_high": vendor_uplift_high,
            "pricing_model": sub.pricing_model,
            "license_structure": sub.license_structure,
            "forecast_note": None,
        }

    if not contract:
        norm_cost, rate = _normalise_cost(sub.annual_cost, sub.currency_code, reporting_currency, fx_map)
        return {
            "subscription_id": subscription_id,
            "vendor_id": vendor_id,
            "product_name": esc_sub_names.get("product_name") or "Unknown",
            "vendor_name": esc_sub_names.get("vendor_name") or "Unknown",
            "current_annual_cost": sub.annual_cost,
            "currency_code": sub.currency_code,
            "reporting_currency": reporting_currency,
            "normalised_projected_cost": norm_cost,
            "fx_rate": rate,
            "target_year": target_year,
            "projected_cost": sub.annual_cost,
            "escalation_rate_pct": None,
            "escalation_type": None,
            "notes": "No contract linked",
            "vendor_typical_uplift_low": vendor_uplift_low,
            "vendor_typical_uplift_high": vendor_uplift_high,
            "pricing_model": sub.pricing_model,
            "license_structure": sub.license_structure,
            "forecast_note": None,
        }

    # Calculate which contract year the target year corresponds to
    contract_start_year = contract.contract_start_date.year
    contract_year = target_year - contract_start_year + 1

    # Current contract year — sub.annual_cost already reflects escalation up to now
    from datetime import date
    current_contract_year = date.today().year - contract_start_year + 1

    # Get escalation terms for this contract
    terms = await contract_repo.list_escalation_terms_by_contract(
        session, contract.contract_id
    )

    if not terms:
        norm_cost, rate = _normalise_cost(sub.annual_cost, sub.currency_code, reporting_currency, fx_map)
        return {
            "subscription_id": subscription_id,
            "vendor_id": vendor_id,
            "product_name": esc_sub_names.get("product_name") or "Unknown",
            "vendor_name": esc_sub_names.get("vendor_name") or "Unknown",
            "current_annual_cost": sub.annual_cost,
            "currency_code": sub.currency_code,
            "reporting_currency": reporting_currency,
            "normalised_projected_cost": norm_cost,
            "fx_rate": rate,
            "target_year": target_year,
            "projected_cost": sub.annual_cost,
            "escalation_rate_pct": None,
            "escalation_type": None,
            "notes": "No escalation terms defined",
            "vendor_typical_uplift_low": vendor_uplift_low,
            "vendor_typical_uplift_high": vendor_uplift_high,
            "pricing_model": sub.pricing_model,
            "license_structure": sub.license_structure,
            "forecast_note": None,
        }

    # Compound forward only from current contract year to target — sub.annual_cost
    # already includes past escalation, so re-applying from year 1 would double-count.
    projected = sub.annual_cost
    applicable_rate = None
    applicable_type = None
    escalation_history: list[dict] = []

    for year in range(current_contract_year + 1, contract_year + 1):
        term = _find_applicable_term(terms, year)
        if term is None:
            continue

        rate = _compute_escalation_rate(term, cpi_pct)
        esc_type = term.escalation_type.value if hasattr(term.escalation_type, 'value') else str(term.escalation_type)
        if rate is not None:
            cost_before = projected
            projected = (projected * (1 + rate / 100)).quantize(Decimal("0.01"))
            applicable_rate = rate
            applicable_type = esc_type
            escalation_history.append({
                "contract_year": year,
                "calendar_year": contract_start_year + year - 1,
                "escalation_type": esc_type,
                "rate_pct": rate,
                "cost_before": cost_before,
                "cost_after": projected,
            })

    # TIERED and PER_DATASET pricing have step-function cost structures: cost jumps
    # discretely when usage crosses tier boundaries or a new feed is added. Linear
    # compound escalation smooths over these discontinuities and can diverge
    # significantly from actual costs. Flag these rows so API consumers are not
    # misled. A full fix requires tier-boundary data not yet modeled in the DB.
    forecast_note: str | None = None
    if sub.pricing_model in ("TIERED", "PER_DATASET"):
        forecast_note = (
            f"{sub.pricing_model} pricing: linear escalation model applied; "
            "actual cost depends on volume tier boundaries not yet modeled."
        )

    norm_cost, rate = _normalise_cost(projected, sub.currency_code, reporting_currency, fx_map)
    return {
        "subscription_id": subscription_id,
        "vendor_id": vendor_id,
        "product_name": esc_sub_names.get("product_name") or "Unknown",
        "vendor_name": esc_sub_names.get("vendor_name") or "Unknown",
        "current_annual_cost": sub.annual_cost,
        "currency_code": sub.currency_code,
        "reporting_currency": reporting_currency,
        "normalised_projected_cost": norm_cost,
        "fx_rate": rate,
        "target_year": target_year,
        "projected_cost": projected,
        "escalation_rate_pct": applicable_rate,
        "escalation_type": applicable_type,
        "escalation_history": escalation_history,
        "vendor_typical_uplift_low": vendor_uplift_low,
        "vendor_typical_uplift_high": vendor_uplift_high,
        "pricing_model": sub.pricing_model,
        "license_structure": sub.license_structure,
        "forecast_note": forecast_note,
    }


def _find_applicable_term(terms: list, contract_year: int):
    """Find the escalation term that applies to a specific contract year.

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


def _compute_escalation_rate(term, cpi_pct: Decimal) -> Decimal | None:
    """Compute the effective escalation rate percentage for a term.

    Returns None when the rate is indeterminate (NONE type, unknown custom rate,
    unrecognised type) — the caller must skip the year entirely so that cap/floor
    are not applied against a meaningless 0% rate.
    """
    esc_type = term.escalation_type.value if hasattr(term.escalation_type, 'value') else str(term.escalation_type)

    if esc_type == "FIXED_PERCENTAGE":
        if term.fixed_rate_pct is None:
            return None
        rate = term.fixed_rate_pct
    elif esc_type == "CPI_PLUS":
        spread = term.cpi_spread_pct or Decimal("0")
        rate = cpi_pct + spread
    elif esc_type == "CPI_ONLY":
        rate = cpi_pct
    elif esc_type == "NONE":
        return None
    elif esc_type in ("NEGOTIATED", "CUSTOM"):
        if term.fixed_rate_pct is None:
            return None
        rate = term.fixed_rate_pct
    else:
        return None

    # Apply cap/floor
    if term.cap_pct is not None and rate > term.cap_pct:
        rate = term.cap_pct
    if term.floor_pct is not None and rate < term.floor_pct:
        rate = term.floor_pct

    return rate


async def forecast_contract_cost(
    session: AsyncSession,
    contract_id: UUID,
    target_year: int,
    cpi_pct: Decimal,
    reporting_currency: str | None = None,
    fx_map: dict[str, Decimal] | None = None,
) -> dict:
    """Aggregate cost forecast across all subscriptions for a contract."""
    from app.domains.contracts import repository as contract_repo

    contract = await contract_repo.get_contract_by_id(session, contract_id)
    if not contract:
        from app.core.exceptions import EntityNotFound
        raise EntityNotFound("Contract", contract_id)

    # Get active subscriptions under this contract
    subs, _ = await contract_repo.list_subscriptions(
        session, contract_id=contract_id, limit=200, offset=0,
    )
    active_subs = [s for s in subs if s.subscription_status in ("ACTIVE", "PENDING_RENEWAL")]

    sub_forecasts = []
    current_total = Decimal("0")
    projected_total = Decimal("0")

    for sub in active_subs:
        forecast = await forecast_subscription_cost(
            session, sub.subscription_id, target_year, cpi_pct,
            reporting_currency=reporting_currency, fx_map=fx_map,
        )
        sub_forecasts.append(forecast)
        # GAP 2: a subscription with an unknown fee has no forecast figures —
        # exclude it from the contract-level totals rather than treating it as 0.
        if forecast["current_annual_cost"] is not None:
            current_total += forecast["current_annual_cost"]
        if forecast["projected_cost"] is not None:
            projected_total += forecast["projected_cost"]

    contract_names = await contract_repo.get_contract_cross_domain_names(session, contract_id)
    norm_cost, rate = _normalise_cost(projected_total, contract.currency_code, reporting_currency, fx_map)
    return {
        "contract_id": contract_id,
        "vendor_id": contract.vendor_id,
        "contract_reference": contract.contract_reference,
        "vendor_name": contract_names.get("vendor_name"),
        "target_year": target_year,
        "current_total_cost": current_total,
        "projected_total_cost": projected_total,
        "currency_code": contract.currency_code,
        "reporting_currency": reporting_currency,
        "normalised_projected_total_cost": norm_cost,
        "fx_rate": rate,
        "subscription_forecasts": sub_forecasts,
    }


async def forecast_tenant_spend(
    session: AsyncSession,
    current_user: CurrentUser,
    fiscal_year: int,
) -> dict:
    """Total projected spend for a tenant across all active contracts."""
    from app.domains.contracts import repository as contract_repo
    from app.domains.tenants.service import get_tenant, get_configuration

    tenant = await get_tenant(session, current_user.tenant_id)
    config = await get_configuration(session, current_user.tenant_id)
    cpi_pct = config.cpi_estimate_pct
    reporting_currency = tenant.reporting_currency

    # FX map for normalising contract costs to reporting currency
    fx_map = await get_fx_rate_map(session, reporting_currency, current_user.tenant_id)

    contracts, _ = await contract_repo.list_contracts(session, limit=500, offset=0)
    active_contracts = [
        c for c in contracts
        if c.contract_status in ("ACTIVE", "EXPIRING", "RENEWED")
    ]

    contract_forecasts = []
    current_total = Decimal("0")
    projected_total = Decimal("0")

    for contract in active_contracts:
        forecast = await forecast_contract_cost(
            session, contract.contract_id, fiscal_year, cpi_pct,
            reporting_currency=reporting_currency, fx_map=fx_map,
        )
        contract_forecasts.append(forecast)
        # FX-convert each contract's costs to reporting currency before summing
        contract_currency = forecast.get("currency_code", reporting_currency)
        rate = fx_map.get(contract_currency)
        if rate is None and contract_currency != reporting_currency:
            continue  # R-CST-01: exclude — cannot mix unconverted currency into aggregates
        current_total += forecast["current_total_cost"] * (rate or Decimal("1"))
        projected_total += forecast["projected_total_cost"] * (rate or Decimal("1"))

    return {
        "tenant_id": current_user.tenant_id,
        "fiscal_year": fiscal_year,
        "current_total_spend": current_total,
        "projected_total_spend": projected_total,
        "reporting_currency": reporting_currency,
        "contract_forecasts": contract_forecasts,
    }


# ---------------------------------------------------------------------------
# Escalation Benchmark Service (Phase 3)
# ---------------------------------------------------------------------------


async def compare_escalation_terms(
    session: AsyncSession,
    contract_ids: list[UUID],
    cpi_pct: Decimal,
) -> dict:
    """Compare escalation terms across multiple contracts."""
    from app.domains.contracts import repository as contract_repo

    items = []
    rates = []

    for cid in contract_ids:
        contract = await contract_repo.get_contract_by_id(session, cid)
        if not contract:
            continue

        contract_names = await contract_repo.get_contract_cross_domain_names(session, cid)
        terms = await contract_repo.list_escalation_terms_by_contract(session, cid)
        for term in terms:
            effective_rate = _compute_escalation_rate(term, cpi_pct)
            esc_type = term.escalation_type.value if hasattr(term.escalation_type, 'value') else str(term.escalation_type)
            items.append({
                "contract_id": cid,
                "contract_reference": contract.contract_reference,
                "vendor_name": contract_names.get("vendor_name"),
                "escalation_type": esc_type,
                "fixed_rate_pct": term.fixed_rate_pct,
                "cpi_spread_pct": term.cpi_spread_pct,
                "cap_pct": term.cap_pct,
                "floor_pct": term.floor_pct,
                "effective_rate_pct": effective_rate,
            })
            if effective_rate is not None:
                rates.append(effective_rate)

    avg_rate = (sum(rates) / len(rates)).quantize(Decimal("0.01")) if rates else None
    min_rate = min(rates) if rates else None
    max_rate = max(rates) if rates else None

    return {
        "items": items,
        "average_rate_pct": avg_rate,
        "min_rate_pct": min_rate,
        "max_rate_pct": max_rate,
    }


async def get_uncapped_escalation_contracts(
    session: AsyncSession,
) -> list[dict]:
    """Flag contracts with escalation terms that have no cap — risk indicator."""
    from app.domains.contracts import repository as contract_repo

    all_terms = await contract_repo.get_all_escalation_terms_for_tenant(session)

    unique_contract_ids = list({t.contract_id for t in all_terms})
    vendor_name_by_contract: dict = {}
    for cid in unique_contract_ids:
        cross = await contract_repo.get_contract_cross_domain_names(session, cid)
        vendor_name_by_contract[cid] = cross.get("vendor_name") or "Unknown"

    results = []
    for term in all_terms:
        esc_type = term.escalation_type.value if hasattr(term.escalation_type, 'value') else str(term.escalation_type)
        if esc_type in ("NONE",):
            continue
        if term.cap_pct is None:
            results.append({
                "contract_id": term.contract_id,
                "contract_reference": term.contract_reference,
                "vendor_name": vendor_name_by_contract.get(term.contract_id, "Unknown"),
                "escalation_type": esc_type,
                "fixed_rate_pct": term.fixed_rate_pct,
                "cpi_spread_pct": term.cpi_spread_pct,
                "risk_note": "No escalation cap defined — cost could increase without limit",
            })

    return results


