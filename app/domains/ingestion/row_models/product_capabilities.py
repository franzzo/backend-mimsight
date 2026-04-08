"""Typed row contract for the PRODUCT_CAPABILITIES template."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedProductCapabilityRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str                    # kept for error messages
    product_name: str                   # kept for error messages
    vendor_id: UUID                     # resolved during validation
    product_id: UUID                    # resolved during validation
    capability_code: str                # taxonomy_capabilities.code FK value
    capability_detail: str | None = None
    is_included: bool
    add_on_cost: Decimal | None = None
    existing_capability_id: UUID | None = None  # resolved for upsert; None = INSERT
