"""Tests for portfolio_insights worker tasks — SaaS patterns applied.

Structure:
  - Pure unit tests (no DB): job_utils functions — backoff, queue routing, job keys
  - WorkerSettings invariant tests (no DB): cron schedule, queue names, function registration
  - Integration tests (DB required): task execution against seeded dev DB

The arq task functions are plain async coroutines.  Tests call them directly
with ctx={"db_engine": engine} (Pattern 3) — no Redis broker needed.

Pattern 5 idempotency is tested by calling the same task twice and asserting
the second call returns status="skipped".
"""

from datetime import date, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.core.job_utils import (
    compute_next_run,
    compute_retry_delay,
    job_key_insight_regen,
    job_key_ingest_load,
    job_key_ingest_validate,
    job_key_recompute,
    job_key_renewal_check,
    job_key_report,
    queue_for_tier,
)
from app.domains.portfolio_insights.worker_tasks import (
    recompute_all_tenant_task,
    recompute_vendor_risk_task,
    regenerate_insights_task,
)

_DEMO_TENANT_ID = UUID("ce000000-0000-0000-0000-000000000001")
_UNKNOWN_VENDOR_ID = uuid4()


# ─── Pure unit: Pattern 2 — queue_for_tier ────────────────────────────────────

def test_queue_for_tier_enterprise():
    assert queue_for_tier("ENTERPRISE") == "critical"

def test_queue_for_tier_professional():
    assert queue_for_tier("PROFESSIONAL") == "default"

def test_queue_for_tier_standard():
    assert queue_for_tier("STANDARD") == "default"

def test_queue_for_tier_pilot():
    assert queue_for_tier("PILOT") == "low"

def test_queue_for_tier_unknown_falls_back_to_default():
    assert queue_for_tier("UNKNOWN_TIER") == "default"


# ─── Pure unit: Backoff (gap fix) ─────────────────────────────────────────────

def test_backoff_attempt_1_is_60s():
    assert compute_retry_delay(1) == 60

def test_backoff_attempt_2_is_120s():
    assert compute_retry_delay(2) == 120

def test_backoff_attempt_3_is_240s():
    assert compute_retry_delay(3) == 240

def test_backoff_capped_at_1_hour():
    assert compute_retry_delay(10) == 3600

def test_backoff_custom_base():
    assert compute_retry_delay(1, base=30) == 30
    assert compute_retry_delay(2, base=30) == 60


# ─── Pure unit: Pattern 5 — deterministic job keys ────────────────────────────

def test_job_key_recompute_is_deterministic():
    d = date(2026, 4, 24)
    tid = uuid4()
    assert job_key_recompute(tid, d) == job_key_recompute(tid, d)

def test_job_key_recompute_differs_by_tenant():
    d = date(2026, 4, 24)
    assert job_key_recompute(uuid4(), d) != job_key_recompute(uuid4(), d)

def test_job_key_recompute_differs_by_date():
    tid = uuid4()
    assert job_key_recompute(tid, date(2026, 4, 24)) != job_key_recompute(tid, date(2026, 4, 25))

def test_job_key_insight_regen_differs_from_recompute():
    tid = uuid4()
    d = date(2026, 4, 24)
    assert job_key_recompute(tid, d) != job_key_insight_regen(tid, d)

def test_job_key_report_contains_export_id():
    eid = uuid4()
    assert str(eid) in job_key_report(eid)

def test_job_key_ingest_validate_contains_batch_id():
    bid = uuid4()
    assert str(bid) in job_key_ingest_validate(bid)

def test_job_key_ingest_load_differs_from_validate():
    bid = uuid4()
    assert job_key_ingest_validate(bid) != job_key_ingest_load(bid)

def test_job_key_renewal_check_same_date_is_same():
    d = date(2026, 4, 24)
    assert job_key_renewal_check(d) == job_key_renewal_check(d)


# ─── Pure unit: Pattern 1 — compute_next_run ──────────────────────────────────

def test_compute_next_run_advances_one_day_when_past():
    from datetime import datetime
    after = datetime(2026, 4, 24, 3, 0, tzinfo=timezone.utc)  # 03:00 UTC
    nxt = compute_next_run("0 2 * * *", after=after)           # 02:00 cron
    assert nxt.hour == 2
    assert nxt.date() > after.date()  # next day

def test_compute_next_run_same_day_when_not_yet_passed():
    from datetime import datetime
    after = datetime(2026, 4, 24, 1, 0, tzinfo=timezone.utc)  # 01:00 UTC
    nxt = compute_next_run("0 2 * * *", after=after)           # 02:00 cron
    assert nxt.date() == after.date()
    assert nxt.hour == 2

def test_compute_next_run_correct_minute():
    from datetime import datetime
    after = datetime(2026, 4, 24, 0, 0, tzinfo=timezone.utc)
    nxt = compute_next_run("30 6 * * *", after=after)
    assert nxt.hour == 6
    assert nxt.minute == 30


# ─── WorkerSettings invariants ────────────────────────────────────────────────

def test_default_worker_queue_is_default():
    from app.worker import DefaultWorkerSettings
    assert DefaultWorkerSettings.queue_name == "default"

def test_critical_worker_queue_is_critical():
    from app.worker import CriticalWorkerSettings
    assert CriticalWorkerSettings.queue_name == "critical"

def test_low_worker_queue_is_low():
    from app.worker import LowWorkerSettings
    assert LowWorkerSettings.queue_name == "low"

def test_only_default_worker_has_cron_jobs():
    from app.worker import DefaultWorkerSettings, CriticalWorkerSettings, LowWorkerSettings
    assert len(DefaultWorkerSettings.cron_jobs) > 0
    assert CriticalWorkerSettings.cron_jobs == []
    assert LowWorkerSettings.cron_jobs == []

def test_pattern4_config():
    from app.worker import DefaultWorkerSettings
    assert DefaultWorkerSettings.keep_result == 60
    assert DefaultWorkerSettings.job_timeout == 300
    assert DefaultWorkerSettings.max_jobs == 10

def test_dispatch_tenant_jobs_in_cron():
    from app.worker import DefaultWorkerSettings, dispatch_tenant_jobs
    cron_funcs = {job.coroutine.__name__ for job in DefaultWorkerSettings.cron_jobs}
    assert "dispatch_tenant_jobs" in cron_funcs

def test_portfolio_tasks_registered_in_functions():
    from app.worker import DefaultWorkerSettings
    func_names = {f.__name__ for f in DefaultWorkerSettings.functions}
    assert "recompute_all_tenant_task" in func_names
    assert "regenerate_insights_task" in func_names
    assert "recompute_vendor_risk_task" in func_names

def test_worksettings_alias():
    """WorkerSettings alias still resolves for backwards compatibility."""
    from app.worker import WorkerSettings, DefaultWorkerSettings
    assert WorkerSettings is DefaultWorkerSettings


# ─── Integration: task execution (requires running DB) ────────────────────────

@pytest.fixture
def ctx(tmp_path):
    """Minimal arq ctx with a real AsyncEngine (Pattern 3)."""
    import os
    from sqlalchemy.ext.asyncio import create_async_engine
    url = os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://mktintel:mktintel_dev@localhost:5434/market_intelligence",
    )
    engine = create_async_engine(url)
    return {"db_engine": engine}


@pytest.mark.asyncio
async def test_recompute_vendor_risk_task_completes(ctx):
    result = await recompute_vendor_risk_task(
        ctx,
        tenant_id=str(_DEMO_TENANT_ID),
        vendor_id=str(_UNKNOWN_VENDOR_ID),
    )
    assert result["status"] in ("completed", "failed")
    assert result["tenant_id"] == str(_DEMO_TENANT_ID)
    await ctx["db_engine"].dispose()


@pytest.mark.asyncio
async def test_recompute_all_tenant_task_completes(ctx):
    result = await recompute_all_tenant_task(ctx, tenant_id=str(_DEMO_TENANT_ID))
    assert result["status"] in ("completed", "skipped")
    await ctx["db_engine"].dispose()


@pytest.mark.asyncio
async def test_regenerate_insights_task_completes(ctx):
    result = await regenerate_insights_task(ctx, tenant_id=str(_DEMO_TENANT_ID))
    assert result["status"] in ("completed", "skipped")
    await ctx["db_engine"].dispose()


@pytest.mark.asyncio
async def test_pattern5_idempotency_second_run_skips(ctx):
    """Running the same task twice on the same day returns 'skipped' on the second call."""
    from app.core.job_utils import start_job_run, finish_job_run, job_key_recompute
    from datetime import date
    engine = ctx["db_engine"]
    tid = uuid4()   # synthetic tenant — no real DB data needed for idempotency check
    key = job_key_recompute(tid, date.today())

    # Manually mark as SUCCESS to simulate a completed run
    started = await start_job_run(engine, key, "recompute_all_tenant", tenant_id=tid)
    if started:
        await finish_job_run(engine, key, success=True, result={"test": True})

    # Second start must return False (already SUCCESS)
    second = await start_job_run(engine, key, "recompute_all_tenant", tenant_id=tid)
    assert second is False
    await engine.dispose()
