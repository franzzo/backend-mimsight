"""Shared validation and load dispatch for the ingestion pipeline.

Both the synchronous request-path (service.py) and the async background
worker (worker.py) route through these two functions — ensuring all 16
template types are handled identically in both paths.

Adding a new template type in future means updating only this file.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import IngestionError
from app.domains.ingestion.loaders import (
    load_business_units,
    load_contract_enrichment,
    load_cost_updates,
    load_product_capabilities,
    load_product_catalog,
    load_product_coverage,
    load_product_delivery_methods,
    load_subscription_dependencies,
    load_subscriptions,
    load_usage_data,
    load_user_assignments,
    load_vendor_catalog,
    load_vendor_contacts,
    load_vendor_notes,
    load_vendor_relationship_scores,
    load_vendor_switching_conditions,
)
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models import (
    ValidatedBusinessUnitRow,
    ValidatedContractEnrichmentRow,
    ValidatedCostUpdateRow,
    ValidatedProductCapabilityRow,
    ValidatedProductCatalogRow,
    ValidatedProductCoverageRow,
    ValidatedProductDeliveryMethodRow,
    ValidatedSubscriptionDependencyRow,
    ValidatedSubscriptionRow,
    ValidatedUsageDataRow,
    ValidatedUserAssignmentRow,
    ValidatedVendorCatalogRow,
    ValidatedVendorContactRow,
    ValidatedVendorNoteRow,
    ValidatedVendorRelationshipScoreRow,
    ValidatedVendorSwitchingConditionRow,
)
from app.domains.ingestion.validators import (
    validate_business_unit_rows,
    validate_contract_enrichment_rows,
    validate_cost_update_rows,
    validate_product_capability_rows,
    validate_product_catalog_rows,
    validate_product_coverage_rows,
    validate_product_delivery_method_rows,
    validate_subscription_dependency_rows,
    validate_subscription_rows,
    validate_usage_data_rows,
    validate_user_assignment_rows,
    validate_vendor_catalog_rows,
    validate_vendor_contact_rows,
    validate_vendor_notes_rows,
    validate_vendor_relationship_score_rows,
    validate_vendor_switching_condition_rows,
)
from app.shared.enums import TemplateType


async def dispatch_validate(
    template_type: TemplateType,
    session: AsyncSession,
    rows: list[dict],
) -> tuple[list, list[dict]]:
    """Run the correct validator for template_type.

    Returns (validated_rows, errors) — the same contract as every individual
    validate_*_rows function.  Raises IngestionError for unknown types.
    """
    if template_type == TemplateType.BUSINESS_UNITS:
        return await validate_business_unit_rows(session, rows)
    elif template_type == TemplateType.SUBSCRIPTIONS:
        return await validate_subscription_rows(session, rows)
    elif template_type == TemplateType.USAGE_DATA:
        return await validate_usage_data_rows(session, rows)
    elif template_type == TemplateType.VENDOR_NOTES:
        return await validate_vendor_notes_rows(session, rows)
    elif template_type == TemplateType.COST_UPDATE:
        return await validate_cost_update_rows(session, rows)
    elif template_type == TemplateType.USER_ASSIGNMENTS:
        return await validate_user_assignment_rows(session, rows)
    elif template_type == TemplateType.VENDOR_CONTACTS:
        return await validate_vendor_contact_rows(session, rows)
    elif template_type == TemplateType.VENDOR_RELATIONSHIP_SCORES:
        return await validate_vendor_relationship_score_rows(session, rows)
    elif template_type == TemplateType.CONTRACT_ENRICHMENT:
        return await validate_contract_enrichment_rows(session, rows)
    elif template_type == TemplateType.SUBSCRIPTION_DEPENDENCIES:
        return await validate_subscription_dependency_rows(session, rows)
    elif template_type == TemplateType.VENDOR_CATALOG:
        return await validate_vendor_catalog_rows(session, rows)
    elif template_type == TemplateType.PRODUCT_CATALOG:
        return await validate_product_catalog_rows(session, rows)
    elif template_type == TemplateType.VENDOR_SWITCHING_CONDITIONS:
        return await validate_vendor_switching_condition_rows(session, rows)
    elif template_type == TemplateType.PRODUCT_COVERAGE:
        return await validate_product_coverage_rows(session, rows)
    elif template_type == TemplateType.PRODUCT_CAPABILITIES:
        return await validate_product_capability_rows(session, rows)
    elif template_type == TemplateType.PRODUCT_DELIVERY_METHODS:
        return await validate_product_delivery_method_rows(session, rows)
    else:
        raise IngestionError(f"Unsupported template type: {template_type.value}")


async def dispatch_load(
    template_type: TemplateType,
    session: AsyncSession,
    raw_rows: list[dict],
    batch: DataIngestionBatch,
    user_id: UUID,
    merge_rows: dict[int, str] | None = None,
) -> dict:
    """Deserialise raw JSONB dicts and load them using the correct loader.

    raw_rows must have skip-row filtering applied by the caller before passing.
    merge_rows is only meaningful for SUBSCRIPTIONS; it is ignored for all
    other template types.  Raises IngestionError for unknown types.
    """
    if template_type == TemplateType.BUSINESS_UNITS:
        typed = [ValidatedBusinessUnitRow(**r) for r in raw_rows]
        return await load_business_units(session, typed, batch, user_id)
    elif template_type == TemplateType.SUBSCRIPTIONS:
        typed = [ValidatedSubscriptionRow(**r) for r in raw_rows]
        return await load_subscriptions(session, typed, batch, user_id, merge_rows)
    elif template_type == TemplateType.USAGE_DATA:
        typed = [ValidatedUsageDataRow(**r) for r in raw_rows]
        return await load_usage_data(session, typed, batch, user_id)
    elif template_type == TemplateType.VENDOR_NOTES:
        typed = [ValidatedVendorNoteRow(**r) for r in raw_rows]
        return await load_vendor_notes(session, typed, batch, user_id)
    elif template_type == TemplateType.COST_UPDATE:
        typed = [ValidatedCostUpdateRow(**r) for r in raw_rows]
        return await load_cost_updates(session, typed, batch, user_id)
    elif template_type == TemplateType.USER_ASSIGNMENTS:
        typed = [ValidatedUserAssignmentRow(**r) for r in raw_rows]
        return await load_user_assignments(session, typed, batch, user_id)
    elif template_type == TemplateType.VENDOR_CONTACTS:
        typed = [ValidatedVendorContactRow(**r) for r in raw_rows]
        return await load_vendor_contacts(session, typed, batch, user_id)
    elif template_type == TemplateType.VENDOR_RELATIONSHIP_SCORES:
        typed = [ValidatedVendorRelationshipScoreRow(**r) for r in raw_rows]
        return await load_vendor_relationship_scores(session, typed, batch, user_id)
    elif template_type == TemplateType.CONTRACT_ENRICHMENT:
        typed = [ValidatedContractEnrichmentRow(**r) for r in raw_rows]
        return await load_contract_enrichment(session, typed, batch, user_id)
    elif template_type == TemplateType.SUBSCRIPTION_DEPENDENCIES:
        typed = [ValidatedSubscriptionDependencyRow(**r) for r in raw_rows]
        return await load_subscription_dependencies(session, typed, batch, user_id)
    elif template_type == TemplateType.VENDOR_CATALOG:
        typed = [ValidatedVendorCatalogRow(**r) for r in raw_rows]
        return await load_vendor_catalog(session, typed, batch, user_id)
    elif template_type == TemplateType.PRODUCT_CATALOG:
        typed = [ValidatedProductCatalogRow(**r) for r in raw_rows]
        return await load_product_catalog(session, typed, batch, user_id)
    elif template_type == TemplateType.VENDOR_SWITCHING_CONDITIONS:
        typed = [ValidatedVendorSwitchingConditionRow(**r) for r in raw_rows]
        return await load_vendor_switching_conditions(session, typed, batch, user_id)
    elif template_type == TemplateType.PRODUCT_COVERAGE:
        typed = [ValidatedProductCoverageRow(**r) for r in raw_rows]
        return await load_product_coverage(session, typed, batch, user_id)
    elif template_type == TemplateType.PRODUCT_CAPABILITIES:
        typed = [ValidatedProductCapabilityRow(**r) for r in raw_rows]
        return await load_product_capabilities(session, typed, batch, user_id)
    elif template_type == TemplateType.PRODUCT_DELIVERY_METHODS:
        typed = [ValidatedProductDeliveryMethodRow(**r) for r in raw_rows]
        return await load_product_delivery_methods(session, typed, batch, user_id)
    else:
        raise IngestionError(f"Unsupported template type: {template_type.value}")
