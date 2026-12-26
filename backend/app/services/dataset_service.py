"""Polymorphic dataset ingestion, deduplication, and 4-stage batch enrichment orchestration."""

import asyncio
import inspect
from collections import Counter
from typing import Any

from app.datasources.registry import DataSourceRegistry
from app.domain.dataset import DatasetStats, DatasetStatus, DatasetSummary, SourceSpec
from app.domain.errors import ResourceNotFoundError, TransientError, ValidationFailedError
from app.domain.ports import LLMGateway
from app.infra.db.dataset_repo import DatasetRepository
from app.infra.mq.publisher import MqPublisher
from app.infra.mq.topology import RK_DATASET_INGEST
from app.infra.redis.pubsub import EventBroadcaster
from app.infra.redis.rate_limit import SlidingWindowRateLimiter
from app.logging import bind_trace_context, get_logger
from app.pipeline.cleaner import clean_and_fold_feedbacks
from app.pipeline.clusterer import FeedbackClusterer
from app.pipeline.embedder import FeedbackEmbedder
from app.pipeline.tagger import FeedbackTagger

logger = get_logger(__name__)


class DatasetService:
    """Coordinates dataset validation, active-hash deduplication, and worker enrichment."""

    def __init__(
        self,
        *,
        registry: DataSourceRegistry,
        dataset_repo: DatasetRepository,
        publisher: MqPublisher,
        broadcaster: EventBroadcaster,
        rate_limiter: SlidingWindowRateLimiter,
        llm: LLMGateway,
        embedding_dim: int = 1024,
    ) -> None:
        self._registry = registry
        self._repo = dataset_repo
        self._publisher = publisher
        self._broadcaster = broadcaster
        self._rate_limiter = rate_limiter
        self._tagger = FeedbackTagger(llm)
        self._embedder = FeedbackEmbedder(llm, expected_dim=embedding_dim)
        self._clusterer = FeedbackClusterer(llm)

    def supported_sources(self) -> list[str]:
        return self._registry.list_types()

    async def submit_dataset(
        self, *, user_id: int, spec: SourceSpec
    ) -> tuple[DatasetSummary, bool]:
        """Validate and enqueue a dataset; returns `(summary, reused_existing)`."""
        adapter = self._registry.get(spec.source_type)
        content_hash = adapter.compute_fingerprint(spec)

        existing = await self._repo.find_active_by_hash(user_id, content_hash)
        if existing is not None:
            if existing.status == DatasetStatus.CANCELLED:
                return await self.retry_dataset(existing.id, user_id=user_id), False
            logger.info("dataset_reused_by_hash", dataset_id=existing.id, user_id=user_id)
            return existing, True

        await self._rate_limiter.check_or_raise(scope="dataset_submit", user_id=user_id)
        await adapter.validate(spec)

        summary = await self._repo.create_pending(
            user_id=user_id, spec=spec, content_hash=content_hash
        )
        await self._publisher.publish(RK_DATASET_INGEST, {"dataset_id": summary.id})
        logger.info("dataset_enqueued", dataset_id=summary.id, source_type=spec.source_type)
        return summary, False

    async def _attach_live_stages(self, summaries: list[DatasetSummary]) -> list[DatasetSummary]:
        in_flight = [
            s.id for s in summaries if s.status in {DatasetStatus.PENDING, DatasetStatus.PROCESSING}
        ]
        if not in_flight:
            return summaries
        stage_map = await self._broadcaster.get_dataset_stages(in_flight)
        result: list[DatasetSummary] = []
        for s in summaries:
            if s.id in stage_map:
                stage, detail = stage_map[s.id]
                result.append(
                    s.model_copy(update={"processing_stage": stage, "processing_detail": detail})
                )
            elif s.status == DatasetStatus.PENDING:
                result.append(s.model_copy(update={"processing_stage": "queued"}))
            else:
                result.append(s)
        return result

    async def get_dataset(self, dataset_id: int, *, user_id: int) -> DatasetSummary:
        summary = await self._repo.get_summary(dataset_id, user_id=user_id)
        if summary is None:
            raise ResourceNotFoundError(f"Dataset {dataset_id} not found")
        return (await self._attach_live_stages([summary]))[0]

    async def list_datasets(self, *, user_id: int) -> list[DatasetSummary]:
        rows = await self._repo.list_by_user(user_id)
        return await self._attach_live_stages(rows)

    async def cancel_dataset(self, dataset_id: int, *, user_id: int) -> DatasetSummary:
        summary = await self.get_dataset(dataset_id, user_id=user_id)
        if summary.status in {DatasetStatus.READY, DatasetStatus.FAILED, DatasetStatus.CANCELLED}:
            return summary
        await self._repo.cancel_dataset(dataset_id, user_id=user_id)
        await self._broadcaster.signal_task_cancel(dataset_id, scope="dataset")
        await self._broadcaster.set_dataset_stage(dataset_id, "failed")
        return await self.get_dataset(dataset_id, user_id=user_id)

    async def retry_dataset(self, dataset_id: int, *, user_id: int) -> DatasetSummary:
        summary = await self.get_dataset(dataset_id, user_id=user_id)
        if summary.status not in {DatasetStatus.FAILED, DatasetStatus.CANCELLED}:
            raise ValidationFailedError("Only failed or cancelled datasets can be retried")
        await self._rate_limiter.check_or_raise(scope="dataset_submit", user_id=user_id)
        await self._broadcaster.clear_task_cancel(dataset_id, scope="dataset")
        await self._repo.reset_for_replay(dataset_id, user_id=user_id)
        await self._publisher.publish(RK_DATASET_INGEST, {"dataset_id": dataset_id})
        return await self.get_dataset(dataset_id, user_id=user_id)

    async def delete_dataset(self, dataset_id: int, *, user_id: int) -> None:
        deleted = await self._repo.delete_dataset(dataset_id, user_id=user_id)
        if not deleted:
            raise ResourceNotFoundError(f"Dataset {dataset_id} not found")
        await self._broadcaster.signal_task_cancel(dataset_id, scope="dataset")
        await self._broadcaster.set_dataset_stage(dataset_id, "failed")

    async def process_ingestion(
        self, dataset_id: int, *, final_attempt: bool = True
    ) -> DatasetSummary | None:
        """Worker entrypoint: polymorphic fetch -> clean -> tag & embed -> cluster -> commit."""
        bind_trace_context(dataset_id=dataset_id)
        loaded = await self._repo.load_source_spec(dataset_id)
        if loaded is None:
            return None
        current, spec = loaded
        if current.status in {DatasetStatus.READY, DatasetStatus.CANCELLED}:
            return current
        if await self._broadcaster.is_task_cancelled(dataset_id, scope="dataset"):
            return current

        await self._repo.mark_processing(dataset_id)
        await self._notify(dataset_id, "fetching", "连接中")

        async def _on_fetch(done: int, total: int) -> None:
            await self._notify(dataset_id, "fetching", f"{done}/{total}")

        async def _on_tag(done: int, total: int) -> None:
            await self._notify(dataset_id, "enriching", f"{done}/{total}")

        async def _run_pipeline() -> DatasetSummary | None:
            adapter = self._registry.get(spec.source_type)
            fetch_fn: Any = adapter.fetch
            if "on_progress" in inspect.signature(fetch_fn).parameters:
                canonical = await fetch_fn(spec, on_progress=_on_fetch)
            else:
                canonical = await adapter.fetch(spec)

            raw_count = len(canonical.feedbacks)
            await self._notify(dataset_id, "cleaning", f"{raw_count} 条")
            folded, fold_ratio = clean_and_fold_feedbacks(canonical.feedbacks)

            await self._notify(dataset_id, "enriching", f"0/{len(folded)}")
            tagged, (embedded_only, coverage) = await asyncio.gather(
                self._tagger.tag_feedbacks(folded, on_progress=_on_tag),
                self._embedder.embed_feedbacks(folded),
            )
            embedded_items = [
                t.model_copy(update={"embedding": e.embedding})
                for t, e in zip(tagged, embedded_only, strict=False)
            ]

            await self._notify(dataset_id, "clustering", f"{len(embedded_items)} 条")
            clustered_items, clusters = await self._clusterer.cluster_feedbacks(embedded_items)

            stats = DatasetStats(
                item_count=len(canonical.items),
                raw_feedback_count=raw_count,
                unique_feedback_count=len(clustered_items),
                spam_fold_ratio=fold_ratio,
                cluster_count=len(clusters),
                embedding_coverage=coverage,
                sentiment_dist=dict(Counter(fb.sentiment.value for fb in clustered_items)),
                intent_dist=dict(Counter(fb.intent.value for fb in clustered_items)),
            )
            ready = await self._repo.save_ingested_data(
                dataset_id=dataset_id,
                name=canonical.name,
                metric_definitions=canonical.metric_definitions,
                stats=stats,
                items=canonical.items,
                feedbacks=clustered_items,
                clusters=clusters,
            )
            if ready is not None:
                await self._notify(dataset_id, "ready", "Dataset ready for attribution analysis")
            return ready

        try:
            outcome, cancelled = await self._broadcaster.run_with_cancel_watch(
                dataset_id, _run_pipeline(), scope="dataset"
            )
            if cancelled:
                await self._broadcaster.set_dataset_stage(dataset_id, "failed")
                return await self._repo.get_summary(dataset_id)
            return outcome
        except asyncio.CancelledError:
            await self._broadcaster.set_dataset_stage(dataset_id, "failed")
            return await self._repo.get_summary(dataset_id)
        except Exception as exc:
            if await self._broadcaster.is_task_cancelled(dataset_id, scope="dataset"):
                await self._broadcaster.set_dataset_stage(dataset_id, "failed")
                return await self._repo.get_summary(dataset_id)
            if isinstance(exc, TransientError) and not final_attempt:
                await self._notify(dataset_id, "retrying", str(exc)[:300])
                raise
            await self._repo.mark_failed(dataset_id, str(exc))
            await self._notify(dataset_id, "failed", str(exc)[:300])
            raise

    async def _notify(self, dataset_id: int, stage: str, message: str) -> None:
        await self._broadcaster.set_dataset_stage(dataset_id, stage, message)
        channel = EventBroadcaster.dataset_channel(dataset_id)
        await self._broadcaster.publish(
            channel, {"dataset_id": dataset_id, "stage": stage, "message": message}
        )
