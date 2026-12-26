"""Register-before-snapshot SSE streaming and progress event helpers for analysis tasks."""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from app.agent import state as agent_state
from app.agent.followup import GroundedFollowupRunner
from app.domain.analysis import AnalysisTaskRecord, TaskProgressEvent, TaskStatus
from app.domain.errors import ResourceNotFoundError, ValidationFailedError
from app.domain.ports import AnalyticsReader
from app.infra.db.task_repo import TaskRepository
from app.infra.redis.pubsub import EventBroadcaster

DONE_STATUSES = frozenset({TaskStatus.COMPLETED, TaskStatus.COMPLETED_WITH_WARNINGS})
TERMINAL_STATUSES = DONE_STATUSES | {
    TaskStatus.BUDGET_EXHAUSTED,
    TaskStatus.CANCELLED,
    TaskStatus.FAILED,
}


def goal_digest(goal: str) -> str:
    return hashlib.sha256(" ".join(goal.strip().lower().split()).encode()).hexdigest()[:32]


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


def validate_followup(task: AnalysisTaskRecord, question: str) -> str:
    """Validate follow-up preconditions before invoking LLM or opening an SSE stream."""
    clean_q = question.strip()
    if len(clean_q) < 2:
        raise ValidationFailedError("Follow-up question must not be empty")
    if task.report is None:
        raise ValidationFailedError("Cannot ask follow-up before initial report completes")
    return clean_q


async def run_followup(
    followup_runner: GroundedFollowupRunner,
    task_repo: TaskRepository,
    reader: AnalyticsReader,
    task: AnalysisTaskRecord,
    question: str,
) -> Any:
    """Execute a synchronous follow-up turn and persist it with updated evidence."""
    assert task.report is not None
    turn, updated_report, _ = await followup_runner.ask(
        reader=reader, report=task.report, prior_turns=task.followups, question=question
    )
    await task_repo.append_followup(task.id, turn=turn, updated_report=updated_report)
    return turn


async def stream_followup_sse(
    followup_runner: GroundedFollowupRunner,
    task_repo: TaskRepository,
    reader: AnalyticsReader,
    task: AnalysisTaskRecord,
    question: str,
) -> AsyncIterator[dict[str, Any]]:
    """Stream follow-up tool statuses, live answer tokens, and final persisted FollowupTurn."""
    assert task.report is not None
    try:
        async for event in followup_runner.ask_stream(
            reader=reader,
            report=task.report,
            prior_turns=task.followups,
            question=question,
        ):
            kind = event["type"]
            if kind == "status":
                payload = {"stage": event["stage"], "message": event["message"]}
                yield {"event": "status", "data": json.dumps(payload, ensure_ascii=False)}
            elif kind == "token":
                payload = {"delta": event["delta"]}
                yield {"event": "token", "data": json.dumps(payload, ensure_ascii=False)}
            elif kind == "reset":
                yield {"event": "reset", "data": "{}"}
            elif kind == "result":
                turn = event["turn"]
                await task_repo.append_followup(
                    task.id, turn=turn, updated_report=event["updated_report"]
                )
                yield {"event": "done", "data": turn.model_dump_json()}
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        err = json.dumps({"message": str(exc)[:300]}, ensure_ascii=False)
        yield {"event": "error", "data": err}
