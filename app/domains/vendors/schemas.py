"""Pydantic v2 schemas for Vendor, VendorProduct, ProductCoverage, TenantVendorNote."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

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


class VendorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: UUID
    vendor_id: UUID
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
    """Vendor with embedded products."""

    products: list[ProductRead] = []


# ─── Product Coverage ───────────────────────────────────────────────────────


class CommodityCoverageCreate(BaseModel):
    commodity_id: UUID
    coverage_depth: CommodityCoverageDepth = CommodityCoverageDepth.STANDARD
    notes: str | None = None


class CommodityCoverageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    commodity_id: UUID
    coverage_depth: CommodityCoverageDepth
    notes: str | None


class GeographyCoverageCreate(BaseModel):
    geography_id: UUID
    coverage_depth: GeographyCoverageDepth = GeographyCoverageDepth.STANDARD


class GeographyCoverageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    geography_id: UUID
    coverage_depth: GeographyCoverageDepth


class DatatypeCoverageCreate(BaseModel):
    data_type_id: UUID


class DatatypeCoverageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    data_type_id: UUID


class ProductCoverageRead(BaseModel):
    commodity_coverages: list[CommodityCoverageRead] = []
    geography_coverages: list[GeographyCoverageRead] = []
    datatype_coverages: list[DatatypeCoverageRead] = []


class ProductDetailRead(ProductRead):
    """Product with embedded coverage."""

    commodity_coverages: list[CommodityCoverageRead] = []
    geography_coverages: list[GeographyCoverageRead] = []
    datatype_coverages: list[DatatypeCoverageRead] = []


# ─── TenantVendorNote ───────────────────────────────────────────────────────


class TenantVendorNoteCreate(BaseModel):
    note_type: VendorNoteType
    note_content: str = Field(..., min_length=1)


class TenantVendorNoteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    note_id: UUID
    tenant_id: UUID
    vendor_id: UUID
    note_type: VendorNoteType
    note_content: str
    created_by: UUID
    created_at: datetime
    updated_at: datetime
