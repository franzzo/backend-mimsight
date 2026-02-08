"""Routers for the data ingestion pipeline (FM-08).

Endpoints:
  GET  /ingestion/templates/{type}          — download CSV template
  POST /ingestion/upload                    — upload CSV + validate
  GET  /ingestion/batches                   — list batches for tenant
  GET  /ingestion/batches/{id}              — batch detail
  GET  /ingestion/batches/{id}/duplicates   — list flagged duplicates
  POST /ingestion/batches/{id}/duplicates/resolve — resolve duplicates
  POST /ingestion/batches/{id}/load         — load validated data
  GET  /ingestion/batches/{id}/errors       — download error report CSV
"""

import io
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.ingestion import service
from app.domains.ingestion.schemas import (
    BatchListRead,
    BatchRead,
    DuplicateListResponse,
    DuplicateResolveRequest,
    LoadResult,
)
from app.shared.enums import IngestionMode, TemplateType
from app.shared.schemas import PaginatedResponse


ingestion_router = APIRouter(prefix="/ingestion", tags=["ingestion"])


# ─── Template Download ────────────────────────────────────────────────────────


@ingestion_router.get("/templates/{template_type}")
async def download_template(
    template_type: TemplateType,
    current_user: CurrentUser = Depends(get_current_user),
):
    """Download CSV template for the given type (R-ING-01 schema)."""
    csv_content = service.get_template(template_type)
    return StreamingResponse(
        io.BytesIO(csv_content.encode("utf-8-sig")),
        media_type="text/csv",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{template_type.value.lower()}_template.csv"'
            ),
        },
    )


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
        "text/plain",
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type: {file.content_type}. Expected text/csv.",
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
        duplicates=duplicates,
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
    """Trigger loading of validated rows into contracts and subscriptions."""
    result = await service.load_batch(session, batch_id, current_user)
    await session.commit()
    return result


# ─── Error Report ─────────────────────────────────────────────────────────────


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
