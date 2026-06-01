"""Routers for OptimisationScenario and ScenarioAction."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import get_user_business_unit_filter
from app.core.security import CurrentUser, get_current_user
from app.domains.costs.schemas import OptimisationOpportunityRead
from app.domains.negotiation.schemas import NegotiationEventRead
from app.domains.scenarios import service
from app.domains.scenarios import tco_service
from app.domains.tenants import repository as tenant_repo
from app.domains.scenarios.schemas import (
    ActualSavingsUpdate,
    ROIDashboardRead,
    SavingsVarianceRead,
    ScenarioActionCreate,
    ScenarioActionRead,
    ScenarioActionUpdate,
    ScenarioCreate,
    ScenarioDetailRead,
    ScenarioKPISummary,
    ScenarioRead,
    ScenarioStatusUpdate,
    ScenarioSuggestion,
    ScenarioTCORead,
    ScenarioUpdate,
    SubmitForReviewRead,
    SubmitForReviewRequest,
)
from app.shared.schemas import MessageResponse, PaginatedResponse

scenario_router = APIRouter(prefix="/scenarios", tags=["scenarios"])


async def _resolve_bu_ids(
    session: AsyncSession,
    current_user: CurrentUser,
) -> list | None:
    """Resolve the user's BU scope from their assigned_business_units."""
    user = await tenant_repo.get_user_by_id(session, current_user.user_id)
    bu_ids = None
    if user:
        bu_ids = get_user_business_unit_filter(
            current_user, user.assigned_business_units
        )
    return bu_ids


# ─── Static paths first (before parameterised {scenario_id}) ──────────────


@scenario_router.get("/suggestions", response_model=list[ScenarioSuggestion])
async def get_suggestions(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Auto-suggest scenario actions based on overlap, usage, and cost engine data."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    return await service.get_suggestions(session, current_user, bu_ids=bu_ids)


@scenario_router.get(
    "/opportunity-score", response_model=OptimisationOpportunityRead
)
async def get_opportunity_score(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """R-CST-05: Total optimisation opportunity score."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    return await service.get_opportunity_score(session, current_user, bu_ids=bu_ids)


@scenario_router.get("/roi-dashboard", response_model=ROIDashboardRead)
async def get_roi_dashboard(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Estimated vs. actual savings across all implemented scenario actions."""
    result = await service.get_roi_dashboard(session, current_user)
    return ROIDashboardRead(**result)


@scenario_router.get("/kpi-summary", response_model=ScenarioKPISummary)
async def get_kpi_summary(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    contract_id: UUID | None = None,
):
    """Aggregated KPI totals for the scenarios dashboard header cards.

    Single SQL aggregation query — never paginated, no arbitrary row limit.
    Respects the same BU and contract scoping as the scenario list endpoint.
    """
    bu_ids = await _resolve_bu_ids(session, current_user)
    return await service.get_kpi_summary(
        session,
        current_user,
        contract_id=contract_id,
        bu_ids=bu_ids,
    )


# ─── Scenario CRUD ─────────────────────────────────────────────────────────


@scenario_router.post("", response_model=ScenarioRead, status_code=201)
async def create_scenario(
    body: ScenarioCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create a new optimisation scenario. Permission: R-ACC-04."""
    scenario = await service.create_scenario(session, body, current_user)
    await session.commit()
    return scenario


@scenario_router.get("", response_model=PaginatedResponse[ScenarioRead])
async def list_scenarios(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    status: str | None = None,
    scenario_type: str | None = None,
    creator_id: UUID | None = None,
    contract_id: UUID | None = None,
    include_archived: bool = False,
    sort_by: str | None = None,
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
):
    """List scenarios for current tenant."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    items, total = await service.list_scenarios(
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
        current_user_id=current_user.user_id,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@scenario_router.get("/{scenario_id}", response_model=ScenarioDetailRead)
async def get_scenario(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get scenario detail with all actions and computed totals."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    return await service.get_scenario_detail(
        session, scenario_id, bu_ids=bu_ids, current_user=current_user
    )


@scenario_router.patch("/{scenario_id}", response_model=ScenarioRead)
async def update_scenario(
    scenario_id: UUID,
    body: ScenarioUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update scenario. Permission: Creator + PROCUREMENT_MANAGER + TENANT_ADMIN."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    scenario = await service.update_scenario(
        session, scenario_id, body, current_user, bu_ids=bu_ids
    )
    await session.commit()
    return scenario


@scenario_router.delete("/{scenario_id}", response_model=MessageResponse)
async def delete_scenario(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Soft-delete (archive) scenario. Permission: Creator + TENANT_ADMIN."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    await service.delete_scenario(session, scenario_id, current_user, bu_ids=bu_ids)
    await session.commit()
    return MessageResponse(detail="Scenario archived")


@scenario_router.post("/{scenario_id}/clone", response_model=ScenarioRead, status_code=201)
async def clone_scenario(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Deep clone scenario with all actions. Permission: PROCUREMENT_ANALYST+."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    cloned = await service.clone_scenario(
        session, scenario_id, current_user, bu_ids=bu_ids
    )
    await session.commit()
    return cloned


@scenario_router.get("/{scenario_id}/tco", response_model=ScenarioTCORead)
async def get_scenario_tco(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get Total Cost of Ownership analysis for a scenario with break-even calculation (Phase 4c).

    Computes 3-year TCO including:
    - Subscription cost savings per year
    - One-time switchover costs
    - Parallel running period costs
    - Retraining cost estimates
    - Break-even month calculation
    - Net 3-year savings
    """
    return await tco_service.compute_scenario_tco(
        session, scenario_id, current_user.tenant_id
    )


@scenario_router.post(
    "/{scenario_id}/submit-for-review",
    response_model=SubmitForReviewRead,
    status_code=201,
)
async def submit_for_review(
    scenario_id: UUID,
    body: SubmitForReviewRequest,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Atomically advance scenario to UNDER_REVIEW and create an approval request.

    Both writes commit in a single transaction — if no approval chain is configured
    the entire operation is rolled back and the scenario status is unchanged.
    """
    bu_ids = await _resolve_bu_ids(session, current_user)
    result = await service.submit_for_review(
        session, scenario_id, current_user, notes=body.notes, bu_ids=bu_ids
    )
    await session.commit()
    return SubmitForReviewRead(**result)


@scenario_router.patch("/{scenario_id}/status", response_model=ScenarioRead)
async def transition_status(
    scenario_id: UUID,
    body: ScenarioStatusUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Transition scenario status. Only TENANT_ADMIN can approve."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    scenario = await service.transition_status(
        session, scenario_id, body.new_status, current_user, bu_ids=bu_ids
    )
    await session.commit()
    return scenario


# ─── Action CRUD ───────────────────────────────────────────────────────────


@scenario_router.post(
    "/{scenario_id}/actions",
    response_model=ScenarioActionRead,
    status_code=201,
)
async def create_action(
    scenario_id: UUID,
    body: ScenarioActionCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Add an action to a scenario. Auto-recomputes scenario totals."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    action = await service.create_action(
        session, scenario_id, body, current_user, bu_ids=bu_ids
    )
    created_id = action.action_id  # capture PK before commit expires the object
    await session.commit()
    # Re-fetch within async context: session.commit() expires all ORM objects;
    # accessing lazy="selectin" relationships after expiry during synchronous
    # Pydantic serialization raises MissingGreenlet. Re-querying reloads all
    # relationships inside the async greenlet before FastAPI serializes.
    return await service.get_action_read(session, scenario_id, created_id)


@scenario_router.get(
    "/{scenario_id}/actions", response_model=list[ScenarioActionRead]
)
async def list_actions(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List all actions for a scenario."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    return await service.list_actions(
        session, scenario_id, bu_ids=bu_ids, current_user=current_user
    )


@scenario_router.patch(
    "/{scenario_id}/actions/{action_id}", response_model=ScenarioActionRead
)
async def update_action(
    scenario_id: UUID,
    action_id: UUID,
    body: ScenarioActionUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a scenario action. Auto-recomputes scenario totals."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    await service.update_action(
        session, scenario_id, action_id, body, current_user, bu_ids=bu_ids
    )
    await session.commit()
    return await service.get_action_read(session, scenario_id, action_id)


@scenario_router.delete(
    "/{scenario_id}/actions/{action_id}", response_model=MessageResponse
)
async def delete_action(
    scenario_id: UUID,
    action_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Remove an action from a scenario. Auto-recomputes scenario totals."""
    bu_ids = await _resolve_bu_ids(session, current_user)
    await service.delete_action(
        session, scenario_id, action_id, current_user, bu_ids=bu_ids
    )
    await session.commit()
    return MessageResponse(detail="Action removed")


# ─── Phase 9A: Savings Verification & ROI ──────────────────────────────────


@scenario_router.post(
    "/{scenario_id}/actions/{action_id}/actual-savings",
    response_model=ScenarioActionRead,
)
async def record_actual_savings(
    scenario_id: UUID,
    action_id: UUID,
    body: ActualSavingsUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Record post-implementation actual savings for a scenario action."""
    await service.record_actual_savings(
        session, scenario_id, action_id, body, current_user
    )
    await session.commit()
    return await service.get_action_read(session, scenario_id, action_id)


@scenario_router.get(
    "/{scenario_id}/savings-variance", response_model=SavingsVarianceRead
)
async def get_savings_variance(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Per-action estimated vs. actual savings comparison for a scenario."""
    result = await service.get_savings_variance_report(
        session, scenario_id, current_user
    )
    return SavingsVarianceRead(**result)


# ─── Scenario-linked Negotiation Events (BE-1) ──────────────────────────────


@scenario_router.get(
    "/{scenario_id}/negotiation-events",
    response_model=list[NegotiationEventRead],
)
async def list_scenario_negotiation_events(
    scenario_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return negotiation events linked to a specific scenario."""
    from app.domains.negotiation import service as neg_service

    events = await neg_service.list_events_for_scenario(
        session, current_user, scenario_id
    )
    return events[offset:offset + limit]
