"""Shared job infrastructure utilities for arq background workers.

Covers all six Design Patterns for arq at 1000+ Tenants:
  Pattern 2 — queue_for_tier(): priority queue routing
  Pattern 4 — compute_retry_delay(): exponential backoff (gap fix)
  Pattern 5 — job_key_*(): deterministic dedup keys + JobRun write helpers
  Pattern 6 — query helpers for the admin observability endpoint (gap fix)
  Extra     — compute_next_run(): cron scheduling for Pattern 1 dispatcher
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker


def _make_session(engine: AsyncEngine) -> AsyncSession:
    """Create a session with expire_on_commit=False — matches the main app's
    async_session_factory (database.py). Bare AsyncSession(engine) defaults to
    expire_on_commit=True which causes MissingGreenlet after any commit."""
    return async_sessionmaker(engine, expire_on_commit=False)()


# ─── Pattern 2: Priority queue routing ────────────────────────────────────────

_TIER_QUEUE: dict[str, str] = {
    "ENTERPRISE": "critical",
    "PROFESSIONAL": "default",
    "STANDARD": "default",
    "PILOT": "low",
}


def queue_for_tier(subscription_tier: str) -> str:
    """Map a tenant subscription tier to the correct arq queue name."""
    return _TIER_QUEUE.get(subscription_tier, "default")


async def get_tenant_queue(engine: AsyncEngine, tenant_id: UUID) -> str:
    """Lookup a tenant's priority queue from the DB."""
    async with _make_session(engine) as session:
        row = await session.execute(
            text(
                "SELECT subscription_tier FROM tenants "
                "WHERE tenant_id = CAST(:tid AS uuid) AND deleted_at IS NULL"
            ).bindparams(tid=str(tenant_id))
        )
        tier = row.scalar_one_or_none()
        return queue_for_tier(str(tier)) if tier else "default"


# ─── Exponential backoff (gap fix) ────────────────────────────────────────────

def compute_retry_delay(attempt: int, base: int = 60, cap: int = 3600) -> int:
    """Exponential backoff capped at 1 hour.

    attempt=1 → 60 s, attempt=2 → 120 s, attempt=3 → 240 s, attempt≥7 → 3600 s
    Pass the result as _defer_by= when re-enqueuing via ctx["redis"].enqueue_job().
    """
    return min(base * (2 ** (attempt - 1)), cap)


# ─── Pattern 1: Cron expression parser ────────────────────────────────────────

def compute_next_run(cron_expression: str, after: datetime | None = None) -> datetime:
    """Next UTC run time from a simplified "MINUTE HOUR * * *" cron expression.

    Sufficient for all daily SaaS nightly jobs.
    Example: "0 2 * * *" → daily at 02:00 UTC.
    """
    if after is None:
        after = datetime.now(timezone.utc)
    parts = cron_expression.strip().split()
    minute, hour = int(parts[0]), int(parts[1])
    candidate = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= after:
        candidate += timedelta(days=1)
    return candidate


# ─── Pattern 5: Deterministic job keys ────────────────────────────────────────

def _today() -> date:
    return datetime.now(timezone.utc).date()


def job_key_recompute(tenant_id: UUID, run_date: date | None = None) -> str:
    return f"recompute:{tenant_id}:{run_date or _today()}"


def job_key_insight_regen(tenant_id: UUID, run_date: date | None = None) -> str:
    return f"insight_regen:{tenant_id}:{run_date or _today()}"


def job_key_renewal_check(run_date: date | None = None) -> str:
    return f"renewal_check:{run_date or _today()}"


def job_key_renewal_check_tenant(tenant_id: UUID, run_date: date | None = None) -> str:
    return f"renewal_check_tenant:{tenant_id}:{run_date or _today()}"


def job_key_usage_decline(run_date: date | None = None) -> str:
    return f"usage_decline:{run_date or _today()}"


def job_key_usage_decline_tenant(tenant_id: UUID, run_date: date | None = None) -> str:
    return f"usage_decline_tenant:{tenant_id}:{run_date or _today()}"


def job_key_contract_status(run_date: date | None = None) -> str:
    return f"contract_status:{run_date or _today()}"


def job_key_report(export_id: UUID | str) -> str:
    return f"report:{export_id}"


def job_key_ingest_validate(batch_id: UUID | str) -> str:
    return f"ingest_validate:{batch_id}"


def job_key_ingest_load(batch_id: UUID | str) -> str:
    return f"ingest_load:{batch_id}"


def job_key_overlap_recompute(tenant_id: UUID, run_date: date | None = None) -> str:
    return f"overlap_recompute:{tenant_id}:{run_date or _today()}"


def job_key_fx_ingestion(run_date: date | None = None) -> str:
    return f"fx_ingestion:{run_date or _today()}"


# ─── Pattern 5 + 6: JobRun write helpers ──────────────────────────────────────

async def start_job_run(
    engine: AsyncEngine,
    job_key: str,
    task_name: str,
    tenant_id: UUID | None = None,
    attempt: int = 1,
) -> bool:
    """Insert a RUNNING job_run row and return True, or return False if the
    job already completed successfully (idempotency guard).

    Concurrent duplicate starts are safe: the second caller finds status=RUNNING
    on the existing row and proceeds — only SUCCESS blocks re-execution.
    """
    async with _make_session(engine) as session:
        already_ok = await session.scalar(
            text(
                "SELECT 1 FROM job_runs "
                "WHERE job_key = :key AND status = 'SUCCESS' LIMIT 1"
            ).bindparams(key=job_key)
        )
        if already_ok:
            return False

        await session.execute(
            text("""
                INSERT INTO job_runs
                    (job_key, task_name, tenant_id, status, attempt, started_at, created_at)
                VALUES
                    (:key, :task, CAST(:tid AS uuid), 'RUNNING', :attempt, NOW(), NOW())
            """).bindparams(
                key=job_key,
                task=task_name,
                tid=str(tenant_id) if tenant_id else None,
                attempt=attempt,
            )
        )
        await session.commit()
        return True


async def finish_job_run(
    engine: AsyncEngine,
    job_key: str,
    success: bool,
    result: dict[str, Any] | None = None,
    error_msg: str | None = None,
) -> None:
    """Update the RUNNING job_run row to SUCCESS or ERROR with outcome data."""
    status = "SUCCESS" if success else "ERROR"
    result_json = json.dumps(result) if result else None
    async with _make_session(engine) as session:
        await session.execute(
            text("""
                UPDATE job_runs
                SET status        = :status,
                    finished_at   = NOW(),
                    result_summary = CAST(:result AS jsonb),
                    error_msg     = :error_msg
                WHERE job_key = :key AND status = 'RUNNING'
            """).bindparams(
                status=status,
                result=result_json,
                error_msg=error_msg,
                key=job_key,
            )
        )
        await session.commit()


# ─── Pattern 6: Observability query helpers ────────────────────────────────────

async def get_job_runs_for_tenant(
    engine: AsyncEngine,
    tenant_id: UUID,
    limit: int = 50,
) -> list[dict]:
    """Return recent job runs for a tenant — used by the admin observability endpoint."""
    async with _make_session(engine) as session:
        rows = await session.execute(
            text("""
                SELECT run_id, job_key, task_name, status, attempt,
                       started_at, finished_at, error_msg, result_summary
                FROM job_runs
                WHERE tenant_id = CAST(:tid AS uuid)
                ORDER BY started_at DESC
                LIMIT :limit
            """).bindparams(tid=str(tenant_id), limit=limit)
        )
        return [dict(r._mapping) for r in rows.all()]


async def get_all_active_tenant_ids(engine: AsyncEngine) -> list[UUID]:
    """Fetch all ACTIVE non-deleted tenant IDs — used by nightly dispatchers."""
    async with _make_session(engine) as session:
        result = await session.execute(
            text(
                "SELECT tenant_id FROM tenants "
                "WHERE deleted_at IS NULL AND onboarding_status = 'ACTIVE'"
            )
        )
        return [UUID(str(row[0])) for row in result.all()]
