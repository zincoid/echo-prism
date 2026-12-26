"""Redis Pub/Sub broadcaster supporting register-before-snapshot SSE and live task cancellation."""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager, suppress
from typing import Any, TypeVar

from app.infra.redis.client import RedisClient

T = TypeVar("T")


class EventBroadcaster:
    """Broadcasts dataset and task progress events across Worker and FastAPI processes."""

    def __init__(self, client: RedisClient) -> None:
        self._client = client

    @staticmethod
    def task_channel(task_id: str) -> str:
        return f"echoprism:events:task:{task_id}"

    @staticmethod
    def cancel_channel(task_id: str) -> str:
        return f"echoprism:cancel:task:{task_id}"

    @staticmethod
    def cancel_key(task_id: str) -> str:
        return f"echoprism:cancelled:task:{task_id}"

    @staticmethod
    def dataset_channel(dataset_id: int) -> str:
        return f"echoprism:events:dataset:{dataset_id}"

    async def publish(self, channel: str, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False)
        await self._client.raw.publish(channel, encoded)

    async def signal_task_cancel(self, task_id: str, ttl_seconds: int = 3600) -> None:
        """Persist a short-lived cancel marker and broadcast an immediate stop signal."""
        await self._client.raw.set(self.cancel_key(task_id), "1", ex=ttl_seconds)
        await self.publish(self.cancel_channel(task_id), {"task_id": task_id, "cancelled": True})

    async def clear_task_cancel(self, task_id: str) -> None:
        await self._client.raw.delete(self.cancel_key(task_id))

    async def is_task_cancelled(self, task_id: str) -> bool:
        return bool(await self._client.raw.exists(self.cancel_key(task_id)))

    async def run_with_cancel_watch(
        self, task_id: str, coro: Awaitable[T]
    ) -> tuple[T | None, bool]:
        """Run `coro` while listening for Redis cancel signals; cancels the task immediately."""
        async with self.subscribe(self.cancel_channel(task_id)) as cancel_q:
            if await self.is_task_cancelled(task_id):
                close = getattr(coro, "close", None)
                if callable(close):
                    close()
                return None, True
            work = asyncio.create_task(coro)  # type: ignore[arg-type]
            watcher = asyncio.create_task(cancel_q.get())
            try:
                done, _ = await asyncio.wait({work, watcher}, return_when=asyncio.FIRST_COMPLETED)
                if watcher in done and not work.done():
                    work.cancel()
                    with suppress(asyncio.CancelledError):
                        await work
                    return None, True
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher
                return work.result(), False
            finally:
                for pending in (work, watcher):
                    if not pending.done():
                        pending.cancel()
                        with suppress(asyncio.CancelledError):
                            await pending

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
