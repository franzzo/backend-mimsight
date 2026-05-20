"""Repository layer for UsageRecord and UsageMetric.

All SQL lives here.
"""

import calendar
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domains.attestations.models import AttestationResponse  # cross-domain JOIN dependency
from app.domains.contracts.models import Subscription, SubscriptionUserAssignment  # cross-domain JOIN dependency
from app.domains.usage.models import UsageRecord, UsageMetric
from app.domains.vendors.models import VendorProduct, ProductDeliveryMethod  # cross-domain JOIN dependency
from app.shared.enums import DataSource

USAGE_RECORD_SORT_COLUMNS = {
    "period_start": UsageRecord.period_start,
    "period_end": UsageRecord.period_end,
    "usage_type": UsageRecord.usage_type,
    "usage_value": UsageRecord.usage_value,
    "utilisation_pct": UsageRecord.utilisation_pct,
    "created_at": UsageRecord.created_at,
}


# ─── UsageRecord CRUD ──────────────────────────────────────────────────────


async def create_usage_record(
    session: AsyncSession, record: UsageRecord
) -> UsageRecord:
    session.add(record)
    await session.flush()
    result = await session.execute(select(UsageRecord).where(UsageRecord.usage_record_id == record.usage_record_id))
    return result.scalar_one()


async def list_usage_records_for_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[UsageRecord], int]:
    base = select(UsageRecord).where(
        UsageRecord.subscription_id == subscription_id
    )
    count_q = (
        select(func.count())
        .select_from(UsageRecord)
        .where(UsageRecord.subscription_id == subscription_id)
    )

    sort_col = USAGE_RECORD_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = UsageRecord.period_end.desc()

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(order).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_latest_usage_record(
    session: AsyncSession, subscription_id: UUID
) -> UsageRecord | None:
    """Return the most recent usage record by period_end (when usage occurred)."""
    result = await session.execute(
        select(UsageRecord)
        .where(UsageRecord.subscription_id == subscription_id)
        .order_by(UsageRecord.period_end.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def find_usage_record_by_source(
    session: AsyncSession,
    subscription_id: UUID,
    data_source: DataSource,
    notes_contains: str,
) -> UsageRecord | None:
    """Find existing usage record matching source criteria (idempotency guard).

    Used by the attestation → usage pipeline to check whether a record for
    a given campaign + subscription was already created.
    """
    result = await session.execute(
        select(UsageRecord)
        .where(
            UsageRecord.subscription_id == subscription_id,
            UsageRecord.data_source == data_source,
            UsageRecord.notes.contains(notes_contains),
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


async def update_usage_record_period_end(
    session: AsyncSession,
    usage_record_id: UUID,
    new_period_end: date,
) -> None:
    """Refresh period_end on a stale usage record without creating a duplicate.

    Called by sync_campaign_to_usage when the idempotency guard finds an existing
    record whose period_end has slipped behind the dormancy cutoff.  Setting
    period_end = today re-anchors the subscription inside the active window.
    """
    await session.execute(
        update(UsageRecord)
        .where(UsageRecord.usage_record_id == usage_record_id)
        .values(period_end=new_period_end)
    )


async def get_subscriptions_approaching_dormancy(
    session: AsyncSession,
    dormant_months: int,
    warn_days_ahead: int = 14,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
) -> list[tuple["Subscription", date]]:
    """Return active subscriptions whose latest period_end will cross the dormancy
    cutoff within the next warn_days_ahead days.

    Returns a list of (subscription, period_end) tuples sorted by period_end ascending
    so the most urgent appear first.
    """
    today = date.today()
    year = today.year
    month = today.month - dormant_months
    while month <= 0:
        month += 12
        year -= 1
    max_day = calendar.monthrange(year, month)[1]
    cutoff_date = date(year, month, min(today.day, max_day))

    # Subscriptions in the pre-dormancy window: period_end is between cutoff and cutoff + warn_days
    warn_cutoff = cutoff_date + timedelta(days=warn_days_ahead)

    latest_sq = (
        select(
            UsageRecord.subscription_id,
            func.max(UsageRecord.period_end).label("max_period_end"),
        )
        .group_by(UsageRecord.subscription_id)
        .subquery("latest_usage")
    )

    stmt = (
        select(Subscription, latest_sq.c.max_period_end)
        .join(latest_sq, Subscription.subscription_id == latest_sq.c.subscription_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            latest_sq.c.max_period_end >= cutoff_date,
            latest_sq.c.max_period_end <= warn_cutoff,
        )
        .options(
            selectinload(Subscription.contract),
        )
        .order_by(latest_sq.c.max_period_end.asc())
    )

    if bu_ids is not None:
        stmt = stmt.where(Subscription.business_unit_id.in_(bu_ids))
    if contract_id is not None:
        stmt = stmt.where(Subscription.contract_id == contract_id)

    result = await session.execute(stmt)
    return list(result.tuples().all())


async def get_all_subscriptions_with_latest_usage(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
    as_of_date: date | None = None,
) -> list[tuple[Subscription, UsageRecord | None]]:
    """Join active subscriptions with their latest usage record.

    Uses a subquery to find the max period_end per subscription_id, then
    left-joins usage records on that max timestamp.  We use period_end
    (when usage actually occurred) rather than created_at (when the record
    was entered) so that back-filled or out-of-order records are handled
    correctly.

    Pass as_of_date to get a point-in-time snapshot (only considers records
    with period_end <= as_of_date — used for QoQ comparisons).
    """
    # Subquery: max period_end per subscription_id
    latest_sq_base = (
        select(
            UsageRecord.subscription_id,
            func.max(UsageRecord.period_end).label("max_period_end"),
        )
        .group_by(UsageRecord.subscription_id)
    )
    if as_of_date is not None:
        latest_sq_base = latest_sq_base.where(UsageRecord.period_end <= as_of_date)
    latest_sq = latest_sq_base.subquery("latest_usage")

    stmt = (
        select(Subscription, UsageRecord)
        .outerjoin(
            latest_sq,
            Subscription.subscription_id == latest_sq.c.subscription_id,
        )
        .outerjoin(
            UsageRecord,
            (UsageRecord.subscription_id == latest_sq.c.subscription_id)
            & (UsageRecord.period_end == latest_sq.c.max_period_end),
        )
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )

    if bu_ids is not None:
        stmt = stmt.where(Subscription.business_unit_id.in_(bu_ids))
    if contract_id is not None:
        stmt = stmt.where(Subscription.contract_id == contract_id)

    result = await session.execute(stmt)
    return list(result.tuples().all())


async def get_dormant_subscriptions(
    session: AsyncSession,
    dormant_months: int,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
    as_of_date: date | None = None,
) -> list[Subscription]:
    """Return active subscriptions with no usage record in the last N months.

    Pass as_of_date to get a point-in-time snapshot: subscriptions that were
    dormant as of that date (used for QoQ comparisons).
    """
    # Calendar-accurate month subtraction from reference date
    reference_date = as_of_date or date.today()
    year = reference_date.year
    month = reference_date.month - dormant_months
    while month <= 0:
        month += 12
        year -= 1
    max_day = calendar.monthrange(year, month)[1]
    cutoff_date = date(year, month, min(reference_date.day, max_day))

    # Subquery: subscription_ids that DO have a recent usage record.
    # Use period_end (when usage actually occurred) not created_at (when record was entered).
    has_recent_usage_q = (
        select(UsageRecord.subscription_id)
        .where(UsageRecord.period_end >= cutoff_date)
        .distinct()
    )
    if as_of_date is not None:
        has_recent_usage_q = has_recent_usage_q.where(UsageRecord.period_end <= as_of_date)
    has_recent_usage = has_recent_usage_q.subquery("has_recent_usage")

    stmt = (
        select(Subscription)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Subscription.subscription_id.not_in(
                select(has_recent_usage.c.subscription_id)
            ),
        )
        .options(
            selectinload(Subscription.contract),
        )
    )

    if bu_ids is not None:
        stmt = stmt.where(Subscription.business_unit_id.in_(bu_ids))
    if contract_id is not None:
        stmt = stmt.where(Subscription.contract_id == contract_id)

    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_two_most_recent_usage_records(
    session: AsyncSession,
    subscription_id: UUID,
) -> list[UsageRecord]:
    """Return the two most recent usage records for a subscription, ordered by period_end desc."""
    result = await session.execute(
        select(UsageRecord)
        .where(UsageRecord.subscription_id == subscription_id)
        .order_by(UsageRecord.period_end.desc())
        .limit(2)
    )
    return list(result.scalars().all())


async def get_subscriptions_with_multiple_usage_records(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
) -> list[UUID]:
    """Return subscription IDs that have at least 2 usage records (needed for MoM comparison)."""
    stmt = (
        select(UsageRecord.subscription_id)
        .join(Subscription, UsageRecord.subscription_id == Subscription.subscription_id)
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
        .group_by(UsageRecord.subscription_id)
        .having(func.count(UsageRecord.usage_record_id) >= 2)
    )
    if bu_ids is not None:
        stmt = stmt.where(Subscription.business_unit_id.in_(bu_ids))
    if contract_id is not None:
        stmt = stmt.where(Subscription.contract_id == contract_id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_under_utilised_subscriptions(
    session: AsyncSession,
    threshold_pct: int,
    *,
    bu_ids: list[UUID] | None = None,
    contract_id: UUID | None = None,
    as_of_date: date | None = None,
) -> list[tuple[Subscription, UsageRecord]]:
    """Return subs where the latest usage record's utilisation_pct < threshold.

    Pass as_of_date to get a point-in-time snapshot (used for QoQ comparisons).
    """
    # Subquery: latest usage per subscription (by period_end, not created_at)
    latest_sq_base = (
        select(
            UsageRecord.subscription_id,
            func.max(UsageRecord.period_end).label("max_period_end"),
        )
        .group_by(UsageRecord.subscription_id)
    )
    if as_of_date is not None:
        latest_sq_base = latest_sq_base.where(UsageRecord.period_end <= as_of_date)
    latest_sq = latest_sq_base.subquery("latest_usage")

    stmt = (
        select(Subscription, UsageRecord)
        .join(
            latest_sq,
            Subscription.subscription_id == latest_sq.c.subscription_id,
        )
        .join(
            UsageRecord,
            (UsageRecord.subscription_id == latest_sq.c.subscription_id)
            & (UsageRecord.period_end == latest_sq.c.max_period_end),
        )
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            UsageRecord.utilisation_pct.is_not(None),
            UsageRecord.utilisation_pct < threshold_pct,
        )
        .options(
            selectinload(Subscription.contract),
        )
    )

    if bu_ids is not None:
        stmt = stmt.where(Subscription.business_unit_id.in_(bu_ids))
    if contract_id is not None:
        stmt = stmt.where(Subscription.contract_id == contract_id)

    result = await session.execute(stmt)
    return list(result.tuples().all())


async def get_dominant_criticality_per_subscription(
    session: AsyncSession,
    subscription_ids: list[UUID],
) -> dict[UUID, str]:
    """Return the most-voted criticality_assessment per subscription (Gap 7).

    Single batch query across all subscription_ids — no N+1.
    Ties are broken arbitrarily (first row after DESC count sort).
    Returns empty dict when subscription_ids is empty.
    """
    if not subscription_ids:
        return {}

    cnt = func.count().label("cnt")
    result = await session.execute(
        select(
            AttestationResponse.subscription_id,
            AttestationResponse.criticality_assessment,
            cnt,
        )
        .where(
            AttestationResponse.subscription_id.in_(subscription_ids),
            AttestationResponse.deleted_at.is_(None),
        )
        .group_by(
            AttestationResponse.subscription_id,
            AttestationResponse.criticality_assessment,
        )
        .order_by(
            AttestationResponse.subscription_id,
            func.count().desc(),
        )
    )

    dominant: dict[UUID, str] = {}
    for row in result.all():
        sub_id = row.subscription_id
        if sub_id not in dominant:
            val = row.criticality_assessment
            dominant[sub_id] = val.value if hasattr(val, "value") else str(val)

    return dominant


# ─── UsageMetric CRUD ──────────────────────────────────────────────────────


async def create_usage_metric(
    session: AsyncSession, metric: UsageMetric
) -> UsageMetric:
    """Create a new usage metric."""
    session.add(metric)
    await session.flush()
    result = await session.execute(select(UsageMetric).where(UsageMetric.metric_id == metric.metric_id))
    return result.scalar_one()


async def get_usage_metric(
    session: AsyncSession, metric_id: UUID
) -> UsageMetric | None:
    """Get a single usage metric by ID."""
    stmt = select(UsageMetric).where(UsageMetric.metric_id == metric_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def update_usage_metric(
    session: AsyncSession, metric: UsageMetric
) -> UsageMetric:
    """Update an existing usage metric."""
    await session.flush()
    await session.refresh(metric)
    return metric


async def list_usage_metrics(
    session: AsyncSession,
    *,
    subscription_id: UUID | None = None,
    user_assignment_id: UUID | None = None,
    period_type: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[UsageMetric], int]:
    """List usage metrics with optional filters."""
    base = select(UsageMetric)
    count_q = select(func.count()).select_from(UsageMetric)

    if subscription_id:
        base = base.where(UsageMetric.subscription_id == subscription_id)
        count_q = count_q.where(UsageMetric.subscription_id == subscription_id)

    if user_assignment_id:
        base = base.where(UsageMetric.user_assignment_id == user_assignment_id)
        count_q = count_q.where(UsageMetric.user_assignment_id == user_assignment_id)

    if period_type:
        base = base.where(UsageMetric.period_type == period_type)
        count_q = count_q.where(UsageMetric.period_type == period_type)

    if from_date:
        base = base.where(UsageMetric.period_date >= from_date)
        count_q = count_q.where(UsageMetric.period_date >= from_date)

    if to_date:
        base = base.where(UsageMetric.period_date <= to_date)
        count_q = count_q.where(UsageMetric.period_date <= to_date)

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(UsageMetric.period_date.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), total


async def get_usage_metric_cross_domain_names(
    session: AsyncSession, metric_id: UUID
) -> dict:
    """Return cross-domain fields for a usage metric via explicit JOINs.

    Returns: product_name (via subscription → vendor_products),
             user_name (via user_assignment → user_accounts, nullable).
    """
    result = await session.execute(
        select(
            VendorProduct.product_name,
            SubscriptionUserAssignment.user_name,
        )
        .select_from(UsageMetric)
        .join(Subscription, Subscription.subscription_id == UsageMetric.subscription_id)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .outerjoin(
            SubscriptionUserAssignment,
            SubscriptionUserAssignment.assignment_id == UsageMetric.user_assignment_id,
        )
        .where(UsageMetric.metric_id == metric_id)
    )
    row = result.one_or_none()
    if row is None:
        return {"product_name": None, "user_name": None}
    return {"product_name": row[0], "user_name": row[1]}



async def get_delivery_methods_by_product_ids(
    session: AsyncSession, product_ids: list[UUID]
) -> dict[UUID, list[str]]:
    """Return delivery method codes for a batch of products via explicit JOIN.

    Returns {product_id: [delivery_method_code, ...]} — empty list when none exist.
    Called by usage/service.py to replace removed Subscription.product.delivery_coverages
    ORM traversal.
    """
    if not product_ids:
        return {}
    rows = await session.execute(
        select(
            ProductDeliveryMethod.product_id,
            ProductDeliveryMethod.delivery_method_code,
        )
        .where(ProductDeliveryMethod.product_id.in_(product_ids))
    )
    result: dict[UUID, list[str]] = {}
    for row in rows:
        result.setdefault(row.product_id, []).append(row.delivery_method_code)
    return result
