"""Service layer for Phase 10: Benchmark Pricing Network.

Three service classes matching the three functional areas:
- BenchmarkContributionService: data contribution and opt-out
- BenchmarkAggregationService:  statistical aggregation and tenant position
- BenchmarkHistoryService:      historical trend and vendor comparison

Privacy invariants enforced here (never in repository):
  - Tenant name is never stored in contributions.
  - Aggregates are only ever returned when contributor_count >= 5.
  - Tenant position is only computed when a valid aggregate exists.
"""

import logging
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

from app.core.exceptions import EntityNotFound
from app.domains.benchmarks import repository as repo
from app.domains.vendors import service as vendor_service
from app.domains.benchmarks.models import (
    BenchmarkAggregate,
    BenchmarkContribution,
    TenantBenchmarkProfile,
)
from app.domains.benchmarks.repository import MIN_CONTRIBUTORS
from app.domains.benchmarks.schemas import (
    BenchmarkAggregateRead,
    BenchmarkContributionRead,
    BenchmarkTrendPointRead,
    BenchmarkTrendRead,
    ContributionBatchResponse,
    SubscriptionBenchmarkSummary,
    TenantBenchmarkProfileRead,
    TenantBenchmarkProfileUpdate,
    TenantPositionRead,
    VendorEscalationBenchmarkRead,
)
from app.domains.benchmarks.utils import _estimate_percentile, _percentile


# ─── Profile management ──────────────────────────────────────────────────────


async def get_or_create_profile(
    session: AsyncSession, tenant_id: UUID
) -> TenantBenchmarkProfile:
    """Fetch the tenant's benchmark profile, creating a default one if absent."""
    profile = await repo.get_profile_by_tenant(session, tenant_id)
    if profile:
        return profile
    profile = TenantBenchmarkProfile(tenant_id=tenant_id)
    return await repo.create_profile(session, profile)


async def get_profile_read(
    session: AsyncSession, tenant_id: UUID
) -> TenantBenchmarkProfileRead:
    profile = await get_or_create_profile(session, tenant_id)
    return TenantBenchmarkProfileRead.model_validate(profile)


async def update_profile(
    session: AsyncSession,
    tenant_id: UUID,
    body: TenantBenchmarkProfileUpdate,
) -> TenantBenchmarkProfileRead:
    profile = await get_or_create_profile(session, tenant_id)
    data = body.model_dump(exclude_unset=True)

    # Cascade full opt-out when is_contributor flips False.
    #
    # Without this, existing BenchmarkContribution rows with is_opted_in=True
    # remain included in market-median aggregates even after the tenant toggles
    # off "Contribute pricing data" — directly contradicting the UI's promise
    # "You can withdraw consent at any time."  The individual opt-out path
    # (opt_out_subscription) was already correct; this makes the profile-level
    # toggle consistent with it.
    if data.get("is_contributor") is False and profile.is_contributor:
        contributions = await repo.list_tenant_contributions(session, tenant_id)
        affected_product_ids: list[UUID] = []
        for c in contributions:
            if c.is_opted_in:
                c.is_opted_in = False
                affected_product_ids.append(c.product_id)

        if affected_product_ids:
            await session.flush()
            # Immediately recompute each affected aggregate so
            # contributor_count drops before the next client read —
            # same pattern as opt_out_subscription (BUG-1 fix).
            for product_id in affected_product_ids:
                await compute_aggregates(session, product_id, _current_time_period())

        # Clear the subscription list so that a future batch_contribute call
        # (e.g. after re-opting in) does not silently restore contributions
        # for subscriptions the tenant thought they had withdrawn.
        data["contributed_subscriptions"] = []

    # If opting in for the first time, stamp consent date
    if data.get("is_contributor") is True and not profile.contribution_consent_at:
        data["contribution_consent_at"] = datetime.now(timezone.utc)

    updated = await repo.update_profile(session, profile, data)
    return TenantBenchmarkProfileRead.model_validate(updated)


# ─── BenchmarkContributionService ────────────────────────────────────────────


async def _get_subscription_product_data(
    session: AsyncSession, subscription_id: UUID, tenant_id: UUID
) -> dict:
    """Fetch subscription + product coverage data needed to build a contribution.

    Returns a dict with cost data, seat counts, coverage counts for
    per_commodity_cost / per_market_cost normalisation, and contract term
    data (escalation_rate) sourced from ContractEscalationTerm.
    """
    from app.domains.contracts.models import ContractEscalationTerm, Subscription
    from sqlalchemy import select

    # Subscription cost and seat data
    sub_result = await session.execute(
        select(Subscription).where(
            Subscription.subscription_id == subscription_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
        )
    )
    sub = sub_result.scalar_one_or_none()
    if not sub:
        raise EntityNotFound("Subscription", subscription_id)

    product_id = sub.product_id
    annual_cost = sub.annual_cost
    seat_count = sub.licensed_seats

    # GAP 2: a subscription with an unknown fee has nothing to contribute to the
    # benchmark pool. Raises the same way a missing FX rate does — the caller
    # (batch_contribute) already catches this and records the subscription as
    # skipped rather than corrupting cross-tenant statistics with a fake value.
    if annual_cost is None:
        raise ValueError(
            f"Subscription {subscription_id} has no itemized fee — cannot contribute "
            "to the benchmark pool."
        )

    annual_cost_normalised = await _normalise_to_usd(session, annual_cost, sub.currency_code, tenant_id)

    # Normalise per_seat_cost to USD — same currency as annual_cost_normalised.
    # Without this, cross-tenant per-seat medians mix currencies (e.g. £80/seat
    # alongside $100/seat), producing nonsensical benchmark statistics.
    per_seat_raw = sub.per_seat_cost
    per_seat = (
        await _normalise_to_usd(session, per_seat_raw, sub.currency_code, tenant_id)
        if per_seat_raw is not None else None
    )

    # Count commodities and pricing markets covered by this product
    # Delegated to repository layer where vendor model imports are permitted
    commodity_count, geo_count = await repo.get_product_coverage_counts(session, product_id)

    per_commodity = (
        (annual_cost_normalised / Decimal(commodity_count)).quantize(Decimal("0.01"))
        if commodity_count > 0 else None
    )
    per_market = (
        (annual_cost_normalised / Decimal(geo_count)).quantize(Decimal("0.01"))
        if geo_count > 0 else None
    )

    # Escalation rate — average fixed_rate_pct across all active escalation terms
    # for this subscription's contract.
    escalation_rate: Decimal | None = None
    contract_duration_months: int | None = None
    has_multi_year_discount: bool | None = None
    if sub.contract_id and sub.contract:
        contract = sub.contract
        esc_result = await session.execute(
            select(ContractEscalationTerm.fixed_rate_pct).where(
                ContractEscalationTerm.contract_id == sub.contract_id,
                ContractEscalationTerm.deleted_at.is_(None),
                ContractEscalationTerm.fixed_rate_pct.isnot(None),
            )
        )
        rates = [r for r in esc_result.scalars().all() if r is not None]
        if rates:
            escalation_rate = (sum(rates) / len(rates)).quantize(Decimal("0.01"))

        # Derive contract duration from start/end dates
        if contract.contract_start_date and contract.contract_end_date:
            start = contract.contract_start_date
            end = contract.contract_end_date
            contract_duration_months = (end.year - start.year) * 12 + (end.month - start.month)
            # Multi-year discount proxy: a contract longer than 12 months is a
            # reliable indicator that the tenant negotiated multi-year pricing.
            # auto_renewal only means the contract auto-renews, not that a
            # discount was granted — so it is the wrong signal here.
            has_multi_year_discount = contract_duration_months > 12

    # Effective pricing model + license structure: subscription override takes priority;
    # fall back to the product catalog default so the contribution is never unlabelled.
    catalog_pm, catalog_ls = await repo.get_product_pricing_dimensions(session, product_id)
    effective_pricing_model = sub.pricing_model or catalog_pm
    effective_license_structure = sub.license_structure or catalog_ls

    return {
        "product_id": product_id,
        "annual_cost_normalised": annual_cost_normalised,
        "per_seat_cost": per_seat,
        "seat_count": seat_count,
        "per_commodity_cost": per_commodity,
        "per_market_cost": per_market,
        "escalation_rate": escalation_rate,
        "contract_duration_months": contract_duration_months,
        "has_multi_year_discount": has_multi_year_discount,
        "discount_from_list": None,  # requires list-price data; populated externally when available
        "is_active": True,
        "is_opted_in": True,
        "pricing_model": effective_pricing_model,
        "license_structure": effective_license_structure,
    }


async def _normalise_to_usd(
    session: AsyncSession,
    amount: Decimal,
    currency_code: str,
    tenant_id: UUID,
) -> Decimal:
    """Convert amount to USD using the tenant's stored FX rates.

    Raises ValueError when no FX rate is available for a non-USD currency.
    A silent 1:1 fallback would silently write GBP/EUR/etc. values into
    annual_cost_normalised as if they were USD, corrupting cross-tenant
    median and percentile statistics. The caller (batch_contribute) catches
    this and records the subscription as skipped rather than contributing
    bad data.
    """
    if currency_code == "USD":
        return amount
    from app.domains.costs.models import TenantFxRate
    from sqlalchemy import select

    rate_result = await session.execute(
        select(TenantFxRate).where(
            TenantFxRate.tenant_id == tenant_id,
            TenantFxRate.from_currency == currency_code,
            TenantFxRate.to_currency == "USD",
        ).order_by(TenantFxRate.effective_date.desc()).limit(1)
    )
    fx = rate_result.scalar_one_or_none()
    if fx and fx.rate and fx.rate > 0:
        return (amount * fx.rate).quantize(Decimal("0.01"))
    raise ValueError(
        f"No FX rate found for {currency_code}→USD (tenant {tenant_id}). "
        "Add a USD exchange rate via the FX rates settings before contributing "
        "non-USD subscriptions to the benchmark pool."
    )


async def normalise_per_coverage_unit(
    session: AsyncSession, tenant_id: UUID, subscription_id: UUID
) -> dict:
    """Compute per-commodity and per-pricing-market USD costs for one subscription.

    Divides the USD-normalised annual cost by the number of commodities and
    pricing markets covered by the product — exposing vendors that charge a premium
    for thin coverage (e.g. a product covering 3 commodities at a high price
    versus one covering 15 at a similar price).

    Returns a dict with keys:
      annual_cost_normalised  – subscription annual cost in USD
      per_commodity_cost      – annual_cost_normalised / commodity count (or None)
      per_market_cost         – annual_cost_normalised / pricing market count (or None)

    Delegates to ``_get_subscription_product_data`` so all currency normalisation
    and coverage-count logic lives in one place.
    """
    data = await _get_subscription_product_data(session, subscription_id, tenant_id)
    return {
        "annual_cost_normalised": data["annual_cost_normalised"],
        "per_commodity_cost": data["per_commodity_cost"],
        "per_market_cost": data["per_market_cost"],
    }


async def contribute_subscription_data(
    session: AsyncSession,
    tenant_id: UUID,
    subscription_id: UUID,
    profile: TenantBenchmarkProfile,
) -> BenchmarkContribution:
    """Extract, anonymise, and contribute pricing data for one subscription."""
    contribution_data = await _get_subscription_product_data(session, subscription_id, tenant_id)

    # Attach anonymised tenant profile attributes
    contribution_data.update({
        "industry_sector": profile.industry_sector,
        "company_size_band": profile.company_size_band,
        "region": profile.primary_region,
    })

    product_id = contribution_data.pop("product_id")
    contribution = await repo.upsert_contribution(
        session, tenant_id, product_id, contribution_data
    )
    return contribution


async def batch_contribute(
    session: AsyncSession, tenant_id: UUID
) -> ContributionBatchResponse:
    """Contribute all opted-in subscriptions for this tenant."""
    profile = await get_or_create_profile(session, tenant_id)

    if not profile.is_contributor:
        return ContributionBatchResponse(
            contributed_count=0,
            skipped_count=0,
            detail="Tenant is not opted in as a contributor.",
        )

    subscription_ids = profile.contributed_subscriptions or []
    contributed = 0
    skipped = 0

    for sub_id in subscription_ids:
        try:
            # Each contribution runs inside its own savepoint so that a DB-level
            # error (FK violation, type mismatch, etc.) is rolled back to the
            # savepoint rather than aborting the entire transaction.  Without this,
            # any flush error leaves the PostgreSQL transaction in an aborted state
            # and all subsequent loop iterations silently fail.
            async with session.begin_nested():
                await contribute_subscription_data(session, tenant_id, sub_id, profile)
            contributed += 1
        except Exception:
            logger.exception(
                "batch_contribute: failed to contribute subscription %s for tenant %s",
                sub_id,
                tenant_id,
            )
            skipped += 1

    # Update last_contribution_at
    if contributed > 0:
        await repo.update_profile(
            session, profile, {"last_contribution_at": datetime.now(timezone.utc)}
        )

    return ContributionBatchResponse(
        contributed_count=contributed,
        skipped_count=skipped,
        detail=f"Contributed {contributed} subscription(s). Skipped {skipped}.",
    )


async def contribute_single_subscription(
    session: AsyncSession, tenant_id: UUID, subscription_id: UUID
) -> BenchmarkContribution:
    """Contribute a single subscription's data to the benchmark pool.

    Also ensures the subscription is recorded in profile.contributed_subscriptions
    so that future batch_contribute calls include it — keeping the profile list
    and the contributions table in sync (the same invariant that opt_out_subscription
    maintains in the reverse direction).

    Re-activates the contribution row if it was previously opted out, because
    calling this endpoint constitutes an explicit re-opt-in by the user.
    (upsert_contribution deliberately preserves is_opted_in=False to prevent
    batch_contribute from silently reversing an opt-out; the explicit single-
    subscription endpoint is the correct place to restore it.)
    """
    profile = await get_or_create_profile(session, tenant_id)
    if not profile.is_contributor:
        raise ValueError("Tenant is not opted in as a benchmark contributor.")

    # Keep profile.contributed_subscriptions in sync with the contribution row.
    current_ids: list = list(profile.contributed_subscriptions or [])
    if str(subscription_id) not in [str(sid) for sid in current_ids]:
        await repo.update_profile(
            session, profile, {"contributed_subscriptions": current_ids + [subscription_id]}
        )

    contribution = await contribute_subscription_data(session, tenant_id, subscription_id, profile)

    # Explicit single-contribution call = explicit re-opt-in. Re-activate if
    # a previous opt-out set is_opted_in=False (upsert_contribution preserves
    # that flag, so we must set it here after the upsert).
    if not contribution.is_opted_in:
        contribution.is_opted_in = True
        await session.flush()

    # Keep the aggregate fresh after a single-subscription contribution so that
    # get_tenant_position can use stored p25/median/p75 for position computation
    # without a second live-data fetch (BUG-2 fix).
    await compute_aggregates(session, contribution.product_id, _current_time_period())

    return contribution


async def opt_out_subscription(
    session: AsyncSession, tenant_id: UUID, subscription_id: UUID
) -> str:
    """Remove a subscription's contribution from the benchmark pool.

    Two-step update:
    1. Set is_opted_in=False on the BenchmarkContribution row.
    2. Remove subscription_id from profile.contributed_subscriptions so that
       the next batch_contribute call does not silently re-opt it back in.
    """
    from app.domains.contracts.models import Subscription
    from sqlalchemy import select

    sub_result = await session.execute(
        select(Subscription).where(
            Subscription.subscription_id == subscription_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
        )
    )
    sub = sub_result.scalar_one_or_none()
    if not sub:
        raise EntityNotFound("Subscription", subscription_id)

    found = await repo.deactivate_contribution_by_product(session, tenant_id, sub.product_id)

    # Always remove from profile regardless of whether an active contribution row
    # existed — keeps the list consistent with the actual opt-in state and
    # prevents batch_contribute from silently reversing the opt-out.
    profile = await get_or_create_profile(session, tenant_id)
    current_ids: list = list(profile.contributed_subscriptions or [])
    updated_ids = [sid for sid in current_ids if str(sid) != str(subscription_id)]
    await repo.update_profile(session, profile, {"contributed_subscriptions": updated_ids})

    if not found:
        return "No active contribution found for this subscription."

    # BUG-1 FIX: Immediately recompute the aggregate for this product so that
    # contributor_count reflects the opt-out in the same request. Without this,
    # the stored aggregate retains the pre-opt-out count until the next scheduled
    # batch recompute — allowing a stale aggregate with inflated contributor_count
    # to pass the >= MIN_CONTRIBUTORS read filter and serve incorrect medians.
    await compute_aggregates(session, sub.product_id, _current_time_period())

    return "Contribution opted out successfully."


# ─── BenchmarkAggregationService ─────────────────────────────────────────────


def _current_time_period() -> str:
    """Return current quarter as 'YYYY-QN' string."""
    now = datetime.now(timezone.utc)
    quarter = (now.month - 1) // 3 + 1
    return f"{now.year}-Q{quarter}"


async def compute_aggregates(
    session: AsyncSession, product_id: UUID, time_period: str
) -> BenchmarkAggregate | None:
    """Compute percentile statistics from active contributions for one product+period.

    Returns None only when there are zero contributions (nothing to aggregate).
    When 1–4 contributions exist the aggregate IS stored (contributor_count < 5)
    but the repository's get_latest_aggregate enforces the MIN_CONTRIBUTORS filter
    at query time, so it is never returned to clients.
    When ≥5 contributions exist the aggregate is stored and exposed normally.
    """
    contributions = await repo.list_active_contributions_by_product(session, product_id)

    if not contributions:
        return None

    # Product catalog pricing dimensions — tag the aggregate so it can be filtered
    # without joining through vendor_products (fixes the proxy-filter bug).
    catalog_pm, catalog_ls = await repo.get_product_pricing_dimensions(session, product_id)

    # per_seat_cost is only the primary cost unit for PER_SEAT pricing.
    # Contributions with NULL pricing_model (pre-p135 rows) are included for
    # backward compatibility; non-PER_SEAT contributions are excluded to prevent
    # cross-model pollution of the per-seat median statistic.
    per_seat_costs = [
        c.per_seat_cost for c in contributions
        if c.per_seat_cost is not None
        and (c.pricing_model is None or c.pricing_model == "PER_SEAT")
    ]
    annual_costs = [c.annual_cost_normalised for c in contributions]
    escalation_rates = [c.escalation_rate for c in contributions if c.escalation_rate is not None]
    discount_rates = [c.discount_from_list for c in contributions if c.discount_from_list is not None]
    per_commodity = [c.per_commodity_cost for c in contributions if c.per_commodity_cost is not None]
    per_market = [c.per_market_cost for c in contributions if c.per_market_cost is not None]

    contributor_count = len(contributions)

    avg_escalation = (
        (sum(escalation_rates) / len(escalation_rates)).quantize(Decimal("0.01"))
        if escalation_rates else None
    )
    avg_discount = (
        (sum(discount_rates) / len(discount_rates)).quantize(Decimal("0.01"))
        if discount_rates else None
    )

    # Common contract term stats
    from collections import Counter
    durations = [c.contract_duration_months for c in contributions if c.contract_duration_months is not None]
    multi_year = [c.has_multi_year_discount for c in contributions if c.has_multi_year_discount is not None]
    pm_values = [c.pricing_model for c in contributions if c.pricing_model is not None]
    ls_values = [c.license_structure for c in contributions if c.license_structure is not None]
    common_terms: dict = {}
    if durations:
        modal_duration = Counter(durations).most_common(1)[0][0]
        common_terms["modal_contract_duration_months"] = modal_duration
    if multi_year:
        common_terms["pct_with_multi_year_discount"] = round(
            sum(multi_year) / len(multi_year) * 100, 1
        )
    if pm_values:
        common_terms["pricing_model_distribution"] = dict(Counter(pm_values))
    if ls_values:
        common_terms["license_structure_distribution"] = dict(Counter(ls_values))

    existing = await repo.get_aggregate_by_period(session, product_id, time_period, catalog_pm, catalog_ls)
    if existing:
        existing.contributor_count = contributor_count
        existing.median_per_seat_cost = _percentile(per_seat_costs, 50)
        existing.p25_per_seat_cost = _percentile(per_seat_costs, 25)
        existing.p75_per_seat_cost = _percentile(per_seat_costs, 75)
        existing.median_annual_cost = _percentile(annual_costs, 50)
        existing.avg_escalation_rate = avg_escalation
        existing.avg_discount_from_list = avg_discount
        existing.median_per_commodity_cost = _percentile(per_commodity, 50)
        existing.median_per_market_cost = _percentile(per_market, 50)
        existing.common_contract_terms = common_terms or None
        existing.pricing_model = catalog_pm
        existing.license_structure = catalog_ls
        existing.computed_at = datetime.now(timezone.utc)
        await session.flush()
        return existing

    aggregate = BenchmarkAggregate(
        product_id=product_id,
        time_period=time_period,
        contributor_count=contributor_count,
        median_per_seat_cost=_percentile(per_seat_costs, 50),
        p25_per_seat_cost=_percentile(per_seat_costs, 25),
        p75_per_seat_cost=_percentile(per_seat_costs, 75),
        median_annual_cost=_percentile(annual_costs, 50),
        avg_escalation_rate=avg_escalation,
        avg_discount_from_list=avg_discount,
        median_per_commodity_cost=_percentile(per_commodity, 50),
        median_per_market_cost=_percentile(per_market, 50),
        common_contract_terms=common_terms or None,
        pricing_model=catalog_pm,
        license_structure=catalog_ls,
        computed_at=datetime.now(timezone.utc),
    )
    return await repo.save_aggregate(session, aggregate)


async def batch_compute_all_aggregates(
    session: AsyncSession, time_period: str | None = None
) -> int:
    """Recompute aggregates for all products that have contributions.

    Returns the count of products processed.
    """
    if time_period is None:
        time_period = _current_time_period()
    product_ids = await repo.get_all_benchmarked_product_ids(session)
    processed = 0
    for product_id in product_ids:
        await compute_aggregates(session, product_id, time_period)
        processed += 1
    return processed


async def get_product_benchmark(
    session: AsyncSession, product_id: UUID
) -> BenchmarkAggregateRead | None:
    """Return the latest benchmark aggregate for a product.

    Returns None when contributor_count < 5 (privacy threshold).
    """
    aggregate = await repo.get_latest_aggregate(session, product_id)
    if not aggregate:
        return None
    product_name_val, vendor_name_val, vendor_id_val = await repo.get_product_and_vendor_names(session, product_id)
    return BenchmarkAggregateRead.model_validate({
        **aggregate.__dict__,
        "product_name": product_name_val,
        "vendor_name": vendor_name_val,
        "vendor_id": vendor_id_val,
        "pricing_model": aggregate.pricing_model,
        "license_structure": aggregate.license_structure,
    })


async def get_tenant_position(
    session: AsyncSession, tenant_id: UUID, product_id: UUID
) -> TenantPositionRead | None:
    """Compute where the tenant sits in the benchmark distribution.

    Returns None if the tenant has no contribution for this product.
    Always checks contributor_count >= 5 before revealing distribution data.
    """
    # Get tenant's own contribution — must be actively opted-in to receive position data
    contribution = await repo.get_contribution_by_tenant_product(session, tenant_id, product_id)
    if not contribution or not contribution.is_opted_in:
        return None

    aggregate = await repo.get_latest_aggregate(session, product_id)
    has_benchmark = aggregate is not None

    # BUG-2 FIX: Compute percentile position from the stored aggregate's
    # p25/median/p75 via linear interpolation instead of fetching all raw
    # contribution rows and sorting in Python. This eliminates the second DB
    # round-trip that fired on every subscription detail page load.
    #
    # The aggregate is kept fresh by:
    #   • Immediate recompute on opt-out (BUG-1 fix, opt_out_subscription)
    #   • Immediate recompute on single-subscription contribution (above)
    #   • Scheduled batch recompute via POST /admin/recompute
    # so the interpolation result is consistent with the stored medians.
    percentile_position: int | None = None
    position_label: str | None = None

    if (
        has_benchmark
        and aggregate
        and contribution.per_seat_cost is not None
        and aggregate.p25_per_seat_cost is not None
        and aggregate.median_per_seat_cost is not None
        and aggregate.p75_per_seat_cost is not None
    ):
        percentile_position = _estimate_percentile(
            contribution.per_seat_cost,
            aggregate.p25_per_seat_cost,
            aggregate.median_per_seat_cost,
            aggregate.p75_per_seat_cost,
        )
        if percentile_position <= 33:
            position_label = "below market"
        elif percentile_position <= 66:
            position_label = "at market"
        else:
            position_label = "above market"

    product_name_val, vendor_name_val, vendor_id_val = await repo.get_product_and_vendor_names(session, product_id)

    # Detect lock-in pricing tax: above-market position AND high switching difficulty
    lock_in_pricing_tax = False
    lock_in_context: str | None = None
    if position_label == "above market" and percentile_position is not None and percentile_position >= 75 and vendor_id_val:
        from app.domains.portfolio_insights import repository as pi_repo  # cross-domain service call
        vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
            session, tenant_id, vendor_id_val
        )
        if vendor_risk and vendor_risk.switching_difficulty >= 70:
            lock_in_pricing_tax = True
            lock_in_context = (
                "This vendor is priced above market and has high switching difficulty. "
                "The overpayment is not a negotiation target — focus on exit planning "
                "or term restructuring instead."
            )

    return TenantPositionRead(
        product_id=product_id,
        product_name=product_name_val,
        vendor_name=vendor_name_val,
        time_period=aggregate.time_period if aggregate else _current_time_period(),
        tenant_per_seat_cost=contribution.per_seat_cost,
        tenant_annual_cost=contribution.annual_cost_normalised,
        tenant_per_commodity_cost=contribution.per_commodity_cost,
        tenant_per_market_cost=contribution.per_market_cost,
        market_median_per_seat=aggregate.median_per_seat_cost if has_benchmark and aggregate else None,
        market_p25_per_seat=aggregate.p25_per_seat_cost if has_benchmark and aggregate else None,
        market_p75_per_seat=aggregate.p75_per_seat_cost if has_benchmark and aggregate else None,
        percentile_position=percentile_position,
        position_label=position_label,
        contributor_count=aggregate.contributor_count if aggregate else 0,
        has_benchmark=has_benchmark,
        lock_in_pricing_tax=lock_in_pricing_tax,
        lock_in_context=lock_in_context,
        pricing_model=aggregate.pricing_model if aggregate else None,
        license_structure=aggregate.license_structure if aggregate else None,
    )


async def get_contributed_product_ids(
    session: AsyncSession, tenant_id: UUID
) -> list[UUID]:
    """Return the product IDs for this tenant's active opted-in contributions.

    Used by the benchmark dashboard to display the correct product rows —
    contributions store product_id, not subscription_id, so we source the
    list directly from the contribution table.
    """
    return await repo.get_active_product_ids_for_tenant(session, tenant_id)


async def get_my_contributions(
    session: AsyncSession, tenant_id: UUID
) -> list[BenchmarkContributionRead]:
    """Return this tenant's own contributed benchmark data (all rows, any opt-in state).

    Shows exactly what data the tenant is sharing: cost, per-seat cost,
    per-commodity cost, and opt-in status for each contributed product.
    Safe to expose: each tenant can only see their own contribution rows
    (enforced by the tenant_id filter in list_tenant_contributions).
    """
    contributions = await repo.list_tenant_contributions(session, tenant_id)
    results = []
    for c in contributions:
        product_name_val, vendor_name_val, _ = await repo.get_product_and_vendor_names(session, c.product_id)
        results.append(BenchmarkContributionRead.model_validate({
            **c.__dict__,
            "product_name": product_name_val,
            "vendor_name": vendor_name_val,
        }))
    return results


async def get_subscription_benchmark_summary(
    session: AsyncSession, tenant_id: UUID, subscription_id: UUID
) -> SubscriptionBenchmarkSummary:
    """Lightweight benchmark summary for the subscription detail page badge."""
    from app.domains.contracts.models import Subscription
    from sqlalchemy import select

    sub_result = await session.execute(
        select(Subscription).where(
            Subscription.subscription_id == subscription_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
        )
    )
    sub = sub_result.scalar_one_or_none()
    if not sub:
        raise EntityNotFound("Subscription", subscription_id)

    position = await get_tenant_position(session, tenant_id, sub.product_id)

    # Effective pricing dimensions for this subscription — used to contextualize
    # which peer group the benchmark comparison represents.
    catalog_pm, catalog_ls = await repo.get_product_pricing_dimensions(session, sub.product_id)
    effective_pm = sub.pricing_model or catalog_pm
    effective_ls = sub.license_structure or catalog_ls

    if position is None:
        # get_tenant_position returns None only when the tenant has no active
        # opted-in contribution for this product, so the reason is always
        # "not_contributor" (covers both "never contributed" and "opted out").
        return SubscriptionBenchmarkSummary(
            product_id=sub.product_id,
            has_benchmark=False,
            no_data_reason="not_contributor",
            percentile_position=None,
            position_label=None,
            market_median_per_seat=None,
            tenant_per_seat_cost=None,
            contributor_count=0,
            time_period=None,
            pricing_model=effective_pm,
            license_structure=effective_ls,
        )

    return SubscriptionBenchmarkSummary(
        product_id=sub.product_id,
        has_benchmark=position.has_benchmark,
        # Tenant has contributed but not enough peers have yet.
        no_data_reason="insufficient_data" if not position.has_benchmark else None,
        percentile_position=position.percentile_position,
        position_label=position.position_label,
        market_median_per_seat=position.market_median_per_seat,
        tenant_per_seat_cost=position.tenant_per_seat_cost,
        contributor_count=position.contributor_count,
        time_period=position.time_period if position.has_benchmark else None,
        pricing_model=effective_pm,
        license_structure=effective_ls,
    )


# ─── BenchmarkHistoryService ─────────────────────────────────────────────────


async def get_price_trend_benchmark(
    session: AsyncSession, product_id: UUID
) -> BenchmarkTrendRead:
    """Historical median price trend for one product across all available periods."""
    aggregates = await repo.get_aggregate_history(session, product_id)

    # Resolve product/vendor names via explicit JOIN (hybrid_property removed)
    product_name: str | None = None
    vendor_name: str | None = None
    if aggregates:
        product_name, vendor_name, _ = await repo.get_product_and_vendor_names(session, product_id)

    data_points = [
        BenchmarkTrendPointRead(
            time_period=agg.time_period,
            median_per_seat_cost=agg.median_per_seat_cost,
            p25_per_seat_cost=agg.p25_per_seat_cost,
            p75_per_seat_cost=agg.p75_per_seat_cost,
            median_annual_cost=agg.median_annual_cost,
            median_per_commodity_cost=agg.median_per_commodity_cost,
            median_per_market_cost=agg.median_per_market_cost,
            contributor_count=agg.contributor_count,
        )
        for agg in aggregates
    ]

    return BenchmarkTrendRead(
        product_id=product_id,
        product_name=product_name,
        vendor_name=vendor_name,
        data_points=data_points,
    )


async def get_escalation_rate_benchmark(
    session: AsyncSession,
    vendor_id: UUID,
    product_criticality: str | None = None,
    pricing_model: str | None = None,
    license_structure: str | None = None,
) -> VendorEscalationBenchmarkRead | None:
    """Average escalation rate across all of a vendor's benchmarked products.

    Compares observed escalation rates against the vendor's typical_annual_uplift
    reference band. Includes switching_difficulty context.

    Args:
        product_criticality: Optional filter — benchmark only products matching
            this criticality level (e.g. "CRITICAL" or "STANDARD").
        pricing_model: Optional filter — benchmark only products matching this
            pricing model (e.g. "PER_TERMINAL" or "PER_ENTERPRISE").
    """
    # Cross-domain vendor data via service DTOs (not model imports)
    procurement_intel = await vendor_service.get_vendor_procurement_intel(session, vendor_id)
    vendor_name = procurement_intel.vendor_name if procurement_intel else None

    aggregates = await repo.get_aggregates_by_vendor_filtered(
        session, vendor_id,
        product_criticality=product_criticality,
        pricing_model=pricing_model,
        license_structure=license_structure,
    )
    if not aggregates:
        return VendorEscalationBenchmarkRead(
            vendor_id=vendor_id,
            vendor_name=vendor_name,
            avg_escalation_rate=None,
            product_count=0,
            time_period=_current_time_period(),
            vendor_uplift_low=procurement_intel.typical_annual_uplift_low if procurement_intel else None,
            vendor_uplift_high=procurement_intel.typical_annual_uplift_high if procurement_intel else None,
            uplift_assessment=None,
            product_criticality_filter=product_criticality,
            pricing_model_filter=pricing_model,
            license_structure_filter=license_structure,
        )

    rates = [a.avg_escalation_rate for a in aggregates if a.avg_escalation_rate is not None]
    avg_rate = (sum(rates) / len(rates)).quantize(Decimal("0.01")) if rates else None

    # Most recent period from aggregates
    most_recent_period = max(a.time_period for a in aggregates)

    # Compute uplift assessment: compare observed market escalation against
    # the vendor's stated typical_annual_uplift range
    uplift_low = procurement_intel.typical_annual_uplift_low if procurement_intel else None
    uplift_high = procurement_intel.typical_annual_uplift_high if procurement_intel else None
    uplift_assessment = _assess_uplift(avg_rate, uplift_low, uplift_high)

    return VendorEscalationBenchmarkRead(
        vendor_id=vendor_id,
        vendor_name=vendor_name,
        avg_escalation_rate=avg_rate,
        product_count=len(aggregates),
        time_period=most_recent_period,
        vendor_uplift_low=uplift_low,
        vendor_uplift_high=uplift_high,
        uplift_assessment=uplift_assessment,
        product_criticality_filter=product_criticality,
        pricing_model_filter=pricing_model,
        license_structure_filter=license_structure,
    )


def _assess_uplift(
    observed_rate: Decimal | None,
    uplift_low: Decimal | None,
    uplift_high: Decimal | None,
) -> str | None:
    """Compare observed escalation rate against the vendor's uplift reference band.

    Returns:
        "below_vendor_range"  — observed rate is below typical_annual_uplift_low
        "within_vendor_range" — observed rate falls within [low, high]
        "above_vendor_range"  — observed rate exceeds typical_annual_uplift_high
        None                  — insufficient data (no observed rate or no vendor band)
    """
    if observed_rate is None or uplift_low is None or uplift_high is None:
        return None
    if observed_rate < uplift_low:
        return "below_vendor_range"
    if observed_rate > uplift_high:
        return "above_vendor_range"
    return "within_vendor_range"


async def get_vendor_pricing_comparison(
    session: AsyncSession,
    vendor_ids: list[UUID],
    product_criticality: str | None = None,
    pricing_model: str | None = None,
    license_structure: str | None = None,
) -> list[dict]:
    """Compare pricing patterns across multiple vendors.

    Returns a list of VendorEscalationBenchmarkRead-like dicts, one per vendor.
    Only returns vendors with at least one aggregate (contributor_count >= 5).
    """
    results = []
    for vendor_id in vendor_ids:
        escalation = await get_escalation_rate_benchmark(
            session, vendor_id,
            product_criticality=product_criticality,
            pricing_model=pricing_model,
            license_structure=license_structure,
        )
        if escalation and escalation.product_count > 0:
            results.append(escalation.model_dump())
    return results
