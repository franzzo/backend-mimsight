"""Routers for AttestationCampaign and AttestationResponse (Phase 9A)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.security import CurrentUser, get_current_user
from app.domains.attestations import service
from app.domains.attestations.schemas import (
    AttestationCampaignCreate,
    AttestationCampaignRead,
    AttestationCampaignSummaryRead,
    AttestationCampaignUpdate,
    AttestationResponseCreate,
    AttestationResponseRead,
    AttestationSignalRead,
)
from app.shared.schemas import PaginatedResponse

attestation_router = APIRouter(prefix="/attestations", tags=["attestations"])


@attestation_router.post(
    "/campaigns", response_model=AttestationCampaignRead, status_code=201
)
async def create_campaign(
    body: AttestationCampaignCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Create a new attestation campaign."""
    campaign = await service.create_campaign(session, body, current_user)
    await session.commit()
    return campaign


@attestation_router.get(
    "/campaigns", response_model=PaginatedResponse[AttestationCampaignRead]
)
async def list_campaigns(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: List attestation campaigns for the current tenant."""
    items, total = await service.list_campaigns(
        session, current_user, limit=limit, offset=offset,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@attestation_router.get(
    "/campaigns/{campaign_id}", response_model=AttestationCampaignRead
)
async def get_campaign(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Get a single attestation campaign by ID."""
    return await service.get_campaign(session, campaign_id)


@attestation_router.get(
    "/campaigns/{campaign_id}/responses", response_model=list[AttestationResponseRead]
)
async def list_campaign_responses(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: List all responses submitted for a campaign."""
    # get_campaign raises EntityNotFound if the campaign doesn't exist / belong to tenant
    await service.get_campaign(session, campaign_id)
    return await service.list_responses(session, campaign_id)


@attestation_router.patch(
    "/campaigns/{campaign_id}", response_model=AttestationCampaignRead
)
async def update_campaign(
    campaign_id: UUID,
    body: AttestationCampaignUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Update an attestation campaign (e.g. activate, close)."""
    campaign = await service.update_campaign_status(
        session, campaign_id, body, current_user
    )
    await session.commit()
    return campaign


@attestation_router.get(
    "/campaigns/{campaign_id}/summary", response_model=AttestationCampaignSummaryRead
)
async def get_campaign_summary(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Get aggregated response rates and sentiment for a campaign."""
    result = await service.get_campaign_summary(session, campaign_id, current_user)
    return AttestationCampaignSummaryRead(**result)


@attestation_router.post(
    "/campaigns/{campaign_id}/respond",
    response_model=AttestationResponseRead,
    status_code=201,
)
async def submit_response(
    campaign_id: UUID,
    body: AttestationResponseCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Submit a business user attestation response."""
    response = await service.submit_response(session, campaign_id, body, current_user)
    await session.commit()
    return response


@attestation_router.get(
    "/signal/{subscription_id}", response_model=AttestationSignalRead
)
async def get_attestation_signal(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 9A: Get the latest attestation signal for a subscription."""
    result = await service.get_attestation_signal(
        session, subscription_id, current_user
    )
    return AttestationSignalRead(**result)
