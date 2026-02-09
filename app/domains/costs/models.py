"""TenantFxRate model for tenant-provided budget FX rates."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.models import TenantScopedMixin, new_uuid, utcnow


class TenantFxRate(TenantScopedMixin, Base):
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
    source: Mapped[str] = mapped_column(
        String(50), nullable=False, default="BUDGET",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
