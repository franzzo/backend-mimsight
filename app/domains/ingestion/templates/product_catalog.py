"""Column definitions and examples for the PRODUCT_CATALOG template.

This template upserts products in the shared `vendor_products` table.
Unlike all other ingestion templates, this writes to a non-tenant-scoped
shared table. Loading requires PLATFORM_ADMIN role.
"""

from app.domains.ingestion.templates.base import TAXONOMY_TEMPLATE_FACTORIES, ColumnDef
from app.shared.enums import TemplateType


def _build_product_catalog_columns(
    valid_taxonomy: dict[str, list[str]],
) -> list[ColumnDef]:
    """Build PRODUCT_CATALOG column definitions using live taxonomy values from DB."""
    product_categories = valid_taxonomy.get("product_categories", [])
    delivery_methods = valid_taxonomy.get("delivery_methods", [])
    pricing_models = valid_taxonomy.get("pricing_models", [])
    product_criticalities = valid_taxonomy.get("product_criticalities", [])
    embeddedness_indicators = valid_taxonomy.get("embeddedness_indicators", [])
    vendor_subsegments = valid_taxonomy.get("vendor_subsegments", [])
    update_frequency_values = valid_taxonomy.get("update_frequencies", [])

    return [
        # ── Identity ─────────────────────────────────────────────────────────────
        ColumnDef(
            "vendor_name", True, "text",
            "Must match an existing vendor in the vendor catalog; resolved to vendor_id during validation",
            label="Vendor Name",
        ),
        ColumnDef(
            "product_name", True, "text",
            "Match key for upsert within a vendor — uniqueness is (vendor_name, product_name)",
            label="Product Name",
        ),
        ColumnDef(
            "product_code", False, "text",
            "Short internal product code or SKU",
            label="Product Code",
        ),
        ColumnDef(
            "product_url", False, "text",
            'URL to the vendor product page e.g. "https://www.vendor.com/product"',
            label="Product URL",
        ),
        # ── Classification ────────────────────────────────────────────────────────
        ColumnDef(
            "product_category", True, "text",
            ", ".join(product_categories),
            label="Product Category",
            enum_values=tuple(product_categories),
        ),
        # ── Delivery & Pricing ───────────────────────────────────────────────────
        ColumnDef(
            "delivery_method", True, "text",
            (
                "Required when inserting a new product (NOT NULL in database); "
                "may be omitted when updating an existing product (existing value is preserved). "
                "Comma-separated list of delivery methods. "
                f"Valid values: {', '.join(delivery_methods)}. "
                'Example: "API,EXCEL_ADDIN"'
            ),
            label="Delivery Method",
        ),
        ColumnDef(
            "update_frequency", False, "text",
            ", ".join(update_frequency_values),
            label="Update Frequency",
            enum_values=tuple(update_frequency_values),
        ),
        ColumnDef(
            "pricing_model", False, "text",
            ", ".join(pricing_models),
            label="Pricing Model",
            enum_values=tuple(pricing_models),
        ),
        ColumnDef(
            "indicative_price_range", False, "text",
            'Free-text price range e.g. "$50K-$150K/year"',
            label="Indicative Price Range",
        ),
        # ── Content ──────────────────────────────────────────────────────────────
        ColumnDef(
            "product_description", False, "text",
            "Free-text description of the product",
            label="Product Description",
        ),
        ColumnDef(
            "target_user_group", False, "text",
            "Who typically uses this product e.g. Traders, Risk Managers, Analysts",
            label="Target User Group",
        ),
        # ── Taxonomy (Phases 1–4) ─────────────────────────────────────────────────
        ColumnDef(
            "product_criticality", False, "text",
            ", ".join(product_criticalities),
            label="Product Criticality",
            enum_values=tuple(product_criticalities),
        ),
        ColumnDef(
            "embeddedness_indicators", False, "text",
            (
                "Comma-separated embeddedness indicators. "
                f"Valid values: {', '.join(embeddedness_indicators)}. "
                'Example: "API_INTEGRATED,USED_IN_TRADING_MODEL"'
            ),
            label="Embeddedness Indicators",
        ),
        ColumnDef(
            "product_subsegment", False, "text",
            (
                "Taxonomy Layer B — subsegment within the vendor's primary market segment. "
                f"Valid values: {', '.join(vendor_subsegments)}."
            ),
            label="Product Subsegment",
            enum_values=tuple(vendor_subsegments),
        ),
        # ── Status ───────────────────────────────────────────────────────────────
        ColumnDef(
            "is_active", False, "boolean",
            "TRUE/FALSE — defaults to TRUE on INSERT if omitted; set FALSE to deactivate a product",
            label="Is Active",
        ),
    ]


PRODUCT_CATALOG_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "product_code": "ARG-CRU-001",
        "product_category": "PRICE_ASSESSMENT",
        "delivery_method": "WEB_PLATFORM,API,EXCEL_ADDIN",
        "update_frequency": "DAILY",
        "pricing_model": "PER_DATASET",
        "indicative_price_range": "$30K-$80K/year",
        "product_url": "https://www.argusmedia.com/en/oil/argus-crude",
        "product_description": "Daily crude oil price assessments covering global benchmark grades",
        "target_user_group": "Crude Traders, Procurement, Risk",
        "product_criticality": "CONTRACT_BENCHMARK",
        "embeddedness_indicators": "API_INTEGRATED,USED_IN_TRADING_MODEL",
        "is_active": "TRUE",
    },
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "product_code": "BBG-TERM",
        "product_category": "TERMINAL_PLATFORM",
        "delivery_method": "TERMINAL,EXCEL_ADDIN,MOBILE_APP",
        "update_frequency": "REAL_TIME",
        "pricing_model": "PER_SEAT",
        "indicative_price_range": "$24K-$27K/seat/year",
        "product_url": "https://www.bloomberg.com/professional/products/bloomberg-terminal/",
        "product_description": "All-in-one terminal for financial data, news, analytics and messaging",
        "target_user_group": "Traders, Portfolio Managers, Risk Managers",
        "product_criticality": "OPERATIONAL_SIGNAL",
        "embeddedness_indicators": "USED_IN_TRADING_MODEL,USED_IN_RISK_REPORTING,USED_IN_BOARD_REPORTING",
        "is_active": "TRUE",
    },
]


def _product_catalog_factory(
    valid_taxonomy: dict[str, list[str]],
) -> tuple[list[ColumnDef], list[dict[str, str]]]:
    return _build_product_catalog_columns(valid_taxonomy), PRODUCT_CATALOG_EXAMPLES


TAXONOMY_TEMPLATE_FACTORIES[TemplateType.PRODUCT_CATALOG] = _product_catalog_factory
