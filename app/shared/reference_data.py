"""System-managed reference data: Commodity, DataType (taxonomy_data_types).

These are SHARED across tenants (system-managed), with tenant-level extension
capability for Commodity via the optional tenant_id FK.

TaxonomyMarketHub is defined in app/domains/taxonomy/models.py and managed via /taxonomy/market-hubs (seeded in migration p150).
"""

import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.models import SoftDeleteMixin, TimestampMixin, new_uuid


# ─── Commodity ───────────────────────────────────────────────────────────────

class CommodityCategory(TimestampMixin, Base):
    __tablename__ = "commodity_categories"

    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    category_code: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False,
    )
    category_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    commodities: Mapped[list["Commodity"]] = relationship(
        back_populates="category", lazy="selectin",
    )


class Commodity(TimestampMixin, Base):
    __tablename__ = "commodities"

    commodity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("commodity_categories.category_id"), nullable=False,
    )
    commodity_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    commodity_code: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False,
    )
    is_system_managed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tenants.tenant_id"), nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    category: Mapped["CommodityCategory"] = relationship(
        back_populates="commodities",
        lazy="selectin",
    )


# ─── Data Type ───────────────────────────────────────────────────────────────

class DataType(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "taxonomy_data_types"

    data_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    code: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False,
    )
    label: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    description: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    @property
    def id(self) -> uuid.UUID:
        """Alias so ReadBaseModel's id field maps correctly from from_attributes."""
        return self.data_type_id
