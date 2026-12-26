"""Dead-letter failed task ledger persistence repository."""

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.analysis import FailedTaskRecord
from app.infra.db.models import FailedTaskModel


def _to_failed_record(row: FailedTaskModel) -> FailedTaskRecord:
    return FailedTaskRecord(
        id=row.id,
        task_type=row.task_type,  # type: ignore[arg-type]
        target_id=row.target_id,
        payload=row.payload or {},
        error_type=row.error_type,
        error_message=row.error_message,
        attempts=row.attempts,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
    )


class FailedTaskRepository:
    """Ledger repository for dead-lettered ingestion and analysis jobs."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def record(
        self,
        *,
        task_type: str,
        target_id: str,
        payload: dict[str, Any],
        error_type: str,
        error_message: str,
        attempts: int,
    ) -> FailedTaskRecord:
        async with self._session_factory() as session:
            entity = FailedTaskModel(
                task_type=task_type,
                target_id=target_id,
                payload=payload,
                error_type=error_type,
                error_message=error_message[:1500],
                attempts=attempts,
                status="dead_lettered",
            )
            session.add(entity)
            await session.commit()
            await session.refresh(entity)
            return _to_failed_record(entity)

    async def list_recent(self, *, limit: int = 50) -> list[FailedTaskRecord]:
        async with self._session_factory() as session:
            stmt = select(FailedTaskModel).order_by(FailedTaskModel.created_at.desc()).limit(limit)
            rows = (await session.scalars(stmt)).all()
            return [_to_failed_record(r) for r in rows]

    async def get_by_id(self, failed_id: int) -> FailedTaskRecord | None:
        async with self._session_factory() as session:
            row = await session.get(FailedTaskModel, failed_id)
            return _to_failed_record(row) if row else None

    async def mark_replayed(self, failed_id: int) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(FailedTaskModel)
                .where(FailedTaskModel.id == failed_id)
                .values(status="replayed")
            )
            await session.commit()

    async def clear_all(self) -> int:
        async with self._session_factory() as session:
            res = await session.execute(delete(FailedTaskModel))
            await session.commit()
            return int(res.rowcount or 0)
