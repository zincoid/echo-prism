"""Dataset ingestion, listing, and deletion HTTP routes."""

import json

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from pydantic import BaseModel, Field

from app.api.deps import AppContainer, get_container, get_current_user
from app.domain.dataset import DatasetSummary, SourceSpec, UserAccount
from app.domain.errors import ValidationFailedError

router = APIRouter(prefix="/api/v1/datasets", tags=["datasets"])


class LinkDatasetRequest(BaseModel):
    source_type: str = Field(default="bilibili", min_length=2, max_length=32)
    source_uri: str = Field(min_length=2, max_length=1000)
    name: str = Field(default="", max_length=200)
    options: dict[str, str | int | float | bool] = Field(default_factory=dict)


class DatasetSubmitResponse(BaseModel):
    dataset: DatasetSummary
    reused: bool


@router.get("/sources", response_model=list[str])
async def list_supported_sources(
    container: AppContainer = Depends(get_container),
) -> list[str]:
    return container.dataset_service.supported_sources()


@router.post("/link", response_model=DatasetSubmitResponse)
async def submit_link_dataset(
    body: LinkDatasetRequest,
    response: Response,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> DatasetSubmitResponse:
    spec = SourceSpec(
        source_type=body.source_type,
        name=body.name,
        source_uri=body.source_uri,
        options=body.options,
    )
    summary, reused = await container.dataset_service.submit_dataset(user_id=user.id, spec=spec)
    response.status_code = status.HTTP_200_OK if reused else status.HTTP_202_ACCEPTED
    return DatasetSubmitResponse(dataset=summary, reused=reused)


@router.post("/upload", response_model=DatasetSubmitResponse)
async def upload_file_dataset(
    response: Response,
    file: UploadFile = File(...),
    source_type: str = Form(default="csv_package"),
    name: str = Form(default=""),
    column_mapping_json: str = Form(default="{}"),
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> DatasetSubmitResponse:
    try:
        mapping = json.loads(column_mapping_json) if column_mapping_json.strip() else {}
        if not isinstance(mapping, dict):
            raise ValueError("column_mapping_json must be a JSON object")
    except ValueError as exc:
        raise ValidationFailedError(f"Invalid column_mapping_json: {exc}") from exc

    raw_bytes = await file.read(container.settings.max_upload_bytes + 1)
    spec = SourceSpec(
        source_type=source_type,
        name=name or (file.filename or "Uploaded Dataset"),
        filename=file.filename or "upload.csv",
        raw_bytes=raw_bytes,
        column_mapping={str(k): str(v) for k, v in mapping.items()},
    )
    summary, reused = await container.dataset_service.submit_dataset(user_id=user.id, spec=spec)
    response.status_code = status.HTTP_200_OK if reused else status.HTTP_202_ACCEPTED
    return DatasetSubmitResponse(dataset=summary, reused=reused)


@router.get("", response_model=list[DatasetSummary])
async def list_datasets(
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> list[DatasetSummary]:
    return await container.dataset_service.list_datasets(user_id=user.id)


@router.get("/{dataset_id}", response_model=DatasetSummary)
async def get_dataset(
    dataset_id: int,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> DatasetSummary:
    return await container.dataset_service.get_dataset(dataset_id, user_id=user.id)


@router.post("/{dataset_id}/cancel", response_model=DatasetSummary)
async def cancel_dataset(
    dataset_id: int,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> DatasetSummary:
    return await container.dataset_service.cancel_dataset(dataset_id, user_id=user.id)


@router.post(
    "/{dataset_id}/retry",
    response_model=DatasetSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_dataset(
    dataset_id: int,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> DatasetSummary:
    return await container.dataset_service.retry_dataset(dataset_id, user_id=user.id)


@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_dataset(
    dataset_id: int,
    user: UserAccount = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> None:
    await container.dataset_service.delete_dataset(dataset_id, user_id=user.id)
