"""Pydantic v2 schemas for Vendor, VendorProduct, ProductCoverage, TenantVendorNote, VendorContact, VendorRelationshipScore."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.shared.enums import (
    CapabilityType,
    CommodityCoverageDepth,
    ContactRole,
    DatatypeCoverageDepth,
    DeliveryMethod,
    GeographyCoverageDepth,
    PricingModel,
    ProductCategory,
    StrategicImportance,
    UpdateFrequency,
    VendorNoteType,
    VendorType,
)
from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── Vendor ──────────────────────────────────────────────────────────────────


class VendorCreate(BaseModel):
    vendor_name: str = Field(..., min_length=1, max_length=255)
    vendor_aliases: list[str] | None = None
    vendor_type: VendorType
    headquarters_country: str | None = Field(None, min_length=2, max_length=2)
    website_url: str | None = Field(None, max_length=500)
    year_founded: int | None = None
    parent_company: str | None = Field(None, max_length=255)
    vendor_description: str | None = None
    market_positioning: str | None = None
    key_strengths: str | None = None
    key_limitations: str | None = None


class VendorUpdate(BaseModel):
    vendor_name: str | None = Field(None, min_length=1, max_length=255)
    vendor_aliases: list[str] | None = None
    vendor_type: VendorType | None = None
    headquarters_country: str | None = Field(None, min_length=2, max_length=2)
    website_url: str | None = Field(None, max_length=500)
    year_founded: int | None = None
    parent_company: str | None = Field(None, max_length=255)
    vendor_description: str | None = None
    market_positioning: str | None = None
    key_strengths: str | None = None
    key_limitations: str | None = None
    is_active: bool | None = None


class VendorRead(ReadBaseModel):

    vendor_id: UUID
    vendor_name: str
    vendor_aliases: list[str] | None
    vendor_type: VendorType
    headquarters_country: str | None
    website_url: str | None
    year_founded: int | None
    parent_company: str | None
    vendor_description: str | None
    market_positioning: str | None
    key_strengths: str | None
    key_limitations: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ─── VendorProduct ──────────────────────────────────────────────────────────


class ProductCreate(BaseModel):
    vendor_id: UUID
    product_name: str = Field(..., min_length=1, max_length=255)
    product_code: str | None = Field(None, max_length=100)
    product_category: ProductCategory
    product_description: str | None = None
    delivery_method: list[DeliveryMethod]
    update_frequency: UpdateFrequency | None = None
    target_user_group: str | None = None
    pricing_model: PricingModel | None = None
    indicative_price_range: str | None = Field(None, max_length=100)


class ProductUpdate(BaseModel):
    product_name: str | None = Field(None, min_length=1, max_length=255)
    product_code: str | None = Field(None, max_length=100)
    product_category: ProductCategory | None = None
    product_description: str | None = None
    delivery_method: list[DeliveryMethod] | None = None
    update_frequency: UpdateFrequency | None = None
    target_user_group: str | None = None
    pricing_model: PricingModel | None = None
    indicative_price_range: str | None = Field(None, max_length=100)
    is_active: bool | None = None


class ProductRead(ReadBaseModel):

    product_id: UUID
    vendor_id: UUID
    vendor_name: str | None
    product_name: str
    product_code: str | None
    product_category: ProductCategory
    product_description: str | None
    delivery_method: list[str]
    update_frequency: UpdateFrequency | None
    target_user_group: str | None
    pricing_model: PricingModel | None
    indicative_price_range: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class VendorDetailRead(VendorRead):
    """Vendor with embedded products and tenant-specific enrichments."""

    product_count: int
    tenant_spend: Decimal | None
    tenant_subscription_count: int | None
    products: list[ProductRead] = []


# ─── Product Coverage ───────────────────────────────────────────────────────


class CommodityCoverageCreate(BaseModel):
    commodity_id: UUID
    coverage_depth: CommodityCoverageDepth = CommodityCoverageDepth.STANDARD
    notes: str | None = None


class CommodityCoverageRead(ReadBaseModel):

    id: UUID
    product_id: UUID
    commodity_id: UUID
    commodity_name: str | None
    category_name: str | None
    coverage_depth: CommodityCoverageDepth
    notes: str | None
    created_at: datetime
    updated_at: datetime
    created_by: UUID | None
    updated_by: UUID | None


class GeographyCoverageCreate(BaseModel):
    geography_id: UUID
    coverage_depth: GeographyCoverageDepth = GeographyCoverageDepth.STANDARD


class GeographyCoverageRead(ReadBaseModel):

    id: UUID
    product_id: UUID
    geography_id: UUID
    geography_name: str | None
    region_name: str | None
    coverage_depth: GeographyCoverageDepth
    created_at: datetime
    updated_at: datetime
    created_by: UUID | None
    updated_by: UUID | None


class DatatypeCoverageCreate(BaseModel):
    data_type_id: UUID
    coverage_depth: DatatypeCoverageDepth = DatatypeCoverageDepth.STANDARD


class DatatypeCoverageRead(ReadBaseModel):

    id: UUID
    product_id: UUID
    data_type_id: UUID
    coverage_depth: DatatypeCoverageDepth
    data_type_name: str | None
    created_at: datetime
    updated_at: datetime
    created_by: UUID | None
    updated_by: UUID | None


class ProductCoverageRead(ReadBaseModel):
    commodity_coverages: list[CommodityCoverageRead] = []
    geography_coverages: list[GeographyCoverageRead] = []
    datatype_coverages: list[DatatypeCoverageRead] = []


class ProductDetailRead(ProductRead):
    """Product with embedded coverage."""

    commodity_coverage_count: int
    geography_coverage_count: int
    datatype_coverage_count: int
    commodity_coverages: list[CommodityCoverageRead] = []
    geography_coverages: list[GeographyCoverageRead] = []
    datatype_coverages: list[DatatypeCoverageRead] = []


# ─── TenantVendorNote ───────────────────────────────────────────────────────


class TenantVendorNoteCreate(BaseModel):
    note_type: VendorNoteType
    note_content: str = Field(..., min_length=1)


class TenantVendorNoteRead(ReadBaseModel):

    note_id: UUID
    tenant_id: UUID
    vendor_id: UUID
    note_type: VendorNoteType
    note_content: str
    created_by: UUID
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime


# ─── ProductCapability (Phase 4) ────────────────────────────────────────────


class ProductCapabilityCreate(BaseModel):
    product_id: UUID
    capability_type: CapabilityType
    capability_detail: str | None = None
    is_included: bool = True
    add_on_cost: Decimal | None = None


class ProductCapabilityUpdate(BaseModel):
    capability_type: CapabilityType | None = None
    capability_detail: str | None = None
    is_included: bool | None = None
    add_on_cost: Decimal | None = None


class ProductCapabilityRead(ReadBaseModel):

    capability_id: UUID
    product_id: UUID
    capability_type: CapabilityType
    capability_detail: str | None
    is_included: bool
    add_on_cost: Decimal | None
    product_name: str | None
    vendor_name: str | None
    created_at: datetime
    updated_at: datetime
    created_by: UUID | None
    updated_by: UUID | None


# ─── VendorContact (Phase 7) ─────────────────────────────────────────────────


class VendorContactCreate(BaseModel):
    contact_name: str = Field(..., min_length=1, max_length=255)
    contact_title: str | None = Field(None, max_length=255)
    contact_email: str | None = Field(None, max_length=255)
    contact_phone: str | None = Field(None, max_length=50)
    contact_role: ContactRole
    is_primary: bool = False
    is_active: bool = True
    notes: str | None = None


class VendorContactUpdate(BaseModel):
    contact_name: str | None = Field(None, min_length=1, max_length=255)
    contact_title: str | None = Field(None, max_length=255)
    contact_email: str | None = Field(None, max_length=255)
    contact_phone: str | None = Field(None, max_length=50)
    contact_role: ContactRole | None = None
    is_primary: bool | None = None
    is_active: bool | None = None
    notes: str | None = None


class VendorContactRead(ReadBaseModel):
    contact_id: UUID
    tenant_id: UUID
    vendor_id: UUID
    vendor_name: str | None
    contact_name: str
    contact_title: str | None
    contact_email: str | None
    contact_phone: str | None
    contact_role: ContactRole
    is_primary: bool
    is_active: bool
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── VendorRelationshipScore (Phase 7) ───────────────────────────────────────


class VendorRelationshipScoreCreate(BaseModel):
    assessment_date: date
    overall_score: int = Field(..., ge=1, le=5)
    responsiveness_score: int = Field(..., ge=1, le=5)
    flexibility_score: int = Field(..., ge=1, le=5)
    product_quality_score: int = Field(..., ge=1, le=5)
    value_for_money_score: int = Field(..., ge=1, le=5)
    strategic_importance: StrategicImportance
    notes: str | None = None


class VendorRelationshipScoreRead(ReadBaseModel):
    score_id: UUID
    tenant_id: UUID
    vendor_id: UUID
    vendor_name: str | None
    assessment_date: date
    assessed_by: UUID
    assessed_by_name: str | None
    overall_score: int
    responsiveness_score: int
    flexibility_score: int
    product_quality_score: int
    value_for_money_score: int
    strategic_importance: StrategicImportance
    notes: str | None
    created_at: datetime
    updated_at: datetime


class RelationshipTrendRead(ApiResponseModel):
    """Trend of relationship scores over time for a vendor."""
    vendor_id: UUID
    vendor_name: str | None
    scores: list[VendorRelationshipScoreRead]


class RelationshipSummaryEntry(ApiResponseModel):
    """Latest relationship score entry for a single vendor."""
    vendor_id: UUID
    vendor_name: str | None
    latest_score: VendorRelationshipScoreRead | None


class RelationshipSummaryRead(ApiResponseModel):
    """All vendors with their latest relationship scores."""
    tenant_id: UUID
    vendors: list[RelationshipSummaryEntry]
