"""Typed row contract for the VENDOR_CATALOG template."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedVendorCatalogRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str
    vendor_type: str
    primary_segment: str
    secondary_segments: list[str] | None = None
    market_sector: str | None = None           # Taxonomy Layer C — CSV filter dimension
    primary_region: str | None = None          # Taxonomy Layer D — CSV filter dimension
    vendor_aliases: list[str] | None = None       # split from comma-separated input
    is_active: bool | None = None                 # None = omitted — use DB default on INSERT, skip on UPDATE
    headquarters_country: str | None = None
    website_url: str | None = None
    logo_url: str | None = None
    year_founded: int | None = None
    parent_company: str | None = None
    vendor_description: str | None = None
    market_positioning: str | None = None
    key_strengths: str | None = None
    key_limitations: str | None = None
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None
    typical_annual_uplift_low: Decimal | None = None
    typical_annual_uplift_high: Decimal | None = None
    pricing_by_market_data: str | None = None   # Gap 4: vendor-level pricing dimensions
    pricing_by_terminal: str | None = None
    pricing_by_region: str | None = None
    pricing_by_enterprise: str | None = None
    license_structure: str | None = None         # p121: vendor-level umbrella license structure
    procurement_negotiation_leverage_notes: str | None = None
    typical_annual_uplift_notes: str | None = None
    parent_vendor_id: UUID | None = None
    existing_vendor_id: UUID | None = None        # resolved during validation for upsert
