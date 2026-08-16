"""Portfolio Insights — repository layer.

All functions return typed Pydantic models (ApiResponseModel subclasses) or ORM models.
Never returns list[dict]. Cross-domain JOINs use top-level imports per §18.5.

Re-select rule (§18.1 / backend/CLAUDE.md §Async SQLAlchemy):
Every upsert_* function MUST re-select the row after session.flush() so that
lazy="selectin" relationships load within the async greenlet before serialization.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import bindparam, or_, select, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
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
# cross-domain JOIN dependency
from app.domains.tenants.models import UserAccount  # noqa: F401

from app.domains.portfolio_insights.models import (
    ActionableInsight,
    ProductEmbeddednessRating,
    ProductSwitchingScore,
    ScoringPreset,
    SubscriptionSwitchingScore,
    TenantCriticalityWeightOverride,
    TenantEmbeddednessSubscriptionOverride,
    TenantEmbeddednessWeightOverride,
    TenantScoringConfig,
    TenantScoringConfigHistory,
    TenantSubscriptionEmbeddedness,
    VendorRiskScore,
)
from app.domains.portfolio_insights.scoring.weights import SwitchingDifficultyWeights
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

def _classify_opportunity(
    overlap_pct: Decimal,
    vendor_count: int,
    *,
    has_regulatory: bool = False,
    max_embeddedness: str | None = None,
    has_redistribution_license: bool = False,
) -> str:
    # Regulatory mandates cannot be consolidated without compliance review.
    if has_regulatory:
        return "DIFFERENTIATED"
    # Highly embedded vendors carry prohibitive switching cost — cap at RATIONALIZE.
    if max_embeddedness == "HIGH":
        return "RATIONALIZE" if overlap_pct >= Decimal("35") else "DIFFERENTIATED"
    # Redistribution license transfers require legal review — cannot consolidate.
    if has_redistribution_license:
        if overlap_pct >= Decimal("35"):
            return "RATIONALIZE"
        if vendor_count >= 2 and overlap_pct > Decimal("0"):
            return "HIGH_SAVINGS"
        return "DIFFERENTIATED"
    if overlap_pct >= Decimal("60"):
        return "CONSOLIDATE"
    if overlap_pct >= Decimal("35"):
        return "RATIONALIZE"
    if vendor_count >= 2 and overlap_pct > Decimal("0"):
        return "HIGH_SAVINGS"
    return "DIFFERENTIATED"


# ─── Narrative context + generator ───────────────────────────────────────────
# NarrativeContext is the structured handoff between the enriched SQL and the
# text-generation function. Keeping them separate means the SQL stays in the
# repo layer and the generation logic is swappable (f-string today, LLM later).

_PRA_SEGMENT = "BENCHMARK_PRICE_REPORTING"


@dataclass
class NarrativeContext:
    """All domain signals for one vendor pair — the input contract for _generate_narrative.

    sector, region_a, region_b carry DB labels fetched via JOIN to taxonomy tables —
    not raw codes. No hardcoded label-lookup dicts are needed here or in _generate_narrative.
    """
    vendor_a: str
    vendor_b: str
    sector: str | None           # taxonomy_market_sectors.label e.g. "Oil"
    segment_a: str | None        # primary_segment code e.g. "BENCHMARK_PRICE_REPORTING"
    segment_b: str | None
    region_a: str | None         # taxonomy_regions.label e.g. "Europe"
    region_b: str | None         # taxonomy_regions.label e.g. "Middle East"
    overlap_pct: int             # composite 0–100
    market_overlap_pct: int      # market dimension 0–100
    commodity_overlap_pct: int   # commodity dimension 0–100
    has_pricing_benchmark: bool  # PRICING_BENCHMARK dependency on either subscription
    has_regulatory: bool         # REGULATORY_REQUIREMENT dependency on either subscription
    max_switchover_days: int     # max switchover_time_days across both subscriptions
    embed_label: str             # HIGH / MEDIUM / LOW (highest of both subscriptions)


def _generate_narrative(ctx: NarrativeContext) -> str:
    """Generate a commodity-domain-aware procurement narrative from structured signals.

    Swap this function for an async LLM call in Phase 2 — NarrativeContext is the
    prompt's structured input; key_narrative: str | None is the output contract.
    """
    sector_label = ctx.sector or "this market"
    parts: list[str] = []

    both_pra = ctx.segment_a == _PRA_SEGMENT and ctx.segment_b == _PRA_SEGMENT
    either_pra = ctx.segment_a == _PRA_SEGMENT or ctx.segment_b == _PRA_SEGMENT

    # ── Opening: PRA-aware vs generic ────────────────────────────────────────
    if both_pra:
        parts.append(
            f"You have overlapping Price Reporting Agency subscriptions "
            f"({ctx.vendor_a} + {ctx.vendor_b}) in {sector_label} "
            f"with {ctx.overlap_pct}% composite overlap."
        )
    elif either_pra:
        pra_vendor = ctx.vendor_a if ctx.segment_a == _PRA_SEGMENT else ctx.vendor_b
        parts.append(
            f"You are overexposed to vendors in {sector_label} "
            f"({ctx.vendor_a} + {ctx.vendor_b}) with {ctx.overlap_pct}% overlap. "
            f"{pra_vendor} is a Price Reporting Agency whose assessments may be "
            f"referenced in physical contract pricing clauses."
        )
    else:
        parts.append(
            f"You are overexposed to vendors in {sector_label} "
            f"({ctx.vendor_a} + {ctx.vendor_b}) with {ctx.overlap_pct}% overlap."
        )

    # ── Physical contract pricing linkage warning (Gap 3) ────────────────────
    if ctx.has_pricing_benchmark:
        parts.append(
            "One or more subscriptions are flagged as physical contract pricing benchmarks. "
            "Verify that no active benchmark clauses name these vendors before consolidating."
        )

    # ── Regulatory protection warning (Gap 2) ────────────────────────────────
    if ctx.has_regulatory:
        parts.append(
            "At least one subscription carries a regulatory mandate — "
            "a compliance review is required before any consolidation action."
        )

    # ── Embeddedness / switching cost warning (Gap 5) ────────────────────────
    if ctx.embed_label == "HIGH":
        switchover = (
            f" (estimated switchover: {ctx.max_switchover_days} days)"
            if ctx.max_switchover_days > 0 else ""
        )
        parts.append(
            f"These vendors are deeply embedded in operational workflows{switchover}. "
            "Prioritise renegotiation over replacement."
        )

    # ── Action recommendation: regional split or consolidation (Gap 4) ───────
    # region_a/region_b are DB labels — compare "Global" label, not "GLOBAL" code.
    distinct_regions = (
        ctx.region_a and ctx.region_b
        and ctx.region_a != ctx.region_b
        and "Global" not in (ctx.region_a, ctx.region_b)
    )
    geo_differentiated = ctx.market_overlap_pct < 40

    if (distinct_regions or geo_differentiated) and not ctx.has_regulatory:
        r_a = ctx.region_a or ""
        r_b = ctx.region_b or ""
        if distinct_regions:
            parts.append(
                f"Market coverage overlap is low ({ctx.market_overlap_pct}%). "
                f"Consider a regional split: assign {ctx.vendor_a} to {r_a} "
                f"and {ctx.vendor_b} to {r_b}."
            )
        else:
            parts.append(
                f"Market coverage overlap is low ({ctx.market_overlap_pct}%) despite high commodity overlap. "
                "A regional split strategy may preserve coverage while reducing cost."
            )
    elif both_pra:
        parts.append(
            "Review PRA methodology differences (assessment windows, transaction basis) "
            "before consolidating — they may not be interchangeable for contract pricing clauses."
        )
    else:
        parts.append("Consider renegotiation or consolidation to reduce duplicated spend.")

    return " ".join(parts)


# ─── Recompute input dataclass ────────────────────────────────────────────────

@dataclass
class VendorRiskRecomputeData:
    """All inputs needed to recompute a vendor's risk score for one tenant."""
    vendor_id: UUID
    vendor_name: str
    switching_difficulty_score: Decimal      # 0–100 spend-weighted avg (primary metric)
    switching_difficulty_max_score: Decimal  # 0–100 worst product (compliance gate)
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

    # Pricing/license context — majority-vote across vendor's active subscriptions
    dominant_pricing_model: str | None = None
    dominant_license_structure: str | None = None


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
    sw_weights: SwitchingDifficultyWeights,
) -> Decimal:
    hundred = Decimal("100")
    normaliser = Decimal(str(sw_weights.time_normaliser_days))
    spend_base = product_spend if product_spend > 0 else Decimal("1")

    embed_pts = sw_weights.w_embed * (embed_score / Decimal("12")) * hundred
    time_pts  = sw_weights.w_time  * min(Decimal(max_days) / normaliser, Decimal("1")) * hundred
    cost_pts  = sw_weights.w_cost  * min(total_cost / spend_base, Decimal("1")) * hundred
    alt_pts   = sw_weights.w_no_alternative * (Decimal(no_alt_count) / Decimal(total_deps)) * hundred if total_deps > 0 else Decimal("0")
    reg_pts   = sw_weights.w_regulatory * hundred if has_regulatory else Decimal("0")

    score = min(embed_pts + time_pts + cost_pts + alt_pts + reg_pts, hundred)
    return max(score, Decimal("75")) if has_regulatory else score


async def compute_and_persist_switching_scores(
    session: AsyncSession,
    tenant_id: UUID,
    vendor_id: UUID,
    sub_ids_pg: str,
    sw_weights: SwitchingDifficultyWeights,
) -> tuple[Decimal, Decimal]:
    """Compute and persist switching difficulty scores at all 3 levels.

    Industry-standard approach (Kraljic Matrix + OCC/FFIEC):
      1. Score each subscription/contract individually → upsert subscription_switching_scores
      2. Group by product → spend-weighted avg + max → upsert product_switching_scores
      3. Group across products → spend-weighted avg + max → return (vendor_avg, vendor_max)

    vendor_avg is the primary metric (spend-weighted, surfaces actual portfolio exposure).
    vendor_max is the compliance gate (worst product — used alongside avg in vendor_risk_scores).
    Falls back to (50, 50) when no subscription data exists.
    """
    rows = await session.execute(
        text("""
            SELECT
                s.subscription_id,
                s.product_id,
                vp.product_name,
                s.vendor_id,
                s.annual_cost                                       AS product_spend,
                s.pricing_model,
                s.license_structure,
                COALESCE(tse.embeddedness_score, 0)                 AS embed_score,
                COALESCE(MAX(sd.switchover_time_days), 0)           AS max_days,
                COALESCE(SUM(sd.switchover_cost_estimate), 0)       AS total_cost,
                COUNT(sd.dependency_id)
                    FILTER (WHERE sd.alternative_subscription_id IS NULL)
                                                                    AS no_alt_count,
                COUNT(sd.dependency_id)                             AS total_deps,
                BOOL_OR(sd.regulatory_reference IS NOT NULL)        AS has_regulatory
            FROM subscriptions s
            JOIN vendor_products vp ON vp.product_id = s.product_id
            LEFT JOIN tenant_subscription_embeddedness tse
                ON tse.subscription_id = s.subscription_id
               AND tse.tenant_id = CAST(:tid AS uuid)
               AND tse.deleted_at IS NULL
            LEFT JOIN subscription_dependencies sd
                ON sd.subscription_id = s.subscription_id
               AND sd.tenant_id = CAST(:tid AS uuid)
               AND sd.deleted_at IS NULL
            WHERE s.subscription_id = ANY(CAST(:sub_ids AS uuid[]))
              -- GAP 2: spend-weighted switching-difficulty scoring needs a known fee;
              -- exclude rather than silently treat an unknown fee as zero spend.
              AND s.annual_cost IS NOT NULL
            GROUP BY
                s.subscription_id, s.product_id, vp.product_name,
                s.vendor_id, s.annual_cost, s.pricing_model, s.license_structure,
                tse.embeddedness_score
        """).bindparams(sub_ids=sub_ids_pg, tid=str(tenant_id))
    )
    subs = rows.mappings().all()
    if not subs:
        return Decimal("50"), Decimal("50")

    now = datetime.now(timezone.utc)

    # ── Step 1: score + persist each subscription ─────────────────────────────
    # product_id → list of (score, spend, product_name, pricing_model, license_structure)
    product_buckets: dict[str, list[tuple[Decimal, Decimal, str, str | None, str | None]]] = defaultdict(list)

    for sub in subs:
        sub_score = _score_one_product(
            embed_score=Decimal(str(sub["embed_score"])),
            product_spend=Decimal(str(sub["product_spend"])),
            max_days=int(sub["max_days"] or 0),
            total_cost=Decimal(str(sub["total_cost"])),
            no_alt_count=int(sub["no_alt_count"] or 0),
            total_deps=int(sub["total_deps"] or 0),
            has_regulatory=bool(sub["has_regulatory"]),
            sw_weights=sw_weights,
        )
        sub_pricing_model: str | None = sub["pricing_model"]
        sub_license_structure: str | None = sub["license_structure"]
        sub_row = SubscriptionSwitchingScore(
            tenant_id=tenant_id,
            subscription_id=UUID(str(sub["subscription_id"])),
            switching_difficulty=sub_score,
            embed_score=Decimal(str(sub["embed_score"])),
            product_spend=Decimal(str(sub["product_spend"])),
            max_days=int(sub["max_days"] or 0),
            total_cost=Decimal(str(sub["total_cost"])),
            no_alt_count=int(sub["no_alt_count"] or 0),
            total_deps=int(sub["total_deps"] or 0),
            has_regulatory=bool(sub["has_regulatory"]),
            pricing_model=sub_pricing_model,
            license_structure=sub_license_structure,
            computed_at=now,
        )
        await upsert_subscription_switching_score(session, sub_row)
        product_buckets[str(sub["product_id"])].append(
            (sub_score, Decimal(str(sub["product_spend"])), str(sub["product_name"]),
             sub_pricing_model, sub_license_structure)
        )

    # ── Step 2: compute + persist product-level scores ────────────────────────
    # vendor level buckets: product_avg → list of (avg, total_spend) for vendor rollup
    vendor_buckets: list[tuple[Decimal, Decimal]] = []

    from collections import Counter as _Counter
    for product_id_str, entries in product_buckets.items():
        total_spend = sum(e[1] for e in entries)
        product_name = entries[0][2]
        spend_base = total_spend if total_spend > 0 else Decimal("1")
        product_avg = sum(score * spend / spend_base for score, spend, *_ in entries)
        product_max = max(score for score, *_ in entries)

        # Majority-vote dominant pricing/license across subscriptions in this product
        pm_vals = [e[3] for e in entries if e[3] is not None]
        ls_vals = [e[4] for e in entries if e[4] is not None]
        dominant_pm: str | None = _Counter(pm_vals).most_common(1)[0][0] if pm_vals else None
        dominant_ls: str | None = _Counter(ls_vals).most_common(1)[0][0] if ls_vals else None

        prod_row = ProductSwitchingScore(
            tenant_id=tenant_id,
            product_id=UUID(product_id_str),
            vendor_id=vendor_id,
            product_name=product_name,
            switching_difficulty_avg=product_avg.quantize(Decimal("0.01")),
            switching_difficulty_max=product_max.quantize(Decimal("0.01")),
            subscription_count=len(entries),
            total_spend=total_spend,
            dominant_pricing_model=dominant_pm,
            dominant_license_structure=dominant_ls,
            computed_at=now,
        )
        await upsert_product_switching_score(session, prod_row)
        vendor_buckets.append((product_avg, total_spend))

    # ── Step 3: compute vendor-level rollup ───────────────────────────────────
    vendor_total_spend = sum(spend for _, spend in vendor_buckets)
    vendor_base = vendor_total_spend if vendor_total_spend > 0 else Decimal("1")
    vendor_avg = sum(avg * spend / vendor_base for avg, spend in vendor_buckets)
    vendor_max = max(avg for avg, _ in vendor_buckets)

    return vendor_avg.quantize(Decimal("0.01")), vendor_max.quantize(Decimal("0.01"))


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
        existing.vendor_name = score.vendor_name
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
        existing.switching_difficulty_max = score.switching_difficulty_max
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


async def upsert_subscription_switching_score(
    session: AsyncSession, row: SubscriptionSwitchingScore,
) -> SubscriptionSwitchingScore:
    """Upsert a subscription-level switching difficulty score row (§18.1)."""
    existing_result = await session.execute(
        select(SubscriptionSwitchingScore).where(
            SubscriptionSwitchingScore.tenant_id == row.tenant_id,
            SubscriptionSwitchingScore.subscription_id == row.subscription_id,
            SubscriptionSwitchingScore.deleted_at.is_(None),
        )
    )
    existing = existing_result.scalar_one_or_none()

    if existing is not None:
        existing.switching_difficulty = row.switching_difficulty
        existing.embed_score = row.embed_score
        existing.product_spend = row.product_spend
        existing.max_days = row.max_days
        existing.total_cost = row.total_cost
        existing.no_alt_count = row.no_alt_count
        existing.total_deps = row.total_deps
        existing.has_regulatory = row.has_regulatory
        existing.pricing_model = row.pricing_model
        existing.license_structure = row.license_structure
        existing.computed_at = row.computed_at
        await session.flush()
        target_id = existing.score_id
    else:
        session.add(row)
        await session.flush()
        target_id = row.score_id

    result = await session.execute(
        select(SubscriptionSwitchingScore).where(
            SubscriptionSwitchingScore.score_id == target_id,
        ),
    )
    return result.scalar_one()


async def upsert_product_switching_score(
    session: AsyncSession, row: ProductSwitchingScore,
) -> ProductSwitchingScore:
    """Upsert a product-level switching difficulty score row (§18.1)."""
    existing_result = await session.execute(
        select(ProductSwitchingScore).where(
            ProductSwitchingScore.tenant_id == row.tenant_id,
            ProductSwitchingScore.product_id == row.product_id,
            ProductSwitchingScore.deleted_at.is_(None),
        )
    )
    existing = existing_result.scalar_one_or_none()

    if existing is not None:
        existing.vendor_id = row.vendor_id
        existing.product_name = row.product_name
        existing.switching_difficulty_avg = row.switching_difficulty_avg
        existing.switching_difficulty_max = row.switching_difficulty_max
        existing.subscription_count = row.subscription_count
        existing.total_spend = row.total_spend
        existing.dominant_pricing_model = row.dominant_pricing_model
        existing.dominant_license_structure = row.dominant_license_structure
        existing.computed_at = row.computed_at
        await session.flush()
        target_id = existing.score_id
    else:
        session.add(row)
        await session.flush()
        target_id = row.score_id

    result = await session.execute(
        select(ProductSwitchingScore).where(
            ProductSwitchingScore.score_id == target_id,
        ),
    )
    return result.scalar_one()


async def get_product_switching_scores(
    session: AsyncSession,
    tenant_id: UUID,
    vendor_id: UUID,
) -> list[ProductSwitchingScore]:
    """Return active product-level switching scores for a vendor."""
    result = await session.execute(
        select(ProductSwitchingScore).where(
            ProductSwitchingScore.tenant_id == tenant_id,
            ProductSwitchingScore.vendor_id == vendor_id,
            ProductSwitchingScore.deleted_at.is_(None),
        )
    )
    return list(result.scalars().all())


async def get_subscription_switching_scores_for_product(
    session: AsyncSession,
    tenant_id: UUID,
    product_id: UUID,
) -> list[SubscriptionSwitchingScore]:
    """Return active subscription-level switching scores for a product."""
    result = await session.execute(
        select(SubscriptionSwitchingScore).where(
            SubscriptionSwitchingScore.tenant_id == tenant_id,
            SubscriptionSwitchingScore.deleted_at.is_(None),
        ).join(
            Subscription,
            Subscription.subscription_id == SubscriptionSwitchingScore.subscription_id,
        ).where(
            Subscription.product_id == product_id,
            Subscription.deleted_at.is_(None),
        )
    )
    return list(result.scalars().all())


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
    session: AsyncSession,
    tenant_id: UUID,
    vendor_ids: list[UUID] | None = None,
) -> list[VendorRiskScore]:
    """Return active vendor_risk_scores rows for this tenant.

    Pass vendor_ids to restrict to a pre-resolved set of vendors (e.g. from
    portfolio filter params).  An empty list returns zero rows; None returns all.
    """
    query = select(VendorRiskScore).where(
        VendorRiskScore.tenant_id == tenant_id,
        VendorRiskScore.deleted_at.is_(None),
    )
    if vendor_ids is not None:
        query = query.where(VendorRiskScore.vendor_id.in_(vendor_ids))
    result = await session.execute(query)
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


async def get_vendor_risk_scores_batch(
    session: AsyncSession,
    tenant_id: UUID,
    vendor_ids: list[UUID],
) -> dict[UUID, VendorRiskScore]:
    """Return vendor risk scores keyed by vendor_id for a batch of vendors.

    Single query; never N+1. Vendors with no computed score are absent from
    the returned dict (callers should .get(vendor_id) with a None default).
    """
    if not vendor_ids:
        return {}
    result = await session.execute(
        select(VendorRiskScore).where(
            VendorRiskScore.tenant_id == tenant_id,
            VendorRiskScore.vendor_id.in_(vendor_ids),
            VendorRiskScore.deleted_at.is_(None),
        )
    )
    return {row.vendor_id: row for row in result.scalars().all()}


async def get_bu_ids_for_office_location(
    session: AsyncSession,
    tenant_id: UUID,
    office_location: str,
) -> list[UUID]:
    """Return all BU IDs assigned to users located at the given office."""
    rows = await session.execute(
        select(UserAccount.assigned_business_units).where(
            UserAccount.tenant_id == tenant_id,
            UserAccount.office_location == office_location,
            UserAccount.deleted_at.is_(None),
            UserAccount.assigned_business_units.isnot(None),
        )
    )
    seen: set[UUID] = set()
    result: list[UUID] = []
    for bu_list in rows.scalars().all():
        if bu_list:
            for bu_id in bu_list:
                if bu_id not in seen:
                    seen.add(bu_id)
                    result.append(bu_id)
    return result


async def get_filtered_vendor_ids(
    session: AsyncSession,
    tenant_id: UUID,
    bu_ids: list[UUID] | None,
    renewal_window_days: int | None,
) -> list[UUID] | None:
    """Return vendor IDs that satisfy BU and/or renewal window constraints.

    Returns None when neither filter is active (caller should not restrict).
    Returns an empty list when filters are active but no vendors match.
    """
    if bu_ids is None and renewal_window_days is None:
        return None

    matched: set[UUID] | None = None

    if bu_ids is not None:
        stmt = (
            select(Subscription.vendor_id)
            .where(
                Subscription.tenant_id == tenant_id,
                Subscription.deleted_at.is_(None),
                Subscription.business_unit_id.in_(bu_ids),
            )
            .distinct()
        )
        rows = await session.execute(stmt)
        ids: set[UUID] = {UUID(str(r)) for r in rows.scalars().all()}
        matched = ids if matched is None else matched & ids

    if renewal_window_days is not None:
        today = date.today()
        cutoff = today + timedelta(days=renewal_window_days)
        stmt = (
            select(Subscription.vendor_id)
            .join(Contract, Contract.contract_id == Subscription.contract_id)
            .where(
                Subscription.tenant_id == tenant_id,
                Subscription.deleted_at.is_(None),
                Contract.deleted_at.is_(None),
                Contract.contract_status.not_in(["EXPIRED", "TERMINATED"]),
                Contract.contract_end_date >= today,
                Contract.contract_end_date <= cutoff,
            )
            .distinct()
        )
        rows = await session.execute(stmt)
        ids = {UUID(str(r)) for r in rows.scalars().all()}
        matched = ids if matched is None else matched & ids

    return list(matched) if matched is not None else []


async def get_subs_with_overlap_and_utilisation(
    session: AsyncSession,
    tenant_id: UUID,
    vendor_ids: list[UUID] | None = None,
) -> "list[SubscriptionConcentrationInput]":
    """Return per-subscription concentration inputs for the tenant.

    Pass vendor_ids to restrict to a pre-resolved set of vendors (portfolio
    filter params).  None returns all vendors; empty list returns nothing.
    """
    from app.domains.portfolio_insights.scoring.concentration import SubscriptionConcentrationInput

    vendor_filter = "AND s.vendor_id IN :vids" if vendor_ids is not None else ""

    stmt = text(f"""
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
              -- GAP 2: concentration classification needs a known fee per subscription;
              -- exclude rather than silently treat an unknown fee as zero spend.
              AND s.annual_cost IS NOT NULL
              {vendor_filter}
    """)

    exec_params: dict = {"tid": str(tenant_id)}
    if vendor_ids is not None:
        stmt = stmt.bindparams(bindparam("vids", expanding=True, type_=PGUUID(as_uuid=True)))
        exec_params["vids"] = vendor_ids

    rows = await session.execute(stmt, exec_params)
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
    """Group portfolio vendors by primary_segment, computing combined spend and avg overlap.

    sub_signals CTE adds per-vendor regulatory and embeddedness signals so that
    _classify_opportunity can gate CONSOLIDATE for regulated or highly-embedded clusters.
    """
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
                -- GAP 1: vendor total spend = SUM of each contract's own annual value,
                -- not each subscription's fee. No subscriptions join here — a contract
                -- with zero itemized subscriptions still contributes its full value.
                SELECT vendor_id, COALESCE(SUM(annual_contract_value), 0) AS vendor_spend
                FROM contracts
                WHERE tenant_id = CAST(:tid AS uuid)
                  AND deleted_at IS NULL
                  AND contract_status NOT IN ('EXPIRED', 'TERMINATED')
                GROUP BY vendor_id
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
            sub_signals AS (
                SELECT
                    c.vendor_id,
                    BOOL_OR(sd.dependency_type = 'REGULATORY_REQUIREMENT') AS has_regulatory,
                    BOOL_OR(s.license_structure = 'REDISTRIBUTION_LICENSE') AS has_redistribution_license,
                    MAX(CASE WHEN tse.embeddedness_label = 'HIGH' THEN 2
                             WHEN tse.embeddedness_label = 'MEDIUM' THEN 1
                             ELSE 0 END) AS embed_rank
                FROM subscriptions s
                JOIN contracts c ON c.contract_id = s.contract_id
                LEFT JOIN subscription_dependencies sd
                    ON sd.subscription_id = s.subscription_id AND sd.deleted_at IS NULL
                LEFT JOIN tenant_subscription_embeddedness tse
                    ON tse.subscription_id = s.subscription_id
                   AND tse.tenant_id = CAST(:tid AS uuid)
                   AND tse.deleted_at IS NULL
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL AND c.deleted_at IS NULL
                GROUP BY c.vendor_id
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
                array_agg(vm.vendor_name ORDER BY vm.spend DESC) AS vendor_names,
                BOOL_OR(COALESCE(ss.has_regulatory, false)) AS has_regulatory,
                BOOL_OR(COALESCE(ss.has_redistribution_license, false)) AS has_redistribution_license,
                MAX(COALESCE(ss.embed_rank, 0)) AS max_embed_rank
            FROM vendor_meta vm
            LEFT JOIN sub_signals ss ON ss.vendor_id = vm.vendor_id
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
                Decimal(str(r.overlap_pct)),
                len(r.vendor_id_strs),
                has_regulatory=bool(r.has_regulatory),
                has_redistribution_license=bool(r.has_redistribution_license),
                max_embeddedness=(
                    "HIGH" if r.max_embed_rank == 2
                    else "MEDIUM" if r.max_embed_rank == 1
                    else None
                ),
            ),
        )
        for r in rows
    ]


async def get_cluster_rows_by_market_sector(
    session: AsyncSession, tenant_id: UUID,
) -> list[ClusterRow]:
    """Group portfolio vendors by market_sector, computing combined spend and avg overlap.

    sub_signals CTE adds per-vendor regulatory and embeddedness signals so that
    _classify_opportunity can gate CONSOLIDATE for regulated or highly-embedded clusters.
    """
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
                -- GAP 1: vendor total spend = SUM of each contract's own annual value,
                -- not each subscription's fee. No subscriptions join here — a contract
                -- with zero itemized subscriptions still contributes its full value.
                SELECT vendor_id, COALESCE(SUM(annual_contract_value), 0) AS vendor_spend
                FROM contracts
                WHERE tenant_id = CAST(:tid AS uuid)
                  AND deleted_at IS NULL
                  AND contract_status NOT IN ('EXPIRED', 'TERMINATED')
                GROUP BY vendor_id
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
            sub_signals AS (
                SELECT
                    c.vendor_id,
                    BOOL_OR(sd.dependency_type = 'REGULATORY_REQUIREMENT') AS has_regulatory,
                    BOOL_OR(s.license_structure = 'REDISTRIBUTION_LICENSE') AS has_redistribution_license,
                    MAX(CASE WHEN tse.embeddedness_label = 'HIGH' THEN 2
                             WHEN tse.embeddedness_label = 'MEDIUM' THEN 1
                             ELSE 0 END) AS embed_rank
                FROM subscriptions s
                JOIN contracts c ON c.contract_id = s.contract_id
                LEFT JOIN subscription_dependencies sd
                    ON sd.subscription_id = s.subscription_id AND sd.deleted_at IS NULL
                LEFT JOIN tenant_subscription_embeddedness tse
                    ON tse.subscription_id = s.subscription_id
                   AND tse.tenant_id = CAST(:tid AS uuid)
                   AND tse.deleted_at IS NULL
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL AND c.deleted_at IS NULL
                GROUP BY c.vendor_id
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
                array_agg(vm.vendor_name ORDER BY vm.spend DESC) AS vendor_names,
                BOOL_OR(COALESCE(ss.has_regulatory, false)) AS has_regulatory,
                BOOL_OR(COALESCE(ss.has_redistribution_license, false)) AS has_redistribution_license,
                MAX(COALESCE(ss.embed_rank, 0)) AS max_embed_rank
            FROM vendor_meta vm
            LEFT JOIN sub_signals ss ON ss.vendor_id = vm.vendor_id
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
                Decimal(str(r.overlap_pct)),
                len(r.vendor_id_strs),
                has_regulatory=bool(r.has_regulatory),
                has_redistribution_license=bool(r.has_redistribution_license),
                max_embeddedness=(
                    "HIGH" if r.max_embed_rank == 2
                    else "MEDIUM" if r.max_embed_rank == 1
                    else None
                ),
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
                COALESCE(tcwo.numeric_value, tc.numeric_value, 50) AS criticality_value
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            JOIN tenant_subscription_embeddedness tse
                ON tse.subscription_id = s.subscription_id
                AND tse.tenant_id = CAST(:tid AS uuid)
                AND tse.deleted_at IS NULL
            JOIN vendor_products vp ON vp.product_id = s.product_id
            LEFT JOIN taxonomy_criticalities tc
                ON tc.code = COALESCE(s.criticality_override, vp.product_criticality)
            LEFT JOIN tenant_criticality_weight_overrides tcwo
                ON tcwo.criticality_code = COALESCE(s.criticality_override, vp.product_criticality)
               AND tcwo.tenant_id = CAST(:tid AS uuid)
               AND tcwo.deleted_at IS NULL
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND c.vendor_id = CAST(:vid AS uuid)
              AND s.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
              -- GAP 2: cost_share weighting needs a known fee; exclude rather than
              -- silently treat an unknown fee as zero spend.
              AND s.annual_cost IS NOT NULL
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
                   vrs.spend_share_pct, vrs.switching_difficulty, vrs.switching_difficulty_max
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
            switching_difficulty=Decimal(str(r.switching_difficulty)),
            switching_difficulty_max=Decimal(str(r.switching_difficulty_max)),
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
                COALESCE(tcwo.numeric_value, tc.numeric_value, 1) AS criticality_value,
                s.annual_cost,
                s.pricing_model,
                s.license_structure
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            JOIN vendors v ON v.vendor_id = c.vendor_id
            LEFT JOIN vendor_products vp ON vp.product_id = s.product_id
            LEFT JOIN taxonomy_criticalities tc
                ON tc.code = COALESCE(s.criticality_override, vp.product_criticality)
            LEFT JOIN tenant_criticality_weight_overrides tcwo
                ON tcwo.criticality_code = COALESCE(s.criticality_override, vp.product_criticality)
               AND tcwo.tenant_id = CAST(:tid AS uuid)
               AND tcwo.deleted_at IS NULL
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
              -- GAP 2: renewal-risk rules are spend-severity weighted; exclude rather
              -- than silently treat an unknown fee as zero spend.
              AND s.annual_cost IS NOT NULL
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
            pricing_model=r.pricing_model,
            license_structure=r.license_structure,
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
                s.annual_cost,
                s.pricing_model,
                s.license_structure
            FROM subscriptions s
            JOIN contracts c ON c.contract_id = s.contract_id
            JOIN vendors v ON v.vendor_id = c.vendor_id
            LEFT JOIN usage_records ur
                ON ur.subscription_id = s.subscription_id
                AND ur.tenant_id = CAST(:tid AS uuid)
            WHERE c.tenant_id = CAST(:tid AS uuid)
              AND s.deleted_at IS NULL AND c.deleted_at IS NULL
              AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
              -- GAP 2: usage-waste rules are spend-severity weighted; exclude rather
              -- than silently treat an unknown fee as zero spend.
              AND s.annual_cost IS NOT NULL
            GROUP BY s.subscription_id, c.vendor_id, v.vendor_name,
                     s.licensed_seats, s.annual_cost, s.pricing_model, s.license_structure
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
            pricing_model=r.pricing_model,
            license_structure=r.license_structure,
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
                s.pricing_model,
                s.license_structure,
                CASE
                    WHEN ba.median_annual_cost > 0 AND s.annual_cost IS NOT NULL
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
            pricing_model=r.pricing_model,
            license_structure=r.license_structure,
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
    session: AsyncSession,
    tenant_id: UUID,
    vendor_id: UUID,
    sw_weights: SwitchingDifficultyWeights,
) -> VendorRiskRecomputeData | None:
    """Collect all inputs needed to recompute one vendor's risk score.

    Returns None if the vendor has no active subscriptions for this tenant.
    Queries are explicit (no RLS reliance) so they work in both tenant-session
    and raw-session contexts (e.g. background worker calls).
    sw_weights are resolved by the caller (service layer) and passed in so
    the formula is fully tenant-configurable without a second DB round-trip.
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
    # GAP 1: vendor/tenant total spend = SUM of each contract's own annual value,
    # not each subscription's fee — no subscriptions join, so a contract with zero
    # itemized subscriptions still contributes its full negotiated value.
    total_row = await session.execute(
        text("""
            SELECT COALESCE(SUM(annual_contract_value), 0) AS total
            FROM contracts
            WHERE tenant_id = CAST(:tid AS uuid)
              AND deleted_at IS NULL
              AND contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id))
    )
    tenant_total = Decimal(str(total_row.scalar_one()))

    vendor_spend_row = await session.execute(
        text("""
            SELECT COALESCE(SUM(annual_contract_value), 0) AS total
            FROM contracts
            WHERE tenant_id = CAST(:tid AS uuid)
              AND vendor_id = CAST(:vid AS uuid)
              AND deleted_at IS NULL
              AND contract_status NOT IN ('EXPIRED', 'TERMINATED')
        """).bindparams(tid=str(tenant_id), vid=str(vendor_id))
    )
    vendor_spend = Decimal(str(vendor_spend_row.scalar_one()))

    # ── Vendor subscriptions + contract renewal data ──────────────────────────
    # annual_cost is intentionally not selected here — the only prior use of it in
    # this function was the vendor_spend sum above, now sourced from contracts.
    subs_rows = await session.execute(
        text("""
            SELECT
                s.subscription_id,
                s.pricing_model,
                s.license_structure,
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

    # Majority-vote dominant pricing/license across all active subscriptions
    from collections import Counter as _VRCounter
    _pm_vals = [r["pricing_model"] for r in subs if r["pricing_model"] is not None]
    _ls_vals = [r["license_structure"] for r in subs if r["license_structure"] is not None]
    dominant_pricing_model: str | None = _VRCounter(_pm_vals).most_common(1)[0][0] if _pm_vals else None
    dominant_license_structure: str | None = _VRCounter(_ls_vals).most_common(1)[0][0] if _ls_vals else None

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

    # ── Benchmark delta (per-subscription: each sub vs its own product benchmark) ──
    # Uses MAX delta across rated subscriptions so the worst-priced product drives
    # the pricing factor — consistent with the conservative "vendor is as hard to
    # justify as its single most overpriced product" framing.
    # Subscriptions whose product has no benchmark (contributor_count < 3) are skipped.
    benchmark_row = await session.execute(
        text("""
            SELECT
                MAX(
                    CASE WHEN ba.median_annual_cost > 0 AND s.annual_cost IS NOT NULL
                         THEN ((s.annual_cost / ba.median_annual_cost) - 1) * 100
                         ELSE NULL
                    END
                )::numeric                          AS max_benchmark_delta_pct,
                MIN(ba.avg_discount_from_list)::numeric AS min_discount_pct
            FROM subscriptions s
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
            WHERE s.subscription_id = ANY(CAST(:sub_ids AS uuid[]))
              AND vp.deleted_at IS NULL
              AND ba.median_annual_cost IS NOT NULL
        """).bindparams(sub_ids=sub_ids_pg)
    )
    bm = benchmark_row.mappings().first()
    benchmark_delta_pct: Decimal | None = None
    discount_vs_typical_pct: Decimal | None = None
    if bm and bm["max_benchmark_delta_pct"] is not None:
        benchmark_delta_pct = Decimal(str(bm["max_benchmark_delta_pct"]))
    if bm and bm["min_discount_pct"] is not None:
        discount_vs_typical_pct = Decimal(str(bm["min_discount_pct"]))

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
            SELECT COALESCE(MAX(COALESCE(tcwo.numeric_value, tc.numeric_value)), 50) AS max_crit
            FROM vendor_products vp
            JOIN taxonomy_criticalities tc ON tc.code = vp.product_criticality
            LEFT JOIN tenant_criticality_weight_overrides tcwo
                ON tcwo.criticality_code = vp.product_criticality
               AND tcwo.tenant_id = CAST(:tid AS uuid)
               AND tcwo.deleted_at IS NULL
            WHERE vp.vendor_id = CAST(:vid AS uuid)
              AND vp.deleted_at IS NULL
        """).bindparams(vid=str(vendor_id), tid=str(tenant_id))
    )
    max_crit = crit_row.scalar_one()
    max_criticality_score = Decimal(str(max_crit)) if max_crit is not None else Decimal("50")

    # ── Switching difficulty — 3-level persist + vendor-level rollup ──────────
    sw_avg, sw_max = await compute_and_persist_switching_scores(
        session,
        tenant_id=tenant_id,
        vendor_id=vendor_id,
        sub_ids_pg=sub_ids_pg,
        sw_weights=sw_weights,
    )

    return VendorRiskRecomputeData(
        vendor_id=UUID(str(vendor["vendor_id"])),
        vendor_name=str(vendor["vendor_name"]),
        switching_difficulty_score=sw_avg,
        switching_difficulty_max_score=sw_max,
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
        dominant_pricing_model=dominant_pricing_model,
        dominant_license_structure=dominant_license_structure,
    )


# ─── Component 6: Portfolio Overview ─────────────────────────────────────────

async def get_portfolio_overview_rows(
    session: AsyncSession,
    tenant_id: UUID,
    vendor_ids: list[UUID] | None = None,
) -> list["PortfolioOverviewItem"]:
    """Return one row per vendor visible to tenant, ordered by spend descending.

    Pass vendor_ids to restrict to a pre-resolved set of vendors (portfolio
    filter params).  None returns all vendors; empty list returns nothing.
    """
    from app.domains.portfolio_insights.schemas import PortfolioOverviewItem

    vendor_filter = "AND vrs.vendor_id IN :vids" if vendor_ids is not None else ""

    stmt = text(f"""
            SELECT
                v.vendor_id,
                v.vendor_name,
                v.vendor_type        AS category,
                v.primary_segment,
                v.market_sector      AS sector_served,
                vrs.tenant_spend,
                vrs.currency_code,
                vrs.spend_share_pct,
                COUNT(DISTINCT c.contract_id)      AS contract_count,
                pricing_ctx.dominant_pricing_model,
                pricing_ctx.dominant_license_structure
            FROM vendor_risk_scores vrs
            JOIN vendors v
                ON v.vendor_id = vrs.vendor_id
               AND v.deleted_at IS NULL
            LEFT JOIN contracts c
                ON c.vendor_id = vrs.vendor_id
               AND c.tenant_id = CAST(:tid AS uuid)
               AND c.deleted_at IS NULL
               AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
            LEFT JOIN LATERAL (
                SELECT
                    MODE() WITHIN GROUP (ORDER BY s.pricing_model)    AS dominant_pricing_model,
                    MODE() WITHIN GROUP (ORDER BY s.license_structure) AS dominant_license_structure
                FROM subscriptions s
                JOIN contracts c2 ON c2.contract_id = s.contract_id
                WHERE c2.vendor_id = vrs.vendor_id
                  AND c2.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL
                  AND c2.deleted_at IS NULL
                  AND c2.contract_status NOT IN ('EXPIRED', 'TERMINATED')
            ) pricing_ctx ON true
            WHERE vrs.tenant_id = CAST(:tid AS uuid)
              AND vrs.deleted_at IS NULL
              {vendor_filter}
            GROUP BY
                v.vendor_id,
                v.vendor_name,
                v.vendor_type,
                v.primary_segment,
                v.market_sector,
                vrs.tenant_spend,
                vrs.currency_code,
                vrs.spend_share_pct,
                pricing_ctx.dominant_pricing_model,
                pricing_ctx.dominant_license_structure
            ORDER BY vrs.tenant_spend DESC NULLS LAST
    """)

    exec_params: dict = {"tid": str(tenant_id)}
    if vendor_ids is not None:
        stmt = stmt.bindparams(bindparam("vids", expanding=True, type_=PGUUID(as_uuid=True)))
        exec_params["vids"] = vendor_ids

    rows = await session.execute(stmt, exec_params)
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
            dominant_pricing_model=r.dominant_pricing_model,
            dominant_license_structure=r.dominant_license_structure,
        )
        for r in rows
    ]


# ─── B2: Portfolio Embeddedness Summary ──────────────────────────────────────

async def get_portfolio_embeddedness_summary(
    session: AsyncSession, tenant_id: UUID,
) -> "PortfolioEmbednessSummaryResponse":
    from app.domains.portfolio_insights.schemas import (
        EmbeddednessDimensionBar,
        PortfolioEmbednessSummaryResponse,
    )

    # Step 1: load all active indicators from taxonomy, ordered by weight descending.
    # This drives both response order and the SQL aggregation — zero hardcoding.
    indicator_rows = await session.execute(
        text("""
            SELECT code, label
            FROM taxonomy_embeddedness_indicators
            WHERE is_active = true
            ORDER BY numeric_value DESC
        """)
    )
    indicators: list[tuple[str, str]] = [
        (r["code"], r["label"]) for r in indicator_rows.mappings().all()
    ]

    if not indicators:
        return PortfolioEmbednessSummaryResponse(
            dimensions=[],
            high_embed_vendor_count=0,
            total_scored_vendors=0,
        )

    # Step 2: resolve per-indicator ratings across all active subscriptions.
    # CROSS JOIN with active indicators produces one row per (subscription, indicator).
    # Resolution order: tenant override → platform baseline → 'LOW' safe default.
    dim_rows = await session.execute(
        text("""
            WITH resolved AS (
                SELECT
                    tei.code AS indicator_code,
                    COALESCE(
                        teso.rating_override,
                        per.rating_code,
                        'LOW'
                    ) AS resolved_rating
                FROM subscriptions s
                JOIN contracts c
                    ON c.contract_id = s.contract_id
                CROSS JOIN taxonomy_embeddedness_indicators tei
                LEFT JOIN product_embeddedness_ratings per
                    ON per.product_id    = s.product_id
                   AND per.indicator_code = tei.code
                   AND per.deleted_at IS NULL
                LEFT JOIN tenant_embeddedness_subscription_overrides teso
                    ON teso.subscription_id = s.subscription_id
                   AND teso.tenant_id       = CAST(:tid AS uuid)
                   AND teso.indicator_code  = tei.code
                   AND teso.deleted_at IS NULL
                WHERE c.tenant_id = CAST(:tid AS uuid)
                  AND s.deleted_at IS NULL
                  AND c.deleted_at IS NULL
                  AND c.contract_status NOT IN ('EXPIRED', 'TERMINATED')
                  AND tei.is_active = true
            )
            SELECT
                indicator_code,
                COUNT(*) FILTER (WHERE resolved_rating = 'HIGH')   AS high_count,
                COUNT(*) FILTER (WHERE resolved_rating = 'MEDIUM') AS medium_count,
                COUNT(*) FILTER (WHERE resolved_rating = 'LOW')    AS low_count,
                COUNT(*)                                            AS total_count
            FROM resolved
            GROUP BY indicator_code
        """).bindparams(tid=str(tenant_id))
    )
    dim_map = {r["indicator_code"]: r for r in dim_rows.mappings().all()}

    # Step 3: high-embed vendor count from precomputed vendor_risk_scores.
    # embeddedness_rollup is already normalised to 0–12; the HIGH_BAND threshold
    # of 9 is the same constant used in scoring/embeddedness.py.
    vendor_rows = await session.execute(
        text("""
            SELECT
                COUNT(*) FILTER (WHERE embeddedness_rollup >= 9) AS high_count,
                COUNT(*)                                          AS total_count
            FROM vendor_risk_scores
            WHERE tenant_id = CAST(:tid AS uuid)
              AND deleted_at IS NULL
        """).bindparams(tid=str(tenant_id))
    )
    vr = vendor_rows.mappings().first()
    high_embed_count = int(vr["high_count"] or 0) if vr else 0
    total_scored_count = int(vr["total_count"] or 0) if vr else 0

    # Step 4: build one EmbeddednessDimensionBar per active indicator.
    # Ordering preserved from Step 1 (highest-weight first).
    def _make_bar(
        code: str, label: str, high: int, med: int, low: int,
    ) -> EmbeddednessDimensionBar:
        total = high + med + low
        if total == 0:
            return EmbeddednessDimensionBar(
                dimension=code, label=label, aggregate_label="LOW",
                high_count=0, medium_count=0, low_count=0, total_count=0,
                bar_pct=Decimal("0"),
            )
        bar_pct = Decimal(str(round((high * 100 + med * 50) / total, 1)))
        if high > 0 and high >= med and high >= low:
            agg = "HIGH"
        elif med > 0 and med >= low:
            agg = "MEDIUM"
        else:
            agg = "LOW"
        return EmbeddednessDimensionBar(
            dimension=code, label=label, aggregate_label=agg,
            high_count=high, medium_count=med, low_count=low, total_count=total,
            bar_pct=bar_pct,
        )

    dimensions = [
        _make_bar(
            code,
            label,
            int(dim_map[code]["high_count"] or 0) if code in dim_map else 0,
            int(dim_map[code]["medium_count"] or 0) if code in dim_map else 0,
            int(dim_map[code]["low_count"] or 0) if code in dim_map else 0,
        )
        for code, label in indicators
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

    # 4. Key narrative — enriched top-overlap pair with all domain signals.
    # NarrativeContext collects PRA segment, region, dimensional overlap, dependency
    # type, and embeddedness so _generate_narrative can produce context-aware text.
    # To upgrade to LLM: replace _generate_narrative(ctx) with an async LLM call;
    # NarrativeContext is already the structured prompt input — no SQL changes needed.
    narrative_row = await session.execute(
        text("""
            WITH top_pair AS (
                SELECT
                    v_a.vendor_name                              AS vendor_a,
                    v_b.vendor_name                              AS vendor_b,
                    COALESCE(tms.label, v_a.market_sector)       AS sector,
                    v_a.primary_segment                          AS segment_a,
                    v_b.primary_segment                          AS segment_b,
                    COALESCE(tr_a.label, v_a.primary_region)     AS region_a,
                    COALESCE(tr_b.label, v_b.primary_region)     AS region_b,
                    oa.composite_overlap_score                   AS overlap_pct,
                    oa.market_overlap_pct                        AS market_overlap_pct,
                    oa.commodity_overlap_pct                     AS commodity_overlap_pct,
                    sa.subscription_id                           AS sub_a_id,
                    sb.subscription_id                           AS sub_b_id
                FROM overlap_analyses oa
                JOIN subscriptions sa ON sa.subscription_id = oa.subscription_a_id
                JOIN contracts ca ON ca.contract_id = sa.contract_id
                JOIN vendors v_a ON v_a.vendor_id = ca.vendor_id
                LEFT JOIN taxonomy_market_sectors tms
                    ON tms.code = v_a.market_sector AND tms.deleted_at IS NULL
                LEFT JOIN taxonomy_regions tr_a
                    ON tr_a.code = v_a.primary_region AND tr_a.deleted_at IS NULL
                JOIN subscriptions sb ON sb.subscription_id = oa.subscription_b_id
                JOIN contracts cb ON cb.contract_id = sb.contract_id
                JOIN vendors v_b ON v_b.vendor_id = cb.vendor_id
                LEFT JOIN taxonomy_regions tr_b
                    ON tr_b.code = v_b.primary_region AND tr_b.deleted_at IS NULL
                WHERE oa.tenant_id = CAST(:tid AS uuid)
                  AND oa.deleted_at IS NULL
                  AND oa.is_excluded = false
                  AND oa.composite_overlap_score >= 50
                ORDER BY oa.composite_overlap_score DESC
                LIMIT 1
            ),
            dep_signals AS (
                SELECT
                    BOOL_OR(sd.dependency_type = 'PRICING_BENCHMARK')      AS has_pricing_benchmark,
                    BOOL_OR(sd.dependency_type = 'REGULATORY_REQUIREMENT') AS has_regulatory,
                    COALESCE(MAX(sd.switchover_time_days), 0)               AS max_switchover_days
                FROM subscription_dependencies sd
                CROSS JOIN top_pair tp
                WHERE sd.subscription_id IN (tp.sub_a_id, tp.sub_b_id)
                  AND sd.deleted_at IS NULL
            ),
            embed_signals AS (
                SELECT
                    MAX(CASE WHEN tse.embeddedness_label = 'HIGH' THEN 2
                             WHEN tse.embeddedness_label = 'MEDIUM' THEN 1
                             ELSE 0 END) AS embed_rank
                FROM tenant_subscription_embeddedness tse
                CROSS JOIN top_pair tp
                WHERE tse.subscription_id IN (tp.sub_a_id, tp.sub_b_id)
                  AND tse.tenant_id = CAST(:tid AS uuid)
                  AND tse.deleted_at IS NULL
            )
            SELECT
                tp.vendor_a, tp.vendor_b, tp.sector,
                tp.segment_a, tp.segment_b, tp.region_a, tp.region_b,
                tp.overlap_pct, tp.market_overlap_pct, tp.commodity_overlap_pct,
                COALESCE(ds.has_pricing_benchmark, false) AS has_pricing_benchmark,
                COALESCE(ds.has_regulatory, false)         AS has_regulatory,
                COALESCE(ds.max_switchover_days, 0)        AS max_switchover_days,
                COALESCE(es.embed_rank, 0)                 AS embed_rank
            FROM top_pair tp
            LEFT JOIN dep_signals ds ON true
            LEFT JOIN embed_signals es ON true
        """).bindparams(tid=str(tenant_id))
    )
    top = narrative_row.mappings().first()

    key_narrative: str | None = None
    if top:
        embed_rank = int(top["embed_rank"] or 0)
        ctx = NarrativeContext(
            vendor_a=top["vendor_a"],
            vendor_b=top["vendor_b"],
            sector=top["sector"],
            segment_a=top["segment_a"],
            segment_b=top["segment_b"],
            region_a=top["region_a"],
            region_b=top["region_b"],
            overlap_pct=round(float(top["overlap_pct"])),
            market_overlap_pct=round(float(top["market_overlap_pct"] or 0)),
            commodity_overlap_pct=round(float(top["commodity_overlap_pct"] or 0)),
            has_pricing_benchmark=bool(top["has_pricing_benchmark"]),
            has_regulatory=bool(top["has_regulatory"]),
            max_switchover_days=int(top["max_switchover_days"] or 0),
            embed_label="HIGH" if embed_rank == 2 else "MEDIUM" if embed_rank == 1 else "LOW",
        )
        key_narrative = _generate_narrative(ctx)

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


async def get_embeddedness_weight_override_by_indicator_any(
    session: AsyncSession, tenant_id: UUID, indicator_code: str
) -> TenantEmbeddednessWeightOverride | None:
    """Look up an override for (tenant_id, indicator_code) including soft-deleted rows.

    Used by the set/upsert write path so a previously-cleared override gets resurrected
    instead of inserting a new row — the partial unique index only allows one *active*
    row per (tenant_id, indicator_code), but a soft-deleted row for that pair may exist.
    """
    result = await session.execute(
        select(TenantEmbeddednessWeightOverride).where(
            TenantEmbeddednessWeightOverride.tenant_id == tenant_id,
            TenantEmbeddednessWeightOverride.indicator_code == indicator_code,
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


async def get_product_embeddedness_rating_by_indicator_any(
    session: AsyncSession, product_id: UUID, indicator_code: str
) -> ProductEmbeddednessRating | None:
    """Look up a rating for (product_id, indicator_code) including soft-deleted rows.

    Used by the set/upsert write path so a previously-cleared rating gets resurrected
    (deleted_at cleared, rating_code updated) instead of inserting a new row — the
    partial unique index only allows one *active* row per (product_id, indicator_code),
    but a soft-deleted row for that pair may already exist.
    """
    result = await session.execute(
        select(ProductEmbeddednessRating).where(
            ProductEmbeddednessRating.product_id == product_id,
            ProductEmbeddednessRating.indicator_code == indicator_code,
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


async def get_criticality_weight_override_by_criticality_any(
    session: AsyncSession, tenant_id: UUID, criticality_code: str
) -> TenantCriticalityWeightOverride | None:
    """Look up an override for (tenant_id, criticality_code) including soft-deleted rows.

    Used by the set/upsert write path so a previously-cleared override gets resurrected
    instead of inserting a new row — the partial unique index only allows one *active*
    row per (tenant_id, criticality_code), but a soft-deleted row for that pair may exist.
    """
    result = await session.execute(
        select(TenantCriticalityWeightOverride).where(
            TenantCriticalityWeightOverride.tenant_id == tenant_id,
            TenantCriticalityWeightOverride.criticality_code == criticality_code,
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


async def get_subscription_embeddedness_override_by_indicator_any(
    session: AsyncSession,
    tenant_id: UUID,
    subscription_id: UUID,
    indicator_code: str,
) -> TenantEmbeddednessSubscriptionOverride | None:
    """Look up an override for (tenant_id, subscription_id, indicator_code) including
    soft-deleted rows.

    Used by the set/upsert write path so a previously-cleared override gets resurrected
    instead of inserting a new row — the partial unique index only allows one *active*
    row per (tenant_id, subscription_id, indicator_code), but a soft-deleted row for
    that triple may exist.
    """
    result = await session.execute(
        select(TenantEmbeddednessSubscriptionOverride).where(
            TenantEmbeddednessSubscriptionOverride.tenant_id == tenant_id,
            TenantEmbeddednessSubscriptionOverride.subscription_id == subscription_id,
            TenantEmbeddednessSubscriptionOverride.indicator_code == indicator_code,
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
