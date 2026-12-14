from __future__ import annotations

from redis.asyncio import Redis

from app.core.config import settings

redis: Redis = Redis.from_url(settings.redis_url, decode_responses=True)


async def ping_redis() -> bool:
    try:
        return bool(await redis.ping())
    except Exception:
        return False


async def close_redis() -> None:
    await redis.aclose()
