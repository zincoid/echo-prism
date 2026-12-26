"""Concurrency-safe dataset-scoped AnalyticsReader opening independent sessions per query."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.dataset import (
    ContentItem,
    DatasetSummary,
    FeedbackCluster,
    FeedbackItem,
    IntentLabel,
    SentimentLabel,
)
from app.domain.errors import ValidationFailedError
from app.domain.ports import (
    DatasetOverviewSnapshot,
    FeedbackSearchQuery,
    FeedbackThread,
    SqlQueryResult,
)
from app.infra.db.hybrid_search import build_hybrid_search_query
from app.infra.db.models import ContentItemModel, FeedbackClusterModel, FeedbackItemModel
from app.infra.db.sql_sandbox import rewrite_sandboxed_sql


def _json_cell(val: Any) -> str | int | float | bool | None:
    if val is None or isinstance(val, (str, int, float, bool)):
        return val
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _row_to_feedback(row: Any) -> FeedbackItem:
    return FeedbackItem(
        feedback_key=row.feedback_key,
        item_key=row.item_key,
        parent_key=row.parent_key,
        author_name=row.author_name,
        raw_text=row.raw_text,
        clean_text=row.clean_text,
        like_count=row.like_count,
        reply_count=row.reply_count,
        duplicate_weight=row.duplicate_weight,
        published_at=row.published_at,
        sentiment=SentimentLabel(row.sentiment),
        intent=IntentLabel(row.intent),
        aspect=row.aspect,
        cluster_id=row.cluster_id,
    )


class SqlAnalyticsReader:
    """Object-capability read-only reader opening an independent session per tool call."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        summary: DatasetSummary,
        *,
        max_rows: int = 100,
    ) -> None:
        self._session_factory = session_factory
        self._dataset_id = summary.id
        self._summary = summary
        self._max_rows = max_rows

    async def get_overview(self, item_key: str | None = None) -> DatasetOverviewSnapshot:
        async with self._session_factory() as session:
            item_stmt = select(ContentItemModel).where(
                ContentItemModel.dataset_id == self._dataset_id
            )
            if item_key:
                item_stmt = item_stmt.where(ContentItemModel.item_key == item_key)
            item_rows = (await session.scalars(item_stmt.limit(25))).all()
            cluster_stmt = (
                select(FeedbackClusterModel)
                .where(FeedbackClusterModel.dataset_id == self._dataset_id)
                .order_by(FeedbackClusterModel.feedback_count.desc())
                .limit(10)
            )
            cluster_rows = (await session.scalars(cluster_stmt)).all()

        items = [
            ContentItem(
                item_key=r.item_key,
                headline=r.headline,
                body_text=r.body_text,
                author_name=r.author_name,
                published_at=r.published_at,
                tags=list(r.tags or []),
                view_count=r.view_count,
                like_count=r.like_count,
                share_count=r.share_count,
                comment_count=r.comment_count,
                ext_metrics=dict(r.ext_metrics or {}),
            )
            for r in item_rows
        ]
        clusters = [
            FeedbackCluster(
                cluster_id=c.cluster_id,
                topic_label=c.topic_label,
                topic_summary=c.topic_summary,
                feedback_count=c.feedback_count,
                ratio=c.ratio,
                total_likes=c.total_likes,
                sentiment_dist=dict(c.sentiment_dist or {}),
                sample_feedback_keys=list(c.sample_feedback_keys or []),
            )
            for c in cluster_rows
        ]
        return DatasetOverviewSnapshot(
            dataset_name=self._summary.name,
            source_type=self._summary.source_type,
            metric_definitions=self._summary.metric_definitions,
            stats=self._summary.stats,
            items=items,
            top_clusters=clusters,
        )

    async def execute_readonly_sql(self, sql: str) -> SqlQueryResult:
        rewritten = rewrite_sandboxed_sql(
            sql, self._summary.metric_definitions, max_limit=self._max_rows
        )
        async with self._session_factory() as session, session.begin():
            await session.execute(text("SET LOCAL TRANSACTION READ ONLY"))
            await session.execute(text("SET LOCAL statement_timeout = '3000ms'"))
            try:
                cursor = await session.execute(text(rewritten), {"dataset_id": self._dataset_id})
            except Exception as exc:
                raise ValidationFailedError(f"SQL execution error: {exc}") from exc
            columns = list(cursor.keys())
            fetched = cursor.mappings().all()

        rows = [
            {col: _json_cell(record.get(col)) for col in columns}
            for record in fetched[: self._max_rows]
        ]
        return SqlQueryResult(
            executed_sql=rewritten,
            columns=columns,
            rows=rows,
            truncated=len(fetched) >= self._max_rows,
        )

    async def search_feedbacks(self, params: FeedbackSearchQuery) -> list[FeedbackItem]:
        sql, bind = build_hybrid_search_query(self._dataset_id, params)
        async with self._session_factory() as session, session.begin():
            await session.execute(text("SET LOCAL TRANSACTION READ ONLY"))
            rows = (await session.execute(text(sql), bind)).all()
        return [_row_to_feedback(r) for r in rows]

    async def get_feedback_thread(self, feedback_key: str) -> FeedbackThread | None:
        async with self._session_factory() as session:
            target = await session.scalar(
                select(FeedbackItemModel).where(
                    FeedbackItemModel.dataset_id == self._dataset_id,
                    FeedbackItemModel.feedback_key == feedback_key,
                )
            )
            if target is None:
                return None
            root_key = target.parent_key or target.feedback_key
            root_row = (
                target
                if root_key == target.feedback_key
                else await session.scalar(
                    select(FeedbackItemModel).where(
                        FeedbackItemModel.dataset_id == self._dataset_id,
                        FeedbackItemModel.feedback_key == root_key,
                    )
                )
            ) or target
            reply_rows = (
                await session.scalars(
                    select(FeedbackItemModel)
                    .where(
                        FeedbackItemModel.dataset_id == self._dataset_id,
                        FeedbackItemModel.parent_key == root_row.feedback_key,
                    )
                    .order_by(FeedbackItemModel.published_at.asc().nulls_last())
                    .limit(30)
                )
            ).all()
        return FeedbackThread(
            root=_row_to_feedback(root_row),
            replies=[_row_to_feedback(r) for r in reply_rows],
        )
