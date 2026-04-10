"""Loader for VENDOR_CATALOG template — upserts Vendor records in the shared catalog.

Critical differences from tenant-scoped loaders:
  - Writes to the shared `vendors` table (no tenant_id, no RLS).
  - Requires PLATFORM_ADMIN role — checked before any DB writes.
  - FULL_REPLACE is intentionally blocked: the shared vendor catalog is
    referenced by FK from every tenant's subscriptions, contracts, and
    overlap analyses; a full replace would cascade-delete live tenant data.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import IngestionError
from app.domains.ingestion.models import DataIngestionBatch
from app.domains.ingestion.row_models.vendor_catalog import ValidatedVendorCatalogRow
from sqlalchemy import delete

from app.domains.vendors.models import Vendor, VendorSecondarySegment
from app.shared.enums import IngestionMode, SwitchingDifficulty


async def load_vendor_catalog(
    session: AsyncSession,
    rows: list[ValidatedVendorCatalogRow],
    batch: DataIngestionBatch,
    user_id: UUID,
) -> dict:
    """Upsert Vendor records from validated VENDOR_CATALOG rows.

    APPEND mode:
      - Rows with existing_vendor_id IS None → INSERT new Vendor.
      - Rows with existing_vendor_id IS NOT None → SKIP (increment vendors_skipped).

    INCREMENTAL_UPDATE mode:
      - Rows with existing_vendor_id IS None → INSERT new Vendor.
      - Rows with existing_vendor_id IS NOT None → UPDATE non-None fields only
        (None fields are omitted to preserve existing DB values — supports
        partial CSVs that update only procurement intelligence, for example).

    Returns:
        {"vendors_created": int, "vendors_updated": int, "vendors_skipped": int}
    """
    # ── PERMISSION CHECK — must be the very first check, before any DB writes ──
    from app.domains.tenants.models import UserAccount
    user = await session.get(UserAccount, user_id)
    if not user or user.role.role_name != "PLATFORM_ADMIN":
        raise IngestionError("VENDOR_CATALOG ingestion requires PLATFORM_ADMIN role")

    # ── FULL_REPLACE GUARD ────────────────────────────────────────────────────
    # FULL_REPLACE is intentionally not supported for the shared vendor catalog.
    # Deleting all vendors would cascade-break FK references from tenant
    # subscriptions, contracts, and overlap analyses across every tenant.
    # Use INCREMENTAL_UPDATE instead.
    if batch.ingestion_mode == IngestionMode.FULL_REPLACE:
        raise IngestionError(
            "FULL_REPLACE is not supported for VENDOR_CATALOG. "
            "Use INCREMENTAL_UPDATE to update existing vendors or APPEND to add new ones."
        )

    vendors_created = 0
    vendors_updated = 0
    vendors_skipped = 0

    for row in rows:
        if row.existing_vendor_id is None:
            # ── INSERT new Vendor ─────────────────────────────────────────────
            vendor = Vendor(
                vendor_name=row.vendor_name,
                vendor_type=row.vendor_type,
                primary_segment=row.primary_segment,
                market_sector=row.market_sector,
                primary_region=row.primary_region,
                vendor_aliases=row.vendor_aliases,
                is_active=row.is_active if row.is_active is not None else True,
                headquarters_country=row.headquarters_country,
                website_url=row.website_url,
                logo_url=row.logo_url,
                year_founded=row.year_founded,
                parent_company=row.parent_company,
                vendor_description=row.vendor_description,
                market_positioning=row.market_positioning,
                key_strengths=row.key_strengths,
                key_limitations=row.key_limitations,
                pricing_by_market_data=row.pricing_by_market_data,
                pricing_by_terminal=row.pricing_by_terminal,
                pricing_by_region=row.pricing_by_region,
                pricing_by_enterprise=row.pricing_by_enterprise,
                typical_discount_range_low=row.typical_discount_range_low,
                typical_discount_range_high=row.typical_discount_range_high,
                typical_annual_uplift_low=row.typical_annual_uplift_low,
                typical_annual_uplift_high=row.typical_annual_uplift_high,
                switching_difficulty=(
                    SwitchingDifficulty(row.switching_difficulty)
                    if row.switching_difficulty else None
                ),
                switching_difficulty_notes=row.switching_difficulty_notes,
                procurement_negotiation_leverage_notes=row.procurement_negotiation_leverage_notes,
                typical_annual_uplift_notes=row.typical_annual_uplift_notes,
                parent_vendor_id=row.parent_vendor_id,
            )
            session.add(vendor)
            await session.flush()
            if row.secondary_segments:
                for seg_code in row.secondary_segments:
                    session.add(VendorSecondarySegment(vendor_id=vendor.vendor_id, segment_code=seg_code))
                await session.flush()
            vendors_created += 1

        elif batch.ingestion_mode == IngestionMode.APPEND:
            # APPEND: skip existing vendors
            vendors_skipped += 1

        else:
            # INCREMENTAL_UPDATE: update non-None fields only
            existing = await session.get(Vendor, row.existing_vendor_id)
            if existing is None:
                # Race condition — vendor deleted between validation and load; skip.
                vendors_skipped += 1
                continue

            update: dict = {}

            # Always update these required fields when present
            update["vendor_type"] = row.vendor_type
            update["primary_segment"] = row.primary_segment

            # Optional fields — only include when not None (preserves DB value)
            if row.market_sector is not None:
                update["market_sector"] = row.market_sector
            if row.primary_region is not None:
                update["primary_region"] = row.primary_region
            if row.secondary_segments is not None:
                await session.execute(
                    delete(VendorSecondarySegment).where(
                        VendorSecondarySegment.vendor_id == existing.vendor_id
                    )
                )
                for seg_code in row.secondary_segments:
                    session.add(VendorSecondarySegment(vendor_id=existing.vendor_id, segment_code=seg_code))
            if row.vendor_aliases is not None:
                update["vendor_aliases"] = row.vendor_aliases
            if row.is_active is not None:
                update["is_active"] = row.is_active
            if row.headquarters_country is not None:
                update["headquarters_country"] = row.headquarters_country
            if row.website_url is not None:
                update["website_url"] = row.website_url
            if row.logo_url is not None:
                update["logo_url"] = row.logo_url
            if row.year_founded is not None:
                update["year_founded"] = row.year_founded
            if row.parent_company is not None:
                update["parent_company"] = row.parent_company
            if row.vendor_description is not None:
                update["vendor_description"] = row.vendor_description
            if row.market_positioning is not None:
                update["market_positioning"] = row.market_positioning
            if row.key_strengths is not None:
                update["key_strengths"] = row.key_strengths
            if row.key_limitations is not None:
                update["key_limitations"] = row.key_limitations
            if row.pricing_by_market_data is not None:
                update["pricing_by_market_data"] = row.pricing_by_market_data
            if row.pricing_by_terminal is not None:
                update["pricing_by_terminal"] = row.pricing_by_terminal
            if row.pricing_by_region is not None:
                update["pricing_by_region"] = row.pricing_by_region
            if row.pricing_by_enterprise is not None:
                update["pricing_by_enterprise"] = row.pricing_by_enterprise
            if row.typical_discount_range_low is not None:
                update["typical_discount_range_low"] = row.typical_discount_range_low
            if row.typical_discount_range_high is not None:
                update["typical_discount_range_high"] = row.typical_discount_range_high
            if row.typical_annual_uplift_low is not None:
                update["typical_annual_uplift_low"] = row.typical_annual_uplift_low
            if row.typical_annual_uplift_high is not None:
                update["typical_annual_uplift_high"] = row.typical_annual_uplift_high
            if row.switching_difficulty is not None:
                update["switching_difficulty"] = SwitchingDifficulty(row.switching_difficulty)
            if row.switching_difficulty_notes is not None:
                update["switching_difficulty_notes"] = row.switching_difficulty_notes
            if row.procurement_negotiation_leverage_notes is not None:
                update["procurement_negotiation_leverage_notes"] = row.procurement_negotiation_leverage_notes
            if row.typical_annual_uplift_notes is not None:
                update["typical_annual_uplift_notes"] = row.typical_annual_uplift_notes
            if row.parent_vendor_id is not None:
                update["parent_vendor_id"] = row.parent_vendor_id

            for attr, value in update.items():
                setattr(existing, attr, value)

            await session.flush()
            vendors_updated += 1

    return {
        "vendors_created": vendors_created,
        "vendors_updated": vendors_updated,
        "vendors_skipped": vendors_skipped,
    }
