"""Repository layer for DataIngestionBatch.

All SQL lives here.
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.models import DataIngestionBatch


BATCH_SORT_COLUMNS = {
    "created_at": DataIngestionBatch.created_at,
    "status": DataIngestionBatch.status,
    "template_type": DataIngestionBatch.template_type,
    "file_name": DataIngestionBatch.file_name,
}


async def create_batch(
    session: AsyncSession, batch: DataIngestionBatch
) -> DataIngestionBatch:
    session.add(batch)
    await session.flush()
    return batch


async def get_batch_by_id(
    session: AsyncSession, batch_id: UUID
) -> DataIngestionBatch | None:
    result = await session.execute(
        select(DataIngestionBatch).where(
            DataIngestionBatch.batch_id == batch_id,
        )
    )
    return result.scalar_one_or_none()


async def update_batch(
    session: AsyncSession, batch: DataIngestionBatch, data: dict
) -> DataIngestionBatch:
    for key, value in data.items():
        setattr(batch, key, value)
    await session.flush()
    return batch


async def list_batches(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
    template_type: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = "desc",
) -> tuple[list[DataIngestionBatch], int]:
    base = select(DataIngestionBatch)
    count_q = select(func.count()).select_from(DataIngestionBatch)

    if status:
        base = base.where(DataIngestionBatch.status == status)
        count_q = count_q.where(DataIngestionBatch.status == status)

    if template_type:
        base = base.where(DataIngestionBatch.template_type == template_type)
        count_q = count_q.where(DataIngestionBatch.template_type == template_type)

    sort_col = BATCH_SORT_COLUMNS.get(sort_by) if sort_by else None
    order: ColumnElement
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = DataIngestionBatch.created_at.desc()

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(order).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total
