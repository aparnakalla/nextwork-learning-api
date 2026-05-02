import redis.asyncio as redis
import json
import logging
from typing import Any, Optional
from app.core.config import settings

logger = logging.getLogger(__name__)

# Connection pool — shared across all requests, not reconnected per call
_redis_pool: Optional[redis.Redis] = None


async def get_redis() -> redis.Redis:
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=50,
        )
    return _redis_pool


async def cache_get(key: str) -> Optional[Any]:
    """Retrieve a value from Redis cache. Returns None on miss or error."""
    try:
        r = await get_redis()
        value = await r.get(key)
        if value:
            return json.loads(value)
        return None
    except Exception as e:
        logger.warning(f"Redis GET failed for key={key}: {e}")
        return None  # Degrade gracefully — never block on cache failure


async def cache_set(key: str, value: Any, ttl_seconds: int = 300) -> bool:
    """Store a value in Redis with TTL. Returns False on failure (non-blocking)."""
    try:
        r = await get_redis()
        await r.setex(key, ttl_seconds, json.dumps(value, default=str))
        return True
    except Exception as e:
        logger.warning(f"Redis SET failed for key={key}: {e}")
        return False


async def cache_delete(key: str) -> bool:
    """Invalidate a cache key."""
    try:
        r = await get_redis()
        await r.delete(key)
        return True
    except Exception as e:
        logger.warning(f"Redis DELETE failed for key={key}: {e}")
        return False


async def cache_delete_pattern(pattern: str) -> int:
    """Invalidate all keys matching a pattern. Use carefully at scale."""
    try:
        r = await get_redis()
        keys = await r.keys(pattern)
        if keys:
            return await r.delete(*keys)
        return 0
    except Exception as e:
        logger.warning(f"Redis pattern delete failed for pattern={pattern}: {e}")
        return 0
