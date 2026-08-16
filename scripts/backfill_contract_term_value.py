"""Backfill contracts.total_contract_value for GAP 4 (term value tracks duration).

One-off backfill of real tenant data — not wired into Alembic (DML on existing
production-shaped data doesn't belong in a schema migration) and not into
seed_test_data.py (this isn't test/demo data; it's a targeted fill of NULLs in
real contract rows). No APP_ENV guard, unlike seed_test_data.py — that script
wipes data and needs one; this script only fills NULLs and is meant to run
anywhere, including production.

Business rule (GAP 4): a contract with duration <=12 months should have
total_contract_value = annual_contract_value when the user hasn't entered a
separate figure. A contract with duration >12 months needs a genuinely separate,
independently negotiated figure that this script cannot safely guess.

For every contract with total_contract_value IS NULL:
  - duration <=12 months  -> would SET total_contract_value = annual_contract_value
  - duration >12 months   -> reported only, never written (needs manual entry)

Defaults to a dry-run report. Pass --apply to actually write.

Usage:
  Local:   uv run python scripts/backfill_contract_term_value.py            # dry run
  Local:   uv run python scripts/backfill_contract_term_value.py --apply    # write
  Railway: railway run python scripts/backfill_contract_term_value.py --apply
"""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# ── Path bootstrap (run from repo root or scripts/) ───────────────────────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.config import settings

APPLY = "--apply" in sys.argv


def _is_short_duration(contract_start_date: date, contract_end_date: date) -> bool:
    """Same duration rule as contracts/service.py::_is_short_duration."""
    return contract_start_date + relativedelta(months=12) >= contract_end_date


@dataclass
class _ContractRow:
    contract_id: str
    tenant_id: str
    contract_reference: str | None
    contract_start_date: date
    contract_end_date: date
    annual_contract_value: Decimal


async def main() -> None:
    print(f"\n{'=' * 60}")
    print(f"  Contract Term Value Backfill  —  {'APPLY' if APPLY else 'DRY RUN'}")
    print(f"{'=' * 60}\n")

    engine = create_async_engine(settings.async_database_url, pool_size=2, max_overflow=2)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        result = await session.execute(
            text(
                "SELECT tenant_id FROM tenants "
                "WHERE deleted_at IS NULL AND onboarding_status = 'ACTIVE'"
            )
        )
        tenant_ids = [str(r[0]) for r in result.fetchall()]

    if not tenant_ids:
        print("  No active tenants found. Exiting.")
        await engine.dispose()
        return

    to_backfill: list[_ContractRow] = []
    needs_manual_entry: list[_ContractRow] = []

    for tenant_id in tenant_ids:
        async with session_factory() as session:
            await session.execute(text(f"SET LOCAL app.current_tenant_id = '{tenant_id}'"))
            result = await session.execute(
                text("""
                    SELECT contract_id, tenant_id, contract_reference,
                           contract_start_date, contract_end_date, annual_contract_value
                    FROM contracts
                    WHERE tenant_id = CAST(:tid AS uuid)
                      AND deleted_at IS NULL
                      AND total_contract_value IS NULL
                """).bindparams(tid=tenant_id)
            )
            for r in result.mappings():
                row = _ContractRow(
                    contract_id=str(r["contract_id"]),
                    tenant_id=str(r["tenant_id"]),
                    contract_reference=r["contract_reference"],
                    contract_start_date=r["contract_start_date"],
                    contract_end_date=r["contract_end_date"],
                    annual_contract_value=r["annual_contract_value"],
                )
                if _is_short_duration(row.contract_start_date, row.contract_end_date):
                    to_backfill.append(row)
                else:
                    needs_manual_entry.append(row)

    print(f"  Contracts <=12mo with NULL total_contract_value: {len(to_backfill)}")
    for row in to_backfill[:20]:
        print(
            f"    - {row.contract_id}  ({row.contract_reference or 'no reference'})  "
            f"-> would set total_contract_value = {row.annual_contract_value}"
        )
    if len(to_backfill) > 20:
        print(f"    ... and {len(to_backfill) - 20} more")

    print(
        f"\n  Contracts >12mo with NULL total_contract_value "
        f"(cannot be guessed — needs manual entry): {len(needs_manual_entry)}"
    )
    for row in needs_manual_entry:
        print(
            f"    - {row.contract_id}  ({row.contract_reference or 'no reference'})  "
            f"{row.contract_start_date} -> {row.contract_end_date}, "
            f"annual_contract_value={row.annual_contract_value}"
        )

    if not APPLY:
        print(
            f"\n  Dry run only — no rows written. Re-run with --apply to write "
            f"the {len(to_backfill)} <=12mo backfills."
        )
        await engine.dispose()
        return

    print(f"\n  Applying backfill to {len(to_backfill)} contracts...")
    written = 0
    for row in to_backfill:
        async with session_factory() as session:
            await session.execute(text(f"SET LOCAL app.current_tenant_id = '{row.tenant_id}'"))
            await session.execute(
                text("""
                    UPDATE contracts
                    SET total_contract_value = annual_contract_value
                    WHERE contract_id = CAST(:cid AS uuid)
                      AND total_contract_value IS NULL
                """).bindparams(cid=row.contract_id)
            )
            await session.commit()
        written += 1

    await engine.dispose()

    print(f"\n{'=' * 60}")
    print(f"  Done. Backfilled {written} contracts.")
    print(
        f"  {len(needs_manual_entry)} contracts >12mo still need manual "
        f"total_contract_value entry."
    )
    print(f"{'=' * 60}\n")


if __name__ == "__main__":
    asyncio.run(main())
