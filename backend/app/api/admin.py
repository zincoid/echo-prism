"""Administrative dead-letter inspection and one-click replay HTTP routes."""

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import AppContainer, get_container, require_admin_user
from app.domain.analysis import FailedTaskRecord
from app.domain.dataset import UserAccount

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/failed-tasks", response_model=list[FailedTaskRecord])
async def list_failed_tasks(
    limit: int = Query(default=50, ge=1, le=200),
    admin: UserAccount = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> list[FailedTaskRecord]:
    return await container.admin_service.list_dead_letters(actor=admin, limit=limit)


@router.post("/failed-tasks/{failed_id}/replay", response_model=FailedTaskRecord)
async def replay_failed_task(
    failed_id: int,
    admin: UserAccount = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> FailedTaskRecord:
    return await container.admin_service.replay_dead_letter(actor=admin, failed_id=failed_id)


@router.delete("/failed-tasks", status_code=status.HTTP_204_NO_CONTENT)
async def clear_failed_tasks(
    admin: UserAccount = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> None:
    await container.admin_service.clear_dead_letters(actor=admin)
