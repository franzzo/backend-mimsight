"""Service layer for OptimisationScenario and ScenarioAction.

Business logic implemented:
- R-ACC-04: Scenario management permissions (create/edit/delete/approve/clone)
- R-CST-03: Seat reduction savings with volume-discount awareness
- R-CST-04: Vendor consolidation savings
- R-CST-05: Total optimisation opportunity score (delegated to costs engine)
- Status workflow: DRAFT -> UNDER_REVIEW -> APPROVED -> IMPLEMENTED -> ARCHIVED
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import HTTPException

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.permissions import check_scenario_permission
from app.core.security import CurrentUser
from app.domains.approvals import service as approval_service
from app.domains.approvals.schemas import SubmitForApprovalRequest
from app.domains.scenarios import repository as repo
from app.domains.scenarios.tco_service import estimate_scenario_switching_cost
from app.shared.fx import get_fx_rate_map
from app.domains.scenarios.models import OptimisationScenario, ScenarioAction
from app.domains.scenarios.schemas import (
    ScenarioActionCreate,
    ScenarioActionRead,
    ScenarioActionUpdate,
    ScenarioCreate,
    ScenarioDetailRead,
    ScenarioKPISummary,
    ScenarioRead,
    ScenarioSuggestion,
    ScenarioUpdate,
    VendorRiskContext,
)
from app.core.cache import invalidate_dashboard
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import ActionStatus, ApprovalEntityType, ScenarioActionType, ScenarioStatus


# ─── Status Workflow ───────────────────────────────────────────────────────

VALID_TRANSITIONS: dict[ScenarioStatus, set[ScenarioStatus]] = {
    ScenarioStatus.DRAFT: {ScenarioStatus.UNDER_REVIEW},
    ScenarioStatus.UNDER_REVIEW: {ScenarioStatus.APPROVED, ScenarioStatus.DRAFT},
    ScenarioStatus.APPROVED: {ScenarioStatus.IMPLEMENTED},
    ScenarioStatus.IMPLEMENTED: {ScenarioStatus.ARCHIVED},
}

# Statuses that allow action modifications
_EDITABLE_STATUSES = {ScenarioStatus.DRAFT, ScenarioStatus.UNDER_REVIEW}

_DEFAULT_VOLUME_DISCOUNT_IMPACT_FACTOR = Decimal("0.85")


async def _fetch_creator_name(session, created_by: UUID) -> str | None:
    """Fetch a single user's full_name by user_id (cross-domain JOIN dependency)."""
    from sqlalchemy import select
    from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
    row = (await session.execute(
        select(UserAccount.full_name).where(UserAccount.user_id == created_by)
    )).one_or_none()
    return row[0] if row else None


async def _fetch_creator_names(session, created_by_ids: list[UUID]) -> dict:
    """Batch-fetch user full_names by user_id list (cross-domain JOIN dependency)."""
    from sqlalchemy import select
    from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
    rows = (await session.execute(
        select(UserAccount.user_id, UserAccount.full_name)
        .where(UserAccount.user_id.in_(created_by_ids))
    )).all()
    return {row.user_id: row.full_name for row in rows}


def _scenario_orm_to_read(scenario: OptimisationScenario, creator_name: str | None) -> ScenarioRead:
    return ScenarioRead(
        scenario_id=scenario.scenario_id,
        tenant_id=scenario.tenant_id,
        scenario_name=scenario.scenario_name,
        scenario_description=scenario.scenario_description,
        scenario_status=scenario.scenario_status,
        scenario_type=scenario.scenario_type,
        created_by=scenario.created_by,
        created_by_name=creator_name,
        current_annual_cost=scenario.current_annual_cost,
        projected_annual_cost=scenario.projected_annual_cost,
        estimated_annual_savings=scenario.estimated_annual_savings,
        currency_code=scenario.currency_code,
        savings_confidence=scenario.savings_confidence,
        implementation_risk=scenario.implementation_risk,
        implementation_notes=scenario.implementation_notes,
        created_at=scenario.created_at,
        updated_at=scenario.updated_at,
    )


# ─── Helpers ───────────────────────────────────────────────────────────────


def compute_seat_reduction_savings(
    current_seats: int,
    proposed_seats: int,
    per_seat_cost: Decimal,
    volume_discount_factor: Decimal = _DEFAULT_VOLUME_DISCOUNT_IMPACT_FACTOR,
    pricing_model: str | None = None,
) -> tuple[Decimal, bool]:
    """Compute adjusted seat reduction savings (R-CST-03).

    Returns (adjusted_savings, volume_discount_warning).
    The warning flag is True when a seat reduction would likely change
    the volume discount tier.

    MODULE_BASED: returns (0, False) — seat count changes do not directly reduce
    cost on module-based contracts; caller should treat as RENEGOTIATE_PRICE.
    TIERED: applies the standard formula but forces volume_discount_warning=True
    because tier-boundary effects are not modelled.
    """
    if pricing_model == "MODULE_BASED":
        raise BusinessRuleViolation(
            "REDUCE-SEATS-MODULE-BASED",
            "Seat reduction is invalid for MODULE_BASED contracts; use RENEGOTIATE_PRICE instead.",
        )

    seat_diff = current_seats - proposed_seats
    if seat_diff <= 0:
        return Decimal("0"), False

    simple_savings = Decimal(seat_diff) * per_seat_cost
    adjusted_savings = (simple_savings * volume_discount_factor).quantize(
        Decimal("0.01")
    )
    if pricing_model == "TIERED":
        # Tier-boundary effects are not modelled — always warn
        return adjusted_savings, True
    # Flag if reduction is more than 20% of current seats — likely tier change
    volume_discount_warning = seat_diff > (current_seats * Decimal("0.20"))
    return adjusted_savings, volume_discount_warning


async def _recompute_scenario_totals(
    session: AsyncSession,
    scenario: OptimisationScenario,
) -> None:
    """Recompute scenario cost totals from all actions, normalised to reporting_currency.

    Rule 2 (Monetary Values invariant): every sum() over monetary fields must
    normalise to reporting_currency first via FX join.
    """
    from app.domains.tenants.service import get_tenant

    tenant = await get_tenant(session, scenario.tenant_id)
    reporting_currency = tenant.reporting_currency

    current_annual_cost, projected_annual_cost = await repo.get_scenario_normalised_totals(
        session,
        scenario.scenario_id,
        reporting_currency,
        scenario.tenant_id,
    )
    estimated_annual_savings = current_annual_cost - projected_annual_cost

    await repo.update_scenario(session, scenario, {
        "current_annual_cost": current_annual_cost,
        "projected_annual_cost": projected_annual_cost,
        "estimated_annual_savings": estimated_annual_savings,
        "currency_code": reporting_currency,
    })


def _ensure_editable(scenario: OptimisationScenario) -> None:
    """Raise if the scenario is not in an editable status."""
    if scenario.scenario_status not in _EDITABLE_STATUSES:
        raise BusinessRuleViolation(
            "SCENARIO-NOT-EDITABLE",
            f"Scenario in status '{scenario.scenario_status.value}' cannot be modified. "
            f"Only DRAFT or UNDER_REVIEW scenarios allow action changes.",
        )


def _check_scenario_bu_access(
    scenario: OptimisationScenario,
    current_user: CurrentUser,
    bu_ids: list[UUID] | None,
) -> None:
    """Raise 403 if BU-restricted user cannot access this scenario.

    Access granted if: user created the scenario OR scenario has at least one
    action with affected_business_unit_id in the user's BU scope.
    """
    if bu_ids is None:
        return  # unrestricted user
    if scenario.created_by == current_user.user_id:
        return  # creator always has access
    action_bu_ids = {
        a.affected_business_unit_id for a in scenario.actions
        if a.affected_business_unit_id is not None
    }
    if not action_bu_ids or not action_bu_ids.intersection(set(bu_ids)):
        raise HTTPException(
            status_code=403,
            detail="Business-unit scoping restricts access to this scenario",
        )


# ─── Scenario CRUD ─────────────────────────────────────────────────────────


async def create_scenario(
    session: AsyncSession,
    data: ScenarioCreate,
    current_user: CurrentUser,
) -> ScenarioRead:
    check_scenario_permission("create", current_user)

    scenario = OptimisationScenario(
        tenant_id=current_user.tenant_id,
        scenario_name=data.scenario_name,
        scenario_description=data.scenario_description,
        scenario_status=ScenarioStatus.DRAFT,
        scenario_type=data.scenario_type,
        created_by=current_user.user_id,
        current_annual_cost=Decimal("0"),
        projected_annual_cost=Decimal("0"),
        estimated_annual_savings=Decimal("0"),
        savings_confidence=data.savings_confidence,
        implementation_risk=data.implementation_risk,
        implementation_notes=data.implementation_notes,
    )
    scenario = await repo.create_scenario(session, scenario)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario.create",
        entity_type="OPTIMISATION_SCENARIO",
        entity_id=scenario.scenario_id,
        new_values=model_to_dict(scenario),
    )
    creator_name = await _fetch_creator_name(session, scenario.created_by)
    return _scenario_orm_to_read(scenario, creator_name)


async def get_scenario(
    session: AsyncSession, scenario_id: UUID
) -> OptimisationScenario:
    scenario = await repo.get_scenario_by_id(session, scenario_id)
    if not scenario:
        raise EntityNotFound("OptimisationScenario", scenario_id)
    return scenario


async def get_scenario_detail(
    session: AsyncSession,
    scenario_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
    current_user: CurrentUser | None = None,
) -> ScenarioDetailRead:
    """Get scenario detail with BU-filtered actions and all cross-domain names via JOIN."""
    scenario = await get_scenario(session, scenario_id)  # ORM for business-logic guards

    if bu_ids is not None and current_user is not None:
        _check_scenario_bu_access(scenario, current_user, bu_ids)

    creator_name = await _fetch_creator_name(session, scenario.created_by)
    all_actions_orm = scenario.actions  # ORM objects; used for currency_code in FX calc
    all_actions_read = await repo.list_actions_read(session, scenario_id)
    total_action_count = len(all_actions_orm)

    if bu_ids is not None:
        from app.domains.tenants.service import get_tenant

        bu_id_set = set(bu_ids)
        visible_orm = [
            a for a in all_actions_orm
            if a.affected_business_unit_id is None or a.affected_business_unit_id in bu_id_set
        ]
        visible_read = [
            a for a in all_actions_read
            if a.affected_business_unit_id is None or a.affected_business_unit_id in bu_id_set
        ]

        tenant = await get_tenant(session, scenario.tenant_id)
        reporting_currency = tenant.reporting_currency
        fx_map = await get_fx_rate_map(session, reporting_currency, scenario.tenant_id)

        current_cost = sum(
            (a.current_cost * fx_map.get(a.currency_code or reporting_currency, Decimal("1"))
             for a in visible_orm),
            Decimal("0"),
        )
        projected_cost = sum(
            (a.proposed_cost * fx_map.get(a.currency_code or reporting_currency, Decimal("1"))
             for a in visible_orm),
            Decimal("0"),
        )
        savings = current_cost - projected_cost
        totals_scope = "bu_filtered"
        visible_count = len(visible_read)
    else:
        visible_read = all_actions_read
        current_cost = scenario.current_annual_cost
        projected_cost = scenario.projected_annual_cost
        savings = scenario.estimated_annual_savings
        totals_scope = "full"
        visible_count = total_action_count

    # Phase 4b: vendor risk context — batch-load all vendor risk scores then project
    # only the vendors present in this scenario's actions. Single SELECT, no N+1.
    from app.domains.portfolio_insights import repository as pi_repo
    all_risk_scores = await pi_repo.get_vendor_risk_scores(session, scenario.tenant_id)
    risk_by_vendor = {vrs.vendor_id: vrs for vrs in all_risk_scores}
    vendor_ids_in_scenario = {a.vendor_id for a in all_actions_read}
    vendor_risk_context = [
        VendorRiskContext(
            vendor_id=vrs.vendor_id,
            vendor_name=vrs.vendor_name,
            switching_difficulty=vrs.switching_difficulty,
            business_criticality=vrs.business_criticality,
            embeddedness_rollup=vrs.embeddedness_rollup,
            quadrant=vrs.quadrant,
            risk_level=vrs.risk_level,
        )
        for vid in vendor_ids_in_scenario
        if (vrs := risk_by_vendor.get(vid)) is not None
    ]

    sw_cost = await estimate_scenario_switching_cost(
        session, scenario.tenant_id, scenario.actions
    )
    return ScenarioDetailRead(
        scenario_id=scenario.scenario_id,
        tenant_id=scenario.tenant_id,
        scenario_name=scenario.scenario_name,
        scenario_description=scenario.scenario_description,
        scenario_status=scenario.scenario_status,
        scenario_type=scenario.scenario_type,
        created_by=scenario.created_by,
        created_by_name=creator_name,
        current_annual_cost=current_cost,
        projected_annual_cost=projected_cost,
        estimated_annual_savings=savings,
        year1_switching_cost_estimate=sw_cost if sw_cost > 0 else None,
        year1_net_savings_estimate=(savings - sw_cost).quantize(Decimal("0.01")) if sw_cost > 0 else None,
        currency_code=scenario.currency_code,
        savings_confidence=scenario.savings_confidence,
        implementation_risk=scenario.implementation_risk,
        implementation_notes=scenario.implementation_notes,
        created_at=scenario.created_at,
        updated_at=scenario.updated_at,
        actions=visible_read,
        total_action_count=total_action_count,
        visible_action_count=visible_count,
        totals_scope=totals_scope,
        vendor_risk_context=vendor_risk_context,
    )


async def list_scenarios(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    status: str | None = None,
    scenario_type: str | None = None,
    creator_id: UUID | None = None,
    contract_id: UUID | None = None,
    include_archived: bool = False,
    bu_ids: list[UUID] | None = None,
    current_user_id: UUID | None = None,
    sort_by: str | None = None,
    sort_dir: str = "desc",
) -> tuple[list[ScenarioRead], int]:
    scenarios_orm, total = await repo.list_scenarios(
        session,
        limit=limit,
        offset=offset,
        search=search,
        status=status,
        scenario_type=scenario_type,
        creator_id=creator_id,
        contract_id=contract_id,
        include_archived=include_archived,
        bu_ids=bu_ids,
        current_user_id=current_user_id,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    if not scenarios_orm:
        return [], total
    creator_ids = list({s.created_by for s in scenarios_orm})
    name_map = await _fetch_creator_names(session, creator_ids)

    enriched: list[ScenarioRead] = []
    for s in scenarios_orm:
        read = _scenario_orm_to_read(s, name_map.get(s.created_by))
        sw_cost = await estimate_scenario_switching_cost(session, s.tenant_id, s.actions)
        if sw_cost > 0:
            read.year1_switching_cost_estimate = sw_cost
            read.year1_net_savings_estimate = (
                read.estimated_annual_savings - sw_cost
            ).quantize(Decimal("0.01"))
        enriched.append(read)
    return enriched, total


async def update_scenario(
    session: AsyncSession,
    scenario_id: UUID,
    data: ScenarioUpdate,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> ScenarioRead:
    scenario = await get_scenario(session, scenario_id)
    _check_scenario_bu_access(scenario, current_user, bu_ids)
    check_scenario_permission("edit", current_user, scenario.created_by)

    old = model_to_dict(scenario)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        creator_name = await _fetch_creator_name(session, scenario.created_by)
        return _scenario_orm_to_read(scenario, creator_name)

    scenario = await repo.update_scenario(session, scenario, updates)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario.update",
        entity_type="OPTIMISATION_SCENARIO",
        entity_id=scenario.scenario_id,
        old_values=old,
        new_values=model_to_dict(scenario),
    )
    creator_name = await _fetch_creator_name(session, scenario.created_by)
    return _scenario_orm_to_read(scenario, creator_name)


async def delete_scenario(
    session: AsyncSession,
    scenario_id: UUID,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> None:
    scenario = await get_scenario(session, scenario_id)
    _check_scenario_bu_access(scenario, current_user, bu_ids)
    check_scenario_permission("delete", current_user, scenario.created_by)

    old = model_to_dict(scenario)
    await repo.update_scenario(
        session, scenario, {"scenario_status": ScenarioStatus.ARCHIVED}
    )

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario.delete",
        entity_type="OPTIMISATION_SCENARIO",
        entity_id=scenario.scenario_id,
        old_values=old,
    )


async def transition_status(
    session: AsyncSession,
    scenario_id: UUID,
    new_status: ScenarioStatus,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> ScenarioRead:
    scenario = await get_scenario(session, scenario_id)
    _check_scenario_bu_access(scenario, current_user, bu_ids)

    allowed = VALID_TRANSITIONS.get(scenario.scenario_status, set())
    if new_status not in allowed:
        raise BusinessRuleViolation(
            "SCENARIO-INVALID-TRANSITION",
            f"Cannot transition from '{scenario.scenario_status.value}' "
            f"to '{new_status.value}'. "
            f"Valid transitions: {', '.join(s.value for s in allowed) or 'none'}",
        )

    # Only TENANT_ADMIN (or PLATFORM_ADMIN) can approve
    if new_status == ScenarioStatus.APPROVED:
        check_scenario_permission("approve", current_user)
    else:
        # All other transitions require edit permission (R-ACC-04)
        check_scenario_permission("edit", current_user, scenario.created_by)

    old = model_to_dict(scenario)
    scenario = await repo.update_scenario(
        session, scenario, {"scenario_status": new_status}
    )

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario.status_transition",
        entity_type="OPTIMISATION_SCENARIO",
        entity_id=scenario.scenario_id,
        old_values=old,
        new_values=model_to_dict(scenario),
    )
    creator_name = await _fetch_creator_name(session, scenario.created_by)
    return _scenario_orm_to_read(scenario, creator_name)


async def submit_for_review(
    session: AsyncSession,
    scenario_id: UUID,
    current_user: CurrentUser,
    *,
    notes: str | None = None,
    bu_ids: list[UUID] | None = None,
) -> dict:
    """Atomically advance scenario to UNDER_REVIEW and create an approval request.

    Both writes share the same session; the caller commits once. If the approval
    chain lookup fails (APPROVAL-NO-CHAIN), the entire transaction rolls back and
    the scenario status is never changed.
    """
    scenario = await transition_status(
        session, scenario_id, ScenarioStatus.UNDER_REVIEW, current_user, bu_ids=bu_ids
    )
    request = await approval_service.submit_for_approval(
        session,
        SubmitForApprovalRequest(
            entity_type=ApprovalEntityType.SCENARIO,
            entity_id=scenario_id,
            notes=notes,
        ),
        current_user,
    )
    return {
        "scenario_id": scenario.scenario_id,
        "scenario_status": scenario.scenario_status,
        "approval_request_id": request.request_id,
    }


async def clone_scenario(
    session: AsyncSession,
    scenario_id: UUID,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> ScenarioRead:
    check_scenario_permission("clone", current_user)

    original = await get_scenario(session, scenario_id)
    _check_scenario_bu_access(original, current_user, bu_ids)

    cloned = OptimisationScenario(
        tenant_id=current_user.tenant_id,
        scenario_name=f"Copy of {original.scenario_name}"[:255],
        scenario_description=original.scenario_description,
        scenario_status=ScenarioStatus.DRAFT,
        scenario_type=original.scenario_type,
        created_by=current_user.user_id,
        current_annual_cost=original.current_annual_cost,
        projected_annual_cost=original.projected_annual_cost,
        estimated_annual_savings=original.estimated_annual_savings,
        currency_code=original.currency_code,
        savings_confidence=original.savings_confidence,
        implementation_risk=original.implementation_risk,
        implementation_notes=original.implementation_notes,
    )
    cloned = await repo.create_scenario(session, cloned)

    # Deep-clone all actions
    original_actions = await repo.list_actions_for_scenario(
        session, original.scenario_id
    )
    for orig_action in original_actions:
        cloned_action = ScenarioAction(
            tenant_id=current_user.tenant_id,
            scenario_id=cloned.scenario_id,
            action_type=orig_action.action_type,
            subscription_id=orig_action.subscription_id,
            current_cost=orig_action.current_cost,
            proposed_cost=orig_action.proposed_cost,
            savings_amount=orig_action.savings_amount,
            currency_code=orig_action.currency_code,
            current_seats=orig_action.current_seats,
            proposed_seats=orig_action.proposed_seats,
            substitute_product_id=orig_action.substitute_product_id,
            coverage_gap_notes=orig_action.coverage_gap_notes,
            affected_users_count=orig_action.affected_users_count,
            affected_business_unit_id=orig_action.affected_business_unit_id,
            action_notes=orig_action.action_notes,
            target_vendor_id=orig_action.target_vendor_id,
            target_subscription_id=orig_action.target_subscription_id,
            pricing_model=orig_action.pricing_model,
            license_structure=orig_action.license_structure,
            proposed_pricing_model=orig_action.proposed_pricing_model,
            proposed_license_structure=orig_action.proposed_license_structure,
        )
        await repo.create_action(session, cloned_action)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario.clone",
        entity_type="OPTIMISATION_SCENARIO",
        entity_id=cloned.scenario_id,
        new_values={
            "cloned_from": str(original.scenario_id),
            **model_to_dict(cloned),
        },
    )
    creator_name = await _fetch_creator_name(session, cloned.created_by)
    return _scenario_orm_to_read(cloned, creator_name)


# ─── Action CRUD ───────────────────────────────────────────────────────────


async def create_action(
    session: AsyncSession,
    scenario_id: UUID,
    data: ScenarioActionCreate,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> ScenarioActionRead | None:
    scenario = await get_scenario(session, scenario_id)
    _check_scenario_bu_access(scenario, current_user, bu_ids)
    check_scenario_permission("edit", current_user, scenario.created_by)
    _ensure_editable(scenario)

    # Validate subscription FK
    from app.domains.contracts import repository as contract_repo

    sub = await contract_repo.get_subscription_by_id(session, data.subscription_id)
    if not sub:
        raise EntityNotFound("Subscription", data.subscription_id)

    if data.action_type == ScenarioActionType.REDUCE_SEATS:
        if sub.pricing_model == "MODULE_BASED":
            raise BusinessRuleViolation(
                "REDUCE-SEATS-MODULE-BASED",
                "Seat reduction is invalid for MODULE_BASED contracts; use RENEGOTIATE_PRICE instead.",
            )
        if sub.pricing_model not in (None, "PER_SEAT", "TIERED"):
            raise BusinessRuleViolation(
                "REDUCE-SEATS-INVALID-PRICING-MODEL",
                f"REDUCE_SEATS is only valid for PER_SEAT or TIERED contracts, not '{sub.pricing_model}'.",
            )

    # Validate substitute_product_id FK if provided
    if data.substitute_product_id is not None:
        from app.domains.vendors import repository as vendor_repo

        product = await vendor_repo.get_product_by_id(session, data.substitute_product_id)
        if not product:
            raise EntityNotFound("VendorProduct", data.substitute_product_id)

    # Validate CONSOLIDATE_VENDOR target FKs if provided
    if data.target_vendor_id is not None:
        from app.domains.vendors import repository as vendor_repo

        vendor = await vendor_repo.get_vendor_by_id(session, data.target_vendor_id)
        if not vendor:
            raise EntityNotFound("Vendor", data.target_vendor_id)

        # Guard: source and target vendor must differ — comparing by vendor_id (UUID),
        # not vendor_name, so the check is immune to name-drift and duplicate display names.
        if sub.vendor_id == data.target_vendor_id:
            raise BusinessRuleViolation(
                "CONSOLIDATE-VENDOR-SELF-REFERENCE",
                "target_vendor_id must differ from the subscription's own vendor.",
            )

    if data.target_subscription_id is not None:
        target_sub = await contract_repo.get_subscription_by_id(
            session, data.target_subscription_id
        )
        if not target_sub:
            raise EntityNotFound("Subscription", data.target_subscription_id)

        # Verify the target subscription belongs to the declared target vendor
        if data.target_vendor_id is not None:
            if target_sub.vendor_id != data.target_vendor_id:
                raise BusinessRuleViolation(
                    "CONSOLIDATE-VENDOR-SUB-MISMATCH",
                    "target_subscription_id does not belong to target_vendor_id's vendor.",
                )

    savings_amount = data.current_cost - data.proposed_cost

    action = ScenarioAction(
        tenant_id=current_user.tenant_id,
        scenario_id=scenario_id,
        action_type=data.action_type,
        subscription_id=data.subscription_id,
        current_cost=data.current_cost,
        proposed_cost=data.proposed_cost,
        savings_amount=savings_amount,
        currency_code=data.currency_code,
        current_seats=data.current_seats,
        proposed_seats=data.proposed_seats,
        substitute_product_id=data.substitute_product_id,
        coverage_gap_notes=data.coverage_gap_notes,
        affected_users_count=data.affected_users_count,
        affected_business_unit_id=data.affected_business_unit_id,
        action_notes=data.action_notes,
        target_vendor_id=data.target_vendor_id,
        target_subscription_id=data.target_subscription_id,
        pricing_model=sub.pricing_model,
        license_structure=sub.license_structure,
        proposed_pricing_model=data.proposed_pricing_model,
        proposed_license_structure=data.proposed_license_structure,
    )
    action = await repo.create_action(session, action)

    await _recompute_scenario_totals(session, scenario)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario_action.create",
        entity_type="SCENARIO_ACTION",
        entity_id=action.action_id,
        new_values=model_to_dict(action),
    )
    return await repo.get_action_read(session, scenario_id, action.action_id)


async def get_action(
    session: AsyncSession, scenario_id: UUID, action_id: UUID
) -> ScenarioAction:
    action = await repo.get_action_by_id(session, scenario_id, action_id)
    if not action:
        raise EntityNotFound("ScenarioAction", action_id)
    return action


async def get_action_read(
    session: AsyncSession, scenario_id: UUID, action_id: UUID
) -> ScenarioActionRead:
    """Return enriched ScenarioActionRead — use this at all API boundaries."""
    result = await repo.get_action_read(session, scenario_id, action_id)
    if not result:
        raise EntityNotFound("ScenarioAction", action_id)
    return result


async def list_actions(
    session: AsyncSession,
    scenario_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
    current_user: CurrentUser | None = None,
) -> list[ScenarioActionRead]:
    # Ensure scenario exists
    scenario = await get_scenario(session, scenario_id)
    if bu_ids is not None and current_user is not None:
        _check_scenario_bu_access(scenario, current_user, bu_ids)
    return await repo.list_actions_read(session, scenario_id, bu_ids=bu_ids)


async def update_action(
    session: AsyncSession,
    scenario_id: UUID,
    action_id: UUID,
    data: ScenarioActionUpdate,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> ScenarioActionRead | None:
    scenario = await get_scenario(session, scenario_id)
    _check_scenario_bu_access(scenario, current_user, bu_ids)
    check_scenario_permission("edit", current_user, scenario.created_by)
    _ensure_editable(scenario)

    action = await get_action(session, scenario_id, action_id)

    if bu_ids is not None and action.affected_business_unit_id is not None:
        if action.affected_business_unit_id not in bu_ids:
            raise HTTPException(
                status_code=403,
                detail="Business-unit scoping restricts access to this action",
            )

    old = model_to_dict(action)

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return await repo.get_action_read(session, scenario_id, action_id)

    # Enforce CONSOLIDATE_VENDOR invariant: target_vendor_id must remain
    # non-null whenever the effective action type is CONSOLIDATE_VENDOR.
    # This covers two direct-API attack vectors:
    #   1. PATCH { "target_vendor_id": null } on an existing CONSOLIDATE_VENDOR action
    #   2. PATCH { "action_type": "CONSOLIDATE_VENDOR" } on an action whose
    #      target_vendor_id is already null
    effective_action_type = updates.get("action_type", action.action_type)
    effective_target_vendor_id = updates.get("target_vendor_id", action.target_vendor_id)
    if (
        effective_action_type == ScenarioActionType.CONSOLIDATE_VENDOR
        and effective_target_vendor_id is None
    ):
        raise BusinessRuleViolation(
            "CONSOLIDATE-VENDOR-REQUIRES-TARGET",
            "target_vendor_id is required for CONSOLIDATE_VENDOR actions",
        )

    # Validate CONSOLIDATE_VENDOR target FKs if being updated
    if "target_vendor_id" in updates and updates["target_vendor_id"] is not None:
        from app.domains.vendors import repository as vendor_repo

        vendor = await vendor_repo.get_vendor_by_id(session, updates["target_vendor_id"])
        if not vendor:
            raise EntityNotFound("Vendor", updates["target_vendor_id"])

        # Guard: source and target vendor must differ (same UUID comparison as the create path).
        from app.domains.contracts import repository as contract_repo

        source_sub = await contract_repo.get_subscription_by_id(session, action.subscription_id)
        if source_sub and source_sub.vendor_id == updates["target_vendor_id"]:
            raise BusinessRuleViolation(
                "CONSOLIDATE-VENDOR-SELF-REFERENCE",
                "target_vendor_id must differ from the subscription's own vendor.",
            )

    if "target_subscription_id" in updates and updates["target_subscription_id"] is not None:
        from app.domains.contracts import repository as contract_repo

        target_sub = await contract_repo.get_subscription_by_id(
            session, updates["target_subscription_id"]
        )
        if not target_sub:
            raise EntityNotFound("Subscription", updates["target_subscription_id"])

        # Verify the target subscription belongs to the effective target vendor
        # (use the incoming value if being updated, otherwise fall back to the
        # value already on the action).
        effective_vendor_id = updates.get("target_vendor_id", action.target_vendor_id)
        if effective_vendor_id is not None:
            if target_sub.vendor_id != effective_vendor_id:
                raise BusinessRuleViolation(
                    "CONSOLIDATE-VENDOR-SUB-MISMATCH",
                    "target_subscription_id does not belong to target_vendor_id's vendor.",
                )

    # Recompute savings_amount if costs changed
    new_current = updates.get("current_cost", action.current_cost)
    new_proposed = updates.get("proposed_cost", action.proposed_cost)
    if "current_cost" in updates or "proposed_cost" in updates:
        updates["savings_amount"] = new_current - new_proposed

    action = await repo.update_action(session, action, updates)

    await _recompute_scenario_totals(session, scenario)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario_action.update",
        entity_type="SCENARIO_ACTION",
        entity_id=action.action_id,
        old_values=old,
        new_values=model_to_dict(action),
    )
    return await repo.get_action_read(session, scenario_id, action_id)


async def delete_action(
    session: AsyncSession,
    scenario_id: UUID,
    action_id: UUID,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> None:
    scenario = await get_scenario(session, scenario_id)
    _check_scenario_bu_access(scenario, current_user, bu_ids)
    check_scenario_permission("edit", current_user, scenario.created_by)
    _ensure_editable(scenario)

    action = await get_action(session, scenario_id, action_id)

    if bu_ids is not None and action.affected_business_unit_id is not None:
        if action.affected_business_unit_id not in bu_ids:
            raise HTTPException(
                status_code=403,
                detail="Business-unit scoping restricts access to this action",
            )

    old = model_to_dict(action)

    await repo.delete_action(session, action)

    await _recompute_scenario_totals(session, scenario)

    await invalidate_dashboard(current_user.tenant_id)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario_action.delete",
        entity_type="SCENARIO_ACTION",
        entity_id=action_id,
        old_values=old,
    )


# ─── KPI Summary ───────────────────────────────────────────────────────────


async def get_kpi_summary(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    contract_id: UUID | None = None,
    bu_ids: list[UUID] | None = None,
) -> ScenarioKPISummary:
    """Aggregated KPI totals for the scenarios dashboard header cards."""
    from app.domains.tenants.service import get_tenant

    tenant = await get_tenant(session, current_user.tenant_id)
    data = await repo.get_kpi_summary(
        session,
        contract_id=contract_id,
        bu_ids=bu_ids,
        current_user_id=current_user.user_id,
    )
    return ScenarioKPISummary(reporting_currency=tenant.reporting_currency, **data)


# ─── Suggestions ───────────────────────────────────────────────────────────


async def get_suggestions(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[ScenarioSuggestion]:
    """Auto-suggest scenario actions based on engine data.

    Sources:
    - Dormant subscriptions (usage engine) -> CANCEL_SUBSCRIPTION
    - Under-utilised subscriptions (usage engine) -> REDUCE_SEATS
    - CRITICAL/HIGH overlaps (overlap engine) -> CONSOLIDATE_VENDOR
    - High cost-premium subscriptions (cost engine) -> REDUCE_SEATS
    """
    from app.domains.attestations import service as attestation_service
    from app.domains.costs import repository as cost_repo
    from app.domains.overlaps import repository as overlap_repo
    from app.domains.tenants.service import get_configuration
    from app.domains.usage import repository as usage_repo
    from app.shared.enums import DataSource

    config = await get_configuration(session, current_user.tenant_id)
    suggestions: list[ScenarioSuggestion] = []

    # 1. Dormant subscriptions -> suggest cancellation
    dormant_subs = await usage_repo.get_dormant_subscriptions(
        session, config.dormant_threshold_months, bu_ids=bu_ids
    )
    from app.domains.contracts import repository as contract_repo
    dormant_names = await contract_repo.get_subscription_names_batch(
        session, [s.subscription_id for s in dormant_subs]
    )
    for sub in dormant_subs:
        # GAP 2: can't suggest cancellation savings without a known fee.
        if sub.annual_cost is None:
            continue
        _dn = dormant_names.get(sub.subscription_id, {})
        product_name = _dn.get("product_name") or "Unknown"
        vendor_name = _dn.get("vendor_name") or "Unknown"
        _vendor_id = sub.vendor_id
        suggestions.append(ScenarioSuggestion(
            action_type=ScenarioActionType.CANCEL_SUBSCRIPTION,
            subscription_id=sub.subscription_id,
            product_name=product_name,
            vendor_name=vendor_name,
            vendor_id=_vendor_id,
            annual_cost=sub.annual_cost,
            estimated_savings=sub.annual_cost,
            reason=f"No usage recorded in last {config.dormant_threshold_months} months",
        ))

    # 2. Under-utilised subscriptions -> suggest seat reduction
    under_utilised = await usage_repo.get_under_utilised_subscriptions(
        session, config.under_utilised_threshold_pct, bu_ids=bu_ids
    )
    under_names = await contract_repo.get_subscription_names_batch(
        session, [sub.subscription_id for sub, _ in under_utilised]
    )
    for sub, usage_record in under_utilised:
        if not sub.licensed_seats or not sub.per_seat_cost:
            continue
        if sub.pricing_model not in ("PER_SEAT", "TIERED"):
            continue
        _un = under_names.get(sub.subscription_id, {})
        product_name = _un.get("product_name") or "Unknown"
        vendor_name = _un.get("vendor_name") or "Unknown"
        _vendor_id = sub.vendor_id
        actual = sub.actual_users or 0
        adjusted_savings, volume_warning = compute_seat_reduction_savings(
            current_seats=sub.licensed_seats,
            proposed_seats=actual,
            per_seat_cost=sub.per_seat_cost,
            pricing_model=sub.pricing_model,
        )
        excess_seats = sub.licensed_seats - actual

        if sub.pricing_model == "TIERED":
            warning_note = " Tier-boundary effects may increase actual savings beyond the estimate."
        elif volume_warning:
            warning_note = " Volume discount tier may change."
        else:
            warning_note = ""
        reason = (
            f"Utilisation at {usage_record.utilisation_pct}% "
            f"(threshold: {config.under_utilised_threshold_pct}%). "
            f"{excess_seats} excess seats.{warning_note}"
        )
        # Task 2: Enrich reason with attestation context if data source is SELF_REPORTED
        if usage_record.data_source == DataSource.SELF_REPORTED:
            signal = await attestation_service.get_attestation_signal(
                session, sub.subscription_id, current_user
            )
            if signal and signal.get("dominant_criticality"):
                reason += f" User-assessed criticality: {signal['dominant_criticality']}."
        suggestions.append(ScenarioSuggestion(
            action_type=ScenarioActionType.REDUCE_SEATS,
            subscription_id=sub.subscription_id,
            product_name=product_name,
            vendor_name=vendor_name,
            vendor_id=_vendor_id,
            annual_cost=sub.annual_cost,
            estimated_savings=adjusted_savings,
            reason=reason,
            savings_confidence="INDICATIVE" if sub.pricing_model == "TIERED" else None,
        ))

    # 3. CRITICAL/HIGH overlaps -> suggest vendor consolidation
    all_overlaps: list = []
    for severity in ("CRITICAL", "HIGH"):
        overlaps, _total = await overlap_repo.list_overlaps(
            session, severity=severity, limit=100, offset=0
        )
        all_overlaps.extend(overlaps)

    if all_overlaps:
        overlap_vendor_id_map = await contract_repo.get_subscription_vendor_ids_batch(
            session, [ov.subscription_a_id for ov in all_overlaps]
        )
    else:
        overlap_vendor_id_map = {}

    for ov in all_overlaps:
        estimated_savings = ov.potential_savings_low or Decimal("0")
        suggestions.append(ScenarioSuggestion(
            action_type=ScenarioActionType.CONSOLIDATE_VENDOR,
            subscription_id=ov.subscription_a_id,
            product_name=f"Overlap pair ({ov.overlap_severity})",
            vendor_name=f"Score: {ov.composite_overlap_score}%",
            vendor_id=overlap_vendor_id_map.get(ov.subscription_a_id),
            annual_cost=ov.combined_annual_cost or Decimal("0"),
            estimated_savings=estimated_savings,
            reason=(
                f"{ov.overlap_severity} overlap "
                f"(score: {ov.composite_overlap_score}%)"
            ),
            coverage_gap_risk=(
                f"Commodity: {ov.commodity_overlap_pct}%, "
                f"Market: {ov.market_overlap_pct}%, "
                f"Datatype: {ov.datatype_overlap_pct}%"
            ),
            target_vendor_id=None,
            target_vendor_name=None,
        ))

    # 4. High cost-premium subscriptions -> suggest seat reduction
    seat_subs = await cost_repo.get_subscriptions_with_seat_data(session, bu_ids=bu_ids)
    seat_names = await contract_repo.get_subscription_names_batch(
        session, [s.subscription_id for s in seat_subs]
    )
    for sub in seat_subs:
        if not sub.actual_users or sub.actual_users <= 0:
            continue
        if sub.pricing_model not in ("PER_SEAT", "TIERED"):
            continue
        # get_subscriptions_with_seat_data() already filters annual_cost IS NOT NULL —
        # this narrows the type for the divisions below.
        if sub.annual_cost is None:
            continue
        cost_per_active = (sub.annual_cost / Decimal(sub.actual_users)).quantize(
            Decimal("0.01")
        )
        cost_per_licensed = (sub.annual_cost / Decimal(sub.licensed_seats)).quantize(
            Decimal("0.01")
        )
        if cost_per_licensed > 0:
            premium_pct = (
                ((cost_per_active / cost_per_licensed) - 1) * 100
            ).quantize(Decimal("0.01"))
        else:
            continue

        if premium_pct <= 50:
            continue

        _sn = seat_names.get(sub.subscription_id, {})
        product_name = _sn.get("product_name") or "Unknown"
        vendor_name = _sn.get("vendor_name") or "Unknown"
        _vendor_id = sub.vendor_id
        excess_seats = sub.licensed_seats - sub.actual_users
        adjusted_savings, volume_warning = compute_seat_reduction_savings(
            current_seats=sub.licensed_seats,
            proposed_seats=sub.actual_users,
            per_seat_cost=cost_per_licensed,
            pricing_model=sub.pricing_model,
        )

        if sub.pricing_model == "TIERED":
            warning_note = " Tier-boundary effects may increase actual savings beyond the estimate."
        elif volume_warning:
            warning_note = " Volume discount tier may change."
        else:
            warning_note = ""
        suggestions.append(ScenarioSuggestion(
            action_type=ScenarioActionType.REDUCE_SEATS,
            subscription_id=sub.subscription_id,
            product_name=product_name,
            vendor_name=vendor_name,
            vendor_id=_vendor_id,
            annual_cost=sub.annual_cost,
            estimated_savings=adjusted_savings,
            reason=f"Cost premium at {premium_pct}% (active vs licensed seat cost).{warning_note}",
            savings_confidence="INDICATIVE" if sub.pricing_model == "TIERED" else None,
        ))

    # ─── Source 5: Attestation Cancel Signals ────────────────────────────────
    # Query attestation responses where users overwhelmingly recommend cancellation.
    # This captures cases where usage data alone might not flag a problem
    # (e.g., subscription is used monthly but everyone says "NOT_NEEDED").
    attestation_cancel_signals = await attestation_service.get_cancel_signals(
        session, current_user, bu_ids
    )
    for cancel_sig in attestation_cancel_signals:
        suggestions.append(ScenarioSuggestion(
            subscription_id=cancel_sig.subscription_id,
            action_type=ScenarioActionType.CANCEL_SUBSCRIPTION,
            product_name=cancel_sig.product_name or "Unknown",
            vendor_name=cancel_sig.vendor_name or "Unknown",
            vendor_id=cancel_sig.vendor_id,
            annual_cost=cancel_sig.annual_cost or Decimal("0"),
            estimated_savings=cancel_sig.annual_cost or Decimal("0"),  # full cost savings if cancelled
            reason=(
                f"Attestation signal: {cancel_sig.cancel_count}/{cancel_sig.total_responses} "
                f"users recommend cancellation. "
                f"Dominant criticality: {cancel_sig.dominant_criticality}"
            ),
        ))

    # Deduplicate: if same subscription+action_type appears more than once,
    # keep the entry with the higher estimated_savings (BUG 4 fix).
    seen: dict[tuple[UUID, ScenarioActionType], int] = {}
    deduped: list[ScenarioSuggestion] = []
    for s in suggestions:
        key = (s.subscription_id, s.action_type)
        if key in seen:
            idx = seen[key]
            if s.estimated_savings > deduped[idx].estimated_savings:
                deduped[idx] = s
        else:
            seen[key] = len(deduped)
            deduped.append(s)

    # Batch-fetch license_structure for CONSOLIDATE_VENDOR suggestions so the
    # enrichment loop below can append exit-complexity notes without per-row queries.
    consolidate_sub_ids = [
        s.subscription_id
        for s in deduped
        if s.action_type == ScenarioActionType.CONSOLIDATE_VENDOR
    ]
    sub_license_map: dict = {}
    if consolidate_sub_ids:
        sub_license_map = await contract_repo.get_subscription_license_structures_batch(
            session, consolidate_sub_ids
        )

    # Phase 4b: enrich suggestions with vendor risk context — switching_difficulty
    # and business_criticality surface as coverage_gap_risk warnings so procurement
    # managers see exit risk alongside savings opportunity.
    from app.domains.portfolio_insights import repository as pi_repo
    all_risk_scores = await pi_repo.get_vendor_risk_scores(session, current_user.tenant_id)
    risk_by_vendor = {vrs.vendor_id: vrs for vrs in all_risk_scores}

    enriched: list[ScenarioSuggestion] = []
    for s in deduped:
        risk_notes: list[str] = []

        if s.vendor_id is not None and s.vendor_id in risk_by_vendor:
            vrs = risk_by_vendor[s.vendor_id]
            if vrs.quadrant == "STRATEGIC_LOCKIN":
                risk_notes.append(
                    f"Strategic lock-in — switching difficulty {vrs.switching_difficulty:.0f}/100"
                )
            elif vrs.switching_difficulty >= Decimal("75"):
                risk_notes.append(
                    f"Very high switching difficulty ({vrs.switching_difficulty:.0f}/100)"
                )
            elif vrs.switching_difficulty >= Decimal("50"):
                risk_notes.append(
                    f"High switching difficulty ({vrs.switching_difficulty:.0f}/100)"
                )
            if vrs.business_criticality >= Decimal("75"):
                risk_notes.append(
                    f"business criticality {vrs.business_criticality:.0f}/100"
                )

        if s.action_type == ScenarioActionType.CONSOLIDATE_VENDOR:
            ls = sub_license_map.get(s.subscription_id)
            if ls == "REDISTRIBUTION_LICENSE":
                risk_notes.append(
                    "Redistribution license — exit requires renegotiation of data redistribution rights"
                )
            elif ls == "MACHINE_READABLE_LICENSE":
                risk_notes.append(
                    "Machine-readable license — exit may require audit of derived data pipelines"
                )
            elif ls == "ENTERPRISE_WIDE":
                risk_notes.append(
                    "Enterprise-wide license — consolidation may trigger volume renegotiation"
                )

        if risk_notes:
            existing = s.coverage_gap_risk or ""
            sep = " | " if existing else ""
            enriched.append(s.model_copy(update={
                "coverage_gap_risk": existing + sep + "; ".join(risk_notes)
            }))
        else:
            enriched.append(s)

    # Sort: STRATEGIC_LOCKIN first, then highest switching_difficulty, then highest savings.
    # Vendors with no risk score sort last within their savings tier.
    def _risk_sort_key(s: ScenarioSuggestion) -> tuple:
        if s.vendor_id and s.vendor_id in risk_by_vendor:
            vrs = risk_by_vendor[s.vendor_id]
            lockin_rank = 0 if vrs.quadrant == "STRATEGIC_LOCKIN" else 1
            return (lockin_rank, -vrs.switching_difficulty, -s.estimated_savings)
        return (2, Decimal("0"), -s.estimated_savings)

    return sorted(enriched, key=_risk_sort_key)


# ─── Opportunity Score (R-CST-05) ─────────────────────────────────────────


async def get_opportunity_score(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    bu_ids: list[UUID] | None = None,
):
    """Delegate to the existing cost engine's optimisation opportunity endpoint."""
    from app.domains.costs.service import get_optimisation_opportunity

    return await get_optimisation_opportunity(session, current_user)


# ─── Phase 9A: Savings Verification (ROI Tracking) ─────────────────────────


async def record_actual_savings(
    session: AsyncSession,
    scenario_id: UUID,
    action_id: UUID,
    data,  # ActualSavingsUpdate schema
    current_user: CurrentUser,
) -> None:
    """Record post-implementation actual savings for a scenario action."""
    action = await get_action(session, scenario_id, action_id)
    old = model_to_dict(action)

    updates = {
        "actual_savings": data.actual_savings,
        "action_status": data.action_status,
        "variance_notes": data.variance_notes,
    }
    if data.implemented_date is not None:
        updates["implemented_date"] = data.implemented_date
    if data.implemented_by is not None:
        updates["implemented_by"] = data.implemented_by

    await repo.update_action(session, action, updates)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="scenario_action.actual_savings_recorded",
        entity_type="SCENARIO_ACTION",
        entity_id=action_id,
        old_values=old,
        new_values={
            "actual_savings": str(data.actual_savings),
            "action_status": data.action_status.value,
        },
    )


async def get_roi_dashboard(
    session: AsyncSession,
    current_user: CurrentUser,
) -> dict:
    """Estimated vs. actual savings across all implemented scenario actions for a tenant."""
    from app.domains.tenants.service import get_configuration as get_tenant_config
    from sqlalchemy import select
    from collections import defaultdict
    from datetime import date, datetime

    # Fetch all non-deleted scenarios for funnel/counts/actions-needed
    all_scenarios_result = await session.execute(
        select(OptimisationScenario)
        .where(
            OptimisationScenario.tenant_id == current_user.tenant_id,
            OptimisationScenario.deleted_at.is_(None),
        )
    )
    all_scenarios = all_scenarios_result.scalars().all()

    # Fetch all non-deleted actions joined to non-deleted scenarios
    result = await session.execute(
        select(ScenarioAction, OptimisationScenario)
        .join(OptimisationScenario, ScenarioAction.scenario_id == OptimisationScenario.scenario_id)
        .where(
            OptimisationScenario.tenant_id == current_user.tenant_id,
            ScenarioAction.deleted_at.is_(None),
            OptimisationScenario.deleted_at.is_(None),
        )
    )
    rows = result.all()

    # Verify all actions are in reporting currency (Rule 4 contract)
    tenant_config = await get_tenant_config(session, current_user.tenant_id)
    reporting_currency = tenant_config.tenant.reporting_currency
    currencies = {action.currency_code for action, _ in rows if action.currency_code is not None}
    if currencies and currencies != {reporting_currency}:
        raise ValueError(
            f"ROI aggregation currency mismatch: expected {reporting_currency}, "
            f"found {currencies}. ScenarioAction monetary fields must be in "
            f"reporting_currency per Rule 4."
        )

    total_estimated = Decimal("0")
    total_actual = Decimal("0")
    actions_completed_count = 0
    implemented_scenario_ids: set = set()

    # Keyed by (YYYY-MM) month string for savings_by_month
    month_estimated: dict = defaultdict(lambda: Decimal("0"))
    month_actual: dict = defaultdict(lambda: Decimal("0"))
    last_actual_month: str | None = None

    # Keyed by scenario_id for top_performing_scenarios
    scenario_data: dict = defaultdict(lambda: {
        "scenario_id": None,
        "scenario_name": "",
        "estimated_annual_savings": Decimal("0"),
        "actual_savings_total": Decimal("0"),
        "actions_implemented": 0,
        "actions_total": 0,
    })

    # Realised savings grouped by scenario_type
    realised_by_scenario_type: dict = defaultdict(lambda: Decimal("0"))

    # Set of scenario_ids that have at least one action
    scenario_ids_with_actions: set = set()

    high_variance_entries = []

    for action, scenario in rows:
        estimated = action.savings_amount or Decimal("0")
        actual = action.actual_savings
        action_type_str = action.action_type.value if hasattr(action.action_type, "value") else str(action.action_type)
        sid = str(scenario.scenario_id)
        stype = scenario.scenario_type.value if hasattr(scenario.scenario_type, "value") else str(scenario.scenario_type)

        scenario_ids_with_actions.add(sid)

        # Per-scenario totals (all actions, regardless of status)
        scenario_data[sid]["scenario_id"] = scenario.scenario_id
        scenario_data[sid]["scenario_name"] = scenario.scenario_name
        scenario_data[sid]["estimated_annual_savings"] += estimated
        scenario_data[sid]["actions_total"] += 1

        if action.action_status == ActionStatus.COMPLETED:
            actions_completed_count += 1
            implemented_scenario_ids.add(sid)
            total_estimated += estimated
            if actual is not None:
                total_actual += actual
                scenario_data[sid]["actual_savings_total"] += actual
                realised_by_scenario_type[stype] += actual

            scenario_data[sid]["actions_implemented"] += 1

            # Savings by month — group by implemented_date month
            if action.implemented_date is not None:
                month_key = action.implemented_date.strftime("%Y-%m")
                month_estimated[month_key] += estimated
                if actual is not None:
                    month_actual[month_key] += actual
                if last_actual_month is None or month_key > last_actual_month:
                    last_actual_month = month_key

            # Compute variance for high-variance detection
            if actual is not None:
                variance = actual - estimated
                if estimated != 0:
                    variance_pct = ((variance / estimated) * 100).quantize(Decimal("0.01"))
                    if abs(variance_pct) >= Decimal("20"):
                        high_variance_entries.append({
                            "action_id": action.action_id,
                            "scenario_id": scenario.scenario_id,
                            "scenario_name": scenario.scenario_name,
                            "action_type": action_type_str,
                            "product_name": action.product_name,
                            "estimated_savings": estimated,
                            "actual_savings": actual,
                            "variance": variance,
                            "variance_pct": variance_pct,
                            "variance_notes": action.variance_notes,
                        })

    # Overall variance
    total_variance = total_actual - total_estimated
    overall_variance_pct = None
    if total_estimated != 0:
        overall_variance_pct = ((total_variance / total_estimated) * 100).quantize(Decimal("0.01"))

    # Forecast accuracy = total_actual / total_estimated * 100
    forecast_accuracy_pct = None
    if total_estimated != 0:
        forecast_accuracy_pct = ((total_actual / total_estimated) * 100).quantize(Decimal("0.01"))

    # Build savings_by_month over a continuous 15-month window so the chart always
    # has a meaningful x-axis spread regardless of how many completed actions exist.
    # Window: 12 months back from today  →  today  →  2 future projection months.
    # Months with no completed-action data stay at Decimal("0") via the defaultdict.
    today_date = date.today()

    def _iter_months(start_year: int, start_month: int, end_year: int, end_month: int):
        y, m = start_year, start_month
        while (y, m) <= (end_year, end_month):
            yield f"{y}-{m:02d}"
            m += 1
            if m > 12:
                m, y = 1, y + 1

    # Window start: 12 months back (or earliest data month, whichever is earlier)
    w_start_month = today_date.month - 11
    w_start_year = today_date.year
    if w_start_month <= 0:
        w_start_month += 12
        w_start_year -= 1
    data_months = list(month_estimated.keys()) + list(month_actual.keys())
    if data_months:
        earliest = min(data_months)
        ey, em = int(earliest[:4]), int(earliest[5:])
        if (ey, em) < (w_start_year, w_start_month):
            w_start_year, w_start_month = ey, em

    # Window end: today + 2 future projection months
    w_end_month = today_date.month + 2
    w_end_year = today_date.year
    if w_end_month > 12:
        w_end_month -= 12
        w_end_year += 1

    # Distribute APPROVED / UNDER_REVIEW estimated savings into future projection months.
    # Each such scenario contributes (estimated_annual_savings / 12) per future month,
    # spread evenly across the 2 projection months beyond today.
    future_months = list(_iter_months(
        today_date.year, today_date.month + 1 if today_date.month < 12 else 1,
        w_end_year, w_end_month,
    ))
    if future_months:
        pipeline_monthly: Decimal = Decimal("0")
        for scenario in all_scenarios:
            status = scenario.scenario_status.value if hasattr(scenario.scenario_status, "value") else str(scenario.scenario_status)
            if status in ("APPROVED", "UNDER_REVIEW") and scenario.deleted_at is None:
                pipeline_monthly += (scenario.estimated_annual_savings or Decimal("0")) / Decimal("12")
        for fm in future_months:
            month_estimated[fm] += pipeline_monthly

    current_month_str = f"{today_date.year}-{today_date.month:02d}"
    sorted_months = list(_iter_months(w_start_year, w_start_month, w_end_year, w_end_month))

    savings_by_month = []
    cumulative_estimated = Decimal("0")
    cumulative_actual = Decimal("0")
    for month in sorted_months:
        is_projection = month > (last_actual_month or current_month_str)
        cumulative_estimated += month_estimated[month]
        cumulative_actual += month_actual[month]
        savings_by_month.append({
            "month": month,
            "estimated_savings": month_estimated[month],
            "actual_savings": month_actual[month],
            "cumulative_estimated": cumulative_estimated,
            "cumulative_actual": cumulative_actual,
            "is_projection": is_projection,
        })

    # Top performing scenarios — sort by actual_savings_total desc, take top 10
    top_performing_scenarios = sorted(
        scenario_data.values(),
        key=lambda s: s["actual_savings_total"],
        reverse=True,
    )[:10]

    # High variance entries — sort by abs(variance_pct) desc
    high_variance_entries.sort(key=lambda e: abs(e["variance_pct"]), reverse=True)

    # ─── Pipeline Funnel ──────────────────────────────────────────────────────
    SCENARIO_TYPE_LABELS: dict[str, str] = {
        "SEAT_REDUCTION": "Seat Reduction",
        "VENDOR_CONSOLIDATION": "Vendor Consolidation",
        "CONTRACT_RENEGOTIATION": "Contract Renegotiation",
        "PRODUCT_SUBSTITUTION": "Product Substitution",
        "LICENSE_DOWNGRADE": "License Downgrade",
        "MIXED": "Mixed",
    }

    identified_amount = Decimal("0")
    identified_count = 0
    modelled_amount = Decimal("0")
    modelled_count = 0
    under_review_amount = Decimal("0")
    under_review_count = 0
    approved_amount = Decimal("0")
    approved_count = 0
    active_count = 0
    actions_needed = []

    for scenario in all_scenarios:
        status = scenario.scenario_status.value if hasattr(scenario.scenario_status, "value") else str(scenario.scenario_status)
        if status == "ARCHIVED":
            continue
        active_count += 1
        est = scenario.estimated_annual_savings or Decimal("0")
        identified_amount += est
        identified_count += 1

        sid = str(scenario.scenario_id)
        if sid in scenario_ids_with_actions:
            modelled_amount += est
            modelled_count += 1

        if status == "UNDER_REVIEW":
            under_review_amount += est
            under_review_count += 1
            actions_needed.append({
                "scenario_id": scenario.scenario_id,
                "scenario_name": scenario.scenario_name,
                "scenario_status": status,
                "estimated_annual_savings": est,
                "prompt": "Pending stakeholder review — assign approver",
            })
        elif status == "APPROVED":
            approved_amount += est
            approved_count += 1
            actions_needed.append({
                "scenario_id": scenario.scenario_id,
                "scenario_name": scenario.scenario_name,
                "scenario_status": status,
                "estimated_annual_savings": est,
                "prompt": "Approved — schedule implementation",
            })

    pipeline_funnel = [
        {"stage": "identified",   "label": "Identified",   "amount": identified_amount,   "count": identified_count},
        {"stage": "modelled",     "label": "Modelled",     "amount": modelled_amount,     "count": modelled_count},
        {"stage": "under_review", "label": "Under review", "amount": under_review_amount, "count": under_review_count},
        {"stage": "approved",     "label": "Approved",     "amount": approved_amount,     "count": approved_count},
        {"stage": "realised",     "label": "Realised",     "amount": total_actual,        "count": len(implemented_scenario_ids)},
    ]

    # ─── Savings Goal Progress ─────────────────────────────────────────────────
    savings_goal_target = identified_amount  # goal = full identified opportunity
    savings_goal_pct = None
    if savings_goal_target != 0:
        savings_goal_pct = ((total_actual / savings_goal_target) * 100).quantize(Decimal("0.01"))

    # ─── Realised by Type ─────────────────────────────────────────────────────
    realised_by_type = [
        {
            "scenario_type": stype,
            "label": SCENARIO_TYPE_LABELS.get(stype, stype.replace("_", " ").title()),
            "amount": amount,
        }
        for stype, amount in sorted(realised_by_scenario_type.items(), key=lambda x: x[1], reverse=True)
    ]

    # ─── Quarterly Projection ─────────────────────────────────────────────────
    today = date.today()

    def _quarter_label(year: int, q: int) -> str:
        return f"Q{q} {year}"

    def _current_quarter(month: int) -> int:
        return (month - 1) // 3 + 1

    cq = _current_quarter(today.month)
    quarters: list[str] = []
    y, q = today.year, cq
    for _ in range(4):
        quarters.append(_quarter_label(y, q))
        q += 1
        if q > 4:
            q = 1
            y += 1

    quarterly_by_key: dict = {k: {"estimated_savings": Decimal("0"), "scenario_count": 0} for k in quarters}
    pipeline_scenarios = [
        s for s in all_scenarios
        if (s.scenario_status.value if hasattr(s.scenario_status, "value") else str(s.scenario_status))
        in ("APPROVED", "UNDER_REVIEW")
        and s.deleted_at is None
    ]
    for i, scenario in enumerate(pipeline_scenarios):
        est = scenario.estimated_annual_savings or Decimal("0")
        q_key = quarters[i % 4]
        quarterly_by_key[q_key]["estimated_savings"] += est / Decimal("4")
        quarterly_by_key[q_key]["scenario_count"] += 1

    quarterly_projection = [
        {
            "quarter": q_key,
            "estimated_savings": quarterly_by_key[q_key]["estimated_savings"],
            "scenario_count": quarterly_by_key[q_key]["scenario_count"],
        }
        for q_key in quarters
    ]

    return {
        "reporting_currency": reporting_currency,
        "total_estimated_savings": total_estimated,
        "total_actual_savings": total_actual,
        "overall_variance_pct": overall_variance_pct,
        "forecast_accuracy_pct": forecast_accuracy_pct,
        "scenarios_implemented_count": len(implemented_scenario_ids),
        "active_scenarios_count": active_count,
        "total_scenarios_count": len(all_scenarios),
        "actions_completed_count": actions_completed_count,
        "savings_by_month": savings_by_month,
        "top_performing_scenarios": top_performing_scenarios,
        "high_variance_entries": high_variance_entries,
        "pipeline_funnel": pipeline_funnel,
        "savings_goal_target": savings_goal_target,
        "savings_goal_pct": savings_goal_pct,
        "realised_by_type": realised_by_type,
        "quarterly_projection": quarterly_projection,
        "actions_needed": actions_needed,
        "pending_approval_total": approved_amount,
    }


async def get_savings_variance_report(
    session: AsyncSession,
    scenario_id: UUID,
    current_user: CurrentUser,
) -> dict:
    """Per-action savings variance report for a specific scenario."""
    from app.domains.tenants.service import get_configuration as get_tenant_config

    scenario = await get_scenario(session, scenario_id)
    tenant_config = await get_tenant_config(session, current_user.tenant_id)
    reporting_currency = tenant_config.tenant.reporting_currency

    actions_summary = []
    total_estimated = Decimal("0")
    total_actual = Decimal("0")
    has_actual = False

    for action in scenario.actions:
        estimated = action.savings_amount or Decimal("0")
        actual = action.actual_savings

        total_estimated += estimated
        if actual is not None:
            total_actual += actual
            has_actual = True

        variance = (actual - estimated) if actual is not None else None
        variance_pct = None
        if variance is not None and estimated != 0:
            variance_pct = ((variance / estimated) * 100).quantize(Decimal("0.01"))

        actions_summary.append({
            "action_id": action.action_id,
            "scenario_id": scenario.scenario_id,
            "scenario_name": scenario.scenario_name,
            "action_type": action.action_type.value if hasattr(action.action_type, "value") else action.action_type,
            "subscription_id": action.subscription_id,
            "estimated_savings": estimated,
            "actual_savings": actual,
            "variance": variance,
            "variance_pct": variance_pct,
            "action_status": action.action_status.value if hasattr(action.action_status, "value") else action.action_status,
            "implemented_date": action.implemented_date,
            "variance_notes": action.variance_notes,
        })

    total_variance = (total_actual - total_estimated) if has_actual else None

    return {
        "reporting_currency": reporting_currency,
        "scenario_id": scenario.scenario_id,
        "scenario_name": scenario.scenario_name,
        "estimated_annual_savings": total_estimated,
        "actual_annual_savings": total_actual if has_actual else None,
        "variance": total_variance,
        "actions": actions_summary,
    }
