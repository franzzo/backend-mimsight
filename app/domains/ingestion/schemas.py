"""Pydantic v2 schemas for the data ingestion domain."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.shared.enums import IngestionBatchStatus, IngestionMode, TemplateType
from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── Batch ────────────────────────────────────────────────────────────────────


class BatchRead(ReadBaseModel):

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


class BatchListRead(ReadBaseModel):
    """Lightweight batch summary for list endpoint."""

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


class DuplicateListResponse(ApiResponseModel):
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
    # Subscription loading
    contracts_created: int = 0
    subscriptions_created: int = 0
    subscriptions_updated: int = 0
    # Usage data loading
    records_created: int = 0
    # Vendor notes loading
    notes_created: int = 0
    # Cost update loading
    cost_records_created: int = 0
    # User assignments loading
    assignments_created: int = 0
    assignments_updated: int = 0
    assignments_skipped: int = 0
    # Vendor contacts loading
    vendor_contacts_created: int = 0
    vendor_contacts_updated: int = 0
    vendor_contacts_skipped: int = 0
    # Vendor relationship scores loading
    relationship_scores_created: int = 0
    relationship_scores_updated: int = 0
    # Contract enrichment loading
    clauses_created: int = 0
    clauses_updated: int = 0
    clauses_skipped: int = 0
    escalation_terms_created: int = 0
    escalation_terms_updated: int = 0
    escalation_terms_skipped: int = 0
    # Subscription dependencies loading
    dependencies_created: int = 0
    dependencies_updated: int = 0
    dependencies_skipped: int = 0
    # Business unit loading
    bu_created: int = 0
    bu_updated: int = 0
    bu_skipped: int = 0
    # Vendor catalog loading
    vendors_created: int = 0
    vendors_updated: int = 0
    vendors_skipped: int = 0
    # Product catalog loading
    products_created: int = 0
    products_updated: int = 0
    products_skipped: int = 0
    # Vendor switching conditions loading
    conditions_created: int = 0
    conditions_updated: int = 0
    conditions_skipped: int = 0
    # Product coverage loading
    coverages_created: int = 0
    coverages_updated: int = 0
    coverages_skipped: int = 0
    # Product capabilities loading
    capabilities_created: int = 0
    capabilities_updated: int = 0
    capabilities_skipped: int = 0
    # Product delivery methods loading
    delivery_methods_created: int = 0
    delivery_methods_updated: int = 0
    delivery_methods_skipped: int = 0
    # Warnings across all loaded rows (informational — rows still loaded)
    warnings_count: int = 0
    # Rows skipped due to dedup or missing subscription
    skipped_rows: int = 0
    # Schema drift warning (async load only — schema changed between validate and load)
    schema_warning: str | None = None


class BatchStatusRead(BaseModel):
    """Lightweight batch status for polling — direct SELECT by PK, no joins.

    Designed for fast 2-second polling during async validation/load.
    """

    model_config = ConfigDict(from_attributes=True)

    batch_id: UUID
    status: IngestionBatchStatus
    total_rows: int
    successful_rows: int
    failed_rows: int
    skipped_rows: int = 0
    job_queued_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    job_error: str | None = None
    schema_version: str | None = None


# ─── Ingestion Config (Fix 7) ─────────────────────────────────────────────────


class IngestionConfigRead(BaseModel):
    """Tenant default ingestion mode returned by GET /ingestion/config."""

    default_ingestion_mode: IngestionMode


# ─── Validation Errors (JSON endpoint) ───────────────────────────────────────


class ValidationErrorItem(BaseModel):
    row_number: int
    field_name: str
    error_type: str
    expected_format: str
    actual_value: str
    error_message: str


class ValidationErrorListResponse(BaseModel):
    batch_id: UUID
    total: int
    limit: int
    offset: int
    errors: list[ValidationErrorItem]


# ─── Template Info ────────────────────────────────────────────────────────────


class TemplateColumnInfo(BaseModel):
    name: str
    required: bool
    data_type: str
    description: str
