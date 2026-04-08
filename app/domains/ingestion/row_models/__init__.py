"""Typed row contracts between validators and loaders."""

from app.domains.ingestion.row_models.business_units import ValidatedBusinessUnitRow
from app.domains.ingestion.row_models.subscriptions import ValidatedSubscriptionRow
from app.domains.ingestion.row_models.usage_data import ValidatedUsageDataRow
from app.domains.ingestion.row_models.vendor_notes import ValidatedVendorNoteRow
from app.domains.ingestion.row_models.cost_update import ValidatedCostUpdateRow
from app.domains.ingestion.row_models.user_assignments import ValidatedUserAssignmentRow
from app.domains.ingestion.row_models.vendor_contacts import ValidatedVendorContactRow
from app.domains.ingestion.row_models.vendor_relationship_scores import ValidatedVendorRelationshipScoreRow
from app.domains.ingestion.row_models.contract_enrichment import ValidatedContractEnrichmentRow
from app.domains.ingestion.row_models.subscription_dependencies import ValidatedSubscriptionDependencyRow
from app.domains.ingestion.row_models.vendor_catalog import ValidatedVendorCatalogRow
from app.domains.ingestion.row_models.product_catalog import ValidatedProductCatalogRow
from app.domains.ingestion.row_models.vendor_switching_conditions import ValidatedVendorSwitchingConditionRow
from app.domains.ingestion.row_models.product_coverage import ValidatedProductCoverageRow
from app.domains.ingestion.row_models.product_capabilities import ValidatedProductCapabilityRow
from app.domains.ingestion.row_models.product_delivery_methods import ValidatedProductDeliveryMethodRow

__all__ = [
    "ValidatedBusinessUnitRow",
    "ValidatedSubscriptionRow",
    "ValidatedUsageDataRow",
    "ValidatedVendorNoteRow",
    "ValidatedCostUpdateRow",
    "ValidatedUserAssignmentRow",
    "ValidatedVendorContactRow",
    "ValidatedVendorRelationshipScoreRow",
    "ValidatedContractEnrichmentRow",
    "ValidatedSubscriptionDependencyRow",
    "ValidatedVendorCatalogRow",
    "ValidatedProductCatalogRow",
    "ValidatedVendorSwitchingConditionRow",
    "ValidatedProductCoverageRow",
    "ValidatedProductCapabilityRow",
    "ValidatedProductDeliveryMethodRow",
]
