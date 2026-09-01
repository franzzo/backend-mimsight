"""Repository layer for RenewalMilestone.

All SQL lives here.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import (
    Contract,
    Subscription,
    SubscriptionCostComponent,
    SubscriptionCostHistory,
)
from app.domains.renewals.models import RenewalMilestone
from app.domains.vendors.models import Vendor, VendorProduct  # cross-domain JOIN dependency
from app.shared.enums import AlertStatus, CostChangeReason

MILESTONE_SORT_COLUMNS = {
    "milestone_date": RenewalMilestone.milestone_date,
    "milestone_type": RenewalMilestone.milestone_type,
    "alert_status": RenewalMilestone.alert_status,
    "created_at": RenewalMilestone.created_at,
}

# Defined once here; imported into service.py. Never scatter this literal set.
SPECIALTY_LICENSE_STRUCTURES: frozenset[str] = frozenset({
    "REDISTRIBUTION_LICENSE",
    "MACHINE_READABLE_LICENSE",
    "BENCHMARK_LICENSE",
})


# ─── Milestone CRUD ─────────────────────────────────────────────────────────


async def list_milestones(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    contract_id: UUID | None = None,
    milestone_type: str | None = None,
    alert_status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    assigned_to: UUID | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[RenewalMilestone], int]:
    base = select(RenewalMilestone).where(RenewalMilestone.deleted_at.is_(None))
    count_q = select(func.count()).select_from(RenewalMilestone).where(
        RenewalMilestone.deleted_at.is_(None)
    )

    if contract_id:
        base = base.where(RenewalMilestone.contract_id == contract_id)
        count_q = count_q.where(RenewalMilestone.contract_id == contract_id)

    if milestone_type:
        base = base.where(RenewalMilestone.milestone_type == milestone_type)
        count_q = count_q.where(RenewalMilestone.milestone_type == milestone_type)

    if alert_status:
        base = base.where(RenewalMilestone.alert_status == alert_status)
        count_q = count_q.where(RenewalMilestone.alert_status == alert_status)

    if date_from:
        base = base.where(RenewalMilestone.milestone_date >= date_from)
        count_q = count_q.where(RenewalMilestone.milestone_date >= date_from)

    if date_to:
        base = base.where(RenewalMilestone.milestone_date <= date_to)
        count_q = count_q.where(RenewalMilestone.milestone_date <= date_to)

    if assigned_to:
        base = base.where(RenewalMilestone.assigned_to == assigned_to)
        count_q = count_q.where(RenewalMilestone.assigned_to == assigned_to)

    sort_col = MILESTONE_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = RenewalMilestone.milestone_date.asc()

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(order).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_milestone_by_id(
    session: AsyncSession, milestone_id: UUID
) -> RenewalMilestone | None:
    result = await session.execute(
        select(RenewalMilestone).where(
            RenewalMilestone.milestone_id == milestone_id,
            RenewalMilestone.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_milestone(
    session: AsyncSession, milestone: RenewalMilestone
) -> RenewalMilestone:
    session.add(milestone)
    await session.flush()
    result = await session.execute(select(RenewalMilestone).where(RenewalMilestone.milestone_id == milestone.milestone_id))
    return result.scalar_one()


async def update_milestone(
    session: AsyncSession, milestone: RenewalMilestone, data: dict
) -> RenewalMilestone:
    for key, value in data.items():
        setattr(milestone, key, value)
    await session.flush()
    await session.refresh(milestone)
    return milestone


async def find_existing_milestone(
    session: AsyncSession,
    contract_id: UUID,
    milestone_type: str,
    milestone_date: date,
    window_days: int | None = None,
) -> RenewalMilestone | None:
    """Check if a milestone already exists for this contract/type/date combo."""
    q = select(RenewalMilestone).where(
        RenewalMilestone.contract_id == contract_id,
        RenewalMilestone.milestone_type == milestone_type,
        RenewalMilestone.milestone_date == milestone_date,
    )
    if window_days is not None:
        q = q.where(RenewalMilestone.window_days == window_days)
    result = await session.execute(q)
    return result.scalar_one_or_none()


async def delete_milestones_for_contract(
    session: AsyncSession, contract_id: UUID
) -> int:
    """Soft delete all pending/sent milestones for a contract (used before recomputation)."""
    result = await session.execute(
        select(RenewalMilestone).where(
            RenewalMilestone.contract_id == contract_id,
            RenewalMilestone.alert_status.in_(["PENDING", "SENT"]),
            RenewalMilestone.deleted_at.is_(None),
        )
    )
    milestones = list(result.scalars().all())
    now = datetime.now(timezone.utc)
    for m in milestones:
        m.deleted_at = now
    await session.flush()
    return len(milestones)


async def reactivate_expired_snoozed_milestones(session: AsyncSession) -> int:
    """Transition SNOOZED milestones back to PENDING when snooze_until has passed.

    Returns the number of milestones reactivated.
    """
    today = date.today()
    result = await session.execute(
        select(RenewalMilestone).where(
            RenewalMilestone.alert_status == AlertStatus.SNOOZED,
            RenewalMilestone.snooze_until.isnot(None),
            RenewalMilestone.snooze_until <= today,
        )
    )
    expired = list(result.scalars().all())
    for m in expired:
        m.alert_status = AlertStatus.PENDING
        m.snooze_until = None
    if expired:
        await session.flush()
    return len(expired)


# ─── Contract queries (read-only, for renewal computations) ─────────────────


async def get_contracts_approaching_expiry(
    session: AsyncSession,
    *,
    within_days: int,
) -> list[Contract]:
    """Return active/expiring contracts whose end_date is within N days from today."""
    today = date.today()
    horizon = today + timedelta(days=within_days)
    result = await session.execute(
        select(Contract).where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.contract_end_date >= today,
            Contract.contract_end_date <= horizon,
        ).order_by(Contract.contract_end_date.asc())
    )
    return list(result.scalars().all())


async def get_auto_renewal_contracts_needing_notice_alerts(
    session: AsyncSession,
    *,
    max_notice_alert_offset: int,
    already_fetched_ids: set,
) -> list[Contract]:
    """Return auto-renewal contracts whose notice deadline alerts fall within the future.

    R-REN-02: Notice deadline alerts have a separate horizon from R-REN-01 renewal
    window alerts. A contract expiring in 150 days with a 60-day notice period has a
    notice deadline in 90 days — its first alert (at offset 30) is due in 60 days.

    This query fetches active/expiring auto-renewal contracts with notice_period_days
    set, where contract_end_date >= today, EXCLUDING contracts already fetched by
    get_contracts_approaching_expiry (to avoid duplicate processing).
    """
    today = date.today()
    q = (
        select(Contract)
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.contract_end_date >= today,
            Contract.auto_renewal.is_(True),
            Contract.notice_period_days.isnot(None),
            Contract.notice_period_days > 0,
        )
        .order_by(Contract.contract_end_date.asc())
    )

    if already_fetched_ids:
        q = q.where(Contract.contract_id.notin_(already_fetched_ids))

    result = await session.execute(q)
    contracts = list(result.scalars().all())

    # Filter in Python: only include contracts where at least one notice alert date
    # is today or in the future (within 7-day grace window for recently past alerts)
    grace = today - timedelta(days=7)
    filtered = []
    for c in contracts:
        notice_deadline = c.contract_end_date - timedelta(days=c.notice_period_days)
        earliest_alert = notice_deadline - timedelta(days=max_notice_alert_offset)
        if earliest_alert >= grace:
            filtered.append(c)
    return filtered


_QUARTER_TO_INT: dict[str, int] = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}


async def get_contracts_expiring_within(
    session: AsyncSession,
    *,
    days: int | None = None,
    limit: int = 50,
    offset: int = 0,
    sort_by: str | None = None,
    sort_dir: str = "asc",
    vendor_id: UUID | None = None,
    bu_ids: list[UUID] | None = None,
    market_sector: str | None = None,
    search: str | None = None,
    renewal_year: int | None = None,
    quarter: str | None = None,
    pricing_model: str | None = None,
    license_structure: str | None = None,
) -> tuple[list[Contract], int]:
    """Paginated list of active/expiring contracts, optionally bounded to N days out.

    When `days` is None, returns all ACTIVE/EXPIRING contracts with no end-date bound.

    Optional dashboard filter params narrow the result set:
      - vendor_id    : exact match on Contract.vendor_id
      - bu_ids       : contract must have at least one Subscription in these BUs
      - market_sector: contract's vendor must have Vendor.market_sector matching
      - search       : vendor name ILIKE match (joins Vendor)
      - renewal_year : contract_end_date year filter
      - quarter      : contract_end_date quarter filter (Q1–Q4)
    """
    conditions = [
        Contract.deleted_at.is_(None),
        Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
    ]
    if days is not None:
        today = date.today()
        horizon = today + timedelta(days=days)
        conditions.append(Contract.contract_end_date >= today)
        conditions.append(Contract.contract_end_date <= horizon)
    base_where = and_(*conditions)
    base = select(Contract).where(base_where)
    count_q = select(func.count()).select_from(Contract).where(base_where)

    # vendor_id — direct column on Contract
    if vendor_id is not None:
        base = base.where(Contract.vendor_id == vendor_id)
        count_q = count_q.where(Contract.vendor_id == vendor_id)

    # search — join Vendor and filter on name
    if search is not None:
        base = base.join(Vendor, Contract.vendor_id == Vendor.vendor_id).where(
            Vendor.vendor_name.ilike(f"%{search}%")
        )
        count_q = count_q.join(Vendor, Contract.vendor_id == Vendor.vendor_id).where(
            Vendor.vendor_name.ilike(f"%{search}%")
        )

    # bu_ids — contract must have a subscription in one of the given BUs
    if bu_ids is not None:
        bu_exists = exists(
            select(Subscription.subscription_id).where(
                Subscription.contract_id == Contract.contract_id,
                Subscription.business_unit_id.in_(bu_ids),
                Subscription.deleted_at.is_(None),
            )
        )
        base = base.where(bu_exists)
        count_q = count_q.where(bu_exists)

    # market_sector — market_sector lives on Vendor, not VendorProduct
    if market_sector is not None:
        ms_exists = exists(
            select(Vendor.vendor_id).where(
                Vendor.vendor_id == Contract.vendor_id,
                Vendor.market_sector == market_sector,
            )
        )
        base = base.where(ms_exists)
        count_q = count_q.where(ms_exists)

    # renewal_year / quarter — extract from contract_end_date
    if renewal_year is not None:
        base = base.where(func.extract("year", Contract.contract_end_date) == renewal_year)
        count_q = count_q.where(func.extract("year", Contract.contract_end_date) == renewal_year)
    if quarter is not None:
        q_int = _QUARTER_TO_INT[quarter]
        base = base.where(func.extract("quarter", Contract.contract_end_date) == q_int)
        count_q = count_q.where(func.extract("quarter", Contract.contract_end_date) == q_int)

    # pricing_model — contract must have a subscription with this pricing_model
    if pricing_model is not None:
        pm_exists = exists(
            select(Subscription.subscription_id).where(
                Subscription.contract_id == Contract.contract_id,
                Subscription.pricing_model == pricing_model,
                Subscription.deleted_at.is_(None),
            )
        )
        base = base.where(pm_exists)
        count_q = count_q.where(pm_exists)

    # license_structure — contract must have a subscription with this license_structure
    if license_structure is not None:
        ls_exists = exists(
            select(Subscription.subscription_id).where(
                Subscription.contract_id == Contract.contract_id,
                Subscription.license_structure == license_structure,
                Subscription.deleted_at.is_(None),
            )
        )
        base = base.where(ls_exists)
        count_q = count_q.where(ls_exists)

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(Contract.contract_end_date.asc()).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_calendar_contracts(
    session: AsyncSession,
    *,
    start_date: date | None = None,
    days: int = 365,
) -> list[Contract]:
    """All contracts expiring within a `days`-day window starting at `start_date`.

    `start_date` defaults to today — pass an earlier/later date to page the
    calendar view backward/forward by window instead of always showing the
    12 months from today.
    """
    start = start_date or date.today()
    horizon = start + timedelta(days=days)
    result = await session.execute(
        select(Contract)
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
            Contract.contract_end_date >= start,
            Contract.contract_end_date <= horizon,
        )
        .order_by(Contract.contract_end_date.asc())
    )
    return list(result.scalars().all())


async def get_max_contract_value(session: AsyncSession) -> Decimal:
    """Get the maximum annual_contract_value across all active contracts for the tenant."""
    result = await session.execute(
        select(func.max(Contract.annual_contract_value)).where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING"]),
        )
    )
    val = result.scalar_one_or_none()
    return val if val is not None else Decimal("1")


async def get_total_users_for_contract(
    session: AsyncSession, contract_id: UUID
) -> int:
    """Sum actual_users across active subscriptions under a contract."""
    result = await session.execute(
        select(func.coalesce(func.sum(Subscription.actual_users), 0)).where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    return result.scalar_one()


async def get_subscription_count_for_contract(
    session: AsyncSession, contract_id: UUID
) -> int:
    """Count active subscriptions under a contract."""
    result = await session.execute(
        select(func.count()).select_from(Subscription).where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    return result.scalar_one()


async def get_license_structures_for_contract(
    session: AsyncSession, contract_id: UUID
) -> list[str]:
    """Return distinct non-null license_structure values for a contract's active subscriptions."""
    result = await session.execute(
        select(Subscription.license_structure)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Subscription.license_structure.isnot(None),
        )
        .distinct()
    )
    return [row[0] for row in result.all()]


async def count_alternative_products(
    session: AsyncSession,
    contract_id: UUID,
    license_structures: list[str] | None = None,
) -> tuple[int, bool]:
    """Count distinct vendor products in the same category as the contract's products,
    excluding the contract's own vendor.

    When any value in license_structures is a specialty license, narrows the count to
    competing products that also carry a specialty license_structure.
    Returns (count, has_specialty_license).
    """
    has_specialty = bool(
        license_structures
        and SPECIALTY_LICENSE_STRUCTURES.intersection(license_structures)
    )

    sub_q = (
        select(Subscription.product_id)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
        )
        .distinct()
    )
    cat_q = (
        select(VendorProduct.product_category)
        .where(
            VendorProduct.product_id.in_(sub_q),
            VendorProduct.deleted_at.is_(None),
        )
        .distinct()
    )
    vendor_q = select(Contract.vendor_id).where(
        Contract.contract_id == contract_id,
    )

    where_clauses = [
        VendorProduct.product_category.in_(cat_q),
        VendorProduct.vendor_id != vendor_q.scalar_subquery(),
        VendorProduct.deleted_at.is_(None),
        VendorProduct.is_active.is_(True),
    ]
    if has_specialty:
        where_clauses.append(
            VendorProduct.license_structure.in_(list(SPECIALTY_LICENSE_STRUCTURES))
        )

    result = await session.execute(
        select(func.count(VendorProduct.product_id.distinct())).where(*where_clauses)
    )
    return result.scalar_one(), has_specialty


async def get_max_discount_for_contract(
    session: AsyncSession, contract_id: UUID
) -> Decimal | None:
    """Return the maximum discount_pct across cost components for a contract's subscriptions."""
    sub_ids_q = (
        select(Subscription.subscription_id)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
        )
    )
    result = await session.execute(
        select(func.max(SubscriptionCostComponent.discount_pct)).where(
            SubscriptionCostComponent.subscription_id.in_(sub_ids_q),
            SubscriptionCostComponent.deleted_at.is_(None),
            SubscriptionCostComponent.discount_pct.isnot(None),
        )
    )
    return result.scalar_one_or_none()


# ─── Escalation tracking queries ────────────────────────────────────────────


async def get_escalation_data_for_contract(
    session: AsyncSession, contract_id: UUID
) -> tuple[int, Decimal | None, Decimal | None, str | None]:
    """Return (renewal_count, avg_escalation_pct, max_escalation_pct, dominant_pricing_model).

    Considers cost history entries with change_reason IN (RENEWAL, ESCALATION).
    dominant_pricing_model uses Postgres mode() WITHIN GROUP — None when all rows have NULL
    pricing_model.
    """
    sub_ids_q = (
        select(Subscription.subscription_id)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
        )
    )

    result = await session.execute(
        select(
            func.count(SubscriptionCostHistory.cost_history_id),
            func.avg(SubscriptionCostHistory.change_percentage),
            func.max(SubscriptionCostHistory.change_percentage),
            func.mode().within_group(SubscriptionCostHistory.pricing_model.asc()),
        ).where(
            SubscriptionCostHistory.subscription_id.in_(sub_ids_q),
            SubscriptionCostHistory.change_reason.in_(
                [CostChangeReason.RENEWAL, CostChangeReason.ESCALATION]
            ),
            SubscriptionCostHistory.change_percentage.isnot(None),
        )
    )
    row = result.one()
    count = row[0] or 0
    avg_pct = Decimal(str(round(row[1], 2))) if row[1] is not None else None
    max_pct = Decimal(str(round(row[2], 2))) if row[2] is not None else None
    dominant_pricing_model: str | None = row[3]
    return count, avg_pct, max_pct, dominant_pricing_model


# ─── Product label queries ───────────────────────────────────────────────────


async def get_product_labels_batch(
    session: AsyncSession, contract_ids: list[UUID]
) -> dict[UUID, str | None]:
    """Return a product label per contract_id for a batch of contracts.

    Label format:
      - 1 subscription  → "Argus Crude Report"
      - N subscriptions → "Bloomberg Terminal · Bloomberg Data License"
      - 0 subscriptions → None  (caller falls back to contract_reference)

    Single query; never N+1.
    """
    if not contract_ids:
        return {}

    rows = await session.execute(
        select(Subscription.contract_id, VendorProduct.product_name)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .where(
            Subscription.contract_id.in_(contract_ids),
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .order_by(Subscription.contract_id, VendorProduct.product_name)
    )

    grouped: dict[UUID, list[str]] = {}
    for contract_id, product_name in rows:
        grouped.setdefault(contract_id, []).append(product_name)

    return {
        cid: " · ".join(names) if names else None
        for cid, names in grouped.items()
    }


async def get_pricing_and_license_by_contracts_batch(
    session: AsyncSession, contract_ids: list[UUID]
) -> dict[UUID, dict]:
    """Batch-fetch distinct pricing_model and license_structure values per contract.

    Returns dict[contract_id, {"pricing_models": list[str], "license_structures": list[str],
    "has_specialty_license": bool}]. Contracts with no active subscriptions get empty lists.
    Single query; never N+1.
    """
    if not contract_ids:
        return {}

    rows = await session.execute(
        select(
            Subscription.contract_id,
            Subscription.pricing_model,
            Subscription.license_structure,
        )
        .where(
            Subscription.contract_id.in_(contract_ids),
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )

    grouped: dict[UUID, tuple[set[str], set[str]]] = {}
    for contract_id, pricing_model, license_structure in rows:
        if contract_id not in grouped:
            grouped[contract_id] = (set(), set())
        if pricing_model is not None:
            grouped[contract_id][0].add(pricing_model)
        if license_structure is not None:
            grouped[contract_id][1].add(license_structure)

    result: dict[UUID, dict] = {}
    for cid in contract_ids:
        pm_set, ls_set = grouped.get(cid, (set(), set()))
        result[cid] = {
            "pricing_models": sorted(pm_set),
            "license_structures": sorted(ls_set),
            "has_specialty_license": bool(SPECIALTY_LICENSE_STRUCTURES.intersection(ls_set)),
        }
    return result
