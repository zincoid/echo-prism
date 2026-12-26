"""Platform-agnostic canonical dataset, content item, feedback, and cluster models."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DatasetStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    CANCELLED = "cancelled"
    FAILED = "failed"


class UserRole(StrEnum):
    USER = "USER"
    ADMIN = "ADMIN"


class UserAccount(BaseModel):
    """Authenticated user identity contract."""

    id: int
    username: str
    role: UserRole = UserRole.USER
    created_at: datetime


class SentimentLabel(StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"


class IntentLabel(StrEnum):
    PRAISE = "praise"
    COMPLAINT = "complaint"
    QUESTION = "question"
    SUGGESTION = "suggestion"
    PURCHASE_INTENT = "purchase_intent"
    DISCUSSION = "discussion"
    SPAM = "spam"


class MetricDefinition(BaseModel):
    """Self-describing numeric extension metric projected as a typed SQL sandbox column."""

    model_config = ConfigDict(frozen=True)

    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,47}$")
    label: str
    value_type: Literal["int", "float"] = "float"
    unit: str = ""


class SourceSpec(BaseModel):
    """Polymorphic input specification passed to a DataSourceAdapter."""

    source_type: str = Field(min_length=2, max_length=32)
    name: str = Field(default="", max_length=200)
    source_uri: str = ""
    raw_bytes: bytes | None = Field(default=None, repr=False)
    filename: str = ""
    column_mapping: dict[str, str] = Field(default_factory=dict)
    options: dict[str, str | int | float | bool] = Field(default_factory=dict)


class ContentItem(BaseModel):
    """Platform-agnostic content entity (video work, social post, article, product note)."""

    item_key: str = Field(min_length=1, max_length=128)
    headline: str = ""
    body_text: str = ""
    author_name: str = ""
    published_at: datetime | None = None
    tags: list[str] = Field(default_factory=list)
    view_count: int = Field(default=0, ge=0)
    like_count: int = Field(default=0, ge=0)
    share_count: int = Field(default=0, ge=0)
    comment_count: int = Field(default=0, ge=0)
    ext_metrics: dict[str, float | int] = Field(default_factory=dict)


class FeedbackItem(BaseModel):
    """Interactive comment, review, or nested reply tied to a ContentItem."""

    feedback_key: str = Field(min_length=1, max_length=128)
    item_key: str = Field(min_length=1, max_length=128)
    parent_key: str | None = None
    author_name: str = ""
    raw_text: str = Field(min_length=1)
    clean_text: str = ""
    like_count: int = Field(default=0, ge=0)
    reply_count: int = Field(default=0, ge=0)
    duplicate_weight: int = Field(default=1, ge=1)
    published_at: datetime | None = None
    sentiment: SentimentLabel = SentimentLabel.NEUTRAL
    intent: IntentLabel = IntentLabel.DISCUSSION
    aspect: str = "general"
    cluster_id: int | None = None
    embedding: list[float] | None = Field(default=None, repr=False)


class FeedbackCluster(BaseModel):
    """Semantic topic cluster discovered across deduplicated feedback items."""

    cluster_id: int = Field(ge=0)
    topic_label: str
    topic_summary: str
    feedback_count: int = Field(ge=0)
    ratio: float = Field(ge=0.0, le=1.0)
    total_likes: int = Field(default=0, ge=0)
    sentiment_dist: dict[str, int] = Field(default_factory=dict)
    sample_feedback_keys: list[str] = Field(default_factory=list)


class DatasetStats(BaseModel):
    """Aggregated ingestion and spam-folding statistics for a dataset."""

    item_count: int = 0
    raw_feedback_count: int = 0
    unique_feedback_count: int = 0
    spam_fold_ratio: float = 0.0
    cluster_count: int = 0
    embedding_coverage: float = 0.0
    sentiment_dist: dict[str, int] = Field(default_factory=dict)
    intent_dist: dict[str, int] = Field(default_factory=dict)


class CanonicalDataset(BaseModel):
    """Normalized output produced by any DataSourceAdapter before enrichment."""

    name: str
    source_type: str
    source_uri: str = ""
    metric_definitions: list[MetricDefinition] = Field(default_factory=list)
    items: list[ContentItem]
    feedbacks: list[FeedbackItem]


class DatasetSummary(BaseModel):
    """Persisted dataset representation returned by services and HTTP APIs."""

    id: int
    user_id: int
    name: str
    source_type: str
    source_uri: str = ""
    status: DatasetStatus
    processing_stage: str = ""
    processing_detail: str = ""
    metric_definitions: list[MetricDefinition] = Field(default_factory=list)
    stats: DatasetStats = Field(default_factory=DatasetStats)
    error_message: str | None = None
    created_at: datetime
