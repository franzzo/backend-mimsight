"""Typed row contract for the PRODUCT_CATALOG template."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedProductCatalogRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str           # kept for error messages
    vendor_id: UUID            # resolved during validation
    product_name: str
    product_category: str
    product_code: str | None = None
    product_description: str | None = None
    update_frequency: str | None = None
    target_user_group: str | None = None
    pricing_model: str | None = None
    indicative_price_range: str | None = None
    product_url: str | None = None
    product_criticality: str | None = None
    product_subsegment: str | None = None      # Taxonomy Layer B (Gap 1)
    license_structure: str | None = None       # p103 — how access is granted
    benchmark_accreditation: str | None = None # p105 — product benchmark accreditation status
    is_active: bool | None = None
    existing_product_id: UUID | None = None    # resolved during validation for upsert
