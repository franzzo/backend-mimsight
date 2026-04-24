"""Tenant scoring config resolver — single DB-touching module in the scoring package.

All other scoring modules are pure functions.  This module reads
tenant_scoring_configs (with GENERIC preset fallback) and returns
a ResolvedTenantWeights dataclass that the pure functions consume.
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.portfolio_insights.scoring.embeddedness import RollupWeights
from app.domains.portfolio_insights.scoring.risk import RiskWeights

# GENERIC preset fallback — mirrors the seed row in migration p65.
# Used when a tenant has no scoring config row (should not happen after onboarding,
# but guards against edge cases in tests and data-repair scenarios).
_GENERIC_PRESET_CODE = "GENERIC"


@dataclass(frozen=True)
class ResolvedTenantWeights:
    risk_weights: RiskWeights
    embedded_rollup_weights: RollupWeights
    threshold_high: Decimal
    threshold_moderate: Decimal
    criticality_cutoff: Decimal
    switching_cutoff: Decimal
    insight_cooldown_days: int


async def resolve_tenant_weights(
    session: AsyncSession,
    tenant_id: UUID,
) -> ResolvedTenantWeights:
    """Load tenant_scoring_configs for tenant_id; fall back to GENERIC preset if not found.

    Falls back to GENERIC preset if:
    - No tenant_scoring_configs row exists for the tenant (e.g. during onboarding gap)
    - The preset row is not found (defensive — should not happen after seeding)
    """
    from app.domains.portfolio_insights.models import ScoringPreset, TenantScoringConfig

    # Try tenant-specific config first.
    tenant_row = await session.execute(
        select(TenantScoringConfig).where(TenantScoringConfig.tenant_id == tenant_id)
    )
    tenant_cfg = tenant_row.scalar_one_or_none()

    if tenant_cfg is not None:
        config = {c.key: getattr(tenant_cfg, c.key) for c in TenantScoringConfig.__table__.columns}
    else:
        # Fall back to GENERIC preset
        preset_row = await session.execute(
            select(ScoringPreset).where(
                ScoringPreset.preset_code == _GENERIC_PRESET_CODE,
                ScoringPreset.is_active.is_(True),
            )
        )
        preset = preset_row.scalar_one_or_none()
        config = {c.key: getattr(preset, c.key) for c in ScoringPreset.__table__.columns} if preset else None

    if config is None:
        # Hard fallback — should never reach here if migrations ran
        return _hardcoded_generic_fallback()

    return ResolvedTenantWeights(
        risk_weights=RiskWeights(
            w_renewal=Decimal(str(config["w_renewal"])),
            w_concentration=Decimal(str(config["w_concentration"])),
            w_overlap=Decimal(str(config["w_overlap"])),
            w_pricing=Decimal(str(config["w_pricing"])),
            w_usage=Decimal(str(config["w_usage"])),
            w_governance=Decimal(str(config["w_governance"])),
        ),
        embedded_rollup_weights=RollupWeights(
            ew_cost=Decimal(str(config["ew_cost"])),
            ew_seat_count=Decimal(str(config["ew_seat_count"])),
            ew_criticality=Decimal(str(config["ew_criticality"])),
        ),
        threshold_high=Decimal(str(config["threshold_high"])),
        threshold_moderate=Decimal(str(config["threshold_moderate"])),
        criticality_cutoff=Decimal(str(config["criticality_cutoff"])),
        switching_cutoff=Decimal(str(config["switching_cutoff"])),
        insight_cooldown_days=int(config["insight_cooldown_days"]),
    )


def _hardcoded_generic_fallback() -> ResolvedTenantWeights:
    """Last-resort fallback matching the GENERIC preset seed row in migration p65."""
    return ResolvedTenantWeights(
        risk_weights=RiskWeights(
            w_renewal=Decimal("0.25"),
            w_concentration=Decimal("0.20"),
            w_overlap=Decimal("0.20"),
            w_pricing=Decimal("0.15"),
            w_usage=Decimal("0.10"),
            w_governance=Decimal("0.10"),
        ),
        embedded_rollup_weights=RollupWeights(
            ew_cost=Decimal("0.60"),
            ew_seat_count=Decimal("0.25"),
            ew_criticality=Decimal("0.15"),
        ),
        threshold_high=Decimal("70.0"),
        threshold_moderate=Decimal("40.0"),
        criticality_cutoff=Decimal("50.0"),
        switching_cutoff=Decimal("50.0"),
        insight_cooldown_days=7,
    )
