"""ECB FX rate daily ingestion.

Fetches EUR-based reference rates from the European Central Bank's Statistics
Data Warehouse and fans out daily rows to every active tenant.

Architecture:
  - One HTTP request to ECB per run (global, not per-tenant).
  - Cross-rates for any reporting_currency are derived from EUR-based rates.
  - Fan-out: one INSERT batch per active tenant.
  - Retention: rows older than FX_RETENTION_DAYS are soft-deleted.

Rate direction stored in tenant_fx_rates:
  from_currency → to_currency  at  rate
  e.g.  GBP → USD  at  1.2866  means "1 GBP = 1.2866 USD"

ECB provides "units of X per 1 EUR" (EUR is always the denominator).
Cross-rate formula:
  X → reporting_currency  =  eur_rates[reporting_currency] / eur_rates[X]
  EUR → reporting_currency =  eur_rates[reporting_currency]   (direct)
  X → EUR                  =  1 / eur_rates[X]
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, timezone, datetime
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger

logger = get_logger(__name__)

# ─── Constants ────────────────────────────────────────────────────────────────

_ECB_BASE = "https://data-api.ecb.europa.eu/service/data/EXR"

# Broad set of commodity-trading-relevant currencies.
# ECB covers all of these in its daily reference rate publication.
_FETCH_CURRENCIES: list[str] = [
    "USD", "GBP", "JPY", "SGD", "CHF", "CAD", "AUD", "HKD",
    "NOK", "SEK", "DKK", "NZD", "CNY", "KRW", "INR", "BRL",
    "MXN", "ZAR", "TRY", "PLN",
]

# Rolling retention window.  504 trading days ≈ 2 years.
FX_RETENTION_DAYS = 504


# ─── ECB fetch ────────────────────────────────────────────────────────────────

async def fetch_ecb_eur_rates(
    currencies: list[str] | None = None,
) -> dict[str, Decimal]:
    """Return {currency_code: units_per_EUR} from ECB's daily reference rates.

    OBS_VALUE for USD = 1.0875 means 1 EUR = 1.0875 USD.
    EUR itself is excluded — ECB does not publish EUR/EUR.
    Returns an empty dict on network or parse failure (caller logs + skips).
    """
    ccy = [c for c in (currencies or _FETCH_CURRENCIES) if c != "EUR"]
    key = "+".join(ccy)
    url = f"{_ECB_BASE}/D.{key}.EUR.SP00.A"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                url,
                params={"format": "csvdata", "lastNObservations": "1"},
            )
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        logger.error("ECB fetch failed: %s", exc)
        return {}

    rates: dict[str, Decimal] = {}
    try:
        reader = csv.DictReader(io.StringIO(resp.text))
        for row in reader:
            currency = (row.get("CURRENCY") or "").strip()
            obs_value = (row.get("OBS_VALUE") or "").strip()
            if not currency or not obs_value:
                continue
            try:
                rates[currency] = Decimal(obs_value)
            except InvalidOperation:
                logger.warning("ECB: unparseable rate for %s: %r", currency, obs_value)
    except Exception as exc:
        logger.error("ECB CSV parse failed: %s", exc)
        return {}

    logger.info("ECB fetch: received %d rates", len(rates))
    return rates


# ─── Cross-rate computation ───────────────────────────────────────────────────

def compute_cross_rates(
    eur_rates: dict[str, Decimal],
    to_currency: str,
) -> dict[str, Decimal]:
    """Derive {from_currency: rate} where rate = units of to_currency per 1 from_currency.

    Uses EUR-based rates as the common numeraire:
      X → USD  =  eur_rates["USD"] / eur_rates["X"]
      X → EUR  =  1 / eur_rates["X"]
      EUR → X  =  eur_rates["X"]         (already ECB's native direction)
    """
    result: dict[str, Decimal] = {}

    if to_currency == "EUR":
        # Every non-EUR currency can be expressed as X → EUR
        for ccy, eur_rate in eur_rates.items():
            if eur_rate > 0:
                result[ccy] = (Decimal("1") / eur_rate).quantize(Decimal("0.000001"))
        # EUR itself doesn't need a row (same-currency — get_fx_rate_map handles it)
        return result

    # to_currency is non-EUR: need ECB's rate for the reporting currency itself
    to_eur_rate = eur_rates.get(to_currency)
    if to_eur_rate is None or to_eur_rate == 0:
        logger.warning(
            "ECB: no EUR-based rate for reporting_currency=%s, skipping cross-rate computation",
            to_currency,
        )
        return {}

    # EUR → reporting_currency directly
    result["EUR"] = to_eur_rate.quantize(Decimal("0.000001"))

    # Every other currency X → reporting_currency via EUR
    for ccy, x_eur_rate in eur_rates.items():
        if ccy == to_currency:
            continue  # same currency — no row needed
        if x_eur_rate > 0:
            cross = (to_eur_rate / x_eur_rate).quantize(Decimal("0.000001"))
            result[ccy] = cross

    return result


# ─── DB writer ────────────────────────────────────────────────────────────────

async def insert_daily_fx_rows(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    rates: dict[str, Decimal],
    to_currency: str,
    effective_date: date,
) -> int:
    """Insert ECB-sourced FX rows for one tenant, skipping pairs already present.

    Idempotent: checks for an existing ECB row for the same
    (tenant_id, from_currency, to_currency, effective_date) before inserting.
    Returns the number of rows inserted.
    """
    inserted = 0
    for from_currency, rate in rates.items():
        existing = await session.scalar(
            text("""
                SELECT 1 FROM tenant_fx_rates
                WHERE tenant_id = :tenant_id
                  AND from_currency = :from_currency
                  AND to_currency   = :to_currency
                  AND effective_date = :effective_date
                  AND source = 'ECB'
                  AND deleted_at IS NULL
                LIMIT 1
            """).bindparams(
                bindparam("tenant_id", value=tenant_id, type_=PGUUID(as_uuid=True)),
                bindparam("from_currency", value=from_currency),
                bindparam("to_currency", value=to_currency),
                bindparam("effective_date", value=effective_date),
            )
        )
        if existing:
            continue

        await session.execute(
            text("""
                INSERT INTO tenant_fx_rates
                    (fx_rate_id, tenant_id, from_currency, to_currency,
                     rate, effective_date, source, is_locked, created_at)
                VALUES
                    (:fx_rate_id, :tenant_id, :from_currency, :to_currency,
                     :rate, :effective_date, 'ECB', false, NOW())
            """).bindparams(
                bindparam("fx_rate_id", value=uuid.uuid4(), type_=PGUUID(as_uuid=True)),
                bindparam("tenant_id", value=tenant_id, type_=PGUUID(as_uuid=True)),
                bindparam("from_currency", value=from_currency),
                bindparam("to_currency", value=to_currency),
                bindparam("rate", value=rate),
                bindparam("effective_date", value=effective_date),
            )
        )
        inserted += 1

    return inserted


async def purge_old_fx_rows(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    retention_days: int = FX_RETENTION_DAYS,
) -> int:
    """Soft-delete ECB rows older than retention_days for one tenant.

    Only ECB-sourced rows are purged — BUDGET/MANUAL/BLOOMBERG rows are
    tenant-owned and must never be auto-deleted.
    Returns the number of rows soft-deleted.
    """
    result = await session.execute(
        text("""
            UPDATE tenant_fx_rates
            SET deleted_at = NOW()
            WHERE tenant_id = :tenant_id
              AND source = 'ECB'
              AND effective_date < CURRENT_DATE - :retention_days * INTERVAL '1 day'
              AND deleted_at IS NULL
        """).bindparams(
            bindparam("tenant_id", value=tenant_id, type_=PGUUID(as_uuid=True)),
            bindparam("retention_days", value=retention_days),
        )
    )
    return result.rowcount
