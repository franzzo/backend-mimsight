"""Repository layer for Contract, Subscription, SubscriptionCostHistory, SubscriptionUserAssignment.

All SQL lives here.
"""

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from decimal import Decimal

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.domains.contracts.models import (
    Contract,
    ContractClause,
    ContractEscalationTerm,
    Subscription,
    SubscriptionCostComponent,
    SubscriptionCostHistory,
    SubscriptionDependency,
    SubscriptionUserAssignment,
)
from app.domains.contracts.schemas import BUAllocationMatrixRead, ContractOwnershipHistoryEntryRead, OfficeLocationMatrixRead
from app.domains.ingestion.models import AuditLog  # cross-domain JOIN dependency
from app.domains.costs.models import TenantFxRate  # cross-domain JOIN dependency
from app.domains.tenants.models import BusinessUnit, UserAccount  # cross-domain JOIN dependency
from app.domains.taxonomy.models import TaxonomyCriticality, TaxonomyRatingLevel  # cross-domain JOIN dependency
from app.domains.portfolio_insights.models import TenantEmbeddednessSubscriptionOverride, TenantSubscriptionEmbeddedness  # cross-domain JOIN dependency
from app.domains.vendors.models import (  # cross-domain JOIN dependency
    ProductCommodityCoverage,
    Vendor,
    VendorProduct,
)

CONTRACT_SORT_COLUMNS = {
    "contract_reference": Contract.contract_reference,
    "contract_status": Contract.contract_status,
    "contract_start_date": Contract.contract_start_date,
    "contract_end_date": Contract.contract_end_date,
    "annual_contract_value": Contract.annual_contract_value,
    "created_at": Contract.created_at,
}

SUBSCRIPTION_SORT_COLUMNS = {
    "start_date": Subscription.start_date,
    "end_date": Subscription.end_date,
    "annual_cost": Subscription.annual_cost,
    "subscription_status": Subscription.subscription_status,
    "created_at": Subscription.created_at,
    "pricing_model": Subscription.pricing_model,
    "license_structure": Subscription.license_structure,
}


# ─── Contract ───────────────────────────────────────────────────────────────


async def list_contracts(
    session: AsyncSession,
    *,
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_id: UUID | None = None,
    status: str | None = None,
    end_date_from: date | None = None,
    end_date_to: date | None = None,
    bu_ids: list[UUID] | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[Contract], int]:
    base = select(Contract).where(Contract.deleted_at.is_(None))
    count_q = select(func.count()).select_from(Contract).where(
        Contract.deleted_at.is_(None)
    )

    # BU scoping: filter contracts that have at least one subscription in the user's BU scope
    if bu_ids is not None:
        bu_filter = (
            select(Subscription.contract_id)
            .where(
                Subscription.deleted_at.is_(None),
                Subscription.business_unit_id.in_(bu_ids),
            )
            .distinct()
        )
        base = base.where(Contract.contract_id.in_(bu_filter))
        count_q = count_q.where(Contract.contract_id.in_(bu_filter))

    if vendor_id:
        base = base.where(Contract.vendor_id == vendor_id)
        count_q = count_q.where(Contract.vendor_id == vendor_id)

    if status:
        base = base.where(Contract.contract_status == status)
        count_q = count_q.where(Contract.contract_status == status)

    if end_date_from:
        base = base.where(Contract.contract_end_date >= end_date_from)
        count_q = count_q.where(Contract.contract_end_date >= end_date_from)

    if end_date_to:
        base = base.where(Contract.contract_end_date <= end_date_to)
        count_q = count_q.where(Contract.contract_end_date <= end_date_to)

    if search:
        pattern = f"%{search}%"
        vendor_name_match = (
            select(Vendor.vendor_id)
            .where(
                Vendor.vendor_id == Contract.vendor_id,
                Vendor.vendor_name.ilike(pattern),
            )
            .exists()
        )
        filt = or_(
            Contract.contract_reference.ilike(pattern),
            Contract.contract_notes.ilike(pattern),
            vendor_name_match,
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    sort_col = CONTRACT_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = Contract.contract_end_date.asc()

    total = (await session.execute(count_q)).scalar_one()
    q = base.order_by(order)
    if limit is not None:
        q = q.limit(limit).offset(offset)
    result = await session.execute(q)
    return list(result.scalars().all()), total


async def get_contract_by_id(
    session: AsyncSession, contract_id: UUID
) -> Contract | None:
    result = await session.execute(
        select(Contract).where(
            Contract.contract_id == contract_id,
            Contract.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_contract(session: AsyncSession, contract: Contract) -> Contract:
    session.add(contract)
    await session.flush()
    result = await session.execute(select(Contract).where(Contract.contract_id == contract.contract_id))
    return result.scalar_one()


async def update_contract(
    session: AsyncSession, contract: Contract, data: dict
) -> Contract:
    for key, value in data.items():
        setattr(contract, key, value)
    await session.flush()
    await session.refresh(contract)
    return contract


# ─── Subscription ───────────────────────────────────────────────────────────


async def list_subscriptions(
    session: AsyncSession,
    *,
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
    vendor_id: UUID | None = None,
    business_unit_id: UUID | None = None,
    status: str | None = None,
    product_id: UUID | None = None,
    contract_id: UUID | None = None,
    bu_ids: list[UUID] | None = None,
    embeddedness_level: str | None = None,
    pricing_model: str | None = None,
    license_structure: str | None = None,
    end_date_to: date | None = None,
    criticality: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[Subscription], int]:
    base = select(Subscription).where(Subscription.deleted_at.is_(None))
    count_q = select(func.count()).select_from(Subscription).where(
        Subscription.deleted_at.is_(None)
    )

    if contract_id:
        base = base.where(Subscription.contract_id == contract_id)
        count_q = count_q.where(Subscription.contract_id == contract_id)

    if bu_ids is not None:
        base = base.where(Subscription.business_unit_id.in_(bu_ids))
        count_q = count_q.where(Subscription.business_unit_id.in_(bu_ids))

    if business_unit_id:
        base = base.where(Subscription.business_unit_id == business_unit_id)
        count_q = count_q.where(Subscription.business_unit_id == business_unit_id)

    if status:
        base = base.where(Subscription.subscription_status == status)
        count_q = count_q.where(Subscription.subscription_status == status)

    if product_id:
        base = base.where(Subscription.product_id == product_id)
        count_q = count_q.where(Subscription.product_id == product_id)

    if vendor_id:
        # Join through contract to filter by vendor
        base = base.join(Contract, Subscription.contract_id == Contract.contract_id).where(
            Contract.vendor_id == vendor_id
        )
        count_q = count_q.join(
            Contract, Subscription.contract_id == Contract.contract_id
        ).where(Contract.vendor_id == vendor_id)

    if search:
        pattern = f"%{search}%"
        # Correlated EXISTS subqueries avoid join conflicts with the vendor_id filter above.
        # Subscription displays as "vendor_name — product_name" so both names must be searchable.
        vendor_name_match = (
            select(Contract.contract_id)
            .join(Vendor, Contract.vendor_id == Vendor.vendor_id)
            .where(
                Contract.contract_id == Subscription.contract_id,
                Vendor.vendor_name.ilike(pattern),
            )
            .exists()
        )
        product_name_match = (
            select(VendorProduct.product_id)
            .where(
                VendorProduct.product_id == Subscription.product_id,
                VendorProduct.product_name.ilike(pattern),
            )
            .exists()
        )
        filt = or_(
            vendor_name_match,
            product_name_match,
            Subscription.notes.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    if pricing_model is not None:
        base = base.where(Subscription.pricing_model == pricing_model)
        count_q = count_q.where(Subscription.pricing_model == pricing_model)

    if license_structure is not None:
        base = base.where(Subscription.license_structure == license_structure)
        count_q = count_q.where(Subscription.license_structure == license_structure)

    if end_date_to is not None:
        base = base.where(Subscription.end_date <= end_date_to)
        count_q = count_q.where(Subscription.end_date <= end_date_to)

    if criticality:
        # Correlated EXISTS subquery: COALESCE(subscription override, product default)
        crit_match = (
            select(VendorProduct.product_id)
            .where(
                VendorProduct.product_id == Subscription.product_id,
                func.coalesce(Subscription.criticality_override, VendorProduct.product_criticality) == criticality,
            )
            .exists()
        )
        base = base.where(crit_match)
        count_q = count_q.where(crit_match)

    if embeddedness_level:
        # Same two-tier resolution as the column: tenant override wins, platform default fallback.
        embed_filter = text("""
            :embed_level = (
                SELECT
                    CASE WHEN COUNT(*) = 0 THEN NULL
                    WHEN SUM(tei.numeric_value * CASE COALESCE(teso.rating_override, per.rating_code, 'LOW')
                            WHEN 'HIGH' THEN 3.0 WHEN 'MEDIUM' THEN 2.0 ELSE 1.0 END)
                         / NULLIF(SUM(tei.numeric_value) * 3.0, 0) * 12 >= 9 THEN 'HIGH'
                    WHEN SUM(tei.numeric_value * CASE COALESCE(teso.rating_override, per.rating_code, 'LOW')
                            WHEN 'HIGH' THEN 3.0 WHEN 'MEDIUM' THEN 2.0 ELSE 1.0 END)
                         / NULLIF(SUM(tei.numeric_value) * 3.0, 0) * 12 >= 6 THEN 'MEDIUM'
                    ELSE 'LOW' END
                FROM taxonomy_embeddedness_indicators tei
                LEFT JOIN product_embeddedness_ratings per
                    ON per.product_id     = subscriptions.product_id
                   AND per.indicator_code = tei.code
                   AND per.deleted_at IS NULL
                LEFT JOIN tenant_embeddedness_subscription_overrides teso
                    ON teso.subscription_id = subscriptions.subscription_id
                   AND teso.indicator_code  = tei.code
                   AND teso.deleted_at IS NULL
                WHERE tei.is_active = true
            )
        """).bindparams(embed_level=embeddedness_level)
        base = base.where(embed_filter)
        count_q = count_q.where(embed_filter)

    sort_col = SUBSCRIPTION_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = Subscription.start_date.desc()

    total = (await session.execute(count_q)).scalar_one()
    q = base.order_by(order)
    if limit is not None:
        q = q.limit(limit).offset(offset)
    result = await session.execute(q)
    return list(result.scalars().all()), total


async def get_subscription_by_id(
    session: AsyncSession, subscription_id: UUID
) -> Subscription | None:
    result = await session.execute(
        select(Subscription).where(
            Subscription.subscription_id == subscription_id,
            Subscription.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_subscription(
    session: AsyncSession, subscription: Subscription
) -> Subscription:
    session.add(subscription)
    await session.flush()
    result = await session.execute(select(Subscription).where(Subscription.subscription_id == subscription.subscription_id))
    return result.scalar_one()


async def update_subscription(
    session: AsyncSession, subscription: Subscription, data: dict
) -> Subscription:
    for key, value in data.items():
        setattr(subscription, key, value)
    await session.flush()
    await session.refresh(subscription)
    return subscription


async def get_subscription_cross_domain_names(
    session: AsyncSession, subscription_id: UUID
) -> dict:
    """Return cross-domain name fields for a subscription via explicit JOINs.

    vendor_id is now a real column on Subscription — not fetched here.
    Returns: vendor_name, product_name, business_unit_name, highest_criticality,
    highest_embeddedness_label.

    highest_criticality — two-tier resolution:
      Tier 1 (tenant override): subscription.criticality_override if explicitly set.
      Tier 2 (platform default): lowest display_order dependency criticality.

    highest_embeddedness_label — two-tier resolution (mirrors portfolio card):
      Tier 1 (tenant override): tenant_embeddedness_subscription_overrides.rating_override
      Tier 2 (platform default): product_embeddedness_ratings.rating_code
      Weighted by taxonomy_embeddedness_indicators.numeric_value.
      Tenant override wins when set; platform default is the fallback.
    """
    platform_criticality_subq = (
        select(SubscriptionDependency.criticality)
        .join(
            TaxonomyCriticality,
            TaxonomyCriticality.code == SubscriptionDependency.criticality,
        )
        .where(
            SubscriptionDependency.subscription_id == subscription_id,
            SubscriptionDependency.deleted_at.is_(None),
            TaxonomyCriticality.deleted_at.is_(None),
        )
        .order_by(TaxonomyCriticality.display_order.asc())
        .limit(1)
        .scalar_subquery()
    )

    result = await session.execute(
        select(
            Vendor.vendor_name,
            VendorProduct.product_name,
            BusinessUnit.unit_name,
            func.coalesce(
                Subscription.criticality_override,
                platform_criticality_subq,
            ).label("highest_criticality"),
            Contract.payment_frequency,
        )
        .select_from(Subscription)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .join(Vendor, Vendor.vendor_id == Subscription.vendor_id)
        .join(BusinessUnit, BusinessUnit.business_unit_id == Subscription.business_unit_id)
        .join(Contract, Contract.contract_id == Subscription.contract_id)
        .where(Subscription.subscription_id == subscription_id)
    )
    row = result.one_or_none()
    if row is None:
        return {
            "vendor_name": None,
            "product_name": None,
            "business_unit_name": None,
            "highest_criticality": None,
            "highest_embeddedness_label": None,
            "payment_frequency": None,
        }

    # Two-tier resolution — tenant override wins, platform default is fallback.
    # Tier 1 (tenant): tenant_embeddedness_subscription_overrides.rating_override
    # Tier 2 (platform): product_embeddedness_ratings.rating_code
    # Weighted by taxonomy_embeddedness_indicators.numeric_value.
    # HIGH >= 9, MEDIUM >= 6, LOW < 6 — mirrors scoring/embeddedness.py thresholds.
    embed_row = await session.execute(
        text("""
            SELECT
                CASE WHEN COUNT(*) = 0 THEN NULL
                WHEN SUM(tei.numeric_value * CASE COALESCE(teso.rating_override, per.rating_code, 'LOW')
                        WHEN 'HIGH' THEN 3.0 WHEN 'MEDIUM' THEN 2.0 ELSE 1.0 END)
                     / NULLIF(SUM(tei.numeric_value) * 3.0, 0) * 12 >= 9 THEN 'HIGH'
                WHEN SUM(tei.numeric_value * CASE COALESCE(teso.rating_override, per.rating_code, 'LOW')
                        WHEN 'HIGH' THEN 3.0 WHEN 'MEDIUM' THEN 2.0 ELSE 1.0 END)
                     / NULLIF(SUM(tei.numeric_value) * 3.0, 0) * 12 >= 6 THEN 'MEDIUM'
                ELSE 'LOW' END
            FROM taxonomy_embeddedness_indicators tei
            LEFT JOIN product_embeddedness_ratings per
                ON per.product_id = (
                    SELECT product_id FROM subscriptions
                    WHERE subscription_id = CAST(:sid AS uuid)
                )
               AND per.indicator_code = tei.code
               AND per.deleted_at IS NULL
            LEFT JOIN tenant_embeddedness_subscription_overrides teso
                ON teso.subscription_id = CAST(:sid AS uuid)
               AND teso.indicator_code  = tei.code
               AND teso.deleted_at IS NULL
            WHERE tei.is_active = true
        """).bindparams(sid=str(subscription_id))
    )
    embed_result = embed_row.one_or_none()
    highest_embeddedness_label = embed_result[0] if embed_result else None

    return {
        "vendor_name": row[0],
        "product_name": row[1],
        "business_unit_name": row[2],
        "highest_criticality": row[3],
        "payment_frequency": row[4],
        "highest_embeddedness_label": highest_embeddedness_label,
    }


async def get_subscription_product_pricing_defaults(
    session: AsyncSession, contract_id: UUID
) -> list[dict]:
    """Return subscription pricing/license vs. product catalog defaults for a contract.

    Used to detect tenant-negotiated deviations from the product catalog default
    (advisory warning at renewal time).  Returns one dict per active subscription:
    {subscription_id, pricing_model, license_structure, product_pricing_model,
     product_license_structure}.
    """
    rows = await session.execute(
        select(
            Subscription.subscription_id,
            Subscription.pricing_model,
            Subscription.license_structure,
            VendorProduct.pricing_model.label("product_pricing_model"),
            VendorProduct.license_structure.label("product_license_structure"),
            VendorProduct.product_name,
        )
        .select_from(Subscription)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
        )
    )
    return [
        {
            "subscription_id": row.subscription_id,
            "pricing_model": row.pricing_model,
            "license_structure": row.license_structure,
            "product_pricing_model": row.product_pricing_model,
            "product_license_structure": row.product_license_structure,
            "product_name": row.product_name,
        }
        for row in rows
    ]


async def get_subscription_names_batch(
    session: AsyncSession, subscription_ids: list[UUID]
) -> dict[UUID, dict]:
    """Return vendor_name, product_name, business_unit_name for a batch of subscriptions.

    Single JOIN query for all IDs — callers use this instead of per-subscription
    hybrid_property traversals.  Returns {subscription_id: {vendor_name, product_name,
    business_unit_name}}.  Missing IDs map to all-None dicts.
    """
    if not subscription_ids:
        return {}
    rows = await session.execute(
        select(
            Subscription.subscription_id,
            Vendor.vendor_name,
            VendorProduct.product_name,
            BusinessUnit.unit_name,
        )
        .select_from(Subscription)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .join(Vendor, Vendor.vendor_id == Subscription.vendor_id)
        .join(BusinessUnit, BusinessUnit.business_unit_id == Subscription.business_unit_id)
        .where(Subscription.subscription_id.in_(subscription_ids))
    )
    return {
        row.subscription_id: {
            "vendor_name": row.vendor_name,
            "product_name": row.product_name,
            "business_unit_name": row.unit_name,
        }
        for row in rows
    }


async def get_payment_frequencies_batch(
    session: AsyncSession, subscription_ids: list[UUID]
) -> dict[UUID, str | None]:
    """Return payment_frequency for a batch of subscriptions via their contracts."""
    if not subscription_ids:
        return {}
    rows = await session.execute(
        select(Subscription.subscription_id, Contract.payment_frequency)
        .select_from(Subscription)
        .join(Contract, Contract.contract_id == Subscription.contract_id)
        .where(Subscription.subscription_id.in_(subscription_ids))
    )
    return {row.subscription_id: row.payment_frequency for row in rows}


async def get_subscription_license_structures_batch(
    session: AsyncSession, subscription_ids: list[UUID]
) -> dict[UUID, str | None]:
    """Return license_structure for a batch of subscriptions.

    Single SELECT on subscriptions — no JOIN needed (license_structure is a direct column).
    Returns {subscription_id: license_structure | None}. Missing IDs are absent from result.
    """
    if not subscription_ids:
        return {}
    rows = await session.execute(
        select(Subscription.subscription_id, Subscription.license_structure)
        .where(Subscription.subscription_id.in_(subscription_ids))
    )
    return {row.subscription_id: row.license_structure for row in rows}


async def get_subscription_vendor_ids_batch(
    session: AsyncSession, subscription_ids: list[UUID]
) -> dict[UUID, UUID | None]:
    """Return vendor_id for a batch of subscriptions.

    vendor_id is a direct column on Subscription — no JOIN needed.
    Returns {subscription_id: vendor_id | None}. Missing IDs are absent from result.
    """
    if not subscription_ids:
        return {}
    rows = await session.execute(
        select(Subscription.subscription_id, Subscription.vendor_id)
        .where(Subscription.subscription_id.in_(subscription_ids))
    )
    return {row.subscription_id: row.vendor_id for row in rows}


async def get_contract_cross_domain_names(
    session: AsyncSession, contract_id: UUID
) -> dict:
    """Return cross-domain fields for a contract via explicit JOINs.

    Replaces hybrid_property traversals removed from Contract model.
    Returns: vendor_name, backup_owner_name.
    """
    result = await session.execute(
        select(
            Vendor.vendor_name,
            UserAccount.full_name,
        )
        .select_from(Contract)
        .join(Vendor, Vendor.vendor_id == Contract.vendor_id)
        .outerjoin(UserAccount, UserAccount.user_id == Contract.backup_owner_id)
        .where(Contract.contract_id == contract_id)
    )
    row = result.one_or_none()
    if row is None:
        return {"vendor_name": None, "backup_owner_name": None}
    return {"vendor_name": row[0], "backup_owner_name": row[1]}


async def get_dependency_cross_domain_names(
    session: AsyncSession, dependency_id: UUID
) -> dict:
    """Return cross-domain fields for a subscription dependency via explicit JOINs.

    Returns: subscription_name, alternative_subscription_name, business_unit_name,
    assessor_name.  Uses aliased tables for the two subscription paths.
    """
    sub1 = aliased(Subscription)
    sub2 = aliased(Subscription)
    vp1 = aliased(VendorProduct)
    vp2 = aliased(VendorProduct)
    result = await session.execute(
        select(
            vp1.product_name,
            vp2.product_name,
            BusinessUnit.unit_name,
            UserAccount.full_name,
        )
        .select_from(SubscriptionDependency)
        .join(sub1, sub1.subscription_id == SubscriptionDependency.subscription_id)
        .join(vp1, vp1.product_id == sub1.product_id)
        .outerjoin(sub2, sub2.subscription_id == SubscriptionDependency.alternative_subscription_id)
        .outerjoin(vp2, vp2.product_id == sub2.product_id)
        .outerjoin(BusinessUnit, BusinessUnit.business_unit_id == SubscriptionDependency.dependent_business_unit_id)
        .join(UserAccount, UserAccount.user_id == SubscriptionDependency.assessed_by)
        .where(SubscriptionDependency.dependency_id == dependency_id)
    )
    row = result.one_or_none()
    if row is None:
        return {
            "subscription_name": None,
            "alternative_subscription_name": None,
            "business_unit_name": None,
            "assessor_name": None,
        }
    return {
        "subscription_name": row[0],
        "alternative_subscription_name": row[1],
        "business_unit_name": row[2],
        "assessor_name": row[3],
    }


async def get_subscription_product_vendor_names(
    session: AsyncSession, subscription_id: UUID
) -> dict:
    """Return vendor_id, product_name, vendor_name for a subscription via explicit JOINs.

    All cost components under a subscription share the same product/vendor — call once.
    """
    result = await session.execute(
        select(
            VendorProduct.vendor_id,
            VendorProduct.product_name,
            Vendor.vendor_name,
        )
        .select_from(Subscription)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .join(Vendor, Vendor.vendor_id == VendorProduct.vendor_id)
        .where(Subscription.subscription_id == subscription_id)
    )
    row = result.one_or_none()
    if row is None:
        return {"vendor_id": None, "product_name": None, "vendor_name": None}
    return {"vendor_id": row[0], "product_name": row[1], "vendor_name": row[2]}


async def get_user_assignment_cross_domain_names(
    session: AsyncSession, assignment_id: UUID
) -> dict:
    """Return cross-domain fields for a user assignment via explicit JOINs.

    Returns: subscription_product_name (via subscription → vendor_products),
             business_unit_name (via business_units, nullable).
    """
    result = await session.execute(
        select(
            VendorProduct.product_name,
            BusinessUnit.unit_name,
        )
        .select_from(SubscriptionUserAssignment)
        .join(Subscription, Subscription.subscription_id == SubscriptionUserAssignment.subscription_id)
        .join(VendorProduct, VendorProduct.product_id == Subscription.product_id)
        .outerjoin(
            BusinessUnit,
            BusinessUnit.business_unit_id == SubscriptionUserAssignment.business_unit_id,
        )
        .where(SubscriptionUserAssignment.assignment_id == assignment_id)
    )
    row = result.one_or_none()
    if row is None:
        return {"subscription_product_name": None, "business_unit_name": None}
    return {"subscription_product_name": row[0], "business_unit_name": row[1]}


async def count_active_subscriptions_for_contract(
    session: AsyncSession, contract_id: UUID
) -> int:
    """Count active (non-deleted) subscriptions under a specific contract."""
    result = await session.execute(
        select(func.count())
        .select_from(Subscription)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    return result.scalar_one()


async def count_active_subscriptions_for_tenant(
    session: AsyncSession, *, for_update: bool = False
) -> int:
    """Count active (non-deleted) subscriptions. RLS scopes to current tenant.

    Pass for_update=True when checking before create to prevent race conditions.
    """
    q = (
        select(func.count())
        .select_from(Subscription)
        .where(Subscription.deleted_at.is_(None))
    )
    if for_update:
        q = q.with_for_update()
    result = await session.execute(q)
    return result.scalar_one()


# ─── SubscriptionCostHistory ────────────────────────────────────────────────


async def list_cost_history(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[SubscriptionCostHistory], int]:
    base = select(SubscriptionCostHistory).where(
        SubscriptionCostHistory.subscription_id == subscription_id
    )
    count_q = (
        select(func.count())
        .select_from(SubscriptionCostHistory)
        .where(SubscriptionCostHistory.subscription_id == subscription_id)
    )

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(SubscriptionCostHistory.period_start.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), total


async def create_cost_history(
    session: AsyncSession, entry: SubscriptionCostHistory
) -> SubscriptionCostHistory:
    session.add(entry)
    await session.flush()
    result = await session.execute(select(SubscriptionCostHistory).where(SubscriptionCostHistory.cost_history_id == entry.cost_history_id))
    return result.scalar_one()


# ─── SubscriptionUserAssignment ─────────────────────────────────────────────


async def list_user_assignments_by_subscription(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    include_removed: bool = False,
    business_unit_id: UUID | None = None,
    office_location: str | None = None,
) -> tuple[list[SubscriptionUserAssignment], int]:
    """List user assignments for a subscription, optionally filtered by business unit or office location."""
    base = select(SubscriptionUserAssignment).where(
        SubscriptionUserAssignment.subscription_id == subscription_id,
        SubscriptionUserAssignment.deleted_at.is_(None),
    )
    count_q = (
        select(func.count())
        .select_from(SubscriptionUserAssignment)
        .where(
            SubscriptionUserAssignment.subscription_id == subscription_id,
            SubscriptionUserAssignment.deleted_at.is_(None),
        )
    )

    if business_unit_id is not None:
        base = base.where(SubscriptionUserAssignment.business_unit_id == business_unit_id)
        count_q = count_q.where(SubscriptionUserAssignment.business_unit_id == business_unit_id)

    if office_location is not None:
        base = base.where(SubscriptionUserAssignment.user_office_location == office_location)
        count_q = count_q.where(SubscriptionUserAssignment.user_office_location == office_location)

    if not include_removed:
        base = base.where(SubscriptionUserAssignment.removed_date.is_(None))
        count_q = count_q.where(SubscriptionUserAssignment.removed_date.is_(None))

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(SubscriptionUserAssignment.assigned_date.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), total


async def get_user_assignment(
    session: AsyncSession, assignment_id: UUID
) -> SubscriptionUserAssignment | None:
    """Get a single user assignment by ID."""
    stmt = select(SubscriptionUserAssignment).where(
        SubscriptionUserAssignment.assignment_id == assignment_id,
        SubscriptionUserAssignment.deleted_at.is_(None),
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_assignment_by_key_any(
    session: AsyncSession,
    tenant_id: UUID,
    subscription_id: UUID,
    user_identifier: str,
) -> SubscriptionUserAssignment | None:
    """Look up an assignment for (tenant_id, subscription_id, user_identifier)
    including soft-deleted rows.

    Used by the create write path so a previously-removed assignment gets
    resurrected instead of inserting a new row — the partial unique index only
    allows one *active* row per (tenant_id, subscription_id, user_identifier),
    but a soft-deleted row for that triple may already exist.
    """
    result = await session.execute(
        select(SubscriptionUserAssignment).where(
            SubscriptionUserAssignment.tenant_id == tenant_id,
            SubscriptionUserAssignment.subscription_id == subscription_id,
            SubscriptionUserAssignment.user_identifier == user_identifier,
        )
    )
    return result.scalar_one_or_none()


async def create_user_assignment(
    session: AsyncSession, assignment: SubscriptionUserAssignment
) -> SubscriptionUserAssignment:
    """Create a new user assignment."""
    session.add(assignment)
    await session.flush()
    result = await session.execute(select(SubscriptionUserAssignment).where(SubscriptionUserAssignment.assignment_id == assignment.assignment_id))
    return result.scalar_one()


async def update_user_assignment(
    session: AsyncSession, assignment: SubscriptionUserAssignment
) -> SubscriptionUserAssignment:
    """Update an existing user assignment."""
    await session.flush()
    await session.refresh(assignment)
    return assignment


async def delete_user_assignment(
    session: AsyncSession, assignment: SubscriptionUserAssignment
) -> None:
    """Soft-delete a user assignment."""
    assignment.deleted_at = datetime.now(timezone.utc)
    await session.flush()


async def get_dormant_users(
    session: AsyncSession,
    subscription_id: UUID,
    days_threshold: int = 90,
) -> list[SubscriptionUserAssignment]:
    """Get users who haven't accessed the subscription in N days.

    Args:
        subscription_id: The subscription to check
        days_threshold: Number of days of inactivity to consider dormant

    Returns:
        List of dormant user assignments
    """

    threshold_date = date.today() - timedelta(days=days_threshold)

    stmt = select(SubscriptionUserAssignment).where(
        SubscriptionUserAssignment.subscription_id == subscription_id,
        SubscriptionUserAssignment.deleted_at.is_(None),
        SubscriptionUserAssignment.removed_date.is_(None),
        or_(
            SubscriptionUserAssignment.last_access_date.is_(None),
            SubscriptionUserAssignment.last_access_date < threshold_date,
        ),
    )

    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_user_across_subscriptions(
    session: AsyncSession,
    user_identifier: str,
    tenant_id: UUID,
) -> list[SubscriptionUserAssignment]:
    """Get all subscription assignments for a specific user.

    Args:
        user_identifier: The user's identifier
        tenant_id: The tenant ID for multi-tenancy filtering

    Returns:
        List of all subscriptions this user is assigned to
    """
    stmt = select(SubscriptionUserAssignment).where(
        SubscriptionUserAssignment.user_identifier == user_identifier,
        SubscriptionUserAssignment.tenant_id == tenant_id,
        SubscriptionUserAssignment.deleted_at.is_(None),
        SubscriptionUserAssignment.removed_date.is_(None),
    )

    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_bu_allocation_matrix(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    fx_map: dict[str, Decimal],
    reporting_currency: str,
    commodity_category: str | None = None,
    vendor_name: str | None = None,
    product_category: str | None = None,
) -> list[BUAllocationMatrixRead]:
    """Get subscription × business unit allocation matrix, enriched with display metadata.

    Returns a flat list of (subscription × business_unit) pairs with subscription
    and BU metadata embedded — ready for direct matrix rendering with no further
    client-side lookups.

    Also includes a synthetic "unallocated" row (business_unit_id=None, user_count=0)
    for every subscription that has NO BU-assigned users, so those subscriptions remain
    visible in the matrix with their annual cost shown. Without this UNION, subscriptions
    with no BU assignments are completely absent from the result, hiding their cost.

    Args:
        tenant_id: The tenant ID for multi-tenancy filtering
        commodity_category: Optional category_code (e.g. "METALS") to restrict rows.
            Commodity coverage is many-to-many via ProductCommodityCoverage, so a
            regular JOIN would multiply rows; a correlated EXISTS avoids that.

    Returns:
        List of BUAllocationMatrixRead — one row per (subscription × BU) pair, plus
        one synthetic "unallocated" row per subscription that has no BU-assigned users.
    """
    from sqlalchemy import literal, null

    # Part 1: subscriptions that have at least one BU-assigned active user.
    stmt = (
        select(
            SubscriptionUserAssignment.subscription_id,
            SubscriptionUserAssignment.business_unit_id,
            func.count(SubscriptionUserAssignment.assignment_id).label("user_count"),
            VendorProduct.product_name,
            VendorProduct.product_category,
            Vendor.vendor_name,
            Subscription.annual_cost,
            Subscription.currency_code,
            Subscription.pricing_model,
            Subscription.license_structure,
            BusinessUnit.unit_name.label("business_unit_name"),
        )
        .join(
            Subscription,
            (SubscriptionUserAssignment.subscription_id == Subscription.subscription_id)
            & (Subscription.deleted_at.is_(None)),
        )
        .join(
            VendorProduct,
            (Subscription.product_id == VendorProduct.product_id)
            & (VendorProduct.deleted_at.is_(None)),
        )
        .join(
            Vendor,
            (VendorProduct.vendor_id == Vendor.vendor_id)
            & (Vendor.deleted_at.is_(None)),
        )
        .join(
            BusinessUnit,
            (SubscriptionUserAssignment.business_unit_id == BusinessUnit.business_unit_id)
            & (BusinessUnit.deleted_at.is_(None)),
        )
        .where(
            SubscriptionUserAssignment.tenant_id == tenant_id,
            SubscriptionUserAssignment.deleted_at.is_(None),
            SubscriptionUserAssignment.removed_date.is_(None),
            SubscriptionUserAssignment.business_unit_id.is_not(None),
        )
        .group_by(
            SubscriptionUserAssignment.subscription_id,
            SubscriptionUserAssignment.business_unit_id,
            VendorProduct.product_name,
            VendorProduct.product_category,
            Vendor.vendor_name,
            Subscription.annual_cost,
            Subscription.currency_code,
            Subscription.pricing_model,
            Subscription.license_structure,
            BusinessUnit.unit_name,
        )
    )

    # Part 2: subscriptions with NO BU-assigned users — synthetic unallocated row.
    # Uses NOT EXISTS to exclude subscriptions already covered by Part 1.
    has_bu_assigned = (
        select(literal(1))
        .where(
            SubscriptionUserAssignment.subscription_id == Subscription.subscription_id,
            SubscriptionUserAssignment.tenant_id == tenant_id,
            SubscriptionUserAssignment.business_unit_id.is_not(None),
            SubscriptionUserAssignment.deleted_at.is_(None),
            SubscriptionUserAssignment.removed_date.is_(None),
        )
        .correlate(Subscription)
        .exists()
    )
    unallocated_stmt = (
        select(
            Subscription.subscription_id,
            null().label("business_unit_id"),
            literal(0).label("user_count"),
            VendorProduct.product_name,
            VendorProduct.product_category,
            Vendor.vendor_name,
            Subscription.annual_cost,
            Subscription.currency_code,
            Subscription.pricing_model,
            Subscription.license_structure,
            null().label("business_unit_name"),
        )
        .join(
            VendorProduct,
            (Subscription.product_id == VendorProduct.product_id)
            & (VendorProduct.deleted_at.is_(None)),
        )
        .join(
            Vendor,
            (VendorProduct.vendor_id == Vendor.vendor_id)
            & (Vendor.deleted_at.is_(None)),
        )
        .where(
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
            ~has_bu_assigned,
        )
    )

    if commodity_category:
        from app.shared.reference_data import Commodity, CommodityCategory

        commodity_filter = (
            select(literal(1))
            .where(
                ProductCommodityCoverage.product_id == VendorProduct.product_id,
                ProductCommodityCoverage.commodity_id == Commodity.commodity_id,
                Commodity.category_id == CommodityCategory.category_id,
                CommodityCategory.category_code == commodity_category,
                ProductCommodityCoverage.deleted_at.is_(None),
            )
            .correlate(VendorProduct)
            .exists()
        )
        stmt = stmt.where(commodity_filter)
        unallocated_stmt = unallocated_stmt.where(commodity_filter)

    if vendor_name is not None:
        stmt = stmt.where(Vendor.vendor_name == vendor_name)
        unallocated_stmt = unallocated_stmt.where(Vendor.vendor_name == vendor_name)

    if product_category is not None:
        stmt = stmt.where(VendorProduct.product_category == product_category)
        unallocated_stmt = unallocated_stmt.where(VendorProduct.product_category == product_category)

    combined = stmt.union_all(unallocated_stmt)
    result = await session.execute(combined)
    rows = result.all()

    def _normalise(annual_cost: float | None, currency_code: str) -> float | None:
        if annual_cost is None:
            return None  # fee not itemized — nothing to normalise
        if currency_code == reporting_currency:
            return annual_cost
        rate = fx_map.get(currency_code)
        if rate is None:
            return None  # R-CST-01: no FX rate — exclude from aggregates
        return float(Decimal(str(annual_cost)) * rate)

    return [
        BUAllocationMatrixRead(
            subscription_id=str(row.subscription_id),
            subscription_name=row.product_name,
            vendor_name=row.vendor_name,
            annual_cost=float(row.annual_cost) if row.annual_cost is not None else None,
            currency_code=row.currency_code,
            normalised_cost=_normalise(
                float(row.annual_cost) if row.annual_cost is not None else None, row.currency_code
            ),
            reporting_currency=reporting_currency,
            business_unit_id=str(row.business_unit_id) if row.business_unit_id is not None else None,
            business_unit_name=row.business_unit_name,
            user_count=row.user_count,
            product_category=row.product_category,
            pricing_model=row.pricing_model,
            license_structure=row.license_structure,
        )
        for row in rows
    ]


async def get_office_location_matrix(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    fx_map: dict[str, Decimal],
    reporting_currency: str,
    commodity_category: str | None = None,
    vendor_name: str | None = None,
    product_category: str | None = None,
) -> list[OfficeLocationMatrixRead]:
    """Get subscription × office_location allocation matrix.

    Same structure as get_bu_allocation_matrix but groups by user_office_location
    instead of business_unit_id.  Includes a synthetic unallocated row for
    subscriptions whose users have no office_location recorded.
    """
    from sqlalchemy import literal, null

    # Part 1: subscriptions that have at least one user with an office_location.
    stmt = (
        select(
            SubscriptionUserAssignment.subscription_id,
            SubscriptionUserAssignment.user_office_location,
            func.count(SubscriptionUserAssignment.assignment_id).label("user_count"),
            VendorProduct.product_name,
            VendorProduct.product_category,
            Vendor.vendor_name,
            Subscription.annual_cost,
            Subscription.currency_code,
            Subscription.pricing_model,
            Subscription.license_structure,
        )
        .join(
            Subscription,
            (SubscriptionUserAssignment.subscription_id == Subscription.subscription_id)
            & (Subscription.deleted_at.is_(None)),
        )
        .join(
            VendorProduct,
            (Subscription.product_id == VendorProduct.product_id)
            & (VendorProduct.deleted_at.is_(None)),
        )
        .join(
            Vendor,
            (VendorProduct.vendor_id == Vendor.vendor_id)
            & (Vendor.deleted_at.is_(None)),
        )
        .where(
            SubscriptionUserAssignment.tenant_id == tenant_id,
            SubscriptionUserAssignment.deleted_at.is_(None),
            SubscriptionUserAssignment.removed_date.is_(None),
            SubscriptionUserAssignment.user_office_location.is_not(None),
        )
        .group_by(
            SubscriptionUserAssignment.subscription_id,
            SubscriptionUserAssignment.user_office_location,
            VendorProduct.product_name,
            VendorProduct.product_category,
            Vendor.vendor_name,
            Subscription.annual_cost,
            Subscription.currency_code,
            Subscription.pricing_model,
            Subscription.license_structure,
        )
    )

    # Part 2: subscriptions with NO office_location-tagged users — synthetic unallocated row.
    has_office_assigned = (
        select(literal(1))
        .where(
            SubscriptionUserAssignment.subscription_id == Subscription.subscription_id,
            SubscriptionUserAssignment.tenant_id == tenant_id,
            SubscriptionUserAssignment.user_office_location.is_not(None),
            SubscriptionUserAssignment.deleted_at.is_(None),
            SubscriptionUserAssignment.removed_date.is_(None),
        )
        .correlate(Subscription)
        .exists()
    )
    unallocated_stmt = (
        select(
            Subscription.subscription_id,
            null().label("user_office_location"),
            literal(0).label("user_count"),
            VendorProduct.product_name,
            VendorProduct.product_category,
            Vendor.vendor_name,
            Subscription.annual_cost,
            Subscription.currency_code,
            Subscription.pricing_model,
            Subscription.license_structure,
        )
        .join(
            VendorProduct,
            (Subscription.product_id == VendorProduct.product_id)
            & (VendorProduct.deleted_at.is_(None)),
        )
        .join(
            Vendor,
            (VendorProduct.vendor_id == Vendor.vendor_id)
            & (Vendor.deleted_at.is_(None)),
        )
        .where(
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
            ~has_office_assigned,
        )
    )

    if commodity_category:
        from app.shared.reference_data import Commodity, CommodityCategory

        commodity_filter = (
            select(literal(1))
            .where(
                ProductCommodityCoverage.product_id == VendorProduct.product_id,
                ProductCommodityCoverage.commodity_id == Commodity.commodity_id,
                Commodity.category_id == CommodityCategory.category_id,
                CommodityCategory.category_code == commodity_category,
                ProductCommodityCoverage.deleted_at.is_(None),
            )
            .correlate(VendorProduct)
            .exists()
        )
        stmt = stmt.where(commodity_filter)
        unallocated_stmt = unallocated_stmt.where(commodity_filter)

    if vendor_name is not None:
        stmt = stmt.where(Vendor.vendor_name == vendor_name)
        unallocated_stmt = unallocated_stmt.where(Vendor.vendor_name == vendor_name)

    if product_category is not None:
        stmt = stmt.where(VendorProduct.product_category == product_category)
        unallocated_stmt = unallocated_stmt.where(VendorProduct.product_category == product_category)

    combined = stmt.union_all(unallocated_stmt)
    result = await session.execute(combined)
    rows = result.all()

    def _normalise(annual_cost: float | None, currency_code: str) -> float | None:
        if annual_cost is None:
            return None  # fee not itemized — nothing to normalise
        if currency_code == reporting_currency:
            return annual_cost
        rate = fx_map.get(currency_code)
        if rate is None:
            return None  # R-CST-01: no FX rate — exclude from aggregates
        return float(Decimal(str(annual_cost)) * rate)

    return [
        OfficeLocationMatrixRead(
            subscription_id=str(row.subscription_id),
            subscription_name=row.product_name,
            vendor_name=row.vendor_name,
            annual_cost=float(row.annual_cost) if row.annual_cost is not None else None,
            currency_code=row.currency_code,
            normalised_cost=_normalise(
                float(row.annual_cost) if row.annual_cost is not None else None, row.currency_code
            ),
            reporting_currency=reporting_currency,
            office_location=row.user_office_location,
            user_count=row.user_count,
            product_category=row.product_category,
            pricing_model=row.pricing_model,
            license_structure=row.license_structure,
        )
        for row in rows
    ]


# ─── ContractEscalationTerm ───────────────────────────────────────────────


async def list_escalation_terms_by_contract(
    session: AsyncSession,
    contract_id: UUID,
) -> list[ContractEscalationTerm]:
    """All escalation terms for a contract, ordered by applies_from_year."""
    result = await session.execute(
        select(ContractEscalationTerm)
        .where(
            ContractEscalationTerm.contract_id == contract_id,
            ContractEscalationTerm.deleted_at.is_(None),
        )
        .order_by(ContractEscalationTerm.applies_from_year.asc())
    )
    return list(result.scalars().all())


async def get_escalation_term_by_id(
    session: AsyncSession,
    term_id: UUID,
) -> ContractEscalationTerm | None:
    result = await session.execute(
        select(ContractEscalationTerm).where(
            ContractEscalationTerm.escalation_term_id == term_id,
            ContractEscalationTerm.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_escalation_term(
    session: AsyncSession,
    term: ContractEscalationTerm,
) -> ContractEscalationTerm:
    session.add(term)
    await session.flush()
    result = await session.execute(select(ContractEscalationTerm).where(ContractEscalationTerm.escalation_term_id == term.escalation_term_id))
    return result.scalar_one()


async def update_escalation_term(
    session: AsyncSession,
    term: ContractEscalationTerm,
    data: dict,
) -> ContractEscalationTerm:
    for key, value in data.items():
        setattr(term, key, value)
    await session.flush()
    await session.refresh(term)
    return term


async def delete_escalation_term(
    session: AsyncSession,
    term: ContractEscalationTerm,
) -> None:
    """Soft-delete an escalation term."""
    term.deleted_at = datetime.now(timezone.utc)
    await session.flush()


async def get_all_escalation_terms_for_tenant(
    session: AsyncSession,
) -> list[ContractEscalationTerm]:
    """All escalation terms for the current tenant (RLS-scoped)."""
    result = await session.execute(
        select(ContractEscalationTerm)
        .where(ContractEscalationTerm.deleted_at.is_(None))
        .order_by(ContractEscalationTerm.contract_id, ContractEscalationTerm.applies_from_year)
    )
    return list(result.scalars().all())


# ─── ContractClause ───────────────────────────────────────────────────────


async def list_clauses_by_contract(
    session: AsyncSession,
    contract_id: UUID,
) -> list[ContractClause]:
    """All clauses for a contract, ordered by clause_type."""
    result = await session.execute(
        select(ContractClause)
        .where(
            ContractClause.contract_id == contract_id,
            ContractClause.deleted_at.is_(None),
        )
        .order_by(ContractClause.clause_type.asc())
    )
    return list(result.scalars().all())


async def get_clause_by_id(
    session: AsyncSession,
    clause_id: UUID,
) -> ContractClause | None:
    result = await session.execute(
        select(ContractClause).where(
            ContractClause.clause_id == clause_id,
            ContractClause.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_clause(
    session: AsyncSession,
    clause: ContractClause,
) -> ContractClause:
    session.add(clause)
    await session.flush()
    result = await session.execute(select(ContractClause).where(ContractClause.clause_id == clause.clause_id))
    return result.scalar_one()


async def update_clause(
    session: AsyncSession,
    clause: ContractClause,
    data: dict,
) -> ContractClause:
    for key, value in data.items():
        setattr(clause, key, value)
    await session.flush()
    await session.refresh(clause)
    return clause


async def delete_clause(
    session: AsyncSession,
    clause: ContractClause,
) -> None:
    """Soft-delete a clause."""
    clause.deleted_at = datetime.now(timezone.utc)
    await session.flush()


async def get_contracts_missing_clause_type(
    session: AsyncSession,
    clause_type: str,
) -> list[Contract]:
    """Find contracts that do NOT have a specific clause type."""
    has_clause = (
        select(ContractClause.contract_id)
        .where(
            ContractClause.clause_type == clause_type,
            ContractClause.deleted_at.is_(None),
        )
        .distinct()
    )
    result = await session.execute(
        select(Contract)
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING", "RENEWED"]),
            Contract.contract_id.notin_(has_clause),
        )
        .order_by(Contract.contract_end_date.asc())
    )
    return list(result.scalars().all())


async def get_contracts_with_clause_type(
    session: AsyncSession,
    clause_type: str,
) -> list[Contract]:
    """Find contracts that DO have a specific clause type (e.g., consolidation candidates)."""
    has_clause = (
        select(ContractClause.contract_id)
        .where(
            ContractClause.clause_type == clause_type,
            ContractClause.deleted_at.is_(None),
        )
        .distinct()
    )
    result = await session.execute(
        select(Contract)
        .where(
            Contract.deleted_at.is_(None),
            Contract.contract_status.in_(["ACTIVE", "EXPIRING", "RENEWED"]),
            Contract.contract_id.in_(has_clause),
        )
        .order_by(Contract.contract_end_date.asc())
    )
    return list(result.scalars().all())


async def get_all_clauses_for_tenant(
    session: AsyncSession,
) -> list[ContractClause]:
    """All clauses for the current tenant (RLS-scoped)."""
    result = await session.execute(
        select(ContractClause)
        .where(ContractClause.deleted_at.is_(None))
        .order_by(ContractClause.contract_id, ContractClause.clause_type)
    )
    return list(result.scalars().all())


async def get_clauses_by_vendor(
    session: AsyncSession,
    vendor_id: UUID,
) -> list[ContractClause]:
    """All clauses across contracts for a specific vendor."""
    result = await session.execute(
        select(ContractClause)
        .join(Contract, ContractClause.contract_id == Contract.contract_id)
        .where(
            Contract.vendor_id == vendor_id,
            Contract.deleted_at.is_(None),
            ContractClause.deleted_at.is_(None),
        )
        .order_by(ContractClause.clause_type.asc())
    )
    return list(result.scalars().all())


# ─── SubscriptionCostComponent ────────────────────────────────────────────


async def list_cost_components_by_subscription(
    session: AsyncSession,
    subscription_id: UUID,
) -> list[SubscriptionCostComponent]:
    """All cost components for a subscription, ordered by effective_from."""
    result = await session.execute(
        select(SubscriptionCostComponent)
        .where(
            SubscriptionCostComponent.subscription_id == subscription_id,
            SubscriptionCostComponent.deleted_at.is_(None),
        )
        .order_by(SubscriptionCostComponent.effective_from.asc())
    )
    return list(result.scalars().all())


async def get_cost_component_by_id(
    session: AsyncSession,
    component_id: UUID,
) -> SubscriptionCostComponent | None:
    result = await session.execute(
        select(SubscriptionCostComponent).where(
            SubscriptionCostComponent.component_id == component_id,
            SubscriptionCostComponent.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_cost_component(
    session: AsyncSession,
    component: SubscriptionCostComponent,
) -> SubscriptionCostComponent:
    session.add(component)
    await session.flush()
    result = await session.execute(select(SubscriptionCostComponent).where(SubscriptionCostComponent.component_id == component.component_id))
    return result.scalar_one()


async def update_cost_component(
    session: AsyncSession,
    component: SubscriptionCostComponent,
    data: dict,
) -> SubscriptionCostComponent:
    for key, value in data.items():
        setattr(component, key, value)
    await session.flush()
    await session.refresh(component)
    return component


async def delete_cost_component(
    session: AsyncSession,
    component: SubscriptionCostComponent,
) -> None:
    """Soft-delete a cost component."""
    component.deleted_at = datetime.now(timezone.utc)
    await session.flush()


async def get_cost_breakdown(
    session: AsyncSession,
    subscription_id: UUID,
    as_of_date: date | None = None,
) -> list[SubscriptionCostComponent]:
    """Active cost components at a point in time.

    If as_of_date is None, returns all currently-active components
    (effective_from <= today and effective_until is NULL or >= today).
    """
    if as_of_date is None:
        as_of_date = date.today()

    result = await session.execute(
        select(SubscriptionCostComponent)
        .where(
            SubscriptionCostComponent.subscription_id == subscription_id,
            SubscriptionCostComponent.deleted_at.is_(None),
            SubscriptionCostComponent.effective_from <= as_of_date,
            or_(
                SubscriptionCostComponent.effective_until.is_(None),
                SubscriptionCostComponent.effective_until >= as_of_date,
            ),
        )
        .order_by(SubscriptionCostComponent.component_type.asc())
    )
    return list(result.scalars().all())


async def get_discounted_cost_components_by_contract(
    session: AsyncSession,
    contract_id: UUID,
) -> list[SubscriptionCostComponent]:
    """Cost components with a discount_pct set, across all subscriptions of a contract."""
    result = await session.execute(
        select(SubscriptionCostComponent)
        .join(Subscription, SubscriptionCostComponent.subscription_id == Subscription.subscription_id)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
            SubscriptionCostComponent.deleted_at.is_(None),
            SubscriptionCostComponent.discount_pct.is_not(None),
        )
    )
    return list(result.scalars().all())


# ─── SubscriptionDependency (Phase 4a) ─────────────────────────────────────


async def create_subscription_dependency(
    session: AsyncSession,
    dependency: SubscriptionDependency,
) -> SubscriptionDependency:
    """Create a new subscription dependency."""
    session.add(dependency)
    await session.flush()
    result = await session.execute(select(SubscriptionDependency).where(SubscriptionDependency.dependency_id == dependency.dependency_id))
    return result.scalar_one()


async def get_subscription_dependency_by_id(
    session: AsyncSession,
    dependency_id: UUID,
) -> SubscriptionDependency | None:
    """Get dependency by ID (RLS handles tenant scoping)."""
    result = await session.execute(
        select(SubscriptionDependency).where(
            SubscriptionDependency.dependency_id == dependency_id,
            SubscriptionDependency.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def list_subscription_dependencies(
    session: AsyncSession,
    subscription_id: UUID,
    *,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[SubscriptionDependency], int]:
    """List dependencies for a subscription (RLS handles tenant scoping)."""
    base = select(SubscriptionDependency).where(
        SubscriptionDependency.subscription_id == subscription_id,
        SubscriptionDependency.deleted_at.is_(None),
    )
    count_q = select(func.count()).select_from(SubscriptionDependency).where(
        SubscriptionDependency.subscription_id == subscription_id,
        SubscriptionDependency.deleted_at.is_(None),
    )
    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(SubscriptionDependency.created_at.desc())
            .limit(limit)
            .offset(offset)
    )
    return list(result.scalars().all()), total


async def update_subscription_dependency(
    session: AsyncSession,
    dependency: SubscriptionDependency,
    data: dict,
) -> SubscriptionDependency:
    """Update a dependency."""
    for key, value in data.items():
        setattr(dependency, key, value)
    await session.flush()
    await session.refresh(dependency)
    return dependency


async def delete_subscription_dependency(
    session: AsyncSession,
    dependency_id: UUID,
) -> bool:
    """Soft delete a dependency."""
    result = await session.execute(
        select(SubscriptionDependency).where(
            SubscriptionDependency.dependency_id == dependency_id,
            SubscriptionDependency.deleted_at.is_(None),
        )
    )
    dependency = result.scalar_one_or_none()
    if dependency:
        dependency.deleted_at = datetime.now(timezone.utc)
        await session.flush()
        return True
    return False


# ─── Phase 9A: Contract Ownership Queries ──────────────────────────────────


async def list_contracts_by_owner(
    session: AsyncSession,
    owner_id: UUID,
    *,
    tenant_id: UUID,
) -> list[Contract]:
    """Return all non-deleted contracts owned by a specific user within a tenant."""
    result = await session.execute(
        select(Contract).where(
            Contract.tenant_id == tenant_id,
            Contract.internal_owner_id == owner_id,
            Contract.deleted_at.is_(None),
        )
    )
    return list(result.scalars().all())


async def get_total_subscription_cost_normalised(
    session: AsyncSession,
    contract_id: UUID,
    tenant_id: UUID,
    reporting_currency: str,
) -> Decimal:
    """Return total active-subscription cost for a contract, FX-normalised to reporting_currency.

    Uses the same _latest_fx_rate_subquery pattern as reporting/repository.py.
    Subscriptions whose currency_code has no FX row are assumed to already be in
    reporting_currency (COALESCE rate → 1.0).
    Returns Decimal("0") when the contract has no active subscriptions.
    """
    latest_date = (
        select(
            TenantFxRate.from_currency,
            func.max(TenantFxRate.effective_date).label("max_date"),
        )
        .where(
            TenantFxRate.to_currency == reporting_currency,
            TenantFxRate.tenant_id == tenant_id,
        )
        .group_by(TenantFxRate.from_currency)
        .subquery("latest_fx_date")
    )

    fx_rates = (
        select(
            TenantFxRate.from_currency,
            TenantFxRate.rate,
        )
        .join(
            latest_date,
            and_(
                TenantFxRate.from_currency == latest_date.c.from_currency,
                TenantFxRate.effective_date == latest_date.c.max_date,
            ),
        )
        .where(
            TenantFxRate.to_currency == reporting_currency,
            TenantFxRate.tenant_id == tenant_id,
        )
        .subquery("fx_rates")
    )

    normalised_cost = Subscription.annual_cost * func.coalesce(fx_rates.c.rate, 1)
    q = (
        select(func.coalesce(func.sum(normalised_cost), 0))
        .outerjoin(fx_rates, Subscription.currency_code == fx_rates.c.from_currency)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
        )
    )
    result = await session.execute(q)
    return result.scalar_one()


async def get_total_subscription_cost_normalised_bulk(
    session: AsyncSession,
    contract_ids: list[UUID],
    tenant_id: UUID,
    reporting_currency: str,
) -> dict[UUID, Decimal]:
    """Batched version of get_total_subscription_cost_normalised for the contracts list page.

    Returns one grouped query for the whole page of contracts instead of N+1 per-row
    queries. Contracts with no active subscriptions are simply absent from the result —
    callers should treat a missing key as Decimal("0").
    """
    if not contract_ids:
        return {}

    latest_date = (
        select(
            TenantFxRate.from_currency,
            func.max(TenantFxRate.effective_date).label("max_date"),
        )
        .where(
            TenantFxRate.to_currency == reporting_currency,
            TenantFxRate.tenant_id == tenant_id,
        )
        .group_by(TenantFxRate.from_currency)
        .subquery("latest_fx_date_bulk")
    )

    fx_rates = (
        select(
            TenantFxRate.from_currency,
            TenantFxRate.rate,
        )
        .join(
            latest_date,
            and_(
                TenantFxRate.from_currency == latest_date.c.from_currency,
                TenantFxRate.effective_date == latest_date.c.max_date,
            ),
        )
        .where(
            TenantFxRate.to_currency == reporting_currency,
            TenantFxRate.tenant_id == tenant_id,
        )
        .subquery("fx_rates_bulk")
    )

    normalised_cost = Subscription.annual_cost * func.coalesce(fx_rates.c.rate, 1)
    q = (
        select(Subscription.contract_id, func.sum(normalised_cost))
        .outerjoin(fx_rates, Subscription.currency_code == fx_rates.c.from_currency)
        .where(
            Subscription.contract_id.in_(contract_ids),
            Subscription.deleted_at.is_(None),
        )
        .group_by(Subscription.contract_id)
    )
    result = await session.execute(q)
    return {row[0]: row[1] for row in result}


async def get_contract_itemization_status(
    session: AsyncSession,
    contract_id: UUID,
    tenant_id: UUID,
    reporting_currency: str,
) -> tuple[int, int, Decimal, list[str]]:
    """Return (subscription_count, unknown_fee_count, known_fee_sum_reporting_currency,
    unconvertible_currencies) for one contract's active subscriptions.

    Backs the GAP 3 hard-block reconciliation check: known_fee_sum_reporting_currency
    sums only subscriptions with a known fee, FX-normalised to reporting_currency.
    Per R-CST-01, a known fee whose currency has no FX rate on file is excluded from
    the sum — never defaulted to a rate of 1 — and its currency is reported in
    unconvertible_currencies so the caller can fail closed instead of silently
    passing an unverifiable state.
    """
    latest_date = (
        select(
            TenantFxRate.from_currency,
            func.max(TenantFxRate.effective_date).label("max_date"),
        )
        .where(
            TenantFxRate.to_currency == reporting_currency,
            TenantFxRate.tenant_id == tenant_id,
        )
        .group_by(TenantFxRate.from_currency)
        .subquery("latest_fx_date_itemization")
    )
    fx_rates = (
        select(TenantFxRate.from_currency, TenantFxRate.rate)
        .join(
            latest_date,
            and_(
                TenantFxRate.from_currency == latest_date.c.from_currency,
                TenantFxRate.effective_date == latest_date.c.max_date,
            ),
        )
        .where(
            TenantFxRate.to_currency == reporting_currency,
            TenantFxRate.tenant_id == tenant_id,
        )
        .subquery("fx_rates_itemization")
    )

    q = (
        select(Subscription.annual_cost, Subscription.currency_code, fx_rates.c.rate)
        .outerjoin(fx_rates, Subscription.currency_code == fx_rates.c.from_currency)
        .where(
            Subscription.contract_id == contract_id,
            Subscription.deleted_at.is_(None),
        )
    )
    result = await session.execute(q)
    rows = result.all()

    subscription_count = len(rows)
    unknown_fee_count = sum(1 for r in rows if r.annual_cost is None)
    known_fee_sum = Decimal("0")
    unconvertible: set[str] = set()
    for r in rows:
        if r.annual_cost is None:
            continue
        if r.currency_code == reporting_currency:
            known_fee_sum += r.annual_cost
        elif r.rate is not None:
            known_fee_sum += r.annual_cost * r.rate
        else:
            unconvertible.add(r.currency_code)

    return subscription_count, unknown_fee_count, known_fee_sum, sorted(unconvertible)


async def get_ownership_history(
    session: AsyncSession,
    contract_id: UUID,
    tenant_id: UUID,
) -> list[ContractOwnershipHistoryEntryRead]:
    """Return ownership-change events for a contract from the audit log.

    Joins user_accounts twice to resolve previous_owner_id and internal_owner_id
    (both stored as UUIDs in new_values JSONB) to display names, and once more
    to resolve the user who performed the change (user_id on the audit log row).
    """
    PrevOwner = aliased(UserAccount, name="prev_owner")
    NewOwner = aliased(UserAccount, name="new_owner")
    ChangedBy = aliased(UserAccount, name="changed_by")

    stmt = (
        select(
            AuditLog.created_at.label("changed_at"),
            AuditLog.new_values.label("new_values"),
            PrevOwner.full_name.label("previous_owner_name"),
            NewOwner.full_name.label("new_owner_name"),
            ChangedBy.full_name.label("changed_by_name"),
        )
        .select_from(AuditLog)
        .outerjoin(
            PrevOwner,
            func.cast(AuditLog.new_values["previous_owner_id"].astext, PGUUID(as_uuid=True)) == PrevOwner.user_id,
        )
        .outerjoin(
            NewOwner,
            func.cast(AuditLog.new_values["internal_owner_id"].astext, PGUUID(as_uuid=True)) == NewOwner.user_id,
        )
        .outerjoin(ChangedBy, AuditLog.user_id == ChangedBy.user_id)
        .where(
            AuditLog.tenant_id == tenant_id,
            AuditLog.entity_type == "CONTRACT",
            AuditLog.entity_id == contract_id,
            AuditLog.action == "contract.owner_reassign",
        )
        .order_by(AuditLog.created_at.desc())
    )

    rows = (await session.execute(stmt)).all()
    return [
        ContractOwnershipHistoryEntryRead(
            changed_at=row.changed_at.isoformat(),
            previous_owner_name=row.previous_owner_name,
            new_owner_name=row.new_owner_name,
            reason=row.new_values.get("reason") if row.new_values else None,
            changed_by_name=row.changed_by_name,
        )
        for row in rows
    ]
