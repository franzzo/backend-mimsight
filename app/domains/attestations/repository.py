"""Repository layer for AttestationCampaign and AttestationResponse (Phase 9A)."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import bindparam, func, select, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.attestations.models import AttestationCampaign, AttestationCampaignRecipient, AttestationResponse
from app.domains.attestations.schemas import AlternativeProductSignal, AttestationCampaignRead, AttestationResponseRead
from app.domains.contracts.models import Subscription, SubscriptionUserAssignment  # cross-domain JOIN dependency
from app.domains.tenants.models import UserAccount  # cross-domain JOIN dependency
from app.domains.vendors.models import VendorProduct  # cross-domain JOIN dependency


# ─── AttestationCampaign ────────────────────────────────────────────────────


async def get_divergence_alert_counts(
    session: AsyncSession,
    campaign_ids: list[UUID],
    tenant_id: UUID,
) -> dict[UUID, int]:
    """Return per-campaign divergence alert counts for a set of campaign IDs.

    Single SQL pass: dominant user criticality per (campaign, subscription) vs
    vendor_risk_scores.business_criticality. Flags abs(gap) > 30 pts.
    Cross-domain JOIN dependency: subscriptions, vendor_risk_scores (read-only).
    Returns {campaign_id: count}; campaigns with zero alerts are absent from the dict.
    """
    if not campaign_ids:
        return {}

    sql = text("""
        WITH crit_tally AS (
            SELECT
                campaign_id,
                subscription_id,
                criticality_assessment,
                COUNT(*) AS vote_count
            FROM attestation_responses
            WHERE campaign_id IN :campaign_ids
              AND deleted_at IS NULL
            GROUP BY campaign_id, subscription_id, criticality_assessment
        ),
        dominant_crit AS (
            SELECT DISTINCT ON (campaign_id, subscription_id)
                campaign_id,
                subscription_id,
                CASE criticality_assessment
                    WHEN 'MISSION_CRITICAL' THEN 100.0
                    WHEN 'IMPORTANT'        THEN 67.0
                    WHEN 'NICE_TO_HAVE'     THEN 33.0
                    WHEN 'NOT_NEEDED'       THEN 0.0
                END AS user_numeric
            FROM crit_tally
            ORDER BY campaign_id, subscription_id, vote_count DESC
        ),
        divergent AS (
            SELECT dc.campaign_id
            FROM dominant_crit dc
            JOIN subscriptions s
                ON s.subscription_id = dc.subscription_id
               AND s.deleted_at IS NULL
            JOIN vendor_risk_scores vrs
                ON vrs.vendor_id = s.vendor_id
               AND vrs.tenant_id = :tenant_id
               AND vrs.deleted_at IS NULL
            WHERE dc.user_numeric IS NOT NULL
              AND ABS(dc.user_numeric - vrs.business_criticality) > 30
        )
        SELECT campaign_id, COUNT(*) AS alert_count
        FROM divergent
        GROUP BY campaign_id
    """).bindparams(
        bindparam("campaign_ids", expanding=True, type_=PGUUID(as_uuid=True)),
        bindparam("tenant_id", type_=PGUUID(as_uuid=True)),
    )

    rows = (await session.execute(sql, {"campaign_ids": campaign_ids, "tenant_id": tenant_id})).all()
    return {row.campaign_id: int(row.alert_count) for row in rows}


def _campaign_to_read(row, divergence_alert_count: int = 0) -> AttestationCampaignRead:
    c = row.AttestationCampaign
    rate_pct = None
    if c.total_recipients and c.total_recipients > 0:
        rate_pct = round((c.response_count / c.total_recipients) * 100, 1)
    return AttestationCampaignRead(
        campaign_id=c.campaign_id,
        tenant_id=c.tenant_id,
        campaign_name=c.campaign_name,
        campaign_type=c.campaign_type,
        created_by=c.created_by,
        creator_name=row.creator_name or "",
        target_subscriptions=c.target_subscriptions,
        target_business_units=c.target_business_units,
        due_date=c.due_date,
        status=c.status,
        response_count=c.response_count,
        total_recipients=c.total_recipients,
        response_rate_pct=rate_pct,
        divergence_alert_count=divergence_alert_count,
        notes=c.notes,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _response_to_read(row) -> AttestationResponseRead:
    r = row.AttestationResponse
    return AttestationResponseRead(
        response_id=r.response_id,
        campaign_id=r.campaign_id,
        tenant_id=r.tenant_id,
        subscription_id=r.subscription_id,
        subscription_product_name=row.product_name or "",
        respondent_id=r.respondent_id,
        respondent_name=row.respondent_name or "",
        usage_frequency=r.usage_frequency,
        criticality_assessment=r.criticality_assessment,
        renewal_recommendation=r.renewal_recommendation,
        comments=r.comments,
        alternative_product_ids=r.alternative_product_ids,
        would_notice_if_removed=r.would_notice_if_removed,
        responded_at=r.responded_at,
    )


async def list_campaigns(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AttestationCampaign], int]:
    base = select(AttestationCampaign).where(
        AttestationCampaign.tenant_id == tenant_id,
        AttestationCampaign.deleted_at.is_(None),
    )
    count_q = (
        select(func.count())
        .select_from(AttestationCampaign)
        .where(
            AttestationCampaign.tenant_id == tenant_id,
            AttestationCampaign.deleted_at.is_(None),
        )
    )
    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(AttestationCampaign.created_at.desc()).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def list_campaigns_read(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AttestationCampaignRead], int]:
    """List campaigns with creator_name via JOIN — returns typed schema objects."""
    where = [
        AttestationCampaign.tenant_id == tenant_id,
        AttestationCampaign.deleted_at.is_(None),
    ]
    count_q = (
        select(func.count())
        .select_from(AttestationCampaign)
        .where(*where)
    )
    total = (await session.execute(count_q)).scalar_one()
    stmt = (
        select(AttestationCampaign, UserAccount.full_name.label("creator_name"))
        .outerjoin(UserAccount, AttestationCampaign.created_by == UserAccount.user_id)
        .where(*where)
        .order_by(AttestationCampaign.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()
    campaign_ids = [row.AttestationCampaign.campaign_id for row in rows]
    div_counts = await get_divergence_alert_counts(session, campaign_ids, tenant_id)
    return [
        _campaign_to_read(row, div_counts.get(row.AttestationCampaign.campaign_id, 0))
        for row in rows
    ], total


async def get_campaign_read(
    session: AsyncSession, campaign_id: UUID
) -> AttestationCampaignRead | None:
    """Fetch a single campaign with creator_name via JOIN — returns typed schema object."""
    stmt = (
        select(AttestationCampaign, UserAccount.full_name.label("creator_name"))
        .outerjoin(UserAccount, AttestationCampaign.created_by == UserAccount.user_id)
        .where(
            AttestationCampaign.campaign_id == campaign_id,
            AttestationCampaign.deleted_at.is_(None),
        )
    )
    row = (await session.execute(stmt)).one_or_none()
    if row is None:
        return None
    tenant_id = row.AttestationCampaign.tenant_id
    div_counts = await get_divergence_alert_counts(session, [campaign_id], tenant_id)
    return _campaign_to_read(row, div_counts.get(campaign_id, 0))


async def get_campaign_by_id(
    session: AsyncSession, campaign_id: UUID
) -> AttestationCampaign | None:
    result = await session.execute(
        select(AttestationCampaign).where(
            AttestationCampaign.campaign_id == campaign_id,
            AttestationCampaign.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_campaign(
    session: AsyncSession, campaign: AttestationCampaign
) -> AttestationCampaign:
    session.add(campaign)
    await session.flush()
    result = await session.execute(select(AttestationCampaign).where(AttestationCampaign.campaign_id == campaign.campaign_id))
    return result.scalar_one()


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
        .where(
            AttestationResponse.campaign_id == campaign_id,
            AttestationResponse.deleted_at.is_(None),
        )
        .order_by(AttestationResponse.responded_at.asc())
    )
    return list(result.scalars().all())


async def list_responses_read(
    session: AsyncSession, campaign_id: UUID
) -> list[AttestationResponseRead]:
    """List responses with respondent_name and product_name via JOIN."""
    stmt = (
        select(
            AttestationResponse,
            UserAccount.full_name.label("respondent_name"),
            VendorProduct.product_name.label("product_name"),
        )
        .outerjoin(UserAccount, AttestationResponse.respondent_id == UserAccount.user_id)
        .outerjoin(Subscription, AttestationResponse.subscription_id == Subscription.subscription_id)
        .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .where(
            AttestationResponse.campaign_id == campaign_id,
            AttestationResponse.deleted_at.is_(None),
        )
        .order_by(AttestationResponse.responded_at.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [_response_to_read(row) for row in rows]


async def get_response_read(
    session: AsyncSession, response_id: UUID
) -> AttestationResponseRead | None:
    """Fetch a single response with respondent_name and product_name via JOIN."""
    stmt = (
        select(
            AttestationResponse,
            UserAccount.full_name.label("respondent_name"),
            VendorProduct.product_name.label("product_name"),
        )
        .outerjoin(UserAccount, AttestationResponse.respondent_id == UserAccount.user_id)
        .outerjoin(Subscription, AttestationResponse.subscription_id == Subscription.subscription_id)
        .outerjoin(VendorProduct, Subscription.product_id == VendorProduct.product_id)
        .where(
            AttestationResponse.response_id == response_id,
            AttestationResponse.deleted_at.is_(None),
        )
    )
    row = (await session.execute(stmt)).one_or_none()
    return _response_to_read(row) if row else None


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
    result = await session.execute(select(AttestationResponse).where(AttestationResponse.response_id == response.response_id))
    return result.scalar_one()


# ─── SubscriptionUserAssignment (cross-domain) ──────────────────────────────


async def get_subscription_user_assignments(
    session: AsyncSession,
    subscription_ids: list[UUID],
    business_unit_ids: list[UUID] | None,
) -> list[SubscriptionUserAssignment]:
    """Query active user assignments for given subscriptions.

    Filters: removed_date IS NULL, user_email IS NOT NULL, deleted_at IS NULL.
    Optionally further filtered by business_unit_id if business_unit_ids is set.
    """
    stmt = (
        select(SubscriptionUserAssignment)
        .where(
            SubscriptionUserAssignment.subscription_id.in_(subscription_ids),
            SubscriptionUserAssignment.removed_date.is_(None),
            SubscriptionUserAssignment.user_email.isnot(None),
            SubscriptionUserAssignment.deleted_at.is_(None),
        )
    )
    if business_unit_ids:
        stmt = stmt.where(SubscriptionUserAssignment.business_unit_id.in_(business_unit_ids))
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def is_licensed_user(
    session: AsyncSession,
    subscription_id: UUID,
    user_email: str,
) -> bool:
    """Check if user is an active assignment for this subscription."""
    result = await session.execute(
        select(SubscriptionUserAssignment)
        .where(
            SubscriptionUserAssignment.subscription_id == subscription_id,
            SubscriptionUserAssignment.user_email == user_email,
            SubscriptionUserAssignment.removed_date.is_(None),
            SubscriptionUserAssignment.deleted_at.is_(None),
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


# ─── AttestationCampaignRecipient ────────────────────────────────────────────


async def create_campaign_recipient(
    session: AsyncSession,
    recipient: AttestationCampaignRecipient,
) -> AttestationCampaignRecipient:
    session.add(recipient)
    await session.flush()
    result = await session.execute(select(AttestationCampaignRecipient).where(AttestationCampaignRecipient.recipient_id == recipient.recipient_id))
    return result.scalar_one()


async def list_campaign_recipients(
    session: AsyncSession,
    campaign_id: UUID,
) -> list[AttestationCampaignRecipient]:
    result = await session.execute(
        select(AttestationCampaignRecipient)
        .where(
            AttestationCampaignRecipient.campaign_id == campaign_id,
            AttestationCampaignRecipient.deleted_at.is_(None),
        )
        .order_by(AttestationCampaignRecipient.created_at.asc())
    )
    return list(result.scalars().all())


async def get_my_survey_recipients(
    session: AsyncSession,
    user_id: UUID,
) -> list[AttestationCampaignRecipient]:
    """Return all campaign recipient records for a given user (Phase 2).

    Relationships (campaign, subscription) are loaded via lazy="selectin"
    on the model — no extra options needed.
    """
    result = await session.execute(
        select(AttestationCampaignRecipient)
        .where(
            AttestationCampaignRecipient.user_id == user_id,
            AttestationCampaignRecipient.deleted_at.is_(None),
        )
        .order_by(AttestationCampaignRecipient.created_at.asc())
    )
    return list(result.scalars().all())


async def update_campaign_recipient_responded(
    session: AsyncSession,
    campaign_id: UUID,
    user_id: UUID,
    subscription_id: UUID,
    responded_at,
) -> None:
    """Set responded_at on the matching recipient record (Task 5)."""
    from sqlalchemy import update as sql_update
    await session.execute(
        sql_update(AttestationCampaignRecipient)
        .where(
            AttestationCampaignRecipient.campaign_id == campaign_id,
            AttestationCampaignRecipient.user_id == user_id,
            AttestationCampaignRecipient.subscription_id == subscription_id,
            AttestationCampaignRecipient.deleted_at.is_(None),
        )
        .values(responded_at=responded_at)
    )
    await session.flush()


async def mark_campaign_emails_sent(
    session: AsyncSession,
    campaign_id: UUID,
    email_sent_at,
) -> None:
    """Bulk-set email_sent_at on all recipient rows for a campaign (Task 4)."""
    from sqlalchemy import update as sql_update
    await session.execute(
        sql_update(AttestationCampaignRecipient)
        .where(
            AttestationCampaignRecipient.campaign_id == campaign_id,
            AttestationCampaignRecipient.deleted_at.is_(None),
        )
        .values(email_sent_at=email_sent_at)
    )
    await session.flush()


# ─── Response CRUD (Phase 4) ──────────────────────────────────────────────────


async def get_response_by_id(
    session: AsyncSession,
    response_id: UUID,
) -> AttestationResponse | None:
    """Fetch a single AttestationResponse by primary key."""
    result = await session.execute(
        select(AttestationResponse).where(
            AttestationResponse.response_id == response_id,
            AttestationResponse.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def update_response(
    session: AsyncSession,
    response: AttestationResponse,
    data: dict,
) -> AttestationResponse:
    """Apply a partial update dict to an AttestationResponse and flush."""
    for key, value in data.items():
        setattr(response, key, value)
    await session.flush()
    await session.refresh(response)
    return response


# ─── Cancel Signals (Phase 5) ────────────────────────────────────────────────


async def get_responses_from_closed_campaigns(
    session: AsyncSession,
    tenant_id: UUID,
) -> list[tuple]:
    """Return all attestation responses from CLOSED campaigns with campaign metadata.

    Each row is: (AttestationResponse, campaign_name, campaign_created_at, response_count, total_recipients)
    Used by get_cancel_signals() to compute per-subscription cancel aggregates.
    """
    from app.shared.enums import AttestationCampaignStatus

    result = await session.execute(
        select(
            AttestationResponse,
            AttestationCampaign.campaign_name,
            AttestationCampaign.created_at.label("campaign_created_at"),
            AttestationCampaign.response_count,
            AttestationCampaign.total_recipients,
        )
        .join(AttestationCampaign, AttestationResponse.campaign_id == AttestationCampaign.campaign_id)
        .where(
            AttestationResponse.tenant_id == tenant_id,
            AttestationResponse.deleted_at.is_(None),
            AttestationCampaign.status == AttestationCampaignStatus.CLOSED,
        )
        .order_by(AttestationCampaign.created_at.desc())
    )
    return list(result.all())


# ─── Alternative Product Signals (Phase 4) ───────────────────────────────────


async def get_alternative_product_signals(
    session: AsyncSession,
    tenant_id: UUID,
    subscription_ids: list[UUID] | None = None,
) -> list[AlternativeProductSignal]:
    """Aggregate alternative_product_ids across all responses.

    Returns pairs: (subscription's product_id, alternative_product_id, mention_count)
    ordered by mention_count DESC.

    Uses LATERAL unnest to expand the alternative_product_ids array.
    Cross-domain JOIN dependencies: subscriptions, vendor_products (read-only joins).

    subscription_ids: when provided, restricts results to those subscriptions only.
    Pass [UUID(s) for s in campaign.target_subscriptions] to scope to a campaign.
    """
    # Use bindparam with explicit PGUUID type so SQLAlchemy handles UUID coercion —
    # no ::uuid casts on parameters needed (and :param::uuid is forbidden in text()
    # because the :: confuses SQLAlchemy's parameter regex, silently dropping substitution).
    sub_filter = ""
    typed_params: list = [bindparam("tenant_id", type_=PGUUID(as_uuid=True))]
    params: dict = {"tenant_id": tenant_id}  # UUID object — no str() conversion needed

    if subscription_ids:
        # expanding=True: SQLAlchemy expands a single :subscription_ids param into
        # ($1, $2, ...) at execution time — no manual numbered placeholder building.
        sub_filter = "AND ar.subscription_id IN :subscription_ids"
        typed_params.append(
            bindparam("subscription_ids", expanding=True, type_=PGUUID(as_uuid=True))
        )
        params["subscription_ids"] = subscription_ids  # list[UUID] — no str() conversion

    sql = text(f"""
        WITH product_respondent_counts AS (
            -- Total distinct respondents per product across all matching subscriptions.
            -- Product-scoped (not subscription-scoped) so that one product with two
            -- subscriptions collapses to a single (product, alternative) row rather
            -- than producing duplicate pairs with different respondent_counts.
            -- Applies the same subscription filter as the outer query so the denominator
            -- is consistent with the filtered subscription set.
            SELECT s.product_id, COUNT(DISTINCT ar.respondent_id) AS total_respondents
            FROM attestation_responses ar
            JOIN subscriptions s ON ar.subscription_id = s.subscription_id
            WHERE ar.tenant_id = :tenant_id
              AND ar.deleted_at IS NULL
              {sub_filter}
            GROUP BY s.product_id
        )
        SELECT
            s.product_id,
            mp.product_name,
            unnested.alt_id::uuid                          AS alternative_product_id,
            ap.product_name                                AS alternative_product_name,
            COUNT(*)                                       AS mention_count,
            prc.total_respondents                          AS respondent_count
        FROM attestation_responses ar
        JOIN subscriptions s
            ON ar.subscription_id = s.subscription_id
        JOIN product_respondent_counts prc
            ON prc.product_id = s.product_id
        LEFT JOIN vendor_products mp
            ON s.product_id = mp.product_id
        JOIN LATERAL unnest(ar.alternative_product_ids) AS unnested(alt_id) ON TRUE
        LEFT JOIN vendor_products ap
            ON ap.product_id = unnested.alt_id::uuid
        WHERE ar.tenant_id   = :tenant_id
          AND ar.deleted_at  IS NULL
          AND ar.alternative_product_ids IS NOT NULL
          {sub_filter}
        GROUP BY
            s.product_id,
            mp.product_name,
            unnested.alt_id,
            ap.product_name,
            prc.total_respondents
        ORDER BY mention_count DESC
    """).bindparams(*typed_params)

    rows = (await session.execute(sql, params)).all()

    signals: list[AlternativeProductSignal] = []
    for row in rows:
        respondent_count = int(row.respondent_count or 0)
        mention_count = int(row.mention_count or 0)
        mention_pct = (
            Decimal(mention_count) / Decimal(respondent_count) * Decimal("100")
            if respondent_count > 0
            else Decimal("0")
        )
        signals.append(
            AlternativeProductSignal(
                product_id=row.product_id,
                product_name=row.product_name,
                alternative_product_id=row.alternative_product_id,
                alternative_product_name=row.alternative_product_name,
                mention_count=mention_count,
                respondent_count=respondent_count,
                mention_pct=mention_pct,
            )
        )

    return signals
