"""The 3 core polymorphic Protocol ports isolating core logic from external I/O."""

from collections.abc import Sequence
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, Field

from app.domain.analysis import TokenUsage
from app.domain.dataset import (
    CanonicalDataset,
    ContentItem,
    DatasetStats,
    FeedbackCluster,
    FeedbackItem,
    MetricDefinition,
    SourceSpec,
)

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class FeedbackSearchQuery(BaseModel):
    """Parameters for hybrid vector (HNSW) + trigram (`pg_trgm`) RRF feedback search."""

    query_text: str = ""
    query_embedding: list[float] | None = Field(default=None, repr=False)
    item_key: str | None = None
    sentiment: str | None = None
    intent: str | None = None
    cluster_id: int | None = None
    min_likes: int = Field(default=0, ge=0)
    limit: int = Field(default=12, ge=1, le=30)


class DatasetOverviewSnapshot(BaseModel):
    """Unbiased global or single-item baseline snapshot returned by AnalyticsReader."""

    dataset_name: str
    source_type: str
    metric_definitions: list[MetricDefinition] = Field(default_factory=list)
    stats: DatasetStats
    items: list[ContentItem] = Field(default_factory=list)
    top_clusters: list[FeedbackCluster] = Field(default_factory=list)


class SqlQueryResult(BaseModel):
    """Tabular result returned from the read-only SQL sandbox."""

    executed_sql: str
    columns: list[str]
    rows: list[dict[str, str | int | float | bool | None]]
    truncated: bool = False


class FeedbackThread(BaseModel):
    """Root feedback item together with its chronological reply chain."""

    root: FeedbackItem
    replies: list[FeedbackItem] = Field(default_factory=list)


class DataSourceAdapter(Protocol):
    """Port 1: Pluggable data-source ingestion adapter (`Bilibili`, `CSV/ZIP`, `Weibo`, ...)."""

    source_type: str

    def compute_fingerprint(self, spec: SourceSpec) -> str:
        """Compute deterministic content hash for per-user dataset deduplication."""
        ...

    async def validate(self, spec: SourceSpec) -> None:
        """Fast synchronous/edge sanity check (SSRF check, header probe, size check)."""
        ...

    async def fetch(self, spec: SourceSpec) -> CanonicalDataset:
        """Fetch or parse input payload into a normalized CanonicalDataset."""
        ...


class AnalyticsReader(Protocol):
    """Port 2: Object-capability dataset-scoped read-only analytical query reader."""

    async def get_overview(self, item_key: str | None = None) -> DatasetOverviewSnapshot:
        """Return dataset-wide or item-scoped baseline metrics, distributions, and clusters."""
        ...

    async def execute_readonly_sql(self, sql: str) -> SqlQueryResult:
        """Validate, rewrite via sqlglot AST, and run a read-only SELECT query."""
        ...

    async def search_feedbacks(self, params: FeedbackSearchQuery) -> list[FeedbackItem]:
        """Run hybrid HNSW vector + pg_trgm GIN RRF ranked search over dataset feedbacks."""
        ...

    async def get_feedback_thread(self, feedback_key: str) -> FeedbackThread | None:
        """Fetch root feedback and all direct/nested replies matching feedback_key."""
        ...


class LLMGateway(Protocol):
    """Port 3: Tiered OpenAI-compatible reasoning, fast-tagging, and embedding gateway."""

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[SchemaT],
        fast: bool = False,
    ) -> tuple[SchemaT, TokenUsage]:
        """Invoke reasoning or fast LLM bound to a Pydantic v2 output schema."""
        ...

    async def invoke_with_tools(
        self,
        *,
        messages: Sequence[Any],
        tools: Sequence[Any],
    ) -> tuple[Any, TokenUsage]:
        """Invoke reasoning LLM with bound tools, returning `(AIMessage, TokenUsage)`."""
        ...

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]] | None:
        """Batch-compute normalized embeddings, returning None when disabled or unavailable."""
        ...
