"""Template subpackage for the ingestion domain.

Importing this package registers all template types into TEMPLATE_REGISTRY.
"""

# Import template modules to trigger TEMPLATE_REGISTRY population
import app.domains.ingestion.templates.business_units    # noqa: F401
import app.domains.ingestion.templates.subscriptions    # noqa: F401
import app.domains.ingestion.templates.usage_data       # noqa: F401
import app.domains.ingestion.templates.vendor_notes     # noqa: F401
import app.domains.ingestion.templates.cost_update      # noqa: F401
import app.domains.ingestion.templates.user_assignments  # noqa: F401
import app.domains.ingestion.templates.vendor_contacts    # noqa: F401
import app.domains.ingestion.templates.vendor_relationship_scores  # noqa: F401
import app.domains.ingestion.templates.contract_enrichment         # noqa: F401
import app.domains.ingestion.templates.subscription_dependencies   # noqa: F401
import app.domains.ingestion.templates.vendor_catalog              # noqa: F401
import app.domains.ingestion.templates.product_catalog             # noqa: F401
import app.domains.ingestion.templates.vendor_switching_conditions  # noqa: F401
import app.domains.ingestion.templates.product_coverage             # noqa: F401
import app.domains.ingestion.templates.product_capabilities         # noqa: F401
import app.domains.ingestion.templates.product_delivery_methods     # noqa: F401

from app.domains.ingestion.templates.base import (
    ColumnDef,
    TEMPLATE_REGISTRY,
    generate_template_csv,
    generate_template_xlsx,
    get_column_defs,
    get_required_columns,
    get_template_headers,
)

__all__ = [
    "ColumnDef",
    "TEMPLATE_REGISTRY",
    "generate_template_csv",
    "generate_template_xlsx",
    "get_column_defs",
    "get_required_columns",
    "get_template_headers",
]
