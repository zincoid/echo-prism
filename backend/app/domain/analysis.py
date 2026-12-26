"""Pure Pydantic contracts for attribution reports, evidence citations, charts, and scoring."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class AnalysisMode(StrEnum):
    AUTO = "AUTO"
    SENTIMENT = "SENTIMENT"
    ATTRIBUTION = "ATTRIBUTION"
    TOPIC_MINING = "TOPIC_MINING"
    COMPARISON = "COMPARISON"


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    BUDGET_EXHAUSTED = "budget_exhausted"
    CANCELLED = "cancelled"
    FAILED = "failed"


class EvidenceKind(StrEnum):
    OVERVIEW = "overview"
    SQL = "sql"
    FEEDBACK = "feedback"
    THREAD = "thread"


class EvidenceItem(BaseModel):
    """Immutable ground-truth evidence entry registered in EvidenceCatalog (`S*/M*/C*/R*`)."""

    evidence_id: str = Field(pattern=r"^[SMCR]\d+$")
    kind: EvidenceKind
    title: str
    summary: str = ""
    sql_query: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, str | int | float | bool | None]] = Field(default_factory=list)
    quote_text: str | None = None
    author_name: str | None = None
    item_key: str | None = None
    feedback_key: str | None = None
    like_count: int | None = None
    sentiment: str | None = None
    intent: str | None = None
    published_at: str | None = None
    thread_replies: list[dict[str, str | int | None]] = Field(default_factory=list)


class ChartIntent(BaseModel):
    """Declarative chart specification emitted by LLM; actual data comes from evidence rows."""

    chart_id: str = Field(default="chart_1")
    title: str
    chart_type: Literal["bar", "line", "pie", "horizontal_bar"] = "bar"
    source_evidence_id: str = Field(pattern=r"^[SM]\d+$")
    x_field: str
    y_fields: list[str] = Field(min_length=1, max_length=4)


class RenderedChart(BaseModel):
    """Deterministically generated ECharts option bound to a verified `S*` or `M*` evidence item."""

    chart_id: str
    title: str
    chart_type: str
    source_evidence_id: str
    option: dict[str, Any]


class ReportSection(BaseModel):
    """Structured section of an attribution report with explicit evidence citations."""

    heading: str
    claim: str
    supporting_points: list[str] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)


class AnalysisReport(BaseModel):
    """Verified structured report delivered to the workbench."""

    resolved_mode: AnalysisMode
    headline: str
    executive_summary: str
    key_takeaways: list[str] = Field(default_factory=list)
    sections: list[ReportSection] = Field(default_factory=list)
    action_recommendations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    chart_intents: list[ChartIntent] = Field(default_factory=list)
    charts: list[RenderedChart] = Field(default_factory=list)
    evidence_map: dict[str, EvidenceItem] = Field(default_factory=dict)
    verification_warnings: list[str] = Field(default_factory=list)


class CriticVerdict(BaseModel):
    """Structured quality gate decision emitted by the critic node."""

    approved: bool
    coverage_ok: bool = True
    sample_bias_ok: bool = True
    critique_notes: str = ""
    missing_queries: list[str] = Field(default_factory=list)


class QualityScorecard(BaseModel):
    """Deterministic online/offline evaluation scorecard."""

    citation_precision: float = Field(ge=0.0, le=1.0)
    numeric_consistency: float = Field(ge=0.0, le=1.0)
    evidence_diversity: float = Field(ge=0.0, le=1.0)
    section_grounding_rate: float = Field(ge=0.0, le=1.0)
    overall_score: float = Field(ge=0.0, le=1.0)
    notes: list[str] = Field(default_factory=list)


class TokenUsage(BaseModel):
    """Accumulated LLM token usage across reasoning and fast models."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
        )


class TaskTelemetry(BaseModel):
    """Execution telemetry persisted with an analysis task."""

    token_usage: TokenUsage = Field(default_factory=TokenUsage)
    tool_steps: int = 0
    critic_rounds: int = 0
    evidence_count: int = 0
    stripped_citations: int = 0
    numeric_warnings: int = 0
    node_durations_ms: dict[str, int] = Field(default_factory=dict)


class FollowupTurn(BaseModel):
    """Grounded multi-turn follow-up Q&A entry reusing the task's EvidenceCatalog."""

    question: str
    answer: str
    citation_ids: list[str] = Field(default_factory=list)
    new_evidence: dict[str, EvidenceItem] = Field(default_factory=dict)
    created_at: datetime


class TaskProgressEvent(BaseModel):
    """Real-time progress payload broadcast over Redis Pub/Sub and SSE."""

    task_id: str
    status: TaskStatus
    stage: str
    message: str
    detail: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime


class AnalysisTaskRecord(BaseModel):
    """Full representation of an analysis task returned to API consumers."""

    id: str
    dataset_id: int
    user_id: int
    user_goal: str
    mode: AnalysisMode
    status: TaskStatus
    current_stage: str = "queued"
    user_rating: int | None = None
    report: AnalysisReport | None = None
    followups: list[FollowupTurn] = Field(default_factory=list)
    evaluation: QualityScorecard | None = None
    telemetry: TaskTelemetry = Field(default_factory=TaskTelemetry)
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class FailedTaskRecord(BaseModel):
    """Dead-lettered async job ledger record supporting admin inspection and replay."""

    id: int
    task_type: Literal["dataset_ingest", "agent_analyze"]
    target_id: str
    payload: dict[str, Any] = Field(default_factory=dict)
    error_type: str
    error_message: str
    attempts: int
    status: Literal["dead_lettered", "replayed"]
    created_at: datetime
