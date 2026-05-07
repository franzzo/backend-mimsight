"""Shared FX rate utility.

Single authoritative implementation of get_fx_rate_map, used by every domain
that needs to normalise monetary values to the tenant's reporting currency.
Centralised here because TenantFxRate belongs to the costs domain, and having
this utility in any single application domain would create hidden cross-domain
dependencies for all other consumers.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, select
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
