"""Routers for the data ingestion pipeline (FM-08).

Endpoints:
  GET  /ingestion/templates/{type}                 — download template (.xlsx default, ?format=csv for CSV)
  POST /ingestion/upload                           — upload CSV or xlsx + validate
  GET  /ingestion/batches                          — list batches for tenant
  GET  /ingestion/batches/{id}                     — batch detail
  GET  /ingestion/batches/{id}/status              — lightweight polling status (no joins)
  GET  /ingestion/batches/{id}/duplicates          — list flagged duplicates
  POST /ingestion/batches/{id}/duplicates/resolve  — resolve duplicates
  POST /ingestion/batches/{id}/load                — load validated data
  GET  /ingestion/batches/{id}/errors              — download error report CSV
"""

import io
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.ingestion import service
from app.domains.ingestion.service import _fetch_valid_taxonomy
from app.domains.ingestion.schemas import (
    BatchListRead,
    BatchRead,
    BatchStatusRead,
    DuplicateItem,
    DuplicateListResponse,
    DuplicateResolveRequest,
    IngestionConfigRead,
    LoadResult,
    ValidationErrorListResponse,
)
from app.domains.ingestion.service import ASYNC_THRESHOLD_ROWS, get_current_alembic_revision
from app.domains.ingestion.templates import generate_template_csv, generate_template_xlsx
from app.domains.ingestion.templates.base import TAXONOMY_TEMPLATE_FACTORIES
from app.shared.enums import IngestionMode, TemplateType
from app.shared.schemas import PaginatedResponse


ingestion_router = APIRouter(prefix="/ingestion", tags=["ingestion"])


# ─── Template Download ────────────────────────────────────────────────────────


@ingestion_router.get("/templates/{template_type}")
async def download_template(
    template_type: TemplateType,
    format: str = Query("xlsx"),  # "xlsx" (default) or "csv"
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Download template for the given type (R-ING-01 schema).

    Returns .xlsx by default. Use ?format=csv to download a CSV template instead.

    For taxonomy-driven templates (VENDOR_CATALOG, PRODUCT_CATALOG,
    VENDOR_SWITCHING_CONDITIONS), column definitions are built from live
    taxonomy values fetched from the DB so they always reflect the current
    platform configuration without requiring a code deployment.
    """
    columns = None
    examples = None

    if template_type in TAXONOMY_TEMPLATE_FACTORIES:
        factory = TAXONOMY_TEMPLATE_FACTORIES[template_type]
        valid_taxonomy = await _fetch_valid_taxonomy(session, template_type)
        columns, examples = factory(valid_taxonomy)

    if format == "csv":
        content = generate_template_csv(template_type, columns=columns, examples=examples)
        return Response(
            content=content.encode("utf-8-sig"),
            media_type="text/csv",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{template_type.value.lower()}_template.csv"'
                ),
            },
        )
    else:  # default: xlsx
        return Response(
            content=generate_template_xlsx(template_type, columns=columns, examples=examples),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{template_type.value.lower()}_template.xlsx"'
                ),
            },
        )


# ─── Ingestion Config (Fix 7) ─────────────────────────────────────────────────


@ingestion_router.get("/config", response_model=IngestionConfigRead)
async def get_ingestion_config(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return the tenant's configured default ingestion mode (Fix 7).

    CRITICAL — tenant isolation: tenant_id comes exclusively from the
    authenticated session, never from query parameters.
    """
    return await service.get_ingestion_config(session, current_user)


# ─── File Upload ──────────────────────────────────────────────────────────────


@ingestion_router.post("/upload", response_model=BatchRead, status_code=201)
async def upload_csv(
    file: UploadFile = File(...),
    template_type: TemplateType = Form(...),
    ingestion_mode: IngestionMode = Form(IngestionMode.APPEND),
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Upload CSV file for ingestion. Validates contents immediately.

    FULL_REPLACE mode requires TENANT_ADMIN role (R-ING-04).
    Maximum file size: 10MB.
    """
    if ingestion_mode == IngestionMode.FULL_REPLACE:
        if current_user.role_name not in ("PLATFORM_ADMIN", "TENANT_ADMIN"):
            raise HTTPException(
                status_code=403,
                detail="FULL_REPLACE mode requires TENANT_ADMIN role",
            )

    if file.content_type and file.content_type not in (
        "text/csv",
        "application/octet-stream",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "text/plain",
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type: {file.content_type}. Expected .csv or .xlsx.",
        )

    # Read file in chunks to reject oversized uploads without OOM
    max_size = service.MAX_FILE_SIZE_BYTES
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(64 * 1024)  # 64KB chunks
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > max_size:
            raise HTTPException(
                status_code=400,
                detail=f"File exceeds maximum size of {max_size // (1024 * 1024)}MB",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    batch = await service.upload_and_validate(
        session,
        file_content=content,
        file_name=file.filename or "upload.csv",
        template_type=template_type,
        ingestion_mode=ingestion_mode,
        current_user=current_user,
    )
    await session.commit()
    return batch


# ─── Batch Listing & Detail ──────────────────────────────────────────────────


@ingestion_router.get("/batches", response_model=PaginatedResponse[BatchListRead])
async def list_batches(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    status: str | None = None,
    template_type: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
):
    """List all ingestion batches for current tenant."""
    items, total = await service.list_batches(
        session,
        limit=limit,
        offset=offset,
        status=status,
        template_type=template_type,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@ingestion_router.get("/batches/{batch_id}", response_model=BatchRead)
async def get_batch(
    batch_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Get batch detail."""
    return await service.get_batch(session, batch_id)


@ingestion_router.get("/batches/{batch_id}/status", response_model=BatchStatusRead)
async def get_batch_status(
    batch_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Lightweight batch status for async polling — direct SELECT by PK, no joins.

    Designed for 2-second polling during background validation and load jobs.
    Returns quickly without loading relationships.
    """
    from app.domains.ingestion import repository as repo
    batch = await repo.get_batch_by_id(session, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    return BatchStatusRead.model_validate(batch)


# ─── Duplicate Detection & Resolution (R-ING-02) ─────────────────────────────


@ingestion_router.get(
    "/batches/{batch_id}/duplicates",
    response_model=DuplicateListResponse,
)
async def get_duplicates(
    batch_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """List duplicate subscriptions for a validated batch (detects on first call)."""
    duplicates = await service.get_or_detect_duplicates(session, batch_id)
    all_resolved = (
        all(d.get("resolution") is not None for d in duplicates)
        if duplicates
        else True
    )
    return DuplicateListResponse(
        batch_id=batch_id,
        duplicates=[DuplicateItem(**d) for d in duplicates],
        all_resolved=all_resolved,
    )


@ingestion_router.post(
    "/batches/{batch_id}/duplicates/resolve",
    response_model=BatchRead,
)
async def resolve_duplicates(
    batch_id: UUID,
    body: DuplicateResolveRequest,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Resolve detected duplicates — skip or override per row."""
    batch = await service.resolve_duplicates(
        session,
        batch_id,
        [r.model_dump() for r in body.resolutions],
        current_user,
    )
    await session.commit()
    return batch


# ─── Data Loading (R-ING-04) ─────────────────────────────────────────────────


@ingestion_router.post("/batches/{batch_id}/load", response_model=LoadResult)
async def load_batch(
    batch_id: UUID,
    current_user: CurrentUser = Depends(require_role("PROCUREMENT_MANAGER")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Trigger loading of validated rows into contracts and subscriptions.

    Small files (≤ ASYNC_THRESHOLD_ROWS): load synchronously, return full LoadResult.
    Large files (> ASYNC_THRESHOLD_ROWS): enqueue background job, return immediately
      with status=VALIDATED. Poll GET /batches/{id}/status until FULLY_LOADED.
    """
    from app.domains.ingestion import repository as repo
    from app.domains.ingestion.service import _enqueue_arq_job
    from app.core.job_utils import queue_for_tier
    from app.shared.enums import IngestionBatchStatus, IngestionMode

    batch = await repo.get_batch_by_id(session, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    if batch.total_rows <= ASYNC_THRESHOLD_ROWS:
        # ── Synchronous path — unchanged behaviour ─────────────────────────
        result = await service.load_batch(session, batch_id, current_user)
        await session.commit()
        return result

    # ── Async path — pre-checks then enqueue ──────────────────────────────
    if batch.status != IngestionBatchStatus.VALIDATED:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Batch must be VALIDATED to load "
                f"(current: {batch.status.value})"
            ),
        )

    if not batch.validated_data:
        raise HTTPException(status_code=400, detail="No validated data to load")

    if batch.duplicate_data:
        unresolved = [d for d in batch.duplicate_data if d.get("resolution") is None]
        if unresolved:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{len(unresolved)} duplicate(s) require resolution before loading"
                ),
            )

    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        if current_user.role_name not in ("PLATFORM_ADMIN", "TENANT_ADMIN"):
            raise HTTPException(
                status_code=403,
                detail="FULL_REPLACE mode requires TENANT_ADMIN role",
            )

    # Check schema version drift
    current_rev = await get_current_alembic_revision(session)
    schema_warning: str | None = None
    if batch.schema_version and batch.schema_version != current_rev:
        schema_warning = (
            f"This batch was validated against schema version "
            f"{batch.schema_version}. Current schema is {current_rev}. "
            f"Re-upload is recommended if required fields were added."
        )

    # Enqueue load job — route to tenant's priority queue (Pattern 2)
    from sqlalchemy import text as _text
    tier_row = await session.execute(
        _text(
            "SELECT subscription_tier FROM tenants WHERE tenant_id = CAST(:tid AS uuid)"
        ).bindparams(tid=str(current_user.tenant_id))
    )
    sub_tier = tier_row.scalar_one_or_none() or "STANDARD"
    await _enqueue_arq_job(
        "run_ingestion_load",
        str(batch.batch_id),
        str(current_user.user_id),
        str(current_user.tenant_id),
        queue_name=queue_for_tier(str(sub_tier)),
    )

    return LoadResult(
        batch_id=batch.batch_id,
        status=IngestionBatchStatus.VALIDATED,
        schema_warning=schema_warning,
    )


# ─── Error Report ─────────────────────────────────────────────────────────────


@ingestion_router.get(
    "/batches/{batch_id}/validation-errors",
    response_model=ValidationErrorListResponse,
)
async def get_validation_errors(
    batch_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Return validation errors as paginated JSON for inline UI display."""
    return await service.get_validation_errors_json(session, batch_id, limit=limit, offset=offset)


@ingestion_router.get("/batches/{batch_id}/errors")
async def download_error_report(
    batch_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Download error report as CSV (R-ING-01)."""
    csv_content = await service.get_error_report_csv(session, batch_id)
    if not csv_content:
        raise HTTPException(status_code=404, detail="No errors found for this batch")

    return StreamingResponse(
        io.BytesIO(csv_content.encode("utf-8-sig")),
        media_type="text/csv",
        headers={
            "Content-Disposition": (
                f'attachment; filename="error_report_batch_{batch_id}.csv"'
            ),
        },
    )
