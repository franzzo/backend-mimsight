"""Pydantic v2 schemas for OptimisationScenario and ScenarioAction."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.shared.enums import (
    ImplementationRisk,
    SavingsConfidence,
    ScenarioActionType,
    ScenarioStatus,
    ScenarioType,
)


# ─── Scenario ──────────────────────────────────────────────────────────────


class ScenarioCreate(BaseModel):
    scenario_name: str = Field(..., min_length=1, max_length=255)
    scenario_type: ScenarioType
    scenario_description: str | None = None
    savings_confidence: SavingsConfidence = SavingsConfidence.INDICATIVE
    implementation_risk: ImplementationRisk | None = None
    implementation_notes: str | None = None


class ScenarioUpdate(BaseModel):
    scenario_name: str | None = Field(None, min_length=1, max_length=255)
    scenario_description: str | None = None
    savings_confidence: SavingsConfidence | None = None
    implementation_risk: ImplementationRisk | None = None
    implementation_notes: str | None = None


class ScenarioStatusUpdate(BaseModel):
    new_status: ScenarioStatus


class ScenarioRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    scenario_id: UUID
    tenant_id: UUID
    scenario_name: str
    scenario_description: str | None
    scenario_status: ScenarioStatus
    scenario_type: ScenarioType
    created_by: UUID
    current_annual_cost: Decimal
    projected_annual_cost: Decimal
    estimated_annual_savings: Decimal
    savings_confidence: SavingsConfidence
    implementation_risk: ImplementationRisk | None
    implementation_notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── ScenarioAction ────────────────────────────────────────────────────────


class ScenarioActionCreate(BaseModel):
    action_type: ScenarioActionType
    subscription_id: UUID
    current_cost: Decimal = Field(..., ge=Decimal("0"))
    proposed_cost: Decimal = Field(..., ge=Decimal("0"))
    current_seats: int | None = Field(None, ge=0)
    proposed_seats: int | None = Field(None, ge=0)
    substitute_product_id: UUID | None = None
    coverage_gap_notes: str | None = None
    affected_users_count: int | None = Field(None, ge=0)
    affected_business_unit_id: UUID | None = None
    action_notes: str | None = None


class ScenarioActionUpdate(BaseModel):
    action_type: ScenarioActionType | None = None
    current_cost: Decimal | None = Field(None, ge=Decimal("0"))
    proposed_cost: Decimal | None = Field(None, ge=Decimal("0"))
    current_seats: int | None = Field(None, ge=0)
    proposed_seats: int | None = Field(None, ge=0)
    substitute_product_id: UUID | None = None
    coverage_gap_notes: str | None = None
    affected_users_count: int | None = Field(None, ge=0)
    affected_business_unit_id: UUID | None = None
    action_notes: str | None = None


class ScenarioActionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action_id: UUID
    scenario_id: UUID
    tenant_id: UUID
    action_type: ScenarioActionType
    subscription_id: UUID
    current_cost: Decimal
    proposed_cost: Decimal
    savings_amount: Decimal
    current_seats: int | None
    proposed_seats: int | None
    substitute_product_id: UUID | None
    coverage_gap_notes: str | None
    affected_users_count: int | None
    affected_business_unit_id: UUID | None
    action_notes: str | None
    created_at: datetime


# ─── Detail Schema ─────────────────────────────────────────────────────────


class ScenarioDetailRead(ScenarioRead):
    """Scenario with embedded actions."""

    actions: list[ScenarioActionRead] = []
    total_action_count: int | None = None       # all actions regardless of BU filter
    visible_action_count: int | None = None     # actions visible after BU filter
    totals_scope: str = "full"                  # "full" or "bu_filtered"


# ─── Suggestions & Opportunity ─────────────────────────────────────────────


class ScenarioSuggestion(BaseModel):
    action_type: ScenarioActionType
    subscription_id: UUID
    product_name: str
    vendor_name: str
    annual_cost: Decimal
    estimated_savings: Decimal
    reason: str
    coverage_gap_risk: str | None = None
