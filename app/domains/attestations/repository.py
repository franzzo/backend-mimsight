"""Repository layer for AttestationCampaign and AttestationResponse (Phase 9A)."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.attestations.models import AttestationCampaign, AttestationResponse


# ─── AttestationCampaign ────────────────────────────────────────────────────


async def list_campaigns(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AttestationCampaign], int]:
    base = select(AttestationCampaign).where(AttestationCampaign.tenant_id == tenant_id)
    count_q = (
        select(func.count())
        .select_from(AttestationCampaign)
        .where(AttestationCampaign.tenant_id == tenant_id)
    )
    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(AttestationCampaign.created_at.desc()).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def get_campaign_by_id(
    session: AsyncSession, campaign_id: UUID
) -> AttestationCampaign | None:
    result = await session.execute(
        select(AttestationCampaign).where(
            AttestationCampaign.campaign_id == campaign_id
        )
    )
    return result.scalar_one_or_none()


async def create_campaign(
    session: AsyncSession, campaign: AttestationCampaign
) -> AttestationCampaign:
    session.add(campaign)
    await session.flush()
    return campaign


async def update_campaign(
    session: AsyncSession, campaign: AttestationCampaign, data: dict
) -> AttestationCampaign:
    for key, value in data.items():
        setattr(campaign, key, value)
    await session.flush()
    await session.refresh(campaign)
    return campaign


# ─── AttestationResponse ────────────────────────────────────────────────────


async def list_responses_for_campaign(
    session: AsyncSession, campaign_id: UUID
) -> list[AttestationResponse]:
    result = await session.execute(
        select(AttestationResponse)
        .where(AttestationResponse.campaign_id == campaign_id)
        .order_by(AttestationResponse.responded_at.asc())
    )
    return list(result.scalars().all())


async def list_responses_for_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> list[AttestationResponse]:
    result = await session.execute(
        select(AttestationResponse)
        .where(
            AttestationResponse.subscription_id == subscription_id,
            AttestationResponse.tenant_id == tenant_id,
        )
        .order_by(AttestationResponse.responded_at.desc())
    )
    return list(result.scalars().all())


async def get_latest_response_for_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> AttestationResponse | None:
    result = await session.execute(
        select(AttestationResponse)
        .where(
            AttestationResponse.subscription_id == subscription_id,
            AttestationResponse.tenant_id == tenant_id,
        )
        .order_by(AttestationResponse.responded_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def count_responses_for_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> int:
    count = await session.execute(
        select(func.count()).select_from(AttestationResponse).where(
            AttestationResponse.subscription_id == subscription_id,
            AttestationResponse.tenant_id == tenant_id,
        )
    )
    return count.scalar_one()


async def get_existing_response(
    session: AsyncSession,
    campaign_id: UUID,
    subscription_id: UUID,
    respondent_id: UUID,
) -> AttestationResponse | None:
    """Return the existing response for this (campaign, subscription, respondent) triple, if any."""
    result = await session.execute(
        select(AttestationResponse).where(
            AttestationResponse.campaign_id == campaign_id,
            AttestationResponse.subscription_id == subscription_id,
            AttestationResponse.respondent_id == respondent_id,
        ).limit(1)
    )
    return result.scalar_one_or_none()


async def create_response(
    session: AsyncSession, response: AttestationResponse
) -> AttestationResponse:
    session.add(response)
    await session.flush()
    return response
