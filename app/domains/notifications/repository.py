"""Repository layer for Notification.

All SQL lives here.
"""

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.notifications.models import Notification
from app.shared.enums import AlertPriority, NotificationStatus, NotificationType


NOTIFICATION_SORT_COLUMNS = {
    "created_at": Notification.created_at,
    "priority": Notification.priority,
    "status": Notification.status,
}


# ─── Listing ─────────────────────────────────────────────────────────────────


async def list_notifications(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
    priority: str | None = None,
    entity_type: str | None = None,
    assigned_to: UUID | None = None,
    include_unassigned: bool = False,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[Notification], int]:
    """Paginated list, unread first, then by created_at desc.

    BUG-10 fix: when ``include_unassigned`` is True, notifications where
    assigned_to IS NULL are also returned (alongside the user's own).
    This prevents orphaned notifications from being invisible.
    """
    from sqlalchemy import or_

    base = select(Notification)
    count_q = select(func.count()).select_from(Notification)

    if status:
        base = base.where(Notification.status == status)
        count_q = count_q.where(Notification.status == status)

    if priority:
        base = base.where(Notification.priority == priority)
        count_q = count_q.where(Notification.priority == priority)

    if entity_type:
        base = base.where(Notification.entity_type == entity_type)
        count_q = count_q.where(Notification.entity_type == entity_type)

    if assigned_to:
        if include_unassigned:
            assignee_filter = or_(
                Notification.assigned_to == assigned_to,
                Notification.assigned_to.is_(None),
            )
        else:
            assignee_filter = Notification.assigned_to == assigned_to
        base = base.where(assignee_filter)
        count_q = count_q.where(assignee_filter)

    # Default ordering: unread first, then by created_at desc
    if sort_by and sort_by in NOTIFICATION_SORT_COLUMNS:
        sort_col = NOTIFICATION_SORT_COLUMNS[sort_by]
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        # Unread first (0 for UNREAD, 1 for everything else), then newest first
        order = (
            case(
                (Notification.status == NotificationStatus.UNREAD, 0),
                else_=1,
            ).asc(),
            Notification.created_at.desc(),
        )

    total = (await session.execute(count_q)).scalar_one()

    if isinstance(order, tuple):
        result = await session.execute(
            base.order_by(*order).limit(limit).offset(offset)
        )
    else:
        result = await session.execute(
            base.order_by(order).limit(limit).offset(offset)
        )
    return list(result.scalars().all()), total


# ─── Single entity ───────────────────────────────────────────────────────────


async def get_notification_by_id(
    session: AsyncSession, notification_id: UUID
) -> Notification | None:
    result = await session.execute(
        select(Notification).where(
            Notification.notification_id == notification_id,
        )
    )
    return result.scalar_one_or_none()


# ─── Counts ──────────────────────────────────────────────────────────────────


async def get_unread_count(
    session: AsyncSession,
    *,
    assigned_to: UUID | None = None,
    include_unassigned: bool = False,
) -> int:
    """NEW-15 fix: when ``include_unassigned`` is True, notifications where
    assigned_to IS NULL are also counted, matching the list endpoint behavior."""
    from sqlalchemy import or_

    q = select(func.count()).select_from(Notification).where(
        Notification.status == NotificationStatus.UNREAD,
    )
    if assigned_to:
        if include_unassigned:
            q = q.where(or_(
                Notification.assigned_to == assigned_to,
                Notification.assigned_to.is_(None),
            ))
        else:
            q = q.where(Notification.assigned_to == assigned_to)
    result = await session.execute(q)
    return result.scalar_one()


# ─── De-duplication (R-NOT-02) ───────────────────────────────────────────────


async def find_existing_notification(
    session: AsyncSession,
    *,
    notification_type: NotificationType,
    entity_id: UUID,
    dedup_key: str | None,
) -> Notification | None:
    """Find existing notification for dedup check.

    Returns the existing notification if one exists for the same
    (notification_type, entity_id, dedup_key) and is not DISMISSED.
    """
    q = select(Notification).where(
        Notification.notification_type == notification_type,
        Notification.entity_id == entity_id,
    )
    if dedup_key is not None:
        q = q.where(Notification.dedup_key == dedup_key)
    else:
        q = q.where(Notification.dedup_key.is_(None))

    q = q.where(
        Notification.status != NotificationStatus.DISMISSED,
    )
    result = await session.execute(q)
    return result.scalar_one_or_none()


# ─── CRUD ────────────────────────────────────────────────────────────────────


async def create_notification(
    session: AsyncSession, notification: Notification
) -> Notification:
    session.add(notification)
    await session.flush()
    result = await session.execute(select(Notification).where(Notification.notification_id == notification.notification_id))
    return result.scalar_one()


async def update_notification(
    session: AsyncSession, notification: Notification, data: dict
) -> Notification:
    for key, value in data.items():
        setattr(notification, key, value)
    await session.flush()
    await session.refresh(notification)
    return notification


# ─── Escalation (R-NOT-03) ───────────────────────────────────────────────────


async def get_unactioned_critical_high(
    session: AsyncSession,
    *,
    tenant_id: "UUID",
    escalation_days: int,
) -> list[Notification]:
    """Find CRITICAL/HIGH notifications older than escalation_days
    that are still UNREAD or READ (delivered but not actioned) and not yet escalated.

    R-NOT-03: Escalate if alert_status == SENT AND unactioned for escalation_days.
    Both UNREAD and READ are "unactioned" — only ACKNOWLEDGED counts as actioned.

    NEW-3 fix: explicitly filters by tenant_id to prevent cross-tenant escalation.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=escalation_days)
    result = await session.execute(
        select(Notification).where(
            Notification.tenant_id == tenant_id,
            Notification.priority.in_([
                AlertPriority.CRITICAL,
                AlertPriority.HIGH,
            ]),
            Notification.status.in_([
                NotificationStatus.UNREAD,
                NotificationStatus.READ,
            ]),
            Notification.is_escalated.is_(False),
            Notification.created_at <= cutoff,
        )
    )
    return list(result.scalars().all())


# ─── Snooze reactivation ────────────────────────────────────────────────────


async def reactivate_expired_snoozed(session: AsyncSession) -> int:
    """Transition SNOOZED notifications back to UNREAD when snoozed_until has passed."""
    today = date.today()
    result = await session.execute(
        select(Notification).where(
            Notification.status == NotificationStatus.SNOOZED,
            Notification.snoozed_until.isnot(None),
            Notification.snoozed_until <= today,
        )
    )
    expired = list(result.scalars().all())
    for n in expired:
        n.status = NotificationStatus.UNREAD
        n.snoozed_until = None
    if expired:
        await session.flush()
    return len(expired)
