"""Redis caching utilities for dashboard endpoints.

Tenant-scoped cache keys with configurable TTL.
Invalidation on data mutations.
"""

import json
import logging
from typing import Any
from uuid import UUID

import redis.asyncio as redis

from app.core.config import settings

logger = logging.getLogger(__name__)

_redis_pool: redis.Redis | None = None

CACHE_TTL_SECONDS = 300  # 5 minutes


async def get_redis() -> redis.Redis:
    """Get or create the shared async Redis connection pool."""
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = redis.from_url(
            settings.redis_url, decode_responses=True
        )
    return _redis_pool


def _cache_key(tenant_id: UUID, endpoint: str) -> str:
    return f"dashboard:{tenant_id}:{endpoint}"


async def get_cached(tenant_id: UUID, endpoint: str) -> dict | None:
    """Return cached dashboard data or None on miss/error."""
    try:
        r = await get_redis()
        data = await r.get(_cache_key(tenant_id, endpoint))
        if data:
            return json.loads(data)
    except Exception:
        logger.warning("Redis cache read failed for %s:%s", tenant_id, endpoint, exc_info=True)
    return None


async def set_cached(tenant_id: UUID, endpoint: str, data: Any) -> None:
    """Cache dashboard data with TTL. Silently fails on Redis errors."""
    try:
        r = await get_redis()
        await r.setex(
            _cache_key(tenant_id, endpoint),
            CACHE_TTL_SECONDS,
            json.dumps(data, default=str),
        )
    except Exception:
        logger.warning("Redis cache write failed for %s:%s", tenant_id, endpoint, exc_info=True)


async def invalidate_dashboard(tenant_id: UUID) -> None:
    """Invalidate all dashboard caches for a tenant.

    Called after data mutations (contract/subscription/usage creates/updates).
    """
    try:
        r = await get_redis()
        keys: list[str] = []
        async for key in r.scan_iter(match=f"dashboard:{tenant_id}:*"):
            keys.append(key)
        if keys:
            await r.delete(*keys)
    except Exception:
        logger.warning("Redis cache invalidation failed for tenant %s", tenant_id, exc_info=True)


async def close_redis() -> None:
    """Close the Redis connection pool. Called on app shutdown."""
    global _redis_pool
    if _redis_pool:
        await _redis_pool.aclose()
        _redis_pool = None
