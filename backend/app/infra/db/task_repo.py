"""Analysis task persistence repository."""

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain import analysis as dom
from app.infra.db.models import AnalysisTaskModel, utc_now

_REUSABLE_STATUSES = (
    dom.TaskStatus.COMPLETED.value,
    dom.TaskStatus.COMPLETED_WITH_WARNINGS.value,
    dom.TaskStatus.QUEUED.value,
    dom.TaskStatus.RUNNING.value,
)


def _telemetry_from_row(row: AnalysisTaskModel) -> dom.TaskTelemetry:
    if row.telemetry_json:
        return dom.TaskTelemetry.model_validate(row.telemetry_json)
    ckpt = row.checkpoint_json or {}
    if not ckpt:
        return dom.TaskTelemetry()
    return dom.TaskTelemetry(
        token_usage=dom.TokenUsage.model_validate(ckpt.get("token_usage") or {}),
        tool_steps=int(ckpt.get("tool_steps") or 0),
        critic_rounds=int(ckpt.get("critic_round") or 0),
        evidence_count=len(ckpt.get("evidence_map") or {}),
        stripped_citations=int(ckpt.get("stripped_citations") or 0),
        numeric_warnings=int(ckpt.get("numeric_warnings") or 0),
        node_durations_ms=dict(ckpt.get("node_durations_ms") or {}),
    )


def _to_task_record(row: AnalysisTaskModel) -> dom.AnalysisTaskRecord:
    ev = dom.QualityScorecard.model_validate(row.evaluation_json) if row.evaluation_json else None
    return dom.AnalysisTaskRecord(
        id=row.id,
        dataset_id=row.dataset_id,
        user_id=row.user_id,
        user_goal=row.user_goal,
        mode=dom.AnalysisMode(row.mode),
        status=dom.TaskStatus(row.status),
        current_stage=row.current_stage,
        user_rating=row.user_rating,
        report=dom.AnalysisReport.model_validate(row.result_json) if row.result_json else None,
        followups=[dom.FollowupTurn.model_validate(f) for f in (row.followups_json or [])],
        evaluation=ev,
        telemetry=_telemetry_from_row(row),
        error_message=row.error_message,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class TaskRepository:
    """Persistence operations for analysis tasks, checkpoints, ratings, and follow-ups."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def find_reusable(
        self, *, dataset_id: int, user_id: int, mode: dom.AnalysisMode, goal_digest: str
    ) -> dom.AnalysisTaskRecord | None:
        async with self._session_factory() as session:
            stmt = (
                select(AnalysisTaskModel)
                .where(
                    AnalysisTaskModel.dataset_id == dataset_id,
                    AnalysisTaskModel.user_id == user_id,
                    AnalysisTaskModel.mode == mode.value,
                    AnalysisTaskModel.goal_digest == goal_digest,
                    AnalysisTaskModel.status.in_(_REUSABLE_STATUSES),
                )
                .order_by(AnalysisTaskModel.created_at.desc())
                .limit(1)
            )
            row = await session.scalar(stmt)
            return _to_task_record(row) if row else None

    async def create_task(
        self,
        *,
        task_id: str,
        dataset_id: int,
        user_id: int,
        user_goal: str,
        mode: dom.AnalysisMode,
        goal_digest: str,
    ) -> dom.AnalysisTaskRecord:
        async with self._session_factory() as session:
            entity = AnalysisTaskModel(
                id=task_id,
                dataset_id=dataset_id,
                user_id=user_id,
                user_goal=user_goal,
                mode=mode.value,
                goal_digest=goal_digest,
                status=dom.TaskStatus.QUEUED.value,
                current_stage="queued",
            )
            session.add(entity)
            await session.commit()
            await session.refresh(entity)
            return _to_task_record(entity)

    async def get_task(
        self, task_id: str, *, user_id: int | None = None
    ) -> dom.AnalysisTaskRecord | None:
        async with self._session_factory() as session:
            row = await session.get(AnalysisTaskModel, task_id)
            if row is None or (user_id is not None and row.user_id != user_id):
                return None
            return _to_task_record(row)

    async def list_by_dataset(
        self, dataset_id: int, *, user_id: int
    ) -> list[dom.AnalysisTaskRecord]:
        async with self._session_factory() as session:
            stmt = (
                select(AnalysisTaskModel)
                .where(
                    AnalysisTaskModel.dataset_id == dataset_id,
                    AnalysisTaskModel.user_id == user_id,
                )
                .order_by(AnalysisTaskModel.created_at.desc())
            )
            rows = (await session.scalars(stmt)).all()
            return [_to_task_record(r) for r in rows]

    async def get_checkpoint(self, task_id: str) -> dict[str, Any] | None:
        async with self._session_factory() as session:
            row = await session.get(AnalysisTaskModel, task_id)
            return dict(row.checkpoint_json) if row and row.checkpoint_json else None

    async def _update_fields(
        self, task_id: str, *, user_id: int | None = None, **values: Any
    ) -> bool:
        async with self._session_factory() as session:
            stmt = update(AnalysisTaskModel).where(AnalysisTaskModel.id == task_id)
            if user_id is not None:
                stmt = stmt.where(AnalysisTaskModel.user_id == user_id)
            res = await session.execute(stmt.values(updated_at=utc_now(), **values))
            await session.commit()
            return bool(res.rowcount)

    async def save_checkpoint(
        self, task_id: str, *, stage: str, checkpoint: dict[str, Any]
    ) -> bool:
        return await self._update_fields(
            task_id,
            status=dom.TaskStatus.RUNNING.value,
            current_stage=stage,
            checkpoint_json=checkpoint,
        )

    async def complete_task(
        self,
        task_id: str,
        *,
        status: dom.TaskStatus,
        report: dom.AnalysisReport,
        evaluation: dom.QualityScorecard,
        telemetry: dom.TaskTelemetry,
    ) -> dom.AnalysisTaskRecord | None:
        updated = await self._update_fields(
            task_id,
            status=status.value,
            current_stage="completed",
            result_json=report.model_dump(mode="json"),
            evaluation_json=evaluation.model_dump(mode="json"),
            telemetry_json=telemetry.model_dump(mode="json"),
            checkpoint_json=None,
            error_message=None,
        )
        return await self.get_task(task_id) if updated else None

    async def cancel_task(self, task_id: str, *, user_id: int) -> bool:
        return await self._update_fields(
            task_id,
            user_id=user_id,
            status=dom.TaskStatus.CANCELLED.value,
            current_stage="cancelled",
            error_message=None,
        )

    async def fail_task(self, task_id: str, error_message: str) -> None:
        await self._update_fields(
            task_id,
            status=dom.TaskStatus.FAILED.value,
            current_stage="failed",
            error_message=error_message[:1000],
        )

    async def set_rating(self, task_id: str, *, user_id: int, rating: int) -> bool:
        return await self._update_fields(task_id, user_id=user_id, user_rating=rating)

    async def append_followup(
        self, task_id: str, *, turn: dom.FollowupTurn, updated_report: dom.AnalysisReport
    ) -> None:
        async with self._session_factory() as session:
            row = await session.get(AnalysisTaskModel, task_id)
            if row is None:
                return
            row.followups_json = [*(row.followups_json or []), turn.model_dump(mode="json")]
            row.result_json = updated_report.model_dump(mode="json")
            row.updated_at = utc_now()
            await session.commit()

    async def reset_for_replay(
        self, task_id: str, *, user_id: int | None = None, clear_checkpoint: bool = False
    ) -> bool:
        vals: dict[str, Any] = {
            "status": dom.TaskStatus.QUEUED.value,
            "current_stage": "queued",
            "error_message": None,
        }
        if clear_checkpoint:
            vals.update(checkpoint_json=None, telemetry_json=None, result_json=None)
        return await self._update_fields(task_id, user_id=user_id, **vals)

    async def delete_task(self, task_id: str, *, user_id: int) -> bool:
        async with self._session_factory() as session:
            stmt = delete(AnalysisTaskModel).where(
                AnalysisTaskModel.id == task_id, AnalysisTaskModel.user_id == user_id
            )
            res = await session.execute(stmt)
            await session.commit()
            return bool(res.rowcount)
