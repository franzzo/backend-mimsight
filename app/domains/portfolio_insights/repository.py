"""Portfolio Insights — repository layer.

All functions return typed Pydantic models (ApiResponseModel subclasses) or ORM models.
Never returns list[dict]. Cross-domain JOINs use top-level imports per §18.5.

Re-select rule (§18.1 / backend/CLAUDE.md §Async SQLAlchemy):
Every upsert_* function MUST re-select the row after session.flush() so that
lazy="selectin" relationships load within the async greenlet before serialization.
"""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select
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


# ─── Writes ──────────────────────────────────────────────────────────────────

async def upsert_vendor_risk_score(
    session: AsyncSession, score: VendorRiskScore,
) -> VendorRiskScore:
    """INSERT ... ON CONFLICT (tenant_id, vendor_id) DO UPDATE.

    Re-selects after flush to initialise lazy="selectin" vendor relationship
    within the async greenlet (§18.1).
    """
    session.add(score)
    await session.flush()
    result = await session.execute(
        select(VendorRiskScore).where(VendorRiskScore.score_id == score.score_id),
    )
    return result.scalar_one()


async def upsert_subscription_embeddedness(
    session: AsyncSession, row: TenantSubscriptionEmbeddedness,
) -> TenantSubscriptionEmbeddedness:
    """Re-selects after flush to initialise lazy="selectin" subscription relationship (§18.1)."""
    session.add(row)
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
    raise NotImplementedError


async def get_tenant_total_spend(
    session: AsyncSession, tenant_id: UUID,
) -> Decimal:
    raise NotImplementedError


async def get_subs_with_overlap_and_utilisation(
    session: AsyncSession, tenant_id: UUID,
) -> "list[SubscriptionConcentrationInput]":
    raise NotImplementedError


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


async def get_product_profile(
    session: AsyncSession, product_id: UUID, usage_context: str | None,
) -> ProductEmbeddednessProfile | None:
    """Exact match on (product_id, usage_context). Caller falls back to context=None."""
    raise NotImplementedError


async def get_subscription_rollup_inputs(
    session: AsyncSession, tenant_id: UUID, vendor_id: UUID,
) -> "list[SubscriptionRollupInput]":
    raise NotImplementedError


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
