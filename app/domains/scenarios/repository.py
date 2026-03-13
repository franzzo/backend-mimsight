"""Repository layer for OptimisationScenario and ScenarioAction.

All SQL lives here.
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domains.contracts.models import Subscription  # cross-domain JOIN dependency
from app.domains.scenarios.models import OptimisationScenario, ScenarioAction
from app.shared.enums import ScenarioStatus

SCENARIO_SORT_COLUMNS = {
    "scenario_name": OptimisationScenario.scenario_name,
    "scenario_status": OptimisationScenario.scenario_status,
    "scenario_type": OptimisationScenario.scenario_type,
    "estimated_annual_savings": OptimisationScenario.estimated_annual_savings,
    "current_annual_cost": OptimisationScenario.current_annual_cost,
    "created_at": OptimisationScenario.created_at,
    "updated_at": OptimisationScenario.updated_at,
}


# ─── Scenario CRUD ─────────────────────────────────────────────────────────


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
) -> tuple[list[OptimisationScenario], int]:
    base = select(OptimisationScenario)
    count_q = select(func.count()).select_from(OptimisationScenario)

    # By default, exclude archived scenarios (soft-delete equivalent)
    if not include_archived:
        base = base.where(
            OptimisationScenario.scenario_status != ScenarioStatus.ARCHIVED,
        )
        count_q = count_q.where(
            OptimisationScenario.scenario_status != ScenarioStatus.ARCHIVED,
        )

    # BU scoping: show scenarios the user created OR that have actions in their BU scope
    if bu_ids is not None:
        action_bu_subquery = (
            select(ScenarioAction.scenario_id)
            .where(ScenarioAction.affected_business_unit_id.in_(bu_ids))
            .distinct()
        )
        bu_or_creator = or_(
            OptimisationScenario.scenario_id.in_(action_bu_subquery),
            OptimisationScenario.created_by == current_user_id,
        )
        base = base.where(bu_or_creator)
        count_q = count_q.where(bu_or_creator)

    if status:
        base = base.where(OptimisationScenario.scenario_status == status)
        count_q = count_q.where(OptimisationScenario.scenario_status == status)

    if scenario_type:
        base = base.where(OptimisationScenario.scenario_type == scenario_type)
        count_q = count_q.where(OptimisationScenario.scenario_type == scenario_type)

    if creator_id:
        base = base.where(OptimisationScenario.created_by == creator_id)
        count_q = count_q.where(OptimisationScenario.created_by == creator_id)

    if search:
        pattern = f"%{search}%"
        filt = or_(
            OptimisationScenario.scenario_name.ilike(pattern),
            OptimisationScenario.scenario_description.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    if contract_id is not None:
        sub_ids = (
            select(Subscription.subscription_id)
            .where(
                Subscription.contract_id == contract_id,
                Subscription.deleted_at.is_(None),
            )
        )
        contract_filter = OptimisationScenario.scenario_id.in_(
            select(ScenarioAction.scenario_id)
            .where(ScenarioAction.subscription_id.in_(sub_ids))
            .distinct()
        )
        base = base.where(contract_filter)
        count_q = count_q.where(contract_filter)

    sort_col = SCENARIO_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = OptimisationScenario.updated_at.desc()

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(order).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_scenario_by_id(
    session: AsyncSession, scenario_id: UUID
) -> OptimisationScenario | None:
    result = await session.execute(
        select(OptimisationScenario).where(
            OptimisationScenario.scenario_id == scenario_id,
        )
    )
    return result.scalar_one_or_none()


async def create_scenario(
    session: AsyncSession, scenario: OptimisationScenario
) -> OptimisationScenario:
    session.add(scenario)
    await session.flush()
    return scenario


async def update_scenario(
    session: AsyncSession, scenario: OptimisationScenario, data: dict
) -> OptimisationScenario:
    for key, value in data.items():
        setattr(scenario, key, value)
    await session.flush()
    await session.refresh(scenario)
    return scenario


# ─── ScenarioAction CRUD ──────────────────────────────────────────────────


async def list_actions_for_scenario(
    session: AsyncSession,
    scenario_id: UUID,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[ScenarioAction]:
    stmt = (
        select(ScenarioAction)
        .where(
            ScenarioAction.scenario_id == scenario_id,
            ScenarioAction.deleted_at.is_(None),
        )
        .order_by(ScenarioAction.created_at.asc())
    )
    if bu_ids is not None:
        stmt = stmt.where(
            or_(
                ScenarioAction.affected_business_unit_id.in_(bu_ids),
                ScenarioAction.affected_business_unit_id.is_(None),
            )
        )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_action_by_id(
    session: AsyncSession,
    scenario_id: UUID,
    action_id: UUID,
) -> ScenarioAction | None:
    result = await session.execute(
        select(ScenarioAction).where(
            ScenarioAction.action_id == action_id,
            ScenarioAction.scenario_id == scenario_id,
            ScenarioAction.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_action(
    session: AsyncSession, action: ScenarioAction
) -> ScenarioAction:
    session.add(action)
    await session.flush()
    return action


async def update_action(
    session: AsyncSession, action: ScenarioAction, data: dict
) -> ScenarioAction:
    for key, value in data.items():
        setattr(action, key, value)
    await session.flush()
    await session.refresh(action)
    return action


async def delete_action(
    session: AsyncSession, action: ScenarioAction
) -> None:
    action.deleted_at = datetime.now(timezone.utc)
    await session.flush()
