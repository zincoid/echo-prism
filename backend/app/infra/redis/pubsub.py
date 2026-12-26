"""Redis Pub/Sub broadcaster supporting register-before-snapshot SSE streaming."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from app.infra.redis.client import RedisClient


class EventBroadcaster:
    """Broadcasts dataset and task progress events across Worker and FastAPI processes."""

    def __init__(self, client: RedisClient) -> None:
        self._client = client

    @staticmethod
    def task_channel(task_id: str) -> str:
        return f"echoprism:events:task:{task_id}"

    @staticmethod
    def dataset_channel(dataset_id: int) -> str:
        return f"echoprism:events:dataset:{dataset_id}"

    async def publish(self, channel: str, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False)
        await self._client.raw.publish(channel, encoded)

    @asynccontextmanager
    async def subscribe(self, channel: str) -> AsyncIterator[asyncio.Queue[dict[str, Any]]]:
        """Subscribe BEFORE reading DB snapshot so zero intermediate events can be lost."""
        pubsub = self._client.raw.pubsub()
        await pubsub.subscribe(channel)
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

        async def _reader() -> None:
            try:
                async for message in pubsub.listen():
                    if message.get("type") != "message":
                        continue
                    data = message.get("data")
                    if isinstance(data, str):
                        queue.put_nowait(json.loads(data))
            except asyncio.CancelledError:
                raise
            except Exception:
                return

        reader_task = asyncio.create_task(_reader())
        try:
            yield queue
        finally:
            reader_task.cancel()
            await asyncio.gather(reader_task, return_exceptions=True)
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
