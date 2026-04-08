"""Typed row contract for the PRODUCT_DELIVERY_METHODS template."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedProductDeliveryMethodRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str                   # kept for error messages
    product_name: str                  # kept for error messages
    vendor_id: UUID                    # resolved during validation
    product_id: UUID                   # resolved during validation
    delivery_method_code: str          # validated against taxonomy_delivery_methods
    is_included: bool = True
    add_on_cost: Decimal | None = None
    existing_id: UUID | None = None    # resolved for upsert; None = INSERT
