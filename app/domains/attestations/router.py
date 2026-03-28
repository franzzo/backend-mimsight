"""Routers for AttestationCampaign and AttestationResponse (Phase 9A)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.exceptions import BusinessRuleViolation
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.attestations import recipient_service, service
from app.domains.attestations.schemas import (
    AlternativeProductSignal,
    AttestationCampaignCreate,
    AttestationCampaignRead,
    AttestationCampaignSummaryRead,
    AttestationCampaignUpdate,
    AttestationResponseCreate,
    AttestationResponseRead,
    AttestationResponseUpdate,
    AttestationSignalRead,
    CampaignRecipientsRead,
    MySurveyRead,
    RecipientTrackingRead,
)
from app.domains.attestations.usage_pipeline import UsageSyncResult
from app.shared.enums import AttestationCampaignStatus
from app.shared.schemas import MessageResponse, PaginatedResponse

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
    return await service.get_campaign(session, campaign.campaign_id)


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
    return await service.get_campaign(session, campaign.campaign_id)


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
    return await service.get_response(session, response.response_id)


@attestation_router.put(
    "/campaigns/{campaign_id}/responses/{response_id}",
    response_model=AttestationResponseRead,
)
async def update_response(
    campaign_id: UUID,
    response_id: UUID,
    body: AttestationResponseUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 4: Update an existing attestation response (original respondent only, campaign must be ACTIVE)."""
    response = await service.update_response(
        session, campaign_id, response_id, body, current_user
    )
    await session.commit()
    return await service.get_response(session, response.response_id)


@attestation_router.get(
    "/campaigns/{campaign_id}/alternative-product-signals",
    response_model=list[AlternativeProductSignal],
)
async def get_alternative_product_signals(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 4: Return user-reported product substitutability signals for a campaign's subscriptions."""
    campaign = await service.get_campaign(session, campaign_id)
    campaign_subscription_ids = [UUID(s) for s in campaign.target_subscriptions]
    from app.domains.attestations import repository as repo
    return await repo.get_alternative_product_signals(
        session,
        tenant_id=current_user.tenant_id,
        subscription_ids=campaign_subscription_ids,
    )


@attestation_router.get(
    "/alternative-product-signals",
    response_model=list[AlternativeProductSignal],
)
async def get_all_alternative_product_signals(
    subscription_id: UUID | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 4: Return all alternative product signals for the tenant, optionally filtered by subscription."""
    from app.domains.attestations import repository as repo
    return await repo.get_alternative_product_signals(
        session,
        tenant_id=current_user.tenant_id,
        subscription_ids=[subscription_id] if subscription_id is not None else None,
    )


@attestation_router.get(
    "/campaigns/{campaign_id}/recipients", response_model=CampaignRecipientsRead
)
async def get_campaign_recipients(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 1: Preview resolved recipients for a campaign (before or after activation)."""
    campaign = await service.get_campaign(session, campaign_id)
    recipients = await recipient_service.resolve_campaign_recipients(
        session,
        target_subscriptions=campaign.target_subscriptions,
        target_business_units=campaign.target_business_units,
        tenant_id=current_user.tenant_id,
    )
    return CampaignRecipientsRead(
        campaign_id=campaign_id,
        total_recipients=len(recipients),
        recipients=recipients,
    )


@attestation_router.get("/my-surveys", response_model=list[MySurveyRead])
async def get_my_surveys(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 2: Return campaigns where the current user is a recipient with subscription-level progress."""
    return await service.get_my_surveys(session, current_user)


@attestation_router.get(
    "/campaigns/{campaign_id}/recipient-tracking", response_model=RecipientTrackingRead
)
async def get_recipient_tracking(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 2: Get detailed recipient tracking for campaign management view."""
    return await service.get_recipient_tracking(session, campaign_id, current_user)


@attestation_router.post(
    "/campaigns/{campaign_id}/remind", response_model=MessageResponse
)
async def remind_non_respondents(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 2: Re-send survey notifications to recipients who have not yet responded."""
    result = await service.remind_non_respondents(session, campaign_id, current_user)
    await session.commit()
    return MessageResponse(
        detail=f"Reminders sent to {result['sent']} recipient(s) ({result['pending_count']} pending)."
    )


@attestation_router.post(
    "/campaigns/{campaign_id}/sync-usage",
    response_model=UsageSyncResult,
)
async def sync_campaign_usage(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Phase 3: Manually trigger usage sync for a closed campaign.

    Aggregates attestation responses and creates UsageRecords in the usage domain.
    Idempotent — safe to call multiple times.
    Requires PROCUREMENT_MANAGER role.
    """
    campaign = await service.get_campaign(session, campaign_id)

    if campaign.status != AttestationCampaignStatus.CLOSED:
        raise BusinessRuleViolation(
            "ATTESTATION-NOT-CLOSED",
            f"Campaign must be CLOSED to sync usage (current status: '{campaign.status.value}').",
        )

    from app.domains.attestations.usage_pipeline import sync_campaign_to_usage
    result = await sync_campaign_to_usage(session, campaign, current_user)
    await session.commit()
    return result


@attestation_router.delete(
    "/campaigns/{campaign_id}", response_model=MessageResponse
)
async def delete_campaign(
    campaign_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await service.delete_campaign(session, campaign_id, current_user)
    await session.commit()
    return MessageResponse(detail="Campaign deleted")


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
