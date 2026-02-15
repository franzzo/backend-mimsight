"""Repository layer for Contract, Subscription, SubscriptionCostHistory, SubscriptionUserAssignment.

All SQL lives here.
"""

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domains.contracts.models import (
    Contract,
    Subscription,
    SubscriptionCostHistory,
    SubscriptionUserAssignment,
)

CONTRACT_SORT_COLUMNS = {
    "contract_reference": Contract.contract_reference,
    "contract_status": Contract.contract_status,
    "contract_start_date": Contract.contract_start_date,
    "contract_end_date": Contract.contract_end_date,
    "annual_contract_value": Contract.annual_contract_value,
    "created_at": Contract.created_at,
}

SUBSCRIPTION_SORT_COLUMNS = {
    "start_date": Subscription.start_date,
    "end_date": Subscription.end_date,
    "annual_cost": Subscription.annual_cost,
    "subscription_status": Subscription.subscription_status,
    "created_at": Subscription.created_at,
}


# ─── Contract ───────────────────────────────────────────────────────────────


async def list_contracts(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_id: UUID | None = None,
    status: str | None = None,
    end_date_from: date | None = None,
    end_date_to: date | None = None,
    bu_ids: list[UUID] | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[Contract], int]:
    base = select(Contract).where(Contract.deleted_at.is_(None))
    count_q = select(func.count()).select_from(Contract).where(
        Contract.deleted_at.is_(None)
    )

    # BU scoping: filter contracts that have at least one subscription in the user's BU scope
    if bu_ids is not None:
        bu_filter = (
            select(Subscription.contract_id)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.business_unit_id.in_(bu_ids),
            )
            .distinct()
        )
        base = base.where(Contract.contract_id.in_(bu_filter))
        count_q = count_q.where(Contract.contract_id.in_(bu_filter))

    if vendor_id:
        base = base.where(Contract.vendor_id == vendor_id)
        count_q = count_q.where(Contract.vendor_id == vendor_id)

    if status:
        base = base.where(Contract.contract_status == status)
        count_q = count_q.where(Contract.contract_status == status)

    if end_date_from:
        base = base.where(Contract.contract_end_date >= end_date_from)
        count_q = count_q.where(Contract.contract_end_date >= end_date_from)

    if end_date_to:
        base = base.where(Contract.contract_end_date <= end_date_to)
        count_q = count_q.where(Contract.contract_end_date <= end_date_to)

    if search:
        pattern = f"%{search}%"
        filt = or_(
            Contract.contract_reference.ilike(pattern),
            Contract.contract_notes.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    sort_col = CONTRACT_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = Contract.contract_end_date.asc()

    total = (await session.execute(count_q)).scalar_one()
    # Add eager loading for vendor relationship to prevent N+1 queries
    result = await session.execute(
        base.options(selectinload(Contract.vendor))
        .order_by(order)
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), total


async def get_contract_by_id(
    session: AsyncSession, contract_id: UUID
) -> Contract | None:
    result = await session.execute(
        select(Contract).where(
            Contract.contract_id == contract_id,
            Contract.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_contract(session: AsyncSession, contract: Contract) -> Contract:
    session.add(contract)
    await session.flush()
    return contract


async def update_contract(
    session: AsyncSession, contract: Contract, data: dict
) -> Contract:
    for key, value in data.items():
        setattr(contract, key, value)
    await session.flush()
    await session.refresh(contract)
    return contract


# ─── Subscription ───────────────────────────────────────────────────────────


async def list_subscriptions(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_id: UUID | None = None,
    business_unit_id: UUID | None = None,
    status: str | None = None,
    product_id: UUID | None = None,
    contract_id: UUID | None = None,
    bu_ids: list[UUID] | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[Subscription], int]:
    base = select(Subscription).where(Subscription.deleted_at.is_(None))
    count_q = select(func.count()).select_from(Subscription).where(
        Subscription.deleted_at.is_(None)
    )

    if contract_id:
        base = base.where(Subscription.contract_id == contract_id)
        count_q = count_q.where(Subscription.contract_id == contract_id)

    if bu_ids is not None:
        base = base.where(Subscription.business_unit_id.in_(bu_ids))
        count_q = count_q.where(Subscription.business_unit_id.in_(bu_ids))

    if business_unit_id:
        base = base.where(Subscription.business_unit_id == business_unit_id)
        count_q = count_q.where(Subscription.business_unit_id == business_unit_id)

    if status:
        base = base.where(Subscription.subscription_status == status)
        count_q = count_q.where(Subscription.subscription_status == status)

    if product_id:
        base = base.where(Subscription.product_id == product_id)
        count_q = count_q.where(Subscription.product_id == product_id)

    if vendor_id:
        # Join through contract to filter by vendor
        base = base.join(Contract, Subscription.contract_id == Contract.contract_id).where(
            Contract.vendor_id == vendor_id
        )
        count_q = count_q.join(
            Contract, Subscription.contract_id == Contract.contract_id
        ).where(Contract.vendor_id == vendor_id)

    if search:
        pattern = f"%{search}%"
        filt = or_(
            Subscription.notes.ilike(pattern),
            Subscription.business_justification.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    sort_col = SUBSCRIPTION_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = Subscription.start_date.desc()

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(order).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_subscription_by_id(
    session: AsyncSession, subscription_id: UUID
) -> Subscription | None:
    result = await session.execute(
        select(Subscription).where(
            Subscription.subscription_id == subscription_id,
            Subscription.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_subscription(
    session: AsyncSession, subscription: Subscription
) -> Subscription:
    session.add(subscription)
    await session.flush()
    return subscription


async def update_subscription(
    session: AsyncSession, subscription: Subscription, data: dict
) -> Subscription:
    for key, value in data.items():
        setattr(subscription, key, value)
    await session.flush()
    await session.refresh(subscription)
    return subscription


async def count_active_subscriptions_for_contract(
    session: AsyncSession, contract_id: UUID
) -> int:
    """Count active (non-deleted) subscriptions under a specific contract."""
    result = await session.execute(
        select(func.count())
        .select_from(Subscription)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    return result.scalar_one()


async def count_active_subscriptions_for_tenant(
    session: AsyncSession, *, for_update: bool = False
) -> int:
    """Count active (non-deleted) subscriptions. RLS scopes to current tenant.

    Pass for_update=True when checking before create to prevent race conditions.
    """
    q = (
        select(func.count())
        .select_from(Subscription)
        .where(Subscription.deleted_at.is_(None))
    )
    if for_update:
        q = q.with_for_update()
    result = await session.execute(q)
    return result.scalar_one()


# ─── SubscriptionCostHistory ────────────────────────────────────────────────


async def list_cost_history(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[SubscriptionCostHistory], int]:
    base = select(SubscriptionCostHistory).where(
        SubscriptionCostHistory.subscription_id == subscription_id
    )
    count_q = (
        select(func.count())
        .select_from(SubscriptionCostHistory)
        .where(SubscriptionCostHistory.subscription_id == subscription_id)
    )

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(SubscriptionCostHistory.period_start.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), total


async def create_cost_history(
    session: AsyncSession, entry: SubscriptionCostHistory
) -> SubscriptionCostHistory:
    session.add(entry)
    await session.flush()
    return entry


# ─── SubscriptionUserAssignment ─────────────────────────────────────────────


async def list_user_assignments_by_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    include_removed: bool = False,
) -> tuple[list[SubscriptionUserAssignment], int]:
    """List all user assignments for a subscription."""
    base = select(SubscriptionUserAssignment).where(
        SubscriptionUserAssignment.subscription_id == subscription_id,
        SubscriptionUserAssignment.deleted_at.is_(None),
    )
    count_q = (
        select(func.count())
        .select_from(SubscriptionUserAssignment)
        .where(
            SubscriptionUserAssignment.subscription_id == subscription_id,
            SubscriptionUserAssignment.deleted_at.is_(None),
        )
    )

    if not include_removed:
        base = base.where(SubscriptionUserAssignment.removed_date.is_(None))
        count_q = count_q.where(SubscriptionUserAssignment.removed_date.is_(None))

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(SubscriptionUserAssignment.assigned_date.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), total


async def get_user_assignment(
    session: AsyncSession, assignment_id: UUID
) -> SubscriptionUserAssignment | None:
    """Get a single user assignment by ID."""
    stmt = select(SubscriptionUserAssignment).where(
        SubscriptionUserAssignment.assignment_id == assignment_id,
        SubscriptionUserAssignment.deleted_at.is_(None),
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def create_user_assignment(
    session: AsyncSession, assignment: SubscriptionUserAssignment
) -> SubscriptionUserAssignment:
    """Create a new user assignment."""
    session.add(assignment)
    await session.flush()
    await session.refresh(assignment)
    return assignment


async def update_user_assignment(
    session: AsyncSession, assignment: SubscriptionUserAssignment
) -> SubscriptionUserAssignment:
    """Update an existing user assignment."""
    await session.flush()
    await session.refresh(assignment)
    return assignment


async def delete_user_assignment(
    session: AsyncSession, assignment: SubscriptionUserAssignment
) -> None:
    """Soft-delete a user assignment."""
    from datetime import datetime, timezone
    assignment.deleted_at = datetime.now(timezone.utc)
    await session.flush()


async def get_dormant_users(
    session: AsyncSession,
    subscription_id: UUID,
    days_threshold: int = 90,
) -> list[SubscriptionUserAssignment]:
    """Get users who haven't accessed the subscription in N days.

    Args:
        subscription_id: The subscription to check
        days_threshold: Number of days of inactivity to consider dormant

    Returns:
        List of dormant user assignments
    """
    from datetime import datetime, timezone

    threshold_date = date.today() - timedelta(days=days_threshold)

    stmt = select(SubscriptionUserAssignment).where(
        SubscriptionUserAssignment.subscription_id == subscription_id,
        SubscriptionUserAssignment.deleted_at.is_(None),
        SubscriptionUserAssignment.removed_date.is_(None),
        or_(
            SubscriptionUserAssignment.last_access_date.is_(None),
            SubscriptionUserAssignment.last_access_date < threshold_date,
        ),
    )

    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_user_across_subscriptions(
    session: AsyncSession,
    user_identifier: str,
    tenant_id: UUID,
) -> list[SubscriptionUserAssignment]:
    """Get all subscription assignments for a specific user.

    Args:
        user_identifier: The user's identifier
        tenant_id: The tenant ID for multi-tenancy filtering

    Returns:
        List of all subscriptions this user is assigned to
    """
    stmt = select(SubscriptionUserAssignment).where(
        SubscriptionUserAssignment.user_identifier == user_identifier,
        SubscriptionUserAssignment.tenant_id == tenant_id,
        SubscriptionUserAssignment.deleted_at.is_(None),
        SubscriptionUserAssignment.removed_date.is_(None),
    )

    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_bu_allocation_matrix(
    session: AsyncSession,
    tenant_id: UUID,
) -> list[dict]:
    """Get subscription × business unit allocation matrix.

    Returns a list of dicts with subscription_id, business_unit_id, and user_count.
    This shows which BUs are paying for the same subscriptions/products.

    Args:
        tenant_id: The tenant ID for multi-tenancy filtering

    Returns:
        List of dicts with keys: subscription_id, business_unit_id, user_count
    """
    stmt = (
        select(
            SubscriptionUserAssignment.subscription_id,
            SubscriptionUserAssignment.business_unit_id,
            func.count(SubscriptionUserAssignment.assignment_id).label("user_count"),
        )
        .where(
            SubscriptionUserAssignment.tenant_id == tenant_id,
            SubscriptionUserAssignment.deleted_at.is_(None),
            SubscriptionUserAssignment.removed_date.is_(None),
            SubscriptionUserAssignment.business_unit_id.is_not(None),
        )
        .group_by(
            SubscriptionUserAssignment.subscription_id,
            SubscriptionUserAssignment.business_unit_id,
        )
    )

    result = await session.execute(stmt)
    rows = result.all()

    return [
        {
            "subscription_id": str(row.subscription_id),
            "business_unit_id": str(row.business_unit_id),
            "user_count": row.user_count,
        }
        for row in rows
    ]
