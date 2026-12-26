"""Register-before-snapshot SSE streaming and progress event helpers for analysis tasks."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from app.agent import state as agent_state
from app.domain.analysis import AnalysisTaskRecord, TaskProgressEvent, TaskStatus
from app.domain.errors import ResourceNotFoundError
from app.infra.db.task_repo import TaskRepository
from app.infra.redis.pubsub import EventBroadcaster

DONE_STATUSES = frozenset({TaskStatus.COMPLETED, TaskStatus.COMPLETED_WITH_WARNINGS})
TERMINAL_STATUSES = DONE_STATUSES | {
    TaskStatus.BUDGET_EXHAUSTED,
    TaskStatus.CANCELLED,
    TaskStatus.FAILED,
}


async def emit_task_progress(
    broadcaster: EventBroadcaster,
    task_id: str,
    status: TaskStatus,
    stage: str,
    message: str,
    ckpt: dict[str, Any] | None = None,
) -> None:
    """Publish a structured TaskProgressEvent over Redis Pub/Sub."""
    detail = agent_state.checkpoint_progress_detail(ckpt) if ckpt is not None else {}
    evt = TaskProgressEvent(
        task_id=task_id,
        status=status,
        stage=stage,
        message=message,
        detail=detail,
        timestamp=datetime.now(UTC),
    )
    ch = EventBroadcaster.task_channel(task_id)
    await broadcaster.publish(ch, evt.model_dump(mode="json"))


async def stream_task_sse(
    *,
    broadcaster: EventBroadcaster,
    task_repo: TaskRepository,
    task_id: str,
    user_id: int,
) -> AsyncIterator[dict[str, Any]]:
    """Register Pub/Sub subscription BEFORE DB snapshot read to guarantee zero lost updates."""
    async with broadcaster.subscribe(EventBroadcaster.task_channel(task_id)) as queue:
        cur: AnalysisTaskRecord | None = await task_repo.get_task(task_id, user_id=user_id)
        if cur is None:
            raise ResourceNotFoundError(f"Analysis task '{task_id}' not found")
        yield {"event": "snapshot", "data": cur.model_dump_json()}
        while cur.status not in TERMINAL_STATUSES:
            try:
                raw = await asyncio.wait_for(queue.get(), timeout=60.0)
            except TimeoutError:
                cur = await task_repo.get_task(task_id, user_id=user_id)
                if cur is None:
                    return
                if cur.status in TERMINAL_STATUSES:
                    yield {"event": "completed", "data": cur.model_dump_json()}
                continue
            evt = TaskProgressEvent.model_validate(raw)
            yield {"event": "progress", "data": evt.model_dump_json()}
            if evt.status in TERMINAL_STATUSES:
                cur = await task_repo.get_task(task_id, user_id=user_id)
                if cur is None:
                    return
                yield {"event": "completed", "data": cur.model_dump_json()}
