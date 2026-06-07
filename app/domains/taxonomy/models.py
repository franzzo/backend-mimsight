"""SQLAlchemy models for vendor intelligence taxonomy tables.

All 9 taxonomy dimensions are stored in DB tables managed at runtime by
PLATFORM_ADMIN. None are tenant-scoped — they are shared platform vocabulary.
No RLS is applied to these tables.
"""

import uuid
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.models import SoftDeleteMixin, TimestampMixin, new_uuid


class TaxonomySegment(TimestampMixin, SoftDeleteMixin, Base):
    """taxonomy Layer A — top-level market segment."""
    __tablename__ = "taxonomy_segments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomySubsegment(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer B — subsegment within a segment."""
    __tablename__ = "taxonomy_subsegments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Loose FK by value to taxonomy_segments.code — no DB-level FK constraint
    segment_code: Mapped[str | None] = mapped_column(String(100), nullable=True)


class TaxonomyCategory(TimestampMixin, SoftDeleteMixin, Base):
    """Vendor-level category classification (CSV Section A — Category)."""
    __tablename__ = "taxonomy_categories"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyProductCategory(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer C — data type classifications."""
    __tablename__ = "taxonomy_product_categories"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyDeliveryMethod(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer D — delivery mechanisms."""
    __tablename__ = "taxonomy_delivery_methods"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyPricingModel(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer E — pricing structure types."""
    __tablename__ = "taxonomy_pricing_models"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyCriticality(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer F — criticality classifications."""
    __tablename__ = "taxonomy_criticalities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Numeric scoring weight (0–100) used by portfolio insights criticality calculations.
    numeric_value: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)


class TaxonomyEmbeddedness(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer G — embeddedness signals with platform scoring weights (0–100)."""
    __tablename__ = "taxonomy_embeddedness_indicators"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Platform default scoring weight (0–100). Two-tier: tenant may override via
    # tenant_embeddedness_weight_overrides. Mirrors taxonomy_criticalities.numeric_value.
    numeric_value: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0"))


class TaxonomyUsageContext(TimestampMixin, SoftDeleteMixin, Base):
    """Switching difficulty usage context."""
    __tablename__ = "taxonomy_usage_contexts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyMarketSector(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer C (vendor-level) — commodity or financial market sector."""
    __tablename__ = "taxonomy_market_sectors"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyRegion(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer D (vendor-level) — primary geographic region of coverage."""
    __tablename__ = "taxonomy_regions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyUpdateFrequency(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer D (product-level) — data update / publication cadence."""
    __tablename__ = "taxonomy_update_frequencies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyRatingLevel(TimestampMixin, SoftDeleteMixin, Base):
    """H/M/L rating scale for embeddedness dimensions (added in migration p64)."""
    __tablename__ = "taxonomy_rating_levels"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(50), nullable=False)
    numeric_value: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# TaxonomyDataType is the existing DataType model from reference_data, extended with
# taxonomy management fields (is_active, display_order, timestamps, soft-delete).
# Imported here as TaxonomyDataType so the taxonomy CRUD stack can use it uniformly.
from app.shared.reference_data import DataType as TaxonomyDataType  # noqa: E402

class TaxonomyGeographicMarket(TimestampMixin, SoftDeleteMixin, Base):
    """Geographic market — country/city-level market where a vendor product is licensed or delivered.

    Promoted from geographies (p97), renamed from TaxonomyPricingMarket (p111).
    Coverage refs use geographic_market_code (str code FK) — deactivation guard
    wired via check_taxonomy_code_references["geographic_markets"].
    """
    __tablename__ = "taxonomy_geographic_markets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    region_code: Mapped[str] = mapped_column(
        String(100), ForeignKey("taxonomy_regions.code", ondelete="RESTRICT"), nullable=False,
    )
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyDependencyType(TimestampMixin, SoftDeleteMixin, Base):
    """Subscription dependency type classifications — DB-managed taxonomy replacing DependencyType enum."""
    __tablename__ = "taxonomy_dependency_types"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyCapability(TimestampMixin, SoftDeleteMixin, Base):
    """Product capability types — DB-managed taxonomy replacing the CapabilityType Python enum."""
    __tablename__ = "taxonomy_capabilities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyLicenseStructure(TimestampMixin, SoftDeleteMixin, Base):
    """License structure dimension — how product access is granted (not how the vendor charges)."""
    __tablename__ = "taxonomy_license_structures"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyRegulatoryRelevance(TimestampMixin, SoftDeleteMixin, Base):
    """Regulatory relevance dimension — what compliance obligation a subscription serves for the tenant."""
    __tablename__ = "taxonomy_regulatory_relevance"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyBenchmarkAccreditation(TimestampMixin, SoftDeleteMixin, Base):
    """Benchmark accreditation dimension — a product's regulatory/industry accreditation as a benchmark."""
    __tablename__ = "taxonomy_benchmark_accreditations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaxonomyMarketHub(TimestampMixin, SoftDeleteMixin, Base):
    """Market Hub taxonomy — pricing hubs, exchanges, trading zones, and geographic markets.

    Unified classification covering both commodity pricing markets (Platts, Argus, ICIS, etc.)
    and financial market exchanges/benchmarks (NYSE, LME, TTF, JKM, etc.).
    Seeded via Alembic migration p150 (153 entries). Platform-scope; no RLS.
    """
    __tablename__ = "taxonomy_market_hubs"

    from sqlalchemy.dialects.postgresql import JSONB as _JSONB

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    short_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    domain: Mapped[str] = mapped_column(String(50), nullable=False)
    sector: Mapped[str] = mapped_column(String(100), nullable=False)
    hub_type: Mapped[str] = mapped_column(String(50), nullable=False)
    region_code: Mapped[str] = mapped_column(
        String(100), ForeignKey("taxonomy_regions.code", ondelete="RESTRICT"), nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    exchange_mic: Mapped[str | None] = mapped_column(String(10), nullable=True)
    aliases: Mapped[dict | None] = mapped_column(_JSONB, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
