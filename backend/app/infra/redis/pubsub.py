"""Redis Pub/Sub broadcaster supporting register-before-snapshot SSE and live task cancellation."""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Sequence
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
    def cancel_channel(target_id: str | int, *, scope: str = "task") -> str:
        return f"echoprism:cancel:{scope}:{target_id}"

    @staticmethod
    def cancel_key(target_id: str | int, *, scope: str = "task") -> str:
        return f"echoprism:cancelled:{scope}:{target_id}"

    @staticmethod
    def dataset_channel(dataset_id: int) -> str:
        return f"echoprism:events:dataset:{dataset_id}"

    @staticmethod
    def dataset_stage_key(dataset_id: int) -> str:
        return f"echoprism:dataset:stage:{dataset_id}"

    async def set_dataset_stage(
        self, dataset_id: int, stage: str, detail: str = "", ttl_seconds: int = 3600
    ) -> None:
        key = self.dataset_stage_key(dataset_id)
        if stage in {"ready", "failed"}:
            await self._client.raw.delete(key)
            return
        payload = json.dumps({"stage": stage, "detail": detail}, ensure_ascii=False)
        await self._client.raw.set(key, payload, ex=ttl_seconds)

    async def get_dataset_stages(self, dataset_ids: Sequence[int]) -> dict[int, tuple[str, str]]:
        if not dataset_ids:
            return {}
        keys = [self.dataset_stage_key(did) for did in dataset_ids]
        raw_vals = await self._client.raw.mget(keys)
        out: dict[int, tuple[str, str]] = {}
        for did, raw in zip(dataset_ids, raw_vals, strict=False):
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
                out[did] = (str(parsed.get("stage") or ""), str(parsed.get("detail") or ""))
            except json.JSONDecodeError:
                continue
        return out

    async def publish(self, channel: str, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False)
        await self._client.raw.publish(channel, encoded)

    async def signal_task_cancel(
        self, target_id: str | int, ttl_seconds: int = 3600, *, scope: str = "task"
    ) -> None:
        """Persist a short-lived cancel marker and broadcast an immediate stop signal."""
        await self._client.raw.set(self.cancel_key(target_id, scope=scope), "1", ex=ttl_seconds)
        await self.publish(
            self.cancel_channel(target_id, scope=scope),
            {"target_id": str(target_id), "cancelled": True},
        )

    async def clear_task_cancel(self, target_id: str | int, *, scope: str = "task") -> None:
        await self._client.raw.delete(self.cancel_key(target_id, scope=scope))

    async def is_task_cancelled(self, target_id: str | int, *, scope: str = "task") -> bool:
        return bool(await self._client.raw.exists(self.cancel_key(target_id, scope=scope)))

    async def run_with_cancel_watch(
        self, target_id: str | int, coro: Awaitable[T], *, scope: str = "task"
    ) -> tuple[T | None, bool]:
        """Run `coro` while listening for Redis cancel signals; cancels the task immediately."""
        async with self.subscribe(self.cancel_channel(target_id, scope=scope)) as cancel_q:
            if await self.is_task_cancelled(target_id, scope=scope):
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
