"""Vendor, VendorProduct, ProductCoverage, TenantVendorNote, VendorContact, VendorRelationshipScore models."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    CommodityCoverageDepth,
    ContactRole,
    DatatypeCoverageDepth,
    GeographyCoverageDepth,
    StrategicImportance,
    SwitchingDifficulty,
    VendorNoteType,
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
    vendor_type: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    headquarters_country: Mapped[str | None] = mapped_column(
        String(2), nullable=True,
    )
    website_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
    )
    logo_url: Mapped[str | None] = mapped_column(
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
    primary_segment: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    # FK-enforced via junction table — see VendorSecondarySegment below.
    secondary_segment_rows: Mapped[list["VendorSecondarySegment"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan",
    )

    @hybrid_property
    def secondary_segments(self) -> list[str] | None:
        """Read-only view of secondary segment codes from the junction table."""
        if not self.secondary_segment_rows:
            return None
        return [row.segment_code for row in self.secondary_segment_rows]

    # ── CSV Taxonomy Layer C & D — filter dimensions ──────────────────────────
    # Validated against taxonomy_market_sectors.code and taxonomy_regions.code
    # at the Pydantic/ingestion layer. FK enforced at DB layer (ON DELETE RESTRICT).
    market_sector: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    primary_region: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    # ── Vendor-level pricing structure — multi-dimensional per CSV ────────────
    # CSV Vendor Library has 4 separate pricing columns per vendor.
    # Stored as varchar(50) — validated against taxonomy_pricing_models at API boundary.
    pricing_by_market_data: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )
    pricing_by_terminal: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )
    pricing_by_region: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )
    pricing_by_enterprise: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )

    # ── Procurement intelligence fields ──────────────────────────────────────
    typical_discount_range_low: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    typical_discount_range_high: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    typical_annual_uplift_low: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    typical_annual_uplift_high: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    switching_difficulty: Mapped[SwitchingDifficulty | None] = mapped_column(
        nullable=True,
    )
    switching_difficulty_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    procurement_negotiation_leverage_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    typical_annual_uplift_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # Self-referencing FK for vendor divisions (e.g. S&P Global IHS → S&P Global)
    parent_vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id", ondelete="SET NULL"), nullable=True, index=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )

    # lazy="noload" — parent_vendor_id (UUID column) is all that's ever serialized.
    # selectin would chain-load the entire ancestor hierarchy unboundedly.
    parent_vendor: Mapped["Vendor | None"] = relationship(
        "Vendor",
        foreign_keys=[parent_vendor_id],
        remote_side="Vendor.vendor_id",
        lazy="noload",
    )

    products: Mapped[list["VendorProduct"]] = relationship(
        back_populates="vendor", lazy="selectin",
    )
    switching_difficulty_conditions: Mapped[list["VendorSwitchingDifficultyCondition"]] = relationship(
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
    product_category: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    product_description: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # Taxonomy Layer B — subsegment within the vendor's primary segment.
    # Stored as varchar(100) — validated against taxonomy_subsegments at API boundary.
    product_subsegment: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    # Taxonomy Layer F — criticality classification.
    # Stored as varchar(100) — validated against taxonomy_criticalities at API boundary.
    product_criticality: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    # Same ARRAY(String) pattern as delivery_method — enum validation at Pydantic layer.
    embeddedness_indicators: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(50)), nullable=True,
    )
    # Taxonomy Layer D (product-level) — data publication cadence.
    # FK enforced at DB layer: ON DELETE RESTRICT to taxonomy_update_frequencies.code.
    update_frequency: Mapped[str | None] = mapped_column(
        String(50),
        ForeignKey("taxonomy_update_frequencies.code", ondelete="RESTRICT"),
        nullable=True,
    )
    target_user_group: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # Stored as varchar(100) — validated against taxonomy_pricing_models at API boundary.
    # FK enforced at DB layer (ON DELETE RESTRICT) since p50.
    pricing_model: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    indicative_price_range: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    product_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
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
    delivery_coverages: Mapped[list["ProductDeliveryMethod"]] = relationship(
        back_populates="product",
        lazy="selectin",
        primaryjoin="and_(VendorProduct.product_id == ProductDeliveryMethod.product_id, ProductDeliveryMethod.deleted_at == None)",
    )

    @hybrid_property
    def vendor_name(self) -> str:
        """Denormalized vendor name for API responses."""
        return self.vendor.vendor_name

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

class ProductCommodityCoverage(SoftDeleteMixin, TimestampMixin, Base):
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
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    product: Mapped["VendorProduct"] = relationship(
        back_populates="commodity_coverages",
        lazy="selectin",
    )
    commodity: Mapped["Commodity"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def commodity_name(self) -> str:
        """Denormalized commodity name."""
        return self.commodity.commodity_name

    @hybrid_property
    def category_name(self) -> str:
        """Denormalized category name via commodity relationship."""
        return self.commodity.category.category_name


class ProductGeographyCoverage(SoftDeleteMixin, TimestampMixin, Base):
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
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    product: Mapped["VendorProduct"] = relationship(
        back_populates="geography_coverages",
        lazy="selectin",
    )
    geography: Mapped["Geography"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def geography_name(self) -> str:
        """Denormalized geography name."""
        return self.geography.geography_name

    @hybrid_property
    def region_name(self) -> str:
        """Denormalized region name via geography relationship."""
        return self.geography.region.region_name


class ProductDatatypeCoverage(SoftDeleteMixin, TimestampMixin, Base):
    __tablename__ = "product_datatype_coverages"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    data_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("taxonomy_data_types.data_type_id"), nullable=False, index=True,
    )
    coverage_depth: Mapped[DatatypeCoverageDepth] = mapped_column(
        nullable=False, default=DatatypeCoverageDepth.STANDARD,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    product: Mapped["VendorProduct"] = relationship(
        back_populates="datatype_coverages",
        lazy="selectin",
    )
    data_type: Mapped["DataType"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def data_type_name(self) -> str:
        """Denormalized data type label."""
        return self.data_type.label


# ─── ProductDeliveryMethod (junction table replacing delivery_method[]) ──────


class ProductDeliveryMethod(SoftDeleteMixin, TimestampMixin, Base):
    """Junction table for product delivery methods with commercial metadata.

    Replaces the former vendor_products.delivery_method ARRAY column.
    Carries is_included and add_on_cost per method for embedded risk potential
    scoring and procurement negotiation intelligence.

    Not tenant-scoped — shared catalog, same as product_datatype_coverages.
    """
    __tablename__ = "product_delivery_methods"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    delivery_method_code: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("taxonomy_delivery_methods.code", ondelete="RESTRICT"),
        nullable=False,
    )
    is_included: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    add_on_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    product: Mapped["VendorProduct"] = relationship(
        back_populates="delivery_coverages", lazy="selectin",
    )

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


# ─── TenantVendorNote ─────────────────────────────────────────────────────────


class TenantVendorNote(SoftDeleteMixin, TenantScopedMixin, Base):
    """Tenant-specific notes on vendors (private per tenant)."""
    __tablename__ = "tenant_vendor_notes"

    note_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    vendor_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("vendors.vendor_id"), nullable=False, index=True)
    note_type: Mapped[VendorNoteType] = mapped_column(nullable=False)
    note_content: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("user_accounts.user_id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    # p19: audit field (created_by already present; add updated_by only)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    creator: Mapped["UserAccount"] = relationship(foreign_keys=[created_by], lazy="selectin")  # noqa: F821

    @hybrid_property
    def created_by_name(self) -> str | None:
        """Denormalized creator name."""
        return self.creator.full_name if self.creator else None


# ─── ProductCapability (Phase 4) ──────────────────────────────────────────────


class ProductCapability(SoftDeleteMixin, TimestampMixin, Base):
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
    capability_code: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("taxonomy_capabilities.code", ondelete="RESTRICT"),
        nullable=False,
    )
    capability_detail: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    is_included: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    add_on_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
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


# ─── VendorContact (Phase 7) ──────────────────────────────────────────────────


class VendorContact(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Vendor contact person for a specific tenant.

    Tracks account managers, sales directors, and other key contacts
    used during negotiation and relationship management.
    """
    __tablename__ = "vendor_contacts"

    contact_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id"), nullable=False, index=True,
    )
    contact_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    contact_title: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    contact_email: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    contact_phone: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )
    contact_role: Mapped[ContactRole] = mapped_column(
        nullable=False,
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    vendor: Mapped["Vendor"] = relationship(lazy="selectin")

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name."""
        return self.vendor.vendor_name if self.vendor else None


# ─── VendorRelationshipScore (Phase 7) ────────────────────────────────────────


class VendorRelationshipScore(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Periodic relationship health assessment for a vendor.

    Captures 5-dimension scoring: responsiveness, flexibility,
    product quality, value for money, and an overall composite score.
    """
    __tablename__ = "vendor_relationship_scores"
    __table_args__ = (
        CheckConstraint("overall_score BETWEEN 1 AND 5", name="ck_vrs_overall_score"),
        CheckConstraint("responsiveness_score BETWEEN 1 AND 5", name="ck_vrs_responsiveness"),
        CheckConstraint("flexibility_score BETWEEN 1 AND 5", name="ck_vrs_flexibility"),
        CheckConstraint("product_quality_score BETWEEN 1 AND 5", name="ck_vrs_quality"),
        CheckConstraint("value_for_money_score BETWEEN 1 AND 5", name="ck_vrs_value"),
    )

    score_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id"), nullable=False, index=True,
    )
    assessment_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    assessed_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    overall_score: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    responsiveness_score: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    flexibility_score: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    product_quality_score: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    value_for_money_score: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    strategic_importance: Mapped[StrategicImportance] = mapped_column(
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    vendor: Mapped["Vendor"] = relationship(lazy="selectin")
    assessor: Mapped["UserAccount"] = relationship(foreign_keys=[assessed_by], lazy="selectin")  # noqa: F821

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name."""
        return self.vendor.vendor_name if self.vendor else None

    @hybrid_property
    def assessed_by_name(self) -> str | None:
        """Denormalized assessor full name."""
        return self.assessor.full_name if self.assessor else None


# ─── VendorSwitchingDifficultyCondition (Gap 5) ───────────────────────────────


class VendorSwitchingDifficultyCondition(TimestampMixin, SoftDeleteMixin, Base):
    """Context-dependent switching difficulty for a vendor.

    Addresses the limitation of a single SwitchingDifficulty value on Vendor.
    Multiple vendors have conditional difficulty (e.g., IIR: 'Very High if
    embedded in system, otherwise Medium'). This table stores one row per
    usage context, making switching risk machine-queryable by context.

    Not tenant-scoped — this is shared vendor intelligence, same as Vendor itself.
    """
    __tablename__ = "vendor_switching_difficulty_conditions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id"), nullable=False, index=True,
    )
    usage_context: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    switching_difficulty: Mapped[SwitchingDifficulty] = mapped_column(
        nullable=False,
    )
    context_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    vendor: Mapped["Vendor"] = relationship(back_populates="switching_difficulty_conditions", lazy="selectin")

    @hybrid_property
    def vendor_name(self) -> str | None:
        """Denormalized vendor name."""
        return self.vendor.vendor_name if self.vendor else None


# ─── VendorSecondarySegment (Fix 1 — junction table) ─────────────────────────


class VendorSecondarySegment(Base):
    """Junction table enforcing FK integrity for vendor secondary segments.

    Replaces the former vendors.secondary_segments ARRAY column.
    segment_code is constrained to taxonomy_segments.code (ON DELETE RESTRICT).
    vendor_id cascades on vendor deletion.
    """
    __tablename__ = "vendor_secondary_segments"

    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id", ondelete="CASCADE"), primary_key=True,
    )
    segment_code: Mapped[str] = mapped_column(
        String(100), ForeignKey("taxonomy_segments.code", ondelete="RESTRICT"), primary_key=True,
    )
