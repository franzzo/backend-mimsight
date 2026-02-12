"""Async SQLAlchemy engine, session factory, and tenant-aware session dependency."""

from collections.abc import AsyncGenerator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

engine = create_async_engine(
    settings.async_database_url,
    echo=settings.app_debug,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=3600,  # Recycle connections after 1 hour (cloud DB best practice)
)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def get_async_session() -> AsyncGenerator[AsyncSession]:
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        else:
            await session.commit()


async def get_tenant_session(
    tenant_id: UUID,
    session: AsyncSession,
) -> AsyncSession:
    """Set the PostgreSQL session variable so RLS policies filter by tenant.

    Uses SET LOCAL so the setting is scoped to the current transaction only.
    """
    # SET LOCAL does not support bind parameters in PostgreSQL; the value
    # must be a literal.  Re-parse through UUID() as defence-in-depth so
    # only a canonical hex-and-hyphens string can ever reach the query.
    validated_tid = str(UUID(str(tenant_id)))
    await session.execute(
        text(f"SET LOCAL app.current_tenant_id = '{validated_tid}'")
    )
    return session
