"""Loader for COST_UPDATE template — updates Subscription costs and records SubscriptionCostHistory."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete as sa_delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import SubscriptionCostHistory
from app.domains.ingestion.loaders.base import (
    _classify_escalation_flag,
    _compute_per_seat_cost,
    _find_existing_subscription,
)
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.cost_update import ValidatedCostUpdateRow
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import CostChangeReason, IngestionMode


async def _load_cost_updates(
    session: AsyncSession,
    rows: list[ValidatedCostUpdateRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Load validated cost update rows.

    Finds existing subscription by vendor+product+BU and creates
    a SubscriptionCostHistory entry, updating the subscription's annual_cost.

    Fix 4: Dedup guard on (subscription_id, period_start, period_end):
      APPEND:             skip if duplicate exists
      INCREMENTAL_UPDATE: update existing cost history record in place
      FULL_REPLACE:       hard-delete existing cost history for subscription first
    """
    tenant_id = batch.tenant_id
    records_created = 0
    records_updated = 0
    skipped_rows = 0
    subs_updated = 0

    # Track subscriptions already cleared for FULL_REPLACE (avoid repeated deletes)
    full_replace_cleared: set = set()

    for row in rows:
        vendor_id = row.vendor_id
        product_id = row.product_id
        bu_id = row.business_unit_id

        sub = await _find_existing_subscription(session, vendor_id, product_id, bu_id)
        if not sub:
            continue  # Skip rows with no matching subscription

        new_cost = row.annual_cost
        old_cost = sub.annual_cost
        change_reason = (
            CostChangeReason(row.change_reason)
            if row.change_reason
            else CostChangeReason.SCOPE_CHANGE
        )

        change_pct = None
        if old_cost and old_cost > 0:
            change_pct = ((new_cost - old_cost) / old_cost * 100).quantize(Decimal("0.01"))

        # Fix 2: compute escalation_flag from percentage change
        escalation_flag = _classify_escalation_flag(change_pct)

        period_start = date.fromisoformat(row.period_start)
        period_end = date.fromisoformat(row.period_end)

        # Fix 4: FULL_REPLACE — hard-delete cost history for this subscription once
        if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
            if sub.subscription_id not in full_replace_cleared:
                await session.execute(
                    sa_delete(SubscriptionCostHistory).where(
                        SubscriptionCostHistory.subscription_id == sub.subscription_id,
                    )
                )
                full_replace_cleared.add(sub.subscription_id)
            # Fall through to insert fresh record below

        else:
            # Fix 4: Check for existing cost history with same dedup key
            existing_result = await session.execute(
                select(SubscriptionCostHistory).where(
                    SubscriptionCostHistory.subscription_id == sub.subscription_id,
                    SubscriptionCostHistory.period_start == period_start,
                    SubscriptionCostHistory.period_end == period_end,
                )
            )
            existing = existing_result.scalars().first()

            if existing:
                if batch.ingestion_mode == IngestionMode.APPEND:
                    # Skip duplicate in APPEND mode
                    skipped_rows += 1
                    continue
                else:
                    # INCREMENTAL_UPDATE: update existing record in place
                    existing.annual_cost = new_cost
                    existing.currency_code = row.currency_code
                    existing.change_reason = change_reason
                    existing.change_percentage = change_pct
                    existing.escalation_flag = escalation_flag
                    existing.notes = row.notes
                    existing.updated_by = user_id
                    records_updated += 1
                    # Still update the subscription's current cost
                    old_values = model_to_dict(sub)
                    sub.annual_cost = new_cost
                    sub.currency_code = row.currency_code
                    sub.per_seat_cost = _compute_per_seat_cost(new_cost, sub.licensed_seats)
                    sub.updated_by = user_id
                    await session.flush()
                    subs_updated += 1
                    await write_audit_log(
                        session,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        action="subscription.cost_update",
                        entity_type="SUBSCRIPTION",
                        entity_id=sub.subscription_id,
                        old_values=old_values,
                        new_values=model_to_dict(sub),
                    )
                    continue

        # Insert new cost history record
        history = SubscriptionCostHistory(
            tenant_id=tenant_id,
            subscription_id=sub.subscription_id,
            period_start=period_start,
            period_end=period_end,
            annual_cost=new_cost,
            currency_code=row.currency_code,
            change_reason=change_reason,
            change_percentage=change_pct,
            escalation_flag=escalation_flag,
            notes=row.notes,
            created_by=user_id,
        )
        session.add(history)
        records_created += 1

        # Update the subscription's current cost
        old_values = model_to_dict(sub)
        sub.annual_cost = new_cost
        sub.currency_code = row.currency_code
        sub.per_seat_cost = _compute_per_seat_cost(new_cost, sub.licensed_seats)
        sub.updated_by = user_id
        await session.flush()
        subs_updated += 1

        await write_audit_log(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            action="subscription.cost_update",
            entity_type="SUBSCRIPTION",
            entity_id=sub.subscription_id,
            old_values=old_values,
            new_values=model_to_dict(sub),
        )

    await session.flush()
    return {
        "cost_records_created": records_created,
        "cost_records_updated": records_updated,
        "subscriptions_updated": subs_updated,
        "skipped_rows": skipped_rows,
    }
