"""Phase 4 integration tests: async background job architecture.

Covers:
  - get_current_alembic_revision helper
  - upload_and_validate sync/async branching
  - run_ingestion_validation: status transitions, completed_at, sanitised errors
  - run_ingestion_load: started_at, skipped_rows accumulation
  - BatchStatusRead schema reads skipped_rows from model attribute
"""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.ingestion.schemas import BatchStatusRead
from app.domains.ingestion.service import get_current_alembic_revision
from app.shared.enums import IngestionBatchStatus, IngestionMode, TemplateType
from app.worker import run_ingestion_load, run_ingestion_validation

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
BATCH_ID = uuid.UUID(int=3)


# ─── Helpers ──────────────────────────────────────────────────────────────────


def _make_current_user():
    from app.core.security import CurrentUser
    return CurrentUser(
        user_id=USER_ID,
        tenant_id=TENANT_ID,
        role_name="PROCUREMENT_MANAGER",
        email="test@test.com",
    )


def _make_mock_batch(
    *,
    status: IngestionBatchStatus = IngestionBatchStatus.UPLOADED,
    total_rows: int = 10,
    template_type: TemplateType = TemplateType.SUBSCRIPTIONS,
    validated_data: list | None = None,
) -> MagicMock:
    batch = MagicMock()
    batch.batch_id = BATCH_ID
    batch.tenant_id = TENANT_ID
    batch.template_type = template_type
    batch.status = status
    batch.total_rows = total_rows
    batch.successful_rows = 0
    batch.failed_rows = 0
    batch.skipped_rows = 0
    batch.validated_data = validated_data if validated_data is not None else []
    batch.duplicate_data = None
    batch.job_progress_row = None
    batch.schema_version = "test-rev"
    batch.ingestion_mode = IngestionMode.APPEND
    batch.started_at = None
    batch.completed_at = None
    batch.job_error = None
    return batch


def _make_session_ctx(mock_session: AsyncMock) -> MagicMock:
    """Return a context-manager mock that yields mock_session."""
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=mock_session)
    ctx.__aexit__ = AsyncMock(return_value=False)
    return ctx


# ─── get_current_alembic_revision ────────────────────────────────────────────


async def test_get_current_alembic_revision_returns_version():
    """Helper returns the version_num string from alembic_version table."""
    session = AsyncMock()
    result = MagicMock()
    result.fetchone.return_value = ("d98f7271d0cc",)
    session.execute.return_value = result

    revision = await get_current_alembic_revision(session)

    assert revision == "d98f7271d0cc"


async def test_get_current_alembic_revision_returns_unknown_when_no_row():
    """Helper returns 'unknown' when alembic_version table is empty."""
    session = AsyncMock()
    result = MagicMock()
    result.fetchone.return_value = None
    session.execute.return_value = result

    revision = await get_current_alembic_revision(session)

    assert revision == "unknown"


# ─── upload_and_validate: sync / async branching ─────────────────────────────


@patch("app.domains.ingestion.service._enqueue_arq_job", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.get_current_alembic_revision", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.validate_subscription_rows", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.repo")
@patch("app.domains.ingestion.service.validate_headers", return_value=[])
@patch("app.domains.ingestion.service.get_required_columns", return_value=[])
@patch("app.domains.ingestion.service.get_template_headers", return_value=["vendor_name"])
@patch("app.domains.ingestion.service.parse_upload_bytes")
@patch("app.domains.ingestion.service.ASYNC_THRESHOLD_ROWS", 5)
async def test_upload_sync_path_sets_validated_status(
    mock_parse,
    mock_headers,
    mock_required,
    mock_validate_headers,
    mock_repo,
    mock_validator,
    mock_audit,
    mock_revision,
    mock_enqueue,
):
    """Files with rows <= threshold are validated inline and return VALIDATED."""
    # 3 rows < threshold of 5 → sync path
    raw_rows = [{"vendor_name": f"V{i}", "row_number": i} for i in range(1, 4)]
    mock_parse.return_value = (raw_rows, "abc123hash")
    mock_revision.return_value = "test-rev"

    mock_batch = _make_mock_batch(total_rows=3)
    mock_repo.create_batch = AsyncMock(return_value=mock_batch)
    mock_validator.return_value = ([], [])  # no validated rows, no errors

    session = AsyncMock()
    session.flush = AsyncMock()

    from app.domains.ingestion.service import upload_and_validate
    result = await upload_and_validate(
        session,
        file_content=b"fake,content",
        file_name="test.csv",
        template_type=TemplateType.SUBSCRIPTIONS,
        ingestion_mode=IngestionMode.APPEND,
        current_user=_make_current_user(),
    )

    # Sync path: status must be VALIDATED (or FAILED), never UPLOADED
    assert result.status in (IngestionBatchStatus.VALIDATED, IngestionBatchStatus.FAILED)
    # completed_at must be set (Fix 1)
    assert result.completed_at is not None
    # No arq job should have been enqueued
    mock_enqueue.assert_not_called()


@patch("app.domains.ingestion.service._enqueue_arq_job", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.get_current_alembic_revision", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.repo")
@patch("app.domains.ingestion.service.validate_headers", return_value=[])
@patch("app.domains.ingestion.service.get_required_columns", return_value=[])
@patch("app.domains.ingestion.service.get_template_headers", return_value=["vendor_name"])
@patch("app.domains.ingestion.service.parse_upload_bytes")
@patch("app.domains.ingestion.service.ASYNC_THRESHOLD_ROWS", 5)
async def test_upload_async_path_returns_uploaded_and_enqueues_job(
    mock_parse,
    mock_headers,
    mock_required,
    mock_validate_headers,
    mock_repo,
    mock_audit,
    mock_revision,
    mock_enqueue,
):
    """Files with rows > threshold return UPLOADED immediately and enqueue a job."""
    # 10 rows > threshold of 5 → async path
    raw_rows = [{"vendor_name": f"V{i}", "row_number": i} for i in range(1, 11)]
    mock_parse.return_value = (raw_rows, "abc123hash")
    mock_revision.return_value = "test-schema-rev"

    mock_batch = _make_mock_batch(total_rows=10)
    mock_batch.status = IngestionBatchStatus.UPLOADED
    mock_repo.create_batch = AsyncMock(return_value=mock_batch)

    session = AsyncMock()
    session.flush = AsyncMock()

    from app.domains.ingestion.service import upload_and_validate
    result = await upload_and_validate(
        session,
        file_content=b"fake,content",
        file_name="test.csv",
        template_type=TemplateType.SUBSCRIPTIONS,
        ingestion_mode=IngestionMode.APPEND,
        current_user=_make_current_user(),
    )

    # Async path: status stays UPLOADED on return
    assert result.status == IngestionBatchStatus.UPLOADED
    # schema_version stored (for drift detection)
    assert result.schema_version == "test-schema-rev"
    # job_queued_at set
    assert result.job_queued_at is not None
    # Arq job enqueued exactly once
    mock_enqueue.assert_called_once_with("run_ingestion_validation", str(BATCH_ID))


# ─── run_ingestion_validation ────────────────────────────────────────────────


@patch("app.worker._get_batch_tenant_id", new_callable=AsyncMock)
@patch("app.worker.async_session_factory")
@patch("app.domains.ingestion.validators.validate_subscription_rows", new_callable=AsyncMock)
async def test_run_ingestion_validation_sets_completed_at_on_validated(
    mock_validator,
    mock_factory,
    mock_get_tenant,
):
    """completed_at is set when validation succeeds (Fix 1)."""
    mock_session = AsyncMock()
    mock_factory.return_value = _make_session_ctx(mock_session)
    mock_get_tenant.return_value = TENANT_ID

    mock_batch = _make_mock_batch(
        status=IngestionBatchStatus.UPLOADED,
        validated_data=[{"row_number": 1, "vendor_name": "Acme"}],
    )
    mock_session.get.return_value = mock_batch
    # All rows valid → VALIDATED
    mock_validator.return_value = ([MagicMock()], [])

    await run_ingestion_validation({}, str(BATCH_ID))

    assert mock_batch.status == IngestionBatchStatus.VALIDATED
    assert mock_batch.completed_at is not None, "completed_at must be set on VALIDATED (Fix 1)"


@patch("app.worker._get_batch_tenant_id", new_callable=AsyncMock)
@patch("app.worker.async_session_factory")
@patch("app.domains.ingestion.validators.validate_subscription_rows", new_callable=AsyncMock)
async def test_run_ingestion_validation_sets_completed_at_on_failed(
    mock_validator,
    mock_factory,
    mock_get_tenant,
):
    """completed_at is set when >50% of rows fail (batch status → FAILED)."""
    mock_session = AsyncMock()
    mock_factory.return_value = _make_session_ctx(mock_session)
    mock_get_tenant.return_value = TENANT_ID

    # 1 raw row; validator returns 0 valid + 1 error → >50% fail → FAILED
    mock_batch = _make_mock_batch(
        status=IngestionBatchStatus.UPLOADED,
        validated_data=[{"row_number": 1, "vendor_name": "Acme"}],
    )
    mock_session.get.return_value = mock_batch
    mock_validator.return_value = ([], [{"row_number": 1, "field_name": "vendor_name"}])

    await run_ingestion_validation({}, str(BATCH_ID))

    assert mock_batch.status == IngestionBatchStatus.FAILED
    assert mock_batch.completed_at is not None


@patch("app.worker._get_batch_tenant_id", new_callable=AsyncMock)
@patch("app.worker.async_session_factory")
@patch("app.domains.ingestion.validators.validate_subscription_rows", new_callable=AsyncMock)
async def test_run_ingestion_validation_sanitizes_job_error_on_exception(
    mock_validator,
    mock_factory,
    mock_get_tenant,
):
    """job_error stores class name only — never raw stack traces (security requirement)."""
    # Primary session raises from the validator
    mock_session = AsyncMock()
    mock_factory.return_value = _make_session_ctx(mock_session)
    mock_get_tenant.return_value = TENANT_ID

    mock_batch = _make_mock_batch(
        status=IngestionBatchStatus.UPLOADED,
        validated_data=[{"row_number": 1}],
    )
    mock_session.get.return_value = mock_batch

    # Validator raises unexpectedly
    mock_validator.side_effect = RuntimeError("Internal DB error with sensitive details")

    # Error-recovery session (second call to async_session_factory)
    err_batch = _make_mock_batch()
    err_session = AsyncMock()
    err_ctx = _make_session_ctx(err_session)
    err_session.get.return_value = err_batch

    mock_factory.side_effect = [
        _make_session_ctx(mock_session),
        err_ctx,
    ]

    await run_ingestion_validation({}, str(BATCH_ID))

    # job_error must contain only the exception class name, not the message
    assert err_batch.job_error is not None
    assert "RuntimeError" in err_batch.job_error
    assert "sensitive details" not in err_batch.job_error
    assert err_batch.status == IngestionBatchStatus.FAILED


# ─── run_ingestion_load ──────────────────────────────────────────────────────


def _full_sub_row(row_number: int) -> dict:
    """Return a fully-populated subscription row dict (matches ValidatedSubscriptionRow fields)."""
    return {
        "row_number": row_number,
        "vendor_name": "Acme",
        "vendor_id": str(uuid.UUID(int=3)),
        "product_name": "TestProduct",
        "product_id": str(uuid.UUID(int=4)),
        "business_unit_name": "Trading",
        "business_unit_id": str(uuid.UUID(int=5)),
        "contract_start_date": "2025-01-01",
        "contract_end_date": "2025-12-31",
        "annual_cost": str(Decimal("12000.00")),
        "currency_code": "USD",
        "licensed_seats": None,
        "internal_owner_email": None,
        "internal_owner_id": None,
        "auto_renewal": False,
        "notice_period_days": None,
        "commodity_focus": None,
    }


@patch("app.core.cache.invalidate_dashboard", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.get_current_alembic_revision", new_callable=AsyncMock)
@patch("app.worker.async_session_factory")
@patch("app.domains.ingestion.loaders.load_subscriptions", new_callable=AsyncMock)
async def test_run_ingestion_load_sets_started_at(
    mock_loader,
    mock_factory,
    mock_revision,
    mock_invalidate,
):
    """batch.started_at is set before chunk processing begins (Fix 2)."""
    mock_session = AsyncMock()
    mock_factory.return_value = _make_session_ctx(mock_session)
    mock_revision.return_value = "test-rev"

    mock_batch = _make_mock_batch(
        status=IngestionBatchStatus.VALIDATED,
        validated_data=[_full_sub_row(1)],
    )
    mock_session.get.return_value = mock_batch

    mock_loader.return_value = {
        "contracts_created": 1,
        "subscriptions_created": 1,
        "subscriptions_updated": 0,
        "skipped_rows": 0,
    }

    await run_ingestion_load({}, str(BATCH_ID), str(USER_ID), str(TENANT_ID))

    assert mock_batch.started_at is not None, "started_at must be set in run_ingestion_load (Fix 2)"


@patch("app.core.cache.invalidate_dashboard", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.get_current_alembic_revision", new_callable=AsyncMock)
@patch("app.worker.async_session_factory")
@patch("app.domains.ingestion.loaders.load_subscriptions", new_callable=AsyncMock)
async def test_run_ingestion_load_writes_skipped_rows_to_batch(
    mock_loader,
    mock_factory,
    mock_revision,
    mock_invalidate,
):
    """skipped_rows from loaders is accumulated and written to batch.skipped_rows (Fix 5)."""
    mock_session = AsyncMock()
    mock_factory.return_value = _make_session_ctx(mock_session)
    mock_revision.return_value = "test-rev"

    mock_batch = _make_mock_batch(
        status=IngestionBatchStatus.VALIDATED,
        validated_data=[_full_sub_row(i) for i in range(1, 4)],
    )
    mock_session.get.return_value = mock_batch

    # Loader reports 1 skipped row
    mock_loader.return_value = {
        "contracts_created": 2,
        "subscriptions_created": 2,
        "subscriptions_updated": 0,
        "skipped_rows": 1,
    }

    await run_ingestion_load({}, str(BATCH_ID), str(USER_ID), str(TENANT_ID))

    assert mock_batch.skipped_rows == 1, "skipped_rows must be written to batch (Fix 5)"
    assert mock_batch.status in (
        IngestionBatchStatus.FULLY_LOADED,
        IngestionBatchStatus.PARTIALLY_LOADED,
    )
    assert mock_batch.completed_at is not None


@patch("app.core.cache.invalidate_dashboard", new_callable=AsyncMock)
@patch("app.domains.ingestion.service.get_current_alembic_revision", new_callable=AsyncMock)
@patch("app.worker.async_session_factory")
@patch("app.domains.ingestion.loaders.load_subscriptions", new_callable=AsyncMock)
async def test_run_ingestion_load_resumes_from_job_progress_row(
    mock_loader,
    mock_factory,
    mock_revision,
    mock_invalidate,
):
    """On retry, rows before job_progress_row are skipped (idempotency requirement)."""
    mock_session = AsyncMock()
    mock_factory.return_value = _make_session_ctx(mock_session)
    mock_revision.return_value = "test-rev"

    mock_batch = _make_mock_batch(
        status=IngestionBatchStatus.VALIDATED,
        validated_data=[_full_sub_row(i) for i in range(1, 6)],
    )
    # Simulate crash after 3 rows were committed — retry should resume at index 3
    mock_batch.job_progress_row = 3
    mock_session.get.return_value = mock_batch

    mock_loader.return_value = {
        "contracts_created": 1,
        "subscriptions_created": 1,
        "subscriptions_updated": 0,
        "skipped_rows": 0,
    }

    await run_ingestion_load({}, str(BATCH_ID), str(USER_ID), str(TENANT_ID))

    # Loader was called once for rows 4 and 5 (indices 3 and 4 of the 5-row list)
    call_args = mock_loader.call_args
    chunk_arg = call_args[0][1]  # second positional arg is the chunk list
    assert len(chunk_arg) == 2, (
        f"Expected 2 rows (resume from index 3), got {len(chunk_arg)}"
    )


# ─── BatchStatusRead schema ───────────────────────────────────────────────────


def test_batch_status_read_reads_skipped_rows_from_model_attribute():
    """BatchStatusRead.model_validate reads skipped_rows from the ORM object (Fix 5)."""
    mock_batch = MagicMock()
    mock_batch.batch_id = BATCH_ID
    mock_batch.status = IngestionBatchStatus.FULLY_LOADED
    mock_batch.total_rows = 100
    mock_batch.successful_rows = 90
    mock_batch.failed_rows = 5
    mock_batch.skipped_rows = 5  # ← now a real model attribute
    mock_batch.job_queued_at = None
    mock_batch.started_at = None
    mock_batch.completed_at = None
    mock_batch.job_error = None
    mock_batch.schema_version = "test-rev"

    schema = BatchStatusRead.model_validate(mock_batch)

    assert schema.skipped_rows == 5, "skipped_rows must be read from model, not hardcoded to 0"
    assert schema.status == IngestionBatchStatus.FULLY_LOADED
    assert schema.schema_version == "test-rev"
