"""AttestationService — attestation campaign business logic (Phase 9A).

Implements:
- create_campaign: create and optionally send notifications
- submit_response: record a business user's attestation response
- get_campaign_summary: aggregated response rates and sentiment
- get_attestation_signal: latest attestation data for a subscription
- get_my_surveys: DATA_USER view of pending survey campaigns (Phase 2)
- get_recipient_tracking: campaign management tracking view (Phase 2)
- remind_non_respondents: in-app notifications for pending recipients (Phase 2)
- update_response: allow original respondent to update their response (Phase 4)
- get_cancel_signals: attestation-derived cancel recommendations (Phase 5)
"""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser
from app.domains.attestations import repository as repo
from app.domains.attestations.models import AttestationCampaign, AttestationResponse
from app.domains.attestations.schemas import (
    AttestationCampaignCreate,
    AttestationCampaignRead,
    AttestationCampaignUpdate,
    AttestationResponseCreate,
    AttestationResponseRead,
    AttestationResponseUpdate,
    CancelSignal,
    CriticalityDivergenceAlert,
    MySurveyRead,
    MySurveySubscription,
    RecipientTrackingEntry,
    RecipientTrackingRead,
)
from app.shared.audit import model_to_dict, write_audit_log
from app.shared.enums import (
    AccessFrequency,
    AlertChannel,
    AlertPriority,
    AttestationCampaignStatus,
    CriticalityAssessment,
    DigestSchedule,
    NotificationType,
    RenewalRecommendation,
)

VALID_TRANSITIONS: dict[AttestationCampaignStatus, set[AttestationCampaignStatus]] = {
    AttestationCampaignStatus.DRAFT: {AttestationCampaignStatus.ACTIVE, AttestationCampaignStatus.CANCELLED},
    AttestationCampaignStatus.ACTIVE: {AttestationCampaignStatus.CLOSED, AttestationCampaignStatus.CANCELLED},
    AttestationCampaignStatus.CLOSED: set(),      # terminal state
    AttestationCampaignStatus.CANCELLED: set(),   # terminal state
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ─── Campaign CRUD ──────────────────────────────────────────────────────────


async def list_campaigns(
    session: AsyncSession,
    current_user: CurrentUser,
    *,
    limit: int = 50,
    offset: int = 0,
):
    return await repo.list_campaigns_read(
        session, current_user.tenant_id, limit=limit, offset=offset,
    )


async def get_campaign(
    session: AsyncSession, campaign_id: UUID
) -> AttestationCampaign:
    campaign = await repo.get_campaign_by_id(session, campaign_id)
    if not campaign:
        raise EntityNotFound("AttestationCampaign", campaign_id)
    return campaign


async def get_campaign_read(
    session: AsyncSession, campaign_id: UUID
) -> AttestationCampaignRead:
    """Return enriched AttestationCampaignRead — ORM must not cross the service boundary."""
    read = await repo.get_campaign_read(session, campaign_id)
    if not read:
        raise EntityNotFound("AttestationCampaign", campaign_id)
    return read


async def get_response(
    session: AsyncSession, response_id: UUID
) -> AttestationResponse:
    response = await repo.get_response_by_id(session, response_id)
    if not response:
        raise EntityNotFound("AttestationResponse", response_id)
    return response


async def list_responses(
    session: AsyncSession,
    campaign_id: UUID,
):
    """Return all attestation responses for a given campaign (with respondent/product names)."""
    return await repo.list_responses_read(session, campaign_id)


async def create_campaign(
    session: AsyncSession,
    data: AttestationCampaignCreate,
    current_user: CurrentUser,
) -> AttestationCampaignRead | None:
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
    return await repo.get_campaign_read(session, campaign.campaign_id)


async def delete_campaign(
    session: AsyncSession,
    campaign_id: UUID,
    current_user: CurrentUser,
) -> None:
    campaign = await get_campaign(session, campaign_id)

    if campaign.status != AttestationCampaignStatus.DRAFT:
        raise BusinessRuleViolation(
            "ATTESTATION-DELETE-NOT-DRAFT",
            f"Only DRAFT campaigns can be deleted (current status: '{campaign.status.value}').",
        )

    old = model_to_dict(campaign)
    campaign.deleted_at = datetime.now(timezone.utc)
    await session.flush()

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="attestation_campaign.delete",
        entity_type="ATTESTATION_CAMPAIGN",
        entity_id=campaign.campaign_id,
        old_values=old,
    )


async def update_campaign_status(
    session: AsyncSession,
    campaign_id: UUID,
    data: AttestationCampaignUpdate,
    current_user: CurrentUser,
) -> AttestationCampaignRead | None:
    campaign = await get_campaign(session, campaign_id)
    old = model_to_dict(campaign)
    old_status = campaign.status

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return await repo.get_campaign_read(session, campaign_id)

    new_status = updates.get("status")

    # ── State-machine guard ──────────────────────────────────────────────────
    if new_status is not None and new_status != old_status:
        allowed = VALID_TRANSITIONS.get(old_status, set())
        if new_status not in allowed:
            raise BusinessRuleViolation(
                "ATTESTATION-INVALID-TRANSITION",
                f"Cannot transition from '{old_status.value}' to '{new_status.value}'. "
                f"Valid transitions: {', '.join(s.value for s in allowed) or 'none'}",
            )

    # ── Bug #1: DRAFT → ACTIVE side effects ───────────────────────────────────
    if (
        new_status is not None
        and old_status == AttestationCampaignStatus.DRAFT
        and new_status == AttestationCampaignStatus.ACTIVE
    ):
        from app.domains.attestations import recipient_service

        recipients = await recipient_service.resolve_campaign_recipients(
            session,
            target_subscriptions=campaign.target_subscriptions,
            target_business_units=campaign.target_business_units,
            tenant_id=current_user.tenant_id,
        )
        await recipient_service.provision_data_user_accounts(
            session,
            recipients=recipients,
            tenant_id=current_user.tenant_id,
            provisioned_by=current_user.user_id,
        )
        await recipient_service.store_campaign_recipients(
            session,
            campaign_id=campaign.campaign_id,
            recipients=recipients,
            tenant_id=current_user.tenant_id,
        )
        updates["activated_at"] = _utcnow()
        updates["total_recipients"] = len(recipients)

        # Phase 3: Send survey invitations (channel determined by tenant preference)
        stored_recipients = await repo.list_campaign_recipients(session, campaign.campaign_id)
        _, channel_pref = await _notify_campaign_recipients(
            session, campaign, stored_recipients, current_user.tenant_id,
        )

        # Mark emails as sent (only if email channel is enabled)
        if channel_pref in ("EMAIL", "BOTH"):
            await repo.mark_campaign_emails_sent(session, campaign.campaign_id, _utcnow())

    campaign = await repo.update_campaign(session, campaign, updates)

    # ── Bug #4: ACTIVE → CLOSED side effects ──────────────────────────────────
    if (
        new_status is not None
        and old_status == AttestationCampaignStatus.ACTIVE
        and new_status == AttestationCampaignStatus.CLOSED
    ):
        from app.domains.attestations.usage_pipeline import sync_campaign_to_usage
        await sync_campaign_to_usage(session, campaign, current_user)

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
    return await repo.get_campaign_read(session, campaign_id)


# ─── Response Submission ─────────────────────────────────────────────────────


async def submit_response(
    session: AsyncSession,
    campaign_id: UUID,
    data: AttestationResponseCreate,
    current_user: CurrentUser,
) -> AttestationResponseRead | None:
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
        alternative_product_ids=[str(uid) for uid in data.alternative_product_ids] if data.alternative_product_ids else None,
        would_notice_if_removed=data.would_notice_if_removed,
        responded_at=_utcnow(),
    )
    response = await repo.create_response(session, response)

    # Increment response count
    await repo.update_campaign(session, campaign, {
        "response_count": campaign.response_count + 1,
    })

    # Bug #2: Mark recipient as responded
    await repo.update_campaign_recipient_responded(
        session, campaign_id, current_user.user_id, data.subscription_id, response.responded_at
    )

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
    return await repo.get_response_read(session, response.response_id)


# ─── Summary & Signal ────────────────────────────────────────────────────────


async def get_campaign_summary(
    session: AsyncSession,
    campaign_id: UUID,
    current_user: CurrentUser,
) -> dict:
    """Compute aggregated response rates and sentiment for a campaign."""
    campaign = await get_campaign(session, campaign_id)
    responses = await repo.list_responses_read(session, campaign_id)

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

    # Criticality divergence detection: flag subscriptions where user-submitted
    # criticality contradicts the platform's portfolio_insights business_criticality.
    criticality_divergence_alerts: list[CriticalityDivergenceAlert] = []
    if responses:
        from app.domains.portfolio_insights import repository as pi_repo
        from app.domains.contracts import repository as contract_repo

        _crit_to_numeric = {
            CriticalityAssessment.MISSION_CRITICAL.value: Decimal("100"),
            CriticalityAssessment.IMPORTANT.value: Decimal("67"),
            CriticalityAssessment.NICE_TO_HAVE.value: Decimal("33"),
            CriticalityAssessment.NOT_NEEDED.value: Decimal("0"),
        }

        # Group responses by subscription_id to find dominant user criticality per subscription
        sub_crit_tally: dict[UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for r in responses:
            crit_key = r.criticality_assessment.value if hasattr(r.criticality_assessment, "value") else r.criticality_assessment
            sub_crit_tally[r.subscription_id][crit_key] += 1

        for sub_id, tally in sub_crit_tally.items():
            dominant_crit = max(tally, key=lambda k: tally[k])
            user_numeric = _crit_to_numeric.get(dominant_crit)
            if user_numeric is None:
                continue

            sub = await contract_repo.get_subscription_by_id(session, sub_id)
            if sub is None:
                continue

            vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
                session, current_user.tenant_id, sub.vendor_id
            )
            if vendor_risk is None:
                continue

            divergence = abs(user_numeric - vendor_risk.business_criticality)
            if divergence > Decimal("30"):
                sub_names = await contract_repo.get_subscription_cross_domain_names(session, sub_id)
                criticality_divergence_alerts.append(CriticalityDivergenceAlert(
                    subscription_id=sub_id,
                    vendor_id=sub.vendor_id,
                    product_name=sub_names.get("product_name"),
                    vendor_name=sub_names.get("vendor_name"),
                    user_dominant_criticality=dominant_crit,
                    platform_business_criticality=float(vendor_risk.business_criticality),
                    platform_quadrant=vendor_risk.quadrant,
                    divergence_points=float(divergence),
                    divergence_severity="HIGH" if divergence > Decimal("60") else "MEDIUM",
                ))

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
        "criticality_divergence_alerts": criticality_divergence_alerts,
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


# ─── Campaign Notification (Phase 3) ─────────────────────────────────────────


async def _notify_campaign_recipients(
    session: AsyncSession,
    campaign: AttestationCampaign,
    recipients: list,
    tenant_id: UUID,
) -> tuple[int, str]:
    """Send survey invitation notifications to all campaign recipients.

    Reads the tenant's survey_notification_channel preference to determine
    delivery method: IN_APP only, EMAIL only, or BOTH.

    Called during DRAFT -> ACTIVE transition after recipients are stored.
    Returns (count, channel_preference_value) so the caller can act on the channel
    without a redundant DB query.
    """
    from app.domains.notifications.service import create_notification_if_not_exists
    from app.core.email import send_email
    from app.domains.attestations.email_templates import (
        survey_invitation_html,
        survey_invitation_subject,
    )
    from app.core.config import settings
    from app.domains.tenants.repository import get_tenant_configuration

    # Read tenant notification channel preference (default: IN_APP)
    tenant_config = await get_tenant_configuration(session, tenant_id)
    channel_pref = AlertChannel(
        tenant_config.survey_notification_channel
        if tenant_config and tenant_config.survey_notification_channel
        else AlertChannel.IN_APP.value
    )

    send_in_app = channel_pref in (AlertChannel.IN_APP, AlertChannel.BOTH)
    send_email_flag = channel_pref in (AlertChannel.EMAIL, AlertChannel.BOTH)

    count = 0
    survey_base_url = f"{settings.app_base_url}/survey/{campaign.campaign_id}"

    # Batch-fetch user data for email sending (cross-domain, no ORM relationship)
    if send_email_flag and recipients:
        from sqlalchemy import select as sa_select
        from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
        user_ids = [r.user_id for r in recipients]
        user_rows = (await session.execute(
            sa_select(UserAccount.user_id, UserAccount.full_name, UserAccount.email)
            .where(UserAccount.user_id.in_(user_ids))
        )).all()
        user_email_map = {row.user_id: row for row in user_rows}
    else:
        user_email_map = {}

    for r in recipients:
        # In-app notification (if channel allows)
        if send_in_app:
            await create_notification_if_not_exists(
                session,
                tenant_id=tenant_id,
                notification_type=NotificationType.ATTESTATION_SURVEY,
                priority=AlertPriority.MEDIUM,
                entity_type="ATTESTATION_CAMPAIGN",
                entity_id=campaign.campaign_id,
                title=f"New survey: {campaign.campaign_name}",
                message=(
                    f"You have been invited to complete a usage attestation survey "
                    f"for '{campaign.campaign_name}'. Due date: {campaign.due_date}."
                ),
                assigned_to=r.user_id,
                channel=channel_pref,
                digest_schedule=DigestSchedule.NONE,
                dedup_key=f"invite-{campaign.campaign_id}-{r.user_id}-{r.subscription_id}",
            )

        # Email (if channel allows, best-effort, non-blocking)
        if send_email_flag:
            user_row = user_email_map.get(r.user_id)
            if user_row and user_row.email:
                await send_email(
                    to_email=user_row.email,
                    to_name=user_row.full_name,
                    subject=survey_invitation_subject(campaign.campaign_name),
                    html_content=survey_invitation_html(
                        recipient_name=user_row.full_name,
                        campaign_name=campaign.campaign_name,
                        due_date=str(campaign.due_date),
                        survey_url=survey_base_url,
                    ),
                )

        count += 1

    return count, channel_pref.value


# ─── Phase 2: My Surveys ──────────────────────────────────────────────────────


async def get_my_surveys(
    session: AsyncSession,
    current_user: CurrentUser,
) -> list[MySurveyRead]:
    """Return ACTIVE survey campaigns where the current user is a recipient."""
    recipients = await repo.get_my_survey_recipients(session, current_user.user_id)

    # Group recipient records by campaign_id, keep only ACTIVE campaigns
    campaigns_map: dict[UUID, list] = defaultdict(list)
    for r in recipients:
        if r.campaign and r.campaign.status == AttestationCampaignStatus.ACTIVE:
            campaigns_map[r.campaign_id].append(r)

    # Batch-fetch subscription product/vendor data (cross-domain, no ORM relationship)
    all_sub_ids = [r.subscription_id for r in recipients]
    if all_sub_ids:
        from sqlalchemy import select as sa_select
        from app.domains.contracts.models import Subscription  # cross-domain JOIN dependency
        from app.domains.vendors.models import Vendor, VendorProduct  # cross-domain JOIN dependency
        sub_rows = (await session.execute(
            sa_select(
                Subscription.subscription_id,
                VendorProduct.product_name,
                Vendor.vendor_name,
            )
            .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
            .outerjoin(Vendor, VendorProduct.vendor_id == Vendor.vendor_id)
            .where(Subscription.subscription_id.in_(all_sub_ids))
        )).all()
        sub_data_map = {row.subscription_id: row for row in sub_rows}
    else:
        sub_data_map = {}

    results: list[MySurveyRead] = []
    for campaign_id, campaign_recipients in campaigns_map.items():
        campaign = campaign_recipients[0].campaign

        subscriptions: list[MySurveySubscription] = []
        for r in campaign_recipients:
            sub_data = sub_data_map.get(r.subscription_id)
            product_name = sub_data.product_name if sub_data else None
            vendor_name = sub_data.vendor_name if sub_data else None
            subscriptions.append(MySurveySubscription(
                subscription_id=r.subscription_id,
                product_name=product_name,
                vendor_name=vendor_name,
                responded=r.responded_at is not None,
                responded_at=r.responded_at,
            ))

        completed = sum(1 for s in subscriptions if s.responded)
        campaign_type_val = (
            campaign.campaign_type.value
            if hasattr(campaign.campaign_type, "value")
            else campaign.campaign_type
        )
        status_val = (
            campaign.status.value
            if hasattr(campaign.status, "value")
            else campaign.status
        )
        results.append(MySurveyRead(
            campaign_id=campaign_id,
            campaign_name=campaign.campaign_name,
            campaign_type=campaign_type_val,
            due_date=campaign.due_date,
            status=status_val,
            subscriptions=subscriptions,
            total_subscriptions=len(subscriptions),
            completed_subscriptions=completed,
        ))

    return results


# ─── Phase 2: Recipient Tracking ─────────────────────────────────────────────


async def get_recipient_tracking(
    session: AsyncSession,
    campaign_id: UUID,
    current_user: CurrentUser,
) -> RecipientTrackingRead:
    """Return per-recipient response status for campaign management view."""
    await get_campaign(session, campaign_id)  # validates existence / tenant scope
    recipients = await repo.list_campaign_recipients(session, campaign_id)

    responded_count = sum(1 for r in recipients if r.responded_at is not None)
    total = len(recipients)
    rate_pct = (
        Decimal(responded_count) / Decimal(total) * Decimal("100")
        if total > 0
        else None
    )

    # Batch-fetch user and subscription/product data (cross-domain, no ORM relationship)
    if recipients:
        from sqlalchemy import select as sa_select
        from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
        from app.domains.contracts.models import Subscription  # cross-domain JOIN dependency
        from app.domains.vendors.models import VendorProduct  # cross-domain JOIN dependency

        user_ids = [r.user_id for r in recipients]
        sub_ids = [r.subscription_id for r in recipients]

        user_rows = (await session.execute(
            sa_select(UserAccount.user_id, UserAccount.full_name, UserAccount.email)
            .where(UserAccount.user_id.in_(user_ids))
        )).all()
        user_map = {row.user_id: row for row in user_rows}

        product_rows = (await session.execute(
            sa_select(Subscription.subscription_id, VendorProduct.product_name)
            .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
            .where(Subscription.subscription_id.in_(sub_ids))
        )).all()
        product_map = {row.subscription_id: row.product_name for row in product_rows}
    else:
        user_map = {}
        product_map = {}

    entries: list[RecipientTrackingEntry] = []
    for r in recipients:
        user_row = user_map.get(r.user_id)
        entries.append(RecipientTrackingEntry(
            recipient_id=r.recipient_id,
            user_id=r.user_id,
            user_name=user_row.full_name if user_row else None,
            user_email=user_row.email if user_row else None,
            subscription_id=r.subscription_id,
            subscription_product_name=product_map.get(r.subscription_id),
            email_sent_at=r.email_sent_at,
            responded_at=r.responded_at,
        ))

    return RecipientTrackingRead(
        campaign_id=campaign_id,
        total_recipients=total,
        responded_count=responded_count,
        response_rate_pct=rate_pct,
        recipients=entries,
    )


# ─── Phase 2: Remind Non-Respondents ────────────────────────────────────────


async def remind_non_respondents(
    session: AsyncSession,
    campaign_id: UUID,
    current_user: CurrentUser,
) -> dict:
    """Send in-app notifications to recipients who have not yet responded."""
    campaign = await get_campaign(session, campaign_id)

    if campaign.status != AttestationCampaignStatus.ACTIVE:
        raise BusinessRuleViolation(
            "ATTESTATION-CAMPAIGN-NOT-ACTIVE",
            f"Campaign is in status '{campaign.status.value}' — reminders can only be sent for ACTIVE campaigns.",
        )

    recipients = await repo.list_campaign_recipients(session, campaign_id)
    pending = [r for r in recipients if r.responded_at is None]

    from app.domains.notifications.service import create_notification_if_not_exists

    count = 0
    for r in pending:
        await create_notification_if_not_exists(
            session,
            tenant_id=current_user.tenant_id,
            notification_type=NotificationType.ATTESTATION_SURVEY,
            priority=AlertPriority.MEDIUM,
            entity_type="ATTESTATION_CAMPAIGN",
            entity_id=campaign_id,
            title=f"Survey reminder: {campaign.campaign_name}",
            message=(
                f"Please complete your attestation survey for '{campaign.campaign_name}'. "
                f"Due date: {campaign.due_date}."
            ),
            assigned_to=r.user_id,
            channel=AlertChannel.IN_APP,
            digest_schedule=DigestSchedule.NONE,
            dedup_key=f"remind-{campaign_id}-{r.user_id}-{r.subscription_id}",
        )
        count += 1

    return {"sent": count, "pending_count": len(pending)}


# ─── Phase 4: Update Response ────────────────────────────────────────────────


async def update_response(
    session: AsyncSession,
    campaign_id: UUID,
    response_id: UUID,
    data: AttestationResponseUpdate,
    current_user: CurrentUser,
) -> AttestationResponseRead | None:
    """Allow the original respondent to update their response (campaign must be ACTIVE)."""
    campaign = await get_campaign(session, campaign_id)

    if campaign.status != AttestationCampaignStatus.ACTIVE:
        raise BusinessRuleViolation(
            "ATTESTATION-CAMPAIGN-NOT-ACTIVE",
            f"Campaign is in status '{campaign.status.value}' — responses can only be updated in ACTIVE campaigns.",
        )

    response = await repo.get_response_by_id(session, response_id)
    if response is None:
        raise EntityNotFound("AttestationResponse", response_id)

    if response.respondent_id != current_user.user_id:
        raise BusinessRuleViolation(
            "ATTESTATION-RESPONSE-FORBIDDEN",
            "Only the original respondent can update this response.",
        )

    updates = data.model_dump(exclude_unset=True)
    if "alternative_product_ids" in updates and updates["alternative_product_ids"] is not None:
        updates["alternative_product_ids"] = [str(uid) for uid in updates["alternative_product_ids"]]
    response = await repo.update_response(session, response, updates)

    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="attestation_response.update",
        entity_type="ATTESTATION_RESPONSE",
        entity_id=response_id,
        new_values={k: str(v) for k, v in updates.items()},
    )
    return await repo.get_response_read(session, response_id)


# ─── Phase 5: Cancel Signals ─────────────────────────────────────────────────


async def get_cancel_signals(
    session: AsyncSession,
    current_user: CurrentUser,
    bu_ids: list[UUID] | None = None,
) -> list[CancelSignal]:
    """Return subscriptions where ≥70% of attestation respondents recommend cancellation.

    Called by scenarios/service.py to populate CANCEL_SUBSCRIPTION suggestions.
    bu_ids parameter is accepted for signature compatibility but subscription-level
    BU filtering is handled upstream by the scenarios engine.
    """
    from app.domains.contracts import repository as contract_repo

    rows = await repo.get_responses_from_closed_campaigns(session, current_user.tenant_id)

    # Group responses by subscription_id
    by_sub: dict[UUID, list] = defaultdict(list)
    for row in rows:
        response = row[0]  # AttestationResponse is first element
        by_sub[response.subscription_id].append(row)

    signals: list[CancelSignal] = []
    for sub_id, sub_rows in by_sub.items():
        total = len(sub_rows)
        if total == 0:
            continue

        cancel_count = sum(
            1 for row in sub_rows
            if (
                row[0].renewal_recommendation.value
                if hasattr(row[0].renewal_recommendation, "value")
                else row[0].renewal_recommendation
            ) == "CANCEL"
        )

        if cancel_count / total < 0.70:
            continue

        cancel_pct = Decimal(cancel_count) / Decimal(total) * Decimal("100")

        # Dominant criticality
        crit_counts: dict[str, int] = {}
        for row in sub_rows:
            crit_val = (
                row[0].criticality_assessment.value
                if hasattr(row[0].criticality_assessment, "value")
                else row[0].criticality_assessment
            )
            crit_counts[crit_val] = crit_counts.get(crit_val, 0) + 1
        dominant_criticality = max(crit_counts, key=lambda k: crit_counts[k]) if crit_counts else ""

        # Fetch subscription for product/vendor/cost info (cross-domain, repo-level)
        sub = await contract_repo.get_subscription_by_id(session, sub_id)
        if sub is None:
            continue

        sub_names = await contract_repo.get_subscription_cross_domain_names(session, sub_id)
        signals.append(CancelSignal(
            subscription_id=sub_id,
            product_name=sub_names.get("product_name"),
            vendor_name=sub_names.get("vendor_name"),
            vendor_id=sub.vendor_id,
            annual_cost=sub.annual_cost,
            cancel_count=cancel_count,
            total_responses=total,
            cancel_pct=cancel_pct,
            dominant_criticality=dominant_criticality,
        ))

    return signals
