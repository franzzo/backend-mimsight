"""Repository layer for Cost Engine (TenantFxRate + cost analytics queries).

All SQL lives here — never in service or router.
"""

from datetime import date as date_type, timedelta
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
    result = await session.execute(select(TenantFxRate).where(TenantFxRate.fx_rate_id == rate.fx_rate_id))
    return result.scalar_one()


# ─── Subscription queries for cost analysis ────────────────────────────────


async def get_subscriptions_with_seat_data(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[Subscription]:
    """Return active PER_SEAT subscriptions (non-ENTERPRISE_WIDE) where licensed_seats > 0.

    Only PER_SEAT pricing is semantically valid for per-user cost and seat-reduction
    savings analysis. MODULE_BASED and PER_DATASET licensed_seats count modules and
    data feed endpoints respectively — not user seats — making cost_per_active_user
    and seat-reduction savings dimensionally invalid for those pricing models.
    ENTERPRISE_WIDE license structure has no per-seat ceiling, so seat reduction is
    inapplicable regardless of pricing model.
    """
    q = (
        select(Subscription)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Subscription.licensed_seats.isnot(None),
            Subscription.licensed_seats > 0,
            Subscription.pricing_model == "PER_SEAT",
            Subscription.license_structure != "ENTERPRISE_WIDE",
            # GAP 2: per-user cost math needs a known fee; exclude rather than
            # silently treat an unknown fee as zero cost.
            Subscription.annual_cost.isnot(None),
        )
        .options(
            selectinload(Subscription.contract),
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


async def get_prior_year_cost_snapshot(
    session: AsyncSession,
) -> list:
    """Return cost records for subscriptions active as of 365 days ago.

    Queries subscription_cost_histories for rows where:
      period_start <= (today - 365 days) AND
      (period_end IS NULL OR period_end > (today - 365 days))
      AND subscription.deleted_at IS NULL

    Returns rows of (annual_cost, currency_code, vendor_id, pricing_model, licensed_seats)
    for computing prior-year totals and YoY % comparisons.
    """
    cutoff = date_type.today() - timedelta(days=365)
    q = (
        select(
            SubscriptionCostHistory.annual_cost,
            SubscriptionCostHistory.currency_code,
            Subscription.vendor_id,
            Subscription.pricing_model,
            Subscription.licensed_seats,
        )
        .join(Subscription, SubscriptionCostHistory.subscription_id == Subscription.subscription_id)
        .where(
            SubscriptionCostHistory.period_start <= cutoff,
            or_(
                SubscriptionCostHistory.period_end.is_(None),
                SubscriptionCostHistory.period_end > cutoff,
            ),
            Subscription.deleted_at.is_(None),
        )
    )
    result = await session.execute(q)
    return list(result.all())


async def get_avg_discount_pct_by_vendor(
    session: AsyncSession,
) -> list[tuple[UUID, str, str | None, Decimal]]:
    """AVG(discount_pct) GROUP BY (vendor, pricing_model) for active cost components.

    Returns list of (vendor_id, vendor_name, pricing_model, avg_discount_pct).
    Segmenting by pricing_model surfaces per-model discount gaps: a vendor may give
    30% off on PER_SEAT subscriptions but 5% on PER_DATASET feeds — averaging these
    together produces a misleading composite.
    Only includes components where discount_pct IS NOT NULL.
    """
    q = (
        select(
            Vendor.vendor_id,
            Vendor.vendor_name,
            Subscription.pricing_model,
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
        .group_by(Vendor.vendor_id, Vendor.vendor_name, Subscription.pricing_model)
    )
    result = await session.execute(q)
    return list(result.all())
