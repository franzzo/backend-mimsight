"""Pydantic v2 schemas for all taxonomy dimensions."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.shared.schemas import ReadBaseModel


# ─── Segment ─────────────────────────────────────────────────────────────────

class TaxonomySegmentRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomySegmentCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomySegmentUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Subsegment ──────────────────────────────────────────────────────────────

class TaxonomySubsegmentRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    segment_code: str | None
    created_at: datetime
    updated_at: datetime


class TaxonomySubsegmentCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0
    segment_code: str | None = None


class TaxonomySubsegmentUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None
    segment_code: str | None = None


# ─── Taxonomy Category (CSV Section A) ───────────────────────────────────────

class TaxonomyCategoryRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyCategoryCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyCategoryUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy ProductCategory ────────────────────────────────────────────────

class TaxonomyProductCategoryRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyProductCategoryCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyProductCategoryUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy DeliveryMethod ─────────────────────────────────────────────────

class TaxonomyDeliveryMethodRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyDeliveryMethodCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyDeliveryMethodUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy PricingModel ────────────────────────────────────────────────────

class TaxonomyPricingModelRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyPricingModelCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyPricingModelUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Criticality ─────────────────────────────────────────────────────────────

class TaxonomyCriticalityRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    numeric_value: Decimal | None
    created_at: datetime
    updated_at: datetime


class TaxonomyCriticalityCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0
    numeric_value: Decimal | None = None


class TaxonomyCriticalityUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None
    numeric_value: Decimal | None = None


# ─── Embeddedness ─────────────────────────────────────────────────────────────

class TaxonomyEmbeddednessRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    numeric_value: Decimal
    created_at: datetime
    updated_at: datetime


class TaxonomyEmbeddednessCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0
    numeric_value: Decimal = Field(Decimal("0"), ge=0, le=100)


class TaxonomyEmbeddednessUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None
    numeric_value: Decimal | None = Field(None, ge=0, le=100)


# ─── Rating Level ─────────────────────────────────────────────────────────────

class TaxonomyRatingLevelRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    numeric_value: Decimal
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyRatingLevelCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    label: str = Field(..., min_length=1, max_length=50)
    numeric_value: Decimal = Field(..., ge=0, le=100)
    display_order: int = 0


class TaxonomyRatingLevelUpdate(BaseModel):
    label: str | None = Field(None, max_length=50)
    numeric_value: Decimal | None = Field(None, ge=0, le=100)
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy UsageContext ────────────────────────────────────────────────────

class TaxonomyUsageContextRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyUsageContextCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyUsageContextUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy UpdateFrequency ─────────────────────────────────────────────────

class TaxonomyUpdateFrequencyRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyUpdateFrequencyCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyUpdateFrequencyUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy DataType ────────────────────────────────────────────────────────

class TaxonomyDataTypeRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyDataTypeCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyDataTypeUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy MarketSector ────────────────────────────────────────────────────

class TaxonomyMarketSectorRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyMarketSectorCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyMarketSectorUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy Region ──────────────────────────────────────────────────────────

class TaxonomyRegionRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyRegionCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyRegionUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy DependencyType ──────────────────────────────────────────────────

class TaxonomyDependencyTypeRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyDependencyTypeCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyDependencyTypeUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy Capability ──────────────────────────────────────────────────────

class TaxonomyCapabilityRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyCapabilityCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyCapabilityUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None


# ─── Taxonomy GeographicMarket ────────────────────────────────────────────────
# Renamed from TaxonomyPricingMarket (p111). Table: taxonomy_geographic_markets.

class TaxonomyGeographicMarketRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    region_code: str
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyGeographicMarketCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    region_code: str = Field(..., min_length=1, max_length=100)
    display_order: int = 0


class TaxonomyGeographicMarketUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    region_code: str | None = Field(None, max_length=100)
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy LicenseStructure ────────────────────────────────────────────────

class TaxonomyLicenseStructureRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyLicenseStructureCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyLicenseStructureUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy RegulatoryRelevance ─────────────────────────────────────────────

class TaxonomyRegulatoryRelevanceRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyRegulatoryRelevanceCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyRegulatoryRelevanceUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy BenchmarkAccreditation ─────────────────────────────────────────

class TaxonomyBenchmarkAccreditationRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyBenchmarkAccreditationCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyBenchmarkAccreditationUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Taxonomy MarketHub ───────────────────────────────────────────────────────

class TaxonomyMarketHubRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    short_label: str | None
    domain: str
    sector: str
    hub_type: str
    region_code: str
    description: str | None
    exchange_mic: str | None
    aliases: dict | None
    display_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TaxonomyMarketHubCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    short_label: str | None = Field(None, max_length=80)
    domain: str = Field(..., pattern=r"^(Commodities|Financial Markets)$")
    sector: str = Field(..., min_length=1, max_length=100)
    hub_type: str = Field(..., min_length=1, max_length=50)
    region_code: str = Field(..., min_length=1, max_length=100)
    description: str | None = None
    exchange_mic: str | None = Field(None, max_length=10)
    aliases: dict | None = None
    display_order: int = 0


class TaxonomyMarketHubUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    short_label: str | None = Field(None, max_length=80)
    region_code: str | None = Field(None, max_length=100)
    description: str | None = None
    exchange_mic: str | None = Field(None, max_length=10)
    aliases: dict | None = None
    display_order: int | None = None
    is_active: bool | None = None
