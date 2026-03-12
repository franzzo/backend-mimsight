"""Attestation → Usage pipeline (Phase 3).

Converts closed attestation campaign responses into UsageRecords in the usage domain.
This bridges the survey data collection layer with the utilisation analysis engine.

Cross-domain boundary rule:
  - Calls usage service functions — does NOT import usage models directly.
  - Calls usage repository for idempotency check (repo-level cross-domain is permitted).
  - Calls contracts repository to fetch subscription licensed_seats.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import CurrentUser
from app.domains.attestations import repository as attestation_repo
from app.domains.attestations.models import AttestationCampaign
from app.domains.contracts import repository as contract_repo
from app.domains.usage import repository as usage_repo
from app.domains.usage import service as usage_service
from app.domains.usage.schemas import UsageRecordCreate
from app.shared.enums import AccessFrequency, ConfidenceLevel, DataSource, UsageType
from app.shared.schemas import ApiResponseModel


# ─── Constants ───────────────────────────────────────────────────────────────

# Map response rate to confidence level (evaluated in order — first match wins)
CONFIDENCE_THRESHOLDS: list[tuple[Decimal, ConfidenceLevel]] = [
    (Decimal("0.70"), ConfidenceLevel.MEDIUM),    # ≥70% response rate → MEDIUM
    (Decimal("0.40"), ConfidenceLevel.LOW),        # ≥40% → LOW
    (Decimal("0.00"), ConfidenceLevel.ESTIMATED),  # <40% → ESTIMATED
]


# ─── Schemas ─────────────────────────────────────────────────────────────────


class SubscriptionAttestationSummary(ApiResponseModel):
    """Aggregated attestation responses for a single subscription within a campaign."""
    subscription_id: UUID
    total_respondents: int
    frequency_counts: dict[str, int]  # e.g. {"DAILY": 8, "WEEKLY": 4, ...}
    active_user_count: int            # DAILY + WEEKLY respondents
    dominant_frequency: str
    dominant_criticality: str
    dominant_recommendation: str | None


class UsageSyncDetail(ApiResponseModel):
    """Per-subscription result from a usage sync operation."""
    subscription_id: UUID
    product_name: str | None
    active_users: int
    total_respondents: int
    utilisation_pct: Decimal | None
    annual_cost: Decimal | None
    confidence_level: str
    status: str  # "created" | "skipped" | "error"


class UsageSyncResult(ApiResponseModel):
    """Summary of an attestation → usage sync operation."""
    campaign_id: UUID
    campaign_name: str
    records_created: int
    records_skipped: int         # already synced (idempotency)
    subscriptions_processed: int
    sync_details: list[UsageSyncDetail]


# ─── Core Functions ──────────────────────────────────────────────────────────


async def aggregate_responses_by_subscription(
    session: AsyncSession,
    campaign_id: UUID,
) -> dict[UUID, SubscriptionAttestationSummary]:
    """Query all responses for a campaign and group them by subscription_id.

    For each subscription computes:
    - total_respondents, frequency_counts, active_user_count
    - dominant_frequency, dominant_criticality, dominant_recommendation
    """
    responses = await attestation_repo.list_responses_for_campaign(session, campaign_id)

    # Group responses by subscription_id
    grouped: dict[UUID, list] = {}
    for r in responses:
        grouped.setdefault(r.subscription_id, []).append(r)

    summaries: dict[UUID, SubscriptionAttestationSummary] = {}

    for sub_id, sub_responses in grouped.items():
        # Tally frequencies
        freq_counts: dict[str, int] = {f.value: 0 for f in AccessFrequency}
        crit_counts: dict[str, int] = {}
        rec_counts: dict[str, int] = {}

        for r in sub_responses:
            freq_val = (
                r.usage_frequency.value
                if hasattr(r.usage_frequency, "value")
                else r.usage_frequency
            )
            crit_val = (
                r.criticality_assessment.value
                if hasattr(r.criticality_assessment, "value")
                else r.criticality_assessment
            )
            rec_val = (
                r.renewal_recommendation.value
                if hasattr(r.renewal_recommendation, "value")
                else r.renewal_recommendation
            )

            if freq_val in freq_counts:
                freq_counts[freq_val] += 1
            crit_counts[crit_val] = crit_counts.get(crit_val, 0) + 1
            if rec_val is not None:
                rec_counts[rec_val] = rec_counts.get(rec_val, 0) + 1

        active_user_count = (
            freq_counts.get(AccessFrequency.DAILY.value, 0)
            + freq_counts.get(AccessFrequency.WEEKLY.value, 0)
        )

        dominant_frequency = max(freq_counts, key=lambda k: freq_counts[k])
        dominant_criticality = max(crit_counts, key=lambda k: crit_counts[k]) if crit_counts else ""
        dominant_recommendation = (
            max(rec_counts, key=lambda k: rec_counts[k]) if rec_counts else None
        )

        summaries[sub_id] = SubscriptionAttestationSummary(
            subscription_id=sub_id,
            total_respondents=len(sub_responses),
            frequency_counts=freq_counts,
            active_user_count=active_user_count,
            dominant_frequency=dominant_frequency,
            dominant_criticality=dominant_criticality,
            dominant_recommendation=dominant_recommendation,
        )

    return summaries


def determine_confidence(
    response_count: int,
    total_recipients: int,
) -> tuple[ConfidenceLevel, str]:
    """Map response rate to confidence level.

    Returns (confidence_level, confidence_reason).
    """
    if total_recipients <= 0:
        rate = Decimal("0")
        pct_str = "0"
    else:
        rate = Decimal(response_count) / Decimal(total_recipients)
        pct_str = str(round(float(rate) * 100, 1))

    confidence = ConfidenceLevel.ESTIMATED  # default
    for threshold, level in CONFIDENCE_THRESHOLDS:
        if rate >= threshold:
            confidence = level
            break

    reason = (
        f"Attestation: {response_count}/{total_recipients} responses ({pct_str}% rate)"
    )
    return confidence, reason


def build_usage_records(
    campaign: AttestationCampaign,
    summaries: dict[UUID, SubscriptionAttestationSummary],
    sub_cache: dict,
) -> list[UsageRecordCreate]:
    """Build UsageRecordCreate objects from aggregated attestation summaries.

    Pure function — no DB access. All subscription data is supplied via sub_cache
    (pre-fetched once by sync_campaign_to_usage to eliminate N×2 round-trips).

    Uses campaign.activated_at as period_start (when the survey was sent out)
    and today as period_end (when the campaign is being closed).
    Falls back to campaign.created_at if activated_at is not set.
    """
    today = datetime.now(timezone.utc).date()

    # Determine period_start: prefer activated_at (set when campaign → ACTIVE)
    if hasattr(campaign, "activated_at") and campaign.activated_at is not None:
        period_start: date = campaign.activated_at.date()
    else:
        # Fallback: use created_at date
        period_start = campaign.created_at.date()

    # period_end must be strictly after period_start (UsageRecordCreate validator)
    period_end = today if today > period_start else period_start + timedelta(days=1)

    # Confidence is campaign-level: same value applied to all subscriptions in this
    # campaign. Using campaign.response_count (total across all subscriptions) against
    # campaign.total_recipients gives the true overall response rate. Using
    # per-subscription respondents as the numerator would systematically underestimate
    # confidence for any campaign targeting more than one subscription.
    confidence_level, confidence_reason = determine_confidence(
        campaign.response_count,
        campaign.total_recipients,
    )

    records: list[UsageRecordCreate] = []

    for sub_id, summary in summaries.items():
        subscription = sub_cache.get(sub_id)
        if subscription is None:
            continue

        # Determine licensed capacity
        if subscription.licensed_seats and subscription.licensed_seats > 0:
            licensed_capacity = Decimal(subscription.licensed_seats)
        else:
            # Fallback: total respondents as capacity proxy
            licensed_capacity = Decimal(summary.total_respondents) if summary.total_respondents > 0 else None

        # Build structured notes
        fc = summary.frequency_counts
        notes = (
            f"Attestation campaign '{campaign.campaign_name}' (ID: {campaign.campaign_id}): "
            f"{summary.total_respondents} responses. "
            f"Frequency: {fc.get('DAILY', 0)}D/{fc.get('WEEKLY', 0)}W/"
            f"{fc.get('MONTHLY', 0)}M/{fc.get('RARELY', 0)}R/{fc.get('NEVER', 0)}N. "
            f"Active users (daily+weekly): {summary.active_user_count}/{summary.total_respondents}"
        )

        records.append(
            UsageRecordCreate(
                subscription_id=sub_id,
                period_start=period_start,
                period_end=period_end,
                usage_type=UsageType.ACTIVE_USERS,
                usage_value=Decimal(summary.active_user_count),
                licensed_capacity=licensed_capacity,
                data_source=DataSource.SELF_REPORTED,
                confidence_level=confidence_level,
                confidence_reason=confidence_reason,
                notes=notes,
            )
        )

    return records


async def sync_campaign_to_usage(
    session: AsyncSession,
    campaign: AttestationCampaign,
    current_user: CurrentUser,
) -> UsageSyncResult:
    """Main orchestrator: aggregate campaign responses and create UsageRecords.

    Called automatically when campaign status → CLOSED, and also available
    for manual re-sync via the /sync-usage endpoint (idempotent).

    Steps:
    1. Aggregate responses by subscription
    2. Fetch all subscriptions once into sub_cache (one round-trip per subscription)
    3. Build UsageRecordCreate objects (pure — no DB access)
    4. For each subscription: check idempotency, create record via usage service
    5. Fire attestation-triggered notifications (Trigger 1 + 2)
    6. Return summary of records created vs skipped
    """
    summaries = await aggregate_responses_by_subscription(session, campaign.campaign_id)

    if not summaries:
        return UsageSyncResult(
            campaign_id=campaign.campaign_id,
            campaign_name=campaign.campaign_name,
            records_created=0,
            records_skipped=0,
            subscriptions_processed=0,
            sync_details=[],
        )

    # ── Fetch all subscriptions once — eliminates N×2 DB round-trips ─────────
    sub_cache: dict = {}
    for sub_id in summaries:
        sub = await contract_repo.get_subscription_by_id(session, sub_id)
        if sub is not None:
            sub_cache[sub_id] = sub

    usage_records_to_create = build_usage_records(campaign, summaries, sub_cache)

    created = 0
    skipped = 0
    details: list[UsageSyncDetail] = []
    idempotency_key = f"ID: {campaign.campaign_id}"

    for record_data in usage_records_to_create:
        sub_id = record_data.subscription_id
        summary = summaries[sub_id]
        subscription = sub_cache.get(sub_id)
        product_name = subscription.product_name if subscription else None

        # Idempotency check: skip if a usage record for this campaign already exists
        existing = await usage_repo.find_usage_record_by_source(
            session,
            subscription_id=sub_id,
            data_source=DataSource.SELF_REPORTED,
            notes_contains=idempotency_key,
        )

        if existing is not None:
            skipped += 1
            details.append(
                UsageSyncDetail(
                    subscription_id=sub_id,
                    product_name=product_name,
                    active_users=summary.active_user_count,
                    total_respondents=summary.total_respondents,
                    utilisation_pct=existing.utilisation_pct,
                    annual_cost=subscription.annual_cost if subscription else None,
                    confidence_level=existing.confidence_level.value
                    if hasattr(existing.confidence_level, "value")
                    else existing.confidence_level,
                    status="skipped",
                )
            )
            continue

        # Create the usage record via usage service (cross-domain boundary)
        new_record = await usage_service.create_usage_record(
            session, record_data, current_user
        )
        created += 1

        details.append(
            UsageSyncDetail(
                subscription_id=sub_id,
                product_name=product_name,
                active_users=summary.active_user_count,
                total_respondents=summary.total_respondents,
                utilisation_pct=new_record.utilisation_pct,
                annual_cost=subscription.annual_cost if subscription else None,
                confidence_level=new_record.confidence_level.value
                if hasattr(new_record.confidence_level, "value")
                else new_record.confidence_level,
                status="created",
            )
        )

    sync_result = UsageSyncResult(
        campaign_id=campaign.campaign_id,
        campaign_name=campaign.campaign_name,
        records_created=created,
        records_skipped=skipped,
        subscriptions_processed=len(summaries),
        sync_details=details,
    )

    # ─── Phase 5: Fire attestation-triggered notifications ────────────────────
    from app.domains.notifications.service import (
        notify_attestation_cancel_signal,
        notify_attestation_under_utilisation,
    )

    # Trigger 1: Under-utilised subscriptions detected after sync
    # utilisation_pct < 70% is considered under-utilised for notification purposes
    under_utilised_subs = [
        {"subscription_id": d.subscription_id, "annual_cost": d.annual_cost}
        for d in details
        if d.utilisation_pct is not None and d.utilisation_pct < Decimal("70")
        and d.status in ("created", "skipped")
    ]
    await notify_attestation_under_utilisation(
        session,
        tenant_id=current_user.tenant_id,
        campaign_name=campaign.campaign_name,
        under_utilised_subs=under_utilised_subs,
    )

    # Trigger 2: Overwhelming cancel signal (≥70% cancel/unsure from aggregated responses)
    # Fetch all campaign responses once, then group by subscription in memory — avoids
    # the prior pattern of one full query per subscription (N queries → 1 query).
    all_responses = await attestation_repo.list_responses_for_campaign(
        session, campaign.campaign_id
    )
    responses_by_sub: dict[UUID, list] = {}
    for r in all_responses:
        responses_by_sub.setdefault(r.subscription_id, []).append(r)

    for sub_id, summary in summaries.items():
        sub_responses = responses_by_sub.get(sub_id, [])
        if not sub_responses:
            continue
        cancel_n = sum(
            1 for r in sub_responses
            if (r.renewal_recommendation.value if hasattr(r.renewal_recommendation, "value") else r.renewal_recommendation)
            == "CANCEL"
        )
        cancel_pct = Decimal(cancel_n) / Decimal(len(sub_responses)) * Decimal("100")

        if cancel_pct >= Decimal("70"):
            subscription = sub_cache.get(sub_id)
            if subscription is not None:
                await notify_attestation_cancel_signal(
                    session,
                    tenant_id=current_user.tenant_id,
                    subscription_id=sub_id,
                    product_name=subscription.product_name or "Unknown",
                    annual_cost=subscription.annual_cost,
                    cancel_pct=cancel_pct,
                    contract_owner_id=(
                        subscription.contract.internal_owner_id
                        if subscription.contract else None
                    ),
                )

    return sync_result
