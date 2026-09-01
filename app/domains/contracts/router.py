"""Routers for Contract, Subscription, SubscriptionCostHistory, EscalationTerms, Clauses, CostComponents."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import enforce_bu_access, get_user_business_unit_filter, require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.contracts import repository as contract_repo
from app.domains.tenants import repository as tenant_repo
from app.domains.tenants import service as tenant_service
from app.domains.contracts import service
from app.domains.vendors import service as vendor_service
from app.domains.contracts.schemas import (
    ClauseAnalysisRead,
    ClauseCreate,
    ClauseRead,
    ClauseUpdate,
    ContractCreate,
    ContractDetailRead,
    ContractOwnerUpdate,
    ContractOwnershipHistoryEntryRead,
    ContractRead,
    ContractUpdate,
    CostComponentCreate,
    CostComponentRead,
    CostComponentUpdate,
    CostHistoryCreate,
    CostHistoryRead,
    EscalationTermCreate,
    EscalationTermRead,
    EscalationTermUpdate,
    OwnershipDirectoryRead,
    RaciMatrixRead,
    SubscriptionCreate,
    SubscriptionDependencyCreate,
    SubscriptionDependencyRead,
    SubscriptionDependencyUpdate,
    SubscriptionDetailRead,
    SubscriptionRead,
    SubscriptionUpdate,
    SubscriptionUserAssignmentCreate,
    SubscriptionUserAssignmentRead,
    SubscriptionUserAssignmentUpdate,
)
from app.shared.schemas import MessageResponse, PaginatedResponse


async def _enforce_subscription_bu_scoping(
    session: AsyncSession,
    subscription_id: UUID,
    current_user: CurrentUser,
) -> None:
    """Enforce BU scoping on subscription mutation endpoints."""
    sub = await service.get_subscription(session, subscription_id)
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
        enforce_bu_access(sub.business_unit_id, bu_ids)


# ─── Contract Router ────────────────────────────────────────────────────────

contract_router = APIRouter(prefix="/contracts", tags=["contracts"])


@contract_router.get("", response_model=PaginatedResponse[ContractRead])
async def list_contracts(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    all_matches: bool = False,
    vendor_id: UUID | None = None,
    status: str | None = None,
    end_date_from: date | None = None,
    end_date_to: date | None = None,
    sort_by: str | None = None,
    sort_dir: str = Query("asc", pattern="^(asc|desc)$"),
):
    """List contracts for current tenant. Respects BU scoping."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )

    items, total = await service.list_contracts(
        session,
        limit=None if all_matches else limit,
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
    # Value-reconciliation triage badge: one batched query for the whole page rather
    # than N+1 per-row lookups (see get_annual_value_variance_pct_bulk).
    tenant = await tenant_service.get_tenant(session, current_user.tenant_id)
    variance_by_contract = await service.get_annual_value_variance_pct_bulk(
        session, items, current_user.tenant_id, tenant.reporting_currency
    )
    # Enrich with cross-domain JOIN data (vendor_name, backup_owner_name not on Contract ORM)
    enriched = [
        await service._contract_to_read(session, c, variance_by_contract.get(c.contract_id))
        for c in items
    ]
    return PaginatedResponse(items=enriched, total=total, limit=limit, offset=offset)


@contract_router.post("", response_model=ContractRead, status_code=201)
async def create_contract(
    body: ContractCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create contract. Auto-computes notice_deadline_date."""
    contract = await service.create_contract(session, body, current_user)
    await session.commit()
    return await service._contract_to_read(session, contract)


# ─── Clause Analysis (Phase 3 — moved from costs router per Finding #4) ──


@contract_router.get("/clause-analysis", response_model=ClauseAnalysisRead)
async def get_clause_analysis(
    clause_type: str = Query(..., description="Clause type to analyse (e.g. MFN, TERMINATION_FOR_CONVENIENCE)"),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Analyse contracts with and missing a specific clause type.

    Returns both contracts WITH the clause (consolidation candidates)
    and contracts MISSING the clause (negotiation priority).
    """
    return await service.get_clause_analysis(session, clause_type)


# ─── Phase 9A: Contract Ownership Endpoints ─────────────────────────────────
# NOTE: These static routes MUST be declared before GET /{contract_id} so that
# Starlette's registration-order routing does not swallow them as UUID params.


@contract_router.get("/ownership", response_model=OwnershipDirectoryRead)
async def get_ownership_directory(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Owner directory with contract counts and values per owner."""
    result = await service.get_ownership_directory(session, current_user.tenant_id)
    return OwnershipDirectoryRead(**result)


@contract_router.get("/raci-matrix", response_model=RaciMatrixRead)
async def get_raci_matrix(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: RACI matrix of contracts × ownership roles."""
    result = await service.get_raci_matrix(session, current_user.tenant_id)
    return RaciMatrixRead(**result)


@contract_router.get("/{contract_id}", response_model=ContractDetailRead)
async def get_contract(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    contract = await service.get_contract(session, contract_id)
    # Enrich cross-domain fields not present on the Contract ORM model
    cross = await contract_repo.get_contract_cross_domain_names(session, contract_id)
    contract.vendor_name = cross["vendor_name"]
    contract.backup_owner_name = cross["backup_owner_name"]
    from app.domains.portfolio_insights import repository as pi_repo
    vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
        session, current_user.tenant_id, contract.vendor_id
    )
    if vendor_risk:
        contract.vendor_quadrant = vendor_risk.quadrant
        contract.vendor_final_risk_score = vendor_risk.final_score
        contract.vendor_risk_flag = (
            vendor_risk.final_score >= Decimal("75")
            or vendor_risk.quadrant == "STRATEGIC_LOCKIN"
        )
    # BU scoping: ensure user has access to at least one subscription's BU
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
        if bu_ids is not None:
            sub_bu_ids = {s.business_unit_id for s in contract.subscriptions if s.deleted_at is None}
            if not sub_bu_ids or not sub_bu_ids.intersection(bu_ids):
                raise HTTPException(
                    status_code=403,
                    detail="Business-unit scoping restricts access to this resource",
                )
    # Compute total_subscription_cost via service (FX-normalised to reporting_currency).
    tenant = await tenant_service.get_tenant(session, current_user.tenant_id)
    contract.total_subscription_cost = await service.get_total_subscription_cost(
        session, contract_id, current_user.tenant_id, tenant.reporting_currency
    )
    contract.reporting_currency = tenant.reporting_currency
    (
        contract.annual_contract_value_reporting_currency,
        contract.annual_value_variance_amount,
        contract.annual_value_variance_pct,
    ) = await service.get_annual_value_variance(
        session, contract, contract.total_subscription_cost, tenant.reporting_currency, current_user.tenant_id
    )

    # Vendor procurement enrichment (cross-domain service calls)
    intel = await vendor_service.get_vendor_procurement_intel(session, contract.vendor_id)

    # Compute advisory warnings for discount / escalation bands
    def _pct(v: "Decimal") -> str:
        """Format Decimal percentage cleanly: 10.0 → '10', 3.45 → '3.45'."""
        return f"{float(v):g}"

    warnings: list[str] = []
    if intel:
        # Check escalation terms against vendor's typical annual uplift
        terms = await contract_repo.list_escalation_terms_by_contract(session, contract_id)
        for term in terms:
            if (
                term.fixed_rate_pct is not None
                and intel.typical_annual_uplift_low is not None
                and intel.typical_annual_uplift_high is not None
            ):
                if term.fixed_rate_pct < intel.typical_annual_uplift_low:
                    warnings.append(
                        f"Escalation rate {_pct(term.fixed_rate_pct)}% is below "
                        f"vendor's typical range "
                        f"({_pct(intel.typical_annual_uplift_low)}–{_pct(intel.typical_annual_uplift_high)}%)"
                    )
                elif term.fixed_rate_pct > intel.typical_annual_uplift_high:
                    warnings.append(
                        f"Escalation rate {_pct(term.fixed_rate_pct)}% exceeds "
                        f"vendor's typical range "
                        f"({_pct(intel.typical_annual_uplift_low)}–{_pct(intel.typical_annual_uplift_high)}%)"
                    )

        # Check cost component discounts against vendor's typical discount range
        discounted = await contract_repo.get_discounted_cost_components_by_contract(
            session, contract_id
        )
        for comp in discounted:
            if (
                intel.typical_discount_range_low is not None
                and intel.typical_discount_range_high is not None
            ):
                if comp.discount_pct < intel.typical_discount_range_low:
                    warnings.append(
                        f"Discount {_pct(comp.discount_pct)}% is below "
                        f"vendor's typical range "
                        f"({_pct(intel.typical_discount_range_low)}–{_pct(intel.typical_discount_range_high)}%)"
                    )
                elif comp.discount_pct > intel.typical_discount_range_high:
                    warnings.append(
                        f"Discount {_pct(comp.discount_pct)}% exceeds "
                        f"vendor's typical range "
                        f"({_pct(intel.typical_discount_range_low)}–{_pct(intel.typical_discount_range_high)}%)"
                    )

    # Advisory: warn when a subscription's pricing_model or license_structure diverges
    # from the product catalog default — signals a tenant-negotiated deviation worth
    # surfacing at renewal time.
    pricing_defaults = await contract_repo.get_subscription_product_pricing_defaults(
        session, contract_id
    )
    for row in pricing_defaults:
        if (
            row["pricing_model"] is not None
            and row["product_pricing_model"] is not None
            and row["pricing_model"] != row["product_pricing_model"]
        ):
            warnings.append(
                f"{row['product_name']}: subscription pricing model "
                f"({row['pricing_model']}) differs from product catalog default "
                f"({row['product_pricing_model']}) — tenant-negotiated deviation"
            )
        if (
            row["license_structure"] is not None
            and row["product_license_structure"] is not None
            and row["license_structure"] != row["product_license_structure"]
        ):
            warnings.append(
                f"{row['product_name']}: subscription license structure "
                f"({row['license_structure']}) differs from product catalog default "
                f"({row['product_license_structure']}) — tenant-negotiated deviation"
            )

    # Advisory: warn when Annual Value diverges materially from the subscriptions'
    # summed contract_amount. p184: on an ITEMIZED contract these normally match —
    # annual_contract_value is recomputed as their sum on every subscription
    # create/update/delete — but a manual PATCH override (still allowed) can
    # legitimately drift from it until the next subscription mutation. On a
    # LUMP_SUM contract the two are always independently maintained. Either way,
    # a large gap is worth surfacing so business users aren't left guessing why.
    if contract.annual_value_variance_pct is not None and abs(contract.annual_value_variance_pct) >= 10:
        direction = "exceeds" if contract.annual_value_variance_pct > 0 else "is below"
        warnings.append(
            f"Subscribed annual cost ({contract.reporting_currency} "
            f"{contract.total_subscription_cost:,.2f}) {direction} the contracted Annual Value "
            f"({contract.reporting_currency} {contract.annual_contract_value_reporting_currency:,.2f}) "
            f"by {_pct(abs(contract.annual_value_variance_pct))}%"
        )
    elif contract.annual_value_variance_pct is None and contract.total_subscription_cost:
        warnings.append(
            f"Cannot compare Annual Value against subscribed cost — no FX rate on file "
            f"for {contract.currency_code} → {contract.reporting_currency}"
        )

    # Set enrichment attributes for Pydantic serialisation
    contract.procurement_negotiation_leverage_notes = intel.procurement_negotiation_leverage_notes if intel else None
    contract.typical_discount_range_low = intel.typical_discount_range_low if intel else None
    contract.typical_discount_range_high = intel.typical_discount_range_high if intel else None
    contract.vendor_warnings = warnings

    return contract


@contract_router.patch("/{contract_id}", response_model=ContractRead)
async def update_contract(
    contract_id: UUID,
    body: ContractUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update contract. Re-computes notice_deadline_date if dates change."""
    contract = await service.update_contract(session, contract_id, body, current_user)
    await session.commit()
    return await service._contract_to_read(session, contract)


@contract_router.delete("/{contract_id}", response_model=MessageResponse)
async def delete_contract(
    contract_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await service.delete_contract(session, contract_id, current_user)
    await session.commit()
    return MessageResponse(detail="Contract deleted")


@contract_router.get("/{contract_id}/ownership-history", response_model=list[ContractOwnershipHistoryEntryRead])
async def get_contract_ownership_history(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return the ownership-change audit trail for a contract."""
    return await service.get_ownership_history(session, contract_id, current_user)


@contract_router.patch("/{contract_id}/owner", response_model=ContractRead)
async def reassign_contract_owner(
    contract_id: UUID,
    body: ContractOwnerUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Reassign contract ownership with audit trail."""
    contract = await service.reassign_owner(
        session, contract_id, body.new_owner_id, body.reason, current_user,
        new_backup_owner_id=body.new_backup_owner_id,
    )
    await session.commit()
    return await service._contract_to_read(session, contract)


# ─── Subscription Router ────────────────────────────────────────────────────

subscription_router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@subscription_router.get("", response_model=PaginatedResponse[SubscriptionRead])
async def list_subscriptions(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    all_matches: bool = False,
    vendor_id: UUID | None = None,
    business_unit_id: UUID | None = None,
    status: str | None = None,
    product_id: UUID | None = None,
    contract_id: UUID | None = None,
    embeddedness_level: str | None = None,
    pricing_model: str | None = Query(None, description="Filter by taxonomy pricing model code (e.g. PER_SEAT, TIERED)"),
    license_structure: str | None = Query(None, description="Filter by taxonomy license structure code (e.g. NAMED_USER, ENTERPRISE_WIDE)"),
    end_date_to: date | None = Query(None, description="Filter subscriptions whose end_date is on or before this date (ISO 8601, e.g. 2026-08-31)"),
    criticality: str | None = Query(None, description="Filter by effective criticality: COALESCE(criticality_override, product_criticality)"),
    sort_by: str | None = None,
    sort_dir: str = Query("asc", pattern="^(asc|desc)$"),
):
    """List subscriptions for current tenant. Respects BU scoping."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )

    items, total = await service.list_subscriptions(
        session,
        limit=None if all_matches else limit,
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
    # Enrich with cross-domain JOIN data (vendor_id is required in SubscriptionRead)
    enriched = [await service._subscription_to_read(session, sub) for sub in items]
    return PaginatedResponse(items=enriched, total=total, limit=limit, offset=offset)


@subscription_router.post("", response_model=SubscriptionRead, status_code=201)
async def create_subscription(
    body: SubscriptionCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create subscription. Auto-computes per_seat_cost. Enforces max_tracked_subscriptions."""
    sub = await service.create_subscription(session, body, current_user)
    await session.commit()
    return await service._subscription_to_read(session, sub)


@subscription_router.get("/{subscription_id}", response_model=SubscriptionDetailRead)
async def get_subscription(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    from app.domains.contracts.schemas import SubscriptionDetailRead as SubDetailRead
    sub = await service.get_subscription(session, subscription_id)
    # BU scoping on detail endpoint
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
        enforce_bu_access(sub.business_unit_id, bu_ids)
    base = await service._subscription_to_read(session, sub)
    return SubDetailRead.model_validate({
        **base.model_dump(),
        **sub.__dict__,
        "contract_reference": sub.contract_reference,
        "contract_end_date": sub.contract_end_date,
        "auto_renewal": sub.auto_renewal,
    })


@subscription_router.patch("/{subscription_id}", response_model=SubscriptionRead)
async def update_subscription(
    subscription_id: UUID,
    body: SubscriptionUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update subscription. Creates cost history entry if cost changes."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    sub = await service.update_subscription(session, subscription_id, body, current_user)
    await session.commit()
    return await service._subscription_to_read(session, sub)


@subscription_router.delete("/{subscription_id}", response_model=MessageResponse)
async def delete_subscription(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    await service.delete_subscription(session, subscription_id, current_user)
    await session.commit()
    return MessageResponse(detail="Subscription deleted")


# ─── Cost History ───────────────────────────────────────────────────────────


@subscription_router.get(
    "/{subscription_id}/cost-history",
    response_model=PaginatedResponse[CostHistoryRead],
)
async def list_cost_history(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    items, total = await service.list_cost_history(
        session, subscription_id, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@subscription_router.post(
    "/{subscription_id}/cost-history",
    response_model=CostHistoryRead,
    status_code=201,
)
async def create_cost_history(
    subscription_id: UUID,
    body: CostHistoryCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Manually add a cost history entry."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    entry = await service.create_cost_history(
        session, subscription_id, body, current_user
    )
    await session.commit()
    return entry


# ─── Subscription User Assignment Endpoints ─────────────────────────────────


@subscription_router.get(
    "/{subscription_id}/users",
    response_model=PaginatedResponse[SubscriptionUserAssignmentRead],
)
async def list_subscription_users(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    include_removed: bool = Query(False),
    business_unit_id: UUID | None = Query(None),
    office_location: str | None = Query(None),
):
    """List users assigned to this subscription, optionally filtered by business unit or office location."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    items, total = await service.list_user_assignments(
        session,
        subscription_id,
        limit=limit,
        offset=offset,
        include_removed=include_removed,
        business_unit_id=business_unit_id,
        office_location=office_location,
    )
    enriched = [await service._user_assignment_to_read(session, a) for a in items]
    return PaginatedResponse(items=enriched, total=total, limit=limit, offset=offset)


@subscription_router.post(
    "/{subscription_id}/users",
    response_model=SubscriptionUserAssignmentRead,
    status_code=201,
)
async def assign_user_to_subscription(
    subscription_id: UUID,
    body: SubscriptionUserAssignmentCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Assign a user to a subscription."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    assignment = await service.create_user_assignment(
        session, subscription_id, body, current_user
    )
    await session.commit()
    return await service._user_assignment_to_read(session, assignment)


@subscription_router.patch(
    "/{subscription_id}/users/{assignment_id}",
    response_model=SubscriptionUserAssignmentRead,
)
async def update_user_assignment(
    subscription_id: UUID,
    assignment_id: UUID,
    body: SubscriptionUserAssignmentUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a user assignment (e.g., last_access_date, access_frequency)."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    assignment = await service.update_user_assignment(
        session, assignment_id, body, current_user
    )
    await session.commit()
    return await service._user_assignment_to_read(session, assignment)


@subscription_router.delete(
    "/{subscription_id}/users/{assignment_id}",
    response_model=MessageResponse,
)
async def remove_user_assignment(
    subscription_id: UUID,
    assignment_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_ANALYST")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Soft-delete a user assignment."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    await service.delete_user_assignment(session, assignment_id, current_user)
    await session.commit()
    return MessageResponse(detail="User assignment removed successfully")


@subscription_router.get(
    "/{subscription_id}/users/dormant",
    response_model=list[SubscriptionUserAssignmentRead],
)
async def get_dormant_subscription_users(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    days: int = Query(90, ge=1, description="Days of inactivity threshold"),
):
    """Get users who haven't accessed this subscription in N days."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    dormant_users = await service.get_dormant_users(session, subscription_id, days)
    return [await service._user_assignment_to_read(session, a) for a in dormant_users]


# ─── Contract Escalation Terms ────────────────────────────────────────────


@contract_router.get(
    "/{contract_id}/escalation-terms",
    response_model=list[EscalationTermRead],
)
async def list_escalation_terms(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List all escalation terms for a contract."""
    terms = await service.list_escalation_terms(session, contract_id)
    # All terms share the same contract/vendor — look up vendor_name once
    cross = await contract_repo.get_contract_cross_domain_names(session, contract_id)
    return [await service._escalation_term_to_read(t, cross["vendor_name"]) for t in terms]


@contract_router.post(
    "/{contract_id}/escalation-terms",
    response_model=EscalationTermRead,
    status_code=201,
)
async def create_escalation_term(
    contract_id: UUID,
    body: EscalationTermCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Add an escalation term to a contract."""
    term = await service.create_escalation_term(session, contract_id, body, current_user)
    await session.commit()
    cross = await contract_repo.get_contract_cross_domain_names(session, contract_id)
    return await service._escalation_term_to_read(term, cross["vendor_name"])


@contract_router.put(
    "/{contract_id}/escalation-terms/{term_id}",
    response_model=EscalationTermRead,
)
async def update_escalation_term(
    contract_id: UUID,
    term_id: UUID,
    body: EscalationTermUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update an escalation term."""
    term = await service.update_escalation_term(session, contract_id, term_id, body, current_user)
    await session.commit()
    cross = await contract_repo.get_contract_cross_domain_names(session, contract_id)
    return await service._escalation_term_to_read(term, cross["vendor_name"])


@contract_router.delete(
    "/{contract_id}/escalation-terms/{term_id}",
    response_model=MessageResponse,
)
async def delete_escalation_term(
    contract_id: UUID,
    term_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Remove an escalation term."""
    await service.delete_escalation_term(session, contract_id, term_id, current_user)
    await session.commit()
    return MessageResponse(detail="Escalation term deleted")


# ─── Contract Clauses ─────────────────────────────────────────────────────


@contract_router.get(
    "/{contract_id}/clauses",
    response_model=list[ClauseRead],
)
async def list_clauses(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List all clauses for a contract."""
    clauses = await service.list_clauses(session, contract_id)
    cross = await contract_repo.get_contract_cross_domain_names(session, contract_id)
    return [await service._clause_to_read(c, cross["vendor_name"]) for c in clauses]


@contract_router.post(
    "/{contract_id}/clauses",
    response_model=ClauseRead,
    status_code=201,
)
async def create_clause(
    contract_id: UUID,
    body: ClauseCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Add a clause to a contract."""
    clause = await service.create_clause(session, contract_id, body, current_user)
    await session.commit()
    cross = await contract_repo.get_contract_cross_domain_names(session, contract_id)
    return await service._clause_to_read(clause, cross["vendor_name"])


@contract_router.put(
    "/{contract_id}/clauses/{clause_id}",
    response_model=ClauseRead,
)
async def update_clause(
    contract_id: UUID,
    clause_id: UUID,
    body: ClauseUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a clause."""
    clause = await service.update_clause(session, contract_id, clause_id, body, current_user)
    await session.commit()
    cross = await contract_repo.get_contract_cross_domain_names(session, contract_id)
    return await service._clause_to_read(clause, cross["vendor_name"])


@contract_router.delete(
    "/{contract_id}/clauses/{clause_id}",
    response_model=MessageResponse,
)
async def delete_clause(
    contract_id: UUID,
    clause_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Remove a clause."""
    await service.delete_clause(session, contract_id, clause_id, current_user)
    await session.commit()
    return MessageResponse(detail="Clause deleted")


# ─── Subscription Cost Components ─────────────────────────────────────────


@subscription_router.get(
    "/{subscription_id}/cost-components",
    response_model=list[CostComponentRead],
)
async def list_cost_components(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List all cost components for a subscription."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    components = await service.list_cost_components(session, subscription_id)
    cross = await contract_repo.get_subscription_product_vendor_names(session, subscription_id)
    return [await service._cost_component_to_read(c, cross["vendor_id"], cross["product_name"], cross["vendor_name"]) for c in components]


@subscription_router.post(
    "/{subscription_id}/cost-components",
    response_model=CostComponentRead,
    status_code=201,
)
async def create_cost_component(
    subscription_id: UUID,
    body: CostComponentCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Add a cost component to a subscription."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    component = await service.create_cost_component(
        session, subscription_id, body, current_user
    )
    await session.commit()
    cross = await contract_repo.get_subscription_product_vendor_names(session, subscription_id)
    return await service._cost_component_to_read(component, cross["vendor_id"], cross["product_name"], cross["vendor_name"])


@subscription_router.put(
    "/{subscription_id}/cost-components/{component_id}",
    response_model=CostComponentRead,
)
async def update_cost_component(
    subscription_id: UUID,
    component_id: UUID,
    body: CostComponentUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a cost component."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    component = await service.update_cost_component(
        session, subscription_id, component_id, body, current_user
    )
    await session.commit()
    cross = await contract_repo.get_subscription_product_vendor_names(session, subscription_id)
    return await service._cost_component_to_read(component, cross["vendor_id"], cross["product_name"], cross["vendor_name"])


@subscription_router.delete(
    "/{subscription_id}/cost-components/{component_id}",
    response_model=MessageResponse,
)
async def delete_cost_component(
    subscription_id: UUID,
    component_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Remove a cost component."""
    await _enforce_subscription_bu_scoping(session, subscription_id, current_user)
    await service.delete_cost_component(session, subscription_id, component_id, current_user)
    await session.commit()
    return MessageResponse(detail="Cost component deleted")


# ─── SubscriptionDependency Management (Phase 4a) ───────────────────────────


@subscription_router.post(
    "/{subscription_id}/dependencies",
    response_model=SubscriptionDependencyRead,
    status_code=201,
)
async def create_subscription_dependency(
    subscription_id: UUID,
    body: SubscriptionDependencyCreate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create a new subscription dependency."""
    dependency = await service.create_subscription_dependency(session, subscription_id, body, current_user)
    await session.commit()
    return await service._dependency_to_read(session, dependency)


@subscription_router.get(
    "/{subscription_id}/dependencies",
    response_model=PaginatedResponse[SubscriptionDependencyRead],
)
async def list_subscription_dependencies(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List all dependencies for a subscription."""
    items, total = await service.list_subscription_dependencies(
        session, subscription_id, limit=limit, offset=offset
    )
    enriched = [await service._dependency_to_read(session, d) for d in items]
    return PaginatedResponse(items=enriched, total=total, limit=limit, offset=offset)


# ─── Dependency Router (tenant-scoped) ──────────────────────────────────────

dependency_router = APIRouter(prefix="/dependencies", tags=["Dependencies"])


@dependency_router.get(
    "/{dependency_id}",
    response_model=SubscriptionDependencyRead,
)
async def get_subscription_dependency(
    dependency_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get a specific dependency by ID."""
    dependency = await service.get_subscription_dependency(session, dependency_id)
    return await service._dependency_to_read(session, dependency)


@dependency_router.patch(
    "/{dependency_id}",
    response_model=SubscriptionDependencyRead,
)
async def update_subscription_dependency(
    dependency_id: UUID,
    body: SubscriptionDependencyUpdate,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a dependency."""
    dependency = await service.update_subscription_dependency(
        session, dependency_id, body, current_user
    )
    await session.commit()
    return await service._dependency_to_read(session, dependency)


@dependency_router.delete(
    "/{dependency_id}",
    response_model=MessageResponse,
)
async def delete_subscription_dependency(
    dependency_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Delete a dependency."""
    await service.delete_subscription_dependency(session, dependency_id, current_user)
    await session.commit()
    return MessageResponse(detail="Subscription dependency deleted")
