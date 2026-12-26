"""Attribution task dispatch, checkpoint persistence, live cancellation, & follow-up service."""

import asyncio
import hashlib
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

from app.agent import state as agent_state
from app.agent.followup import GroundedFollowupRunner
from app.agent.graph import AttributionGraphRunner
from app.domain.analysis import AnalysisMode, AnalysisTaskRecord, FollowupTurn, TaskStatus
from app.domain.dataset import DatasetStatus, DatasetSummary
from app.domain.errors import ResourceNotFoundError, TransientError, ValidationFailedError
from app.domain.ports import AnalyticsReader, LLMGateway
from app.infra.db.dataset_repo import DatasetRepository
from app.infra.db.task_repo import TaskRepository
from app.infra.mq.publisher import MqPublisher
from app.infra.mq.topology import RK_AGENT_ANALYZE
from app.infra.redis.client import RedisClient
from app.infra.redis.pubsub import EventBroadcaster
from app.infra.redis.rate_limit import SlidingWindowRateLimiter
from app.logging import bind_trace_context
from app.services import task_stream

ReaderFactory = Callable[[DatasetSummary], AnalyticsReader]


def _goal_digest(goal: str) -> str:
    return hashlib.sha256(" ".join(goal.strip().lower().split()).encode()).hexdigest()[:32]


class AnalysisService:
    """Orchestrates LangGraph task lifecycle, cancellation, SSE streams, and follow-ups."""

    def __init__(
        self,
        *,
        dataset_repo: DatasetRepository,
        task_repo: TaskRepository,
        reader_factory: ReaderFactory,
        redis_client: RedisClient,
        broadcaster: EventBroadcaster,
        rate_limiter: SlidingWindowRateLimiter,
        publisher: MqPublisher,
        llm: LLMGateway,
        max_tool_steps: int = 8,
        max_critic_rounds: int = 2,
    ) -> None:
        self._datasets = dataset_repo
        self._tasks = task_repo
        self._reader_factory = reader_factory
        self._redis = redis_client
        self._broadcaster = broadcaster
        self._rate_limiter = rate_limiter
        self._publisher = publisher
        self._graph = AttributionGraphRunner(
            llm=llm, max_tool_steps=max_tool_steps, max_critic_rounds=max_critic_rounds
        )
        self._followup = GroundedFollowupRunner(llm=llm)

    async def _require_ready_dataset(
        self, dataset_id: int, *, user_id: int | None = None
    ) -> DatasetSummary:
        ds = await self._datasets.get_summary(dataset_id, user_id=user_id)
        if ds is None:
            raise ResourceNotFoundError(f"Dataset {dataset_id} not found")
        if ds.status != DatasetStatus.READY:
            raise ValidationFailedError(f"Dataset {dataset_id} is '{ds.status.value}', not ready")
        return ds

    async def submit_task(
        self,
        *,
        user_id: int,
        dataset_id: int,
        user_goal: str,
        mode: AnalysisMode = AnalysisMode.AUTO,
        force_refresh: bool = False,
    ) -> tuple[AnalysisTaskRecord, bool]:
        goal = user_goal.strip()
        if len(goal) < 4:
            raise ValidationFailedError("Analysis goal must be at least 4 characters")
        await self._require_ready_dataset(dataset_id, user_id=user_id)
        digest = _goal_digest(goal)
        async with self._redis.lock(f"task:{user_id}:{dataset_id}:{mode.value}:{digest}"):
            if not force_refresh:
                hit = await self._tasks.find_reusable(
                    dataset_id=dataset_id, user_id=user_id, mode=mode, goal_digest=digest
                )
                if hit is not None:
                    return hit, hit.status in task_stream.DONE_STATUSES
            await self._rate_limiter.check_or_raise(scope="analysis_submit", user_id=user_id)
            task = await self._tasks.create_task(
                task_id=str(uuid.uuid4()),
                dataset_id=dataset_id,
                user_id=user_id,
                user_goal=goal,
                mode=mode,
                goal_digest=digest,
            )
            await self._publisher.publish(RK_AGENT_ANALYZE, {"task_id": task.id})
            return task, False

    async def get_task(self, task_id: str, *, user_id: int) -> AnalysisTaskRecord:
        record = await self._tasks.get_task(task_id, user_id=user_id)
        if record is None:
            raise ResourceNotFoundError(f"Analysis task '{task_id}' not found")
        return record

    async def list_dataset_tasks(
        self, dataset_id: int, *, user_id: int
    ) -> list[AnalysisTaskRecord]:
        return await self._tasks.list_by_dataset(dataset_id, user_id=user_id)

    async def cancel_task(self, task_id: str, *, user_id: int) -> AnalysisTaskRecord:
        task = await self.get_task(task_id, user_id=user_id)
        if task.status in task_stream.TERMINAL_STATUSES:
            return task
        await self._tasks.cancel_task(task_id, user_id=user_id)
        await self._broadcaster.signal_task_cancel(task_id)
        await self._emit(task_id, TaskStatus.CANCELLED, "cancelled", "Cancelled by user")
        return await self.get_task(task_id, user_id=user_id)

    async def retry_task(self, task_id: str, *, user_id: int) -> AnalysisTaskRecord:
        task = await self.get_task(task_id, user_id=user_id)
        if task.status not in {TaskStatus.FAILED, TaskStatus.CANCELLED}:
            raise ValidationFailedError("Only failed or cancelled tasks can be retried in place")
        await self._require_ready_dataset(task.dataset_id, user_id=user_id)
        await self._rate_limiter.check_or_raise(scope="analysis_submit", user_id=user_id)
        await self._broadcaster.clear_task_cancel(task_id)
        await self._tasks.reset_for_replay(task_id, user_id=user_id, clear_checkpoint=True)
        await self._publisher.publish(RK_AGENT_ANALYZE, {"task_id": task_id})
        return await self.get_task(task_id, user_id=user_id)

    async def delete_task(self, task_id: str, *, user_id: int) -> None:
        if not await self._tasks.delete_task(task_id, user_id=user_id):
            raise ResourceNotFoundError(f"Analysis task '{task_id}' not found")
        await self._broadcaster.signal_task_cancel(task_id)
        await self._emit(task_id, TaskStatus.CANCELLED, "cancelled", "Deleted by user")

    async def execute_task(
        self, task_id: str, *, final_attempt: bool = True
    ) -> AnalysisTaskRecord | None:
        """Worker entrypoint executing LangGraph nodes with per-node checkpointing & live stop."""
        bind_trace_context(task_id=task_id)
        task = await self._tasks.get_task(task_id)
        if task is None or task.status in task_stream.TERMINAL_STATUSES:
            return task
        if await self._broadcaster.is_task_cancelled(task_id):
            return task
        dataset = await self._require_ready_dataset(task.dataset_id)
        ckpt0 = await self._tasks.get_checkpoint(task_id)
        await self._emit(
            task_id, TaskStatus.RUNNING, agent_state.initial_active_stage(ckpt0), "Started", ckpt0
        )

        async def _on_step(node: str, ckpt: dict[str, Any]) -> None:
            stage = agent_state.next_active_stage(node, ckpt)
            if await self._broadcaster.is_task_cancelled(task_id) or not (
                await self._tasks.save_checkpoint(task_id, stage=stage, checkpoint=ckpt)
            ):
                raise asyncio.CancelledError()
            await self._emit(task_id, TaskStatus.RUNNING, stage, f"Finished {node}", ckpt)

        try:
            coro = self._graph.run(
                reader=self._reader_factory(dataset),
                user_goal=task.user_goal,
                mode=task.mode,
                item_count=max(1, dataset.stats.item_count),
                checkpoint=ckpt0,
                on_step=_on_step,
            )
            outcome, cancelled = await self._broadcaster.run_with_cancel_watch(task_id, coro)
            if cancelled or outcome is None or await self._broadcaster.is_task_cancelled(task_id):
                return await self._tasks.get_task(task_id)
            status, report, score, telemetry = outcome
            done = await self._tasks.complete_task(
                task_id, status=status, report=report, evaluation=score, telemetry=telemetry
            )
            if done is not None:
                await self._emit(task_id, status, "completed", "Attribution report ready")
            return done
        except asyncio.CancelledError:
            return await self._tasks.get_task(task_id)
        except Exception as exc:
            if await self._broadcaster.is_task_cancelled(task_id):
                return await self._tasks.get_task(task_id)
            if isinstance(exc, TransientError) and not final_attempt:
                latest = await self._tasks.get_checkpoint(task_id)
                await self._emit(task_id, TaskStatus.RUNNING, "retrying", str(exc)[:300], latest)
                raise
            await self._tasks.fail_task(task_id, str(exc))
            await self._emit(task_id, TaskStatus.FAILED, "failed", str(exc)[:300])
            raise

    def stream_task_events(self, task_id: str, *, user_id: int) -> AsyncIterator[dict[str, Any]]:
        return task_stream.stream_task_sse(
            broadcaster=self._broadcaster,
            task_repo=self._tasks,
            task_id=task_id,
            user_id=user_id,
        )

    async def rate_task(self, task_id: str, *, user_id: int, rating: int) -> None:
        if rating not in {-1, 1}:
            raise ValidationFailedError("Rating must be 1 (upvote) or -1 (downvote)")
        if not await self._tasks.set_rating(task_id, user_id=user_id, rating=rating):
            raise ResourceNotFoundError(f"Analysis task '{task_id}' not found")

    async def ask_followup(self, task_id: str, *, user_id: int, question: str) -> FollowupTurn:
        clean_q = question.strip()
        if len(clean_q) < 2:
            raise ValidationFailedError("Follow-up question must not be empty")
        task = await self.get_task(task_id, user_id=user_id)
        if task.report is None:
            raise ValidationFailedError("Cannot ask follow-up before initial report completes")
        dataset = await self._require_ready_dataset(task.dataset_id, user_id=user_id)
        await self._rate_limiter.check_or_raise(scope="followup_ask", user_id=user_id)
        turn, updated_report, _ = await self._followup.ask(
            reader=self._reader_factory(dataset),
            report=task.report,
            prior_turns=task.followups,
            question=clean_q,
        )
        await self._tasks.append_followup(task_id, turn=turn, updated_report=updated_report)
        return turn

    async def _emit(
        self, task_id: str, status: TaskStatus, stage: str, msg: str, ckpt: Any = None
    ) -> None:
        await task_stream.emit_task_progress(self._broadcaster, task_id, status, stage, msg, ckpt)
