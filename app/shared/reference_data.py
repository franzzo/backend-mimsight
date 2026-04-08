"""System-managed reference data: Commodity, Geography, DataType (taxonomy_data_types).

These are SHARED across tenants (system-managed), with tenant-level extension
capability for Commodity via the optional tenant_id FK.
"""

import uuid

from sqlalchemy import Boolean, Integer, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.models import SoftDeleteMixin, TimestampMixin, new_uuid


# ─── Commodity ───────────────────────────────────────────────────────────────

class CommodityCategory(Base):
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

    commodities: Mapped[list["Commodity"]] = relationship(
        back_populates="category", lazy="selectin",
    )


class Commodity(Base):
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

    category: Mapped["CommodityCategory"] = relationship(
        back_populates="commodities",
        lazy="selectin",
    )


# ─── Geography ───────────────────────────────────────────────────────────────

class GeographyRegion(Base):
    __tablename__ = "geography_regions"

    region_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    region_code: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False,
    )
    region_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    # FK to taxonomy_regions.code — enforced NOT NULL (Fix 2, migration p52).
    taxonomy_region_code: Mapped[str] = mapped_column(
        String(100), ForeignKey("taxonomy_regions.code", ondelete="RESTRICT"), nullable=False,
    )

    geographies: Mapped[list["Geography"]] = relationship(
        back_populates="region", lazy="selectin",
    )


class Geography(Base):
    __tablename__ = "geographies"

    geography_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    region_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("geography_regions.region_id"), nullable=False,
    )
    geography_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    geography_code: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False,
    )

    region: Mapped["GeographyRegion"] = relationship(
        back_populates="geographies",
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
