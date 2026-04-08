"""SQLAlchemy models for vendor intelligence taxonomy tables.

All 9 taxonomy dimensions are stored in DB tables managed at runtime by
PLATFORM_ADMIN. None are tenant-scoped — they are shared platform vocabulary.
No RLS is applied to these tables.
"""

import uuid

from sqlalchemy import Boolean, Integer, String, Text, Uuid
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


class TaxonomyEmbeddedness(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy Layer G — embeddedness signals."""
    __tablename__ = "taxonomy_embeddedness_indicators"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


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


class TaxonomyDataType(TimestampMixin, SoftDeleteMixin, Base):
    """Taxonomy — data type classifications (non-standard PK: data_type_id uuid)."""
    __tablename__ = "taxonomy_data_types"

    data_type_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    @property
    def id(self) -> uuid.UUID:
        """Alias so ReadBaseModel's id field maps correctly from from_attributes."""
        return self.data_type_id


class TaxonomyCapability(TimestampMixin, SoftDeleteMixin, Base):
    """Product capability types — DB-managed taxonomy replacing the CapabilityType Python enum."""
    __tablename__ = "taxonomy_capabilities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
