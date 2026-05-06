"""Portfolio Insights — repository layer.

All functions return typed Pydantic models (ApiResponseModel subclasses) or ORM models.
Never returns list[dict]. Cross-domain JOINs use top-level imports per §18.5.

Re-select rule (§18.1 / backend/CLAUDE.md §Async SQLAlchemy):
Every upsert_* function MUST re-select the row after session.flush() so that
lazy="selectin" relationships load within the async greenlet before serialization.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import or_, select, text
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
    ProductEmbeddednessRating,
    ScoringPreset,
    TenantCriticalityWeightOverride,
    TenantEmbeddednessSubscriptionOverride,
    TenantEmbeddednessWeightOverride,
    TenantScoringConfig,
    TenantScoringConfigHistory,
    TenantSubscriptionEmbeddedness,
    VendorRiskScore,
)
from app.domains.portfolio_insights.schemas import (
    ClusterRow,
    ScoringPresetRead,
)

if TYPE_CHECKING:
    # These types live in scoring/ (session 1c). Imported only for type-checking.
    from app.domains.portfolio_insights.scoring.concentration import SubscriptionConcentrationInput
    from app.domains.portfolio_insights.scoring.embeddedness import SubscriptionRollupInput
    from app.domains.portfolio_insights.scoring.insights import TenantAnalyticsContext


# ─── Cluster opportunity classifier ──────────────────────────────────────────

def _classify_opportunity(overlap_pct: Decimal, vendor_count: int) -> str:
    if overlap_pct >= Decimal("60"):
        return "CONSOLIDATE"
    if overlap_pct >= Decimal("35"):
        return "RATIONALIZE"
    if vendor_count >= 2 and overlap_pct > Decimal("0"):
        return "HIGH_SAVINGS"
    return "DIFFERENTIATED"


# ─── Recompute input dataclass ────────────────────────────────────────────────

@dataclass
class VendorRiskRecomputeData:
    """All inputs needed to recompute a vendor's risk score for one tenant."""
    vendor_id: UUID
    vendor_name: str
    switching_difficulty_score: Decimal   # 0–100 computed from operational dependency data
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


# ─── Embeddedness data loaders (Phase 2a) ────────────────────────────────────

async def load_product_embeddedness_ratings(
    session: AsyncSession,
    product_id: UUID,
    tenant_id: UUID | None = None,
    subscription_id: UUID | None = None,
) -> dict[str, str]:
    """Load {indicator_code: rating_code} with optional tenant subscription overrides.

    Resolution priority:
      1. tenant_embeddedness_subscription_overrides (if tenant_id + subscription_id given)
      2. product_embeddedness_ratings (platform baseline)
      3. Absent indicator → caller defaults to 'LOW'

    When called without tenant_id / subscription_id returns platform baseline only.
    """
    rows = await session.execute(
        text("""
            SELECT indicator_code, rating_code
            FROM product_embeddedness_ratings
            WHERE product_id = CAST(:pid AS uuid)
              AND deleted_at IS NULL
        """).bindparams(pid=str(product_id))
    )
    ratings = {r["indicator_code"]: r["rating_code"] for r in rows.mappings()}

    # Apply tenant subscription overrides from junction table (Phase 2c)
    if tenant_id is not None and subscription_id is not None:
        override_rows = await session.execute(
            text("""
                SELECT indicator_code, rating_override
                FROM tenant_embeddedness_subscription_overrides
                WHERE tenant_id      = CAST(:tid AS uuid)
                  AND subscription_id = CAST(:sid AS uuid)
                  AND deleted_at IS NULL
            """).bindparams(tid=str(tenant_id), sid=str(subscription_id))
        )
        for r in override_rows.mappings():
            ratings[r["indicator_code"]] = r["rating_override"]

    return ratings


async def upsert_embeddedness_subscription_override(
    session: AsyncSession, obj: TenantEmbeddednessSubscriptionOverride,
) -> TenantEmbeddednessSubscriptionOverride:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TenantEmbeddednessSubscriptionOverride).where(
            TenantEmbeddednessSubscriptionOverride.id == obj.id
        )
    )
    return result.scalar_one()


async def get_embeddedness_subscription_overrides(
    session: AsyncSession, tenant_id: UUID, subscription_id: UUID,
) -> list[TenantEmbeddednessSubscriptionOverride]:
    result = await session.execute(
        select(TenantEmbeddednessSubscriptionOverride).where(
            TenantEmbeddednessSubscriptionOverride.tenant_id == tenant_id,
            TenantEmbeddednessSubscriptionOverride.subscription_id == subscription_id,
            TenantEmbeddednessSubscriptionOverride.deleted_at.is_(None),
        ).order_by(TenantEmbeddednessSubscriptionOverride.indicator_code)
    )
    return list(result.scalars().all())


async def delete_embeddedness_subscription_override(
    session: AsyncSession, obj: TenantEmbeddednessSubscriptionOverride,
) -> None:
    obj.deleted_at = datetime.now(timezone.utc)
    await session.flush()


async def load_indicator_weights_for_tenant(
    session: AsyncSession,
    tenant_id: UUID,
) -> dict[str, Decimal]:
    """Load per-indicator scoring weights, applying any tenant-level overrides.

    Two-tier resolution:
      1. tenant_embeddedness_weight_overrides (sparse — only where tenant differs)
      2. taxonomy_embeddedness_indicators.numeric_value (platform default fallback)

    Returns {indicator_code: effective_weight} for all active indicators.
    """
    rows = await session.execute(
        text("""
            SELECT
                i.code,
                COALESCE(o.numeric_value, i.numeric_value) AS effective_weight
            FROM taxonomy_embeddedness_indicators i
            LEFT JOIN tenant_embeddedness_weight_overrides o
                ON o.indicator_code = i.code
               AND o.tenant_id = CAST(:tid AS uuid)
               AND o.deleted_at IS NULL
            WHERE i.deleted_at IS NULL
              AND i.is_active = true
        """).bindparams(tid=str(tenant_id))
    )
    return {r["code"]: Decimal(str(r["effective_weight"])) for r in rows.mappings()}


def _score_one_product(
    embed_score: Decimal,
    product_spend: Decimal,
    max_days: int,
    total_cost: Decimal,
    no_alt_count: int,
    total_deps: int,
    has_regulatory: bool,
) -> Decimal:
    embed_base = (embed_score / Decimal("12")) * Decimal("50")
    time_pts   = min(Decimal(max_days) / Decimal("90") * Decimal("20"), Decimal("20"))
    spend_base = product_spend if product_spend > 0 else Decimal("1")
    cost_pts   = min(total_cost / spend_base * Decimal("20"), Decimal("20"))
    alt_pts    = (Decimal(no_alt_count) / Decimal(total_deps) * Decimal("10")) if total_deps > 0 else Decimal("0")
    reg_pts    = Decimal("5") if has_regulatory else Decimal("0")
    score      = min(embed_base + time_pts + cost_pts + alt_pts + reg_pts, Decimal("100"))
    return max(score, Decimal("75")) if has_regulatory else score


async def compute_switching_difficulty_score(
    session: AsyncSession,
    tenant_id: UUID,
    sub_ids_pg: str,
) -> Decimal:
    """Compute switching difficulty score (0–100) at product level, MAX-rolled to vendor.

    For each product the tenant subscribes to through this vendor:
      - embed_score  from tenant_subscription_embeddedness (0–12)
      - dependency aggregates from subscription_dependencies
    Apply the additive formula via _score_one_product, then return the vendor MAX.
    The vendor is as hard to exit as its single hardest-to-exit product.
    Falls back to 50 when no product data exists (neutral default).
    """
    rows = await session.execute(
        text("""
            SELECT
                COALESCE(MAX(tse.embeddedness_score), 0)              AS embed_score,
                COALESCE(SUM(s.annual_cost), 0)                       AS product_spend,
                COALESCE(MAX(sd.switchover_time_days), 0)             AS max_days,
                COALESCE(SUM(sd.switchover_cost_estimate), 0)         AS total_cost,
                COUNT(sd.dependency_id)
                    FILTER (WHERE sd.alternative_subscription_id IS NULL)
                                                                      AS no_alt_count,
                COUNT(sd.dependency_id)                               AS total_deps,
                BOOL_OR(sd.regulatory_reference IS NOT NULL)          AS has_regulatory
            FROM subscriptions s
            LEFT JOIN tenant_subscription_embeddedness tse
                ON tse.subscription_id = s.subscription_id
               AND tse.tenant_id = CAST(:tid AS uuid)
               AND tse.deleted_at IS NULL
            LEFT JOIN subscription_dependencies sd
                ON sd.subscription_id = s.subscription_id
               AND sd.tenant_id = CAST(:tid AS uuid)
               AND sd.deleted_at IS NULL
            WHERE s.subscription_id = ANY(CAST(:sub_ids AS uuid[]))
            GROUP BY s.product_id
        """).bindparams(sub_ids=sub_ids_pg, tid=str(tenant_id))
    )
    products = rows.mappings().all()
    if not products:
        return Decimal("50")
    return max(
        _score_one_product(
            embed_score=Decimal(str(p["embed_score"])),
            product_spend=Decimal(str(p["product_spend"])),
            max_days=int(p["max_days"] or 0),
            total_cost=Decimal(str(p["total_cost"])),
            no_alt_count=int(p["no_alt_count"] or 0),
            total_deps=int(p["total_deps"] or 0),
            has_regulatory=bool(p["has_regulatory"]),
        )
        for p in products
    )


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


async def insert_actionable_insights(
    session: AsyncSession, rows: list[ActionableInsight],
) -> int:
    """Bulk insert new insight rows. Returns inserted count."""
    for row in rows:
        session.add(row)
    await session.flush()
    return len(rows)


async def write_scoring_config_history(
    session: AsyncSession,
    tenant_id: UUID,
    changed_by: UUID,
    previous: dict,
    new: dict,
    reason: str | None,
) -> None:
    row = TenantScoringConfigHistory(
        tenant_id=tenant_id,
        changed_by=changed_by,
        previous_snapshot=previous,
        new_snapshot=new,
        change_reason=reason,
    )
    session.add(row)
    await session.flush()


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


async def get_vendor_risk_score_by_vendor(
    session: AsyncSession,
    tenant_id: UUID,
    vendor_id: UUID,
) -> VendorRiskScore | None:
    """Return the active risk score for a specific vendor, or None if not yet computed."""
    result = await session.execute(
        select(VendorRiskScore).where(
            VendorRiskScore.tenant_id == tenant_id,
            VendorRiskScore.vendor_id == vendor_id,
            VendorRiskScore.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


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
    """Group portfolio vendors by primary_segment, computing combined spend and avg overlap."""
    rows = await session.execute(
        text("""
            WITH tenant_vendors AS (
                SELECT DISTINCT c.vendor_id
                FROM subscriptions s
                JOIN contracts c ON c.contract_id = s.contract_id
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL AND c.deleted_at IS NULL
            ),
            vendor_spend AS (
                SELECT c.vendor_id, COALESCE(SUM(s.annual_cost), 0) AS vendor_spend
                FROM subscriptions s
                JOIN contracts c ON c.contract_id = s.contract_id
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL AND c.deleted_at IS NULL
                GROUP BY c.vendor_id
            ),
            vendor_meta AS (
                SELECT v.vendor_id, v.vendor_name, v.primary_segment,
                       COALESCE(vs.vendor_spend, 0) AS spend
                FROM vendors v
                JOIN tenant_vendors tv ON tv.vendor_id = v.vendor_id
                LEFT JOIN vendor_spend vs ON vs.vendor_id = v.vendor_id
                WHERE v.deleted_at IS NULL AND v.is_active = true
                  AND v.primary_segment IS NOT NULL
            ),
            segment_overlaps AS (
                SELECT
                    vm_a.primary_segment,
                    COALESCE(AVG(oa.composite_overlap_score), 0) AS avg_overlap
                FROM overlap_analyses oa
                JOIN subscriptions sa ON sa.subscription_id = oa.subscription_a_id
                JOIN contracts ca ON ca.contract_id = sa.contract_id
                JOIN vendor_meta vm_a ON vm_a.vendor_id = ca.vendor_id
                JOIN subscriptions sb ON sb.subscription_id = oa.subscription_b_id
                JOIN contracts cb ON cb.contract_id = sb.contract_id
                JOIN vendor_meta vm_b ON vm_b.vendor_id = cb.vendor_id
                WHERE oa.tenant_id = CAST(:tid AS uuid)
                  AND vm_a.primary_segment = vm_b.primary_segment
                  AND vm_a.vendor_id <> vm_b.vendor_id
                  AND oa.is_excluded = false
                  AND oa.deleted_at IS NULL
                GROUP BY vm_a.primary_segment
            )
            SELECT
                vm.primary_segment AS group_key,
                SUM(vm.spend)::numeric AS combined_spend,
                COALESCE(so.avg_overlap, 0)::numeric AS overlap_pct,
                array_agg(vm.vendor_id::text ORDER BY vm.spend DESC) AS vendor_id_strs,
                array_agg(vm.vendor_name ORDER BY vm.spend DESC) AS vendor_names
            FROM vendor_meta vm
            LEFT JOIN segment_overlaps so ON so.primary_segment = vm.primary_segment
            GROUP BY vm.primary_segment, so.avg_overlap
            ORDER BY combined_spend DESC
        """).bindparams(tid=str(tenant_id))
    )
    return [
        ClusterRow(
            group_key=r.group_key,
            vendors=list(r.vendor_names),
            vendor_ids=[UUID(v) for v in r.vendor_id_strs],
            overlap_pct=Decimal(str(r.overlap_pct)).quantize(Decimal("0.01")),
            combined_spend=Decimal(str(r.combined_spend)),
            opportunity_potential=_classify_opportunity(
                Decimal(str(r.overlap_pct)), len(r.vendor_id_strs),
            ),
        )
        for r in rows
    ]


async def get_cluster_rows_by_market_sector(
    session: AsyncSession, tenant_id: UUID,
) -> list[ClusterRow]:
    """Group portfolio vendors by market_sector, computing combined spend and avg overlap."""
    rows = await session.execute(
        text("""
            WITH tenant_vendors AS (
                SELECT DISTINCT c.vendor_id
                FROM subscriptions s
                JOIN contracts c ON c.contract_id = s.contract_id
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL AND c.deleted_at IS NULL
            ),
            vendor_spend AS (
                SELECT c.vendor_id, COALESCE(SUM(s.annual_cost), 0) AS vendor_spend
                FROM subscriptions s
                JOIN contracts c ON c.contract_id = s.contract_id
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL AND c.deleted_at IS NULL
                GROUP BY c.vendor_id
            ),
            vendor_meta AS (
                SELECT v.vendor_id, v.vendor_name, v.market_sector,
                       COALESCE(vs.vendor_spend, 0) AS spend
                FROM vendors v
                JOIN tenant_vendors tv ON tv.vendor_id = v.vendor_id
                LEFT JOIN vendor_spend vs ON vs.vendor_id = v.vendor_id
                WHERE v.deleted_at IS NULL AND v.is_active = true
                  AND v.market_sector IS NOT NULL
            ),
            sector_overlaps AS (
                SELECT
                    vm_a.market_sector,
                    COALESCE(AVG(oa.composite_overlap_score), 0) AS avg_overlap
                FROM overlap_analyses oa
                JOIN subscriptions sa ON sa.subscription_id = oa.subscription_a_id
                JOIN contracts ca ON ca.contract_id = sa.contract_id
                JOIN vendor_meta vm_a ON vm_a.vendor_id = ca.vendor_id
                JOIN subscriptions sb ON sb.subscription_id = oa.subscription_b_id
                JOIN contracts cb ON cb.contract_id = sb.contract_id
                JOIN vendor_meta vm_b ON vm_b.vendor_id = cb.vendor_id
                WHERE oa.tenant_id = CAST(:tid AS uuid)
                  AND vm_a.market_sector = vm_b.market_sector
                  AND vm_a.vendor_id <> vm_b.vendor_id
                  AND oa.is_excluded = false
                  AND oa.deleted_at IS NULL
                GROUP BY vm_a.market_sector
            )
            SELECT
                vm.market_sector AS group_key,
                SUM(vm.spend)::numeric AS combined_spend,
                COALESCE(so.avg_overlap, 0)::numeric AS overlap_pct,
                array_agg(vm.vendor_id::text ORDER BY vm.spend DESC) AS vendor_id_strs,
                array_agg(vm.vendor_name ORDER BY vm.spend DESC) AS vendor_names
            FROM vendor_meta vm
            LEFT JOIN sector_overlaps so ON so.market_sector = vm.market_sector
            GROUP BY vm.market_sector, so.avg_overlap
            ORDER BY combined_spend DESC
        """).bindparams(tid=str(tenant_id))
    )
    return [
        ClusterRow(
            group_key=r.group_key,
            vendors=list(r.vendor_names),
            vendor_ids=[UUID(v) for v in r.vendor_id_strs],
            overlap_pct=Decimal(str(r.overlap_pct)).quantize(Decimal("0.01")),
            combined_spend=Decimal(str(r.combined_spend)),
            opportunity_potential=_classify_opportunity(
                Decimal(str(r.overlap_pct)), len(r.vendor_id_strs),
            ),
        )
        for r in rows
    ]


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
    include_expired: bool = False,
) -> list[ActionableInsight]:
    """Return active (non-dismissed, non-deleted, non-expired) insights for a tenant.

    Optionally filtered by rule_code (for cooldown checks) or since timestamp.
    Pass include_expired=True to include rows where expires_at has passed
    (used internally by regenerate_insights_for_tenant for cooldown dedup).
    Results are RLS-filtered when called from a tenant session; pass explicit
    tenant_id for worker/admin contexts.
    """
    now = datetime.now(timezone.utc)
    stmt = select(ActionableInsight).where(
        ActionableInsight.tenant_id == tenant_id,
        ActionableInsight.deleted_at.is_(None),
        ActionableInsight.dismissed_at.is_(None),
    )
    if not include_expired:
        stmt = stmt.where(
            or_(
                ActionableInsight.expires_at.is_(None),
                ActionableInsight.expires_at > now,
            )
        )
    if rule_code is not None:
        stmt = stmt.where(ActionableInsight.rule_code == rule_code)
    if since is not None:
        stmt = stmt.where(ActionableInsight.generated_at >= since)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_insight_by_id(
    session: AsyncSession, tenant_id: UUID, insight_id: UUID,
) -> ActionableInsight | None:
    """Fetch a single active insight by PK within this tenant."""
    result = await session.execute(
        select(ActionableInsight).where(
            ActionableInsight.insight_id == insight_id,
            ActionableInsight.tenant_id == tenant_id,
            ActionableInsight.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_scoring_presets(session: AsyncSession) -> list[ScoringPreset]:
    result = await session.execute(
        select(ScoringPreset).where(ScoringPreset.is_active.is_(True))
    )
    return list(result.scalars().all())


async def get_scoring_preset_by_code(
    session: AsyncSession, preset_code: str,
) -> ScoringPreset | None:
    result = await session.execute(
        select(ScoringPreset).where(
            ScoringPreset.preset_code == preset_code,
            ScoringPreset.is_active.is_(True),
        )
    )
    return result.scalar_one_or_none()


async def get_tenant_scoring_config(
    session: AsyncSession, tenant_id: UUID,
) -> TenantScoringConfig | None:
    result = await session.execute(
        select(TenantScoringConfig).where(
            TenantScoringConfig.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def create_tenant_scoring_config(
    session: AsyncSession,
    cfg: TenantScoringConfig,
) -> TenantScoringConfig:
    session.add(cfg)
    await session.flush()
    result = await session.execute(
        select(TenantScoringConfig).where(
            TenantScoringConfig.tenant_id == cfg.tenant_id,
        )
    )
    return result.scalar_one()


async def load_tenant_analytics_context(
    session: AsyncSession, tenant_id: UUID,
) -> "TenantAnalyticsContext":
    """Load all snapshot data needed for insight rule evaluation.

    All queries use explicit tenant_id params — safe for worker context (no RLS).
    """
    from app.domains.portfolio_insights.scoring.insights import (
        BenchmarkSnapshot,
        EmbeddednessSnapshot,
        OverlapSnapshot,
        RenewalSnapshot,
        TenantAnalyticsContext,
        UtilisationSnapshot,
        VendorRiskScoreSnapshot,
    )

    # ── VendorRiskScoreSnapshot ──────────────────────────────────────────────
    risk_rows = await session.execute(
        text("""
            SELECT vrs.vendor_id, v.vendor_name,
                   vrs.final_score, vrs.risk_level,
                   vrs.renewal_factor, vrs.concentration_factor, vrs.overlap_factor,
                   vrs.pricing_factor, vrs.usage_factor, vrs.governance_factor,
                   vrs.spend_share_pct
            FROM vendor_risk_scores vrs
            JOIN vendors v ON v.vendor_id = vrs.vendor_id
            WHERE vrs.tenant_id = CAST(:tid AS uuid) AND vrs.deleted_at IS NULL
        """).bindparams(tid=str(tenant_id))
    )
    risk_scores = [
        VendorRiskScoreSnapshot(
            vendor_id=UUID(str(r.vendor_id)),
            vendor_name=r.vendor_name,
            final_score=Decimal(str(r.final_score)),
            risk_level=r.risk_level,
            renewal_factor=Decimal(str(r.renewal_factor)),
            concentration_factor=Decimal(str(r.concentration_factor)),
            overlap_factor=Decimal(str(r.overlap_factor)),
            pricing_factor=Decimal(str(r.pricing_factor)),
            usage_factor=Decimal(str(r.usage_factor)),
            governance_factor=Decimal(str(r.governance_factor)),
            spend_pct=Decimal(str(r.spend_share_pct)),
        )
        for r in risk_rows
    ]

    # ── OverlapSnapshot ──────────────────────────────────────────────────────
    overlap_rows = await session.execute(
        text("""
            SELECT oa.overlap_id,
                   ca.vendor_id AS vendor_a_id, va.vendor_name AS vendor_a_name,
                   cb.vendor_id AS vendor_b_id, vb.vendor_name AS vendor_b_name,
                   oa.composite_overlap_score,
                   (va.primary_segment = vb.primary_segment) AS segment_match,
                   va.primary_segment AS market_segment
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
        """).bindparams(tid=str(tenant_id))
    )
    overlaps = [
        OverlapSnapshot(
            overlap_id=UUID(str(r.overlap_id)),
            vendor_a_id=UUID(str(r.vendor_a_id)),
            vendor_b_id=UUID(str(r.vendor_b_id)),
            vendor_a_name=r.vendor_a_name,
            vendor_b_name=r.vendor_b_name,
            composite_overlap_score=Decimal(str(r.composite_overlap_score)),
            segment_match=bool(r.segment_match),
            market_segment=r.market_segment,
        )
        for r in overlap_rows
    ]

    # ── RenewalSnapshot ──────────────────────────────────────────────────────
    from datetime import date as _date
    today = _date.today()
    renewal_rows = await session.execute(
        text("""
            SELECT
                s.subscription_id,
                c.vendor_id, v.vendor_name,
                c.contract_id,
                c.contract_end_date,
                c.notice_period_days,
                c.auto_renewal,
                (c.internal_owner_id IS NOT NULL OR c.backup_owner_id IS NOT NULL
                 OR s.internal_owner_id IS NOT NULL) AS has_owner,
                COALESCE(tc.numeric_value, 1) AS criticality_value,
                s.annual_cost
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            JOIN vendors v ON v.vendor_id = c.vendor_id
            LEFT JOIN vendor_products vp ON vp.product_id = s.product_id
            LEFT JOIN taxonomy_criticalities tc ON tc.code = vp.product_criticality
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id))
    )
    renewals = []
    for r in renewal_rows:
        days_to_expiry: int | None = None
        notice_deadline_days: int | None = None
        if r.contract_end_date:
            days_to_expiry = (r.contract_end_date - today).days
            notice_pd = r.notice_period_days or 0
            notice_deadline_days = days_to_expiry - notice_pd
        renewals.append(RenewalSnapshot(
            subscription_id=UUID(str(r.subscription_id)),
            vendor_id=UUID(str(r.vendor_id)),
            vendor_name=r.vendor_name,
            contract_id=UUID(str(r.contract_id)),
            days_to_expiry=days_to_expiry,
            has_owner=bool(r.has_owner),
            auto_renewal=bool(r.auto_renewal) if r.auto_renewal is not None else False,
            notice_deadline_days=notice_deadline_days,
            criticality_value=Decimal(str(r.criticality_value)),
            annual_cost=Decimal(str(r.annual_cost)),
        ))

    # ── UtilisationSnapshot ──────────────────────────────────────────────────
    util_rows = await session.execute(
        text("""
            SELECT
                s.subscription_id,
                c.vendor_id, v.vendor_name,
                AVG(ur.utilisation_pct) AS avg_util,
                s.licensed_seats,
                NULL::int AS active_seats,
                s.annual_cost
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            JOIN vendors v ON v.vendor_id = c.vendor_id
            LEFT JOIN usage_records ur
                ON ur.subscription_id = s.subscription_id
                AND ur.tenant_id = CAST(:tid AS uuid)
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
            GROUP BY s.subscription_id, c.vendor_id, v.vendor_name, s.licensed_seats, s.annual_cost
        """).bindparams(tid=str(tenant_id))
    )
    utilisation = [
        UtilisationSnapshot(
            subscription_id=UUID(str(r.subscription_id)),
            vendor_id=UUID(str(r.vendor_id)),
            vendor_name=r.vendor_name,
            avg_utilisation_pct=Decimal(str(r.avg_util)) if r.avg_util is not None else None,
            licensed_seats=r.licensed_seats,
            active_seats=int(r.active_seats) if r.active_seats is not None else None,
            annual_cost=Decimal(str(r.annual_cost)),
        )
        for r in util_rows
    ]

    # ── EmbeddednessSnapshot ─────────────────────────────────────────────────
    embed_rows = await session.execute(
        text("""
            SELECT
                tse.subscription_id,
                c.vendor_id, v.vendor_name,
                tse.embeddedness_score,
                tse.embeddedness_label,
                COALESCE(vrs.switching_difficulty, 50)::numeric AS switching_difficulty
            FROM tenant_subscription_embeddedness tse
            JOIN subscriptions s ON s.subscription_id = tse.subscription_id
            JOIN contracts c ON c.contract_id = s.contract_id
            JOIN vendors v ON v.vendor_id = c.vendor_id
            LEFT JOIN vendor_risk_scores vrs
                ON vrs.vendor_id = c.vendor_id
                AND vrs.tenant_id = CAST(:tid AS uuid)
                AND vrs.deleted_at IS NULL
            WHERE tse.tenant_id = CAST(:tid AS uuid)
              AND tse.deleted_at IS NULL
        """).bindparams(tid=str(tenant_id))
    )
    embeddedness = [
        EmbeddednessSnapshot(
            subscription_id=UUID(str(r.subscription_id)),
            vendor_id=UUID(str(r.vendor_id)),
            vendor_name=r.vendor_name,
            embed_score=Decimal(str(r.embeddedness_score)),
            embed_label=r.embeddedness_label,
            switching_difficulty=Decimal(str(r.switching_difficulty)),
        )
        for r in embed_rows
    ]

    # ── BenchmarkSnapshot ────────────────────────────────────────────────────
    bench_rows = await session.execute(
        text("""
            SELECT DISTINCT ON (s.subscription_id)
                s.subscription_id,
                c.vendor_id, v.vendor_name,
                vp.product_id,
                CASE
                    WHEN ba.median_annual_cost > 0
                    THEN ((s.annual_cost / ba.median_annual_cost) - 1) * 100
                    ELSE NULL
                END AS benchmark_delta_pct,
                ba.avg_discount_from_list AS discount_vs_typical_pct
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            JOIN vendors v ON v.vendor_id = c.vendor_id
            JOIN vendor_products vp ON vp.product_id = s.product_id
            LEFT JOIN LATERAL (
                SELECT median_annual_cost, avg_discount_from_list
                FROM benchmark_aggregates
                WHERE product_id = vp.product_id
                  AND deleted_at IS NULL
                  AND contributor_count >= 3
                ORDER BY computed_at DESC
                LIMIT 1
            ) ba ON true
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id))
    )
    benchmarks = [
        BenchmarkSnapshot(
            subscription_id=UUID(str(r.subscription_id)),
            vendor_id=UUID(str(r.vendor_id)),
            vendor_name=r.vendor_name,
            product_id=UUID(str(r.product_id)),
            benchmark_delta_pct=Decimal(str(r.benchmark_delta_pct)) if r.benchmark_delta_pct is not None else None,
            discount_vs_typical_pct=Decimal(str(r.discount_vs_typical_pct)) if r.discount_vs_typical_pct is not None else None,
        )
        for r in bench_rows
    ]

    return TenantAnalyticsContext(
        tenant_id=tenant_id,
        risk_scores=risk_scores,
        overlaps=overlaps,
        renewals=renewals,
        utilisation=utilisation,
        embeddedness=embeddedness,
        benchmarks=benchmarks,
    )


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
            SELECT vendor_id, vendor_name, primary_segment
            FROM vendors
            WHERE vendor_id = CAST(:vid AS uuid)
              AND deleted_at IS NULL
        """).bindparams(vid=str(vendor_id))
    )
    vendor = vendor_row.mappings().first()
    if vendor is None:
        return None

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

    # ── Switching difficulty — computed from real operational data (Phase 2b) ──
    switching_score = await compute_switching_difficulty_score(
        session,
        tenant_id=tenant_id,
        sub_ids_pg=sub_ids_pg,
    )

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


# ─── Component 6: Portfolio Overview ─────────────────────────────────────────

async def get_portfolio_overview_rows(
    session: AsyncSession, tenant_id: UUID,
) -> list["PortfolioOverviewItem"]:
    """Return one row per vendor visible to tenant, ordered by spend descending."""
    from app.domains.portfolio_insights.schemas import PortfolioOverviewItem

    rows = await session.execute(
        text("""
            SELECT
                v.vendor_id,
                v.vendor_name,
                v.vendor_type        AS category,
                v.primary_segment,
                v.market_sector      AS sector_served,
                vrs.tenant_spend,
                vrs.currency_code,
                vrs.spend_share_pct,
                COUNT(DISTINCT c.contract_id)      AS contract_count
            FROM vendor_risk_scores vrs
            JOIN vendors v
                ON v.vendor_id = vrs.vendor_id
               AND v.deleted_at IS NULL
            LEFT JOIN contracts c
                ON c.vendor_id = vrs.vendor_id
               AND c.tenant_id = CAST(:tid AS uuid)
               AND c.deleted_at IS NULL
            WHERE vrs.tenant_id = CAST(:tid AS uuid)
              AND vrs.deleted_at IS NULL
            GROUP BY
                v.vendor_id,
                v.vendor_name,
                v.vendor_type,
                v.primary_segment,
                v.market_sector,
                vrs.tenant_spend,
                vrs.currency_code,
                vrs.spend_share_pct
            ORDER BY vrs.tenant_spend DESC NULLS LAST
        """).bindparams(tid=str(tenant_id))
    )
    return [
        PortfolioOverviewItem(
            vendor_id=UUID(str(r.vendor_id)),
            vendor_name=r.vendor_name,
            category=r.category,
            primary_segment=r.primary_segment,
            sector_served=r.sector_served,
            tenant_spend=Decimal(str(r.tenant_spend)),
            currency_code=r.currency_code,
            spend_share_pct=Decimal(str(r.spend_share_pct)),
            contract_count=int(r.contract_count),
        )
        for r in rows
    ]


# ─── B2: Portfolio Embeddedness Summary ──────────────────────────────────────

async def get_portfolio_embeddedness_summary(
    session: AsyncSession, tenant_id: UUID,
) -> "PortfolioEmbednessSummaryResponse":
    """Aggregate embeddedness dimension counts across the tenant's active subscriptions.

    Resolution order per indicator:
      1. tenant_embeddedness_subscription_overrides (tenant override, if present)
      2. product_embeddedness_ratings               (platform baseline, PLATFORM_ADMIN-rated)
      3. 'LOW'                                       (safe default when neither exists)

    Reports 4 indicators that map from the original stakeholder taxonomy:
      API_INTEGRATED, USED_IN_TRADING_MODEL, COUNTERPARTY_CONTRACT, USED_IN_RISK_REPORTING
    """
    from app.domains.portfolio_insights.schemas import (
        EmbeddednessDimensionBar,
        PortfolioEmbednessSummaryResponse,
    )

    _JOIN_FRAGMENT = """
        FROM subscriptions s
        JOIN contracts c ON c.contract_id = s.contract_id
        LEFT JOIN product_embeddedness_ratings per_ai
            ON per_ai.product_id = s.product_id
           AND per_ai.indicator_code = 'API_INTEGRATED'
           AND per_ai.deleted_at IS NULL
        LEFT JOIN tenant_embeddedness_subscription_overrides teso_ai
            ON teso_ai.subscription_id = s.subscription_id
           AND teso_ai.tenant_id = CAST(:tid AS uuid)
           AND teso_ai.indicator_code = 'API_INTEGRATED'
           AND teso_ai.deleted_at IS NULL
        LEFT JOIN product_embeddedness_ratings per_tm
            ON per_tm.product_id = s.product_id
           AND per_tm.indicator_code = 'USED_IN_TRADING_MODEL'
           AND per_tm.deleted_at IS NULL
        LEFT JOIN tenant_embeddedness_subscription_overrides teso_tm
            ON teso_tm.subscription_id = s.subscription_id
           AND teso_tm.tenant_id = CAST(:tid AS uuid)
           AND teso_tm.indicator_code = 'USED_IN_TRADING_MODEL'
           AND teso_tm.deleted_at IS NULL
        LEFT JOIN product_embeddedness_ratings per_cc
            ON per_cc.product_id = s.product_id
           AND per_cc.indicator_code = 'COUNTERPARTY_CONTRACT'
           AND per_cc.deleted_at IS NULL
        LEFT JOIN tenant_embeddedness_subscription_overrides teso_cc
            ON teso_cc.subscription_id = s.subscription_id
           AND teso_cc.tenant_id = CAST(:tid AS uuid)
           AND teso_cc.indicator_code = 'COUNTERPARTY_CONTRACT'
           AND teso_cc.deleted_at IS NULL
        LEFT JOIN product_embeddedness_ratings per_rr
            ON per_rr.product_id = s.product_id
           AND per_rr.indicator_code = 'USED_IN_RISK_REPORTING'
           AND per_rr.deleted_at IS NULL
        LEFT JOIN tenant_embeddedness_subscription_overrides teso_rr
            ON teso_rr.subscription_id = s.subscription_id
           AND teso_rr.tenant_id = CAST(:tid AS uuid)
           AND teso_rr.indicator_code = 'USED_IN_RISK_REPORTING'
           AND teso_rr.deleted_at IS NULL
        WHERE c.tenant_id = CAST(:tid AS uuid)
          AND s.deleted_at IS NULL
          AND c.deleted_at IS NULL
          AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
    """

    # ── Step 1: per-indicator dimension counts ────────────────────────────────────
    rows = await session.execute(
        text(f"""
            WITH resolved AS (
                SELECT
                    COALESCE(teso_ai.rating_override, per_ai.rating_code, 'LOW') AS api_integrated,
                    COALESCE(teso_tm.rating_override, per_tm.rating_code, 'LOW') AS used_in_model,
                    COALESCE(teso_cc.rating_override, per_cc.rating_code, 'LOW') AS benchmark_dependency,
                    COALESCE(teso_rr.rating_override, per_rr.rating_code, 'LOW') AS reporting_dependency
                {_JOIN_FRAGMENT}
            )
            SELECT
                COUNT(*) FILTER (WHERE api_integrated = 'HIGH')         AS api_high,
                COUNT(*) FILTER (WHERE api_integrated = 'MEDIUM')       AS api_med,
                COUNT(*) FILTER (WHERE api_integrated = 'LOW')          AS api_low,
                COUNT(*) FILTER (WHERE used_in_model = 'HIGH')          AS model_high,
                COUNT(*) FILTER (WHERE used_in_model = 'MEDIUM')        AS model_med,
                COUNT(*) FILTER (WHERE used_in_model = 'LOW')           AS model_low,
                COUNT(*) FILTER (WHERE benchmark_dependency = 'HIGH')   AS bench_high,
                COUNT(*) FILTER (WHERE benchmark_dependency = 'MEDIUM') AS bench_med,
                COUNT(*) FILTER (WHERE benchmark_dependency = 'LOW')    AS bench_low,
                COUNT(*) FILTER (WHERE reporting_dependency = 'HIGH')   AS report_high,
                COUNT(*) FILTER (WHERE reporting_dependency = 'MEDIUM') AS report_med,
                COUNT(*) FILTER (WHERE reporting_dependency = 'LOW')    AS report_low,
                COUNT(*)                                                 AS total_count
            FROM resolved
        """).bindparams(tid=str(tenant_id))
    )
    r = rows.mappings().first()

    # ── Step 2: count highly-embedded vendors ────────────────────────────────────
    # HIGH=3, MEDIUM=2, LOW=1; avg product score >= 8.5/12 ≈ vendor rollup HIGH band.
    vendor_rows = await session.execute(
        text(f"""
            WITH resolved_scores AS (
                SELECT
                    c.vendor_id,
                    (CASE COALESCE(teso_ai.rating_override, per_ai.rating_code, 'LOW')
                         WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END
                   + CASE COALESCE(teso_tm.rating_override, per_tm.rating_code, 'LOW')
                         WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END
                   + CASE COALESCE(teso_cc.rating_override, per_cc.rating_code, 'LOW')
                         WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END
                   + CASE COALESCE(teso_rr.rating_override, per_rr.rating_code, 'LOW')
                         WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END
                    )::numeric AS product_score
                {_JOIN_FRAGMENT}
            ),
            vendor_avg AS (
                SELECT vendor_id, AVG(product_score) AS avg_score
                FROM resolved_scores
                GROUP BY vendor_id
            )
            SELECT
                COUNT(*) FILTER (WHERE avg_score >= 8.5) AS high_count,
                COUNT(*)                                  AS total_count
            FROM vendor_avg
        """).bindparams(tid=str(tenant_id))
    )
    vr = vendor_rows.mappings().first()
    high_embed_count = int(vr["high_count"] or 0)
    total_scored_count = int(vr["total_count"] or 0)

    # ── Step 3: build dimension bars ─────────────────────────────────────────────

    def _make_bar(dimension: str, label: str, high: int, med: int, low: int) -> EmbeddednessDimensionBar:
        real_total = high + med + low
        if real_total == 0:
            # Defensive guard — should not occur with the COALESCE-to-'LOW' fallback
            # above, but protects against edge cases (no active subscriptions at all).
            return EmbeddednessDimensionBar(
                dimension=dimension,
                label=label,
                aggregate_label="LOW",
                high_count=0,
                medium_count=0,
                low_count=0,
                total_count=0,
                bar_pct=Decimal("0"),
            )
        # bar_pct: weighted prominence — HIGH=100, MEDIUM=50, LOW contributes 0
        bar_pct = Decimal(str(round((high * 100 + med * 50) / real_total, 1)))
        # Dominant label — requires strict majority to avoid 0>=0 false-HIGH
        if high > 0 and high >= med and high >= low:
            agg = "HIGH"
        elif med > 0 and med >= low:
            agg = "MEDIUM"
        else:
            agg = "LOW"
        return EmbeddednessDimensionBar(
            dimension=dimension,
            label=label,
            aggregate_label=agg,
            high_count=high,
            medium_count=med,
            low_count=low,
            total_count=real_total,
            bar_pct=bar_pct,
        )

    dimensions = [
        _make_bar("api_integrated", "API Integrated",
                  int(r["api_high"] or 0), int(r["api_med"] or 0), int(r["api_low"] or 0)),
        _make_bar("used_in_model", "Used in Trading Model",
                  int(r["model_high"] or 0), int(r["model_med"] or 0), int(r["model_low"] or 0)),
        _make_bar("benchmark_dependency", "Contract Benchmark",
                  int(r["bench_high"] or 0), int(r["bench_med"] or 0), int(r["bench_low"] or 0)),
        _make_bar("reporting_dependency", "Risk/Reporting Usage",
                  int(r["report_high"] or 0), int(r["report_med"] or 0), int(r["report_low"] or 0)),
    ]

    return PortfolioEmbednessSummaryResponse(
        dimensions=dimensions,
        high_embed_vendor_count=high_embed_count,
        total_scored_vendors=total_scored_count,
    )


# ─── B3+B6: Procurement Risk Panel ───────────────────────────────────────────

async def get_risk_panel_data(
    session: AsyncSession, tenant_id: UUID,
) -> "RiskPanelResponse":
    from app.domains.portfolio_insights.schemas import RiskPanelAlert, RiskPanelResponse

    # 1. Vendors deeply embedded in trading systems (high embed + high switching)
    trading_row = await session.execute(
        text("""
            SELECT COUNT(*) AS cnt
            FROM vendor_risk_scores
            WHERE tenant_id = CAST(:tid AS uuid)
              AND deleted_at IS NULL
              AND embeddedness_rollup >= 8.0
              AND switching_difficulty >= 60.0
        """).bindparams(tid=str(tenant_id))
    )
    trading_count = int(trading_row.scalar_one() or 0)

    # 2. Vendors used in regulatory reporting (USED_IN_RISK_REPORTING = HIGH)
    reporting_row = await session.execute(
        text("""
            SELECT COUNT(DISTINCT c.vendor_id) AS cnt
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            LEFT JOIN product_embeddedness_ratings per_rr
                ON per_rr.product_id = s.product_id
               AND per_rr.indicator_code = 'USED_IN_RISK_REPORTING'
               AND per_rr.deleted_at IS NULL
            LEFT JOIN tenant_embeddedness_subscription_overrides teso_rr
                ON teso_rr.subscription_id = s.subscription_id
               AND teso_rr.tenant_id = CAST(:tid AS uuid)
               AND teso_rr.indicator_code = 'USED_IN_RISK_REPORTING'
               AND teso_rr.deleted_at IS NULL
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
              AND COALESCE(teso_rr.rating_override, per_rr.rating_code, 'LOW') = 'HIGH'
        """).bindparams(tid=str(tenant_id))
    )
    reporting_count = int(reporting_row.scalar_one() or 0)

    # 3. Critical renewals within 90 days
    renewals_row = await session.execute(
        text("""
            SELECT COUNT(*) AS cnt
            FROM contracts c
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND c.deleted_at IS NULL
              AND c.contract_status = 'ACTIVE'
              AND c.contract_end_date BETWEEN CURRENT_DATE AND (CURRENT_DATE + INTERVAL '90 days')
        """).bindparams(tid=str(tenant_id))
    )
    renewals_count = int(renewals_row.scalar_one() or 0)

    alerts = [
        RiskPanelAlert(
            alert_type="EMBEDDED_IN_TRADING",
            count=trading_count,
            label=f"{trading_count} vendor{'s' if trading_count != 1 else ''} embedded in trading systems (high switching difficulty)",
        ),
        RiskPanelAlert(
            alert_type="REGULATORY_REPORTING",
            count=reporting_count,
            label=f"{reporting_count} vendor{'s' if reporting_count != 1 else ''} used in regulatory reporting (compliance risk)",
        ),
        RiskPanelAlert(
            alert_type="CRITICAL_RENEWAL",
            count=renewals_count,
            label=f"{renewals_count} renewal{'s' if renewals_count != 1 else ''} within 90 days",
        ),
    ]

    # 4. Key narrative — find top overlap cluster for compound sentence
    narrative_row = await session.execute(
        text("""
            WITH vendor_spend AS (
                SELECT c.vendor_id, SUM(s.annual_cost) AS spend
                FROM subscriptions s
                JOIN contracts c ON c.contract_id = s.contract_id
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL AND c.deleted_at IS NULL
                GROUP BY c.vendor_id
            ),
            top_overlap AS (
                SELECT
                    vm_a.market_sector       AS sector,
                    v_a.vendor_name          AS vendor_a,
                    v_b.vendor_name          AS vendor_b,
                    oa.composite_overlap_score AS overlap_pct,
                    vs_a.spend + vs_b.spend  AS combined_spend
                FROM overlap_analyses oa
                JOIN subscriptions sa ON sa.subscription_id = oa.subscription_a_id
                JOIN contracts ca ON ca.contract_id = sa.contract_id
                JOIN vendors v_a ON v_a.vendor_id = ca.vendor_id
                JOIN vendors vm_a ON vm_a.vendor_id = ca.vendor_id
                JOIN subscriptions sb ON sb.subscription_id = oa.subscription_b_id
                JOIN contracts cb ON cb.contract_id = sb.contract_id
                JOIN vendors v_b ON v_b.vendor_id = cb.vendor_id
                LEFT JOIN vendor_spend vs_a ON vs_a.vendor_id = ca.vendor_id
                LEFT JOIN vendor_spend vs_b ON vs_b.vendor_id = cb.vendor_id
                WHERE oa.tenant_id = CAST(:tid AS uuid)
                  AND oa.deleted_at IS NULL
                  AND oa.is_excluded = false
                  AND oa.composite_overlap_score >= 50
                ORDER BY oa.composite_overlap_score DESC
                LIMIT 1
            )
            SELECT * FROM top_overlap
        """).bindparams(tid=str(tenant_id))
    )
    top = narrative_row.mappings().first()

    key_narrative: str | None = None
    if top:
        sector = top["sector"] or "this market"
        vendor_a = top["vendor_a"]
        vendor_b = top["vendor_b"]
        overlap = round(float(top["overlap_pct"]))
        key_narrative = (
            f"You are overexposed to vendors in {sector} ({vendor_a} + {vendor_b}). "
            f"Overlap is {overlap}%, and both serve similar capabilities. "
            f"Consider renegotiation or a regional split strategy."
        )

    return RiskPanelResponse(alerts=alerts, key_narrative=key_narrative)


# ─── TenantEmbeddednessWeightOverride ─────────────────────────────────────────

async def list_embeddedness_weight_overrides(
    session: AsyncSession, tenant_id: UUID
) -> list[TenantEmbeddednessWeightOverride]:
    result = await session.execute(
        select(TenantEmbeddednessWeightOverride).where(
            TenantEmbeddednessWeightOverride.tenant_id == tenant_id,
            TenantEmbeddednessWeightOverride.deleted_at.is_(None),
        ).order_by(TenantEmbeddednessWeightOverride.indicator_code)
    )
    return list(result.scalars().all())


async def get_embeddedness_weight_override_by_indicator(
    session: AsyncSession, tenant_id: UUID, indicator_code: str
) -> TenantEmbeddednessWeightOverride | None:
    result = await session.execute(
        select(TenantEmbeddednessWeightOverride).where(
            TenantEmbeddednessWeightOverride.tenant_id == tenant_id,
            TenantEmbeddednessWeightOverride.indicator_code == indicator_code,
            TenantEmbeddednessWeightOverride.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_embeddedness_weight_override_by_id(
    session: AsyncSession, override_id: UUID
) -> TenantEmbeddednessWeightOverride | None:
    result = await session.execute(
        select(TenantEmbeddednessWeightOverride).where(
            TenantEmbeddednessWeightOverride.id == override_id,
            TenantEmbeddednessWeightOverride.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def upsert_embeddedness_weight_override(
    session: AsyncSession, obj: TenantEmbeddednessWeightOverride
) -> TenantEmbeddednessWeightOverride:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TenantEmbeddednessWeightOverride).where(
            TenantEmbeddednessWeightOverride.id == obj.id
        )
    )
    return result.scalar_one()


async def update_embeddedness_weight_override(
    session: AsyncSession, obj: TenantEmbeddednessWeightOverride, updates: dict
) -> TenantEmbeddednessWeightOverride:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TenantEmbeddednessWeightOverride).where(
            TenantEmbeddednessWeightOverride.id == obj.id
        )
    )
    return result.scalar_one()


async def delete_embeddedness_weight_override(
    session: AsyncSession, obj: TenantEmbeddednessWeightOverride
) -> None:
    obj.deleted_at = datetime.now(timezone.utc)
    await session.flush()


# ─── ProductEmbeddednessRating ────────────────────────────────────────────────

async def list_product_embeddedness_ratings(
    session: AsyncSession, product_id: UUID
) -> list[ProductEmbeddednessRating]:
    result = await session.execute(
        select(ProductEmbeddednessRating).where(
            ProductEmbeddednessRating.product_id == product_id,
            ProductEmbeddednessRating.deleted_at.is_(None),
        ).order_by(ProductEmbeddednessRating.indicator_code)
    )
    return list(result.scalars().all())


async def get_product_embeddedness_rating_by_indicator(
    session: AsyncSession, product_id: UUID, indicator_code: str
) -> ProductEmbeddednessRating | None:
    result = await session.execute(
        select(ProductEmbeddednessRating).where(
            ProductEmbeddednessRating.product_id == product_id,
            ProductEmbeddednessRating.indicator_code == indicator_code,
            ProductEmbeddednessRating.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_product_embeddedness_rating_by_id(
    session: AsyncSession, rating_id: UUID
) -> ProductEmbeddednessRating | None:
    result = await session.execute(
        select(ProductEmbeddednessRating).where(
            ProductEmbeddednessRating.id == rating_id,
            ProductEmbeddednessRating.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def upsert_product_embeddedness_rating(
    session: AsyncSession, obj: ProductEmbeddednessRating
) -> ProductEmbeddednessRating:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(ProductEmbeddednessRating).where(
            ProductEmbeddednessRating.id == obj.id
        )
    )
    return result.scalar_one()


async def delete_product_embeddedness_rating(
    session: AsyncSession, obj: ProductEmbeddednessRating
) -> None:
    obj.deleted_at = datetime.now(timezone.utc)
    await session.flush()


async def get_missing_indicator_ratings(
    session: AsyncSession,
    product_id: UUID,
) -> list[str]:
    """Return indicator codes that are active in taxonomy but have no rating row for this product.

    Used by create_subscription_embeddedness to block scoring when the platform profile
    is incomplete — missing indicators default to 'LOW', producing misleading scores.
    Empty list means the product is fully rated and safe to score.
    """
    rows = await session.execute(
        text("""
            SELECT tei.code
            FROM taxonomy_embeddedness_indicators tei
            WHERE tei.is_active = true
              AND tei.deleted_at IS NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM product_embeddedness_ratings per
                  WHERE per.product_id = CAST(:product_id AS uuid)
                    AND per.indicator_code = tei.code
                    AND per.deleted_at IS NULL
              )
            ORDER BY tei.code
        """).bindparams(product_id=str(product_id))
    )
    return [row[0] for row in rows]


# ─── TenantCriticalityWeightOverride ──────────────────────────────────────────

async def list_criticality_weight_overrides(
    session: AsyncSession, tenant_id: UUID
) -> list[TenantCriticalityWeightOverride]:
    result = await session.execute(
        select(TenantCriticalityWeightOverride).where(
            TenantCriticalityWeightOverride.tenant_id == tenant_id,
            TenantCriticalityWeightOverride.deleted_at.is_(None),
        ).order_by(TenantCriticalityWeightOverride.criticality_code)
    )
    return list(result.scalars().all())


async def get_criticality_weight_override_by_criticality(
    session: AsyncSession, tenant_id: UUID, criticality_code: str
) -> TenantCriticalityWeightOverride | None:
    result = await session.execute(
        select(TenantCriticalityWeightOverride).where(
            TenantCriticalityWeightOverride.tenant_id == tenant_id,
            TenantCriticalityWeightOverride.criticality_code == criticality_code,
            TenantCriticalityWeightOverride.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_criticality_weight_override_by_id(
    session: AsyncSession, override_id: UUID
) -> TenantCriticalityWeightOverride | None:
    result = await session.execute(
        select(TenantCriticalityWeightOverride).where(
            TenantCriticalityWeightOverride.id == override_id,
            TenantCriticalityWeightOverride.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def upsert_criticality_weight_override(
    session: AsyncSession, obj: TenantCriticalityWeightOverride
) -> TenantCriticalityWeightOverride:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TenantCriticalityWeightOverride).where(
            TenantCriticalityWeightOverride.id == obj.id
        )
    )
    return result.scalar_one()


async def update_criticality_weight_override(
    session: AsyncSession, obj: TenantCriticalityWeightOverride, updates: dict
) -> TenantCriticalityWeightOverride:
    for key, value in updates.items():
        setattr(obj, key, value)
    await session.flush()
    result = await session.execute(
        select(TenantCriticalityWeightOverride).where(
            TenantCriticalityWeightOverride.id == obj.id
        )
    )
    return result.scalar_one()


async def delete_criticality_weight_override(
    session: AsyncSession, obj: TenantCriticalityWeightOverride
) -> None:
    obj.deleted_at = datetime.now(timezone.utc)
    await session.flush()


# ─── TenantEmbeddednessSubscriptionOverride ───────────────────────────────────

async def list_subscription_embeddedness_overrides(
    session: AsyncSession,
    tenant_id: UUID,
    subscription_id: UUID,
) -> list[TenantEmbeddednessSubscriptionOverride]:
    result = await session.execute(
        select(TenantEmbeddednessSubscriptionOverride).where(
            TenantEmbeddednessSubscriptionOverride.tenant_id == tenant_id,
            TenantEmbeddednessSubscriptionOverride.subscription_id == subscription_id,
            TenantEmbeddednessSubscriptionOverride.deleted_at.is_(None),
        ).order_by(TenantEmbeddednessSubscriptionOverride.indicator_code)
    )
    return list(result.scalars().all())


async def get_subscription_embeddedness_override_by_indicator(
    session: AsyncSession,
    tenant_id: UUID,
    subscription_id: UUID,
    indicator_code: str,
) -> TenantEmbeddednessSubscriptionOverride | None:
    result = await session.execute(
        select(TenantEmbeddednessSubscriptionOverride).where(
            TenantEmbeddednessSubscriptionOverride.tenant_id == tenant_id,
            TenantEmbeddednessSubscriptionOverride.subscription_id == subscription_id,
            TenantEmbeddednessSubscriptionOverride.indicator_code == indicator_code,
            TenantEmbeddednessSubscriptionOverride.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_subscription_embeddedness_override_by_id(
    session: AsyncSession,
    override_id: UUID,
) -> TenantEmbeddednessSubscriptionOverride | None:
    result = await session.execute(
        select(TenantEmbeddednessSubscriptionOverride).where(
            TenantEmbeddednessSubscriptionOverride.id == override_id,
            TenantEmbeddednessSubscriptionOverride.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def upsert_subscription_embeddedness_override(
    session: AsyncSession,
    obj: TenantEmbeddednessSubscriptionOverride,
) -> TenantEmbeddednessSubscriptionOverride:
    session.add(obj)
    await session.flush()
    result = await session.execute(
        select(TenantEmbeddednessSubscriptionOverride).where(
            TenantEmbeddednessSubscriptionOverride.id == obj.id
        )
    )
    return result.scalar_one()


async def delete_subscription_embeddedness_override(
    session: AsyncSession,
    obj: TenantEmbeddednessSubscriptionOverride,
) -> None:
    obj.deleted_at = datetime.now(timezone.utc)
    await session.flush()
