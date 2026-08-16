"""TCO (Total Cost of Ownership) Service for scenario analysis.

Phase 4c: Coverage-Gap-Aware Rationalisation moat feature.
Phase 2A: Vendor procurement intel integration — switching difficulty,
          annual uplift projections, discount anchoring, transition risk,
          and relationship score enrichment.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.scenarios.models import OptimisationScenario, ScenarioAction
from app.domains.scenarios.schemas import (
    ScenarioTCORead,
    TCOHeuristicRates,
    TCOTransitionRisk,
    TCOVendorIntel,
    TCOYearBreakdown,
)
from app.domains.contracts.models import Subscription, SubscriptionDependency
from app.shared.enums import ScenarioActionType
from app.shared.fx import get_fx_rate_map
from app.core.exceptions import EntityNotFound


# Switching difficulty score thresholds — stable product semantics, never tenant-configurable.
# Maps computed numeric score (0–100) to switching cost multiplier bands.
_SD_VERY_HIGH = Decimal("75")
_SD_HIGH      = Decimal("50")
_SD_MEDIUM    = Decimal("25")


def _switching_cost_from_difficulty(
    switching_difficulty_score: Decimal | None,
    annual_cost: Decimal,
    license_structure: str | None = None,
) -> Decimal:
    """Compute one-time switching cost from computed numeric score (0–100).

    license_structure amplifier (applied after difficulty multiplier):
      REDISTRIBUTION_LICENSE   → ×1.40
      MACHINE_READABLE_LICENSE → ×1.35
      ENTERPRISE_WIDE          → ×1.20
      all others / None        → no amplification
    """
    if switching_difficulty_score is None:
        return Decimal("0")
    if switching_difficulty_score >= _SD_VERY_HIGH:
        multiplier = Decimal("0.35")
    elif switching_difficulty_score >= _SD_HIGH:
        multiplier = Decimal("0.20")
    elif switching_difficulty_score >= _SD_MEDIUM:
        multiplier = Decimal("0.10")
    else:
        multiplier = Decimal("0.05")
    base = annual_cost * multiplier
    if license_structure == "REDISTRIBUTION_LICENSE":
        base = base * Decimal("1.40")
    elif license_structure == "MACHINE_READABLE_LICENSE":
        base = base * Decimal("1.35")
    elif license_structure == "ENTERPRISE_WIDE":
        base = base * Decimal("1.20")
    return base.quantize(Decimal("0.01"))


async def estimate_scenario_switching_cost(
    session: AsyncSession,
    tenant_id: UUID,
    scenario_actions: list[ScenarioAction],
) -> Decimal:
    """Quick estimate of total one-time switching cost for a scenario.

    Mirrors the full TCO engine switching cost logic exactly:
      - SUBSTITUTE_PRODUCT: charges switching cost (full TCO line 283)
      - CONSOLIDATE_VENDOR:  charges switching cost (full TCO line 330)
      - CANCEL_SUBSCRIPTION: no switching cost (full TCO intentionally omits it)

    Source vendor resolved via subscription → contract join (same path as full TCO).
    Returns Decimal("0") when no chargeable actions or no vendor risk data available.
    Used by ScenarioRead list view — does NOT invoke the full TCO engine.
    """
    from sqlalchemy import select as _select
    from app.domains.contracts.models import Contract
    from app.domains.portfolio_insights import repository as pi_repo

    _chargeable = {ScenarioActionType.SUBSTITUTE_PRODUCT, ScenarioActionType.CONSOLIDATE_VENDOR}

    total = Decimal("0")
    for action in scenario_actions:
        if action.action_type not in _chargeable:
            continue
        if action.subscription_id is None or action.current_cost is None:
            continue
        sub_row = await session.execute(
            _select(Contract.vendor_id, Subscription.license_structure)
            .join(Subscription, Subscription.contract_id == Contract.contract_id)
            .where(Subscription.subscription_id == action.subscription_id)
        )
        sub_data = sub_row.one_or_none()
        if sub_data is None:
            continue
        source_vendor_id = sub_data[0]
        license_structure = sub_data[1]
        if source_vendor_id is None:
            continue
        vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
            session, tenant_id, source_vendor_id
        )
        sw = vendor_risk.switching_difficulty if vendor_risk else None
        total += _switching_cost_from_difficulty(
            sw, Decimal(str(action.current_cost)), license_structure
        )
    return total


def _transition_risk_level(
    product_criticality: str | None,
) -> str:
    """Derive a transition risk level from product criticality."""
    high_criticalities = {"CRITICAL", "MISSION_CRITICAL"}
    if product_criticality in high_criticalities:
        return "HIGH"
    if product_criticality in {"IMPORTANT", "HIGH"}:
        return "MEDIUM"
    return "LOW"


def _transition_risk_notes(
    product_criticality: str | None,
) -> str | None:
    """Generate human-readable risk notes."""
    if product_criticality:
        return f"Product criticality: {product_criticality}"
    return None


async def compute_scenario_tco(
    session: AsyncSession,
    scenario_id: UUID,
    tenant_id: UUID,
) -> ScenarioTCORead:
    """Compute Total Cost of Ownership for a scenario over 3 years.

    Phase 2A enhancements:
    - Switching difficulty → one-time cost component (Gap 1a)
    - Vendor annual uplift → multi-year price growth modelling (Gap 1b)
    - Product criticality/embeddedness → transition risk assessment (Gap 1c)
    - Discount range anchoring → adjust target vendor cost estimates (Gap 1d)
    - Relationship score display (Gap 3)
    """
    from app.domains.vendors import service as vendor_service
    from app.domains.tenants.service import get_configuration as get_tenant_config

    # Step 1: Get scenario with actions and tenant config
    scenario = await _get_scenario_with_actions(session, scenario_id, tenant_id)
    config = await get_tenant_config(session, tenant_id)
    retraining_pct = config.tco_retraining_pct
    expansion_premium_pct = config.tco_expansion_premium_pct
    reporting_currency = config.tenant.reporting_currency

    # Verify all actions are in reporting currency (Rule 4 contract)
    currencies = {a.currency_code for a in scenario.actions if a.currency_code is not None}
    if currencies and currencies != {reporting_currency}:
        raise ValueError(
            f"TCO aggregation currency mismatch: expected {reporting_currency}, "
            f"found {currencies}. ScenarioAction monetary fields must be in "
            f"reporting_currency per Rule 4."
        )

    # FX map for converting target subscription costs to reporting currency
    fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)

    # Step 2: Compute yearly costs and savings
    year1_savings = Decimal(0)
    year2_savings = Decimal(0)
    year3_savings = Decimal(0)
    total_switchover = Decimal(0)
    total_parallel_running = Decimal(0)
    total_retraining = Decimal(0)
    total_switching_cost = Decimal(0)
    year1_uplift_cost = Decimal(0)
    year2_uplift_cost = Decimal(0)
    year3_uplift_cost = Decimal(0)
    year1_discount_adj = Decimal(0)
    year2_discount_adj = Decimal(0)
    year3_discount_adj = Decimal(0)

    transition_risks: list[TCOTransitionRisk] = []
    target_vendor_intel: TCOVendorIntel | None = None

    # Collect the target vendor ID from actions (for vendor intel enrichment)
    _target_vendor_id: UUID | None = None
    for action in scenario.actions:
        if action.target_vendor_id is not None:
            _target_vendor_id = action.target_vendor_id
            break

    # Fetch vendor procurement intel for the target vendor (if any)
    procurement_intel = None
    if _target_vendor_id is not None:
        procurement_intel = await vendor_service.get_vendor_procurement_intel(
            session, _target_vendor_id
        )

    # Fetch relationship score for display enrichment (Gap 3)
    relationship_score_val: int | None = None
    if _target_vendor_id is not None:
        rel_score = await vendor_service.get_latest_vendor_relationship_score(
            session, _target_vendor_id, tenant_id
        )
        if rel_score is not None:
            relationship_score_val = rel_score.overall_score

    # Fetch vendor risk score for source vendor — informs risk-adjusted switching cost (Phase 4)
    source_vendor_risk = None
    if _target_vendor_id is not None:
        # Source vendor is the vendor being substituted/cancelled — read from subscriptions
        source_vendor_id = None
        for action in scenario.actions:
            if action.action_type in [
                ScenarioActionType.CANCEL_SUBSCRIPTION,
                ScenarioActionType.SUBSTITUTE_PRODUCT,
            ] and action.subscription_id is not None:
                from app.domains.contracts.models import Contract
                from sqlalchemy import select as _select
                sub_row = await session.execute(
                    _select(Contract.vendor_id)
                    .join(Subscription, Subscription.contract_id == Contract.contract_id)
                    .where(Subscription.subscription_id == action.subscription_id)
                )
                vid = sub_row.scalar_one_or_none()
                if vid is not None:
                    source_vendor_id = vid
                break
        if source_vendor_id is not None:
            from app.domains.portfolio_insights import repository as pi_repo
            source_vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
                session, tenant_id, source_vendor_id
            )

    # Build target vendor intel summary
    if procurement_intel is not None:
        target_vendor_intel = TCOVendorIntel(
            vendor_id=procurement_intel.vendor_id,
            vendor_name=procurement_intel.vendor_name,
            relationship_score=relationship_score_val,
            typical_discount_range_low=procurement_intel.typical_discount_range_low,
            typical_discount_range_high=procurement_intel.typical_discount_range_high,
            typical_annual_uplift_low=procurement_intel.typical_annual_uplift_low,
            typical_annual_uplift_high=procurement_intel.typical_annual_uplift_high,
            vendor_quadrant=source_vendor_risk.quadrant if source_vendor_risk else None,
            business_criticality=source_vendor_risk.business_criticality if source_vendor_risk else None,
            embeddedness_rollup=source_vendor_risk.embeddedness_rollup if source_vendor_risk else None,
            vendor_risk_score=source_vendor_risk.final_score if source_vendor_risk else None,
        )

    for action in scenario.actions:
        action_type_val = (
            action.action_type.value
            if hasattr(action.action_type, "value")
            else str(action.action_type)
        )

        if action.action_type in [
            ScenarioActionType.CANCEL_SUBSCRIPTION,
            ScenarioActionType.SUBSTITUTE_PRODUCT,
        ]:
            # Use action.current_cost (reporting currency, Rule 4) as the savings base.
            # subscription.annual_cost is in local currency and must NOT be mixed with
            # action.proposed_cost which is in reporting currency (Bug 11 fix).
            subscription = await _get_subscription(
                session, action.subscription_id, tenant_id
            )
            annual_savings = action.current_cost

            # For substitutions, reduce savings by the proposed cost (both reporting currency)
            if action.action_type == ScenarioActionType.SUBSTITUTE_PRODUCT:
                annual_savings -= action.proposed_cost

            # Get switchover costs from dependencies
            dependencies = await _get_subscription_dependencies(
                session, action.subscription_id, tenant_id
            )

            switchover_cost = sum(
                dep.switchover_cost_estimate or Decimal(0) for dep in dependencies
            )
            switchover_time_days = max(
                (dep.switchover_time_days or 0 for dep in dependencies), default=0
            )

            # Estimate parallel running cost during transition.
            # Use action.current_cost (reporting currency) — not subscription.annual_cost
            # which is in local currency (Bug 11 fix, same reasoning as annual_savings above).
            parallel_running_months = min(switchover_time_days // 30, 6)
            parallel_cost = (
                (action.current_cost / Decimal(12))
                * Decimal(parallel_running_months)
            )

            # Estimate retraining cost (tenant-configured %, default 10%)
            retraining_cost = switchover_cost * retraining_pct

            # Phase 2A Gap 1a: Switching difficulty cost for SUBSTITUTE_PRODUCT
            # Phase 4: Amplify when vendor is STRATEGIC_LOCKIN or business_criticality > 75
            switching_cost = Decimal("0")
            if action.action_type == ScenarioActionType.SUBSTITUTE_PRODUCT:
                if source_vendor_risk is not None:
                    switching_cost = _switching_cost_from_difficulty(
                        source_vendor_risk.switching_difficulty,
                        action.current_cost,
                        subscription.license_structure if subscription else None,
                    )
                # Risk-informed amplifier: high-criticality vendors cost more to exit
                if source_vendor_risk is not None:
                    is_lockin = source_vendor_risk.quadrant == "STRATEGIC_LOCKIN"
                    is_high_crit = source_vendor_risk.business_criticality >= Decimal("75")
                    if is_lockin:
                        switching_cost = switching_cost * Decimal("1.5")  # 50% premium
                    elif is_high_crit:
                        switching_cost = switching_cost * Decimal("1.25")  # 25% premium

            # Phase 2A Gap 1c: Transition risk for CANCEL/REPLACE
            product_id = subscription.product_id if subscription else None
            if product_id is not None:
                criticality = await vendor_service.get_product_criticality(
                    session, product_id
                )
                risk_level = _transition_risk_level(criticality)
                transition_risks.append(TCOTransitionRisk(
                    action_id=action.action_id,
                    action_type=action_type_val,
                    product_criticality=criticality,
                    risk_level=risk_level,
                    risk_notes=_transition_risk_notes(criticality),
                ))

            # Accumulate
            year1_savings += annual_savings
            year2_savings += annual_savings
            year3_savings += annual_savings
            total_switchover += switchover_cost
            total_parallel_running += parallel_cost
            total_retraining += retraining_cost
            total_switching_cost += switching_cost

        elif action.action_type == ScenarioActionType.CONSOLIDATE_VENDOR:
            # Fetch source subscription first so license_structure is available below
            subscription = await _get_subscription(
                session, action.subscription_id, tenant_id
            )

            # Savings = full cost of the cancelled subscription
            annual_savings = action.current_cost - action.proposed_cost
            year1_savings += annual_savings
            year2_savings += annual_savings
            year3_savings += annual_savings

            # Phase 2A Gap 1a: Switching difficulty cost for CONSOLIDATE_VENDOR
            if source_vendor_risk is not None:
                switching_cost = _switching_cost_from_difficulty(
                    source_vendor_risk.switching_difficulty,
                    action.current_cost,
                    subscription.license_structure if subscription else None,
                )
                total_switching_cost += switching_cost

            # Model expansion cost on the target vendor's existing subscription
            if action.target_subscription_id is not None:
                try:
                    target_sub = await _get_subscription(
                        session, action.target_subscription_id, tenant_id
                    )
                    # GAP 2: can't model an expansion premium on a target subscription
                    # with an unknown fee — skip this enrichment, same as a target
                    # subscription that can't be found at all.
                    if target_sub.annual_cost is not None:
                        # FX-convert target subscription cost to reporting currency —
                        # target_sub.annual_cost is in the subscription's local currency.
                        target_fx = fx_map.get(target_sub.currency_code, Decimal("1"))
                        target_cost_normalised = target_sub.annual_cost * target_fx
                        expansion_premium = target_cost_normalised * expansion_premium_pct

                        # Phase 2A Gap 1d: Anchor expansion premium to discount range
                        if procurement_intel is not None and procurement_intel.typical_discount_range_high is not None:
                            discount_factor = Decimal("1") - (
                                procurement_intel.typical_discount_range_high / Decimal("100")
                            )
                            expansion_premium = (expansion_premium * discount_factor).quantize(
                                Decimal("0.01")
                            )
                            discount_adj = target_cost_normalised * expansion_premium_pct - expansion_premium
                            year1_discount_adj += discount_adj

                        total_switchover += expansion_premium
                except EntityNotFound:
                    pass

            # Phase 2A Gap 1b: Multi-year uplift projections
            if procurement_intel is not None:
                uplift_low = procurement_intel.typical_annual_uplift_low
                uplift_high = procurement_intel.typical_annual_uplift_high
                if uplift_low is not None and uplift_high is not None:
                    # Use midpoint of uplift range as the projected annual increase
                    uplift_mid = ((uplift_low + uplift_high) / Decimal("2") / Decimal("100"))
                    # Uplift applies to the proposed_cost (cost on target vendor)
                    base_cost = action.proposed_cost
                    # Year 2: one year of uplift on target vendor cost
                    y2_uplift = (base_cost * uplift_mid).quantize(Decimal("0.01"))
                    # Year 3: total uplift above baseline = base * ((1+r)^2 - 1)
                    # base*(1+r)*r only gives the marginal Y2→Y3 increase; adding base*r gives the correct cumulative amount
                    y3_uplift = (base_cost * ((Decimal("1") + uplift_mid) ** 2 - Decimal("1"))).quantize(Decimal("0.01"))
                    year2_uplift_cost += y2_uplift
                    year3_uplift_cost += y3_uplift

            # Phase 2A Gap 1c: Transition risk for the subscription being consolidated away
            product_id = subscription.product_id if subscription else None
            if product_id is not None:
                criticality = await vendor_service.get_product_criticality(
                    session, product_id
                )
                risk_level = _transition_risk_level(criticality)
                transition_risks.append(TCOTransitionRisk(
                    action_id=action.action_id,
                    action_type=action_type_val,
                    product_criticality=criticality,
                    risk_level=risk_level,
                    risk_notes=_transition_risk_notes(criticality),
                ))

        elif action.action_type == ScenarioActionType.REDUCE_SEATS:
            # For seat reductions, savings are immediate and recurring
            annual_savings = action.current_cost - action.proposed_cost
            year1_savings += annual_savings
            year2_savings += annual_savings
            year3_savings += annual_savings

    # Build year breakdowns with Phase 2A cost components
    year_breakdowns = [
        TCOYearBreakdown(
            year=1,
            subscription_cost_savings=year1_savings,
            switchover_costs=total_switchover,
            parallel_running_costs=total_parallel_running,
            retraining_costs=total_retraining,
            switching_cost_component=total_switching_cost,
            vendor_uplift_cost=year1_uplift_cost,
            discount_adjustment=year1_discount_adj,
            net_savings=year1_savings
            - total_switchover
            - total_parallel_running
            - total_retraining
            - total_switching_cost
            + year1_discount_adj,
        ),
        TCOYearBreakdown(
            year=2,
            subscription_cost_savings=year2_savings,
            switchover_costs=Decimal(0),
            parallel_running_costs=Decimal(0),
            retraining_costs=Decimal(0),
            vendor_uplift_cost=year2_uplift_cost,
            discount_adjustment=year2_discount_adj,
            net_savings=year2_savings - year2_uplift_cost,
        ),
        TCOYearBreakdown(
            year=3,
            subscription_cost_savings=year3_savings,
            switchover_costs=Decimal(0),
            parallel_running_costs=Decimal(0),
            retraining_costs=Decimal(0),
            vendor_uplift_cost=year3_uplift_cost,
            discount_adjustment=year3_discount_adj,
            net_savings=year3_savings - year3_uplift_cost,
        ),
    ]

    # Calculate break-even month (including switching cost + vendor uplift in years 2-3)
    total_upfront = total_switchover + total_parallel_running + total_retraining + total_switching_cost
    breakeven_month = _calculate_breakeven_month(
        year1_savings, total_switchover + total_switching_cost, total_parallel_running, total_retraining,
        year2_uplift=year2_uplift_cost,
        year3_uplift=year3_uplift_cost,
    )

    # Calculate 3-year totals
    total_3year_savings = sum(yb.net_savings for yb in year_breakdowns)

    return ScenarioTCORead(
        reporting_currency=reporting_currency,
        scenario_id=scenario_id,
        scenario_name=scenario.scenario_name,
        year_breakdowns=year_breakdowns,
        breakeven_month=breakeven_month,
        total_3year_savings=total_3year_savings,
        total_switchover_costs=total_switchover,
        total_switching_cost_component=total_switching_cost,
        transition_risks=transition_risks,
        target_vendor_intel=target_vendor_intel,
        heuristic_rates=TCOHeuristicRates(
            retraining_pct=retraining_pct,
            expansion_premium_pct=expansion_premium_pct,
        ),
    )


# ─── Helper Functions ──────────────────────────────────────────────────────────


async def _get_scenario_with_actions(
    session: AsyncSession,
    scenario_id: UUID,
    tenant_id: UUID,
) -> OptimisationScenario:
    """Get scenario with all actions loaded."""
    stmt = select(OptimisationScenario).where(
        OptimisationScenario.scenario_id == scenario_id,
        OptimisationScenario.tenant_id == tenant_id,
    )
    result = await session.execute(stmt)
    scenario = result.scalar_one_or_none()

    if not scenario:
        raise EntityNotFound("OptimisationScenario", scenario_id)

    return scenario


async def _get_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> Subscription:
    """Get subscription by ID."""
    stmt = select(Subscription).where(
        Subscription.subscription_id == subscription_id,
        Subscription.tenant_id == tenant_id,
        Subscription.deleted_at.is_(None),
    )
    result = await session.execute(stmt)
    subscription = result.scalar_one_or_none()

    if not subscription:
        raise EntityNotFound("Subscription", subscription_id)

    return subscription


async def _get_subscription_dependencies(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> list[SubscriptionDependency]:
    """Get all dependencies for a subscription."""
    stmt = select(SubscriptionDependency).where(
        SubscriptionDependency.subscription_id == subscription_id,
        SubscriptionDependency.tenant_id == tenant_id,
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


def _calculate_breakeven_month(
    annual_savings: Decimal,
    switchover_cost: Decimal,
    parallel_cost: Decimal,
    retraining_cost: Decimal,
    *,
    year2_uplift: Decimal = Decimal(0),
    year3_uplift: Decimal = Decimal(0),
) -> int | None:
    """Calculate which month cumulative savings turn positive.

    Bug 21 fix: uses math.ceil instead of banker's rounding.
    Bug 22 fix: accounts for vendor uplift reducing net savings in years 2-3.

    Returns:
        Month number (1-36) when breakeven occurs, or None if never breaks even
        within 3 years or if there are no savings.
    """
    import math

    monthly_savings_yr1 = annual_savings / Decimal(12)
    # Years 2-3: net savings reduced by vendor uplift (spread monthly)
    monthly_savings_yr2 = (annual_savings - year2_uplift) / Decimal(12)
    monthly_savings_yr3 = (annual_savings - year3_uplift) / Decimal(12)

    total_upfront_costs = switchover_cost + parallel_cost + retraining_cost

    if monthly_savings_yr1 <= 0:
        return None  # Never breaks even

    # Simulate month-by-month to find first month where cumulative > 0
    cumulative = -total_upfront_costs
    for month in range(1, 37):
        if month <= 12:
            cumulative += monthly_savings_yr1
        elif month <= 24:
            cumulative += monthly_savings_yr2
        else:
            cumulative += monthly_savings_yr3

        if cumulative >= 0:
            return month

    return None  # Not reached within 3 years
