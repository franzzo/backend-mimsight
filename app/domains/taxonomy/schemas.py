"""Pydantic v2 schemas for all taxonomy dimensions."""

from datetime import datetime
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
    created_at: datetime
    updated_at: datetime


class TaxonomyCriticalityCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyCriticalityUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


# ─── Embeddedness ─────────────────────────────────────────────────────────────

class TaxonomyEmbeddednessRead(ReadBaseModel):
    id: UUID
    code: str
    label: str
    description: str | None
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class TaxonomyEmbeddednessCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    display_order: int = 0


class TaxonomyEmbeddednessUpdate(BaseModel):
    label: str | None = Field(None, max_length=255)
    description: str | None = None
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
    code: str = Field(..., min_length=1, max_length=50)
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
    is_active: bool | None = None
