"""Routers for NegotiationPlaybook, NegotiationEvent, NegotiationOutcome."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.dependencies import get_current_tenant_session
from app.core.security import CurrentUser, get_current_user
from app.domains.negotiation import service
from app.domains.negotiation.schemas import (
    BatnaScoreRead,
    InstantiatePlaybookRequest,
    InstantiatedPlaybookRead,
    LeverageEffectivenessRead,
    NegotiationEventCreate,
    NegotiationEventRead,
    NegotiationEventUpdate,
    NegotiationOutcomeCreate,
    NegotiationOutcomeRead,
    NegotiationOutcomeUpdate,
    NegotiationPlaybookCreate,
    NegotiationPlaybookRead,
    NegotiationPlaybookUpdate,
    RenewalDecisionPackRead,
    VendorNegotiationSummary,
)
from app.shared.schemas import MessageResponse, PaginatedResponse

# ─── Negotiation Playbook Router ─────────────────────────────────────────────

negotiation_router = APIRouter(prefix="/negotiation", tags=["negotiation"])


@negotiation_router.get("/playbooks", response_model=PaginatedResponse[NegotiationPlaybookRead])
async def list_playbooks(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    scenario_type: str | None = None,
    is_template: bool | None = None,
    vendor_id: UUID | None = None,
):
    """List negotiation playbooks for the current tenant."""
    items, total = await service.list_playbooks(
        session, current_user,
        limit=limit, offset=offset,
        scenario_type=scenario_type, is_template=is_template, vendor_id=vendor_id,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@negotiation_router.get(
    "/playbooks/templates", response_model=list[NegotiationPlaybookRead]
)
async def get_system_templates(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List system-provided negotiation playbook templates."""
    return await service.get_system_templates(session, current_user)


@negotiation_router.post(
    "/playbooks", response_model=NegotiationPlaybookRead, status_code=201
)
async def create_playbook(
    body: NegotiationPlaybookCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Create a new negotiation playbook."""
    playbook = await service.create_playbook(session, body, current_user)
    await session.commit()
    return playbook


@negotiation_router.put(
    "/playbooks/{playbook_id}", response_model=NegotiationPlaybookRead
)
async def update_playbook(
    playbook_id: UUID,
    body: NegotiationPlaybookUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a negotiation playbook."""
    playbook = await service.update_playbook(session, playbook_id, body, current_user)
    await session.commit()
    return playbook


@negotiation_router.delete(
    "/playbooks/{playbook_id}", response_model=MessageResponse
)
async def delete_playbook(
    playbook_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Deactivate a negotiation playbook."""
    await service.delete_playbook(session, playbook_id, current_user)
    await session.commit()
    return MessageResponse(detail="Playbook deactivated")


@negotiation_router.post(
    "/playbooks/{playbook_id}/instantiate", response_model=InstantiatedPlaybookRead
)
async def instantiate_playbook(
    playbook_id: UUID,
    body: InstantiatePlaybookRequest,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Compute a concrete action timeline by applying a playbook to a contract.

    Takes the playbook's milestone-relative steps and the contract's end date,
    returning each step with a computed action_date. Read-only — nothing is stored.
    """
    return await service.instantiate_playbook(
        session, playbook_id, body.contract_id, current_user
    )


@negotiation_router.get(
    "/leverage-effectiveness", response_model=LeverageEffectivenessRead
)
async def get_leverage_effectiveness(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Analyse which leverage tactics have historically worked best."""
    return await service.get_leverage_tactic_effectiveness(session, current_user)


# ─── Contract-Scoped Negotiation Endpoints ───────────────────────────────────

contract_negotiation_router = APIRouter(
    prefix="/contracts/{contract_id}", tags=["negotiation"]
)


@contract_negotiation_router.get(
    "/negotiations", response_model=PaginatedResponse[NegotiationEventRead]
)
async def list_negotiation_events(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List negotiation events for a contract."""
    items, total = await service.list_events(
        session, current_user, contract_id, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@contract_negotiation_router.post(
    "/negotiations", response_model=NegotiationEventRead, status_code=201
)
async def create_negotiation_event(
    contract_id: UUID,
    body: NegotiationEventCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Record a negotiation event for a contract."""
    event = await service.create_event(session, contract_id, body, current_user)
    await session.commit()
    return event


@contract_negotiation_router.put(
    "/negotiations/{event_id}", response_model=NegotiationEventRead
)
async def update_negotiation_event(
    contract_id: UUID,
    event_id: UUID,
    body: NegotiationEventUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a negotiation event."""
    event = await service.update_event(session, event_id, contract_id, body, current_user)
    await session.commit()
    return event


@contract_negotiation_router.get(
    "/negotiation-outcomes", response_model=PaginatedResponse[NegotiationOutcomeRead]
)
async def list_negotiation_outcomes(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List negotiation outcomes for a contract."""
    items, total = await service.list_outcomes(
        session, current_user, contract_id, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@contract_negotiation_router.post(
    "/negotiation-outcomes", response_model=NegotiationOutcomeRead, status_code=201
)
async def create_negotiation_outcome(
    contract_id: UUID,
    body: NegotiationOutcomeCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Record a negotiation outcome for a contract."""
    outcome = await service.create_outcome(session, contract_id, body, current_user)
    await session.commit()
    return outcome


@contract_negotiation_router.put(
    "/negotiation-outcomes/{outcome_id}", response_model=NegotiationOutcomeRead
)
async def update_negotiation_outcome(
    contract_id: UUID,
    outcome_id: UUID,
    body: NegotiationOutcomeUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update a negotiation outcome."""
    outcome = await service.update_outcome(session, outcome_id, contract_id, body, current_user)
    await session.commit()
    return outcome


@contract_negotiation_router.get(
    "/batna-score", response_model=BatnaScoreRead
)
async def get_batna_score(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Compute BATNA strength for a contract renewal."""
    return await service.compute_batna_score(session, contract_id, current_user)


@contract_negotiation_router.get(
    "/renewal-decision-pack", response_model=RenewalDecisionPackRead
)
async def get_renewal_decision_pack(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get aggregated renewal decision data for a contract."""
    return await service.get_renewal_decision_pack(session, contract_id, current_user)


# ─── Vendor Negotiation Summary ──────────────────────────────────────────────

vendor_negotiation_router = APIRouter(
    prefix="/vendors/{vendor_id}", tags=["negotiation"]
)


@vendor_negotiation_router.get(
    "/negotiation-summary", response_model=VendorNegotiationSummary
)
async def get_vendor_negotiation_summary(
    vendor_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Summarise negotiation history for a vendor across all contracts."""
    return await service.get_vendor_negotiation_summary(session, vendor_id, current_user)
