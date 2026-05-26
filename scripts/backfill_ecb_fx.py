"""ECB FX rate historical backfill.

Fetches up to BACKFILL_DAYS of ECB daily reference rates in a single HTTP
request and inserts them for every active tenant.  Fully idempotent — safe
to run multiple times; existing rows are skipped.

Usage:
  Local:   uv run python scripts/backfill_ecb_fx.py
  Railway: railway run python scripts/backfill_ecb_fx.py

Environment variables (all resolved via app.core.config.settings):
  DATABASE_URL   — required (standard; Railway injects automatically)
  BACKFILL_DAYS  — optional, default 504 (≈ 2 years of trading days)
                   Use 90 for the minimum viable vol window,
                   252 for 1-year production quality,
                   504 for full 2-year retention window.
"""

from __future__ import annotations

import asyncio
import csv
import io
import os
import sys
from datetime import date
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# ── Path bootstrap (run from repo root or scripts/) ───────────────────────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.config import settings
from app.shared.fx_ingestion import (
    FX_RETENTION_DAYS,
    _ECB_BASE,
    _FETCH_CURRENCIES,
    compute_cross_rates,
    insert_daily_fx_rows,
)

BACKFILL_DAYS = int(os.getenv("BACKFILL_DAYS", "504"))


# ─── Backfill-specific ECB fetch (multi-date) ─────────────────────────────────

async def fetch_ecb_history(days: int) -> dict[date, dict[str, Decimal]]:
    """Return {effective_date: {currency: units_per_EUR}} for the last `days` observations.

    Single HTTP request — ECB returns one CSV row per (currency, date) pair.
    Dates with no observations (weekends, ECB holidays) are simply absent.
    """
    ccy = [c for c in _FETCH_CURRENCIES if c != "EUR"]
    key = "+".join(ccy)
    url = f"{_ECB_BASE}/D.{key}.EUR.SP00.A"

    print(f"  Fetching {days} days of ECB history for {len(ccy)} currencies …")
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.get(
                url,
                params={"format": "csvdata", "lastNObservations": str(days)},
            )
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        print(f"  ERROR: ECB request failed — {exc}")
        sys.exit(1)

    result: dict[date, dict[str, Decimal]] = {}
    try:
        reader = csv.DictReader(io.StringIO(resp.text))
        for row in reader:
            currency = (row.get("CURRENCY") or "").strip()
            time_period = (row.get("TIME_PERIOD") or "").strip()
            obs_value = (row.get("OBS_VALUE") or "").strip()
            if not currency or not time_period or not obs_value:
                continue
            try:
                d = date.fromisoformat(time_period)
                rate = Decimal(obs_value)
                result.setdefault(d, {})[currency] = rate
            except (ValueError, InvalidOperation):
                continue
    except Exception as exc:
        print(f"  ERROR: ECB CSV parse failed — {exc}")
        sys.exit(1)

    print(f"  Received rates for {len(result)} trading days.")
    return result


# ─── Main ─────────────────────────────────────────────────────────────────────

async def main() -> None:
    print(f"\n{'='*60}")
    print(f"  ECB FX Backfill  —  {BACKFILL_DAYS} days")
    print(f"{'='*60}\n")

    # ── Engine (no pool needed for a one-shot script) ─────────────────────────
    engine = create_async_engine(settings.async_database_url, pool_size=2, max_overflow=2)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    # ── Fetch all history up front (one HTTP call) ────────────────────────────
    history = await fetch_ecb_history(BACKFILL_DAYS)
    if not history:
        print("  No data returned from ECB. Exiting.")
        await engine.dispose()
        return

    sorted_dates = sorted(history.keys())
    print(f"  Date range: {sorted_dates[0]}  →  {sorted_dates[-1]}\n")

    # ── Resolve all active tenants + their reporting_currency (no RLS) ────────
    # Mirrors get_all_active_tenant_ids() — same filter used by the daily cron.
    async with session_factory() as session:
        rows = await session.execute(
            text(
                "SELECT tenant_id, reporting_currency FROM tenants "
                "WHERE deleted_at IS NULL AND onboarding_status = 'ACTIVE'"
            )
        )
        tenants: list[tuple] = rows.fetchall()

    if not tenants:
        print("  No active tenants found. Exiting.")
        await engine.dispose()
        return

    print(f"  Tenants to backfill: {len(tenants)}")
    for tid, ccy in tenants:
        print(f"    • {tid}  reporting_currency={ccy}")
    print()

    # ── Backfill: per-tenant, per-date ────────────────────────────────────────
    grand_total = 0

    for tenant_id, reporting_currency in tenants:
        print(f"  [{reporting_currency}] tenant {tenant_id}")
        tenant_total = 0

        for effective_date in sorted_dates:
            eur_rates = history[effective_date]
            cross_rates = compute_cross_rates(eur_rates, reporting_currency)
            if not cross_rates:
                continue

            async with session_factory() as session:
                await session.execute(
                    text(f"SET LOCAL app.current_tenant_id = '{tenant_id}'")
                )
                n = await insert_daily_fx_rows(
                    session, tenant_id, cross_rates, reporting_currency, effective_date,
                )
                await session.commit()
            tenant_total += n

        print(f"    inserted {tenant_total} rows")
        grand_total += tenant_total

    await engine.dispose()

    print(f"\n{'='*60}")
    print(f"  Done.  Total rows inserted: {grand_total}")
    print(f"  Skipped (already existed): rows where ECB data was already present.")
    print(f"  Run `uv run honcho start` — the daily cron will maintain it from here.")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    asyncio.run(main())
