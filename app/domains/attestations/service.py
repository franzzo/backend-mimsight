"""AttestationService — attestation campaign business logic (Phase 9A).

Implements:
- create_campaign: create and optionally send notifications
- submit_response: record a business user's attestation response
- get_campaign_summary: aggregated response rates and sentiment
- get_attestation_signal: latest attestation data for a subscription
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.attestations import repository as repo
from app.domains.attestations.models import AttestationCampaign, AttestationResponse
from app.domains.attestations.schemas import (
    AttestationCampaignCreate,
    AttestationCampaignUpdate,
    AttestationResponseCreate,
)
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import AccessFrequency, AttestationCampaignStatus, CriticalityAssessment, RenewalRecommendation


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ─── Campaign CRUD ──────────────────────────────────────────────────────────


async def list_campaigns(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AttestationCampaign], int]:
    return await repo.list_campaigns(
        session, current_user.tenant_id, limit=limit, offset=offset,
    )


async def get_campaign(
    session: AsyncSession, campaign_id: UUID
) -> AttestationCampaign:
    campaign = await repo.get_campaign_by_id(session, campaign_id)
    if not campaign:
        raise EntityNotFound("AttestationCampaign", campaign_id)
    return campaign


async def list_responses(
    session: AsyncSession,
    campaign_id: UUID,
) -> list[AttestationResponse]:
    """Return all attestation responses for a given campaign."""
    return await repo.list_responses_for_campaign(session, campaign_id)


async def create_campaign(
    session: AsyncSession,
    data: AttestationCampaignCreate,
    current_user: CurrentUser,
) -> AttestationCampaign:
    # Validate subscription IDs are strings for ARRAY storage
    target_sub_strs = [str(uid) for uid in data.target_subscriptions]
    target_bu_strs = (
        [str(uid) for uid in data.target_business_units]
        if data.target_business_units is not None
        else None
    )

    campaign = AttestationCampaign(
        tenant_id=current_user.tenant_id,
        campaign_name=data.campaign_name,
        campaign_type=data.campaign_type,
        created_by=current_user.user_id,
        target_subscriptions=target_sub_strs,
        target_business_units=target_bu_strs,
        due_date=data.due_date,
        status=AttestationCampaignStatus.DRAFT,
        response_count=0,
        total_recipients=data.total_recipients,
        notes=data.notes,
    )
    campaign = await repo.create_campaign(session, campaign)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="attestation_campaign.create",
        entity_type="ATTESTATION_CAMPAIGN",
        entity_id=campaign.campaign_id,
        new_values=model_to_dict(campaign),
    )
    return campaign


async def update_campaign_status(
    session: AsyncSession,
    campaign_id: UUID,
    data: AttestationCampaignUpdate,
    current_user: CurrentUser,
) -> AttestationCampaign:
    campaign = await get_campaign(session, campaign_id)
    old = model_to_dict(campaign)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return campaign
    campaign = await repo.update_campaign(session, campaign, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="attestation_campaign.update",
        entity_type="ATTESTATION_CAMPAIGN",
        entity_id=campaign_id,
        old_values=old,
        new_values=model_to_dict(campaign),
    )
    return campaign


# ─── Response Submission ─────────────────────────────────────────────────────


async def submit_response(
    session: AsyncSession,
    campaign_id: UUID,
    data: AttestationResponseCreate,
    current_user: CurrentUser,
) -> AttestationResponse:
    """Record a business user's attestation response for a subscription."""
    campaign = await get_campaign(session, campaign_id)

    if campaign.status != AttestationCampaignStatus.ACTIVE:
        raise BusinessRuleViolation(
            "ATTESTATION-CAMPAIGN-NOT-ACTIVE",
            f"Campaign is in status '{campaign.status.value}' — only ACTIVE campaigns accept responses.",
        )

    if str(data.subscription_id) not in campaign.target_subscriptions:
        raise BusinessRuleViolation(
            "ATTESTATION-SUBSCRIPTION-NOT-IN-CAMPAIGN",
            f"Subscription {data.subscription_id} is not part of this campaign.",
        )

    existing = await repo.get_existing_response(
        session, campaign_id, data.subscription_id, current_user.user_id
    )
    if existing:
        raise BusinessRuleViolation(
            "ATTESTATION-DUPLICATE-RESPONSE",
            f"You have already submitted a response for subscription {data.subscription_id} "
            "in this campaign.",
        )

    response = AttestationResponse(
        tenant_id=current_user.tenant_id,
        campaign_id=campaign_id,
        subscription_id=data.subscription_id,
        respondent_id=current_user.user_id,
        usage_frequency=data.usage_frequency,
        criticality_assessment=data.criticality_assessment,
        renewal_recommendation=data.renewal_recommendation,
        comments=data.comments,
        responded_at=_utcnow(),
    )
    response = await repo.create_response(session, response)

    # Increment response count
    await repo.update_campaign(session, campaign, {
        "response_count": campaign.response_count + 1,
    })

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="attestation_response.submit",
        entity_type="ATTESTATION_RESPONSE",
        entity_id=response.response_id,
        new_values={
            "campaign_id": str(campaign_id),
            "subscription_id": str(data.subscription_id),
            "usage_frequency": data.usage_frequency.value,
            "criticality_assessment": data.criticality_assessment.value,
        },
    )
    return response


# ─── Summary & Signal ────────────────────────────────────────────────────────


async def get_campaign_summary(
    session: AsyncSession,
    campaign_id: UUID,
    current_user: CurrentUser,
) -> dict:
    """Compute aggregated response rates and sentiment for a campaign."""
    campaign = await get_campaign(session, campaign_id)
    responses = await repo.list_responses_for_campaign(session, campaign_id)

    freq_counts = {f.value: 0 for f in AccessFrequency}
    crit_counts = {c.value: 0 for c in CriticalityAssessment}
    rec_counts = {r.value: 0 for r in RenewalRecommendation}

    for r in responses:
        freq_key = r.usage_frequency.value if hasattr(r.usage_frequency, "value") else r.usage_frequency
        crit_key = r.criticality_assessment.value if hasattr(r.criticality_assessment, "value") else r.criticality_assessment
        rec_key = r.renewal_recommendation.value if hasattr(r.renewal_recommendation, "value") else r.renewal_recommendation
        if freq_key in freq_counts:
            freq_counts[freq_key] += 1
        if crit_key in crit_counts:
            crit_counts[crit_key] += 1
        if rec_key and rec_key in rec_counts:
            rec_counts[rec_key] += 1

    rate_pct = None
    if campaign.total_recipients and campaign.total_recipients > 0:
        rate_pct = round((campaign.response_count / campaign.total_recipients) * 100, 1)

    return {
        "campaign_id": campaign.campaign_id,
        "campaign_name": campaign.campaign_name,
        "campaign_type": campaign.campaign_type.value if hasattr(campaign.campaign_type, "value") else campaign.campaign_type,
        "status": campaign.status.value if hasattr(campaign.status, "value") else campaign.status,
        "due_date": campaign.due_date,
        "response_count": campaign.response_count,
        "total_recipients": campaign.total_recipients,
        "response_rate_pct": rate_pct,
        "usage_frequency_breakdown": {
            "daily": freq_counts.get(AccessFrequency.DAILY.value, 0),
            "weekly": freq_counts.get(AccessFrequency.WEEKLY.value, 0),
            "monthly": freq_counts.get(AccessFrequency.MONTHLY.value, 0),
            "rarely": freq_counts.get(AccessFrequency.RARELY.value, 0),
            "never": freq_counts.get(AccessFrequency.NEVER.value, 0),
        },
        "criticality_breakdown": {
            "mission_critical": crit_counts.get(CriticalityAssessment.MISSION_CRITICAL.value, 0),
            "important": crit_counts.get(CriticalityAssessment.IMPORTANT.value, 0),
            "nice_to_have": crit_counts.get(CriticalityAssessment.NICE_TO_HAVE.value, 0),
            "not_needed": crit_counts.get(CriticalityAssessment.NOT_NEEDED.value, 0),
        },
        "recommendation_breakdown": {
            "renew": rec_counts.get(RenewalRecommendation.RENEW.value, 0),
            "renegotiate": rec_counts.get(RenewalRecommendation.RENEGOTIATE.value, 0),
            "cancel": rec_counts.get(RenewalRecommendation.CANCEL.value, 0),
            "unsure": rec_counts.get(RenewalRecommendation.UNSURE.value, 0),
        },
        "responses": responses,
    }


async def get_attestation_signal(
    session: AsyncSession,
    subscription_id: UUID,
    current_user: CurrentUser,
) -> dict:
    """Latest attestation data for a subscription (across all campaigns)."""
    latest = await repo.get_latest_response_for_subscription(
        session, subscription_id, current_user.tenant_id,
    )
    total_count = await repo.count_responses_for_subscription(
        session, subscription_id, current_user.tenant_id,
    )

    if latest is None:
        return {
            "subscription_id": subscription_id,
            "latest_campaign_id": None,
            "latest_campaign_name": None,
            "last_updated": None,
            "dominant_usage_frequency": None,
            "dominant_criticality": None,
            "dominant_recommendation": None,
            "response_count": total_count,
        }

    freq_val = latest.usage_frequency.value if hasattr(latest.usage_frequency, "value") else latest.usage_frequency
    crit_val = latest.criticality_assessment.value if hasattr(latest.criticality_assessment, "value") else latest.criticality_assessment
    rec_val = latest.renewal_recommendation.value if hasattr(latest.renewal_recommendation, "value") else latest.renewal_recommendation

    return {
        "subscription_id": subscription_id,
        "latest_campaign_id": latest.campaign_id,
        "latest_campaign_name": latest.campaign.campaign_name if latest.campaign else None,
        "last_updated": latest.responded_at,
        "dominant_usage_frequency": freq_val,
        "dominant_criticality": crit_val,
        "dominant_recommendation": rec_val,
        "response_count": total_count,
    }
