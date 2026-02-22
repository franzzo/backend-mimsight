"""TenantFxRate model for tenant-provided budget FX rates."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.enums import FxRateProviderSource
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, new_uuid, utcnow


class TenantFxRate(SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "tenant_fx_rates"

    fx_rate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    from_currency: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    to_currency: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    rate: Mapped[Decimal] = mapped_column(
        Numeric(15, 6), nullable=False,
    )
    effective_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    effective_until: Mapped[date | None] = mapped_column(
        Date, nullable=True,
    )
    source: Mapped[FxRateProviderSource] = mapped_column(
        nullable=False, default=FxRateProviderSource.BUDGET,
    )
    is_locked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
