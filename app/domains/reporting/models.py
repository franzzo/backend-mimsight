"""ReportExport model — tracks async report generation jobs."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.enums import ReportFormat, ReportStatus, ReportType
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, new_uuid, utcnow


class ReportExport(SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "report_exports"

    export_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    report_type: Mapped[ReportType] = mapped_column(
        nullable=False,
    )
    report_format: Mapped[ReportFormat] = mapped_column(
        nullable=False,
    )
    status: Mapped[ReportStatus] = mapped_column(
        nullable=False, default=ReportStatus.PENDING,
    )
    file_path: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
    )
    download_url: Mapped[str | None] = mapped_column(
        String(1000), nullable=True,
    )
    file_size_bytes: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    parameters: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
