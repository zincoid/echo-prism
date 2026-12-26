"""Server-side opaque session token store backed by Redis TTL keys."""

import secrets

from app.infra.redis.client import RedisClient


class SessionStore:
    """Stores authenticated user session tokens for HttpOnly cookie and Bearer auth."""

    def __init__(self, client: RedisClient, *, ttl_seconds: int = 604800) -> None:
        self._client = client
        self._ttl = ttl_seconds

    @staticmethod
    def _key(token: str) -> str:
        return f"echoprism:session:{token}"

    async def create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        await self._client.raw.setex(self._key(token), self._ttl, str(user_id))
        return token

    async def resolve_user_id(self, token: str) -> int | None:
        if not token:
            return None
        value = await self._client.raw.get(self._key(token))
        if value is None:
            return None
        try:
            return int(value)
        except ValueError:
            return None

    async def revoke_session(self, token: str) -> None:
        if token:
            await self._client.raw.delete(self._key(token))
