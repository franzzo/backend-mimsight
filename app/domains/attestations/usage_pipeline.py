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

from dateutil.relativedelta import relativedelta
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

# Gap 4: cap period_end at this many days after period_start so that an admin
# closing a January campaign in April doesn't produce a record that looks like
# April usage evidence.
MAX_CAMPAIGN_WINDOW_DAYS = 60

# Gap 3B: pre-dormancy warnings fire this many days before the cutoff.
PRE_DORMANCY_WARN_DAYS = 14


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
    # Gap 6: would_notice_if_removed signal — count of users who said False (would NOT notice)
    would_not_notice_count: int


class UsageSyncDetail(ApiResponseModel):
    """Per-subscription result from a usage sync operation."""
    subscription_id: UUID
    product_name: str | None
    active_users: int
    total_respondents: int
    utilisation_pct: Decimal | None
    annual_cost: Decimal | None
    confidence_level: str
    status: str  # "created" | "skipped" | "refreshed" | "confirmed_dormant" | "error"


class UsageSyncResult(ApiResponseModel):
    """Summary of an attestation → usage sync operation."""
    campaign_id: UUID
    campaign_name: str
    records_created: int
    records_skipped: int         # already synced and still current (idempotency)
    records_refreshed: int       # Gap 1: stale records updated with new period_end
    confirmed_dormant: int       # Gap 2: NEVER-usage subscriptions excluded from record creation
    subscriptions_processed: int
    sync_details: list[UsageSyncDetail]
    # Gap 3A: cadence advisory — deadline for next campaign close
    cadence_warning: str | None


# ─── Core Functions ──────────────────────────────────────────────────────────


async def aggregate_responses_by_subscription(
    session: AsyncSession,
    campaign_id: UUID,
) -> dict[UUID, SubscriptionAttestationSummary]:
    """Query all responses for a campaign and group them by subscription_id.

    For each subscription computes:
    - total_respondents, frequency_counts, active_user_count
    - dominant_frequency, dominant_criticality, dominant_recommendation
    - would_not_notice_count (Gap 6: users who said they would NOT notice removal)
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
        would_not_notice_count = 0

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

            # Gap 6: count users who explicitly say they would NOT notice if product removed
            if r.would_notice_if_removed is False:
                would_not_notice_count += 1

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
            would_not_notice_count=would_not_notice_count,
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

    Uses campaign.activated_at as period_start (when the survey was sent out).
    Falls back to campaign.created_at if activated_at is not set.

    Gap 4: period_end is capped at period_start + MAX_CAMPAIGN_WINDOW_DAYS to
    prevent a January campaign closed in April from producing April usage evidence.

    Gap 2: Subscriptions where every respondent answered NEVER are excluded from
    record creation — this is confirmed dormancy by attestation, not missing data.

    Gap 5: Confidence is computed per-subscription (not campaign-level) using the
    per-subscription respondent count against the total campaign recipients.

    Gap 6: would_not_notice_count is surfaced in the notes field.
    Gap 7: dominant_criticality is surfaced in the notes field.
    """
    today = datetime.now(timezone.utc).date()

    # Determine period_start: prefer activated_at (set when campaign → ACTIVE)
    if hasattr(campaign, "activated_at") and campaign.activated_at is not None:
        period_start: date = campaign.activated_at.date()
    else:
        period_start = campaign.created_at.date()

    # Gap 4: cap period_end so admin close date does not inflate usage evidence.
    # A campaign opened on Jan 1 and closed Apr 1 should not produce a record
    # stamped Apr 1 — that would hide it from staleness checks for 6 months.
    natural_end = period_start + timedelta(days=MAX_CAMPAIGN_WINDOW_DAYS)
    period_end = min(today, natural_end)
    # Validator requires period_end > period_start
    if period_end <= period_start:
        period_end = period_start + timedelta(days=1)

    records: list[UsageRecordCreate] = []

    for sub_id, summary in summaries.items():
        subscription = sub_cache.get(sub_id)
        if subscription is None:
            continue

        # Gap 2: All respondents answered NEVER — confirmed dormant by attestation.
        # Writing a record with usage_value = 0 and period_end = today would
        # silently remove this subscription from the dormant list even though
        # users explicitly confirmed they never use it.
        if (
            summary.active_user_count == 0
            and summary.dominant_frequency == AccessFrequency.NEVER.value
        ):
            continue

        # Gap 5: Use per-subscription respondent count for confidence, not
        # campaign-level totals.  Subscription B getting 2/50 responses should
        # be ESTIMATED, not inherit MEDIUM from Subscription A's 38/50 rate.
        confidence_level, confidence_reason = determine_confidence(
            summary.total_respondents,
            campaign.total_recipients,
        )

        # Determine licensed capacity
        if subscription.licensed_seats and subscription.licensed_seats > 0:
            licensed_capacity = Decimal(subscription.licensed_seats)
        else:
            # Fallback: total respondents as capacity proxy
            licensed_capacity = Decimal(summary.total_respondents) if summary.total_respondents > 0 else None

        # Build structured notes — include all attestation signals for procurement
        fc = summary.frequency_counts
        notes = (
            f"Attestation campaign '{campaign.campaign_name}' (ID: {campaign.campaign_id}): "
            f"{summary.total_respondents} responses. "
            f"Frequency: {fc.get('DAILY', 0)}D/{fc.get('WEEKLY', 0)}W/"
            f"{fc.get('MONTHLY', 0)}M/{fc.get('RARELY', 0)}R/{fc.get('NEVER', 0)}N. "
            f"Active users (daily+weekly): {summary.active_user_count}/{summary.total_respondents}. "
            # Gap 7: surface user-perceived criticality so procurement can compare
            # against the platform-assigned taxonomy criticality.
            f"User criticality: {summary.dominant_criticality}"
        )

        # Gap 6: surface removal-impact signal — high % "would not notice" is
        # strong vendor-negotiation leverage even when utilisation looks moderate.
        if summary.would_not_notice_count > 0:
            not_notice_pct = round(
                summary.would_not_notice_count / summary.total_respondents * 100
            )
            notes += (
                f". Removal impact: {summary.would_not_notice_count}/"
                f"{summary.total_respondents} ({not_notice_pct}%) would not notice removal"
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
    1. Fetch tenant config (dormant_threshold_months needed for Gap 1 + Gap 3A)
    2. Aggregate responses by subscription
    3. Fetch all subscriptions once into sub_cache (one round-trip per subscription)
    4. Build UsageRecordCreate objects (pure — no DB access)
    5. For each subscription:
       - Gap 2: skip confirmed-NEVER subscriptions (they stay dormant)
       - Gap 1: if existing record is stale, refresh period_end instead of skipping
       - Otherwise: check idempotency and create
    6. Gap 3A: emit cadence warning notification with next-campaign deadline
    7. Fire attestation-triggered notifications (Trigger 1 + 2)
    8. Return summary of records created / skipped / refreshed / confirmed_dormant
    """
    from app.domains.tenants.service import get_configuration

    config = await get_configuration(session, current_user.tenant_id)
    dormant_threshold_months: int = config.dormant_threshold_months

    summaries = await aggregate_responses_by_subscription(session, campaign.campaign_id)

    if not summaries:
        return UsageSyncResult(
            campaign_id=campaign.campaign_id,
            campaign_name=campaign.campaign_name,
            records_created=0,
            records_skipped=0,
            records_refreshed=0,
            confirmed_dormant=0,
            subscriptions_processed=0,
            sync_details=[],
            cadence_warning=None,
        )

    # ── Fetch all subscriptions once — eliminates N×2 DB round-trips ─────────
    sub_cache: dict = {}
    for sub_id in summaries:
        sub = await contract_repo.get_subscription_by_id(session, sub_id)
        if sub is not None:
            sub_cache[sub_id] = sub

    sub_names_cache = await contract_repo.get_subscription_names_batch(
        session, list(sub_cache.keys())
    )

    usage_records_to_create = build_usage_records(campaign, summaries, sub_cache)

    # Build a lookup by subscription_id for O(1) access
    records_by_sub: dict[UUID, UsageRecordCreate] = {
        r.subscription_id: r for r in usage_records_to_create
    }

    # Subscriptions excluded by Gap 2 (confirmed NEVER-usage)
    confirmed_dormant_ids: set[UUID] = set(summaries.keys()) - set(records_by_sub.keys())

    created = 0
    skipped = 0
    refreshed = 0
    confirmed_dormant = len(confirmed_dormant_ids)
    details: list[UsageSyncDetail] = []
    idempotency_key = f"ID: {campaign.campaign_id}"

    # Gap 1: dormancy cutoff — used to determine if an existing record is stale
    dormancy_cutoff = date.today() - relativedelta(months=dormant_threshold_months)

    for record_data in usage_records_to_create:
        sub_id = record_data.subscription_id
        summary = summaries[sub_id]
        subscription = sub_cache.get(sub_id)
        product_name = sub_names_cache.get(sub_id, {}).get("product_name") if subscription else None

        # Idempotency check: look for an existing record for this campaign + subscription
        existing = await usage_repo.find_usage_record_by_source(
            session,
            subscription_id=sub_id,
            data_source=DataSource.SELF_REPORTED,
            notes_contains=idempotency_key,
        )

        if existing is not None:
            if existing.period_end >= dormancy_cutoff:
                # Gap 1 — genuine skip: record is current, no action needed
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
            else:
                # Gap 1 — stale refresh: record exists but period_end has drifted
                # outside the dormancy window.  Update period_end to today so the
                # subscription re-enters the active window.  This is semantically
                # valid: the admin explicitly re-syncing signals continued oversight.
                await usage_repo.update_usage_record_period_end(
                    session, existing.usage_record_id, date.today()
                )
                refreshed += 1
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
                        status="refreshed",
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

    # Add confirmed-dormant entries to details (Gap 2 — excluded from record creation)
    for sub_id in confirmed_dormant_ids:
        summary = summaries[sub_id]
        subscription = sub_cache.get(sub_id)
        details.append(
            UsageSyncDetail(
                subscription_id=sub_id,
                product_name=sub_names_cache.get(sub_id, {}).get("product_name") if subscription else None,
                active_users=0,
                total_respondents=summary.total_respondents,
                utilisation_pct=None,
                annual_cost=subscription.annual_cost if subscription else None,
                confidence_level=ConfidenceLevel.ESTIMATED.value,
                status="confirmed_dormant",
            )
        )

    # ─── Gap 3A: Cadence advisory ─────────────────────────────────────────────
    # Compute the deadline by which the NEXT campaign must be closed to prevent
    # these subscriptions from becoming dormant.  period_end from record_data is
    # already capped (Gap 4), so next_deadline = period_end + dormant_threshold.
    cadence_warning: str | None = None
    if usage_records_to_create:
        # All records share the same period_end (computed once in build_usage_records)
        representative_period_end = usage_records_to_create[0].period_end
        next_campaign_deadline = representative_period_end + relativedelta(
            months=dormant_threshold_months
        )
        cadence_warning = (
            f"Next campaign must be closed before {next_campaign_deadline.isoformat()} "
            f"to keep {len(usage_records_to_create)} subscription(s) active "
            f"(dormant threshold: {dormant_threshold_months} months)."
        )

        # Fire the cadence advisory as a notification so it surfaces in the UI
        # even if no one reads the API response.
        from app.domains.notifications.service import notify_cadence_warning
        await notify_cadence_warning(
            session,
            tenant_id=current_user.tenant_id,
            campaign_id=campaign.campaign_id,
            campaign_name=campaign.campaign_name,
            next_campaign_deadline=next_campaign_deadline,
            subscription_count=len(usage_records_to_create),
        )

    sync_result = UsageSyncResult(
        campaign_id=campaign.campaign_id,
        campaign_name=campaign.campaign_name,
        records_created=created,
        records_skipped=skipped,
        records_refreshed=refreshed,
        confirmed_dormant=confirmed_dormant,
        subscriptions_processed=len(summaries),
        sync_details=details,
        cadence_warning=cadence_warning,
    )

    # ─── Phase 5: Fire attestation-triggered notifications ────────────────────
    from app.domains.notifications.service import (
        notify_attestation_cancel_signal,
        notify_attestation_under_utilisation,
        notify_would_not_notice_signal,
    )

    # Trigger 1: Under-utilised subscriptions detected after sync
    under_utilised_subs = [
        {"subscription_id": d.subscription_id, "annual_cost": d.annual_cost}
        for d in details
        if d.utilisation_pct is not None and d.utilisation_pct < Decimal("70")
        and d.status in ("created", "skipped", "refreshed")
    ]
    await notify_attestation_under_utilisation(
        session,
        tenant_id=current_user.tenant_id,
        campaign_id=campaign.campaign_id,
        campaign_name=campaign.campaign_name,
        under_utilised_subs=under_utilised_subs,
    )

    # Trigger 2: Overwhelming cancel signal (≥70% cancel/unsure from aggregated responses)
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
                    product_name=sub_names_cache.get(sub_id, {}).get("product_name") or "Unknown",
                    annual_cost=subscription.annual_cost,
                    cancel_pct=cancel_pct,
                    contract_owner_id=subscription.internal_owner_id,
                )

    # Trigger 3: Gap 6 — high "would not notice if removed" rate (≥70%)
    # This is a strong vendor-negotiation signal: if most users don't depend on
    # the product, procurement has leverage to cancel or renegotiate.
    for sub_id, summary in summaries.items():
        if summary.total_respondents == 0:
            continue
        not_notice_pct = Decimal(summary.would_not_notice_count) / Decimal(summary.total_respondents) * Decimal("100")
        if not_notice_pct >= Decimal("70"):
            subscription = sub_cache.get(sub_id)
            if subscription is not None:
                await notify_would_not_notice_signal(
                    session,
                    tenant_id=current_user.tenant_id,
                    subscription_id=sub_id,
                    product_name=sub_names_cache.get(sub_id, {}).get("product_name") or "Unknown",
                    annual_cost=subscription.annual_cost,
                    not_notice_pct=not_notice_pct,
                    would_not_notice_count=summary.would_not_notice_count,
                    total_respondents=summary.total_respondents,
                    contract_owner_id=subscription.internal_owner_id,
                )

    return sync_result
