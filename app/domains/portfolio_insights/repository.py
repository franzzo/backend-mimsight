"""Portfolio Insights — repository layer.

All functions return typed Pydantic models (ApiResponseModel subclasses) or ORM models.
Never returns list[dict]. Cross-domain JOINs use top-level imports per §18.5.

Re-select rule (§18.1 / backend/CLAUDE.md §Async SQLAlchemy):
Every upsert_* function MUST re-select the row after session.flush() so that
lazy="selectin" relationships load within the async greenlet before serialization.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

# cross-domain JOIN dependency
from app.domains.vendors.models import Vendor, VendorProduct  # noqa: F401
# cross-domain JOIN dependency
from app.domains.contracts.models import Contract, Subscription  # noqa: F401
# cross-domain JOIN dependency
from app.domains.overlaps.models import OverlapAnalysis  # noqa: F401
# cross-domain JOIN dependency
from app.domains.usage.models import UsageMetric  # noqa: F401
# cross-domain JOIN dependency
from app.domains.benchmarks.models import BenchmarkAggregate  # noqa: F401

from app.domains.portfolio_insights.models import (
    ActionableInsight,
    ProductEmbeddednessProfile,
    ScoringPreset,
    TenantScoringConfig,
    TenantScoringConfigHistory,
    TenantSubscriptionEmbeddedness,
    VendorRiskScore,
)
from app.domains.portfolio_insights.schemas import (
    ClusterRow,
    PortfolioOverviewItem,
    ScoringPresetRead,
)

if TYPE_CHECKING:
    # These types live in scoring/ (session 1c). Imported only for type-checking.
    from app.domains.portfolio_insights.scoring.concentration import SubscriptionConcentrationInput
    from app.domains.portfolio_insights.scoring.embeddedness import SubscriptionRollupInput


# ─── Recompute input dataclass ────────────────────────────────────────────────

@dataclass
class VendorRiskRecomputeData:
    """All inputs needed to recompute a vendor's risk score for one tenant."""
    vendor_id: UUID
    vendor_name: str
    switching_difficulty_score: Decimal   # 0–100 normalised from SwitchingDifficulty enum
    primary_segment: str | None

    # Spend
    tenant_total_spend: Decimal
    vendor_total_spend: Decimal

    # Renewal factors (derived from most-urgent contract)
    days_to_expiry: int | None
    has_owner: bool
    auto_renewal: bool
    notice_deadline_days: int | None   # min(days_to_expiry - notice_period_days)

    # Overlap
    composite_overlap_score: Decimal
    overlap_segment_match: bool

    # Pricing
    benchmark_delta_pct: Decimal | None
    discount_vs_typical_pct: Decimal | None

    # Usage
    avg_utilisation_pct: Decimal | None

    # Governance
    missing_attestations_count: int

    # Dependency-matrix axes
    max_criticality_score: Decimal       # 0–100 from taxonomy_criticalities.numeric_value

    # Embeddedness rollup
    embeddedness_rollup_score: Decimal   # 0–12 from TenantSubscriptionEmbeddedness


# SwitchingDifficulty → 0–100
_SWITCH_SCORE: dict[str, Decimal] = {
    "LOW": Decimal("10"),
    "LOW_MEDIUM": Decimal("25"),
    "MEDIUM": Decimal("40"),
    "MEDIUM_HIGH": Decimal("60"),
    "HIGH": Decimal("75"),
    "VERY_HIGH": Decimal("90"),
}


# ─── Writes ──────────────────────────────────────────────────────────────────

async def upsert_vendor_risk_score(
    session: AsyncSession, score: VendorRiskScore,
) -> VendorRiskScore:
    """Upsert a vendor risk score row.

    Unique constraint: (tenant_id, vendor_id) WHERE deleted_at IS NULL.
    Strategy: look up existing active row; update fields in place if found,
    insert if not found. Re-selects after flush per §18.1.
    """
    existing_result = await session.execute(
        select(VendorRiskScore).where(
            VendorRiskScore.tenant_id == score.tenant_id,
            VendorRiskScore.vendor_id == score.vendor_id,
            VendorRiskScore.deleted_at.is_(None),
        )
    )
    existing = existing_result.scalar_one_or_none()

    if existing is not None:
        # Update in place — preserves score_id and created_at
        existing.computed_at = score.computed_at
        existing.renewal_factor = score.renewal_factor
        existing.concentration_factor = score.concentration_factor
        existing.overlap_factor = score.overlap_factor
        existing.pricing_factor = score.pricing_factor
        existing.usage_factor = score.usage_factor
        existing.governance_factor = score.governance_factor
        existing.final_score = score.final_score
        existing.risk_level = score.risk_level
        existing.business_criticality = score.business_criticality
        existing.switching_difficulty = score.switching_difficulty
        existing.embeddedness_rollup = score.embeddedness_rollup
        existing.quadrant = score.quadrant
        existing.tenant_spend = score.tenant_spend
        existing.currency_code = score.currency_code
        existing.spend_share_pct = score.spend_share_pct
        existing.rationale_json = score.rationale_json
        await session.flush()
        target_id = existing.score_id
    else:
        session.add(score)
        await session.flush()
        # score.score_id is populated by flush() via the column default
        target_id = score.score_id

    # Re-select to load lazy="selectin" vendor relationship (§18.1)
    result = await session.execute(
        select(VendorRiskScore).where(VendorRiskScore.score_id == target_id),
    )
    return result.scalar_one()


async def upsert_subscription_embeddedness(
    session: AsyncSession, row: TenantSubscriptionEmbeddedness,
) -> TenantSubscriptionEmbeddedness:
    """Insert a new subscription embeddedness row.

    Re-selects after flush to initialise lazy="selectin" subscription relationship (§18.1).
    For updates to existing rows, use update_subscription_embeddedness instead.
    """
    session.add(row)
    await session.flush()
    result = await session.execute(
        select(TenantSubscriptionEmbeddedness).where(
            TenantSubscriptionEmbeddedness.embeddedness_id == row.embeddedness_id,
        ),
    )
    return result.scalar_one()


async def update_subscription_embeddedness(
    session: AsyncSession, row: TenantSubscriptionEmbeddedness,
) -> TenantSubscriptionEmbeddedness:
    """Re-select an already-mutated subscription embeddedness row after flush (§18.1)."""
    await session.flush()
    result = await session.execute(
        select(TenantSubscriptionEmbeddedness).where(
            TenantSubscriptionEmbeddedness.embeddedness_id == row.embeddedness_id,
        ),
    )
    return result.scalar_one()


async def upsert_product_profile(
    session: AsyncSession, row: ProductEmbeddednessProfile,
) -> ProductEmbeddednessProfile:
    """Re-selects after flush to initialise lazy="selectin" product relationship (§18.1)."""
    session.add(row)
    await session.flush()
    result = await session.execute(
        select(ProductEmbeddednessProfile).where(
            ProductEmbeddednessProfile.profile_id == row.profile_id,
        ),
    )
    return result.scalar_one()


async def insert_actionable_insights(
    session: AsyncSession, rows: list[ActionableInsight],
) -> int:
    """Bulk insert new insight rows. Returns inserted count."""
    raise NotImplementedError


async def write_scoring_config_history(
    session: AsyncSession,
    tenant_id: UUID,
    changed_by: UUID,
    previous: dict,
    new: dict,
    reason: str | None,
) -> None:
    raise NotImplementedError


# ─── Reads (typed, never list[dict]) ─────────────────────────────────────────

async def get_vendor_risk_scores(
    session: AsyncSession, tenant_id: UUID,
) -> list[VendorRiskScore]:
    """Return all active vendor_risk_scores rows for this tenant."""
    result = await session.execute(
        select(VendorRiskScore).where(
            VendorRiskScore.tenant_id == tenant_id,
            VendorRiskScore.deleted_at.is_(None),
        )
    )
    return list(result.scalars().all())


async def get_tenant_total_spend(
    session: AsyncSession, tenant_id: UUID,
) -> Decimal:
    """SUM annual_cost for all active subscriptions in non-expired/terminated contracts."""
    row = await session.execute(
        text("""
            SELECT COALESCE(SUM(s.annual_cost), 0) AS total
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id))
    )
    return Decimal(str(row.scalar_one()))


async def get_subs_with_overlap_and_utilisation(
    session: AsyncSession, tenant_id: UUID,
) -> "list[SubscriptionConcentrationInput]":
    """Return per-subscription concentration inputs for the tenant.

    For each active subscription: vendor_id, annual_cost, max composite overlap score
    (across non-excluded overlap_analyses), and average utilisation_pct from usage_records.
    """
    from app.domains.portfolio_insights.scoring.concentration import SubscriptionConcentrationInput

    rows = await session.execute(
        text("""
            WITH sub_overlaps AS (
                SELECT sub_id, MAX(composite_overlap_score) AS max_overlap
                FROM (
                    SELECT subscription_a_id AS sub_id, composite_overlap_score
                    FROM overlap_analyses
                    WHERE tenant_id = CAST(:tid AS uuid)
                      AND is_excluded = false
                      AND deleted_at IS NULL
                    UNION ALL
                    SELECT subscription_b_id AS sub_id, composite_overlap_score
                    FROM overlap_analyses
                    WHERE tenant_id = CAST(:tid AS uuid)
                      AND is_excluded = false
                      AND deleted_at IS NULL
                ) all_sides
                GROUP BY sub_id
            ),
            sub_util AS (
                SELECT subscription_id, AVG(utilisation_pct) AS avg_util
                FROM usage_records
                WHERE tenant_id = CAST(:tid AS uuid)
                GROUP BY subscription_id
            )
            SELECT
                s.subscription_id,
                c.vendor_id,
                s.annual_cost,
                COALESCE(so.max_overlap, 0)::numeric  AS composite_overlap_score,
                su.avg_util
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            LEFT JOIN sub_overlaps so ON so.sub_id = s.subscription_id
            LEFT JOIN sub_util su ON su.subscription_id = s.subscription_id
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id))
    )
    return [
        SubscriptionConcentrationInput(
            subscription_id=UUID(str(r.subscription_id)),
            vendor_id=UUID(str(r.vendor_id)),
            annual_cost=Decimal(str(r.annual_cost)),
            composite_overlap_score=Decimal(str(r.composite_overlap_score)),
            utilisation_pct=Decimal(str(r.avg_util)) if r.avg_util is not None else None,
        )
        for r in rows
    ]


async def get_cluster_rows_by_segment(
    session: AsyncSession, tenant_id: UUID,
) -> list[ClusterRow]:
    raise NotImplementedError


async def get_cluster_rows_by_market_sector(
    session: AsyncSession, tenant_id: UUID,
) -> list[ClusterRow]:
    raise NotImplementedError


async def get_portfolio_overview_rows(
    session: AsyncSession, tenant_id: UUID,
) -> list[PortfolioOverviewItem]:
    raise NotImplementedError


async def list_product_profiles(
    session: AsyncSession, product_id: UUID | None = None,
) -> list[ProductEmbeddednessProfile]:
    """Return all active (non-deleted) product embeddedness profiles.

    Optionally filtered by product_id.
    """
    stmt = select(ProductEmbeddednessProfile).where(
        ProductEmbeddednessProfile.deleted_at.is_(None),
    )
    if product_id is not None:
        stmt = stmt.where(ProductEmbeddednessProfile.product_id == product_id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_product_profile_by_id(
    session: AsyncSession, profile_id: UUID,
) -> ProductEmbeddednessProfile | None:
    """Fetch a single platform profile by PK (includes soft-deleted rows for admin ops)."""
    result = await session.execute(
        select(ProductEmbeddednessProfile).where(
            ProductEmbeddednessProfile.profile_id == profile_id,
            ProductEmbeddednessProfile.deleted_at.is_(None),
        ),
    )
    return result.scalar_one_or_none()


async def get_product_profile(
    session: AsyncSession, product_id: UUID, usage_context: str | None,
) -> ProductEmbeddednessProfile | None:
    """Exact match on (product_id, usage_context). Caller falls back to usage_context=None."""
    if usage_context is None:
        result = await session.execute(
            select(ProductEmbeddednessProfile).where(
                ProductEmbeddednessProfile.product_id == product_id,
                ProductEmbeddednessProfile.usage_context.is_(None),
                ProductEmbeddednessProfile.deleted_at.is_(None),
            ),
        )
    else:
        result = await session.execute(
            select(ProductEmbeddednessProfile).where(
                ProductEmbeddednessProfile.product_id == product_id,
                ProductEmbeddednessProfile.usage_context == usage_context,
                ProductEmbeddednessProfile.deleted_at.is_(None),
            ),
        )
    return result.scalar_one_or_none()


async def get_subscription_embeddedness_by_subscription(
    session: AsyncSession, tenant_id: UUID, subscription_id: UUID,
) -> TenantSubscriptionEmbeddedness | None:
    """Fetch the active embeddedness row for a given subscription within this tenant."""
    result = await session.execute(
        select(TenantSubscriptionEmbeddedness).where(
            TenantSubscriptionEmbeddedness.tenant_id == tenant_id,
            TenantSubscriptionEmbeddedness.subscription_id == subscription_id,
            TenantSubscriptionEmbeddedness.deleted_at.is_(None),
        ),
    )
    return result.scalar_one_or_none()


async def get_subscription_embeddedness_by_id(
    session: AsyncSession, tenant_id: UUID, embeddedness_id: UUID,
) -> TenantSubscriptionEmbeddedness | None:
    """Fetch a subscription embeddedness row by its own PK within this tenant."""
    result = await session.execute(
        select(TenantSubscriptionEmbeddedness).where(
            TenantSubscriptionEmbeddedness.tenant_id == tenant_id,
            TenantSubscriptionEmbeddedness.embeddedness_id == embeddedness_id,
            TenantSubscriptionEmbeddedness.deleted_at.is_(None),
        ),
    )
    return result.scalar_one_or_none()


async def get_subscription_rollup_inputs(
    session: AsyncSession, tenant_id: UUID, vendor_id: UUID,
) -> "list[SubscriptionRollupInput]":
    """Collect per-subscription embeddedness rollup inputs for one vendor+tenant.

    Joins subscriptions → contracts (for vendor_id filter), then left-joins
    tenant_subscription_embeddedness (for score) and vendor_products + taxonomy_criticalities
    (for criticality numeric_value).
    Only returns subscriptions that have an active embeddedness row.
    """
    from app.domains.portfolio_insights.scoring.embeddedness import SubscriptionRollupInput

    rows = await session.execute(
        text("""
            SELECT
                s.subscription_id,
                s.product_id,
                s.annual_cost,
                s.licensed_seats,
                tse.embeddedness_score,
                COALESCE(tc.numeric_value, 50) AS criticality_value
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            JOIN tenant_subscription_embeddedness tse
                ON tse.subscription_id = s.subscription_id
                AND tse.tenant_id = CAST(:tid AS uuid)
                AND tse.deleted_at IS NULL
            JOIN vendor_products vp ON vp.product_id = s.product_id
            LEFT JOIN taxonomy_criticalities tc ON tc.code = vp.product_criticality
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND c.vendor_id = CAST(:vid AS uuid)
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id), vid=str(vendor_id))
    )
    return [
        SubscriptionRollupInput(
            subscription_id=UUID(str(r.subscription_id)),
            product_id=UUID(str(r.product_id)),
            score_0_to_12=Decimal(str(r.embeddedness_score)),
            annual_cost=Decimal(str(r.annual_cost)),
            licensed_seats=r.licensed_seats,
            criticality_value=Decimal(str(r.criticality_value)),
        )
        for r in rows
    ]


async def get_active_insights(
    session: AsyncSession,
    tenant_id: UUID,
    rule_code: str | None = None,
    since: datetime | None = None,
) -> list[ActionableInsight]:
    raise NotImplementedError


async def get_scoring_presets(session: AsyncSession) -> list[ScoringPreset]:
    raise NotImplementedError


async def get_tenant_scoring_config(
    session: AsyncSession, tenant_id: UUID,
) -> TenantScoringConfig | None:
    raise NotImplementedError


# ─── Recompute helpers ────────────────────────────────────────────────────────

async def get_active_vendor_ids_for_tenant(
    session: AsyncSession, tenant_id: UUID,
) -> list[UUID]:
    """Return distinct vendor IDs that have active subscriptions for this tenant."""
    rows = await session.execute(
        text("""
            SELECT DISTINCT c.vendor_id
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id))
    )
    return [UUID(str(r.vendor_id)) for r in rows]


async def get_vendor_risk_recompute_data(
    session: AsyncSession, tenant_id: UUID, vendor_id: UUID,
) -> VendorRiskRecomputeData | None:
    """Collect all inputs needed to recompute one vendor's risk score.

    Returns None if the vendor has no active subscriptions for this tenant.
    Queries are explicit (no RLS reliance) so they work in both tenant-session
    and raw-session contexts (e.g. background worker calls).
    """
    # ── Vendor meta ──────────────────────────────────────────────────────────
    vendor_row = await session.execute(
        text("""
            SELECT vendor_id, vendor_name, switching_difficulty, primary_segment
            FROM vendors
            WHERE vendor_id = CAST(:vid AS uuid)
              AND deleted_at IS NULL
        """).bindparams(vid=str(vendor_id))
    )
    vendor = vendor_row.mappings().first()
    if vendor is None:
        return None

    switching_score = _SWITCH_SCORE.get(
        vendor["switching_difficulty"] or "", Decimal("50")
    )

    # ── Tenant total spend ────────────────────────────────────────────────────
    total_row = await session.execute(
        text("""
            SELECT COALESCE(SUM(s.annual_cost), 0) AS total
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id))
    )
    tenant_total = Decimal(str(total_row.scalar_one()))

    # ── Vendor subscriptions + contract renewal data ──────────────────────────
    subs_rows = await session.execute(
        text("""
            SELECT
                s.subscription_id,
                s.annual_cost,
                s.internal_owner_id         AS sub_owner_id,
                c.contract_end_date,
                c.notice_period_days,
                c.auto_renewal,
                c.internal_owner_id         AS contract_owner_id,
                c.backup_owner_id
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND c.vendor_id = CAST(:vid AS uuid)
              AND s.deleted_at IS NULL AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id), vid=str(vendor_id))
    )
    subs = subs_rows.mappings().all()
    if not subs:
        return None

    from datetime import date as date_type
    today = date_type.today()
    vendor_spend = sum(Decimal(str(r["annual_cost"])) for r in subs)

    # Aggregate renewal fields across all contracts (take worst-case)
    days_to_expiry: int | None = None
    notice_deadline_days: int | None = None
    has_owner = False
    has_auto_renewal = False

    for r in subs:
        if r["sub_owner_id"] or r["contract_owner_id"] or r["backup_owner_id"]:
            has_owner = True
        if r["auto_renewal"]:
            has_auto_renewal = True
        if r["contract_end_date"]:
            d = (r["contract_end_date"] - today).days
            if days_to_expiry is None or d < days_to_expiry:
                days_to_expiry = d
            # Notice deadline: days remaining to give notice
            notice_pd = r["notice_period_days"] or 0
            nd = d - notice_pd
            if notice_deadline_days is None or nd < notice_deadline_days:
                notice_deadline_days = nd

    # ── Overlap (max composite score for vendor's subscriptions) ─────────────
    sub_ids = [str(r["subscription_id"]) for r in subs]
    sub_ids_pg = "{" + ",".join(sub_ids) + "}"

    overlap_row = await session.execute(
        text("""
            SELECT MAX(composite_overlap_score) AS max_overlap
            FROM overlap_analyses
            WHERE tenant_id = CAST(:tid AS uuid)
              AND is_excluded = false
              AND deleted_at IS NULL
              AND (
                  subscription_a_id = ANY(CAST(:sub_ids AS uuid[]))
                  OR subscription_b_id = ANY(CAST(:sub_ids AS uuid[]))
              )
        """).bindparams(tid=str(tenant_id), sub_ids=sub_ids_pg)
    )
    composite_overlap = Decimal(str(overlap_row.scalar_one() or 0))

    # Segment match: any non-excluded overlap where the partner vendor shares segment
    seg_match_row = await session.execute(
        text("""
            SELECT EXISTS (
                SELECT 1
                FROM overlap_analyses oa
                JOIN subscriptions sa ON sa.subscription_id = oa.subscription_a_id
                JOIN contracts ca ON ca.contract_id = sa.contract_id
                JOIN vendors va ON va.vendor_id = ca.vendor_id
                JOIN subscriptions sb ON sb.subscription_id = oa.subscription_b_id
                JOIN contracts cb ON cb.contract_id = sb.contract_id
                JOIN vendors vb ON vb.vendor_id = cb.vendor_id
                WHERE oa.tenant_id = CAST(:tid AS uuid)
                  AND oa.is_excluded = false
                  AND oa.deleted_at IS NULL
                  AND (
                      oa.subscription_a_id = ANY(CAST(:sub_ids AS uuid[]))
                      OR oa.subscription_b_id = ANY(CAST(:sub_ids AS uuid[]))
                  )
                  AND va.primary_segment = vb.primary_segment
                  AND va.vendor_id <> vb.vendor_id
            )
        """).bindparams(tid=str(tenant_id), sub_ids=sub_ids_pg)
    )
    overlap_segment_match = bool(seg_match_row.scalar_one())

    # ── Benchmark delta (compare vendor spend vs median for products) ────────
    # Simple approach: for most recent benchmark_aggregates row for vendor's products,
    # compute (vendor per-seat cost / benchmark median per-seat cost - 1) * 100.
    benchmark_row = await session.execute(
        text("""
            SELECT
                ba.median_annual_cost,
                ba.avg_discount_from_list
            FROM benchmark_aggregates ba
            JOIN vendor_products vp ON vp.product_id = ba.product_id
            WHERE vp.vendor_id = CAST(:vid AS uuid)
              AND ba.deleted_at IS NULL
              AND ba.contributor_count >= 3
            ORDER BY ba.computed_at DESC
            LIMIT 1
        """).bindparams(vid=str(vendor_id))
    )
    bm = benchmark_row.mappings().first()
    benchmark_delta_pct: Decimal | None = None
    discount_vs_typical_pct: Decimal | None = None
    if bm and bm["median_annual_cost"] and bm["median_annual_cost"] > 0:
        # Compare vendor's actual spend vs benchmark median
        delta = ((vendor_spend / Decimal(str(bm["median_annual_cost"]))) - 1) * 100
        benchmark_delta_pct = delta
    if bm and bm["avg_discount_from_list"] is not None:
        discount_vs_typical_pct = Decimal(str(bm["avg_discount_from_list"]))

    # ── Usage / utilisation ───────────────────────────────────────────────────
    util_row = await session.execute(
        text("""
            SELECT AVG(ur.utilisation_pct) AS avg_util
            FROM usage_records ur
            WHERE ur.tenant_id = CAST(:tid AS uuid)
              AND ur.subscription_id = ANY(CAST(:sub_ids AS uuid[]))
              AND ur.utilisation_pct IS NOT NULL
        """).bindparams(tid=str(tenant_id), sub_ids=sub_ids_pg)
    )
    avg_util = util_row.scalar_one()
    avg_utilisation_pct = Decimal(str(avg_util)) if avg_util is not None else None

    # ── Governance: missed attestation count ─────────────────────────────────
    # Count attestation campaigns where vendor has subscriptions + campaign is overdue
    # (status = 'ACTIVE' and due_date < today)
    att_row = await session.execute(
        text("""
            SELECT COUNT(DISTINCT ac.campaign_id) AS missing_count
            FROM attestation_campaigns ac
            JOIN attestation_campaign_recipients acr ON acr.campaign_id = ac.campaign_id
            WHERE ac.tenant_id = CAST(:tid AS uuid)
              AND acr.subscription_id = ANY(CAST(:sub_ids AS uuid[]))
              AND ac.status = 'ACTIVE'
              AND ac.deleted_at IS NULL
              AND acr.deleted_at IS NULL
              AND ac.due_date < CURRENT_DATE
        """).bindparams(tid=str(tenant_id), sub_ids=sub_ids_pg)
    )
    missing_attestations_count = int(att_row.scalar_one() or 0)

    # ── Product criticality (max numeric_value for vendor's products) ─────────
    crit_row = await session.execute(
        text("""
            SELECT COALESCE(MAX(tc.numeric_value), 50) AS max_crit
            FROM vendor_products vp
            JOIN taxonomy_criticalities tc ON tc.code = vp.product_criticality
            WHERE vp.vendor_id = CAST(:vid AS uuid)
              AND vp.deleted_at IS NULL
        """).bindparams(vid=str(vendor_id))
    )
    max_crit = crit_row.scalar_one()
    max_criticality_score = Decimal(str(max_crit)) if max_crit is not None else Decimal("50")

    # ── Embeddedness rollup ───────────────────────────────────────────────────
    embed_row = await session.execute(
        text("""
            SELECT COALESCE(AVG(tse.embeddedness_score), 0) AS rollup
            FROM tenant_subscription_embeddedness tse
            WHERE tse.tenant_id = CAST(:tid AS uuid)
              AND tse.subscription_id = ANY(CAST(:sub_ids AS uuid[]))
              AND tse.deleted_at IS NULL
        """).bindparams(tid=str(tenant_id), sub_ids=sub_ids_pg)
    )
    embed_score = embed_row.scalar_one()
    embeddedness_rollup = Decimal(str(embed_score)) if embed_score is not None else Decimal("0")

    return VendorRiskRecomputeData(
        vendor_id=UUID(str(vendor["vendor_id"])),
        vendor_name=str(vendor["vendor_name"]),
        switching_difficulty_score=switching_score,
        primary_segment=vendor["primary_segment"],
        tenant_total_spend=tenant_total,
        vendor_total_spend=vendor_spend,
        days_to_expiry=days_to_expiry,
        has_owner=has_owner,
        auto_renewal=has_auto_renewal,
        notice_deadline_days=notice_deadline_days,
        composite_overlap_score=composite_overlap,
        overlap_segment_match=overlap_segment_match,
        benchmark_delta_pct=benchmark_delta_pct,
        discount_vs_typical_pct=discount_vs_typical_pct,
        avg_utilisation_pct=avg_utilisation_pct,
        missing_attestations_count=missing_attestations_count,
        max_criticality_score=max_criticality_score,
        embeddedness_rollup_score=embeddedness_rollup,
    )
