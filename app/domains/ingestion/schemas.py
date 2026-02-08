"""Pydantic v2 schemas for the data ingestion domain."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.shared.enums import IngestionBatchStatus, IngestionMode, TemplateType


# ─── Batch ────────────────────────────────────────────────────────────────────


class BatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    batch_id: UUID
    tenant_id: UUID
    uploaded_by: UUID
    template_type: TemplateType
    file_name: str
    file_hash: str | None
    total_rows: int
    successful_rows: int
    failed_rows: int
    status: IngestionBatchStatus
    ingestion_mode: IngestionMode
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class BatchListRead(BaseModel):
    """Lightweight batch summary for list endpoint."""

    model_config = ConfigDict(from_attributes=True)

    batch_id: UUID
    template_type: TemplateType
    file_name: str
    total_rows: int
    successful_rows: int
    failed_rows: int
    status: IngestionBatchStatus
    ingestion_mode: IngestionMode
    created_at: datetime


# ─── Duplicates ───────────────────────────────────────────────────────────────


class DuplicateItem(BaseModel):
    row_number: int
    existing_subscription_id: UUID
    vendor_name: str
    product_name: str
    business_unit_name: str
    overlap_start: str
    overlap_end: str
    resolution: str | None = None


class DuplicateListResponse(BaseModel):
    batch_id: UUID
    duplicates: list[DuplicateItem]
    all_resolved: bool


class DuplicateResolution(BaseModel):
    row_number: int
    resolution: str = Field(..., pattern="^(skip|merge|override)$")


class DuplicateResolveRequest(BaseModel):
    resolutions: list[DuplicateResolution]


# ─── Load Result ──────────────────────────────────────────────────────────────


class LoadResult(BaseModel):
    batch_id: UUID
    status: IngestionBatchStatus
    contracts_created: int
    subscriptions_created: int
    subscriptions_updated: int


# ─── Template Info ────────────────────────────────────────────────────────────


class TemplateColumnInfo(BaseModel):
    name: str
    required: bool
    data_type: str
    description: str
