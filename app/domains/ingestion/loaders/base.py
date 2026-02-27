"""Shared helper functions used across all loader modules."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, delete as sa_delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import (
    Contract,
    Subscription,
    SubscriptionCostComponent,
    SubscriptionDependency,
    SubscriptionUserAssignment,
)
from app.domains.usage.models import UsageRecord
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import EscalationFlag, SubscriptionStatus


def _classify_escalation_flag(change_pct: Decimal | None) -> EscalationFlag:
    """Classify escalation flag from a percentage cost change.

    Canonical implementation — used by both the subscriptions and cost_update
    loaders so the thresholds stay in sync.

    SIGNIFICANT:  change > 10%
    ABOVE_MARKET: change >  5%
    NONE:         otherwise (including no prior cost to compare)
    """
    if change_pct is None:
        return EscalationFlag.NONE
    if change_pct > Decimal("10"):
        return EscalationFlag.SIGNIFICANT
    if change_pct > Decimal("5"):
        return EscalationFlag.ABOVE_MARKET
    return EscalationFlag.NONE


def _compute_notice_deadline(end_date: date, notice_days: int | None) -> date | None:
    if notice_days and notice_days > 0:
        return end_date - timedelta(days=notice_days)
    return None


def _compute_per_seat_cost(annual_cost: Decimal, seats: int | None) -> Decimal | None:
    if seats and seats > 0:
        return (annual_cost / Decimal(seats)).quantize(Decimal("0.01"))
    return None


async def _find_existing_contract(
    session: AsyncSession,
    vendor_id: UUID,
    start_date: date,
    end_date: date,
) -> Contract | None:
    result = await session.execute(
        select(Contract).where(
            Contract.deleted_at.is_(None),
            Contract.vendor_id == vendor_id,
            Contract.contract_start_date == start_date,
            Contract.contract_end_date == end_date,
        )
    )
    return result.scalars().first()


async def _find_existing_subscription(
    session: AsyncSession,
    vendor_id: UUID,
    product_id: UUID,
    bu_id: UUID,
) -> Subscription | None:
    """Find existing active subscription matching vendor+product+BU."""
    result = await session.execute(
        select(Subscription).where(
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status == SubscriptionStatus.ACTIVE,
            Subscription.product_id == product_id,
            Subscription.business_unit_id == bu_id,
        ).join(
            Contract,
            and_(
                Subscription.contract_id == Contract.contract_id,
                Contract.vendor_id == vendor_id,
                Contract.deleted_at.is_(None),
            ),
        )
    )
    return result.scalars().first()


async def _soft_delete_all_subscriptions_and_contracts(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
) -> None:
    """Soft-delete all subscriptions and their contracts for FULL_REPLACE.

    Fix 6: Uses SELECT ... FOR UPDATE on subscription rows before reading
    child record IDs to prevent concurrent ingestion from inserting orphan
    records between the read and delete steps.

    Child cleanup order (per spec):
      - UsageRecord: hard-delete (no deleted_at column)
      - SubscriptionUserAssignment: soft-delete (has deleted_at via SoftDeleteMixin)
      - SubscriptionDependency: soft-delete (has deleted_at via SoftDeleteMixin)
      - SubscriptionCostComponent: soft-delete (has deleted_at via SoftDeleteMixin)
      - SubscriptionCostHistory: NOT deleted (append-only by design)
    """
    now = datetime.now(timezone.utc)
    batch_size = 500  # Process in batches to prevent memory issues

    # Soft-delete all active subscriptions in batches
    # Always use offset=0 because after soft-delete, previous batch is excluded
    while True:
        result = await session.execute(
            select(Subscription)
            .where(
                Subscription.tenant_id == tenant_id,  # Defect 2: explicit tenant scope
                Subscription.deleted_at.is_(None),
            )
            .limit(batch_size)
            .with_for_update()  # Fix 6: lock rows before reading child IDs
        )
        subs = list(result.scalars().all())

        if not subs:
            break

        sub_ids = [sub.subscription_id for sub in subs]

        # Fix 6: hard-delete UsageRecord (no deleted_at column)
        await session.execute(
            sa_delete(UsageRecord).where(UsageRecord.subscription_id.in_(sub_ids))
        )

        # Fix 6: soft-delete SubscriptionUserAssignment
        assign_result = await session.execute(
            select(SubscriptionUserAssignment).where(
                SubscriptionUserAssignment.subscription_id.in_(sub_ids),
                SubscriptionUserAssignment.deleted_at.is_(None),
            )
        )
        for assignment in assign_result.scalars().all():
            assignment.deleted_at = now

        # Fix 6: soft-delete SubscriptionDependency
        dep_result = await session.execute(
            select(SubscriptionDependency).where(
                SubscriptionDependency.subscription_id.in_(sub_ids),
                SubscriptionDependency.deleted_at.is_(None),
            )
        )
        for dep in dep_result.scalars().all():
            dep.deleted_at = now

        # Fix 6: soft-delete SubscriptionCostComponent
        comp_result = await session.execute(
            select(SubscriptionCostComponent).where(
                SubscriptionCostComponent.subscription_id.in_(sub_ids),
                SubscriptionCostComponent.deleted_at.is_(None),
            )
        )
        for comp in comp_result.scalars().all():
            comp.deleted_at = now

        # SubscriptionCostHistory: do NOT delete (append-only by design)

        # Now soft-delete the subscriptions themselves
        for sub in subs:
            old = model_to_dict(sub)
            sub.deleted_at = now
            await write_audit_log(
                session,
                tenant_id=tenant_id,
                user_id=user_id,
                action="subscription.delete",
                entity_type="SUBSCRIPTION",
                entity_id=sub.subscription_id,
                old_values=old,
            )

        await session.flush()

    # Soft-delete all active contracts in batches
    # Always use offset=0 because after soft-delete, previous batch is excluded
    while True:
        result = await session.execute(
            select(Contract)
            .where(
                Contract.tenant_id == tenant_id,  # Defect 2: explicit tenant scope
                Contract.deleted_at.is_(None),
            )
            .limit(batch_size)
        )
        contracts = list(result.scalars().all())

        if not contracts:
            break

        for contract in contracts:
            old = model_to_dict(contract)
            contract.deleted_at = now
            await write_audit_log(
                session,
                tenant_id=tenant_id,
                user_id=user_id,
                action="contract.delete",
                entity_type="CONTRACT",
                entity_id=contract.contract_id,
                old_values=old,
            )

        await session.flush()
