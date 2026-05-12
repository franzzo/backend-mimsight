"""Loader for SUBSCRIPTIONS template — creates Contracts and Subscriptions."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import Contract, Subscription, SubscriptionCostHistory
from app.domains.ingestion.loaders.base import (
    _classify_escalation_flag,
    _compute_notice_deadline,
    _compute_per_seat_cost,
    _find_existing_contract,
    _find_existing_subscription,
    _soft_delete_all_subscriptions_and_contracts,
)
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.subscriptions import ValidatedSubscriptionRow
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import (
    ContractStatus,
    CostAllocationMethod,
    CostChangeReason,
    EscalationFlag,
    IngestionMode,
    OwnershipRole,
    PaymentFrequency,
    SubscriptionStatus,
)


async def _create_contract(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
    *,
    vendor_id: UUID,
    start_date: date,
    end_date: date,
    annual_value: Decimal,
    currency: str,
    auto_renewal: bool,
    notice_days: int | None,
    contract_reference: str | None = None,
    payment_frequency: str | None = None,
    auto_renewal_term_months: int | None = None,
    contract_notes: str | None = None,
    backup_owner_id: UUID | None = None,
    ownership_role: str | None = None,
) -> Contract:
    contract = Contract(
        tenant_id=tenant_id,
        vendor_id=vendor_id,
        contract_status=ContractStatus.ACTIVE,
        contract_start_date=start_date,
        contract_end_date=end_date,
        annual_contract_value=annual_value,
        currency_code=currency,
        auto_renewal=auto_renewal,
        notice_period_days=notice_days,
        notice_deadline_date=_compute_notice_deadline(end_date, notice_days),
        contract_reference=contract_reference,
        payment_frequency=PaymentFrequency(payment_frequency) if payment_frequency else None,
        auto_renewal_term_months=auto_renewal_term_months,
        contract_notes=contract_notes,
        backup_owner_id=backup_owner_id,
        ownership_role=OwnershipRole(ownership_role) if ownership_role else OwnershipRole.RESPONSIBLE,
        created_by=user_id,
    )
    session.add(contract)
    await session.flush()

    await write_audit_log(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        action="contract.create",
        entity_type="CONTRACT",
        entity_id=contract.contract_id,
        new_values=model_to_dict(contract),
    )
    return contract


async def _create_subscription(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
    *,
    contract: Contract,
    product_id: UUID,
    bu_id: UUID,
    annual_cost: Decimal,
    currency: str,
    licensed_seats: int | None,
    start_date: date,
    end_date: date,
    owner_id: UUID | None,
    commodity_focus: str | None = None,
    cost_allocation_method: str | None = None,
    business_justification: str | None = None,
    regulatory_relevance: str | None = None,
) -> Subscription:
    # Fix 5: store commodity_focus in notes if no dedicated column
    notes = f"Commodity focus: {commodity_focus}" if commodity_focus else None

    sub = Subscription(
        tenant_id=tenant_id,
        contract_id=contract.contract_id,
        product_id=product_id,
        vendor_id=contract.vendor_id,
        business_unit_id=bu_id,
        subscription_status=SubscriptionStatus.ACTIVE,
        licensed_seats=licensed_seats,
        annual_cost=annual_cost,
        currency_code=currency,
        per_seat_cost=_compute_per_seat_cost(annual_cost, licensed_seats),
        start_date=start_date,
        end_date=end_date,
        internal_owner_id=owner_id,
        notes=notes,
        cost_allocation_method=(
            CostAllocationMethod(cost_allocation_method)
            if cost_allocation_method
            else CostAllocationMethod.DIRECT
        ),
        business_justification=business_justification,
        regulatory_relevance=regulatory_relevance,
        created_by=user_id,
    )
    session.add(sub)
    await session.flush()

    # Create initial cost history entry
    # Fix 2: escalation_flag = NONE for new subscriptions (no prior cost to compare)
    history = SubscriptionCostHistory(
        tenant_id=tenant_id,
        subscription_id=sub.subscription_id,
        period_start=start_date,
        period_end=end_date,
        annual_cost=annual_cost,
        currency_code=currency,
        change_reason=CostChangeReason.NEW,
        escalation_flag=EscalationFlag.NONE,
        created_by=user_id,
    )
    session.add(history)
    await session.flush()

    await write_audit_log(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        action="subscription.create",
        entity_type="SUBSCRIPTION",
        entity_id=sub.subscription_id,
        new_values=model_to_dict(sub),
    )
    return sub


async def _update_subscription(
    session: AsyncSession,
    sub: Subscription,
    tenant_id: UUID,
    user_id: UUID,
    *,
    annual_cost: Decimal,
    licensed_seats: int | None,
    start_date: date,
    end_date: date,
    currency: str,
    owner_id: UUID | None,
    cost_allocation_method: str | None = None,
    business_justification: str | None = None,
    contract_reference: str | None = None,
    payment_frequency: str | None = None,
    auto_renewal_term_months: int | None = None,
    contract_notes: str | None = None,
    backup_owner_id: UUID | None = None,
    ownership_role: str | None = None,
    regulatory_relevance: str | None = None,
) -> Subscription:
    old = model_to_dict(sub)
    old_cost = sub.annual_cost

    sub.annual_cost = annual_cost
    sub.licensed_seats = licensed_seats
    sub.per_seat_cost = _compute_per_seat_cost(annual_cost, licensed_seats)
    sub.start_date = start_date
    sub.end_date = end_date
    sub.currency_code = currency
    sub.internal_owner_id = owner_id
    sub.updated_by = user_id

    if cost_allocation_method is not None:
        sub.cost_allocation_method = CostAllocationMethod(cost_allocation_method)
    if business_justification is not None:
        sub.business_justification = business_justification
    if regulatory_relevance is not None:
        sub.regulatory_relevance = regulatory_relevance

    # Update contract fields via parent contract relationship
    if sub.contract is not None:
        if contract_reference is not None:
            sub.contract.contract_reference = contract_reference
        if payment_frequency is not None:
            sub.contract.payment_frequency = PaymentFrequency(payment_frequency)
        if auto_renewal_term_months is not None:
            sub.contract.auto_renewal_term_months = auto_renewal_term_months
        if contract_notes is not None:
            sub.contract.contract_notes = contract_notes
        if backup_owner_id is not None:
            sub.contract.backup_owner_id = backup_owner_id
        if ownership_role is not None:
            sub.contract.ownership_role = OwnershipRole(ownership_role)

    await session.flush()

    # Cost history if cost changed
    if old_cost != annual_cost:
        change_pct = None
        if old_cost and old_cost > 0:
            change_pct = ((annual_cost - old_cost) / old_cost * 100).quantize(
                Decimal("0.01")
            )
        history = SubscriptionCostHistory(
            tenant_id=tenant_id,
            subscription_id=sub.subscription_id,
            period_start=start_date,
            period_end=end_date,
            annual_cost=annual_cost,
            currency_code=currency,
            change_reason=CostChangeReason.SCOPE_CHANGE,
            change_percentage=change_pct,
            escalation_flag=_classify_escalation_flag(change_pct),  # Defect 1 fix
            created_by=user_id,
        )
        session.add(history)
        await session.flush()

    await write_audit_log(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        action="subscription.update",
        entity_type="SUBSCRIPTION",
        entity_id=sub.subscription_id,
        old_values=old,
        new_values=model_to_dict(sub),
    )
    return sub


async def _load_subscriptions(
    session: AsyncSession,
    rows: list[ValidatedSubscriptionRow],
    batch: DataIngestionBatch,
    user_id: UUID,
    merge_rows: dict[int, str] | None = None,
) -> dict:
    """Create contracts and subscriptions from validated rows.

    Groups rows by (vendor_id, contract_start_date, contract_end_date, currency)
    into one contract per group.
    """
    tenant_id = batch.tenant_id

    # FULL_REPLACE: soft-delete all existing subscriptions and contracts first
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        await _soft_delete_all_subscriptions_and_contracts(session, tenant_id, user_id)

    contracts_created = 0
    subs_created = 0
    subs_updated = 0

    # Group rows by contract-level key
    contract_groups: dict[tuple, list[ValidatedSubscriptionRow]] = {}
    for row in rows:
        key = (
            row.vendor_id,
            row.contract_start_date,
            row.contract_end_date,
            row.currency_code,
        )
        contract_groups.setdefault(key, []).append(row)

    for (vendor_id, start_str, end_str, currency), group_rows in contract_groups.items():
        start_date = date.fromisoformat(start_str)
        end_date = date.fromisoformat(end_str)

        # Sum annual costs for contract-level value
        total_annual = sum((r.annual_cost for r in group_rows), Decimal(0))

        # Contract-level fields: use majority vote across group rows
        auto_values = [r.auto_renewal for r in group_rows]
        auto_renewal = auto_values.count(True) > auto_values.count(False)
        notice_values = [r.notice_period_days for r in group_rows if r.notice_period_days]
        notice_days = max(notice_values) if notice_values else None

        # New optional contract-level fields: use first non-None value across group rows
        contract_ref = next((r.contract_reference for r in group_rows if r.contract_reference), None)
        pay_freq = next((r.payment_frequency for r in group_rows if r.payment_frequency), None)
        ar_term = next((r.auto_renewal_term_months for r in group_rows if r.auto_renewal_term_months is not None), None)
        contract_notes_val = next((r.contract_notes for r in group_rows if r.contract_notes), None)
        backup_owner = next((r.backup_owner_id for r in group_rows if r.backup_owner_id), None)
        ownership_role_val = next((r.ownership_role for r in group_rows if r.ownership_role), None)

        if batch.ingestion_mode == IngestionMode.INCREMENTAL_UPDATE:
            existing_contract = await _find_existing_contract(
                session, vendor_id, start_date, end_date,
            )
            if existing_contract:
                contract = existing_contract
            else:
                contract = await _create_contract(
                    session, tenant_id, user_id,
                    vendor_id=vendor_id,
                    start_date=start_date,
                    end_date=end_date,
                    annual_value=total_annual,
                    currency=currency,
                    auto_renewal=auto_renewal,
                    notice_days=notice_days,
                    contract_reference=contract_ref,
                    payment_frequency=pay_freq,
                    auto_renewal_term_months=ar_term,
                    contract_notes=contract_notes_val,
                    backup_owner_id=backup_owner,
                    ownership_role=ownership_role_val,
                )
                contracts_created += 1
        else:
            # APPEND or FULL_REPLACE: always create new contracts
            contract = await _create_contract(
                session, tenant_id, user_id,
                vendor_id=vendor_id,
                start_date=start_date,
                end_date=end_date,
                annual_value=total_annual,
                currency=currency,
                auto_renewal=auto_renewal,
                notice_days=notice_days,
                contract_reference=contract_ref,
                payment_frequency=pay_freq,
                auto_renewal_term_months=ar_term,
                contract_notes=contract_notes_val,
                backup_owner_id=backup_owner,
                ownership_role=ownership_role_val,
            )
            contracts_created += 1

        # Create/update subscriptions
        _merge_rows = merge_rows or {}
        for row in group_rows:
            product_id = row.product_id
            bu_id = row.business_unit_id
            annual_cost = row.annual_cost
            licensed_seats = row.licensed_seats
            owner_id = row.internal_owner_id

            # Handle "merge" resolution: update existing subscription
            row_num = row.row_number
            if row_num in _merge_rows:
                existing_sub_id = UUID(_merge_rows[row_num])
                result_obj = await session.execute(
                    select(Subscription).where(
                        Subscription.subscription_id == existing_sub_id,
                    )
                )
                existing_sub = result_obj.scalars().first()
                if existing_sub:
                    await _update_subscription(
                        session, existing_sub, tenant_id, user_id,
                        annual_cost=annual_cost,
                        licensed_seats=licensed_seats,
                        start_date=start_date,
                        end_date=end_date,
                        currency=currency,
                        owner_id=owner_id,
                        cost_allocation_method=row.cost_allocation_method,
                        business_justification=row.business_justification,
                        contract_reference=row.contract_reference,
                        payment_frequency=row.payment_frequency,
                        auto_renewal_term_months=row.auto_renewal_term_months,
                        contract_notes=row.contract_notes,
                        backup_owner_id=row.backup_owner_id,
                        ownership_role=row.ownership_role,
                        regulatory_relevance=row.regulatory_relevance,
                    )
                    subs_updated += 1
                    continue

            if batch.ingestion_mode == IngestionMode.INCREMENTAL_UPDATE:
                existing_sub = await _find_existing_subscription(
                    session, contract.vendor_id, product_id, bu_id,
                )
                if existing_sub:
                    await _update_subscription(
                        session, existing_sub, tenant_id, user_id,
                        annual_cost=annual_cost,
                        licensed_seats=licensed_seats,
                        start_date=start_date,
                        end_date=end_date,
                        currency=currency,
                        owner_id=owner_id,
                        cost_allocation_method=row.cost_allocation_method,
                        business_justification=row.business_justification,
                        contract_reference=row.contract_reference,
                        payment_frequency=row.payment_frequency,
                        auto_renewal_term_months=row.auto_renewal_term_months,
                        contract_notes=row.contract_notes,
                        backup_owner_id=row.backup_owner_id,
                        ownership_role=row.ownership_role,
                        regulatory_relevance=row.regulatory_relevance,
                    )
                    subs_updated += 1
                    continue

            await _create_subscription(
                session, tenant_id, user_id,
                contract=contract,
                product_id=product_id,
                bu_id=bu_id,
                annual_cost=annual_cost,
                currency=currency,
                licensed_seats=licensed_seats,
                start_date=start_date,
                end_date=end_date,
                owner_id=owner_id,
                commodity_focus=row.commodity_focus,
                cost_allocation_method=row.cost_allocation_method,
                business_justification=row.business_justification,
                regulatory_relevance=row.regulatory_relevance,
            )
            subs_created += 1

    # Post-load processing
    # Collect all contract IDs touched during loading
    touched_contract_ids: set[UUID] = set()
    for (vendor_id, start_str, end_str, currency), group_rows in contract_groups.items():
        start_d = date.fromisoformat(start_str)
        end_d = date.fromisoformat(end_str)
        existing = await _find_existing_contract(session, vendor_id, start_d, end_d)
        if existing:
            touched_contract_ids.add(existing.contract_id)

    # Recompute renewal milestones for touched contracts (delegated to renewal engine)
    from app.domains.renewals.service import recompute_contract_milestones

    # Construct a minimal CurrentUser for external service calls that require it.
    # Loaders accept user_id: UUID per Fix 1 convention; external services keep
    # their existing CurrentUser signatures and cannot be changed here.
    # Import is local to limit the coupling between the loader and the security layer.
    from app.core.security import CurrentUser  # noqa: PLC0415
    _svc_user = CurrentUser(
        user_id=user_id,
        tenant_id=tenant_id,
        role_name="SYSTEM",
        email="",
    )

    for cid in touched_contract_ids:
        await recompute_contract_milestones(session, cid, _svc_user)

    # Fix 8: Trigger overlap recomputation once per batch (not per-row to avoid O(n²))
    from app.domains.overlaps.service import compute_overlaps

    await compute_overlaps(session, _svc_user)

    return {
        "contracts_created": contracts_created,
        "subscriptions_created": subs_created,
        "subscriptions_updated": subs_updated,
    }
