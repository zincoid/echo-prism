"""Dual-tier (per-user + global) sliding-window rate limiter powered by `limits.aio`."""

from limits import RateLimitItemPerMinute
from limits.aio.storage import RedisStorage
from limits.aio.strategies import MovingWindowRateLimiter

from app.domain.errors import RateLimitExceededError


class SlidingWindowRateLimiter:
    """Enforces per-user and global per-minute sliding-window limits on Redis."""

    def __init__(
        self,
        redis_url: str,
        *,
        user_per_minute: int = 10,
        global_per_minute: int = 60,
    ) -> None:
        async_uri = redis_url if redis_url.startswith("async+") else f"async+{redis_url}"
        self._storage = RedisStorage(
            async_uri,
            implementation="redispy",
            key_prefix="echoprism:ratelimit",
        )
        self._limiter = MovingWindowRateLimiter(self._storage)
        self._user_limit = RateLimitItemPerMinute(user_per_minute)
        self._global_limit = RateLimitItemPerMinute(global_per_minute)

    async def check_or_raise(self, *, scope: str, user_id: int) -> None:
        """Atomically hit global and user windows; raise RateLimitExceededError if throttled."""
        global_ok = await self._limiter.hit(self._global_limit, scope, "global")
        if not global_ok:
            raise RateLimitExceededError("System-wide analysis capacity reached, please retry soon")

        user_ok = await self._limiter.hit(self._user_limit, scope, f"user:{user_id}")
        if not user_ok:
            raise RateLimitExceededError(
                f"Per-user rate limit ({self._user_limit.amount}/min) exceeded"
            )
