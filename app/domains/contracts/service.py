"""Service layer for Contract, Subscription, SubscriptionCostHistory.

Key business logic:
- Contract: auto-compute notice_deadline_date from contract_end_date - notice_period_days
- Subscription: auto-compute per_seat_cost = annual_cost / licensed_seats
- Subscription: create cost history entry when cost changes
- Subscription: enforce tenant.max_tracked_subscriptions limit
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.contracts import repository as repo
from app.domains.contracts.models import (
    Contract,
    Subscription,
    SubscriptionCostHistory,
)
from app.domains.contracts.schemas import (
    ContractCreate,
    ContractUpdate,
    CostHistoryCreate,
    SubscriptionCreate,
    SubscriptionUpdate,
)
from app.core.cache import invalidate_dashboard
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import CostChangeReason


def _compute_notice_deadline(
    contract_end_date: date, notice_period_days: int | None
) -> date | None:
    """Auto-compute notice_deadline_date = contract_end_date - notice_period_days."""
    if notice_period_days is not None and notice_period_days > 0:
        return contract_end_date - timedelta(days=notice_period_days)
    return None


def _compute_per_seat_cost(
    annual_cost: Decimal, licensed_seats: int | None
) -> Decimal | None:
    """Auto-compute per_seat_cost = annual_cost / licensed_seats."""
    if licensed_seats and licensed_seats > 0:
        return (annual_cost / Decimal(licensed_seats)).quantize(Decimal("0.01"))
    return None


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
    return await repo.list_contracts(
        session,
        limit=limit,
        offset=offset,
        search=search,
        vendor_id=vendor_id,
        status=status,
        end_date_from=end_date_from,
        end_date_to=end_date_to,
        bu_ids=bu_ids,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


async def get_contract(session: AsyncSession, contract_id: UUID) -> Contract:
    contract = await repo.get_contract_by_id(session, contract_id)
    if not contract:
        raise EntityNotFound("Contract", contract_id)
    return contract


async def create_contract(
    session: AsyncSession,
    data: ContractCreate,
    current_user: CurrentUser,
) -> Contract:
    # Validate FK references
    from app.domains.vendors import repository as vendor_repo

    vendor = await vendor_repo.get_vendor_by_id(session, data.vendor_id)
    if not vendor:
        raise EntityNotFound("Vendor", data.vendor_id)
    if data.internal_owner_id:
        from app.domains.tenants import repository as tenant_repo

        owner = await tenant_repo.get_user_by_id(session, data.internal_owner_id)
        if not owner:
            raise EntityNotFound("User (internal_owner)", data.internal_owner_id)

    contract_data = data.model_dump()
    # Auto-compute notice_deadline_date
    contract_data["notice_deadline_date"] = _compute_notice_deadline(
        data.contract_end_date, data.notice_period_days
    )
    contract_data["tenant_id"] = current_user.tenant_id

    contract = Contract(**contract_data)
    contract = await repo.create_contract(session, contract)
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="contract.create",
        entity_type="CONTRACT",
        entity_id=contract.contract_id,
        new_values=model_to_dict(contract),
    )
    return contract


async def update_contract(
    session: AsyncSession,
    contract_id: UUID,
    data: ContractUpdate,
    current_user: CurrentUser,
) -> Contract:
    contract = await get_contract(session, contract_id)
    old = model_to_dict(contract)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return contract

    # Validate FK references if changed
    if "internal_owner_id" in updates and updates["internal_owner_id"] is not None:
        from app.domains.tenants import repository as tenant_repo

        owner = await tenant_repo.get_user_by_id(session, updates["internal_owner_id"])
        if not owner:
            raise EntityNotFound("User (internal_owner)", updates["internal_owner_id"])

    # Cross-validate dates: ensure end_date > start_date even for partial updates
    start = updates.get("contract_start_date", contract.contract_start_date)
    end_date = updates.get("contract_end_date", contract.contract_end_date)
    if end_date <= start:
        raise BusinessRuleViolation(
            "CONTRACT-DATE-RANGE",
            "contract_end_date must be after contract_start_date",
        )

    # Re-compute notice_deadline_date if end_date or notice_period_days changed
    notice_days = updates.get("notice_period_days", contract.notice_period_days)
    if notice_days is not None and notice_days > 0:
        contract_duration = (end_date - start).days
        if notice_days >= contract_duration:
            raise BusinessRuleViolation(
                "CONTRACT-NOTICE-PERIOD",
                f"notice_period_days ({notice_days}) must be less than the "
                f"contract duration ({contract_duration} days)",
            )
    if "contract_end_date" in updates or "notice_period_days" in updates:
        updates["notice_deadline_date"] = _compute_notice_deadline(end_date, notice_days)

    contract = await repo.update_contract(session, contract, updates)
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="contract.update",
        entity_type="CONTRACT",
        entity_id=contract.contract_id,
        old_values=old,
        new_values=model_to_dict(contract),
    )
    return contract


async def delete_contract(
    session: AsyncSession,
    contract_id: UUID,
    current_user: CurrentUser,
) -> None:
    contract = await get_contract(session, contract_id)

    active_subs = await repo.count_active_subscriptions_for_contract(
        session, contract_id
    )
    if active_subs > 0:
        raise BusinessRuleViolation(
            "CONTRACT-ACTIVE-SUBS",
            f"Cannot delete contract with {active_subs} active subscription(s)",
        )

    old = model_to_dict(contract)
    contract.deleted_at = datetime.now(timezone.utc)
    await session.flush()
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="contract.delete",
        entity_type="CONTRACT",
        entity_id=contract.contract_id,
        old_values=old,
    )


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
    return await repo.list_subscriptions(
        session,
        limit=limit,
        offset=offset,
        search=search,
        vendor_id=vendor_id,
        business_unit_id=business_unit_id,
        status=status,
        product_id=product_id,
        contract_id=contract_id,
        bu_ids=bu_ids,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


async def get_subscription(
    session: AsyncSession, subscription_id: UUID
) -> Subscription:
    sub = await repo.get_subscription_by_id(session, subscription_id)
    if not sub:
        raise EntityNotFound("Subscription", subscription_id)
    return sub


async def create_subscription(
    session: AsyncSession,
    data: SubscriptionCreate,
    current_user: CurrentUser,
) -> Subscription:
    # Enforce max_tracked_subscriptions limit
    from app.domains.tenants import repository as tenant_repo

    tenant = await tenant_repo.get_tenant_by_id(session, current_user.tenant_id)
    if not tenant:
        raise EntityNotFound("Tenant", current_user.tenant_id)

    if tenant.max_tracked_subscriptions is not None:
        active_count = await repo.count_active_subscriptions_for_tenant(
            session, for_update=True
        )
        if active_count >= tenant.max_tracked_subscriptions:
            raise BusinessRuleViolation(
                "TENANT-MAX-SUBS",
                f"Subscription limit reached ({tenant.max_tracked_subscriptions}). Cannot create new subscription.",
            )

    # Validate FK references
    contract = await repo.get_contract_by_id(session, data.contract_id)
    if not contract:
        raise EntityNotFound("Contract", data.contract_id)

    from app.domains.vendors import repository as vendor_repo

    product = await vendor_repo.get_product_by_id(session, data.product_id)
    if not product:
        raise EntityNotFound("VendorProduct", data.product_id)

    bu = await tenant_repo.get_business_unit_by_id(session, data.business_unit_id)
    if not bu:
        raise EntityNotFound("BusinessUnit", data.business_unit_id)

    if data.internal_owner_id:
        owner = await tenant_repo.get_user_by_id(session, data.internal_owner_id)
        if not owner:
            raise EntityNotFound("User (internal_owner)", data.internal_owner_id)

    # Cross-validate: product's vendor must match contract's vendor
    if product.vendor_id != contract.vendor_id:
        raise BusinessRuleViolation(
            "SUBSCRIPTION-VENDOR-MISMATCH",
            "Product's vendor does not match the contract's vendor",
        )

    # Validate subscription dates fall within contract date range
    if data.start_date < contract.contract_start_date or data.end_date > contract.contract_end_date:
        raise BusinessRuleViolation(
            "SUBSCRIPTION-DATE-OUTSIDE-CONTRACT",
            f"Subscription dates must fall within the contract date range "
            f"({contract.contract_start_date} to {contract.contract_end_date})",
        )

    sub_data = data.model_dump()
    sub_data["tenant_id"] = current_user.tenant_id
    # Auto-compute per_seat_cost
    sub_data["per_seat_cost"] = _compute_per_seat_cost(
        data.annual_cost, data.licensed_seats
    )

    sub = Subscription(**sub_data)
    sub = await repo.create_subscription(session, sub)

    # Create initial cost history entry
    initial_history = SubscriptionCostHistory(
        tenant_id=current_user.tenant_id,
        subscription_id=sub.subscription_id,
        period_start=data.start_date,
        period_end=data.end_date,
        annual_cost=data.annual_cost,
        currency_code=data.currency_code,
        change_reason=CostChangeReason.NEW,
    )
    await repo.create_cost_history(session, initial_history)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="subscription.create",
        entity_type="SUBSCRIPTION",
        entity_id=sub.subscription_id,
        new_values=model_to_dict(sub),
    )
    # Audit-log the auto-created initial cost history entry
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="cost_history.create",
        entity_type="SUBSCRIPTION_COST_HISTORY",
        entity_id=initial_history.cost_history_id,
        new_values=model_to_dict(initial_history),
    )
    return sub


async def update_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    data: SubscriptionUpdate,
    current_user: CurrentUser,
) -> Subscription:
    sub = await get_subscription(session, subscription_id)
    old = model_to_dict(sub)
    old_cost = sub.annual_cost
    old_seats = sub.licensed_seats

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return sub

    # Validate FK references if changed
    if "contract_id" in updates:
        c = await repo.get_contract_by_id(session, updates["contract_id"])
        if not c:
            raise EntityNotFound("Contract", updates["contract_id"])
    if "product_id" in updates:
        from app.domains.vendors import repository as vendor_repo

        p = await vendor_repo.get_product_by_id(session, updates["product_id"])
        if not p:
            raise EntityNotFound("VendorProduct", updates["product_id"])
    if "business_unit_id" in updates:
        from app.domains.tenants import repository as tenant_repo

        bu = await tenant_repo.get_business_unit_by_id(session, updates["business_unit_id"])
        if not bu:
            raise EntityNotFound("BusinessUnit", updates["business_unit_id"])
    if "internal_owner_id" in updates and updates["internal_owner_id"] is not None:
        from app.domains.tenants import repository as tenant_repo

        owner = await tenant_repo.get_user_by_id(session, updates["internal_owner_id"])
        if not owner:
            raise EntityNotFound("User (internal_owner)", updates["internal_owner_id"])

    # Cross-validate dates: ensure end_date > start_date even for partial updates
    eff_start = updates.get("start_date", sub.start_date)
    eff_end = updates.get("end_date", sub.end_date)
    if "start_date" in updates or "end_date" in updates:
        if eff_end <= eff_start:
            raise BusinessRuleViolation(
                "SUBSCRIPTION-DATE-RANGE",
                "end_date must be after start_date",
            )

    # Cross-validate vendor match and date-within-contract when relevant fields change
    if any(k in updates for k in ("contract_id", "product_id", "start_date", "end_date")):
        from app.domains.vendors import repository as vendor_repo

        eff_contract_id = updates.get("contract_id", sub.contract_id)
        eff_contract = await repo.get_contract_by_id(session, eff_contract_id)

        if "contract_id" in updates or "product_id" in updates:
            eff_product_id = updates.get("product_id", sub.product_id)
            eff_product = await vendor_repo.get_product_by_id(session, eff_product_id)
            if eff_product and eff_contract and eff_product.vendor_id != eff_contract.vendor_id:
                raise BusinessRuleViolation(
                    "SUBSCRIPTION-VENDOR-MISMATCH",
                    "Product's vendor does not match the contract's vendor",
                )

        if eff_contract:
            if eff_start < eff_contract.contract_start_date or eff_end > eff_contract.contract_end_date:
                raise BusinessRuleViolation(
                    "SUBSCRIPTION-DATE-OUTSIDE-CONTRACT",
                    f"Subscription dates must fall within the contract date range "
                    f"({eff_contract.contract_start_date} to {eff_contract.contract_end_date})",
                )

    # Re-compute per_seat_cost if annual_cost or licensed_seats changed
    new_cost = updates.get("annual_cost", sub.annual_cost)
    new_seats = updates.get("licensed_seats", sub.licensed_seats)
    if "annual_cost" in updates or "licensed_seats" in updates:
        updates["per_seat_cost"] = _compute_per_seat_cost(new_cost, new_seats)

    sub = await repo.update_subscription(session, sub, updates)
    await invalidate_dashboard(current_user.tenant_id)

    # Create cost history entry if cost changed
    if "annual_cost" in updates and old_cost != new_cost:
        change_pct = None
        if old_cost and old_cost > 0:
            change_pct = ((new_cost - old_cost) / old_cost * 100).quantize(
                Decimal("0.01")
            )

        # Determine change reason
        change_reason = None
        if "licensed_seats" in updates and old_seats != new_seats:
            change_reason = CostChangeReason.SEAT_CHANGE
        else:
            change_reason = CostChangeReason.SCOPE_CHANGE

        history = SubscriptionCostHistory(
            tenant_id=current_user.tenant_id,
            subscription_id=sub.subscription_id,
            period_start=sub.start_date,
            period_end=sub.end_date,
            annual_cost=new_cost,
            currency_code=sub.currency_code,
            change_reason=change_reason,
            change_percentage=change_pct,
        )
        await repo.create_cost_history(session, history)
        await write_audit_log(
            session,
            tenant_id=current_user.tenant_id,
            user_id=current_user.user_id,
            action="cost_history.create",
            entity_type="SUBSCRIPTION_COST_HISTORY",
            entity_id=history.cost_history_id,
            new_values=model_to_dict(history),
        )

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="subscription.update",
        entity_type="SUBSCRIPTION",
        entity_id=sub.subscription_id,
        old_values=old,
        new_values=model_to_dict(sub),
    )
    return sub


async def delete_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    current_user: CurrentUser,
) -> None:
    sub = await get_subscription(session, subscription_id)
    old = model_to_dict(sub)
    sub.deleted_at = datetime.now(timezone.utc)
    await session.flush()
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="subscription.delete",
        entity_type="SUBSCRIPTION",
        entity_id=sub.subscription_id,
        old_values=old,
    )


# ─── SubscriptionCostHistory ────────────────────────────────────────────────


async def list_cost_history(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[SubscriptionCostHistory], int]:
    # Ensure subscription exists
    await get_subscription(session, subscription_id)
    return await repo.list_cost_history(
        session, subscription_id, limit=limit, offset=offset
    )


async def create_cost_history(
    session: AsyncSession,
    subscription_id: UUID,
    data: CostHistoryCreate,
    current_user: CurrentUser,
) -> SubscriptionCostHistory:
    sub = await get_subscription(session, subscription_id)
    entry = SubscriptionCostHistory(
        tenant_id=current_user.tenant_id,
        subscription_id=subscription_id,
        period_start=data.period_start,
        period_end=data.period_end,
        annual_cost=data.annual_cost,
        currency_code=data.currency_code,
        change_reason=data.change_reason,
        change_percentage=data.change_percentage,
        notes=data.notes,
    )
    entry = await repo.create_cost_history(session, entry)
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="cost_history.create",
        entity_type="SUBSCRIPTION_COST_HISTORY",
        entity_id=entry.cost_history_id,
        new_values=model_to_dict(entry),
    )
    return entry
