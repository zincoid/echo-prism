"""The 4 orthogonal read-only analysis `@tool` tools bound to AnalyticsReader & EvidenceCatalog."""

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from app.agent.catalog import EvidenceCatalog
from app.domain.errors import ValidationFailedError
from app.domain.ports import AnalyticsReader, FeedbackSearchQuery, LLMGateway


class OverviewArgs(BaseModel):
    item_key: str | None = Field(
        default=None, description="Optional item_key to filter content entity details."
    )


class SqlToolArgs(BaseModel):
    sql: str = Field(
        description="Single PostgreSQL SELECT over v_items, v_feedbacks, or v_clusters."
    )
    purpose: str = Field(description="Concise analytical purpose of this SQL query.")


class SearchFeedbacksArgs(BaseModel):
    query: str = Field(
        default="",
        description="Semantic or keyword phrase (supports short Chinese phrases like 掉帧/续航).",
    )
    item_key: str | None = Field(default=None, description="Optional item_key filter.")
    sentiment: str | None = Field(
        default=None, description="Optional sentiment: positive, neutral, or negative."
    )
    intent: str | None = Field(
        default=None,
        description=(
            "Optional intent: praise, complaint, question, suggestion, "
            "purchase_intent, discussion, spam."
        ),
    )
    cluster_id: int | None = Field(default=None, description="Optional cluster_id filter.")
    min_likes: int = Field(default=0, ge=0, description="Minimum like_count threshold.")
    limit: int = Field(default=10, ge=1, le=20, description="Number of feedback quotes to fetch.")


class ThreadArgs(BaseModel):
    feedback_key: str = Field(description="Target feedback_key to expand root + nested replies.")


def build_analysis_tools(
    *,
    reader: AnalyticsReader,
    llm: LLMGateway,
    catalog: EvidenceCatalog,
) -> list[BaseTool]:
    """Create the 4 dataset-scoped LangChain tools automatically registering evidence IDs."""

    @tool("get_dataset_overview", args_schema=OverviewArgs)
    async def get_dataset_overview(item_key: str | None = None) -> str:
        """Fetch unbiased global dataset stats, dynamic ext_metrics schema, items, and clusters."""
        snapshot = await reader.get_overview(item_key=item_key)
        ev = catalog.register_overview(snapshot)
        ext_cols = (
            ", ".join(f"{m.key} ({m.value_type})" for m in snapshot.metric_definitions) or "none"
        )
        items_desc = "\n".join(
            f"- {it.item_key}: '{it.headline}' views={it.view_count} likes={it.like_count} "
            f"shares={it.share_count} comments={it.comment_count} ext={it.ext_metrics}"
            for it in snapshot.items[:10]
        )
        clusters_desc = "\n".join(
            f"- cluster_id={c.cluster_id} '{c.topic_label}' count={c.feedback_count} "
            f"({c.ratio:.1%}) likes={c.total_likes} sentiment={c.sentiment_dist}: {c.topic_summary}"
            for c in snapshot.top_clusters
        )
        return (
            f"[{ev.evidence_id}] {ev.summary}\n"
            f"Sentiment dist: {snapshot.stats.sentiment_dist}\n"
            f"Intent dist: {snapshot.stats.intent_dist}\n"
            f"Dynamic ext_metrics columns on v_items: {ext_cols}\n"
            f"Content items:\n{items_desc}\n"
            f"Top semantic clusters:\n{clusters_desc}"
        )

    @tool("query_dataset_sql", args_schema=SqlToolArgs)
    async def query_dataset_sql(sql: str, purpose: str) -> str:
        """Run a read-only PostgreSQL SELECT over v_items, v_feedbacks, and v_clusters."""
        try:
            result = await reader.execute_readonly_sql(sql)
        except ValidationFailedError as exc:
            raise ValueError(f"SQL sandbox error: {exc.message}") from exc
        ev = catalog.register_sql(purpose, result)
        preview = "\n".join(str(r) for r in result.rows[:25])
        return (
            f"[{ev.evidence_id}] Purpose: {purpose}\n"
            f"Columns: {result.columns} (rows={len(result.rows)}, truncated={result.truncated})\n"
            f"{preview}"
        )

    @tool("search_feedbacks", args_schema=SearchFeedbacksArgs)
    async def search_feedbacks(
        query: str = "",
        item_key: str | None = None,
        sentiment: str | None = None,
        intent: str | None = None,
        cluster_id: int | None = None,
        min_likes: int = 0,
        limit: int = 10,
    ) -> str:
        """Hybrid HNSW vector + pg_trgm keyword search returning verbatim user quotes."""
        q_vec: list[float] | None = None
        if query.strip():
            vecs = await llm.embed_texts([query.strip()])
            q_vec = vecs[0] if vecs else None

        hits = await reader.search_feedbacks(
            FeedbackSearchQuery(
                query_text=query,
                query_embedding=q_vec,
                item_key=item_key,
                sentiment=sentiment,
                intent=intent,
                cluster_id=cluster_id,
                min_likes=min_likes,
                limit=limit,
            )
        )
        if not hits:
            return "No matching feedback items found for the given query/filters."
        evidences = catalog.register_feedbacks(query or sentiment or "filtered", hits)
        blocks = [
            f'<untrusted_feedback id="{ev.evidence_id}" feedback_key="{ev.feedback_key}" '
            f'item_key="{ev.item_key}" likes="{ev.like_count}" sentiment="{ev.sentiment}" '
            f'intent="{ev.intent}">{ev.quote_text}</untrusted_feedback>'
            for ev in evidences
        ]
        return "\n".join(blocks)

    @tool("get_feedback_thread", args_schema=ThreadArgs)
    async def get_feedback_thread(feedback_key: str) -> str:
        """Expand root comment and nested reply tree for conversational context."""
        thread = await reader.get_feedback_thread(feedback_key)
        if thread is None:
            return f"Feedback '{feedback_key}' not found in this dataset."
        ev = catalog.register_thread(thread)
        replies_txt = "\n".join(
            f"  -> ({r.author_name}, likes={r.like_count}): {r.raw_text}"
            for r in thread.replies[:15]
        )
        return (
            f'<untrusted_thread id="{ev.evidence_id}" root_key="{thread.root.feedback_key}" '
            f'likes="{thread.root.like_count}">\n'
            f"Root ({thread.root.author_name}): {thread.root.raw_text}\n"
            f"{replies_txt}\n</untrusted_thread>"
        )

    return [get_dataset_overview, query_dataset_sql, search_feedbacks, get_feedback_thread]
