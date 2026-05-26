"""Shared FX rate utility.

Single authoritative implementation of get_fx_rate_map, used by every domain
that needs to normalise monetary values to the tenant's reporting currency.
Centralised here because TenantFxRate belongs to the costs domain, and having
this utility in any single application domain would create hidden cross-domain
dependencies for all other consumers.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, select, bindparam, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.costs.models import TenantFxRate  # cross-domain dependency — intentional, costs domain owns FX data


async def get_fx_rate_map(
    session: AsyncSession,
    reporting_currency: str,
    tenant_id: UUID,
) -> dict[str, Decimal]:
    """Return from_currency -> rate map for in-memory FX normalisation.

    Callers must use .get(currency_code, Decimal("1")) so that amounts already
    in reporting_currency (no FX row needed) are treated as rate 1.
    """
    latest_date = (
        select(
            TenantFxRate.from_currency,
            func.max(TenantFxRate.effective_date).label("max_date"),
        )
        .where(
            TenantFxRate.to_currency == reporting_currency,
            TenantFxRate.tenant_id == tenant_id,
        )
        .group_by(TenantFxRate.from_currency)
        .subquery("latest_fx_date")
    )
    fx = (
        select(TenantFxRate.from_currency, TenantFxRate.rate)
        .join(
            latest_date,
            and_(
                TenantFxRate.from_currency == latest_date.c.from_currency,
                TenantFxRate.effective_date == latest_date.c.max_date,
            ),
        )
        .where(
            TenantFxRate.to_currency == reporting_currency,
            TenantFxRate.tenant_id == tenant_id,
        )
    )
    result = await session.execute(fx)
    return {row.from_currency: Decimal(str(row.rate)) for row in result}


# ─── Minimum observations thresholds ─────────────────────────────────────────
#
# < MIN_OBS_VIABLE   → do not show vol metric at all; return None
# MIN_OBS_VIABLE … < MIN_OBS_FULL  → show with caveat (caller decides copy)
# ≥ MIN_OBS_FULL     → show clean 1-year realized vol
#
MIN_OBS_VIABLE = 90   # ~3 months of trading days
MIN_OBS_FULL   = 252  # 1 year of trading days


async def get_fx_vol_map(
    session: AsyncSession,
    reporting_currency: str,
    tenant_id: UUID,
    min_observations: int = MIN_OBS_VIABLE,
) -> dict[str, Decimal | None]:
    """Return from_currency -> annualised 1-year realised volatility.

    Computed as STDDEV_POP of daily log-returns * sqrt(252) over the trailing
    252 trading days.  Returns None for pairs with fewer than min_observations
    log-return observations — callers must fall back to a labelled stress scenario.

    Only ECB-sourced rows are used; BUDGET/MANUAL rates are point-in-time and
    produce meaningless vol estimates.
    """
    result = await session.execute(
        text("""
            WITH daily_rates AS (
                SELECT
                    from_currency,
                    effective_date,
                    rate,
                    LAG(rate) OVER (
                        PARTITION BY from_currency
                        ORDER BY effective_date
                    ) AS prev_rate
                FROM tenant_fx_rates
                WHERE to_currency   = :reporting_currency
                  AND tenant_id     = :tenant_id
                  AND source        = 'ECB'
                  AND deleted_at    IS NULL
                  AND effective_date >= CURRENT_DATE - INTERVAL '365 days'
            ),
            log_returns AS (
                SELECT
                    from_currency,
                    LN(
                        CAST(rate AS float8) / CAST(prev_rate AS float8)
                    ) AS log_return
                FROM daily_rates
                WHERE prev_rate IS NOT NULL
                  AND CAST(prev_rate AS float8) > 0
            ),
            vol_calc AS (
                SELECT
                    from_currency,
                    COUNT(*)                              AS n_obs,
                    STDDEV_POP(log_return) * SQRT(252)    AS annualised_vol
                FROM log_returns
                GROUP BY from_currency
            )
            SELECT from_currency, n_obs, annualised_vol
            FROM vol_calc
            WHERE n_obs >= :min_obs
        """).bindparams(
            bindparam("reporting_currency", value=reporting_currency),
            bindparam("tenant_id", value=tenant_id, type_=PGUUID(as_uuid=True)),
            bindparam("min_obs", value=min_observations),
        )
    )

    vol_map: dict[str, Decimal | None] = {}
    for row in result:
        if row.annualised_vol is not None:
            vol_map[row.from_currency] = Decimal(str(row.annualised_vol)).quantize(
                Decimal("0.0001")
            )
        else:
            vol_map[row.from_currency] = None
    return vol_map
