"""FastAPI router for Phase 10: Benchmark Pricing Network.

All endpoints require authentication. Profile and contribution endpoints are
tenant-scoped. Aggregate/position endpoints are read-only with privacy guards.

Privacy guarantee: NO endpoint can reveal individual tenant contributions.
All aggregate data requires ≥5 contributors (enforced in service + repository).
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.benchmarks import service
from app.domains.benchmarks.schemas import (
    BenchmarkAggregateRead,
    BenchmarkContributionRead,
    BenchmarkTrendRead,
    ContributionBatchResponse,
    SubscriptionBenchmarkSummary,
    TenantBenchmarkProfileRead,
    TenantBenchmarkProfileUpdate,
    TenantPositionRead,
    VendorEscalationBenchmarkRead,
)
from app.shared.schemas import MessageResponse

benchmark_router = APIRouter(prefix="/benchmark", tags=["benchmark"])


# ─── Profile endpoints ───────────────────────────────────────────────────────


@benchmark_router.get("/profile", response_model=TenantBenchmarkProfileRead)
async def get_benchmark_profile(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get the current tenant's benchmark profile.

    Creates a default (non-contributing) profile on first access.
    """
    return await service.get_profile_read(session, current_user.tenant_id)


@benchmark_router.put("/profile", response_model=TenantBenchmarkProfileRead)
async def update_benchmark_profile(
    body: TenantBenchmarkProfileUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Update the tenant's benchmark profile.

    Opting in (is_contributor=True) records a consent timestamp.
    Adding subscription UUIDs to contributed_subscriptions includes them
    in the next batch contribution.
    """
    profile = await service.update_profile(session, current_user.tenant_id, body)
    await session.commit()
    return profile


# ─── Contribution endpoints ──────────────────────────────────────────────────


@benchmark_router.post("/contribute", response_model=ContributionBatchResponse)
async def batch_contribute(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Trigger batch contribution of all opted-in subscriptions.

    Reads the tenant's contributed_subscriptions list and extracts anonymised
    pricing data for each. Only runs if is_contributor=True on the profile.
    """
    result = await service.batch_contribute(session, current_user.tenant_id)
    await session.commit()
    return result


@benchmark_router.post("/contribute/{subscription_id}", response_model=MessageResponse)
async def contribute_single_subscription(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Contribute a single subscription's pricing data to the benchmark pool.

    Requires is_contributor=True on the tenant profile.
    Anonymises cost data and normalises to USD before storing.
    """
    await service.contribute_single_subscription(
        session, current_user.tenant_id, subscription_id
    )
    await session.commit()
    return MessageResponse(detail="Subscription contributed to benchmark pool.")


@benchmark_router.delete("/contribute/{subscription_id}", response_model=MessageResponse)
async def opt_out_subscription(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Opt out a subscription from the benchmark pool.

    Sets is_opted_in=False on the contribution record. The data is excluded
    from future aggregate computations immediately.
    """
    detail = await service.opt_out_subscription(
        session, current_user.tenant_id, subscription_id
    )
    await session.commit()
    return MessageResponse(detail=detail)


# ─── Contributed product IDs endpoint ───────────────────────────────────────


@benchmark_router.get("/contributed-products", response_model=list[str])
async def get_contributed_product_ids(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return the product IDs for which this tenant has active contributed data.

    The benchmark dashboard uses this to correctly map opted-in subscriptions
    to product UUIDs for the benchmark/position/trend queries.
    """
    product_ids = await service.get_contributed_product_ids(session, current_user.tenant_id)
    return [str(pid) for pid in product_ids]


# ─── My contributions endpoint (BUG-7) ───────────────────────────────────────


@benchmark_router.get("/my-contributions", response_model=list[BenchmarkContributionRead])
async def get_my_contributions(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return this tenant's own contributed benchmark data.

    Shows what data the tenant is sharing: cost, per-seat cost, per-commodity
    cost, and opt-in status for each contributed product. Each tenant can only
    see their own rows — no cross-tenant data is exposed.
    """
    return await service.get_my_contributions(session, current_user.tenant_id)


# ─── Product benchmark endpoints ─────────────────────────────────────────────


@benchmark_router.get(
    "/product/{product_id}",
    response_model=BenchmarkAggregateRead | None,
)
async def get_product_benchmark(
    product_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get anonymised benchmark aggregate for a product.

    Returns null when fewer than 5 tenants have contributed data for this
    product (privacy threshold). No individual contribution data is exposed.
    """
    return await service.get_product_benchmark(session, product_id)


@benchmark_router.get(
    "/product/{product_id}/position",
    response_model=TenantPositionRead | None,
)
async def get_tenant_position(
    product_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get the current tenant's percentile position in the benchmark distribution.

    Returns null if the tenant hasn't contributed data for this product.
    Distribution statistics are only shown when ≥5 contributors exist.

    Example response context:
      "Your per-seat cost is $14,200. Median is $11,800. 78th percentile."
    """
    return await service.get_tenant_position(
        session, current_user.tenant_id, product_id
    )


@benchmark_router.get(
    "/product/{product_id}/trend",
    response_model=BenchmarkTrendRead,
)
async def get_product_trend(
    product_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get historical market median price trend for a product.

    Returns all available quarters with ≥5 contributors. Used for trend
    charts showing how the market median has moved over time.
    """
    return await service.get_price_trend_benchmark(session, product_id)


# ─── Vendor benchmark endpoints ──────────────────────────────────────────────


@benchmark_router.get(
    "/vendor/{vendor_id}/escalation-rate",
    response_model=VendorEscalationBenchmarkRead | None,
)
async def get_vendor_escalation_rate(
    vendor_id: UUID,
    product_criticality: str | None = Query(
        None,
        description="Filter by product criticality (e.g. 'CRITICAL', 'STANDARD'). "
        "Omit to include all products.",
    ),
    pricing_model: str | None = Query(
        None,
        description="Filter by product pricing model (e.g. 'PER_SEAT', 'PER_DATASET'). "
        "Omit to include all pricing structures.",
    ),
    license_structure: str | None = Query(
        None,
        description="Filter by license structure (e.g. 'NAMED_USER', 'ENTERPRISE_WIDE'). "
        "Omit to include all license structures.",
    ),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get average escalation rate benchmark across all of a vendor's products.

    Useful for negotiation intelligence — compares a vendor's typical annual
    escalation behaviour against what the tenant is contractually committed to.
    Includes vendor uplift reference band and switching difficulty context.

    Use product_criticality to benchmark CRITICAL products separately from STANDARD.
    Use pricing_model to segment by pricing structure (e.g. PER_SEAT vs PER_DATASET).
    Use license_structure to segment by commercial terms (e.g. NAMED_USER vs ENTERPRISE_WIDE).
    """
    return await service.get_escalation_rate_benchmark(
        session, vendor_id,
        product_criticality=product_criticality,
        pricing_model=pricing_model,
        license_structure=license_structure,
    )


# ─── Subscription-level benchmark summary ────────────────────────────────────


@benchmark_router.get(
    "/subscription/{subscription_id}/summary",
    response_model=SubscriptionBenchmarkSummary,
)
async def get_subscription_benchmark_summary(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Lightweight benchmark summary for the subscription detail page badge.

    Returns percentile position and market median — the data needed to
    display the 'Market Position' badge (e.g., '78th percentile — above market').
    """
    return await service.get_subscription_benchmark_summary(
        session, current_user.tenant_id, subscription_id
    )


# ─── Admin: Recompute aggregates ─────────────────────────────────────────────


@benchmark_router.post(
    "/admin/recompute",
    response_model=MessageResponse,
    dependencies=[Depends(require_role("PLATFORM_ADMIN"))],
)
async def recompute_all_aggregates(
    time_period: str | None = Query(None, description="Time period (e.g. '2025-Q4'). Defaults to current quarter."),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Recompute benchmark aggregates for all products with contributions.

    Restricted to PLATFORM_ADMIN — triggers a cross-tenant computation that
    can be expensive at scale. Typically called by a scheduled job at the end
    of each quarter. Safe to run multiple times (idempotent).
    """
    processed = await service.batch_compute_all_aggregates(session, time_period)
    await session.commit()
    return MessageResponse(detail=f"Recomputed aggregates for {processed} product(s).")
