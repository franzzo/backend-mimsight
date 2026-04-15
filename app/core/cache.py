"""Redis caching utilities for dashboard endpoints.

Tenant-scoped + BU-scoped cache keys with configurable TTL.
Invalidation on data mutations.

BUG-1 fix: Cache keys now include a hash of the user's BU scope to prevent
cross-user data leakage within a tenant (R-ACC-02).
"""

import hashlib
import json
from typing import Any
from uuid import UUID

import redis.asyncio as redis

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)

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


def compute_filter_hash(filter_dict: dict) -> str:
    """Compute a short hash for dashboard filter params for cache key differentiation.

    Returns 'nofilter' when the dict is empty (unfiltered request), preserving
    the existing cache bucket.  Non-empty dicts produce a distinct 8-char hex
    suffix so filtered results cache separately without colliding.
    """
    if not filter_dict:
        return "nofilter"
    serialized = json.dumps(filter_dict, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode()).hexdigest()[:8]


def compute_bu_scope_hash(bu_ids: list[UUID] | None) -> str:
    """Compute a short hash of the user's BU scope for cache key differentiation.

    Returns 'all' for unrestricted users (bu_ids is None), or a hex digest
    of the sorted BU IDs for BU-restricted users.
    """
    if bu_ids is None:
        return "all"
    sorted_ids = sorted(str(uid) for uid in bu_ids)
    return hashlib.sha256(",".join(sorted_ids).encode()).hexdigest()[:12]


def _cache_key(tenant_id: UUID, endpoint: str, bu_scope_hash: str = "all") -> str:
    return f"dashboard:{tenant_id}:{bu_scope_hash}:{endpoint}"


async def get_cached(
    tenant_id: UUID, endpoint: str, bu_scope_hash: str = "all",
) -> dict | None:
    """Return cached dashboard data or None on miss/error."""
    try:
        r = await get_redis()
        data = await r.get(_cache_key(tenant_id, endpoint, bu_scope_hash))
        if data:
            return json.loads(data)
    except Exception as e:
        logger.warning("Cache read failed [%s:%s]: %s", tenant_id, endpoint, str(e))
    return None


async def set_cached(
    tenant_id: UUID, endpoint: str, data: Any, bu_scope_hash: str = "all",
) -> None:
    """Cache dashboard data with TTL. Silently fails on Redis errors."""
    try:
        r = await get_redis()
        await r.setex(
            _cache_key(tenant_id, endpoint, bu_scope_hash),
            CACHE_TTL_SECONDS,
            json.dumps(data, default=str),
        )
    except Exception as e:
        logger.warning("Cache write failed [%s:%s]: %s", tenant_id, endpoint, str(e))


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
            logger.debug("Cache invalidated: %d keys for tenant %s", len(keys), tenant_id)
    except Exception as e:
        logger.warning("Cache invalidation failed [%s]: %s", tenant_id, str(e))


async def close_redis() -> None:
    """Close the Redis connection pool. Called on app shutdown."""
    global _redis_pool
    if _redis_pool:
        await _redis_pool.aclose()
        _redis_pool = None
