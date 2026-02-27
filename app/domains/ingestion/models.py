"""DataIngestionBatch and AuditLog models."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.enums import IngestionBatchStatus, IngestionMode, TemplateType
from app.shared.models import TenantScopedMixin, new_uuid, utcnow


class DataIngestionBatch(TenantScopedMixin, Base):
    __tablename__ = "data_ingestion_batches"

    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    template_type: Mapped[TemplateType] = mapped_column(
        nullable=False,
    )
    file_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    file_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True,
    )
    total_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    successful_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    failed_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    skipped_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    status: Mapped[IngestionBatchStatus] = mapped_column(
        nullable=False,
    )
    error_report_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
    )
    ingestion_mode: Mapped[IngestionMode] = mapped_column(
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow,
    )

    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    # ── Processing data (transient, used during ingestion pipeline) ──────
    validated_data: Mapped[list | None] = mapped_column(
        JSONB, nullable=True, default=None,
    )
    error_details: Mapped[list | None] = mapped_column(
        JSONB, nullable=True, default=None,
    )
    duplicate_data: Mapped[list | None] = mapped_column(
        JSONB, nullable=True, default=None,
    )

    # ── Async background job tracking (Phase 4) ───────────────────────────
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    job_queued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    job_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_progress_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schema_version: Mapped[str | None] = mapped_column(String(50), nullable=True)


class AuditLog(Base):
    """Immutable audit trail — no updated_at, no soft-delete."""

    __tablename__ = "audit_logs"

    log_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False, index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False,
    )
    action: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False,
    )
    old_values: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    new_values: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45), nullable=True,
    )
    user_agent: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )


