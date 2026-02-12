"""Vendor, VendorProduct, ProductCoverage, and TenantVendorNote models."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    CommodityCoverageDepth,
    DeliveryMethod,
    GeographyCoverageDepth,
    PricingModel,
    ProductCategory,
    UpdateFrequency,
    VendorNoteType,
    VendorType,
)
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow


class Vendor(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "vendors"

    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    vendor_name: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False,
    )
    vendor_aliases: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(255)), nullable=True,
    )
    vendor_type: Mapped[VendorType] = mapped_column(
        nullable=False,
    )
    headquarters_country: Mapped[str | None] = mapped_column(
        String(2), nullable=True,
    )
    website_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
    )
    year_founded: Mapped[int | None] = mapped_column(
        nullable=True,
    )
    parent_company: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    vendor_description: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    market_positioning: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    key_strengths: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    key_limitations: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )

    products: Mapped[list["VendorProduct"]] = relationship(
        back_populates="vendor", lazy="selectin",
    )


class VendorProduct(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "vendor_products"

    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id"), nullable=False, index=True,
    )
    product_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    product_code: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    product_category: Mapped[ProductCategory] = mapped_column(
        nullable=False,
    )
    product_description: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    delivery_method: Mapped[list[str]] = mapped_column(
        ARRAY(String(50)), nullable=False,
    )
    update_frequency: Mapped[UpdateFrequency | None] = mapped_column(
        nullable=True,
    )
    target_user_group: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    pricing_model: Mapped[PricingModel | None] = mapped_column(
        nullable=True,
    )
    indicative_price_range: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )

    vendor: Mapped["Vendor"] = relationship(back_populates="products", lazy="selectin")
    commodity_coverages: Mapped[list["ProductCommodityCoverage"]] = relationship(
        back_populates="product",
        lazy="selectin",
        primaryjoin="and_(VendorProduct.product_id == ProductCommodityCoverage.product_id, ProductCommodityCoverage.deleted_at == None)",
    )
    geography_coverages: Mapped[list["ProductGeographyCoverage"]] = relationship(
        back_populates="product",
        lazy="selectin",
        primaryjoin="and_(VendorProduct.product_id == ProductGeographyCoverage.product_id, ProductGeographyCoverage.deleted_at == None)",
    )
    datatype_coverages: Mapped[list["ProductDatatypeCoverage"]] = relationship(
        back_populates="product",
        lazy="selectin",
        primaryjoin="and_(VendorProduct.product_id == ProductDatatypeCoverage.product_id, ProductDatatypeCoverage.deleted_at == None)",
    )


# ─── Coverage Mappings (foundation for overlap detection) ────────────────────

class ProductCommodityCoverage(SoftDeleteMixin, Base):
    __tablename__ = "product_commodity_coverages"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    commodity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("commodities.commodity_id"), nullable=False, index=True,
    )
    coverage_depth: Mapped[CommodityCoverageDepth] = mapped_column(
        nullable=False, default=CommodityCoverageDepth.STANDARD,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )

    product: Mapped["VendorProduct"] = relationship(
        back_populates="commodity_coverages",
        lazy="selectin",
    )


class ProductGeographyCoverage(SoftDeleteMixin, Base):
    __tablename__ = "product_geography_coverages"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    geography_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("geographies.geography_id"), nullable=False, index=True,
    )
    coverage_depth: Mapped[GeographyCoverageDepth] = mapped_column(
        nullable=False, default=GeographyCoverageDepth.STANDARD,
    )

    product: Mapped["VendorProduct"] = relationship(
        back_populates="geography_coverages",
        lazy="selectin",
    )


class ProductDatatypeCoverage(SoftDeleteMixin, Base):
    __tablename__ = "product_datatype_coverages"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    data_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("data_types.data_type_id"), nullable=False, index=True,
    )

    product: Mapped["VendorProduct"] = relationship(
        back_populates="datatype_coverages",
        lazy="selectin",
    )


# ─── TenantVendorNote ─────────────────────────────────────────────────────────


class TenantVendorNote(TenantScopedMixin, Base):
    """Tenant-specific notes on vendors (private per tenant)."""
    __tablename__ = "tenant_vendor_notes"

    note_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    vendor_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("vendors.vendor_id"), nullable=False, index=True)
    note_type: Mapped[VendorNoteType] = mapped_column(nullable=False)
    note_content: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("user_accounts.user_id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
