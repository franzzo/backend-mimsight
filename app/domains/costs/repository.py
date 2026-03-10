"""Repository layer for Cost Engine (TenantFxRate + cost analytics queries).

All SQL lives here — never in service or router.
"""

from datetime import date as date_type
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from decimal import Decimal

from app.domains.contracts.models import Contract, Subscription, SubscriptionCostComponent, SubscriptionCostHistory
from app.domains.costs.models import TenantFxRate
from app.domains.vendors.models import Vendor  # cross-domain JOIN dependency


# ─── FX Rates ──────────────────────────────────────────────────────────────


async def get_fx_rate(
    session: AsyncSession,
    from_currency: str,
    to_currency: str,
    as_of_date: date_type | None = None,
) -> TenantFxRate | None:
    """Return the FX rate for a currency pair valid at a specific date.

    Uses temporal range lookup: effective_date <= as_of_date AND
    (effective_until IS NULL OR effective_until >= as_of_date).
    Falls back to most recent rate if no temporal match exists.
    """
    if as_of_date is None:
        as_of_date = date_type.today()

    # Try temporal range match
    result = await session.execute(
        select(TenantFxRate)
        .where(
            TenantFxRate.from_currency == from_currency,
            TenantFxRate.to_currency == to_currency,
            TenantFxRate.effective_date <= as_of_date,
            or_(
                TenantFxRate.effective_until.is_(None),
                TenantFxRate.effective_until >= as_of_date,
            ),
        )
        .order_by(TenantFxRate.effective_date.desc())
        .limit(1)
    )
    rate = result.scalar_one_or_none()
    if rate is not None:
        return rate

    # Fallback: most recent rate before as_of_date
    result = await session.execute(
        select(TenantFxRate)
        .where(
            TenantFxRate.from_currency == from_currency,
            TenantFxRate.to_currency == to_currency,
            TenantFxRate.effective_date <= as_of_date,
        )
        .order_by(TenantFxRate.effective_date.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_all_fx_rates(session: AsyncSession) -> list[TenantFxRate]:
    """Return all custom FX rates for the current tenant (RLS-scoped)."""
    result = await session.execute(
        select(TenantFxRate).order_by(
            TenantFxRate.from_currency.asc(),
            TenantFxRate.to_currency.asc(),
            TenantFxRate.effective_date.desc(),
        )
    )
    return list(result.scalars().all())


async def create_fx_rate(
    session: AsyncSession, rate: TenantFxRate
) -> TenantFxRate:
    session.add(rate)
    await session.flush()
    return rate


# ─── Spend Aggregations ───────────────────────────────────────────────────


async def get_total_spend_by_vendor(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[tuple]:
    """SUM(annual_cost) GROUP BY vendor, via Subscription -> Contract -> Vendor.

    Returns list of (vendor_id, vendor_name, total_annual_cost, subscription_count).
    """
    q = (
        select(
            Vendor.vendor_id,
            Vendor.vendor_name,
            func.coalesce(func.sum(Subscription.annual_cost), 0).label("total_annual_cost"),
            func.count(Subscription.subscription_id).label("subscription_count"),
        )
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )

    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))

    q = q.group_by(Vendor.vendor_id, Vendor.vendor_name)
    result = await session.execute(q)
    return list(result.all())


async def get_total_spend_by_bu(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[tuple]:
    """SUM(annual_cost) GROUP BY business_unit.

    Returns list of (business_unit_id, unit_name, total_annual_cost, subscription_count).
    """
    from app.domains.tenants.models import BusinessUnit

    q = (
        select(
            BusinessUnit.business_unit_id,
            BusinessUnit.unit_name,
            func.coalesce(func.sum(Subscription.annual_cost), 0).label("total_annual_cost"),
            func.count(Subscription.subscription_id).label("subscription_count"),
        )
        .join(BusinessUnit, Subscription.business_unit_id == BusinessUnit.business_unit_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )

    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))

    q = q.group_by(BusinessUnit.business_unit_id, BusinessUnit.unit_name)
    result = await session.execute(q)
    return list(result.all())


# ─── Subscription queries for cost analysis ────────────────────────────────


async def get_subscriptions_with_seat_data(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[Subscription]:
    """Return active subscriptions where licensed_seats > 0 (for per-user cost analysis).

    Eager-loads contract.vendor and product so the scenarios service can access
    sub.contract.vendor_name and sub.product_name without N+1 queries.
    """
    q = (
        select(Subscription)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Subscription.licensed_seats.isnot(None),
            Subscription.licensed_seats > 0,
        )
        .options(
            selectinload(Subscription.contract).selectinload(Contract.vendor),
            selectinload(Subscription.product),
        )
    )

    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))

    q = q.order_by(Subscription.annual_cost.desc())
    result = await session.execute(q)
    return list(result.scalars().all())


async def get_all_active_subscriptions(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[Subscription]:
    """Return all active/pending_renewal subscriptions (for normalisation and optimisation)."""
    q = (
        select(Subscription)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )

    if bu_ids is not None:
        q = q.where(Subscription.business_unit_id.in_(bu_ids))

    q = q.order_by(Subscription.annual_cost.desc())
    result = await session.execute(q)
    return list(result.scalars().all())


async def get_avg_discount_pct_by_vendor(
    session: AsyncSession,
) -> list[tuple[UUID, str, Decimal]]:
    """AVG(discount_pct) GROUP BY vendor for active cost components.

    Returns list of (vendor_id, vendor_name, avg_discount_pct).
    Only includes components where discount_pct IS NOT NULL.
    """
    q = (
        select(
            Vendor.vendor_id,
            Vendor.vendor_name,
            func.avg(SubscriptionCostComponent.discount_pct).label("avg_discount_pct"),
        )
        .join(Subscription, SubscriptionCostComponent.subscription_id == Subscription.subscription_id)
        .join(Contract, Subscription.contract_id == Contract.contract_id)
        .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
        .where(
            SubscriptionCostComponent.deleted_at.is_(None),
            SubscriptionCostComponent.discount_pct.isnot(None),
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(Vendor.vendor_id, Vendor.vendor_name)
    )
    result = await session.execute(q)
    return list(result.all())
