"""Analysis task creation, EventSourceResponse SSE stream, rating, and follow-up routes."""

from typing import Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.api.deps import AppContainer, get_container, get_current_user
from app.domain.analysis import AnalysisMode, AnalysisTaskRecord, FollowupTurn
from app.domain.dataset import UserAccount

router = APIRouter(prefix="/api/v1", tags=["tasks"])


class CreateTaskRequest(BaseModel):
    dataset_id: int = Field(gt=0)
    user_goal: str = Field(min_length=4, max_length=1200)
    mode: AnalysisMode = AnalysisMode.AUTO
    force_refresh: bool = False


class TaskSubmitResponse(BaseModel):
    task: AnalysisTaskRecord
    cached: bool


class RateTaskRequest(BaseModel):
    rating: Literal[-1, 1]


class FollowupRequest(BaseModel):
    question: str = Field(min_length=2, max_length=800)


@router.post("/tasks", response_model=TaskSubmitResponse)
async def create_analysis_task(
    body: CreateTaskRequest,
    response: Response,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> TaskSubmitResponse:
    task, cached = await container.analysis_service.submit_task(
        user_id=user.id,
        dataset_id=body.dataset_id,
        user_goal=body.user_goal,
        mode=body.mode,
        force_refresh=body.force_refresh,
    )
    response.status_code = status.HTTP_200_OK if cached else status.HTTP_202_ACCEPTED
    return TaskSubmitResponse(task=task, cached=cached)


@router.get("/datasets/{dataset_id}/tasks", response_model=list[AnalysisTaskRecord])
async def list_dataset_tasks(
    dataset_id: int,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> list[AnalysisTaskRecord]:
    return await container.analysis_service.list_dataset_tasks(dataset_id, user_id=user.id)


@router.get("/tasks/{task_id}", response_model=AnalysisTaskRecord)
async def get_task(
    task_id: str,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> AnalysisTaskRecord:
    return await container.analysis_service.get_task(task_id, user_id=user.id)


@router.post("/tasks/{task_id}/cancel", response_model=AnalysisTaskRecord)
async def cancel_task(
    task_id: str,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> AnalysisTaskRecord:
    return await container.analysis_service.cancel_task(task_id, user_id=user.id)


@router.post(
    "/tasks/{task_id}/retry",
    response_model=AnalysisTaskRecord,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_task(
    task_id: str,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> AnalysisTaskRecord:
    return await container.analysis_service.retry_task(task_id, user_id=user.id)


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: str,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> None:
    await container.analysis_service.delete_task(task_id, user_id=user.id)


@router.get("/tasks/{task_id}/events")
async def stream_task_events(
    task_id: str,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> EventSourceResponse:
    await container.analysis_service.get_task(task_id, user_id=user.id)
    generator = container.analysis_service.stream_task_events(task_id, user_id=user.id)
    return EventSourceResponse(generator, ping=15)


@router.post("/tasks/{task_id}/rating", status_code=status.HTTP_204_NO_CONTENT)
async def rate_task(
    task_id: str,
    body: RateTaskRequest,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> None:
    await container.analysis_service.rate_task(task_id, user_id=user.id, rating=body.rating)


@router.post("/tasks/{task_id}/followups", response_model=FollowupTurn)
async def ask_task_followup(
    task_id: str,
    body: FollowupRequest,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> FollowupTurn:
    return await container.analysis_service.ask_followup(
        task_id, user_id=user.id, question=body.question
    )


@router.post("/tasks/{task_id}/followups/stream")
async def stream_task_followup(
    task_id: str,
    body: FollowupRequest,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> EventSourceResponse:
    generator = await container.analysis_service.stream_followup(
        task_id, user_id=user.id, question=body.question
    )
    return EventSourceResponse(generator, ping=15)
