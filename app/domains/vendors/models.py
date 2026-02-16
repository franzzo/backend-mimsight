"""Vendor, VendorProduct, ProductCoverage, and TenantVendorNote models."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    CommodityCoverageDepth,
    DatatypeCoverageDepth,
    DeliveryMethod,
    GeographyCoverageDepth,
    PricingModel,
    ProductCategory,
    UpdateFrequency,
    VendorNoteType,
    VendorType,
    CapabilityType,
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

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name for API responses."""
        return self.vendor.vendor_name if self.vendor else None

    @hybrid_property
    def commodity_coverage_count(self) -> int:
        """Count of commodity coverages."""
        return len(self.commodity_coverages) if self.commodity_coverages else 0

    @hybrid_property
    def geography_coverage_count(self) -> int:
        """Count of geography coverages."""
        return len(self.geography_coverages) if self.geography_coverages else 0

    @hybrid_property
    def datatype_coverage_count(self) -> int:
        """Count of datatype coverages."""
        return len(self.datatype_coverages) if self.datatype_coverages else 0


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
    commodity: Mapped["Commodity"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def commodity_name(self) -> str | None:
        """Denormalized commodity name."""
        return self.commodity.commodity_name if self.commodity else None

    @hybrid_property
    def category_name(self) -> str | None:
        """Denormalized category name via commodity relationship."""
        if self.commodity and self.commodity.category:
            return self.commodity.category.category_name
        return None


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
    geography: Mapped["Geography"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def geography_name(self) -> str | None:
        """Denormalized geography name."""
        return self.geography.geography_name if self.geography else None

    @hybrid_property
    def region_name(self) -> str | None:
        """Denormalized region name via geography relationship."""
        if self.geography and self.geography.region:
            return self.geography.region.region_name
        return None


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
    coverage_depth: Mapped[DatatypeCoverageDepth] = mapped_column(
        nullable=False, default=DatatypeCoverageDepth.STANDARD,
    )

    product: Mapped["VendorProduct"] = relationship(
        back_populates="datatype_coverages",
        lazy="selectin",
    )
    data_type: Mapped["DataType"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def data_type_name(self) -> str | None:
        """Denormalized data type name."""
        return self.data_type.type_name if self.data_type else None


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

    creator: Mapped["UserAccount"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def created_by_name(self) -> str | None:
        """Denormalized creator name."""
        return self.creator.full_name if self.creator else None


# ─── ProductCapability (Phase 4) ──────────────────────────────────────────────


class ProductCapability(TimestampMixin, Base):
    """Product capabilities with feature details and pricing.

    Not tenant-scoped — part of the shared product catalogue.
    Tracks whether capabilities are included or available as add-ons.
    """
    __tablename__ = "product_capabilities"

    capability_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    capability_type: Mapped[CapabilityType] = mapped_column(
        nullable=False,
    )
    capability_detail: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    is_included: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    add_on_cost: Mapped[float | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )

    product: Mapped["VendorProduct"] = relationship(lazy="selectin")

    @hybrid_property
    def product_name(self) -> str | None:
        """Denormalized product name."""
        return self.product.product_name if self.product else None

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name via product."""
        if self.product and self.product.vendor:
            return self.product.vendor.vendor_name
        return None
