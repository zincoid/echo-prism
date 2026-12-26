"""EvidenceCatalog: sequential ID assignment (`S*/M*/C*/R*`) and report grounding facade."""

from typing import Any

from app.agent.verifier import verify_report_against_evidence
from app.domain.analysis import (
    AnalysisMode,
    AnalysisReport,
    ChartIntent,
    EvidenceItem,
    EvidenceKind,
    ReportSection,
)
from app.domain.dataset import FeedbackItem
from app.domain.ports import DatasetOverviewSnapshot, FeedbackThread, SqlQueryResult

_PREFIX_BY_KIND = {
    EvidenceKind.OVERVIEW: "S",
    EvidenceKind.SQL: "M",
    EvidenceKind.FEEDBACK: "C",
    EvidenceKind.THREAD: "R",
}


class EvidenceCatalog:
    """Ground-truth registry assigning sequential `S*/M*/C*/R*` IDs without collision."""

    def __init__(self, existing: dict[str, dict[str, Any] | EvidenceItem] | None = None) -> None:
        self._items: dict[str, EvidenceItem] = {}
        self._counters: dict[str, int] = {"S": 0, "M": 0, "C": 0, "R": 0}
        for eid, raw in (existing or {}).items():
            item = raw if isinstance(raw, EvidenceItem) else EvidenceItem.model_validate(raw)
            self._items[eid] = item
            prefix = eid[0]
            if prefix in self._counters and eid[1:].isdigit():
                self._counters[prefix] = max(self._counters[prefix], int(eid[1:]))

    def _next_id(self, kind: EvidenceKind) -> str:
        prefix = _PREFIX_BY_KIND[kind]
        self._counters[prefix] += 1
        return f"{prefix}{self._counters[prefix]}"

    def get(self, evidence_id: str) -> EvidenceItem | None:
        return self._items.get(evidence_id)

    def all_items(self) -> dict[str, EvidenceItem]:
        return dict(self._items)

    def export_raw_map(self) -> dict[str, dict[str, Any]]:
        return {k: v.model_dump(mode="json") for k, v in self._items.items()}

    def register_overview(self, snapshot: DatasetOverviewSnapshot) -> EvidenceItem:
        eid = self._next_id(EvidenceKind.OVERVIEW)
        rows: list[dict[str, str | int | float | bool | None]] = [
            {
                "cluster_id": c.cluster_id,
                "topic_label": c.topic_label,
                "feedback_count": c.feedback_count,
                "ratio_pct": round(c.ratio * 100, 1),
                "total_likes": c.total_likes,
            }
            for c in snapshot.top_clusters
        ] or [
            {"sentiment": k, "feedback_count": v} for k, v in snapshot.stats.sentiment_dist.items()
        ]
        total_views = sum(it.view_count for it in snapshot.items)
        item = EvidenceItem(
            evidence_id=eid,
            kind=EvidenceKind.OVERVIEW,
            title=f"数据集全局基线：{snapshot.dataset_name}",
            summary=(
                f"内容数={snapshot.stats.item_count}，总曝光={total_views}，"
                f"原始反馈={snapshot.stats.raw_feedback_count}，"
                f"去重有效={snapshot.stats.unique_feedback_count}，"
                f"刷屏折叠率={snapshot.stats.spam_fold_ratio:.1%}"
            ),
            columns=list(rows[0].keys()) if rows else [],
            rows=rows,
        )
        self._items[eid] = item
        return item

    def register_sql(self, purpose: str, result: SqlQueryResult) -> EvidenceItem:
        eid = self._next_id(EvidenceKind.SQL)
        item = EvidenceItem(
            evidence_id=eid,
            kind=EvidenceKind.SQL,
            title=purpose[:120] or "SQL 统计聚合",
            summary=f"返回 {len(result.rows)} 行统计结果",
            sql_query=result.executed_sql,
            columns=result.columns,
            rows=result.rows,
        )
        self._items[eid] = item
        return item

    def register_feedbacks(self, query_label: str, items: list[FeedbackItem]) -> list[EvidenceItem]:
        created: list[EvidenceItem] = []
        for fb in items:
            eid = self._next_id(EvidenceKind.FEEDBACK)
            entry = EvidenceItem(
                evidence_id=eid,
                kind=EvidenceKind.FEEDBACK,
                title=f"用户原话 ({query_label or fb.aspect})",
                summary=(
                    f"点赞={fb.like_count} | 情感={fb.sentiment.value} | "
                    f"折叠权重={fb.duplicate_weight}"
                ),
                quote_text=fb.raw_text,
                author_name=fb.author_name,
                item_key=fb.item_key,
                feedback_key=fb.feedback_key,
                like_count=fb.like_count,
                sentiment=fb.sentiment.value,
                intent=fb.intent.value,
                published_at=fb.published_at.isoformat() if fb.published_at else None,
            )
            self._items[eid] = entry
            created.append(entry)
        return created

    def register_thread(self, thread: FeedbackThread) -> EvidenceItem:
        eid = self._next_id(EvidenceKind.THREAD)
        root = thread.root
        entry = EvidenceItem(
            evidence_id=eid,
            kind=EvidenceKind.THREAD,
            title=f"对话楼层溯源 #{root.feedback_key}",
            summary=f"主评点赞={root.like_count}，共展开 {len(thread.replies)} 条回复",
            quote_text=root.raw_text,
            author_name=root.author_name,
            item_key=root.item_key,
            feedback_key=root.feedback_key,
            like_count=root.like_count,
            sentiment=root.sentiment.value,
            intent=root.intent.value,
            thread_replies=[
                {
                    "feedback_key": r.feedback_key,
                    "author_name": r.author_name,
                    "text": r.raw_text,
                    "like_count": r.like_count,
                }
                for r in thread.replies[:15]
            ],
        )
        self._items[eid] = entry
        return entry

    def render_prompt_digest(self) -> str:
        lines: list[str] = []
        for eid, ev in self._items.items():
            if ev.kind in {EvidenceKind.OVERVIEW, EvidenceKind.SQL}:
                lines.append(
                    f"[{eid}] ({ev.kind.value}) {ev.title} | {ev.summary} | "
                    f"cols={ev.columns} | rows={ev.rows[:15]}"
                )
            else:
                quote = (ev.quote_text or "")[:200]
                lines.append(
                    f"[{eid}] ({ev.kind.value}) item={ev.item_key} author={ev.author_name} "
                    f"likes={ev.like_count} sentiment={ev.sentiment}: {quote}"
                )
        return "\n".join(lines) if lines else "(No evidence collected yet)"

    def verify_and_ground_report(
        self,
        *,
        resolved_mode: AnalysisMode,
        headline: str,
        executive_summary: str,
        key_takeaways: list[str],
        sections: list[ReportSection],
        action_recommendations: list[str],
        limitations: list[str],
        chart_intents: list[ChartIntent],
    ) -> tuple[AnalysisReport, int, int]:
        return verify_report_against_evidence(
            evidence_items=self._items,
            resolved_mode=resolved_mode,
            headline=headline,
            executive_summary=executive_summary,
            key_takeaways=key_takeaways,
            sections=sections,
            action_recommendations=action_recommendations,
            limitations=limitations,
            chart_intents=chart_intents,
        )
