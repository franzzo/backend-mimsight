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

from dateutil.relativedelta import relativedelta
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.contracts import repository as repo
from app.shared.fx import get_fx_rate_map
from app.domains.contracts.models import (
    Contract,
    ContractClause,
    ContractEscalationTerm,
    Subscription,
    SubscriptionCostComponent,
    SubscriptionCostHistory,
    SubscriptionDependency,
    SubscriptionUserAssignment,
)
from app.domains.contracts.schemas import (
    BUAllocationMatrixRead,
    OfficeLocationMatrixRead,
    ClauseCreate,
    ClauseRead,
    CostComponentRead,
    ClauseUpdate,
    ContractCreate,
    ContractRead,
    ContractUpdate,
    CostComponentCreate,
    CostComponentUpdate,
    CostHistoryCreate,
    EscalationTermCreate,
    EscalationTermRead,
    EscalationTermUpdate,
    SubscriptionCreate,
    SubscriptionDependencyCreate,
    SubscriptionDependencyRead,
    SubscriptionDependencyUpdate,
    SubscriptionRead,
    SubscriptionUserAssignmentRead,
    SubscriptionUpdate,
    SubscriptionUserAssignmentCreate,
    SubscriptionUserAssignmentUpdate,
)
from app.core.cache import invalidate_dashboard
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import ContractPricingStructure, CostChangeReason, EscalationType


def _compute_notice_deadline(
    contract_end_date: date, notice_period_days: int | None
) -> date | None:
    """Auto-compute notice_deadline_date = contract_end_date - notice_period_days."""
    if notice_period_days is not None and notice_period_days > 0:
        return contract_end_date - timedelta(days=notice_period_days)
    return None


def _is_short_duration(contract_start_date: date, contract_end_date: date) -> bool:
    """A contract is short-duration when its term is 12 months or less.

    Uses calendar-month arithmetic (dateutil.relativedelta), not a day-count
    approximation — same convention as reporting/repository.py's month math.
    """
    return contract_start_date + relativedelta(months=12) >= contract_end_date


def _derive_or_validate_term_value(
    contract_start_date: date,
    contract_end_date: date,
    annual_contract_value: Decimal,
    provided_term_value: Decimal | None,
) -> Decimal:
    """GAP 4: total_contract_value tracks contract duration.

    <=12 months: defaults to annual_contract_value unless the caller explicitly
    provided a separate figure. >12 months: a distinct, explicitly-provided figure
    is required — raises rather than silently leaving it blank.
    """
    if _is_short_duration(contract_start_date, contract_end_date):
        return provided_term_value if provided_term_value is not None else annual_contract_value
    if provided_term_value is None:
        raise BusinessRuleViolation(
            "CONTRACT-TERM-VALUE-REQUIRED",
            "total_contract_value is required for contracts longer than 12 months",
        )
    return provided_term_value


def _compute_per_seat_cost(
    annual_cost: Decimal | None,
    licensed_seats: int | None,
    pricing_model: str | None,
) -> Decimal | None:
    """Compute per_seat_cost only when pricing_model is PER_SEAT.

    For all other pricing models the per-seat figure is economically meaningless
    — a MODULE_BASED or TIERED subscription with licensed_seats set for capacity
    tracking would produce a misleading per-seat number if we divided here.
    Returns None when pricing_model is not PER_SEAT, when licensed_seats is absent,
    or when annual_cost hasn't been itemized yet.
    """
    if annual_cost is None:
        return None
    if pricing_model != "PER_SEAT":
        return None
    if licensed_seats and licensed_seats > 0:
        return (annual_cost / Decimal(licensed_seats)).quantize(Decimal("0.01"))
    return None


def _month_bounds(d: date) -> tuple[date, date]:
    """Return (first day, last day) of the calendar month containing d."""
    start = d.replace(day=1)
    end = start + relativedelta(months=1) - timedelta(days=1)
    return start, end


def _prorated_fraction(start_date: date, end_date: date) -> Decimal:
    """Fraction (in twelfths of a year) that [start_date, end_date] covers.

    p184: whole calendar months count as 1/12 each; a start or end date that
    falls mid-month is weighted by its exact day-share of that month. This
    generalizes "day-weighted first month, whole months after" to also handle
    end_date landing mid-month, and collapses to exact whole-month fractions
    (e.g. 9/12, 6/12) when both boundaries fall on month edges.
    """
    if start_date > end_date:
        return Decimal("0")

    start_m_first, start_m_last = _month_bounds(start_date)
    end_m_first, end_m_last = _month_bounds(end_date)

    if start_m_first == end_m_first:
        days = (end_date - start_date).days + 1
        days_in_month = (start_m_last - start_m_first).days + 1
        return Decimal(days) / Decimal(days_in_month) / 12

    first_days = (start_m_last - start_date).days + 1
    first_days_in_month = (start_m_last - start_m_first).days + 1
    first_fraction = Decimal(first_days) / Decimal(first_days_in_month)

    last_days = (end_date - end_m_first).days + 1
    last_days_in_month = (end_m_last - end_m_first).days + 1
    last_fraction = Decimal(last_days) / Decimal(last_days_in_month)

    n_month_steps = (
        (end_m_first.year - start_m_first.year) * 12
        + (end_m_first.month - start_m_first.month)
    )
    whole_months_between = n_month_steps - 1

    return (first_fraction + whole_months_between + last_fraction) / 12


def _compute_contract_amount(
    annual_cost: Decimal | None, start_date: date, end_date: date
) -> Decimal | None:
    """p184: the amount owed under the contract for [start_date, end_date] —
    annual_cost prorated by _prorated_fraction. None when annual_cost is unknown."""
    if annual_cost is None:
        return None
    fraction = _prorated_fraction(start_date, end_date)
    return (annual_cost * fraction).quantize(Decimal("0.01"))


async def _subscription_to_read(session: "AsyncSession", sub: "Subscription") -> SubscriptionRead:
    """Build SubscriptionRead from ORM Subscription with cross-domain JOIN data.

    vendor_id is a real column on Subscription — taken directly from the ORM object.
    vendor_name, product_name, business_unit_name, highest_criticality all come
    from explicit JOINs in get_subscription_cross_domain_names.
    """
    cross = await repo.get_subscription_cross_domain_names(session, sub.subscription_id)
    return SubscriptionRead.model_validate(
        {
            **sub.__dict__,
            "vendor_name": cross["vendor_name"],
            "product_name": cross["product_name"],
            "business_unit_name": cross["business_unit_name"],
            "highest_criticality": cross["highest_criticality"],
            "highest_embeddedness_label": cross["highest_embeddedness_label"],
            # Billing cycle: sourced from parent contract, read-only on subscription
            "payment_frequency": cross["payment_frequency"],
        }
    )


async def _contract_to_read(
    session: "AsyncSession",
    c: "Contract",
    annual_value_variance_pct: Decimal | None = None,
) -> ContractRead:
    """Build ContractRead from ORM Contract with cross-domain JOIN data.

    annual_value_variance_pct is precomputed by the caller (see
    get_annual_value_variance_pct_bulk) rather than looked up here, so a page of
    contracts costs one batched query instead of N+1.
    """
    from app.domains.portfolio_insights import repository as pi_repo
    cross = await repo.get_contract_cross_domain_names(session, c.contract_id)
    vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
        session, c.tenant_id, c.vendor_id
    )
    risk_flag: bool | None = None
    if vendor_risk:
        risk_flag = (
            vendor_risk.final_score >= Decimal("75")
            or vendor_risk.quadrant == "STRATEGIC_LOCKIN"
        )
    return ContractRead.model_validate(
        {
            **c.__dict__,
            "vendor_name": cross["vendor_name"],
            "backup_owner_name": cross["backup_owner_name"],
            "vendor_quadrant": vendor_risk.quadrant if vendor_risk else None,
            "vendor_final_risk_score": vendor_risk.final_score if vendor_risk else None,
            "vendor_risk_flag": risk_flag,
            "annual_value_variance_pct": annual_value_variance_pct,
        }
    )


# ─── Contract ───────────────────────────────────────────────────────────────


async def list_contracts(
    session: AsyncSession,
    *,
    limit: int | None = 50,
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
    # GAP 4: term value tracks contract duration
    contract_data["total_contract_value"] = _derive_or_validate_term_value(
        data.contract_start_date,
        data.contract_end_date,
        data.annual_contract_value,
        data.total_contract_value,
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

    # Vendor is reassignable only before the contract has any subscriptions — every
    # subscription's product is validated against its contract's vendor at write time
    # (SUBSCRIPTION-VENDOR-MISMATCH), and there is no cascading re-validation if the
    # contract's own vendor changes out from under subscriptions that already reference
    # it. Same guard delete_contract already uses (active, non-deleted subscriptions).
    if "vendor_id" in updates and updates["vendor_id"] != contract.vendor_id:
        from app.domains.vendors import repository as vendor_repo

        new_vendor = await vendor_repo.get_vendor_by_id(session, updates["vendor_id"])
        if not new_vendor:
            raise EntityNotFound("Vendor", updates["vendor_id"])

        active_subs = await repo.count_active_subscriptions_for_contract(session, contract_id)
        if active_subs > 0:
            raise BusinessRuleViolation(
                "CONTRACT-VENDOR-LOCKED",
                f"Cannot reassign vendor: {active_subs} active subscription(s) already "
                "reference this contract's current vendor.",
            )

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

    # M7: auto-renewal requires both notice period and renewal term (merge with DB state)
    effective_auto_renewal = updates.get("auto_renewal", contract.auto_renewal)
    if effective_auto_renewal:
        effective_term = updates.get("auto_renewal_term_months", contract.auto_renewal_term_months)
        effective_notice = updates.get("notice_period_days", contract.notice_period_days)
        if effective_term is None:
            raise BusinessRuleViolation(
                "CONTRACT-AUTO-RENEWAL",
                "auto_renewal_term_months is required when auto_renewal is true",
            )
        if effective_notice is None:
            raise BusinessRuleViolation(
                "CONTRACT-AUTO-RENEWAL",
                "notice_period_days is required when auto_renewal is true",
            )

    # GAP 4: term value tracks contract duration. Only re-derive/re-validate when a
    # duration-relevant field actually changed — a save that only touches unrelated
    # fields (e.g. contract_notes) must not disturb an already-settled term value.
    if any(k in updates for k in ("contract_start_date", "contract_end_date", "annual_contract_value", "total_contract_value")):
        effective_annual_value = updates.get("annual_contract_value", contract.annual_contract_value)
        was_short = _is_short_duration(contract.contract_start_date, contract.contract_end_date)
        now_short = _is_short_duration(start, end_date)
        if now_short:
            provided_term_value = updates.get("total_contract_value", contract.total_contract_value)
            updates["total_contract_value"] = (
                provided_term_value if provided_term_value is not None else effective_annual_value
            )
        elif was_short:
            # Flipping short → long: a term value not explicitly given in *this*
            # update can't be trusted — it may just be the auto-derived value from
            # when the contract was still short, not a genuinely negotiated figure.
            if updates.get("total_contract_value") is None:
                raise BusinessRuleViolation(
                    "CONTRACT-TERM-VALUE-REQUIRED",
                    "total_contract_value must be explicitly provided when a contract's "
                    "duration extends beyond 12 months",
                )
        elif "total_contract_value" in updates and updates["total_contract_value"] is None:
            # Already long-duration before and after — explicitly clearing the value
            # is rejected the same as never having provided one.
            raise BusinessRuleViolation(
                "CONTRACT-TERM-VALUE-REQUIRED",
                "total_contract_value is required for contracts longer than 12 months",
            )

    contract = await repo.update_contract(session, contract, updates)
    await invalidate_dashboard(current_user.tenant_id)

    # p184: annual_contract_value stays user-overridable on ITEMIZED contracts — a
    # manual edit here sticks until the next subscription mutation recomputes it
    # (see _recompute_annual_contract_value). No block on mismatch; the informational
    # variance banner on the contract detail page surfaces any resulting drift.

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
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_id: UUID | None = None,
    business_unit_id: UUID | None = None,
    status: str | None = None,
    product_id: UUID | None = None,
    contract_id: UUID | None = None,
    bu_ids: list[UUID] | None = None,
    embeddedness_level: str | None = None,
    pricing_model: str | None = None,
    license_structure: str | None = None,
    end_date_to: date | None = None,
    criticality: str | None = None,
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
        embeddedness_level=embeddedness_level,
        pricing_model=pricing_model,
        license_structure=license_structure,
        end_date_to=end_date_to,
        criticality=criticality,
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

    # Validate optional taxonomy fields (p122)
    from app.domains.taxonomy.service import validate_taxonomy_code as _validate_tax
    from app.domains.taxonomy.models import TaxonomyPricingModel, TaxonomyLicenseStructure
    if data.pricing_model is not None:
        await _validate_tax(session, TaxonomyPricingModel, data.pricing_model, "pricing_model")
    if data.license_structure is not None:
        await _validate_tax(session, TaxonomyLicenseStructure, data.license_structure, "license_structure")

    # p184: pricing-structure branch. LUMP_SUM subscriptions are always $0 and never
    # drive the contract's annual_contract_value. ITEMIZED subscriptions get a
    # contract_amount prorated to [start_date, end_date] and the contract total is
    # recomputed as their sum.
    is_lump_sum = contract.pricing_structure == ContractPricingStructure.LUMP_SUM
    if is_lump_sum:
        if data.annual_cost is not None and data.annual_cost != Decimal("0"):
            raise BusinessRuleViolation(
                "SUBSCRIPTION-LUMP-SUM-ZERO-COST",
                "Subscriptions under a LUMP_SUM contract must be priced $0 — the "
                "contract's annual value is a single negotiated figure, not derived "
                "from subscription items.",
            )
        effective_annual_cost = Decimal("0.00")
        contract_amount = Decimal("0.00")
    else:
        effective_annual_cost = data.annual_cost
        contract_amount = _compute_contract_amount(data.annual_cost, data.start_date, data.end_date)

    sub_data = data.model_dump()
    sub_data["tenant_id"] = current_user.tenant_id
    sub_data["vendor_id"] = product.vendor_id
    sub_data["annual_cost"] = effective_annual_cost
    sub_data["contract_amount"] = contract_amount
    # Auto-compute per_seat_cost — only meaningful for PER_SEAT pricing model
    effective_pricing_model = data.pricing_model or product.pricing_model
    sub_data["per_seat_cost"] = _compute_per_seat_cost(
        effective_annual_cost, data.licensed_seats, effective_pricing_model
    )

    sub = Subscription(**sub_data)
    sub = await repo.create_subscription(session, sub)

    # A new subscription is the point at which a vendor first has active spend to
    # score — vendor_risk_scores has no row for a brand-new vendor until this fires
    # (or the nightly 02:00 UTC batch runs). See portfolio_insights/CLAUDE.md's
    # write-path trigger list.
    await _enqueue_vendor_recompute(current_user.tenant_id, contract.vendor_id)

    # p184: keep the contract's annual value in sync with its subscriptions —
    # LUMP_SUM contracts never derive their total this way (requirement 6).
    if not is_lump_sum:
        await _recompute_annual_contract_value(session, contract, current_user.tenant_id)

    # Create initial cost history entry — snapshot pricing basis at creation time.
    # Skipped when the fee isn't known yet, and for LUMP_SUM subscriptions (always
    # $0 — nothing meaningful to snapshot as a cost change).
    if effective_annual_cost is not None and not is_lump_sum:
        initial_history = SubscriptionCostHistory(
            tenant_id=current_user.tenant_id,
            subscription_id=sub.subscription_id,
            period_start=data.start_date,
            period_end=data.end_date,
            annual_cost=effective_annual_cost,
            currency_code=data.currency_code,
            change_reason=CostChangeReason.NEW,
            pricing_model=sub.pricing_model,
            license_structure=sub.license_structure,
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
    # Audit-log the auto-created initial cost history entry, if one was created
    if effective_annual_cost is not None and not is_lump_sum:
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
    old_pricing_model = sub.pricing_model
    old_license_structure = sub.license_structure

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

    # p184: resolve the subscription's effective (post-update) contract once — used
    # for vendor/date cross-validation below and for the pricing-structure branch.
    eff_contract_id = updates.get("contract_id", sub.contract_id)
    eff_contract = await repo.get_contract_by_id(session, eff_contract_id)

    # Cross-validate vendor match and date-within-contract when relevant fields change
    if any(k in updates for k in ("contract_id", "product_id", "start_date", "end_date")):
        from app.domains.vendors import repository as vendor_repo

        if "contract_id" in updates or "product_id" in updates:
            eff_product_id = updates.get("product_id", sub.product_id)
            eff_product = await vendor_repo.get_product_by_id(session, eff_product_id)
            if eff_product and eff_contract and eff_product.vendor_id != eff_contract.vendor_id:
                raise BusinessRuleViolation(
                    "SUBSCRIPTION-VENDOR-MISMATCH",
                    "Product's vendor does not match the contract's vendor",
                )
            if "product_id" in updates and eff_product:
                updates["vendor_id"] = eff_product.vendor_id

        if eff_contract:
            if eff_start < eff_contract.contract_start_date or eff_end > eff_contract.contract_end_date:
                raise BusinessRuleViolation(
                    "SUBSCRIPTION-DATE-OUTSIDE-CONTRACT",
                    f"Subscription dates must fall within the contract date range "
                    f"({eff_contract.contract_start_date} to {eff_contract.contract_end_date})",
                )

    # Validate optional taxonomy fields (p122)
    if "pricing_model" in updates or "license_structure" in updates:
        from app.domains.taxonomy.service import validate_taxonomy_code as _validate_tax
        from app.domains.taxonomy.models import TaxonomyPricingModel, TaxonomyLicenseStructure
        if "pricing_model" in updates and updates["pricing_model"] is not None:
            await _validate_tax(session, TaxonomyPricingModel, updates["pricing_model"], "pricing_model")
        if "license_structure" in updates and updates["license_structure"] is not None:
            await _validate_tax(session, TaxonomyLicenseStructure, updates["license_structure"], "license_structure")

    # p184: pricing-structure branch on the effective (post-update) contract.
    # LUMP_SUM subscriptions are always forced to $0, regardless of what was
    # submitted or whether the subscription just moved onto a LUMP_SUM contract.
    is_lump_sum = (
        eff_contract is not None
        and eff_contract.pricing_structure == ContractPricingStructure.LUMP_SUM
    )
    if is_lump_sum:
        if (
            "annual_cost" in updates
            and updates["annual_cost"] is not None
            and updates["annual_cost"] != Decimal("0")
        ):
            raise BusinessRuleViolation(
                "SUBSCRIPTION-LUMP-SUM-ZERO-COST",
                "Subscriptions under a LUMP_SUM contract must be priced $0 — the "
                "contract's annual value is a single negotiated figure, not derived "
                "from subscription items.",
            )
        updates["annual_cost"] = Decimal("0.00")
        updates["contract_amount"] = Decimal("0.00")
    elif any(k in updates for k in ("annual_cost", "start_date", "end_date", "contract_id")):
        eff_annual_cost = updates.get("annual_cost", sub.annual_cost)
        updates["contract_amount"] = _compute_contract_amount(eff_annual_cost, eff_start, eff_end)

    # Re-compute per_seat_cost if annual_cost, licensed_seats, or pricing_model changed
    new_cost = updates.get("annual_cost", sub.annual_cost)
    new_seats = updates.get("licensed_seats", sub.licensed_seats)
    new_pricing_model = updates.get("pricing_model", sub.pricing_model)
    if "annual_cost" in updates or "licensed_seats" in updates or "pricing_model" in updates:
        updates["per_seat_cost"] = _compute_per_seat_cost(new_cost, new_seats, new_pricing_model)

    sub = await repo.update_subscription(session, sub, updates)
    await invalidate_dashboard(current_user.tenant_id)

    # p184: keep affected contracts' annual_contract_value in sync (ITEMIZED only).
    # If the subscription moved between contracts, both the origin (now short one
    # subscription) and destination contract need recomputing.
    contracts_to_recompute = {sub.contract_id}
    if old["contract_id"] != sub.contract_id:
        contracts_to_recompute.add(old["contract_id"])
    for cid in contracts_to_recompute:
        c = await repo.get_contract_by_id(session, cid)
        if c and c.pricing_structure == ContractPricingStructure.ITEMIZED:
            await _recompute_annual_contract_value(session, c, current_user.tenant_id)

    # Create cost history entry if cost changed to a known value. A cost-history
    # row snapshots a known price at a point in time — clearing a fee back to
    # unknown (new_cost is None) isn't a "cost change" to snapshot.
    if "annual_cost" in updates and old_cost != new_cost and new_cost is not None:
        change_pct = None
        if old_cost and old_cost > 0:
            change_pct = ((new_cost - old_cost) / old_cost * 100).quantize(
                Decimal("0.01")
            )

        # Determine change reason — pricing structure renegotiation takes precedence.
        # Compare against old_pricing_model/old_license_structure captured before the update
        # because sub.pricing_model already reflects the new value at this point.
        pricing_changed = (
            ("pricing_model" in updates and updates["pricing_model"] != old_pricing_model)
            or ("license_structure" in updates and updates["license_structure"] != old_license_structure)
        )
        if pricing_changed:
            change_reason = CostChangeReason.PRICING_MODEL_CHANGE
        elif "licensed_seats" in updates and old_seats != new_seats:
            change_reason = CostChangeReason.SEAT_CHANGE
        else:
            change_reason = CostChangeReason.SCOPE_CHANGE

        # Snapshot the new pricing basis — the subscription has already been updated
        # so sub.pricing_model / sub.license_structure reflect the new values
        history = SubscriptionCostHistory(
            tenant_id=current_user.tenant_id,
            subscription_id=sub.subscription_id,
            period_start=sub.start_date,
            period_end=sub.end_date,
            annual_cost=new_cost,
            currency_code=sub.currency_code,
            change_reason=change_reason,
            change_percentage=change_pct,
            pricing_model=sub.pricing_model,
            license_structure=sub.license_structure,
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
    # Cost, seats, and dates all feed vendor risk scoring inputs — recompute the
    # (post-update) vendor's score. See create_subscription's comment for why.
    if eff_contract is not None:
        await _enqueue_vendor_recompute(current_user.tenant_id, eff_contract.vendor_id)
    return sub


async def delete_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    current_user: CurrentUser,
) -> None:
    sub = await get_subscription(session, subscription_id)
    old = model_to_dict(sub)
    contract = await repo.get_contract_by_id(session, sub.contract_id)
    sub.deleted_at = datetime.now(timezone.utc)
    await session.flush()
    await invalidate_dashboard(current_user.tenant_id)

    # p184: removing a subscription changes the sum its ITEMIZED contract is
    # derived from — recompute so the invariant holds after deletion too.
    if contract and contract.pricing_structure == ContractPricingStructure.ITEMIZED:
        await _recompute_annual_contract_value(session, contract, current_user.tenant_id)

    # sub is already soft-deleted at this point, so the subscription-lookup variant
    # would find nothing — call the direct-vendor-id variant with the contract
    # fetched above (before the delete).
    if contract:
        await _enqueue_vendor_recompute(current_user.tenant_id, contract.vendor_id)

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
        pricing_model=sub.pricing_model,
        license_structure=sub.license_structure,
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


# ─── SubscriptionUserAssignment ─────────────────────────────────────────────


async def _user_assignment_to_read(
    session: AsyncSession, a: SubscriptionUserAssignment
) -> SubscriptionUserAssignmentRead:
    """Build SubscriptionUserAssignmentRead with cross-domain JOIN data."""
    cross = await repo.get_user_assignment_cross_domain_names(session, a.assignment_id)
    return SubscriptionUserAssignmentRead.model_validate(
        {**a.__dict__, "subscription_product_name": cross["subscription_product_name"],
         "business_unit_name": cross["business_unit_name"]}
    )


async def list_user_assignments(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    include_removed: bool = False,
    business_unit_id: UUID | None = None,
    office_location: str | None = None,
) -> tuple[list[SubscriptionUserAssignment], int]:
    """List user assignments for a subscription, optionally filtered by business unit or office location."""
    # Ensure subscription exists
    await get_subscription(session, subscription_id)
    return await repo.list_user_assignments_by_subscription(
        session,
        subscription_id,
        limit=limit,
        offset=offset,
        include_removed=include_removed,
        business_unit_id=business_unit_id,
        office_location=office_location,
    )


async def get_user_assignment(
    session: AsyncSession, assignment_id: UUID
) -> SubscriptionUserAssignment:
    """Get a single user assignment."""
    assignment = await repo.get_user_assignment(session, assignment_id)
    if not assignment:
        raise EntityNotFound("SubscriptionUserAssignment", assignment_id)
    return assignment


async def create_user_assignment(
    session: AsyncSession,
    subscription_id: UUID,
    data: SubscriptionUserAssignmentCreate,
    current_user: CurrentUser,
) -> SubscriptionUserAssignment:
    """Create a new user assignment."""
    # Validate subscription exists
    sub = await get_subscription(session, subscription_id)

    # Validate business unit if provided
    if data.business_unit_id:
        from app.domains.tenants import repository as tenant_repo

        bu = await tenant_repo.get_business_unit_by_id(session, data.business_unit_id)
        if not bu:
            raise EntityNotFound("BusinessUnit", data.business_unit_id)

    assignment_data = data.model_dump()
    assignment_data["tenant_id"] = current_user.tenant_id
    assignment_data["subscription_id"] = subscription_id

    existing = await repo.get_user_assignment_by_key_any(
        session, current_user.tenant_id, subscription_id, data.user_identifier
    )
    if existing is not None:
        if existing.deleted_at is None:
            raise BusinessRuleViolation(
                "DUPLICATE_USER_ASSIGNMENT",
                f"User '{data.user_identifier}' is already assigned to this subscription",
            )
        # Resurrect a previously-removed assignment for this (subscription, user) pair.
        for key, value in assignment_data.items():
            setattr(existing, key, value)
        existing.deleted_at = None
        assignment = await repo.update_user_assignment(session, existing)
    else:
        assignment = SubscriptionUserAssignment(**assignment_data)
        assignment = await repo.create_user_assignment(session, assignment)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="user_assignment.create",
        entity_type="SUBSCRIPTION_USER_ASSIGNMENT",
        entity_id=assignment.assignment_id,
        new_values=model_to_dict(assignment),
    )
    return assignment


async def update_user_assignment(
    session: AsyncSession,
    assignment_id: UUID,
    data: SubscriptionUserAssignmentUpdate,
    current_user: CurrentUser,
) -> SubscriptionUserAssignment:
    """Update a user assignment."""
    assignment = await get_user_assignment(session, assignment_id)
    old = model_to_dict(assignment)

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return assignment

    # Validate business unit if being changed
    if "business_unit_id" in updates and updates["business_unit_id"] is not None:
        from app.domains.tenants import repository as tenant_repo

        bu = await tenant_repo.get_business_unit_by_id(session, updates["business_unit_id"])
        if not bu:
            raise EntityNotFound("BusinessUnit", updates["business_unit_id"])

    for key, value in updates.items():
        setattr(assignment, key, value)

    assignment = await repo.update_user_assignment(session, assignment)
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="user_assignment.update",
        entity_type="SUBSCRIPTION_USER_ASSIGNMENT",
        entity_id=assignment.assignment_id,
        old_values=old,
        new_values=model_to_dict(assignment),
    )
    return assignment


async def delete_user_assignment(
    session: AsyncSession,
    assignment_id: UUID,
    current_user: CurrentUser,
) -> None:
    """Soft-delete a user assignment."""
    assignment = await get_user_assignment(session, assignment_id)
    old = model_to_dict(assignment)
    await repo.delete_user_assignment(session, assignment)
    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="user_assignment.delete",
        entity_type="SUBSCRIPTION_USER_ASSIGNMENT",
        entity_id=assignment.assignment_id,
        old_values=old,
    )


async def get_dormant_users(
    session: AsyncSession,
    subscription_id: UUID,
    days_threshold: int = 90,
) -> list[SubscriptionUserAssignment]:
    """Identify dormant users for a subscription.

    Returns users who haven't accessed the subscription in N days.
    """
    # Ensure subscription exists
    await get_subscription(session, subscription_id)
    return await repo.get_dormant_users(session, subscription_id, days_threshold)


async def get_bu_allocation_matrix(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    commodity_category: str | None = None,
    vendor_name: str | None = None,
    product_category: str | None = None,
) -> list[BUAllocationMatrixRead]:
    """Get the subscription × business unit allocation matrix.

    Shows which BUs are paying for the same subscriptions/products.
    Costs are FX-normalised to the tenant's reporting currency (R-CST-01).
    """
    from app.domains.tenants.service import get_tenant
    tenant = await get_tenant(session, tenant_id)
    reporting_currency = tenant.reporting_currency
    fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)
    return await repo.get_bu_allocation_matrix(
        session, tenant_id,
        fx_map=fx_map,
        reporting_currency=reporting_currency,
        commodity_category=commodity_category,
        vendor_name=vendor_name,
        product_category=product_category,
    )


async def get_office_location_matrix(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    commodity_category: str | None = None,
    vendor_name: str | None = None,
    product_category: str | None = None,
) -> list[OfficeLocationMatrixRead]:
    """Get the subscription × office location allocation matrix.

    Shows which office locations are paying for the same subscriptions/products.
    Costs are FX-normalised to the tenant's reporting currency (R-CST-01).
    """
    from app.domains.tenants.service import get_tenant
    tenant = await get_tenant(session, tenant_id)
    reporting_currency = tenant.reporting_currency
    fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)
    return await repo.get_office_location_matrix(
        session, tenant_id,
        fx_map=fx_map,
        reporting_currency=reporting_currency,
        commodity_category=commodity_category,
        vendor_name=vendor_name,
        product_category=product_category,
    )


async def compute_per_user_metrics(
    session: AsyncSession,
    subscription_id: UUID,
) -> list[dict]:
    """Compute per-user cost attribution for a subscription.

    The formula branches on pricing_model and license_structure because an equal
    cost-per-user split is only economically valid for PER_SEAT + NAMED_USER
    subscriptions where each seat genuinely corresponds to one user's price.

    For ENTERPRISE_WIDE licences, adding users does not increase cost — the split
    would imply cost rises with headcount, which is backwards.
    For TIERED / MODULE_BASED / BUNDLED, cost is not driven by user count at all.

    Returns:
        List of dicts with keys: user_identifier, user_name, allocated_cost,
        usage_share_pct, attribution_method ('EQUAL_SPLIT' or 'NOT_APPLICABLE').
    """
    subscription = await get_subscription(session, subscription_id)

    active_assignments, _ = await repo.list_user_assignments_by_subscription(
        session,
        subscription_id,
        limit=10000,
        include_removed=False,
    )

    if not active_assignments:
        return []

    pricing_model = subscription.pricing_model
    license_structure = subscription.license_structure

    # GAP 2: no fee itemized yet — nothing to attribute per user.
    if subscription.annual_cost is None:
        return [
            {
                "user_identifier": a.user_identifier,
                "user_name": a.user_name,
                "allocated_cost": None,
                "usage_share_pct": None,
                "attribution_method": "NOT_APPLICABLE",
                "attribution_note": "Subscription fee not itemized — cost attribution is not available",
            }
            for a in active_assignments
        ]

    # ENTERPRISE_WIDE: unlimited users — per-user cost attribution is not applicable.
    # Return total cost once (not per-user) with an explicit NOT_APPLICABLE flag.
    if license_structure == "ENTERPRISE_WIDE":
        return [
            {
                "user_identifier": a.user_identifier,
                "user_name": a.user_name,
                "allocated_cost": None,
                "usage_share_pct": None,
                "attribution_method": "NOT_APPLICABLE",
                "attribution_note": (
                    "ENTERPRISE_WIDE licence — unlimited access; "
                    "per-user cost attribution is not meaningful"
                ),
            }
            for a in active_assignments
        ]

    # PER_SEAT + NAMED_USER: each user corresponds to exactly one seat price.
    # Equal split is semantically correct here.
    if pricing_model == "PER_SEAT":
        total_users = len(active_assignments)
        allocated_cost_per_user = subscription.annual_cost / Decimal(total_users)
        usage_share_pct = Decimal("100") / Decimal(total_users)
        return [
            {
                "user_identifier": a.user_identifier,
                "user_name": a.user_name,
                "allocated_cost": float(allocated_cost_per_user),
                "usage_share_pct": float(usage_share_pct),
                "attribution_method": "EQUAL_SPLIT",
                "attribution_note": None,
            }
            for a in active_assignments
        ]

    # TIERED / MODULE_BASED / BUNDLED / other: cost is tier-based or volume-based,
    # not per-user. Return estimates flagged as such — callers must not treat these
    # as actuals.
    total_users = len(active_assignments)
    allocated_cost_per_user = subscription.annual_cost / Decimal(total_users)
    usage_share_pct = Decimal("100") / Decimal(total_users)
    return [
        {
            "user_identifier": a.user_identifier,
            "user_name": a.user_name,
            "allocated_cost": float(allocated_cost_per_user),
            "usage_share_pct": float(usage_share_pct),
            "attribution_method": "ESTIMATED",
            "attribution_note": (
                f"pricing_model={pricing_model or 'unknown'} — equal-split is an estimate "
                "only; actual cost is not driven by user count for this pricing model"
            ),
        }
        for a in active_assignments
    ]


async def get_bu_user_density(
    session: AsyncSession,
    tenant_id: UUID,
    business_unit_id: UUID | None = None,
) -> list[dict]:
    """Get users per subscription per business unit.

    Shows how users are distributed across subscriptions and business units,
    helping identify over-provisioned or under-utilized allocations.

    Args:
        session: Database session
        tenant_id: Tenant ID for filtering
        business_unit_id: Optional BU filter; if None, returns all BUs

    Returns:
        List of dicts with keys:
        - business_unit_id: Business unit UUID
        - business_unit_name: Business unit name
        - subscription_id: Subscription UUID
        - product_name: Product name from subscription
        - user_count: Number of active users assigned
    """
    from sqlalchemy import func, select

    # Build query: group by BU and subscription, count users
    stmt = (
        select(
            SubscriptionUserAssignment.business_unit_id,
            SubscriptionUserAssignment.subscription_id,
            func.count(SubscriptionUserAssignment.assignment_id).label("user_count"),
        )
        .where(
            SubscriptionUserAssignment.tenant_id == tenant_id,
            SubscriptionUserAssignment.deleted_at.is_(None),
            SubscriptionUserAssignment.removed_date.is_(None),
            SubscriptionUserAssignment.business_unit_id.is_not(None),
        )
        .group_by(
            SubscriptionUserAssignment.business_unit_id,
            SubscriptionUserAssignment.subscription_id,
        )
    )

    # Apply optional BU filter
    if business_unit_id is not None:
        stmt = stmt.where(
            SubscriptionUserAssignment.business_unit_id == business_unit_id
        )

    result = await session.execute(stmt)
    rows = result.all()

    # Enrich with BU and product names
    enriched_results = []
    for row in rows:
        # Get subscription to access product_name via hybrid property
        # Get business unit for the name
        from app.domains.business_units import repository as bu_repo

        bu = await bu_repo.get_business_unit(session, row.business_unit_id)
        cross_domain = await repo.get_subscription_cross_domain_names(session, row.subscription_id)

        enriched_results.append(
            {
                "business_unit_id": str(row.business_unit_id),
                "business_unit_name": bu.unit_name if bu else None,
                "subscription_id": str(row.subscription_id),
                "product_name": cross_domain["product_name"],
                "user_count": row.user_count,
            }
        )

    return enriched_results


def generate_confidence_explanation(
    data_source: str,
    confidence_level: str,
    context: dict | None = None,
) -> str:
    """Auto-generate confidence_reason text based on data source and confidence level.

    Args:
        data_source: The source of the data (e.g., VENDOR_REPORT, ESTIMATED)
        confidence_level: The confidence level (HIGH, MEDIUM, LOW, ESTIMATED)
        context: Optional dict with additional context (e.g., method used, sample size)

    Returns:
        A human-readable explanation of the confidence level
    """
    explanations = {
        ("VENDOR_REPORT", "HIGH"): "Data sourced directly from vendor-provided usage reports with verified accuracy.",
        ("VENDOR_REPORT", "MEDIUM"): "Data from vendor reports, but some discrepancies or gaps exist.",
        ("VENDOR_REPORT", "LOW"): "Vendor report data incomplete or known to be unreliable.",
        ("SYSTEM_TRACKED", "HIGH"): "Data tracked automatically by internal monitoring systems with high accuracy.",
        ("SYSTEM_TRACKED", "MEDIUM"): "System-tracked data with some gaps in coverage.",
        ("USER_PROVIDED", "MEDIUM"): "User-reported data subject to human error or incomplete responses.",
        ("USER_PROVIDED", "LOW"): "User-provided estimates with limited verification.",
        ("ESTIMATED", "LOW"): "Estimated based on partial data or extrapolation from limited samples.",
        ("ESTIMATED", "ESTIMATED"): "Projected usage based on historical patterns or benchmarks.",
        ("INFERRED", "LOW"): "Inferred from indirect indicators; requires validation.",
    }

    key = (data_source, confidence_level)
    explanation = explanations.get(key, f"Confidence {confidence_level} based on {data_source} data source.")

    if context:
        if "method" in context:
            explanation += f" Method: {context['method']}."
        if "sample_size" in context:
            explanation += f" Sample size: {context['sample_size']}."
        if "last_updated" in context:
            explanation += f" Last updated: {context['last_updated']}."

    return explanation


# ─── Contract Escalation Terms ────────────────────────────────────────────


async def _escalation_term_to_read(
    term: ContractEscalationTerm, vendor_name: str | None
) -> EscalationTermRead:
    """Build EscalationTermRead — hybrid properties not in __dict__ must be explicit."""
    return EscalationTermRead.model_validate(
        {**term.__dict__,
         "vendor_id": term.vendor_id,
         "contract_reference": term.contract_reference,
         "vendor_name": vendor_name}
    )


async def list_escalation_terms(
    session: AsyncSession,
    contract_id: UUID,
) -> list[ContractEscalationTerm]:
    """List all escalation terms for a contract."""
    # Verify contract exists
    contract = await repo.get_contract_by_id(session, contract_id)
    if not contract:
        raise EntityNotFound("Contract", contract_id)
    return await repo.list_escalation_terms_by_contract(session, contract_id)


async def get_escalation_term(
    session: AsyncSession,
    term_id: UUID,
) -> ContractEscalationTerm:
    term = await repo.get_escalation_term_by_id(session, term_id)
    if not term:
        raise EntityNotFound("ContractEscalationTerm", term_id)
    return term


def _year_ranges_overlap(
    from_a: int, until_a: int | None, from_b: int, until_b: int | None
) -> bool:
    """Check if two year ranges overlap. None until means infinity."""
    # Range A: [from_a, until_a or ∞], Range B: [from_b, until_b or ∞]
    # Overlap if start_a <= end_b AND start_b <= end_a
    end_a = until_a if until_a is not None else float("inf")
    end_b = until_b if until_b is not None else float("inf")
    return from_a <= end_b and from_b <= end_a


async def create_escalation_term(
    session: AsyncSession,
    contract_id: UUID,
    data: EscalationTermCreate,
    current_user: CurrentUser,
) -> ContractEscalationTerm:
    """Create a new escalation term for a contract."""
    contract = await repo.get_contract_by_id(session, contract_id)
    if not contract:
        raise EntityNotFound("Contract", contract_id)

    # M12: check for year range overlap with existing terms
    existing_terms = await repo.list_escalation_terms_by_contract(session, contract_id)
    for existing in existing_terms:
        if _year_ranges_overlap(
            data.applies_from_year,
            data.applies_until_year,
            existing.applies_from_year,
            existing.applies_until_year,
        ):
            raise BusinessRuleViolation(
                "ESCALATION-YEAR-OVERLAP",
                f"New term year range [{data.applies_from_year}"
                f"-{data.applies_until_year or '∞'}] overlaps with existing term "
                f"[{existing.applies_from_year}-{existing.applies_until_year or '∞'}]",
            )

    term = ContractEscalationTerm(
        tenant_id=current_user.tenant_id,
        contract_id=contract_id,
        **data.model_dump(),
    )
    term = await repo.create_escalation_term(session, term)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="escalation_term.create",
        entity_type="CONTRACT_ESCALATION_TERM",
        entity_id=term.escalation_term_id,
        new_values=model_to_dict(term),
    )
    return term


async def update_escalation_term(
    session: AsyncSession,
    contract_id: UUID,
    term_id: UUID,
    data: EscalationTermUpdate,
    current_user: CurrentUser,
) -> ContractEscalationTerm:
    term = await repo.get_escalation_term_by_id(session, term_id)
    if not term:
        raise EntityNotFound("ContractEscalationTerm", term_id)
    if term.contract_id != contract_id:
        raise EntityNotFound("ContractEscalationTerm", term_id)

    old_values = model_to_dict(term)
    update_data = data.model_dump(exclude_unset=True)

    # H3: escalation type requires its corresponding rate field (merge with DB state)
    eff_type = update_data.get("escalation_type", term.escalation_type)
    eff_fixed = update_data.get("fixed_rate_pct", term.fixed_rate_pct)
    eff_cpi = update_data.get("cpi_spread_pct", term.cpi_spread_pct)
    if eff_type == EscalationType.FIXED_PERCENTAGE and eff_fixed is None:
        raise BusinessRuleViolation(
            "ESCALATION-RATE-REQUIRED",
            "fixed_rate_pct is required when escalation_type is FIXED_PERCENTAGE",
        )
    if eff_type == EscalationType.CPI_PLUS and eff_cpi is None:
        raise BusinessRuleViolation(
            "ESCALATION-RATE-REQUIRED",
            "cpi_spread_pct is required when escalation_type is CPI_PLUS",
        )

    # M11: cap must be >= floor (merge with DB state)
    eff_cap = update_data.get("cap_pct", term.cap_pct)
    eff_floor = update_data.get("floor_pct", term.floor_pct)
    if eff_cap is not None and eff_floor is not None and eff_cap < eff_floor:
        raise BusinessRuleViolation(
            "ESCALATION-CAP-FLOOR",
            "cap_pct must be >= floor_pct",
        )

    # M12: year range overlap (merge with DB state, exclude self)
    eff_from = update_data.get("applies_from_year", term.applies_from_year)
    eff_until = update_data.get("applies_until_year", term.applies_until_year)
    if "applies_from_year" in update_data or "applies_until_year" in update_data:
        existing_terms = await repo.list_escalation_terms_by_contract(session, contract_id)
        for existing in existing_terms:
            if existing.escalation_term_id == term_id:
                continue
            if _year_ranges_overlap(eff_from, eff_until, existing.applies_from_year, existing.applies_until_year):
                raise BusinessRuleViolation(
                    "ESCALATION-YEAR-OVERLAP",
                    f"Updated year range [{eff_from}-{eff_until or '∞'}] overlaps with "
                    f"existing term [{existing.applies_from_year}-{existing.applies_until_year or '∞'}]",
                )

    term = await repo.update_escalation_term(session, term, update_data)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="escalation_term.update",
        entity_type="CONTRACT_ESCALATION_TERM",
        entity_id=term.escalation_term_id,
        old_values=old_values,
        new_values=model_to_dict(term),
    )
    return term


async def delete_escalation_term(
    session: AsyncSession,
    contract_id: UUID,
    term_id: UUID,
    current_user: CurrentUser,
) -> None:
    term = await repo.get_escalation_term_by_id(session, term_id)
    if not term:
        raise EntityNotFound("ContractEscalationTerm", term_id)
    if term.contract_id != contract_id:
        raise EntityNotFound("ContractEscalationTerm", term_id)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="escalation_term.delete",
        entity_type="CONTRACT_ESCALATION_TERM",
        entity_id=term.escalation_term_id,
        old_values=model_to_dict(term),
    )
    await repo.delete_escalation_term(session, term)


# ─── Contract Clauses ─────────────────────────────────────────────────────


async def _clause_to_read(
    clause: ContractClause, vendor_name: str | None
) -> ClauseRead:
    """Build ClauseRead — hybrid_property fields not in __dict__ must be explicit."""
    return ClauseRead.model_validate(
        {**clause.__dict__,
         "vendor_id": clause.vendor_id,
         "contract_reference": clause.contract_reference,
         "vendor_name": vendor_name}
    )


async def list_clauses(
    session: AsyncSession,
    contract_id: UUID,
) -> list[ContractClause]:
    """List all clauses for a contract."""
    contract = await repo.get_contract_by_id(session, contract_id)
    if not contract:
        raise EntityNotFound("Contract", contract_id)
    return await repo.list_clauses_by_contract(session, contract_id)


async def get_clause(
    session: AsyncSession,
    clause_id: UUID,
) -> ContractClause:
    clause = await repo.get_clause_by_id(session, clause_id)
    if not clause:
        raise EntityNotFound("ContractClause", clause_id)
    return clause


async def create_clause(
    session: AsyncSession,
    contract_id: UUID,
    data: ClauseCreate,
    current_user: CurrentUser,
) -> ContractClause:
    """Create a new clause for a contract."""
    contract = await repo.get_contract_by_id(session, contract_id)
    if not contract:
        raise EntityNotFound("Contract", contract_id)

    clause = ContractClause(
        tenant_id=current_user.tenant_id,
        contract_id=contract_id,
        **data.model_dump(),
    )
    clause = await repo.create_clause(session, clause)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="clause.create",
        entity_type="CONTRACT_CLAUSE",
        entity_id=clause.clause_id,
        new_values=model_to_dict(clause),
    )
    return clause


async def update_clause(
    session: AsyncSession,
    contract_id: UUID,
    clause_id: UUID,
    data: ClauseUpdate,
    current_user: CurrentUser,
) -> ContractClause:
    clause = await repo.get_clause_by_id(session, clause_id)
    if not clause:
        raise EntityNotFound("ContractClause", clause_id)
    if clause.contract_id != contract_id:
        raise EntityNotFound("ContractClause", clause_id)

    old_values = model_to_dict(clause)
    update_data = data.model_dump(exclude_unset=True)
    clause = await repo.update_clause(session, clause, update_data)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="clause.update",
        entity_type="CONTRACT_CLAUSE",
        entity_id=clause.clause_id,
        old_values=old_values,
        new_values=model_to_dict(clause),
    )
    return clause


async def delete_clause(
    session: AsyncSession,
    contract_id: UUID,
    clause_id: UUID,
    current_user: CurrentUser,
) -> None:
    clause = await repo.get_clause_by_id(session, clause_id)
    if not clause:
        raise EntityNotFound("ContractClause", clause_id)
    if clause.contract_id != contract_id:
        raise EntityNotFound("ContractClause", clause_id)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="clause.delete",
        entity_type="CONTRACT_CLAUSE",
        entity_id=clause.clause_id,
        old_values=model_to_dict(clause),
    )
    await repo.delete_clause(session, clause)


async def get_clause_summary_by_vendor(
    session: AsyncSession,
    vendor_id: UUID,
) -> list[ContractClause]:
    """All clauses across a vendor's contracts."""
    return await repo.get_clauses_by_vendor(session, vendor_id)


async def get_clause_analysis(
    session: AsyncSession,
    clause_type: str,
) -> dict:
    """Analyse how many contracts have or are missing a specific clause type.

    Returns both the contracts WITH the clause (consolidation candidates)
    and contracts MISSING the clause (negotiation priority), per Phase 3 plan.
    """
    missing_contracts = await repo.get_contracts_missing_clause_type(
        session, clause_type
    )
    with_clause_contracts = await repo.get_contracts_with_clause_type(
        session, clause_type
    )

    total_active = len(missing_contracts) + len(with_clause_contracts)

    # Bulk-resolve vendor names via vendor_id FK (hybrid_property removed — cross-domain)
    from app.domains.vendors import repository as vendor_repo  # cross-domain JOIN dependency
    all_vendor_ids = list({c.vendor_id for c in missing_contracts + with_clause_contracts})
    vendor_name_map: dict = {}
    for vid in all_vendor_ids:
        vendor = await vendor_repo.get_vendor_by_id(session, vid)
        vendor_name_map[vid] = vendor.vendor_name if vendor else None

    return {
        "clause_type": clause_type,
        "total_contracts": total_active,
        "contracts_with_clause": len(with_clause_contracts),
        "contracts_missing_clause": len(missing_contracts),
        "missing_contract_ids": [c.contract_id for c in missing_contracts],
        "missing_contracts": [
            {
                "contract_id": str(c.contract_id),
                "contract_reference": c.contract_reference,
                "vendor_name": vendor_name_map.get(c.vendor_id),
                "contract_end_date": c.contract_end_date.isoformat() if c.contract_end_date else None,
            }
            for c in missing_contracts
        ],
        "with_clause_contracts": [
            {
                "contract_id": str(c.contract_id),
                "contract_reference": c.contract_reference,
                "vendor_name": vendor_name_map.get(c.vendor_id),
                "contract_end_date": c.contract_end_date.isoformat() if c.contract_end_date else None,
            }
            for c in with_clause_contracts
        ],
    }


# ─── Subscription Cost Components ─────────────────────────────────────────


async def _cost_component_to_read(
    component: SubscriptionCostComponent,
    vendor_id: "UUID | None",
    product_name: str | None,
    vendor_name: str | None,
) -> CostComponentRead:
    """Build CostComponentRead — cross-domain fields not on ORM must be explicit."""
    return CostComponentRead.model_validate(
        {**component.__dict__,
         "vendor_id": vendor_id,
         "product_name": product_name,
         "vendor_name": vendor_name}
    )


async def list_cost_components(
    session: AsyncSession,
    subscription_id: UUID,
) -> list[SubscriptionCostComponent]:
    """List all cost components for a subscription."""
    sub = await repo.get_subscription_by_id(session, subscription_id)
    if not sub:
        raise EntityNotFound("Subscription", subscription_id)
    return await repo.list_cost_components_by_subscription(session, subscription_id)


async def create_cost_component(
    session: AsyncSession,
    subscription_id: UUID,
    data: CostComponentCreate,
    current_user: CurrentUser,
) -> SubscriptionCostComponent:
    """Create a cost component for a subscription."""
    sub = await repo.get_subscription_by_id(session, subscription_id)
    if not sub:
        raise EntityNotFound("Subscription", subscription_id)

    component = SubscriptionCostComponent(
        tenant_id=current_user.tenant_id,
        subscription_id=subscription_id,
        **data.model_dump(),
    )
    component = await repo.create_cost_component(session, component)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="cost_component.create",
        entity_type="SUBSCRIPTION_COST_COMPONENT",
        entity_id=component.component_id,
        new_values=model_to_dict(component),
    )
    return component


async def update_cost_component(
    session: AsyncSession,
    subscription_id: UUID,
    component_id: UUID,
    data: CostComponentUpdate,
    current_user: CurrentUser,
) -> SubscriptionCostComponent:
    component = await repo.get_cost_component_by_id(session, component_id)
    if not component:
        raise EntityNotFound("SubscriptionCostComponent", component_id)
    if component.subscription_id != subscription_id:
        raise EntityNotFound("SubscriptionCostComponent", component_id)

    old_values = model_to_dict(component)
    update_data = data.model_dump(exclude_unset=True)
    component = await repo.update_cost_component(session, component, update_data)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="cost_component.update",
        entity_type="SUBSCRIPTION_COST_COMPONENT",
        entity_id=component.component_id,
        old_values=old_values,
        new_values=model_to_dict(component),
    )
    return component


async def delete_cost_component(
    session: AsyncSession,
    subscription_id: UUID,
    component_id: UUID,
    current_user: CurrentUser,
) -> None:
    component = await repo.get_cost_component_by_id(session, component_id)
    if not component:
        raise EntityNotFound("SubscriptionCostComponent", component_id)
    if component.subscription_id != subscription_id:
        raise EntityNotFound("SubscriptionCostComponent", component_id)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="cost_component.delete",
        entity_type="SUBSCRIPTION_COST_COMPONENT",
        entity_id=component.component_id,
        old_values=model_to_dict(component),
    )
    await repo.delete_cost_component(session, component)


# ─── SubscriptionDependency (Phase 4a) ─────────────────────────────────────


async def _dependency_to_read(
    session: AsyncSession, dep: SubscriptionDependency
) -> SubscriptionDependencyRead:
    """Build SubscriptionDependencyRead from ORM dependency with cross-domain JOIN data."""
    cross = await repo.get_dependency_cross_domain_names(session, dep.dependency_id)
    return SubscriptionDependencyRead.model_validate(
        {**dep.__dict__,
         "subscription_name": cross["subscription_name"],
         "alternative_subscription_name": cross["alternative_subscription_name"],
         "business_unit_name": cross["business_unit_name"],
         "assessor_name": cross["assessor_name"]}
    )


async def list_subscription_dependencies(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[SubscriptionDependency], int]:
    # Validate subscription exists
    subscription = await repo.get_subscription_by_id(session, subscription_id)
    if not subscription:
        raise EntityNotFound("Subscription", subscription_id)
    return await repo.list_subscription_dependencies(
        session, subscription_id, limit=limit, offset=offset
    )


async def get_subscription_dependency(
    session: AsyncSession,
    dependency_id: UUID,
) -> SubscriptionDependency:
    dependency = await repo.get_subscription_dependency_by_id(session, dependency_id)
    if not dependency:
        raise EntityNotFound("SubscriptionDependency", dependency_id)
    return dependency


async def create_subscription_dependency(
    session: AsyncSession,
    subscription_id: UUID,
    data: SubscriptionDependencyCreate,
    current_user: CurrentUser,
) -> SubscriptionDependency:
    # Validate subscription exists
    await get_subscription(session, subscription_id)

    # L2 taxonomy validation for dependency_type and criticality
    from app.domains.taxonomy.service import validate_taxonomy_code
    from app.domains.taxonomy.models import TaxonomyDependencyType, TaxonomyCriticality
    await validate_taxonomy_code(session, TaxonomyDependencyType, data.dependency_type, "dependency_type")
    await validate_taxonomy_code(session, TaxonomyCriticality, data.criticality, "criticality")

    # Create dependency with subscription_id from path and tenant_id from current user
    dependency_data = data.model_dump()
    dependency_data["subscription_id"] = subscription_id
    dependency_data["tenant_id"] = current_user.tenant_id
    dependency = SubscriptionDependency(**dependency_data)

    dependency = await repo.create_subscription_dependency(session, dependency)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="subscription_dependency.create",
        entity_type="SUBSCRIPTION_DEPENDENCY",
        entity_id=dependency.dependency_id,
        new_values=model_to_dict(dependency),
    )
    await _enqueue_vendor_recompute_for_subscription(
        session, dependency.subscription_id, current_user.tenant_id
    )
    return dependency


async def update_subscription_dependency(
    session: AsyncSession,
    dependency_id: UUID,
    data: SubscriptionDependencyUpdate,
    current_user: CurrentUser,
) -> SubscriptionDependency:
    dependency = await get_subscription_dependency(session, dependency_id)
    old = model_to_dict(dependency)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return dependency

    # L2 taxonomy validation for updated fields
    from app.domains.taxonomy.service import validate_taxonomy_code
    from app.domains.taxonomy.models import TaxonomyDependencyType, TaxonomyCriticality
    if "dependency_type" in updates and updates["dependency_type"] is not None:
        await validate_taxonomy_code(session, TaxonomyDependencyType, updates["dependency_type"], "dependency_type")
    if "criticality" in updates and updates["criticality"] is not None:
        await validate_taxonomy_code(session, TaxonomyCriticality, updates["criticality"], "criticality")

    dependency = await repo.update_subscription_dependency(session, dependency, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="subscription_dependency.update",
        entity_type="SUBSCRIPTION_DEPENDENCY",
        entity_id=dependency.dependency_id,
        old_values=old,
        new_values=model_to_dict(dependency),
    )
    await _enqueue_vendor_recompute_for_subscription(
        session, dependency.subscription_id, current_user.tenant_id
    )
    return dependency


async def delete_subscription_dependency(
    session: AsyncSession,
    dependency_id: UUID,
    current_user: CurrentUser,
) -> None:
    # Load before deleting so we have subscription_id for recompute trigger
    dep = await get_subscription_dependency(session, dependency_id)
    subscription_id = dep.subscription_id
    deleted = await repo.delete_subscription_dependency(session, dependency_id)
    if not deleted:
        raise EntityNotFound("SubscriptionDependency", dependency_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="subscription_dependency.delete",
        entity_type="SUBSCRIPTION_DEPENDENCY",
        entity_id=dependency_id,
    )
    await _enqueue_vendor_recompute_for_subscription(
        session, subscription_id, current_user.tenant_id
    )


# ─── Phase 3 / p184: Recompute trigger helpers ────────────────────────────────

async def _enqueue_vendor_recompute(tenant_id: UUID, vendor_id: UUID) -> None:
    """Fire-and-forget: enqueue recompute_vendor_risk_task for (tenant_id, vendor_id).

    Deterministic _job_id coalesces duplicate pending jobs for the same vendor —
    e.g. creating several subscriptions under the same new vendor in quick
    succession enqueues only one pending recompute, not one per subscription.
    Errors are swallowed — the nightly 02:00 UTC job covers the change anyway.
    """
    try:
        from app.core.config import settings
        from arq.connections import RedisSettings, create_pool
        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            await pool.enqueue_job(
                "recompute_vendor_risk_task", str(tenant_id), str(vendor_id),
                _queue_name="default",
                _job_id=f"vendor_risk_recompute_{tenant_id}_{vendor_id}",
            )
        finally:
            await pool.aclose()
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(
            "Could not enqueue vendor risk recompute (tenant=%s, vendor=%s): %s",
            tenant_id, vendor_id, exc,
        )


async def _enqueue_vendor_recompute_for_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> None:
    """Fire-and-forget: enqueue recompute_vendor_risk_task for a subscription's vendor.

    Looks up vendor_id from subscription → contract, then delegates to
    _enqueue_vendor_recompute. Only finds active (non-deleted) subscriptions —
    callers acting after a soft-delete already have vendor_id in scope and should
    call _enqueue_vendor_recompute directly instead (see delete_subscription).
    """
    from sqlalchemy import text
    row = await session.execute(
        text("""
            SELECT c.vendor_id
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            WHERE s.subscription_id = CAST(:sid AS uuid)
              AND s.deleted_at IS NULL
        """).bindparams(sid=str(subscription_id))
    )
    r = row.mappings().first()
    if r is None:
        return
    await _enqueue_vendor_recompute(tenant_id, r["vendor_id"])


# ─── Phase 9A: Contract Ownership ─────────────────────────────────────────


async def get_contracts_by_owner(
    session: AsyncSession,
    owner_id: UUID,
    *,
    tenant_id: UUID,
) -> list[Contract]:
    """Return all active contracts owned by a specific user."""
    return await repo.list_contracts_by_owner(session, owner_id, tenant_id=tenant_id)


async def get_ownership_directory(
    session: AsyncSession,
    tenant_id: UUID,
) -> dict:
    """Build ownership directory: owner → contracts with full details.

    Returns a dict with 'owner_groups', 'unowned_count', and 'unowned_contracts'
    matching the frontend OwnershipDirectoryRead schema.
    """
    contracts, _ = await repo.list_contracts(session, limit=10000, offset=0)
    active_contracts = [c for c in contracts if c.deleted_at is None]

    # Collect all user IDs that need resolution (primary + backup owners)
    all_user_ids: set[UUID] = set()
    for c in active_contracts:
        if c.internal_owner_id is not None:
            all_user_ids.add(c.internal_owner_id)
        if c.backup_owner_id is not None:
            all_user_ids.add(c.backup_owner_id)

    # Batch-load all relevant users in a single query
    from app.domains.tenants import repository as tenant_repo
    users = await tenant_repo.get_users_by_ids(session, list(all_user_ids))
    user_map = {
        u.user_id: {
            "name": u.full_name,
            "email": u.email,
            "role": u.role.role_name if u.role else None,
        }
        for u in users
    }

    # Batch-resolve vendor names (hybrid_property removed — cross-domain)
    from app.domains.vendors import repository as vendor_repo  # cross-domain JOIN dependency
    all_vendor_ids = list({c.vendor_id for c in active_contracts})
    vendor_name_map: dict = {}
    for vid in all_vendor_ids:
        vendor_obj = await vendor_repo.get_vendor_by_id(session, vid)
        vendor_name_map[vid] = vendor_obj.vendor_name if vendor_obj else None

    def _build_entry(c) -> dict:
        """Build a ContractOwnershipEntry dict for a single contract."""
        owner_info = user_map.get(c.internal_owner_id, {}) if c.internal_owner_id else {}
        backup_info = user_map.get(c.backup_owner_id, {}) if c.backup_owner_id else {}
        return {
            "contract_id": c.contract_id,
            "contract_reference": c.contract_reference,
            "vendor_name": vendor_name_map.get(c.vendor_id) or "Unknown",
            "annual_contract_value": c.annual_contract_value,
            "currency_code": c.currency_code,
            "internal_owner_id": c.internal_owner_id,
            "owner_name": owner_info.get("name"),
            "owner_email": owner_info.get("email"),
            "owner_role": owner_info.get("role"),
            "backup_owner_id": c.backup_owner_id,
            "backup_owner_name": backup_info.get("name"),
            "backup_owner_email": backup_info.get("email"),
            "raci_assignments": [],
        }

    # Group by primary owner
    owner_groups_map: dict[UUID, dict] = {}
    unowned_contracts: list[dict] = []

    # Normalise all contract values to the tenant's reporting currency (Monetary Rule 2).
    # tenant_repo already imported above for user resolution.
    tenant = await tenant_repo.get_tenant_by_id(session, tenant_id)
    reporting_currency: str = tenant.reporting_currency if tenant else "USD"
    fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)

    for c in active_contracts:
        entry = _build_entry(c)
        if c.internal_owner_id is None:
            unowned_contracts.append(entry)
        else:
            oid = c.internal_owner_id
            if oid not in owner_groups_map:
                info = user_map.get(oid, {})
                owner_groups_map[oid] = {
                    "owner_id": oid,
                    "owner_name": info.get("name") or str(oid),
                    "owner_email": info.get("email"),
                    "owner_role": info.get("role"),
                    "contract_count": 0,
                    "total_contract_value": Decimal("0"),
                    "reporting_currency": reporting_currency,
                    "contracts": [],
                }
            owner_groups_map[oid]["contract_count"] += 1
            fx_rate = fx_map.get(c.currency_code, Decimal("1"))
            owner_groups_map[oid]["total_contract_value"] += c.annual_contract_value * fx_rate
            owner_groups_map[oid]["contracts"].append(entry)

    return {
        "reporting_currency": reporting_currency,
        "owner_groups": list(owner_groups_map.values()),
        "unowned_count": len(unowned_contracts),
        "unowned_contracts": unowned_contracts,
    }


async def get_raci_matrix(
    session: AsyncSession,
    tenant_id: UUID,
) -> dict:
    """Return RACI matrix — one row per contract with owner and RACI role."""
    contracts, total = await repo.list_contracts(session, limit=10000, offset=0)
    active_contracts = [c for c in contracts if c.deleted_at is None]

    # Batch-resolve vendor names (hybrid_property removed — cross-domain)
    from app.domains.vendors import repository as vendor_repo  # cross-domain JOIN dependency
    all_vendor_ids = list({c.vendor_id for c in active_contracts})
    vendor_name_map: dict = {}
    for vid in all_vendor_ids:
        vendor_obj = await vendor_repo.get_vendor_by_id(session, vid)
        vendor_name_map[vid] = vendor_obj.vendor_name if vendor_obj else None

    # Batch-resolve backup_owner names (hybrid_property removed — cross-domain)
    backup_owner_ids = list({c.backup_owner_id for c in active_contracts if c.backup_owner_id})
    from app.domains.tenants import repository as tenant_repo
    backup_users = await tenant_repo.get_users_by_ids(session, backup_owner_ids)
    backup_name_map = {u.user_id: u.full_name for u in backup_users}

    entries = []
    for c in active_contracts:
        entries.append({
            "contract_id": c.contract_id,
            "contract_reference": c.contract_reference,
            "vendor_name": vendor_name_map.get(c.vendor_id),
            "annual_contract_value": c.annual_contract_value,
            "owner_id": c.internal_owner_id,
            "owner_name": None,
            "backup_owner_id": c.backup_owner_id,
            "backup_owner_name": backup_name_map.get(c.backup_owner_id) if c.backup_owner_id else None,
            "ownership_role": c.ownership_role.value if c.ownership_role else "RESPONSIBLE",
        })

    # Resolve primary owner names in a single batch query
    owner_ids = list({e["owner_id"] for e in entries if e["owner_id"] is not None})
    users = await tenant_repo.get_users_by_ids(session, owner_ids)
    user_name_map = {u.user_id: u.full_name for u in users}
    for entry in entries:
        if entry["owner_id"] is not None:
            entry["owner_name"] = user_name_map.get(entry["owner_id"], str(entry["owner_id"]))

    return {"entries": entries, "total": len(entries)}


async def get_total_subscription_cost(
    session: AsyncSession,
    contract_id: UUID,
    tenant_id: UUID,
    reporting_currency: str,
) -> Decimal:
    """Return FX-normalised total subscription cost for a contract in reporting_currency."""
    return await repo.get_total_subscription_cost_normalised(
        session, contract_id, tenant_id, reporting_currency
    )


def _fx_convert(
    amount: Decimal,
    currency_code: str,
    fx_map: dict[str, Decimal],
    reporting_currency: str,
) -> Decimal | None:
    """Convert amount from currency_code into reporting_currency using a prefetched fx_map.

    Returns None when currency_code has no FX rate on file and isn't already
    reporting_currency — per R-CST-01, an unconvertible amount must never be silently
    treated as already normalised (rate 1).
    """
    if currency_code == reporting_currency:
        return amount
    rate = fx_map.get(currency_code)
    if rate is None:
        return None
    return amount * rate


def _variance_pct(acv_reporting_currency: Decimal | None, subscribed_annual_cost: Decimal) -> Decimal | None:
    if acv_reporting_currency is None or acv_reporting_currency == 0:
        return None
    return (subscribed_annual_cost - acv_reporting_currency) / acv_reporting_currency * 100


async def get_annual_value_variance(
    session: AsyncSession,
    contract: Contract,
    subscribed_annual_cost: Decimal,
    reporting_currency: str,
    tenant_id: UUID,
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Compare a contract's Annual Value against its subscriptions' summed annual cost.

    Both figures must be in the same currency before they can be compared:
    annual_contract_value is denominated in the contract's own currency_code, while
    subscribed_annual_cost is already FX-normalised to reporting_currency.

    Returns (annual_contract_value_reporting_currency, variance_amount, variance_pct),
    all in reporting_currency. Returns (None, None, None) when the contract's currency
    has no FX rate to reporting_currency.
    """
    fx_map: dict[str, Decimal] = {}
    if contract.currency_code != reporting_currency:
        fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)

    acv_reporting_currency = _fx_convert(
        contract.annual_contract_value, contract.currency_code, fx_map, reporting_currency
    )
    if acv_reporting_currency is None:
        return None, None, None

    variance_amount = subscribed_annual_cost - acv_reporting_currency
    variance_pct = _variance_pct(acv_reporting_currency, subscribed_annual_cost)
    return acv_reporting_currency, variance_amount, variance_pct


async def get_annual_value_variance_pct_bulk(
    session: AsyncSession,
    contracts: list[Contract],
    tenant_id: UUID,
    reporting_currency: str,
) -> dict[UUID, Decimal | None]:
    """Batched variance_pct lookup for the contracts list page (portfolio triage badge).

    One FX-rate fetch plus one grouped subscription-cost query for the whole page,
    rather than N+1 per-contract queries. Contracts with no subscriptions get a
    variance_pct of None (nothing to compare against — not treated as a 0% match).
    """
    if not contracts:
        return {}

    fx_map = await get_fx_rate_map(session, reporting_currency, tenant_id)
    subscribed_costs = await repo.get_total_subscription_cost_normalised_bulk(
        session, [c.contract_id for c in contracts], tenant_id, reporting_currency
    )

    result: dict[UUID, Decimal | None] = {}
    for c in contracts:
        subscribed = subscribed_costs.get(c.contract_id)
        if subscribed is None:
            result[c.contract_id] = None
            continue
        acv_reporting_currency = _fx_convert(c.annual_contract_value, c.currency_code, fx_map, reporting_currency)
        result[c.contract_id] = _variance_pct(acv_reporting_currency, subscribed)
    return result


async def _recompute_annual_contract_value(
    session: AsyncSession,
    contract: Contract,
    tenant_id: UUID,
) -> None:
    """p184: derive an ITEMIZED contract's annual_contract_value as the sum of its
    active subscriptions' contract_amount (each already prorated to its own
    [start_date, end_date] — see _compute_contract_amount), converted into the
    contract's own currency_code. Called after any subscription create/update/delete
    that could change the sum.

    annual_contract_value remains user-overridable via ContractUpdate — a manual edit
    sticks until the next subscription mutation calls this again.
    """
    total = await repo.get_total_contract_amount(
        session, contract.contract_id, contract.currency_code, tenant_id
    )
    if total is None:
        raise BusinessRuleViolation(
            "CONTRACT-VALUE-RECOMPUTE-UNVERIFIABLE",
            "Cannot recompute the contract's annual value: a subscription's currency "
            "has no FX rate on file to convert into the contract's currency "
            f"({contract.currency_code}).",
        )
    contract.annual_contract_value = total
    await session.flush()


async def get_ownership_history(
    session: AsyncSession,
    contract_id: UUID,
    current_user: CurrentUser,
):
    """Return the ownership-change audit trail for a contract."""
    await get_contract(session, contract_id)
    return await repo.get_ownership_history(session, contract_id, current_user.tenant_id)


async def reassign_owner(
    session: AsyncSession,
    contract_id: UUID,
    new_owner_id: UUID,
    reason: str | None,
    current_user: CurrentUser,
    new_backup_owner_id: UUID | None = None,
) -> Contract:
    """Reassign the primary owner of a contract with audit trail.

    new_backup_owner_id is independent of the same-owner guard below — None means
    "leave the existing backup owner unchanged" (PATCH partial-update semantics),
    not "clear it".
    """
    contract = await get_contract(session, contract_id)
    old_owner_id = contract.internal_owner_id
    old_backup_owner_id = contract.backup_owner_id

    # M13: prevent no-op reassignment to current owner
    if new_owner_id == old_owner_id:
        raise BusinessRuleViolation(
            "SAME-OWNER-REASSIGNMENT",
            "New owner is already the current owner",
        )

    # Validate new owner exists
    from app.domains.tenants import repository as tenant_repo
    new_owner = await tenant_repo.get_user_by_id(session, new_owner_id)
    if not new_owner:
        raise EntityNotFound("User (new_owner)", new_owner_id)

    update_fields: dict = {"internal_owner_id": new_owner_id}

    if new_backup_owner_id is not None and new_backup_owner_id != old_backup_owner_id:
        backup_owner = await tenant_repo.get_user_by_id(session, new_backup_owner_id)
        if not backup_owner:
            raise EntityNotFound("User (new_backup_owner)", new_backup_owner_id)
        update_fields["backup_owner_id"] = new_backup_owner_id

    old = model_to_dict(contract)
    contract = await repo.update_contract(session, contract, update_fields)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="contract.owner_reassign",
        entity_type="CONTRACT",
        entity_id=contract_id,
        old_values={**old, "reason": reason},
        new_values={
            "internal_owner_id": str(new_owner_id),
            "previous_owner_id": str(old_owner_id) if old_owner_id else None,
            **(
                {"backup_owner_id": str(new_backup_owner_id)}
                if "backup_owner_id" in update_fields
                else {}
            ),
            "reason": reason,
        },
    )
    return contract
