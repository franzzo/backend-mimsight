"""Repository layer for NegotiationPlaybook, NegotiationEvent, NegotiationOutcome.

All SQL lives here.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.negotiation.models import (
    InstantiatedPlaybook,
    InstantiatedPlaybookStep,
    NegotiationEvent,
    NegotiationOutcome,
    NegotiationPlaybook,
)


# ─── NegotiationPlaybook ─────────────────────────────────────────────────────


async def list_playbooks(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    scenario_type: str | None = None,
    is_template: bool | None = None,
    vendor_id: UUID | None = None,
) -> tuple[list[NegotiationPlaybook], int]:
    base = select(NegotiationPlaybook).where(
        NegotiationPlaybook.tenant_id == tenant_id,
        NegotiationPlaybook.is_active.is_(True),
    )
    count_q = select(func.count()).select_from(NegotiationPlaybook).where(
        NegotiationPlaybook.tenant_id == tenant_id,
        NegotiationPlaybook.is_active.is_(True),
    )

    if search:
        pattern = f"%{search}%"
        base = base.where(NegotiationPlaybook.playbook_name.ilike(pattern))
        count_q = count_q.where(NegotiationPlaybook.playbook_name.ilike(pattern))

    if scenario_type:
        base = base.where(NegotiationPlaybook.scenario_type == scenario_type)
        count_q = count_q.where(NegotiationPlaybook.scenario_type == scenario_type)

    if is_template is not None:
        base = base.where(NegotiationPlaybook.is_template == is_template)
        count_q = count_q.where(NegotiationPlaybook.is_template == is_template)

    if vendor_id is not None:
        base = base.where(NegotiationPlaybook.vendor_id == vendor_id)
        count_q = count_q.where(NegotiationPlaybook.vendor_id == vendor_id)

    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(NegotiationPlaybook.playbook_name).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_playbook_by_id(
    session: AsyncSession, playbook_id: UUID, tenant_id: UUID
) -> NegotiationPlaybook | None:
    result = await session.execute(
        select(NegotiationPlaybook).where(
            NegotiationPlaybook.playbook_id == playbook_id,
            NegotiationPlaybook.tenant_id == tenant_id,
            NegotiationPlaybook.is_active.is_(True),
        )
    )
    return result.scalar_one_or_none()


async def get_system_templates(
    session: AsyncSession, tenant_id: UUID
) -> list[NegotiationPlaybook]:
    result = await session.execute(
        select(NegotiationPlaybook).where(
            NegotiationPlaybook.tenant_id == tenant_id,
            NegotiationPlaybook.is_template.is_(True),
            NegotiationPlaybook.is_active.is_(True),
        ).order_by(NegotiationPlaybook.playbook_name)
    )
    return list(result.scalars().all())


async def create_playbook(
    session: AsyncSession, playbook: NegotiationPlaybook
) -> NegotiationPlaybook:
    session.add(playbook)
    await session.flush()
    result = await session.execute(select(NegotiationPlaybook).where(NegotiationPlaybook.playbook_id == playbook.playbook_id))
    return result.scalar_one()


async def update_playbook(
    session: AsyncSession,
    playbook: NegotiationPlaybook,
    updates: dict,
) -> NegotiationPlaybook:
    for key, val in updates.items():
        setattr(playbook, key, val)
    await session.flush()
    await session.refresh(playbook)
    return playbook


async def delete_playbook(
    session: AsyncSession, playbook: NegotiationPlaybook
) -> None:
    playbook.is_active = False
    await session.flush()


# ─── NegotiationEvent ────────────────────────────────────────────────────────


async def list_events(
    session: AsyncSession,
    tenant_id: UUID,
    contract_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NegotiationEvent], int]:
    base = select(NegotiationEvent).where(
        NegotiationEvent.tenant_id == tenant_id,
        NegotiationEvent.contract_id == contract_id,
    )
    count_q = select(func.count()).select_from(NegotiationEvent).where(
        NegotiationEvent.tenant_id == tenant_id,
        NegotiationEvent.contract_id == contract_id,
    )
    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(NegotiationEvent.event_date.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_event_by_id(
    session: AsyncSession, event_id: UUID, tenant_id: UUID
) -> NegotiationEvent | None:
    result = await session.execute(
        select(NegotiationEvent).where(
            NegotiationEvent.event_id == event_id,
            NegotiationEvent.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def create_event(
    session: AsyncSession, event: NegotiationEvent
) -> NegotiationEvent:
    session.add(event)
    await session.flush()
    result = await session.execute(select(NegotiationEvent).where(NegotiationEvent.event_id == event.event_id))
    return result.scalar_one()


async def update_event(
    session: AsyncSession,
    event: NegotiationEvent,
    updates: dict,
) -> NegotiationEvent:
    for key, val in updates.items():
        setattr(event, key, val)
    await session.flush()
    await session.refresh(event)
    return event


async def get_recent_events(
    session: AsyncSession,
    tenant_id: UUID,
    contract_id: UUID,
    limit: int = 5,
) -> list[NegotiationEvent]:
    result = await session.execute(
        select(NegotiationEvent)
        .where(
            NegotiationEvent.tenant_id == tenant_id,
            NegotiationEvent.contract_id == contract_id,
        )
        .order_by(NegotiationEvent.event_date.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def count_events_for_contract(
    session: AsyncSession, tenant_id: UUID, contract_id: UUID
) -> int:
    result = await session.execute(
        select(func.count()).select_from(NegotiationEvent).where(
            NegotiationEvent.tenant_id == tenant_id,
            NegotiationEvent.contract_id == contract_id,
        )
    )
    return result.scalar_one()


async def get_events_by_scenario_id(
    session: AsyncSession, tenant_id: UUID, scenario_id: UUID
) -> list[NegotiationEvent]:
    """Return all negotiation events linked to a specific scenario."""
    result = await session.execute(
        select(NegotiationEvent)
        .where(
            NegotiationEvent.tenant_id == tenant_id,
            NegotiationEvent.linked_scenario_id == scenario_id,
            NegotiationEvent.deleted_at.is_(None),
        )
        .order_by(NegotiationEvent.event_date.desc())
    )
    return list(result.scalars().all())


async def count_events_for_contracts_batch(
    session: AsyncSession, tenant_id: UUID, contract_ids: list[UUID]
) -> dict[UUID, int]:
    """Return {contract_id: event_count} for a batch of contracts in a single query."""
    if not contract_ids:
        return {}
    result = await session.execute(
        select(
            NegotiationEvent.contract_id,
            func.count().label("cnt"),
        )
        .where(
            NegotiationEvent.tenant_id == tenant_id,
            NegotiationEvent.contract_id.in_(contract_ids),
            NegotiationEvent.deleted_at.is_(None),
        )
        .group_by(NegotiationEvent.contract_id)
    )
    return {row.contract_id: row.cnt for row in result.all()}


# ─── NegotiationOutcome ──────────────────────────────────────────────────────


async def list_outcomes(
    session: AsyncSession,
    tenant_id: UUID,
    contract_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NegotiationOutcome], int]:
    base = select(NegotiationOutcome).where(
        NegotiationOutcome.tenant_id == tenant_id,
        NegotiationOutcome.contract_id == contract_id,
    )
    count_q = select(func.count()).select_from(NegotiationOutcome).where(
        NegotiationOutcome.tenant_id == tenant_id,
        NegotiationOutcome.contract_id == contract_id,
    )
    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(NegotiationOutcome.negotiation_year.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_outcome_by_id(
    session: AsyncSession, outcome_id: UUID, tenant_id: UUID
) -> NegotiationOutcome | None:
    result = await session.execute(
        select(NegotiationOutcome).where(
            NegotiationOutcome.outcome_id == outcome_id,
            NegotiationOutcome.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def get_latest_outcome_for_contract(
    session: AsyncSession, tenant_id: UUID, contract_id: UUID
) -> NegotiationOutcome | None:
    result = await session.execute(
        select(NegotiationOutcome)
        .where(
            NegotiationOutcome.tenant_id == tenant_id,
            NegotiationOutcome.contract_id == contract_id,
        )
        .order_by(NegotiationOutcome.negotiation_year.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create_outcome(
    session: AsyncSession, outcome: NegotiationOutcome
) -> NegotiationOutcome:
    session.add(outcome)
    await session.flush()
    result = await session.execute(select(NegotiationOutcome).where(NegotiationOutcome.outcome_id == outcome.outcome_id))
    return result.scalar_one()



async def get_vendor_negotiation_outcomes(
    session: AsyncSession, tenant_id: UUID, vendor_id: UUID
) -> list[NegotiationOutcome]:
    result = await session.execute(
        select(NegotiationOutcome)
        .where(
            NegotiationOutcome.tenant_id == tenant_id,
            NegotiationOutcome.vendor_id == vendor_id,
        )
        .order_by(NegotiationOutcome.negotiation_year.desc())
    )
    return list(result.scalars().all())


async def get_all_outcomes_for_tenant(
    session: AsyncSession, tenant_id: UUID
) -> list[NegotiationOutcome]:
    """Retrieve all outcomes for leverage tactic effectiveness analysis."""
    result = await session.execute(
        select(NegotiationOutcome).where(
            NegotiationOutcome.tenant_id == tenant_id,
        )
    )
    return list(result.scalars().all())


# ─── InstantiatedPlaybook ──────────────────────────────────────────────────


async def create_instantiated_playbook(
    session: AsyncSession, instance: InstantiatedPlaybook
) -> InstantiatedPlaybook:
    session.add(instance)
    await session.flush()
    result = await session.execute(
        select(InstantiatedPlaybook).where(
            InstantiatedPlaybook.instantiated_playbook_id == instance.instantiated_playbook_id
        )
    )
    return result.scalar_one()


async def get_instantiated_playbook_by_id(
    session: AsyncSession, instance_id: UUID, tenant_id: UUID
) -> InstantiatedPlaybook | None:
    result = await session.execute(
        select(InstantiatedPlaybook).where(
            InstantiatedPlaybook.instantiated_playbook_id == instance_id,
            InstantiatedPlaybook.tenant_id == tenant_id,
            InstantiatedPlaybook.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def list_instantiated_playbooks(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    contract_id: UUID | None = None,
    playbook_id: UUID | None = None,
    status: str | None = None,
) -> tuple[list[InstantiatedPlaybook], int]:
    base = select(InstantiatedPlaybook).where(
        InstantiatedPlaybook.tenant_id == tenant_id,
        InstantiatedPlaybook.deleted_at.is_(None),
    )
    count_q = select(func.count()).select_from(InstantiatedPlaybook).where(
        InstantiatedPlaybook.tenant_id == tenant_id,
        InstantiatedPlaybook.deleted_at.is_(None),
    )

    if contract_id is not None:
        base = base.where(InstantiatedPlaybook.contract_id == contract_id)
        count_q = count_q.where(InstantiatedPlaybook.contract_id == contract_id)

    if playbook_id is not None:
        base = base.where(InstantiatedPlaybook.playbook_id == playbook_id)
        count_q = count_q.where(InstantiatedPlaybook.playbook_id == playbook_id)

    if status:
        base = base.where(InstantiatedPlaybook.status == status)
        count_q = count_q.where(InstantiatedPlaybook.status == status)

    total = (await session.execute(count_q)).scalar_one()
    items = (
        await session.execute(
            base.order_by(InstantiatedPlaybook.created_at.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def get_instantiated_playbooks_by_contract(
    session: AsyncSession, tenant_id: UUID, contract_id: UUID
) -> list[InstantiatedPlaybook]:
    result = await session.execute(
        select(InstantiatedPlaybook).where(
            InstantiatedPlaybook.tenant_id == tenant_id,
            InstantiatedPlaybook.contract_id == contract_id,
            InstantiatedPlaybook.deleted_at.is_(None),
        ).order_by(InstantiatedPlaybook.created_at.desc())
    )
    return list(result.scalars().all())


async def get_instantiated_playbooks_by_playbook(
    session: AsyncSession, tenant_id: UUID, playbook_id: UUID
) -> list[InstantiatedPlaybook]:
    result = await session.execute(
        select(InstantiatedPlaybook).where(
            InstantiatedPlaybook.tenant_id == tenant_id,
            InstantiatedPlaybook.playbook_id == playbook_id,
            InstantiatedPlaybook.deleted_at.is_(None),
        ).order_by(InstantiatedPlaybook.created_at.desc())
    )
    return list(result.scalars().all())


async def get_instantiated_step(
    session: AsyncSession, instance_id: UUID, step_order: int, tenant_id: UUID
) -> InstantiatedPlaybookStep | None:
    result = await session.execute(
        select(InstantiatedPlaybookStep).where(
            InstantiatedPlaybookStep.instantiated_playbook_id == instance_id,
            InstantiatedPlaybookStep.step_order == step_order,
            InstantiatedPlaybookStep.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def update_instantiated_step(
    session: AsyncSession,
    step: InstantiatedPlaybookStep,
    updates: dict,
) -> InstantiatedPlaybookStep:
    for key, val in updates.items():
        setattr(step, key, val)
    await session.flush()
    await session.refresh(step)
    return step
