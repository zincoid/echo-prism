"""Analysis task persistence repository."""

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.analysis import (
    AnalysisMode,
    AnalysisReport,
    AnalysisTaskRecord,
    FollowupTurn,
    QualityScorecard,
    TaskStatus,
    TaskTelemetry,
)
from app.infra.db.models import AnalysisTaskModel, utc_now


def _to_task_record(row: AnalysisTaskModel) -> AnalysisTaskRecord:
    return AnalysisTaskRecord(
        id=row.id,
        dataset_id=row.dataset_id,
        user_id=row.user_id,
        user_goal=row.user_goal,
        mode=AnalysisMode(row.mode),
        status=TaskStatus(row.status),
        current_stage=row.current_stage,
        user_rating=row.user_rating,
        report=AnalysisReport.model_validate(row.result_json) if row.result_json else None,
        followups=[FollowupTurn.model_validate(f) for f in (row.followups_json or [])],
        evaluation=(
            QualityScorecard.model_validate(row.evaluation_json) if row.evaluation_json else None
        ),
        telemetry=(
            TaskTelemetry.model_validate(row.telemetry_json)
            if row.telemetry_json
            else TaskTelemetry()
        ),
        error_message=row.error_message,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class TaskRepository:
    """Persistence operations for analysis tasks, checkpoints, ratings, and follow-ups."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def find_reusable(
        self, *, dataset_id: int, user_id: int, mode: AnalysisMode, goal_digest: str
    ) -> AnalysisTaskRecord | None:
        reusable = [
            TaskStatus.COMPLETED.value,
            TaskStatus.COMPLETED_WITH_WARNINGS.value,
            TaskStatus.QUEUED.value,
            TaskStatus.RUNNING.value,
        ]
        async with self._session_factory() as session:
            stmt = (
                select(AnalysisTaskModel)
                .where(
                    AnalysisTaskModel.dataset_id == dataset_id,
                    AnalysisTaskModel.user_id == user_id,
                    AnalysisTaskModel.mode == mode.value,
                    AnalysisTaskModel.goal_digest == goal_digest,
                    AnalysisTaskModel.status.in_(reusable),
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
        mode: AnalysisMode,
        goal_digest: str,
    ) -> AnalysisTaskRecord:
        async with self._session_factory() as session:
            entity = AnalysisTaskModel(
                id=task_id,
                dataset_id=dataset_id,
                user_id=user_id,
                user_goal=user_goal,
                mode=mode.value,
                goal_digest=goal_digest,
                status=TaskStatus.QUEUED.value,
                current_stage="queued",
            )
            session.add(entity)
            await session.commit()
            await session.refresh(entity)
            return _to_task_record(entity)

    async def get_task(
        self, task_id: str, *, user_id: int | None = None
    ) -> AnalysisTaskRecord | None:
        async with self._session_factory() as session:
            row = await session.get(AnalysisTaskModel, task_id)
            if row is None or (user_id is not None and row.user_id != user_id):
                return None
            return _to_task_record(row)

    async def list_by_dataset(self, dataset_id: int, *, user_id: int) -> list[AnalysisTaskRecord]:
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

    async def save_checkpoint(
        self, task_id: str, *, stage: str, checkpoint: dict[str, Any]
    ) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(AnalysisTaskModel)
                .where(AnalysisTaskModel.id == task_id)
                .values(
                    status=TaskStatus.RUNNING.value,
                    current_stage=stage,
                    checkpoint_json=checkpoint,
                    updated_at=utc_now(),
                )
            )
            await session.commit()

    async def complete_task(
        self,
        task_id: str,
        *,
        status: TaskStatus,
        report: AnalysisReport,
        evaluation: QualityScorecard,
        telemetry: TaskTelemetry,
    ) -> AnalysisTaskRecord:
        async with self._session_factory() as session:
            await session.execute(
                update(AnalysisTaskModel)
                .where(AnalysisTaskModel.id == task_id)
                .values(
                    status=status.value,
                    current_stage="completed",
                    result_json=report.model_dump(mode="json"),
                    evaluation_json=evaluation.model_dump(mode="json"),
                    telemetry_json=telemetry.model_dump(mode="json"),
                    checkpoint_json=None,
                    error_message=None,
                    updated_at=utc_now(),
                )
            )
            await session.commit()
            row = await session.get(AnalysisTaskModel, task_id)
            assert row is not None
            return _to_task_record(row)

    async def fail_task(self, task_id: str, error_message: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(AnalysisTaskModel)
                .where(AnalysisTaskModel.id == task_id)
                .values(
                    status=TaskStatus.FAILED.value,
                    current_stage="failed",
                    error_message=error_message[:1000],
                    updated_at=utc_now(),
                )
            )
            await session.commit()

    async def set_rating(self, task_id: str, *, user_id: int, rating: int) -> bool:
        async with self._session_factory() as session:
            res = await session.execute(
                update(AnalysisTaskModel)
                .where(AnalysisTaskModel.id == task_id, AnalysisTaskModel.user_id == user_id)
                .values(user_rating=rating, updated_at=utc_now())
            )
            await session.commit()
            return bool(res.rowcount)

    async def append_followup(
        self, task_id: str, *, turn: FollowupTurn, updated_report: AnalysisReport
    ) -> None:
        async with self._session_factory() as session:
            row = await session.get(AnalysisTaskModel, task_id)
            if row is None:
                return
            row.followups_json = [*(row.followups_json or []), turn.model_dump(mode="json")]
            row.result_json = updated_report.model_dump(mode="json")
            row.updated_at = utc_now()
            await session.commit()

    async def reset_for_replay(self, task_id: str) -> bool:
        async with self._session_factory() as session:
            res = await session.execute(
                update(AnalysisTaskModel)
                .where(AnalysisTaskModel.id == task_id)
                .values(
                    status=TaskStatus.QUEUED.value,
                    current_stage="queued",
                    error_message=None,
                    updated_at=utc_now(),
                )
            )
            await session.commit()
            return bool(res.rowcount)

    async def delete_task(self, task_id: str, *, user_id: int) -> bool:
        async with self._session_factory() as session:
            stmt = delete(AnalysisTaskModel).where(
                AnalysisTaskModel.id == task_id, AnalysisTaskModel.user_id == user_id
            )
            res = await session.execute(stmt)
            await session.commit()
            return bool(res.rowcount)
