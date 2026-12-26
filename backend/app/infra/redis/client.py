"""Async Redis client wrapper exposing official built-in distributed locks."""

from redis.asyncio import Redis
from redis.asyncio.lock import Lock


class RedisClient:
    """Managed async Redis connection pool and built-in distributed Lock factory."""

    def __init__(self, redis_url: str) -> None:
        self._url = redis_url
        self._redis = Redis.from_url(redis_url, decode_responses=True)

    @property
    def raw(self) -> Redis:
        return self._redis

    @property
    def url(self) -> str:
        return self._url

    def lock(
        self,
        name: str,
        *,
        timeout: float = 30.0,
        blocking_timeout: float = 3.0,
    ) -> Lock:
        """Create a native `redis.asyncio.lock.Lock` without custom Lua boilerplate."""
        return self._redis.lock(
            f"echoprism:lock:{name}",
            timeout=timeout,
            blocking_timeout=blocking_timeout,
        )

    async def ping(self) -> bool:
        try:
            return bool(await self._redis.ping())
        except Exception:
            return False

    async def close(self) -> None:
        await self._redis.aclose()
