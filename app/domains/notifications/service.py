"""Service layer for the Notification system.

Business rules implemented:
  R-NOT-01  Alert priority classification
  R-NOT-02  Alert de-duplication
  R-NOT-03  Escalation
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFound
from app.core.logging_config import get_logger
from app.core.security import CurrentUser
from app.domains.notifications import repository as repo
from app.domains.notifications.models import Notification
from app.domains.notifications.schemas import NotificationProcessResponse
from app.domains.tenants.service import get_configuration
from app.shared.audit import write_audit_log
from app.shared.enums import (
    AlertChannel,
    AlertPriority,
    DigestSchedule,
    NotificationStatus,
    NotificationType,
)

logger = get_logger(__name__)


# ─── R-NOT-01: Priority Classification ───────────────────────────────────────


def classify_priority(
    notification_type: NotificationType,
    *,
    days_until_event: int | None = None,
    entity_value: Decimal | None = None,
) -> AlertPriority:
    """Classify notification priority per R-NOT-01.

    | Priority | Triggers |
    |----------|----------|
    | CRITICAL | Notice deadline < 7 days, Contract value > $100K at risk |
    | HIGH     | Renewal window 30 days, Dormant subscription found |
    | MEDIUM   | Renewal 60-90 days, Usage decline detected |
    | LOW      | New overlap detected, scenario completed |
    """
    # CRITICAL triggers
    if notification_type == NotificationType.NOTICE_DEADLINE_APPROACHING:
        if days_until_event is None:
            logger.warning("Missing days_until_event for %s, defaulting to HIGH", notification_type.value)
            return AlertPriority.HIGH
        if days_until_event < 7:
            return AlertPriority.CRITICAL
        if days_until_event <= 30:
            return AlertPriority.HIGH
        return AlertPriority.MEDIUM

    if notification_type == NotificationType.CONTRACT_EXPIRING:
        # R-NOT-01: "Contract value > $100K at risk" is a standalone CRITICAL
        # trigger — the contract being in the expiring pipeline means it is
        # already "at risk" regardless of how many days remain.
        if entity_value is not None and entity_value > Decimal("100000"):
            return AlertPriority.CRITICAL
        if days_until_event is None:
            logger.warning("Missing days_until_event for %s, defaulting to HIGH", notification_type.value)
            return AlertPriority.HIGH
        if days_until_event < 7:
            return AlertPriority.CRITICAL
        if days_until_event <= 30:
            return AlertPriority.HIGH
        if days_until_event <= 90:
            return AlertPriority.MEDIUM
        return AlertPriority.LOW

    if notification_type == NotificationType.RENEWAL_WINDOW_APPROACHING:
        if days_until_event is None:
            # NEW-17 fix: log warning when days_until_event is missing
            logger.warning(
                "classify_priority: days_until_event is None for %s — "
                "defaulting to HIGH (data quality issue)",
                notification_type.value,
            )
            return AlertPriority.HIGH
        if days_until_event <= 30:
            return AlertPriority.HIGH
        if days_until_event <= 90:
            return AlertPriority.MEDIUM
        return AlertPriority.LOW

    # HIGH triggers
    if notification_type == NotificationType.DORMANT_SUBSCRIPTION:
        return AlertPriority.HIGH

    # MEDIUM triggers
    if notification_type == NotificationType.USAGE_DECLINE:
        return AlertPriority.MEDIUM

    # LOW triggers
    if notification_type in (
        NotificationType.OVERLAP_DETECTED,
        NotificationType.SCENARIO_COMPLETED,
        NotificationType.CONTRACT_STATUS_CHANGE,
    ):
        return AlertPriority.LOW

    if notification_type == NotificationType.ESCALATION:
        return AlertPriority.CRITICAL

    # Phase 5: Attestation-triggered notification priorities
    if notification_type == NotificationType.ATTESTATION_CANCEL_SIGNAL:
        return AlertPriority.HIGH     # urgent: users recommend cancelling
    if notification_type == NotificationType.ATTESTATION_UNDER_UTILISATION:
        return AlertPriority.MEDIUM   # informational: sync results show waste
    if notification_type == NotificationType.ATTESTATION_LOW_RESPONSE_RATE:
        return AlertPriority.MEDIUM   # reminder: campaign approaching deadline
    if notification_type == NotificationType.PRE_DORMANCY_WARNING:
        return AlertPriority.MEDIUM   # Gap 3: early warning before subscriptions go dormant

    return AlertPriority.LOW


def _determine_channel(
    priority: AlertPriority,
) -> tuple[AlertChannel, DigestSchedule]:
    """Determine delivery channel and digest timing based on priority (R-NOT-01).

    R-NOT-01 specifies fixed delivery channels per priority — these are
    not tenant-configurable:
      CRITICAL: in-app + email (immediate)
      HIGH:     in-app + email (daily digest)
      MEDIUM:   in-app + email (weekly digest)
      LOW:      in-app only
    """
    if priority == AlertPriority.CRITICAL:
        return AlertChannel.BOTH, DigestSchedule.IMMEDIATE
    if priority == AlertPriority.HIGH:
        return AlertChannel.BOTH, DigestSchedule.DAILY
    if priority == AlertPriority.MEDIUM:
        return AlertChannel.BOTH, DigestSchedule.WEEKLY
    return AlertChannel.IN_APP, DigestSchedule.NONE


# ─── R-NOT-02: De-duplicated Notification Creation ───────────────────────────


async def create_notification_if_not_exists(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    notification_type: NotificationType,
    priority: AlertPriority,
    entity_type: str,
    entity_id: UUID,
    title: str,
    message: str,
    assigned_to: UUID | None,
    channel: AlertChannel,
    digest_schedule: DigestSchedule = DigestSchedule.NONE,
    dedup_key: str | None,
) -> Notification | None:
    """Create a notification, respecting R-NOT-02 de-duplication.

    Returns None if a duplicate exists (same type/entity/dedup_key)
    that is not DISMISSED.
    """
    existing = await repo.find_existing_notification(
        session,
        notification_type=notification_type,
        entity_id=entity_id,
        dedup_key=dedup_key,
    )

    if existing:
        # Don't re-send if ACKNOWLEDGED or SNOOZED
        if existing.status in (
            NotificationStatus.ACKNOWLEDGED,
            NotificationStatus.SNOOZED,
        ):
            return None
        # Don't re-send if still UNREAD or READ
        if existing.status in (
            NotificationStatus.UNREAD,
            NotificationStatus.READ,
        ):
            return None

    notification = Notification(
        tenant_id=tenant_id,
        notification_type=notification_type,
        priority=priority,
        entity_type=entity_type,
        entity_id=entity_id,
        title=title,
        message=message,
        assigned_to=assigned_to,
        channel=channel,
        digest_schedule=digest_schedule,
        dedup_key=dedup_key,
    )

    try:
        async with session.begin_nested():
            notification = await repo.create_notification(session, notification)
        return notification
    except IntegrityError:
        # Unique constraint violation — concurrent duplicate
        logger.debug(
            "Duplicate notification skipped: type=%s entity=%s dedup=%s",
            notification_type, entity_id, dedup_key,
        )
        return None


# ─── R-NOT-03: Escalation ────────────────────────────────────────────────────


async def run_escalation(
    session: AsyncSession,
    tenant_id: UUID,
    escalation_days: int,
) -> int:
    """Find CRITICAL/HIGH unactioned notifications older than escalation_days.

    Creates ESCALATION notification to TENANT_ADMIN.
    Marks original as is_escalated=True.
    Returns count of escalations triggered.
    """
    from app.domains.tenants.models import UserAccount, Role

    unactioned = await repo.get_unactioned_critical_high(
        session, tenant_id=tenant_id, escalation_days=escalation_days
    )

    if not unactioned:
        return 0

    # Find a TENANT_ADMIN to escalate to
    admin_q = (
        select(UserAccount.user_id)
        .join(Role, UserAccount.role_id == Role.role_id)
        .where(
            UserAccount.tenant_id == tenant_id,
            UserAccount.is_active.is_(True),
            Role.role_name == "TENANT_ADMIN",
        )
        .limit(1)
    )
    result = await session.execute(admin_q)
    admin_id = result.scalar_one_or_none()

    escalated = 0
    for notification in unactioned:
        # Mark original as escalated
        await repo.update_notification(session, notification, {
            "is_escalated": True,
            "escalated_at": datetime.now(timezone.utc),
            "escalated_to": admin_id,
        })

        # Create escalation notification
        await create_notification_if_not_exists(
            session,
            tenant_id=tenant_id,
            notification_type=NotificationType.ESCALATION,
            priority=AlertPriority.CRITICAL,
            entity_type=notification.entity_type,
            entity_id=notification.entity_id,
            title=f"ESCALATION: {notification.title}",
            message=(
                f"This alert has been unactioned for {escalation_days}+ days. "
                f"Original: {notification.message}"
            ),
            assigned_to=admin_id,
            channel=AlertChannel.BOTH,
            digest_schedule=DigestSchedule.IMMEDIATE,
            dedup_key=f"esc_{notification.notification_id}",
        )
        escalated += 1

    return escalated


# ─── Notification Processing (cron entry point) ─────────────────────────────


async def process_notifications(
    session: AsyncSession,
    current_user: CurrentUser,
) -> NotificationProcessResponse:
    """Idempotent notification processing.

    1. Reactivate expired snoozed notifications
    2. Check renewal milestones → create notifications
    3. Check dormant subscriptions → create notifications
    4. Check MoM usage declines → create notifications (R-USG-02)
    5. Run escalation check (R-NOT-03)
    """
    config = await get_configuration(session, current_user.tenant_id)
    tenant_id = current_user.tenant_id

    # 1. Reactivate expired snoozed
    await repo.reactivate_expired_snoozed(session)

    notifications_created = 0

    # 2. Process renewal milestones → notifications
    notifications_created += await _process_renewal_milestones(
        session, tenant_id, config
    )

    # 3. Process dormant subscriptions → notifications
    notifications_created += await _process_dormant_subscriptions(
        session, tenant_id, config
    )

    # 4. Process MoM usage declines → notifications (R-USG-02)
    notifications_created += await _process_usage_decline(
        session, tenant_id, config
    )

    # 5. Run escalation (R-NOT-03)
    escalations = await run_escalation(
        session, tenant_id, config.escalation_days
    )

    await write_audit_log(
        session,
        tenant_id=tenant_id,
        user_id=current_user.user_id,
        action="notifications.process",
        entity_type="NOTIFICATION",
        entity_id=tenant_id,
        new_values={
            "notifications_created": notifications_created,
            "escalations_triggered": escalations,
        },
    )

    return NotificationProcessResponse(
        notifications_created=notifications_created,
        escalations_triggered=escalations,
    )


async def _process_renewal_milestones(
    session: AsyncSession,
    tenant_id: UUID,
    config,
) -> int:
    """Create notifications from PENDING renewal milestones."""
    from sqlalchemy.orm import selectinload
    from app.domains.renewals.models import RenewalMilestone
    from app.domains.contracts.models import Contract
    from app.shared.enums import AlertStatus as MilestoneAlertStatus

    today = date.today()

    result = await session.execute(
        select(RenewalMilestone)
        .join(Contract, RenewalMilestone.contract_id == Contract.contract_id)
        .options(
            selectinload(RenewalMilestone.contract),
        )
        .where(
            RenewalMilestone.alert_status == MilestoneAlertStatus.PENDING,
            RenewalMilestone.milestone_date <= today + timedelta(days=7),
        )
    )
    milestones = list(result.scalars().all())

    from app.domains.contracts import repository as contract_repo
    milestone_vendor_names: dict = {}
    for m in milestones:
        if m.contract_id not in milestone_vendor_names:
            cross = await contract_repo.get_contract_cross_domain_names(session, m.contract_id)
            milestone_vendor_names[m.contract_id] = cross.get("vendor_name") or "Unknown"

    created = 0
    for milestone in milestones:
        contract = milestone.contract
        days_until_milestone = (milestone.milestone_date - today).days

        # Map milestone type to notification type
        if milestone.milestone_type.value == "NOTICE_DEADLINE":
            ntype = NotificationType.NOTICE_DEADLINE_APPROACHING
        elif milestone.milestone_type.value == "RENEWAL_WINDOW":
            ntype = NotificationType.RENEWAL_WINDOW_APPROACHING
        elif milestone.milestone_type.value == "CONTRACT_EXPIRY":
            ntype = NotificationType.CONTRACT_EXPIRING
        else:
            continue

        # Use the actual event date for priority classification, not the
        # milestone fire date.  milestone_date is when the alert triggers;
        # the priority should reflect how far away the real event is.
        if ntype == NotificationType.NOTICE_DEADLINE_APPROACHING and contract and contract.notice_deadline_date:
            days_until_event = max((contract.notice_deadline_date - today).days, 0)
        elif contract and contract.contract_end_date:
            days_until_event = max((contract.contract_end_date - today).days, 0)
        else:
            days_until_event = max(days_until_milestone, 0)

        priority = classify_priority(
            ntype,
            days_until_event=days_until_event,
            entity_value=contract.annual_contract_value if contract else None,
        )

        channel, digest_schedule = _determine_channel(priority)

        vendor_name = milestone_vendor_names.get(milestone.contract_id, "Unknown")
        notification = await create_notification_if_not_exists(
            session,
            tenant_id=tenant_id,
            notification_type=ntype,
            priority=priority,
            entity_type="CONTRACT",
            entity_id=milestone.contract_id,
            title=f"{ntype.value.replace('_', ' ').title()}: {vendor_name}",
            message=(
                f"Contract {contract.contract_reference or str(milestone.contract_id)[:8]} "
                f"with {vendor_name} — "
                f"{milestone.milestone_type.value.replace('_', ' ').lower()} "
                f"in {days_until_event} days "
                f"(value: {contract.annual_contract_value} {contract.currency_code})"
            ),
            assigned_to=milestone.assigned_to,
            channel=channel,
            digest_schedule=digest_schedule,
            dedup_key=f"{milestone.milestone_type.value}_{milestone.milestone_date.isoformat()}",
        )

        if notification:
            # Mark milestone as SENT
            milestone.alert_status = MilestoneAlertStatus.SENT
            await session.flush()
            created += 1

    return created


async def _process_dormant_subscriptions(
    session: AsyncSession,
    tenant_id: UUID,
    config,
) -> int:
    """Create notifications for dormant subscriptions."""
    from sqlalchemy.orm import selectinload
    from app.domains.contracts.models import Contract, Subscription
    from app.domains.usage.models import UsageRecord
    from dateutil.relativedelta import relativedelta

    cutoff = date.today() - relativedelta(months=config.dormant_threshold_months)

    has_recent_usage = (
        select(UsageRecord.subscription_id)
        .where(UsageRecord.period_end >= cutoff)
        .distinct()
    )

    result = await session.execute(
        select(Subscription)
        .options(selectinload(Subscription.contract))
        .where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
            Subscription.subscription_id.notin_(has_recent_usage),
            # Exclude subscriptions started within the dormant threshold —
            # they haven't had enough time to generate usage data yet.
            Subscription.start_date <= cutoff,
        )
    )
    dormant_subs = list(result.scalars().all())

    from app.domains.contracts import repository as contract_repo
    dormant_names = await contract_repo.get_subscription_names_batch(
        session, [s.subscription_id for s in dormant_subs]
    )

    created = 0
    for sub in dormant_subs:
        contract = sub.contract
        _dn = dormant_names.get(sub.subscription_id, {})
        vendor_name = _dn.get("vendor_name") or "Unknown"
        product_name = _dn.get("product_name") or "Unknown"

        notification = await create_notification_if_not_exists(
            session,
            tenant_id=tenant_id,
            notification_type=NotificationType.DORMANT_SUBSCRIPTION,
            priority=AlertPriority.HIGH,
            entity_type="SUBSCRIPTION",
            entity_id=sub.subscription_id,
            title=f"Dormant Subscription: {vendor_name} - {product_name}",
            message=(
                f"Subscription {str(sub.subscription_id)[:8]} ({vendor_name} - {product_name}) "
                f"has had no usage for {config.dormant_threshold_months}+ months. "
                f"Annual cost: {sub.annual_cost} {sub.currency_code}"
            ),
            assigned_to=sub.internal_owner_id or (contract.internal_owner_id if contract else None),
            channel=AlertChannel.BOTH,
            digest_schedule=DigestSchedule.DAILY,
            dedup_key=f"dormant_{sub.subscription_id}",
        )

        if notification:
            created += 1

    return created


async def _process_usage_decline(
    session: AsyncSession,
    tenant_id: UUID,
    config,
) -> int:
    """R-USG-02: Create notifications for month-over-month usage declines.

    BUG-7 fix: Implements the missing MoM usage decline detection for the
    notification system.  Compares the two most recent usage records per
    subscription and creates a USAGE_DECLINE notification when:

        current_usage / prior_usage < (1 - usage_decline_alert_pct / 100)

    De-duplicated via dedup_key = ``decline_{subscription_id}_{current_period_end}``.
    """
    from sqlalchemy.orm import selectinload
    from app.domains.contracts.models import Contract, Subscription
    from app.domains.usage import repository as usage_repo

    threshold_pct = config.usage_decline_alert_pct
    decline_threshold = Decimal("1") - Decimal(threshold_pct) / Decimal("100")

    sub_ids = await usage_repo.get_subscriptions_with_multiple_usage_records(session)

    created = 0
    for sub_id in sub_ids:
        records = await usage_repo.get_two_most_recent_usage_records(session, sub_id)
        if len(records) < 2:
            continue

        current_record = records[0]  # most recent
        prior_record = records[1]    # second most recent

        if prior_record.usage_value <= 0:
            continue

        decline_ratio = current_record.usage_value / prior_record.usage_value
        if decline_ratio >= decline_threshold:
            continue

        decline_pct = ((Decimal("1") - decline_ratio) * Decimal("100")).quantize(
            Decimal("0.01")
        )

        # Fetch subscription and cross-domain names via explicit JOIN
        result = await session.execute(
            select(Subscription)
            .options(selectinload(Subscription.contract))
            .where(
                Subscription.subscription_id == sub_id,
                Subscription.deleted_at.is_(None),
            )
        )
        subscription = result.scalar_one_or_none()
        if not subscription:
            continue

        from app.domains.contracts import repository as contract_repo
        sub_names = await contract_repo.get_subscription_cross_domain_names(session, sub_id)
        product_name = sub_names.get("product_name") or "Unknown"
        vendor_name = sub_names.get("vendor_name") or "Unknown"

        priority = classify_priority(NotificationType.USAGE_DECLINE)
        channel, digest_schedule = _determine_channel(priority)
        notification = await create_notification_if_not_exists(
            session,
            tenant_id=tenant_id,
            notification_type=NotificationType.USAGE_DECLINE,
            priority=priority,
            entity_type="SUBSCRIPTION",
            entity_id=sub_id,
            title=f"Usage Decline: {vendor_name} - {product_name}",
            message=(
                f"Usage of {product_name} dropped {decline_pct}% month-over-month "
                f"(from {prior_record.usage_value} to {current_record.usage_value}). "
                f"Threshold: {threshold_pct}%"
            ),
            assigned_to=(
                subscription.internal_owner_id
                or (subscription.contract.internal_owner_id if subscription.contract else None)
            ),
            channel=channel,
            digest_schedule=digest_schedule,
            dedup_key=f"decline_{sub_id}_{current_record.period_end.isoformat()}",
        )

        if notification:
            created += 1

    return created


# ─── User Actions ────────────────────────────────────────────────────────────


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
    # Auto-reactivate snoozed
    await repo.reactivate_expired_snoozed(session)

    return await repo.list_notifications(
        session,
        limit=limit,
        offset=offset,
        status=status,
        priority=priority,
        entity_type=entity_type,
        assigned_to=assigned_to,
        include_unassigned=include_unassigned,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


async def get_unread_count(
    session: AsyncSession, current_user: CurrentUser
) -> int:
    """NEW-15 fix: include unassigned (NULL assigned_to) notifications in count,
    matching the list endpoint's include_unassigned=True behavior."""
    return await repo.get_unread_count(
        session, assigned_to=current_user.user_id, include_unassigned=True,
    )


_ACKNOWLEDGEABLE_STATES = {
    NotificationStatus.UNREAD,
    NotificationStatus.READ,
    NotificationStatus.SNOOZED,
}

_SNOOZEABLE_STATES = {
    NotificationStatus.UNREAD,
    NotificationStatus.READ,
}


async def acknowledge_notification(
    session: AsyncSession,
    notification_id: UUID,
    current_user: CurrentUser,
) -> Notification:
    notification = await repo.get_notification_by_id(session, notification_id)
    if not notification:
        raise EntityNotFound("Notification", notification_id)

    # NEW-14 fix: validate state transition
    if notification.status not in _ACKNOWLEDGEABLE_STATES:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot acknowledge notification in state {notification.status.value}. "
                f"Valid source states: {', '.join(s.value for s in _ACKNOWLEDGEABLE_STATES)}"
            ),
        )

    notification = await repo.update_notification(session, notification, {
        "status": NotificationStatus.ACKNOWLEDGED,
        "acknowledged_at": datetime.now(timezone.utc),
        "acknowledged_by": current_user.user_id,
    })

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="notification.acknowledge",
        entity_type="NOTIFICATION",
        entity_id=notification_id,
        new_values={"status": NotificationStatus.ACKNOWLEDGED.value},
    )
    return notification


async def snooze_notification(
    session: AsyncSession,
    notification_id: UUID,
    current_user: CurrentUser,
    *,
    snooze_days: int | None = None,
    until_next_milestone: bool = False,
) -> Notification:
    notification = await repo.get_notification_by_id(session, notification_id)
    if not notification:
        raise EntityNotFound("Notification", notification_id)

    # NEW-14 fix: validate state transition
    if notification.status not in _SNOOZEABLE_STATES:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot snooze notification in state {notification.status.value}. "
                f"Valid source states: {', '.join(s.value for s in _SNOOZEABLE_STATES)}"
            ),
        )

    if until_next_milestone:
        snooze_until = await _resolve_next_milestone_date(
            session, notification.entity_type, notification.entity_id
        )
        snooze_label = "until_next_milestone"
    else:
        snooze_until = date.today() + timedelta(days=snooze_days)
        snooze_label = f"{snooze_days}_days"

    notification = await repo.update_notification(session, notification, {
        "status": NotificationStatus.SNOOZED,
        "snoozed_until": snooze_until,
    })

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="notification.snooze",
        entity_type="NOTIFICATION",
        entity_id=notification_id,
        new_values={
            "status": NotificationStatus.SNOOZED.value,
            "snoozed_until": snooze_until.isoformat(),
            "snooze_option": snooze_label,
        },
    )
    return notification


async def _resolve_next_milestone_date(
    session: AsyncSession,
    entity_type: str,
    entity_id: UUID,
) -> date:
    """Find the next future milestone date for the entity's contract.

    NEW-16 fix: when no milestones exist, attempts to use the contract's
    end date as a more contextual snooze target instead of an arbitrary
    30-day fallback. Falls back to 30 days only as a last resort and
    logs a warning for visibility.
    """
    from app.domains.renewals.models import RenewalMilestone
    from app.domains.contracts.models import Contract

    today = date.today()
    default_fallback = today + timedelta(days=30)

    if entity_type == "CONTRACT":
        contract_id = entity_id
    elif entity_type == "SUBSCRIPTION":
        from app.domains.contracts.models import Subscription
        result = await session.execute(
            select(Subscription.contract_id).where(
                Subscription.subscription_id == entity_id,
            )
        )
        contract_id = result.scalar_one_or_none()
        if contract_id is None:
            logger.warning("No contract found for subscription %s, falling back to 30 days", entity_id)
            return default_fallback
    else:
        logger.warning("Unsupported entity_type=%s for snooze milestone, falling back to 30 days", entity_type)
        return default_fallback

    result = await session.execute(
        select(RenewalMilestone.milestone_date)
        .where(
            RenewalMilestone.contract_id == contract_id,
            RenewalMilestone.milestone_date > today,
        )
        .order_by(RenewalMilestone.milestone_date.asc())
        .limit(1)
    )
    next_date = result.scalar_one_or_none()
    if next_date is not None:
        return next_date

    # No future milestones — try contract end date as fallback
    contract_result = await session.execute(
        select(Contract.contract_end_date).where(
            Contract.contract_id == contract_id,
        )
    )
    end_date = contract_result.scalar_one_or_none()
    if end_date is not None and end_date > today:
        logger.info("Using contract end date %s for snooze (no milestones found)", end_date)
        return end_date

    logger.warning("No milestones or end date for contract %s, falling back to 30 days", contract_id)
    return default_fallback


# ─── Phase 5: Attestation-Triggered Notifications ────────────────────────────


async def notify_attestation_under_utilisation(
    session: AsyncSession,
    tenant_id: UUID,
    campaign_id: UUID,
    campaign_name: str,
    under_utilised_subs: list[dict],
) -> int:
    """Trigger 1: After campaign sync, notify PROCUREMENT_MANAGER of under-utilised subscriptions.

    Fires when at least one subscription is flagged as under-utilised after
    attestation → usage sync completes for a closed campaign.

    Returns the number of notifications created.
    """
    if not under_utilised_subs:
        return 0

    from app.domains.tenants.models import UserAccount, Role

    # Find a PROCUREMENT_MANAGER to notify
    pm_q = (
        select(UserAccount.user_id)
        .join(Role, UserAccount.role_id == Role.role_id)
        .where(
            UserAccount.tenant_id == tenant_id,
            UserAccount.is_active.is_(True),
            Role.role_name == "PROCUREMENT_MANAGER",
        )
        .limit(1)
    )
    result = await session.execute(pm_q)
    pm_id = result.scalar_one_or_none()

    # GAP 2: exclude subscriptions with an unknown fee from the waste total rather
    # than silently treating an unknown fee as zero cost.
    total_waste = sum(
        (Decimal(str(sub["annual_cost"])) for sub in under_utilised_subs if sub.get("annual_cost") is not None),
        Decimal("0"),
    )
    n = len(under_utilised_subs)

    priority = classify_priority(NotificationType.ATTESTATION_UNDER_UTILISATION)
    channel, digest_schedule = _determine_channel(priority)

    notification = await create_notification_if_not_exists(
        session,
        tenant_id=tenant_id,
        notification_type=NotificationType.ATTESTATION_UNDER_UTILISATION,
        priority=priority,
        entity_type="ATTESTATION_CAMPAIGN",
        entity_id=tenant_id,  # tenant-level — no single entity
        title=f"Attestation Results: {n} Under-utilised Subscription{'s' if n != 1 else ''}",
        message=(
            f"Attestation campaign '{campaign_name}' results: "
            f"{n} subscription{'s' if n != 1 else ''} flagged as under-utilised. "
            f"Total potential waste: ${total_waste:,.2f}"
        ),
        assigned_to=pm_id,
        channel=channel,
        digest_schedule=digest_schedule,
        dedup_key=f"attestation_underutil_{campaign_id}",
    )
    return 1 if notification else 0


async def notify_attestation_cancel_signal(
    session: AsyncSession,
    tenant_id: UUID,
    subscription_id: UUID,
    product_name: str,
    annual_cost: Decimal | None,
    cancel_pct: Decimal,
    *,
    contract_owner_id: UUID | None = None,
) -> int:
    """Trigger 2: Notify PROCUREMENT_MANAGER and contract owner when ≥70% recommend CANCEL.

    Sends urgent notification when an overwhelming majority of users recommend
    cancelling a subscription, so stakeholders can act before the next renewal.
    Two separate notifications are created — one for PROCUREMENT_MANAGER (queried
    by role) and one for the contract's internal owner (passed by caller, who
    already has the subscription loaded).

    annual_cost may be None (fee not itemized yet) — the message notes it as
    unknown rather than crashing on the format spec.

    Returns the total number of notifications created.
    """
    from app.domains.tenants.models import UserAccount, Role

    priority = classify_priority(NotificationType.ATTESTATION_CANCEL_SIGNAL)
    channel, digest_schedule = _determine_channel(priority)

    cost_note = f"${annual_cost:,.2f}" if annual_cost is not None else "unknown (not itemized)"
    title = f"Cancel Signal: {cancel_pct:.0f}% recommend cancelling {product_name}"
    message = (
        f"{cancel_pct:.0f}% of users recommend cancelling {product_name}. "
        f"Annual cost: {cost_note}. Review attestation results."
    )

    created = 0

    # Notification 1: PROCUREMENT_MANAGER (role-based lookup)
    pm_q = (
        select(UserAccount.user_id)
        .join(Role, UserAccount.role_id == Role.role_id)
        .where(
            UserAccount.tenant_id == tenant_id,
            UserAccount.is_active.is_(True),
            Role.role_name == "PROCUREMENT_MANAGER",
        )
        .limit(1)
    )
    result = await session.execute(pm_q)
    pm_id = result.scalar_one_or_none()

    pm_notification = await create_notification_if_not_exists(
        session,
        tenant_id=tenant_id,
        notification_type=NotificationType.ATTESTATION_CANCEL_SIGNAL,
        priority=priority,
        entity_type="SUBSCRIPTION",
        entity_id=subscription_id,
        title=title,
        message=message,
        assigned_to=pm_id,
        channel=channel,
        digest_schedule=digest_schedule,
        dedup_key=f"attestation_cancel_{subscription_id}_pm",
    )
    if pm_notification:
        created += 1

    # Notification 2: contract owner (internal_owner_id on the contract).
    # Only created when a distinct owner exists and differs from the PM to
    # avoid duplicate alerts to the same user.
    if contract_owner_id is not None and contract_owner_id != pm_id:
        owner_notification = await create_notification_if_not_exists(
            session,
            tenant_id=tenant_id,
            notification_type=NotificationType.ATTESTATION_CANCEL_SIGNAL,
            priority=priority,
            entity_type="SUBSCRIPTION",
            entity_id=subscription_id,
            title=title,
            message=message,
            assigned_to=contract_owner_id,
            channel=channel,
            digest_schedule=digest_schedule,
            dedup_key=f"attestation_cancel_{subscription_id}_owner",
        )
        if owner_notification:
            created += 1

    return created


async def notify_low_response_rate(
    session: AsyncSession,
    tenant_id: UUID,
    campaign_id: UUID,
    campaign_name: str,
    response_rate: float,
    days_until_due: int,
    campaign_creator_id: UUID,
) -> int:
    """Trigger 3: Warn campaign creator when response rate is <50% with ≤3 days remaining.

    Returns the number of notifications created.
    """
    priority = classify_priority(NotificationType.ATTESTATION_LOW_RESPONSE_RATE)
    channel, digest_schedule = _determine_channel(priority)

    notification = await create_notification_if_not_exists(
        session,
        tenant_id=tenant_id,
        notification_type=NotificationType.ATTESTATION_LOW_RESPONSE_RATE,
        priority=priority,
        entity_type="ATTESTATION_CAMPAIGN",
        entity_id=campaign_id,
        title=f"Low Response Rate: {campaign_name}",
        message=(
            f"Campaign '{campaign_name}' has only {response_rate:.1f}% response rate "
            f"with {days_until_due} day{'s' if days_until_due != 1 else ''} remaining."
        ),
        assigned_to=campaign_creator_id,
        channel=channel,
        digest_schedule=digest_schedule,
        dedup_key=f"attestation_low_rate_{campaign_id}_{days_until_due}",
    )
    return 1 if notification else 0


# ─── Gap 3A: Cadence Advisory ─────────────────────────────────────────────────


async def notify_cadence_warning(
    session: AsyncSession,
    tenant_id: UUID,
    campaign_id: UUID,
    campaign_name: str,
    next_campaign_deadline: date,
    subscription_count: int,
) -> int:
    """Gap 3A: Warn procurement when a campaign closes about the next-campaign deadline.

    Emits a PRE_DORMANCY_WARNING immediately after an attestation campaign is synced
    to usage records.  The message tells procurement exactly when the next campaign
    must be closed to prevent these subscriptions from entering dormant state.

    Returns the number of notifications created.
    """
    from app.domains.tenants.models import UserAccount, Role

    priority = classify_priority(NotificationType.PRE_DORMANCY_WARNING)
    channel, digest_schedule = _determine_channel(priority)

    pm_q = (
        select(UserAccount.user_id)
        .join(Role, UserAccount.role_id == Role.role_id)
        .where(
            UserAccount.tenant_id == tenant_id,
            UserAccount.is_active.is_(True),
            Role.role_name == "PROCUREMENT_MANAGER",
        )
        .limit(1)
    )
    result = await session.execute(pm_q)
    pm_id = result.scalar_one_or_none()

    notification = await create_notification_if_not_exists(
        session,
        tenant_id=tenant_id,
        notification_type=NotificationType.PRE_DORMANCY_WARNING,
        priority=priority,
        entity_type="ATTESTATION_CAMPAIGN",
        entity_id=campaign_id,
        title=f"Cadence Advisory: next campaign due by {next_campaign_deadline.isoformat()}",
        message=(
            f"Campaign '{campaign_name}' has been synced. "
            f"{subscription_count} subscription{'s' if subscription_count != 1 else ''} "
            f"will enter dormant state if no new campaign is closed before "
            f"{next_campaign_deadline.isoformat()}."
        ),
        assigned_to=pm_id,
        channel=channel,
        digest_schedule=digest_schedule,
        dedup_key=f"cadence_warning_{campaign_id}",
    )
    return 1 if notification else 0


# ─── Gap 6: Would-Not-Notice Signal ──────────────────────────────────────────


async def notify_would_not_notice_signal(
    session: AsyncSession,
    tenant_id: UUID,
    subscription_id: UUID,
    product_name: str,
    annual_cost: Decimal | None,
    not_notice_pct: Decimal,
    would_not_notice_count: int,
    total_respondents: int,
    *,
    contract_owner_id: UUID | None = None,
) -> int:
    """Gap 6: Fire when ≥70% of users say they would not notice if the product was removed.

    This is vendor-negotiation leverage: if most users are indifferent to the product,
    procurement has a strong argument for cancellation or price renegotiation.

    Uses ATTESTATION_CANCEL_SIGNAL priority (HIGH) — this signal is as urgent as a
    direct cancel recommendation because it provides the same business outcome: grounds
    to cancel or renegotiate.

    annual_cost may be None (fee not itemized yet) — the message notes it as
    unknown rather than crashing on the format spec.

    Returns the number of notifications created.
    """
    from app.domains.tenants.models import UserAccount, Role

    priority = classify_priority(NotificationType.ATTESTATION_CANCEL_SIGNAL)
    channel, digest_schedule = _determine_channel(priority)

    cost_note = f"${annual_cost:,.2f}" if annual_cost is not None else "unknown (not itemized)"
    title = f"Removal Impact: {not_notice_pct:.0f}% would not notice {product_name} removed"
    message = (
        f"{would_not_notice_count}/{total_respondents} users ({not_notice_pct:.0f}%) "
        f"reported they would not notice if {product_name} was removed. "
        f"Annual cost: {cost_note}. Strong grounds for cancellation or renegotiation."
    )

    created = 0

    pm_q = (
        select(UserAccount.user_id)
        .join(Role, UserAccount.role_id == Role.role_id)
        .where(
            UserAccount.tenant_id == tenant_id,
            UserAccount.is_active.is_(True),
            Role.role_name == "PROCUREMENT_MANAGER",
        )
        .limit(1)
    )
    result = await session.execute(pm_q)
    pm_id = result.scalar_one_or_none()

    pm_notification = await create_notification_if_not_exists(
        session,
        tenant_id=tenant_id,
        notification_type=NotificationType.ATTESTATION_CANCEL_SIGNAL,
        priority=priority,
        entity_type="SUBSCRIPTION",
        entity_id=subscription_id,
        title=title,
        message=message,
        assigned_to=pm_id,
        channel=channel,
        digest_schedule=digest_schedule,
        dedup_key=f"would_not_notice_{subscription_id}_pm",
    )
    if pm_notification:
        created += 1

    if contract_owner_id is not None and contract_owner_id != pm_id:
        owner_notification = await create_notification_if_not_exists(
            session,
            tenant_id=tenant_id,
            notification_type=NotificationType.ATTESTATION_CANCEL_SIGNAL,
            priority=priority,
            entity_type="SUBSCRIPTION",
            entity_id=subscription_id,
            title=title,
            message=message,
            assigned_to=contract_owner_id,
            channel=channel,
            digest_schedule=digest_schedule,
            dedup_key=f"would_not_notice_{subscription_id}_owner",
        )
        if owner_notification:
            created += 1

    return created


# ─── Gap 3B: Pre-Dormancy Daily Warning ──────────────────────────────────────


async def _process_pre_dormancy_warnings(
    session: AsyncSession,
    tenant_id: UUID,
    config,
) -> int:
    """Gap 3B: Fire PRE_DORMANCY_WARNING for subscriptions approaching the dormancy cutoff.

    Called daily from the worker.  Identifies subscriptions whose latest period_end
    will cross the dormancy cutoff within the next PRE_DORMANCY_WARN_DAYS days and
    fires a warning notification before the subscription actually goes dormant.

    This gives procurement teams a window to launch a new attestation campaign and
    avoid the subscription erroneously appearing in dormant dashboards.

    Returns the number of notifications created.
    """
    from app.domains.usage import repository as usage_repo
    from app.domains.contracts.models import Contract

    warn_days = 14  # fire warnings this many days before the cutoff

    approaching = await usage_repo.get_subscriptions_approaching_dormancy(
        session,
        dormant_months=config.dormant_threshold_months,
        warn_days_ahead=warn_days,
    )

    if not approaching:
        return 0

    from app.domains.contracts import repository as contract_repo
    approaching_names = await contract_repo.get_subscription_names_batch(
        session, [sub.subscription_id for sub, _ in approaching]
    )

    priority = classify_priority(NotificationType.PRE_DORMANCY_WARNING)
    channel, digest_schedule = _determine_channel(priority)

    from app.domains.tenants.models import UserAccount, Role

    pm_q = (
        select(UserAccount.user_id)
        .join(Role, UserAccount.role_id == Role.role_id)
        .where(
            UserAccount.tenant_id == tenant_id,
            UserAccount.is_active.is_(True),
            Role.role_name == "PROCUREMENT_MANAGER",
        )
        .limit(1)
    )
    result = await session.execute(pm_q)
    pm_id = result.scalar_one_or_none()

    from dateutil.relativedelta import relativedelta

    created = 0
    for sub, period_end in approaching:
        _an = approaching_names.get(sub.subscription_id, {})
        vendor_name = _an.get("vendor_name") or "Unknown"
        product_name = _an.get("product_name") or "Unknown"

        # period_end is a past date (the subscription's latest usage evidence date).
        # The subscription goes dormant when today's rolling cutoff (today - N months)
        # advances past period_end, i.e., when today >= period_end + N months.
        # Days until that moment = (period_end + N months) - today.
        dormancy_date = period_end + relativedelta(months=config.dormant_threshold_months)
        days_remaining = (dormancy_date - date.today()).days

        notification = await create_notification_if_not_exists(
            session,
            tenant_id=tenant_id,
            notification_type=NotificationType.PRE_DORMANCY_WARNING,
            priority=priority,
            entity_type="SUBSCRIPTION",
            entity_id=sub.subscription_id,
            title=f"Pre-Dormancy Warning: {vendor_name} - {product_name}",
            message=(
                f"Subscription {vendor_name} - {product_name} will enter dormant state "
                f"in approximately {days_remaining} day{'s' if days_remaining != 1 else ''} "
                f"(usage evidence expires {period_end.isoformat()}). "
                f"Launch a new attestation campaign to keep it active."
            ),
            assigned_to=sub.internal_owner_id or pm_id,
            channel=channel,
            digest_schedule=digest_schedule,
            dedup_key=f"pre_dormancy_{sub.subscription_id}_{period_end.isoformat()}",
        )
        if notification:
            created += 1

    return created
