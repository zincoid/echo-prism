"""Dataset aggregate repository encapsulating single-transaction ingestion persistence."""

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain import dataset as dom
from app.domain.errors import ValidationFailedError
from app.infra.db.models import (
    ContentItemModel,
    DatasetModel,
    FeedbackClusterModel,
    FeedbackItemModel,
)


def _to_summary(row: DatasetModel) -> dom.DatasetSummary:
    return dom.DatasetSummary(
        id=row.id,
        user_id=row.user_id,
        name=row.name,
        source_type=row.source_type,
        source_uri=row.source_uri,
        status=dom.DatasetStatus(row.status),
        metric_definitions=[dom.MetricDefinition.model_validate(m) for m in row.metric_definitions],
        stats=dom.DatasetStats.model_validate(row.stats_json)
        if row.stats_json
        else dom.DatasetStats(),
        error_message=row.error_message,
        created_at=row.created_at,
    )


class DatasetRepository:
    """Persistence operations for datasets, content items, feedbacks, and clusters."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def find_active_by_hash(
        self, user_id: int, content_hash: str
    ) -> dom.DatasetSummary | None:
        async with self._session_factory() as session:
            stmt = select(DatasetModel).where(
                DatasetModel.user_id == user_id,
                DatasetModel.content_hash == content_hash,
                DatasetModel.status != dom.DatasetStatus.FAILED.value,
            )
            row = await session.scalar(stmt)
            return _to_summary(row) if row else None

    async def create_pending(
        self, *, user_id: int, spec: dom.SourceSpec, content_hash: str
    ) -> dom.DatasetSummary:
        custom_name = spec.name.strip()
        async with self._session_factory() as session:
            entity = DatasetModel(
                user_id=user_id,
                name=custom_name or spec.filename or spec.source_uri or spec.source_type,
                source_type=spec.source_type,
                source_uri=spec.source_uri,
                source_config={
                    "custom_name": custom_name,
                    "filename": spec.filename,
                    "column_mapping": spec.column_mapping,
                    "options": spec.options,
                },
                raw_payload=spec.raw_bytes,
                content_hash=content_hash,
                status=dom.DatasetStatus.PENDING.value,
            )
            session.add(entity)
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                existing = await self.find_active_by_hash(user_id, content_hash)
                if existing is not None:
                    return existing
                raise
            await session.refresh(entity)
            return _to_summary(entity)

    async def get_summary(
        self, dataset_id: int, *, user_id: int | None = None
    ) -> dom.DatasetSummary | None:
        async with self._session_factory() as session:
            row = await session.get(DatasetModel, dataset_id)
            if row is None or (user_id is not None and row.user_id != user_id):
                return None
            return _to_summary(row)

    async def list_by_user(self, user_id: int, *, limit: int = 50) -> list[dom.DatasetSummary]:
        async with self._session_factory() as session:
            stmt = (
                select(DatasetModel)
                .where(DatasetModel.user_id == user_id)
                .order_by(DatasetModel.created_at.desc())
                .limit(limit)
            )
            rows = (await session.scalars(stmt)).all()
            return [_to_summary(row) for row in rows]

    async def load_source_spec(
        self, dataset_id: int
    ) -> tuple[dom.DatasetSummary, dom.SourceSpec] | None:
        async with self._session_factory() as session:
            row = await session.get(DatasetModel, dataset_id)
            if row is None:
                return None
            cfg = row.source_config or {}
            if "custom_name" in cfg:
                custom_name = str(cfg.get("custom_name") or "")
            else:
                custom_name = "" if row.name in {row.source_uri, row.source_type} else row.name
            spec = dom.SourceSpec(
                source_type=row.source_type,
                name=custom_name,
                source_uri=row.source_uri,
                raw_bytes=row.raw_payload,
                filename=str(cfg.get("filename") or ""),
                column_mapping=dict(cfg.get("column_mapping") or {}),
                options=dict(cfg.get("options") or {}),
            )
            return _to_summary(row), spec

    async def _set_status(
        self,
        dataset_id: int,
        status: dom.DatasetStatus,
        *,
        user_id: int | None = None,
        err: str | None = None,
    ) -> bool:
        async with self._session_factory() as session:
            stmt = update(DatasetModel).where(DatasetModel.id == dataset_id)
            if user_id is not None:
                stmt = stmt.where(DatasetModel.user_id == user_id)
            res = await session.execute(stmt.values(status=status.value, error_message=err))
            await session.commit()
            return bool(res.rowcount)

    async def mark_processing(self, dataset_id: int) -> bool:
        return await self._set_status(dataset_id, dom.DatasetStatus.PROCESSING)

    async def cancel_dataset(self, dataset_id: int, *, user_id: int) -> bool:
        return await self._set_status(dataset_id, dom.DatasetStatus.CANCELLED, user_id=user_id)

    async def save_ingested_data(
        self,
        *,
        dataset_id: int,
        name: str,
        metric_definitions: list[dom.MetricDefinition],
        stats: dom.DatasetStats,
        items: list[dom.ContentItem],
        feedbacks: list[dom.FeedbackItem],
        clusters: list[dom.FeedbackCluster],
    ) -> dom.DatasetSummary | None:
        async with self._session_factory() as session:
            existing = await session.get(DatasetModel, dataset_id)
            if existing is None or existing.status == dom.DatasetStatus.CANCELLED.value:
                return None
            for model in (ContentItemModel, FeedbackItemModel, FeedbackClusterModel):
                await session.execute(delete(model).where(model.dataset_id == dataset_id))

            session.add_all(
                [ContentItemModel(dataset_id=dataset_id, **item.model_dump()) for item in items]
            )
            session.add_all(
                [
                    FeedbackItemModel(
                        dataset_id=dataset_id,
                        item_key=fb.item_key,
                        feedback_key=fb.feedback_key,
                        parent_key=fb.parent_key,
                        author_name=fb.author_name,
                        raw_text=fb.raw_text,
                        clean_text=fb.clean_text or fb.raw_text,
                        like_count=fb.like_count,
                        reply_count=fb.reply_count,
                        duplicate_weight=fb.duplicate_weight,
                        published_at=fb.published_at,
                        sentiment=fb.sentiment.value,
                        intent=fb.intent.value,
                        aspect=fb.aspect,
                        cluster_id=fb.cluster_id,
                        embedding=fb.embedding,
                    )
                    for fb in feedbacks
                ]
            )
            session.add_all(
                [FeedbackClusterModel(dataset_id=dataset_id, **cl.model_dump()) for cl in clusters]
            )
            await session.execute(
                update(DatasetModel)
                .where(DatasetModel.id == dataset_id)
                .values(
                    name=name,
                    metric_definitions=[m.model_dump() for m in metric_definitions],
                    stats_json=stats.model_dump(),
                    status=dom.DatasetStatus.READY.value,
                    raw_payload=None,
                    error_message=None,
                )
            )
            await session.commit()
            row = await session.get(DatasetModel, dataset_id)
            return _to_summary(row) if row is not None else None

    async def mark_failed(self, dataset_id: int, error_message: str) -> None:
        await self._set_status(dataset_id, dom.DatasetStatus.FAILED, err=error_message[:1000])

    async def reset_for_replay(self, dataset_id: int, *, user_id: int | None = None) -> bool:
        try:
            return await self._set_status(dataset_id, dom.DatasetStatus.PENDING, user_id=user_id)
        except IntegrityError as exc:
            raise ValidationFailedError(
                "An active dataset with the same content fingerprint already exists"
            ) from exc

    async def delete_dataset(self, dataset_id: int, *, user_id: int) -> bool:
        async with self._session_factory() as session:
            res = await session.execute(
                delete(DatasetModel).where(
                    DatasetModel.id == dataset_id, DatasetModel.user_id == user_id
                )
            )
            await session.commit()
            return bool(res.rowcount)
