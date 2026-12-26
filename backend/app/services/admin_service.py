"""Cross-queue dead-letter ledger inspection and state-resetting replay service."""

from typing import Any

from app.domain.analysis import FailedTaskRecord
from app.domain.dataset import UserAccount, UserRole
from app.domain.errors import AuthorizationError, ResourceNotFoundError, ValidationFailedError
from app.infra.db.dataset_repo import DatasetRepository
from app.infra.db.failed_task_repo import FailedTaskRepository
from app.infra.db.task_repo import TaskRepository
from app.infra.mq.publisher import MqPublisher
from app.infra.mq.topology import RK_AGENT_ANALYZE, RK_DATASET_INGEST
from app.logging import get_logger

logger = get_logger(__name__)


def _require_admin(user: UserAccount) -> None:
    if user.role != UserRole.ADMIN:
        raise AuthorizationError("Administrator role is required for dead-letter operations")


class AdminService:
    """Manages dead-letter ledger entries across dataset ingestion and agent analysis queues."""

    def __init__(
        self,
        *,
        failed_repo: FailedTaskRepository,
        dataset_repo: DatasetRepository,
        task_repo: TaskRepository,
        publisher: MqPublisher,
    ) -> None:
        self._failed = failed_repo
        self._datasets = dataset_repo
        self._tasks = task_repo
        self._publisher = publisher

    async def record_dead_letter(
        self,
        routing_key: str,
        payload: dict[str, Any],
        error_type: str,
        error_message: str,
        attempts: int,
    ) -> FailedTaskRecord:
        if routing_key == RK_DATASET_INGEST:
            task_type = "dataset_ingest"
            target_id = str(payload.get("dataset_id") or "unknown")
        else:
            task_type = "agent_analyze"
            target_id = str(payload.get("task_id") or "unknown")

        return await self._failed.record(
            task_type=task_type,
            target_id=target_id,
            payload=payload,
            error_type=error_type,
            error_message=error_message,
            attempts=attempts,
        )

    async def list_dead_letters(
        self, *, actor: UserAccount, limit: int = 50
    ) -> list[FailedTaskRecord]:
        _require_admin(actor)
        return await self._failed.list_recent(limit=limit)

    async def clear_dead_letters(self, *, actor: UserAccount) -> int:
        _require_admin(actor)
        deleted = await self._failed.clear_all()
        logger.info("dead_letters_cleared", deleted=deleted)
        return deleted

    async def replay_dead_letter(self, *, actor: UserAccount, failed_id: int) -> FailedTaskRecord:
        _require_admin(actor)
        entry = await self._failed.get_by_id(failed_id)
        if entry is None:
            raise ResourceNotFoundError(f"Dead-letter record {failed_id} not found")
        if entry.status == "replayed":
            raise ValidationFailedError(f"Dead-letter record {failed_id} was already replayed")

        if entry.task_type == "dataset_ingest":
            dataset_id = int(entry.payload["dataset_id"])
            ok = await self._datasets.reset_for_replay(dataset_id)
            if not ok:
                raise ResourceNotFoundError(f"Target dataset {dataset_id} no longer exists")
            await self._publisher.publish(RK_DATASET_INGEST, {"dataset_id": dataset_id})
        else:
            task_id = str(entry.payload["task_id"])
            ok = await self._tasks.reset_for_replay(task_id)
            if not ok:
                raise ResourceNotFoundError(f"Target analysis task '{task_id}' no longer exists")
            await self._publisher.publish(RK_AGENT_ANALYZE, {"task_id": task_id})

        await self._failed.mark_replayed(failed_id)
        logger.info("dead_letter_replayed", failed_id=failed_id, task_type=entry.task_type)
        updated = await self._failed.get_by_id(failed_id)
        assert updated is not None
        return updated
