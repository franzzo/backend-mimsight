"""Pydantic v2 schemas for Vendor, VendorProduct, ProductCoverage, TenantVendorNote, VendorContact, VendorRelationshipScore."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.shared.enums import (
    CommodityCoverageDepth,
    ContactRole,
    DatatypeCoverageDepth,
    GeographyCoverageDepth,
    StrategicImportance,
    SwitchingDifficulty,
    VendorNoteType,
)
from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── Vendor ──────────────────────────────────────────────────────────────────


class VendorCreate(BaseModel):
    vendor_name: str = Field(..., min_length=1, max_length=255)
    vendor_aliases: list[str] | None = None
    vendor_type: str
    primary_segment: str
    secondary_segments: list[str] | None = None
    market_sector: str | None = Field(None, max_length=100)
    primary_region: str | None = Field(None, max_length=50)
    headquarters_country: str | None = Field(None, min_length=2, max_length=2)
    website_url: str | None = Field(None, max_length=500)
    logo_url: str | None = Field(None, max_length=500)
    year_founded: int | None = None
    parent_company: str | None = Field(None, max_length=255)
    vendor_description: str | None = None
    market_positioning: str | None = None
    key_strengths: str | None = None
    key_limitations: str | None = None
    pricing_by_market_data: str | None = None
    pricing_by_terminal: str | None = None
    pricing_by_region: str | None = None
    pricing_by_enterprise: str | None = None
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None
    typical_annual_uplift_low: Decimal | None = None
    typical_annual_uplift_high: Decimal | None = None
    switching_difficulty: SwitchingDifficulty | None = None
    switching_difficulty_notes: str | None = None
    procurement_negotiation_leverage_notes: str | None = None
    typical_annual_uplift_notes: str | None = None
    parent_vendor_id: UUID | None = None


class VendorUpdate(BaseModel):
    vendor_name: str | None = Field(None, min_length=1, max_length=255)
    vendor_aliases: list[str] | None = None
    vendor_type: str | None = None
    primary_segment: str | None = None
    secondary_segments: list[str] | None = None
    market_sector: str | None = Field(None, max_length=100)
    primary_region: str | None = Field(None, max_length=50)
    headquarters_country: str | None = Field(None, min_length=2, max_length=2)
    website_url: str | None = Field(None, max_length=500)
    logo_url: str | None = Field(None, max_length=500)
    year_founded: int | None = None
    parent_company: str | None = Field(None, max_length=255)
    vendor_description: str | None = None
    market_positioning: str | None = None
    key_strengths: str | None = None
    key_limitations: str | None = None
    pricing_by_market_data: str | None = None
    pricing_by_terminal: str | None = None
    pricing_by_region: str | None = None
    pricing_by_enterprise: str | None = None
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None
    typical_annual_uplift_low: Decimal | None = None
    typical_annual_uplift_high: Decimal | None = None
    switching_difficulty: SwitchingDifficulty | None = None
    switching_difficulty_notes: str | None = None
    procurement_negotiation_leverage_notes: str | None = None
    typical_annual_uplift_notes: str | None = None
    parent_vendor_id: UUID | None = None
    is_active: bool | None = None


class VendorRead(ReadBaseModel):

    vendor_id: UUID
    vendor_name: str
    vendor_aliases: list[str] | None
    vendor_type: str
    primary_segment: str
    secondary_segments: list[str] | None
    market_sector: str | None
    primary_region: str | None
    headquarters_country: str | None
    website_url: str | None
    logo_url: str | None
    year_founded: int | None
    parent_company: str | None
    vendor_description: str | None
    market_positioning: str | None
    key_strengths: str | None
    key_limitations: str | None
    pricing_by_market_data: str | None
    pricing_by_terminal: str | None
    pricing_by_region: str | None
    pricing_by_enterprise: str | None
    typical_discount_range_low: Decimal | None
    typical_discount_range_high: Decimal | None
    typical_annual_uplift_low: Decimal | None
    typical_annual_uplift_high: Decimal | None
    switching_difficulty: SwitchingDifficulty | None
    switching_difficulty_notes: str | None
    procurement_negotiation_leverage_notes: str | None
    typical_annual_uplift_notes: str | None
    parent_vendor_id: UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class VendorListItemRead(VendorRead):
    """Vendor with product count and tenant spend enrichment for the list view.

    Extends VendorRead with fields computed by the list query via correlated
    subqueries — no extra round-trips per vendor.
    """

    product_count: int
    tenant_spend: Decimal | None = None


class VendorPortfolioItemRead(VendorListItemRead):
    """Vendor the tenant actively subscribes to, with spend enrichment.

    Same shape as VendorListItemRead — membership is enforced server-side via an
    EXISTS subquery on Subscription → VendorProduct → Vendor, not by spend amount.
    Kept as a distinct type so the two endpoints can evolve independently.
    """

    sector_served: str | None = None        # vendors.market_sector
    spend_share_pct: Decimal = Decimal("0") # vendor_spend / tenant_total * 100
    contract_count: int = 0                 # COUNT(DISTINCT active contracts)


# ─── Segment Overlap Matrix (Phase 5) ────────────────────────────────────────


class VendorSegmentEntry(ReadBaseModel):
    """A vendor's presence in a segment."""

    vendor_id: UUID
    vendor_name: str
    is_primary: bool  # True if this is the vendor's primary_segment


class SegmentOverlapRow(ApiResponseModel):
    """One row of the segment overlap matrix — all vendors active in a segment."""

    segment: str
    vendors: list[VendorSegmentEntry]
    vendor_count: int


class SegmentOverlapMatrix(ApiResponseModel):
    """Complete segment overlap matrix across all active market segments."""

    segments: list[SegmentOverlapRow]
    total_vendors: int


# ─── ProductDeliveryMethod ───────────────────────────────────────────────────


class ProductDeliveryMethodCreate(BaseModel):
    delivery_method_code: str
    is_included: bool = True
    add_on_cost: Decimal | None = None


class ProductDeliveryMethodUpdate(BaseModel):
    is_included: bool | None = None
    add_on_cost: Decimal | None = None


class ProductDeliveryMethodRead(ReadBaseModel):

    id: UUID
    product_id: UUID
    delivery_method_code: str
    is_included: bool
    add_on_cost: Decimal | None
    product_name: str | None
    vendor_name: str | None
    created_at: datetime
    updated_at: datetime
    created_by: UUID | None
    updated_by: UUID | None


# ─── VendorProduct ──────────────────────────────────────────────────────────


class ProductCreate(BaseModel):
    vendor_id: UUID
    product_name: str = Field(..., min_length=1, max_length=255)
    product_code: str | None = Field(None, max_length=100)
    product_category: str
    product_description: str | None = None
    product_subsegment: str | None = None
    product_criticality: str | None = None
    embeddedness_indicators: list[str] | None = None
    update_frequency: str | None = None
    target_user_group: str | None = None
    pricing_model: str | None = None
    indicative_price_range: str | None = Field(None, max_length=100)
    product_url: str | None = Field(None, max_length=500)


class ProductUpdate(BaseModel):
    product_name: str | None = Field(None, min_length=1, max_length=255)
    product_code: str | None = Field(None, max_length=100)
    product_category: str | None = None
    product_description: str | None = None
    product_subsegment: str | None = None
    product_criticality: str | None = None
    embeddedness_indicators: list[str] | None = None
    update_frequency: str | None = None
    target_user_group: str | None = None
    pricing_model: str | None = None
    indicative_price_range: str | None = Field(None, max_length=100)
    product_url: str | None = Field(None, max_length=500)
    is_active: bool | None = None


class ProductRead(ReadBaseModel):

    product_id: UUID
    vendor_id: UUID
    vendor_name: str
    product_name: str
    product_code: str | None
    product_category: str
    product_description: str | None
    product_subsegment: str | None
    product_criticality: str | None
    embeddedness_indicators: list[str] | None
    update_frequency: str | None
    target_user_group: str | None
    pricing_model: str | None
    indicative_price_range: str | None
    product_url: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    delivery_coverages: list["ProductDeliveryMethodRead"] = []


class VendorDetailRead(VendorRead):
    """Vendor with embedded products and tenant-specific enrichments."""

    product_count: int
    tenant_spend: Decimal | None
    tenant_subscription_count: int | None
    products: list[ProductRead] = []
    switching_difficulty_conditions: list["SwitchingDifficultyConditionRead"] = []


# ─── Vendor Coverage Summary ────────────────────────────────────────────────


class VendorCoverageSummaryRead(ApiResponseModel):
    """Aggregated coverage across all active products for a vendor.

    Distinct display names only — for the Coverage Breakdown card on the
    Vendor Profile page.  Use GET /products/{id}/coverage for per-product detail.
    """

    vendor_id: UUID
    commodities: list[str]       # distinct commodity_name values
    geographies: list[str]       # distinct geography_name values
    data_types: list[str]        # distinct taxonomy_data_types.label values
    delivery_methods: list[str]  # distinct taxonomy_delivery_methods.label values
    capabilities: list[str]      # distinct taxonomy_capabilities.label values


# ─── Product Coverage ───────────────────────────────────────────────────────


class CommodityCoverageCreate(BaseModel):
    commodity_id: UUID
    coverage_depth: CommodityCoverageDepth = CommodityCoverageDepth.STANDARD
    notes: str | None = None


class CommodityCoverageRead(ReadBaseModel):

    id: UUID
    product_id: UUID
    commodity_id: UUID
    commodity_name: str
    category_name: str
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
    geography_name: str
    region_name: str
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
    data_type_name: str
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
    # delivery_coverages is already included via ProductRead inheritance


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
    capability_code: str
    capability_detail: str | None = None
    is_included: bool = True
    add_on_cost: Decimal | None = None


class ProductCapabilityUpdate(BaseModel):
    capability_code: str | None = None
    capability_detail: str | None = None
    is_included: bool | None = None
    add_on_cost: Decimal | None = None


class ProductCapabilityRead(ReadBaseModel):

    capability_id: UUID
    product_id: UUID
    capability_code: str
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


# ─── Vendor Bulk Delete ────────────────────────────────────────────────────


class VendorBulkDeleteRequest(BaseModel):
    vendor_ids: list[UUID] = Field(..., min_length=1, max_length=50)


class VendorBulkDeleteFailure(BaseModel):
    vendor_id: str
    reason: str


class VendorBulkDeleteResponse(BaseModel):
    deleted_count: int
    failed: list[VendorBulkDeleteFailure]


# ─── VendorSwitchingDifficultyCondition (Gap 5) ──────────────────────────────


class SwitchingDifficultyConditionCreate(BaseModel):
    usage_context: str
    switching_difficulty: SwitchingDifficulty
    context_notes: str | None = None


class SwitchingDifficultyConditionUpdate(BaseModel):
    usage_context: str | None = None
    switching_difficulty: SwitchingDifficulty | None = None
    context_notes: str | None = None


class SwitchingDifficultyConditionRead(ReadBaseModel):
    id: UUID
    vendor_id: UUID
    vendor_name: str | None
    usage_context: str
    switching_difficulty: SwitchingDifficulty
    context_notes: str | None
    created_at: datetime
    updated_at: datetime


# Forward reference resolution: VendorDetailRead references SwitchingDifficultyConditionRead,
# and ProductRead references ProductDeliveryMethodRead — both defined later in this file.
# model_rebuild() resolves them after all classes exist.
VendorDetailRead.model_rebuild()
ProductRead.model_rebuild()
ProductDetailRead.model_rebuild()


# === Cross-Domain DTOs ===
# These are boundary DTOs for consumer domains. They use ApiResponseModel (manually
# constructed, not ORM-mapped) and are returned by vendors/service.py functions.
# Consumer domains import these instead of vendor ORM models.


class VendorIdentityRef(ApiResponseModel):
    """Lightweight vendor identity for cross-domain lookups."""

    vendor_id: UUID
    vendor_name: str
    vendor_type: str
    primary_segment: str
    is_active: bool
    logo_url: str | None = None


class VendorProcurementIntelRef(ApiResponseModel):
    """Procurement-relevant vendor intelligence for cross-domain consumers."""

    vendor_id: UUID
    vendor_name: str
    typical_discount_range_low: Decimal | None
    typical_discount_range_high: Decimal | None
    typical_annual_uplift_low: Decimal | None
    typical_annual_uplift_high: Decimal | None
    switching_difficulty: str | None
    switching_difficulty_notes: str | None
    procurement_negotiation_leverage_notes: str | None
    typical_annual_uplift_notes: str | None
    parent_vendor_id: UUID | None


class VendorMarketIntelRef(ApiResponseModel):
    """Market intelligence for cross-domain consumers."""

    vendor_id: UUID
    vendor_name: str
    market_positioning: str | None
    key_strengths: str | None
    key_limitations: str | None
    primary_segment: str
    secondary_segments: list[str] | None
    pricing_by_market_data: str | None
    pricing_by_terminal: str | None
    pricing_by_region: str | None
    pricing_by_enterprise: str | None
