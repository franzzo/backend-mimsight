"""Typed row contract for the PRODUCT_COVERAGE template."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedProductCoverageRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str            # kept for error messages
    product_name: str           # kept for error messages
    vendor_id: UUID             # resolved during validation
    product_id: UUID            # resolved during validation
    coverage_type: str          # COMMODITY | MARKET | DATATYPE
    item_name: str              # commodity_name, pricing market label, or type_name
    item_id: UUID               # resolved commodity_id, pricing_market_id, or data_type_id
    coverage_depth: str         # depth enum value (varies by coverage_type)
    notes: str | None = None    # free-text; only meaningful for COMMODITY type
    existing_coverage_id: UUID | None = None  # resolved for upsert; None = INSERT
