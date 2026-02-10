"""Repository layer for dashboard aggregation queries.

All dashboard metrics use SQL GROUP BY / SUM / COUNT / AVG —
no Python-side computation for aggregates.
"""

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, case, func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import Contract, Subscription, SubscriptionCostHistory
from app.domains.costs.models import TenantFxRate
from app.domains.overlaps.models import OverlapAnalysis
from app.domains.renewals.models import RenewalMilestone
from app.domains.reporting.models import ReportExport
from app.domains.scenarios.models import OptimisationScenario, ScenarioAction
from app.domains.tenants.models import BusinessUnit, Tenant
from app.domains.usage.models import UsageRecord
from app.domains.vendors.models import Vendor, VendorProduct
from app.shared.enums import AlertStatus, ScenarioActionType


# ─── Overview Dashboard ──────────────────────────────────────────────────────


async def get_total_active_subscriptions(session: AsyncSession) -> int:
    result = await session.execute(
        select(func.count()).select_from(Subscription).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    return result.scalar_one()


async def get_total_annual_spend(session: AsyncSession) -> Decimal:
    result = await session.execute(
        select(func.coalesce(func.sum(Subscription.annual_cost), 0)).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    return result.scalar_one()


async def get_vendor_count(session: AsyncSession) -> int:
    result = await session.execute(
        select(func.count(Contract.vendor_id.distinct())).where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
        )
    )
    return result.scalar_one()


async def get_spend_by_vendor(session: AsyncSession) -> list[tuple]:
    """Return (vendor_id, vendor_name, total_annual_cost, subscription_count)
    ordered by total desc. Returns all vendors; caller truncates to top 10 + other."""
    q = (
        select(
            Contract.vendor_id,
            Vendor.vendor_name,
            func.coalesce(func.sum(Subscription.annual_cost), 0).label("total_cost"),
            func.count(Subscription.subscription_id).label("sub_count"),
        )
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Contract.deleted_at.is_(None),
        )
        .group_by(Contract.vendor_id, Vendor.vendor_name)
        .order_by(func.sum(Subscription.annual_cost).desc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_spend_by_business_unit(session: AsyncSession) -> list[tuple]:
    """Return (business_unit_id, unit_name, total_annual_cost)."""
    q = (
        select(
            Subscription.business_unit_id,
            BusinessUnit.unit_name,
            func.coalesce(func.sum(Subscription.annual_cost), 0).label("total_cost"),
        )
        .join(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(Subscription.business_unit_id, BusinessUnit.unit_name)
        .order_by(func.sum(Subscription.annual_cost).desc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_spend_by_commodity_category(session: AsyncSession) -> list[tuple]:
    """Return (category_name, total_annual_cost, subscription_count).

    Joins: subscription -> product -> commodity_coverage -> commodity -> category.
    """
    from app.shared.reference_data import Commodity, CommodityCategory
    from app.domains.vendors.models import ProductCommodityCoverage

    q = (
        select(
            CommodityCategory.category_name,
            func.coalesce(func.sum(Subscription.annual_cost), 0).label("total_cost"),
            func.count(Subscription.subscription_id.distinct()).label("sub_count"),
        )
        .join(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .join(
            ProductCommodityCoverage,
            VendorProduct.product_id == ProductCommodityCoverage.product_id,
        )
        .join(Commodity, ProductCommodityCoverage.commodity_id == Commodity.commodity_id)
        .join(
            CommodityCategory,
            Commodity.category_id == CommodityCategory.category_id,
        )
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(CommodityCategory.category_name)
        .order_by(func.sum(Subscription.annual_cost).desc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_subscription_count_by_status(session: AsyncSession) -> list[tuple]:
    """Return (status, count)."""
    q = (
        select(
            Subscription.subscription_status,
            func.count().label("cnt"),
        )
        .where(Subscription.deleted_at.is_(None))
        .group_by(Subscription.subscription_status)
        .order_by(func.count().desc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_average_cost_per_subscription(session: AsyncSession) -> Decimal:
    result = await session.execute(
        select(func.coalesce(func.avg(Subscription.annual_cost), 0)).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    return result.scalar_one()


# ─── Renewals Dashboard ─────────────────────────────────────────────────────


async def get_contracts_expiring_by_month(
    session: AsyncSession, months: int = 12
) -> list[tuple]:
    """Return (month_str, contract_count, total_value_at_risk) for the next N months."""
    today = date.today()
    horizon = today + timedelta(days=months * 31)

    q = (
        select(
            func.to_char(Contract.contract_end_date, "YYYY-MM").label("month"),
            func.count().label("cnt"),
            func.coalesce(func.sum(Contract.annual_contract_value), 0).label("value"),
        )
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.contract_end_date >= today,
            Contract.contract_end_date <= horizon,
        )
        .group_by(func.to_char(Contract.contract_end_date, "YYYY-MM"))
        .order_by(func.to_char(Contract.contract_end_date, "YYYY-MM"))
    )
    result = await session.execute(q)
    return list(result.all())


async def get_notice_deadline_counts(
    session: AsyncSession,
) -> tuple[int, int, int]:
    """Return (count_30d, count_60d, count_90d) for notice deadlines."""
    today = date.today()

    async def _count_within(days: int) -> int:
        horizon = today + timedelta(days=days)
        result = await session.execute(
            select(func.count()).select_from(Contract).where(
                Contract.deleted_at.is_(None),
                Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
                Contract.notice_deadline_date.isnot(None),
                Contract.notice_deadline_date >= today,
                Contract.notice_deadline_date <= horizon,
            )
        )
        return result.scalar_one()

    return await _count_within(30), await _count_within(60), await _count_within(90)


async def get_auto_renewing_requiring_action(session: AsyncSession) -> int:
    """Count auto-renewal contracts with notice deadline within 30 days
    and no ACTIONED milestone."""
    today = date.today()
    horizon = today + timedelta(days=30)

    actioned_contracts = (
        select(RenewalMilestone.contract_id)
        .where(RenewalMilestone.alert_status == AlertStatus.ACTIONED)
        .distinct()
        .correlate(Contract)
    )

    result = await session.execute(
        select(func.count()).select_from(Contract).where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.auto_renewal.is_(True),
            Contract.notice_deadline_date.isnot(None),
            Contract.notice_deadline_date >= today,
            Contract.notice_deadline_date <= horizon,
            Contract.contract_id.notin_(actioned_contracts),
        )
    )
    return result.scalar_one()


async def get_contracts_by_risk_category(
    session: AsyncSession,
) -> list[tuple]:
    """Return (risk_level, count).

    Risk is computed from days to expiry:
    CRITICAL: <=30 days, HIGH: <=60, MEDIUM: <=90, LOW: >90
    (Simplified bucket for dashboard display; full composite uses renewals engine.)
    """
    today = date.today()

    q = (
        select(
            case(
                (Contract.contract_end_date <= today + timedelta(days=30), "CRITICAL"),
                (Contract.contract_end_date <= today + timedelta(days=60), "HIGH"),
                (Contract.contract_end_date <= today + timedelta(days=90), "MEDIUM"),
                else_="LOW",
            ).label("risk_level"),
            func.count().label("cnt"),
        )
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.contract_end_date >= today,
            Contract.contract_end_date <= today + timedelta(days=365),
        )
        .group_by(literal_column("risk_level"))
        .order_by(literal_column("cnt").desc())
    )
    result = await session.execute(q)
    return list(result.all())


# ─── Usage Dashboard ─────────────────────────────────────────────────────────


async def get_overall_utilisation_rate(session: AsyncSession) -> Decimal:
    """Cost-weighted average utilisation: SUM(util_pct * annual_cost) / SUM(annual_cost).

    Uses the latest usage record per subscription.
    """
    latest_usage = (
        select(
            UsageRecord.subscription_id,
            func.max(UsageRecord.period_end).label("max_period"),
        )
        .group_by(UsageRecord.subscription_id)
        .subquery()
    )

    q = (
        select(
            func.coalesce(
                func.sum(UsageRecord.utilisation_pct * Subscription.annual_cost)
                / func.nullif(func.sum(Subscription.annual_cost), 0),
                0,
            )
        )
        .join(latest_usage, and_(
            UsageRecord.subscription_id == latest_usage.c.subscription_id,
            UsageRecord.period_end == latest_usage.c.max_period,
        ))
        .join(Subscription, UsageRecord.subscription_id == Subscription.subscription_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            UsageRecord.utilisation_pct.isnot(None),
        )
    )
    result = await session.execute(q)
    return result.scalar_one()


async def get_under_utilised_summary(
    session: AsyncSession, threshold_pct: int
) -> tuple[int, Decimal]:
    """Return (count, total_waste_cost) for under-utilised subscriptions."""
    latest_usage = (
        select(
            UsageRecord.subscription_id,
            func.max(UsageRecord.period_end).label("max_period"),
        )
        .group_by(UsageRecord.subscription_id)
        .subquery()
    )

    q = (
        select(
            func.count().label("cnt"),
            func.coalesce(
                func.sum(
                    Subscription.annual_cost * (1 - UsageRecord.utilisation_pct / 100)
                ),
                0,
            ).label("waste"),
        )
        .join(latest_usage, and_(
            UsageRecord.subscription_id == latest_usage.c.subscription_id,
            UsageRecord.period_end == latest_usage.c.max_period,
        ))
        .join(Subscription, UsageRecord.subscription_id == Subscription.subscription_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            UsageRecord.utilisation_pct.isnot(None),
            UsageRecord.utilisation_pct < threshold_pct,
            UsageRecord.utilisation_pct > 0,
        )
    )
    result = await session.execute(q)
    row = result.one()
    return row[0], row[1]


async def get_dormant_summary(
    session: AsyncSession, dormant_months: int
) -> tuple[int, Decimal]:
    """Return (count, total_cost) for dormant subscriptions (no usage in N months)."""
    cutoff = date.today() - timedelta(days=dormant_months * 30)

    # Subscriptions WITH recent usage
    has_recent_usage = (
        select(UsageRecord.subscription_id)
        .where(UsageRecord.period_end >= cutoff)
        .distinct()
    )

    q = (
        select(
            func.count().label("cnt"),
            func.coalesce(func.sum(Subscription.annual_cost), 0).label("total_cost"),
        )
        .select_from(Subscription)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Subscription.subscription_id.notin_(has_recent_usage),
            # Exclude subscriptions started within the dormant threshold —
            # they haven't had enough time to generate usage data yet.
            Subscription.start_date <= cutoff,
        )
    )
    result = await session.execute(q)
    row = result.one()
    return row[0], row[1]


async def get_utilisation_by_vendor(session: AsyncSession) -> list[tuple]:
    """Return (vendor_name, avg_utilisation_pct, subscription_count)."""
    latest_usage = (
        select(
            UsageRecord.subscription_id,
            func.max(UsageRecord.period_end).label("max_period"),
        )
        .group_by(UsageRecord.subscription_id)
        .subquery()
    )

    q = (
        select(
            Vendor.vendor_name,
            func.coalesce(func.avg(UsageRecord.utilisation_pct), 0).label("avg_util"),
            func.count(Subscription.subscription_id.distinct()).label("sub_count"),
        )
        .join(latest_usage, and_(
            UsageRecord.subscription_id == latest_usage.c.subscription_id,
            UsageRecord.period_end == latest_usage.c.max_period,
        ))
        .join(Subscription, UsageRecord.subscription_id == Subscription.subscription_id)
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            UsageRecord.utilisation_pct.isnot(None),
        )
        .group_by(Vendor.vendor_name)
        .order_by(func.avg(UsageRecord.utilisation_pct).asc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_utilisation_by_bu(session: AsyncSession) -> list[tuple]:
    """Return (unit_name, avg_utilisation_pct, subscription_count)."""
    latest_usage = (
        select(
            UsageRecord.subscription_id,
            func.max(UsageRecord.period_end).label("max_period"),
        )
        .group_by(UsageRecord.subscription_id)
        .subquery()
    )

    q = (
        select(
            BusinessUnit.unit_name,
            func.coalesce(func.avg(UsageRecord.utilisation_pct), 0).label("avg_util"),
            func.count(Subscription.subscription_id.distinct()).label("sub_count"),
        )
        .join(latest_usage, and_(
            UsageRecord.subscription_id == latest_usage.c.subscription_id,
            UsageRecord.period_end == latest_usage.c.max_period,
        ))
        .join(Subscription, UsageRecord.subscription_id == Subscription.subscription_id)
        .join(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            UsageRecord.utilisation_pct.isnot(None),
        )
        .group_by(BusinessUnit.unit_name)
        .order_by(func.avg(UsageRecord.utilisation_pct).asc())
    )
    result = await session.execute(q)
    return list(result.all())


# ─── Costs Dashboard ─────────────────────────────────────────────────────────


async def get_quarterly_spend_trend(
    session: AsyncSession, quarters: int = 4
) -> list[tuple]:
    """Return (quarter_str, total_spend) from cost history for the last N quarters."""
    q = (
        select(
            func.to_char(
                func.date_trunc("quarter", SubscriptionCostHistory.period_start),
                "YYYY-\"Q\"Q",
            ).label("quarter"),
            func.coalesce(func.sum(SubscriptionCostHistory.annual_cost), 0).label("spend"),
        )
        .where(
            SubscriptionCostHistory.period_start >= func.date_trunc(
                "quarter",
                func.current_date() - text(f"INTERVAL '{quarters} quarters'"),
            ),
        )
        .group_by(
            func.date_trunc("quarter", SubscriptionCostHistory.period_start),
        )
        .order_by(
            func.date_trunc("quarter", SubscriptionCostHistory.period_start),
        )
    )
    result = await session.execute(q)
    return list(result.all())


async def get_vendor_spend_by_quarter(
    session: AsyncSession, quarters: int = 4
) -> list[tuple]:
    """Return (vendor_name, quarter_str, total_spend)."""
    q = (
        select(
            Vendor.vendor_name,
            func.to_char(
                func.date_trunc("quarter", SubscriptionCostHistory.period_start),
                "YYYY-\"Q\"Q",
            ).label("quarter"),
            func.coalesce(func.sum(SubscriptionCostHistory.annual_cost), 0).label("spend"),
        )
        .join(
            Subscription,
            SubscriptionCostHistory.subscription_id == Subscription.subscription_id,
        )
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            SubscriptionCostHistory.period_start >= func.date_trunc(
                "quarter",
                func.current_date() - text(f"INTERVAL '{quarters} quarters'"),
            ),
        )
        .group_by(
            Vendor.vendor_name,
            func.date_trunc("quarter", SubscriptionCostHistory.period_start),
        )
        .order_by(
            Vendor.vendor_name,
            func.date_trunc("quarter", SubscriptionCostHistory.period_start),
        )
    )
    result = await session.execute(q)
    return list(result.all())


async def get_avg_seat_cost_by_vendor(session: AsyncSession) -> list[tuple]:
    """Return (vendor_name, avg_cost_per_seat)."""
    q = (
        select(
            Vendor.vendor_name,
            func.coalesce(
                func.avg(Subscription.annual_cost / func.nullif(Subscription.licensed_seats, 0)),
                0,
            ).label("avg_seat_cost"),
        )
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Subscription.licensed_seats.isnot(None),
            Subscription.licensed_seats > 0,
        )
        .group_by(Vendor.vendor_name)
        .order_by(func.avg(Subscription.annual_cost / func.nullif(Subscription.licensed_seats, 0)).desc())
    )
    result = await session.execute(q)
    return list(result.all())


async def get_cost_escalation_trend(
    session: AsyncSession, quarters: int = 4,
) -> list[tuple]:
    """Return (quarter_str, avg_change_pct) from cost history for the last N quarters.

    Aggregates SubscriptionCostHistory.change_percentage per quarter.
    """
    q = (
        select(
            func.to_char(
                func.date_trunc("quarter", SubscriptionCostHistory.period_start),
                "YYYY-\"Q\"Q",
            ).label("quarter"),
            func.coalesce(func.avg(SubscriptionCostHistory.change_percentage), 0).label("avg_pct"),
        )
        .where(
            SubscriptionCostHistory.change_percentage.isnot(None),
            SubscriptionCostHistory.period_start >= func.date_trunc(
                "quarter",
                func.current_date() - text(f"INTERVAL '{quarters} quarters'"),
            ),
        )
        .group_by(
            func.date_trunc("quarter", SubscriptionCostHistory.period_start),
        )
        .order_by(
            func.date_trunc("quarter", SubscriptionCostHistory.period_start),
        )
    )
    result = await session.execute(q)
    return list(result.all())


async def get_fx_impact_summary(
    session: AsyncSession, reporting_currency: str,
) -> tuple[Decimal, Decimal]:
    """Return (total_original_cost, total_normalised_cost).

    Compares subscriptions' costs in their original currency against the
    normalised amount using the tenant's FX rates.  Subscriptions already
    in the reporting currency are counted 1:1.
    """
    # Total cost in original currencies (the "original" side)
    total_original = await get_total_annual_spend(session)

    # For each distinct currency, look up the latest FX rate to the
    # reporting currency and compute the normalised total.
    q = (
        select(
            Subscription.currency_code,
            func.coalesce(func.sum(Subscription.annual_cost), 0).label("total"),
        )
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(Subscription.currency_code)
    )
    result = await session.execute(q)
    currency_totals = list(result.all())

    normalised = Decimal("0")
    for currency_code, total in currency_totals:
        if currency_code == reporting_currency:
            normalised += total
            continue

        # Fetch the latest FX rate for this currency pair
        rate_q = (
            select(TenantFxRate.rate)
            .where(
                TenantFxRate.from_currency == currency_code,
                TenantFxRate.to_currency == reporting_currency,
            )
            .order_by(TenantFxRate.effective_date.desc())
            .limit(1)
        )
        rate_result = await session.execute(rate_q)
        rate = rate_result.scalar_one_or_none()
        if rate is not None:
            normalised += total * rate
        else:
            # No FX rate available — use 1:1 as fallback
            normalised += total

    return total_original, normalised


# ─── Optimisation Dashboard ──────────────────────────────────────────────────


async def get_total_overlap_savings(
    session: AsyncSession,
) -> tuple[Decimal, Decimal]:
    """Return (savings_low, savings_high) from non-excluded overlaps."""
    result = await session.execute(
        select(
            func.coalesce(func.sum(OverlapAnalysis.potential_savings_low), 0),
            func.coalesce(func.sum(OverlapAnalysis.potential_savings_high), 0),
        ).where(
            OverlapAnalysis.is_excluded.is_(False),
            OverlapAnalysis.potential_savings_low.isnot(None),
        )
    )
    row = result.one()
    return row[0], row[1]


async def get_dormant_savings(
    session: AsyncSession, dormant_months: int
) -> Decimal:
    """Return total annual cost of dormant subscriptions (= potential savings)."""
    cutoff = date.today() - timedelta(days=dormant_months * 30)
    has_recent_usage = (
        select(UsageRecord.subscription_id)
        .where(UsageRecord.period_end >= cutoff)
        .distinct()
    )
    result = await session.execute(
        select(func.coalesce(func.sum(Subscription.annual_cost), 0)).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Subscription.subscription_id.notin_(has_recent_usage),
            # Exclude subscriptions started within the dormant threshold —
            # they haven't had enough time to generate usage data yet.
            Subscription.start_date <= cutoff,
        )
    )
    return result.scalar_one()


async def get_seat_reduction_savings(session: AsyncSession) -> Decimal:
    """Return total savings from REDUCE_SEATS scenario actions in non-archived scenarios."""
    result = await session.execute(
        select(func.coalesce(func.sum(ScenarioAction.savings_amount), 0))
        .join(
            OptimisationScenario,
            ScenarioAction.scenario_id == OptimisationScenario.scenario_id,
        )
        .where(
            ScenarioAction.action_type == ScenarioActionType.REDUCE_SEATS,
            OptimisationScenario.scenario_status.notin_(["ARCHIVED"]),
        )
    )
    return result.scalar_one()


async def get_active_scenario_count(session: AsyncSession) -> int:
    result = await session.execute(
        select(func.count()).select_from(OptimisationScenario).where(
            OptimisationScenario.scenario_status.notin_(["ARCHIVED"]),
        )
    )
    return result.scalar_one()


async def get_scenarios_by_status(session: AsyncSession) -> list[tuple]:
    """Return (status, count)."""
    q = (
        select(
            OptimisationScenario.scenario_status,
            func.count().label("cnt"),
        )
        .group_by(OptimisationScenario.scenario_status)
    )
    result = await session.execute(q)
    return list(result.all())


# ─── Executive Summary ───────────────────────────────────────────────────────


async def get_renewal_risk_value_90d(session: AsyncSession) -> tuple[Decimal, int]:
    """Return (total_value_at_risk, contract_count) for contracts expiring in 90 days."""
    today = date.today()
    horizon = today + timedelta(days=90)
    result = await session.execute(
        select(
            func.coalesce(func.sum(Contract.annual_contract_value), 0),
            func.count(),
        ).where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.contract_end_date >= today,
            Contract.contract_end_date <= horizon,
        )
    )
    row = result.one()
    return row[0], row[1]


# ─── Report Export CRUD ──────────────────────────────────────────────────────


async def create_report_export(
    session: AsyncSession, export: ReportExport
) -> ReportExport:
    session.add(export)
    await session.flush()
    return export


async def get_report_export_by_id(
    session: AsyncSession, export_id: UUID
) -> ReportExport | None:
    result = await session.execute(
        select(ReportExport).where(ReportExport.export_id == export_id)
    )
    return result.scalar_one_or_none()


async def update_report_export(
    session: AsyncSession, export: ReportExport, data: dict
) -> ReportExport:
    for key, value in data.items():
        setattr(export, key, value)
    await session.flush()
    await session.refresh(export)
    return export
