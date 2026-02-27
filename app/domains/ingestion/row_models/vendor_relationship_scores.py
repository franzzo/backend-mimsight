"""Typed row contract for the VENDOR_RELATIONSHIP_SCORES template."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedVendorRelationshipScoreRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str
    vendor_id: UUID
    assessment_date: str          # ISO date string (YYYY-MM-DD)
    assessed_by_email: str
    assessed_by_id: UUID
    overall_score: int
    responsiveness_score: int
    flexibility_score: int
    product_quality_score: int
    value_for_money_score: int
    strategic_importance: str
    notes: str | None = None
