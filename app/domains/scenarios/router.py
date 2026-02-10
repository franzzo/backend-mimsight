"""Routers for OptimisationScenario and ScenarioAction."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.security import CurrentUser, get_current_user
from app.domains.costs.schemas import OptimisationOpportunityRead
from app.domains.scenarios import service
from app.domains.scenarios.schemas import (
    ScenarioActionCreate,
    ScenarioActionRead,
    ScenarioActionUpdate,
    ScenarioCreate,
    ScenarioDetailRead,
    ScenarioRead,
    ScenarioStatusUpdate,
    ScenarioSuggestion,
    ScenarioUpdate,
)
from app.shared.schemas import MessageResponse, PaginatedResponse

scenario_router = APIRouter(prefix="/scenarios", tags=["scenarios"])


# ─── Static paths first (before parameterised {scenario_id}) ──────────────


@scenario_router.get("/suggestions", response_model=list[ScenarioSuggestion])
async def get_suggestions(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Auto-suggest scenario actions based on overlap, usage, and cost engine data."""
    return await service.get_suggestions(session, current_user)


@scenario_router.get(
    "/opportunity-score", response_model=OptimisationOpportunityRead
)
async def get_opportunity_score(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """R-CST-05: Total optimisation opportunity score."""
    return await service.get_opportunity_score(session, current_user)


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
    include_archived: bool = False,
    sort_by: str | None = None,
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
):
    """List scenarios for current tenant."""
    items, total = await service.list_scenarios(
        session,
        limit=limit,
        offset=offset,
        search=search,
        status=status,
        scenario_type=scenario_type,
        creator_id=creator_id,
        include_archived=include_archived,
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
    return await service.get_scenario(session, scenario_id)


@scenario_router.patch("/{scenario_id}", response_model=ScenarioRead)
async def update_scenario(
    scenario_id: UUID,
    body: ScenarioUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update scenario. Permission: Creator + PROCUREMENT_MANAGER + TENANT_ADMIN."""
    scenario = await service.update_scenario(session, scenario_id, body, current_user)
    await session.commit()
    return scenario


@scenario_router.delete("/{scenario_id}", response_model=MessageResponse)
async def delete_scenario(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Soft-delete (archive) scenario. Permission: Creator + TENANT_ADMIN."""
    await service.delete_scenario(session, scenario_id, current_user)
    await session.commit()
    return MessageResponse(detail="Scenario archived")


@scenario_router.post("/{scenario_id}/clone", response_model=ScenarioRead, status_code=201)
async def clone_scenario(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Deep clone scenario with all actions. Permission: PROCUREMENT_ANALYST+."""
    cloned = await service.clone_scenario(session, scenario_id, current_user)
    await session.commit()
    return cloned


@scenario_router.patch("/{scenario_id}/status", response_model=ScenarioRead)
async def transition_status(
    scenario_id: UUID,
    body: ScenarioStatusUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Transition scenario status. Only TENANT_ADMIN can approve."""
    scenario = await service.transition_status(
        session, scenario_id, body.new_status, current_user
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
    action = await service.create_action(session, scenario_id, body, current_user)
    await session.commit()
    return action


@scenario_router.get(
    "/{scenario_id}/actions", response_model=list[ScenarioActionRead]
)
async def list_actions(
    scenario_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List all actions for a scenario."""
    return await service.list_actions(session, scenario_id)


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
    action = await service.update_action(
        session, scenario_id, action_id, body, current_user
    )
    await session.commit()
    return action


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
    await service.delete_action(session, scenario_id, action_id, current_user)
    await session.commit()
    return MessageResponse(detail="Action removed")
