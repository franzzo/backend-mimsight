"""TCO (Total Cost of Ownership) Service for scenario analysis.

Phase 4c: Coverage-Gap-Aware Rationalisation moat feature.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.scenarios.models import OptimisationScenario, ScenarioAction
from app.domains.scenarios.schemas import ScenarioTCORead, TCOYearBreakdown
from app.domains.contracts.models import Subscription, SubscriptionDependency
from app.shared.enums import ScenarioActionType
from app.core.exceptions import EntityNotFound


async def compute_scenario_tco(
    session: AsyncSession,
    scenario_id: UUID,
    tenant_id: UUID,
) -> ScenarioTCORead:
    """Compute Total Cost of Ownership for a scenario over 3 years.

    Algorithm:
    1. Get all scenario actions (cancellations, substitutions)
    2. For each action:
       a. Calculate subscription cost savings per year
       b. Get switchover costs from SubscriptionDependency
       c. Estimate parallel running period (overlap during transition)
       d. Estimate retraining costs from dependency data
    3. Build year-by-year breakdown (Year 1, 2, 3)
    4. Calculate break-even month
    5. Calculate net 3-year savings

    Returns:
        ScenarioTCORead with:
        - year_breakdowns: Cost/savings for each year
        - breakeven_month: When cumulative savings turn positive
        - total_3year_savings: Net savings over 3 years
        - total_switchover_costs: Total one-time costs
    """
    # Step 1: Get scenario with actions
    scenario = await _get_scenario_with_actions(session, scenario_id, tenant_id)

    # Step 2: Compute yearly costs and savings
    year1_savings = Decimal(0)
    year2_savings = Decimal(0)
    year3_savings = Decimal(0)
    total_switchover = Decimal(0)
    total_parallel_running = Decimal(0)
    total_retraining = Decimal(0)

    for action in scenario.actions:
        if action.action_type in [
            ScenarioActionType.CANCEL_SUBSCRIPTION,
            ScenarioActionType.SUBSTITUTE_PRODUCT,
        ]:
            # Get subscription annual cost
            subscription = await _get_subscription(
                session, action.subscription_id, tenant_id
            )
            annual_savings = subscription.annual_cost

            # For substitutions, reduce savings by the proposed cost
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

            # Estimate parallel running (subscription cost during transition)
            # Assume parallel running for the switchover period, max 6 months
            parallel_running_months = min(switchover_time_days // 30, 6)
            parallel_cost = (
                (subscription.annual_cost / Decimal(12))
                * Decimal(parallel_running_months)
            )

            # Estimate retraining (10% of switchover cost as heuristic)
            retraining_cost = switchover_cost * Decimal("0.1")

            # Accumulate
            year1_savings += annual_savings
            year2_savings += annual_savings
            year3_savings += annual_savings
            total_switchover += switchover_cost
            total_parallel_running += parallel_cost
            total_retraining += retraining_cost

        elif action.action_type == ScenarioActionType.CONSOLIDATE_VENDOR:
            # Savings = full cost of the cancelled subscription (proposed_cost is 0)
            annual_savings = action.current_cost - action.proposed_cost
            year1_savings += annual_savings
            year2_savings += annual_savings
            year3_savings += annual_savings

            # Model expansion cost on the target vendor's existing subscription
            # when target_subscription_id is known (Year 1 one-time cost).
            if action.target_subscription_id is not None:
                try:
                    target_sub = await _get_subscription(
                        session, action.target_subscription_id, tenant_id
                    )
                    # Expansion premium: 15% of the target subscription's annual cost.
                    # This reflects typical tier-upgrade or seat-expansion premium when
                    # absorbing a cancelled vendor's users.
                    expansion_premium = target_sub.annual_cost * Decimal("0.15")
                    total_switchover += expansion_premium
                except EntityNotFound:
                    # target_subscription was soft-deleted after this action was saved.
                    # Hard deletes clear the FK via ondelete="SET NULL"; soft deletes
                    # leave the FK column intact but exclude the row from active queries.
                    # Omit the expansion premium — TCO remains valid but conservatively
                    # understates Year 1 switchover costs until the action is updated.
                    pass
            # If only target_vendor_id is set but no target_subscription_id,
            # the expansion cost is not modelled (conservative — savings are
            # understated). The TCO output already surfaces this implicitly via
            # zero switchover costs on the receiving side.

        elif action.action_type == ScenarioActionType.REDUCE_SEATS:
            # For seat reductions, savings are immediate and recurring
            annual_savings = action.current_cost - action.proposed_cost
            year1_savings += annual_savings
            year2_savings += annual_savings
            year3_savings += annual_savings

    # Build year breakdowns
    year_breakdowns = [
        TCOYearBreakdown(
            year=1,
            subscription_cost_savings=year1_savings,
            switchover_costs=total_switchover,
            parallel_running_costs=total_parallel_running,
            retraining_costs=total_retraining,
            net_savings=year1_savings
            - total_switchover
            - total_parallel_running
            - total_retraining,
        ),
        TCOYearBreakdown(
            year=2,
            subscription_cost_savings=year2_savings,
            switchover_costs=Decimal(0),  # One-time cost in Year 1
            parallel_running_costs=Decimal(0),
            retraining_costs=Decimal(0),
            net_savings=year2_savings,
        ),
        TCOYearBreakdown(
            year=3,
            subscription_cost_savings=year3_savings,
            switchover_costs=Decimal(0),
            parallel_running_costs=Decimal(0),
            retraining_costs=Decimal(0),
            net_savings=year3_savings,
        ),
    ]

    # Calculate break-even month
    breakeven_month = _calculate_breakeven_month(
        year1_savings, total_switchover, total_parallel_running, total_retraining
    )

    # Calculate 3-year totals
    total_3year_savings = sum(yb.net_savings for yb in year_breakdowns)

    return ScenarioTCORead(
        scenario_id=scenario_id,
        scenario_name=scenario.scenario_name,
        year_breakdowns=year_breakdowns,
        breakeven_month=breakeven_month,
        total_3year_savings=total_3year_savings,
        total_switchover_costs=total_switchover,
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
) -> int | None:
    """Calculate which month cumulative savings turn positive.

    Returns:
        Month number (1-36) when breakeven occurs, or None if never breaks even
        within 3 years or if there are no savings.
    """
    monthly_savings = annual_savings / Decimal(12)
    total_upfront_costs = switchover_cost + parallel_cost + retraining_cost

    if monthly_savings <= 0:
        return None  # Never breaks even

    months_to_breakeven = int(
        (total_upfront_costs / monthly_savings).to_integral_value()
    )

    if months_to_breakeven > 36:  # Beyond 3 years
        return None

    return months_to_breakeven
