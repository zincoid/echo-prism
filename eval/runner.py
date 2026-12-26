"""Offline golden benchmark runner directly reusing `AttributionGraphRunner` & `evaluate_report`."""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TypeVar

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from langchain_core.messages import AIMessage  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from app.agent.graph import AttributionGraphRunner  # noqa: E402
from app.agent.modes import ModeDecision  # noqa: E402
from app.agent.nodes import PlanDraft, ReportDraft  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.domain.analysis import (  # noqa: E402
    AnalysisMode,
    ChartIntent,
    CriticVerdict,
    ReportSection,
    TokenUsage,
)
from app.domain.dataset import (  # noqa: E402
    ContentItem,
    DatasetStats,
    FeedbackCluster,
    FeedbackItem,
    IntentLabel,
    MetricDefinition,
    SentimentLabel,
)
from app.domain.ports import (  # noqa: E402
    DatasetOverviewSnapshot,
    FeedbackSearchQuery,
    FeedbackThread,
    LLMGateway,
    SqlQueryResult,
)
from app.infra.llm.client import OpenAICompatibleLLMGateway  # noqa: E402

SchemaT = TypeVar("SchemaT", bound=BaseModel)
GOLDEN_PATH = Path(__file__).resolve().parent / "golden_tasks.json"


class GoldenFixtureReader:
    """Deterministic multi-item dataset fixture reader for offline benchmark execution."""

    async def get_overview(self, item_key: str | None = None) -> DatasetOverviewSnapshot:
        return DatasetOverviewSnapshot(
            dataset_name="Golden Benchmark Dataset",
            source_type="csv_package",
            metric_definitions=[
                MetricDefinition(key="favorite_count", label="Favorites", value_type="int")
            ],
            stats=DatasetStats(
                item_count=2,
                raw_feedback_count=120,
                unique_feedback_count=100,
                spam_fold_ratio=0.1667,
                cluster_count=2,
                sentiment_dist={"negative": 55, "positive": 30, "neutral": 15},
                intent_dist={"complaint": 50, "praise": 30, "question": 20},
            ),
            items=[
                ContentItem(
                    item_key="POST-101",
                    headline="Air Buds Pro 3 首发体验",
                    view_count=482000,
                    like_count=26400,
                    share_count=5120,
                    comment_count=65,
                    ext_metrics={"favorite_count": 14900},
                ),
                ContentItem(
                    item_key="POST-102",
                    headline="百元快充头横评",
                    view_count=315000,
                    like_count=19800,
                    share_count=6430,
                    comment_count=35,
                    ext_metrics={"favorite_count": 22100},
                ),
            ],
            top_clusters=[
                FeedbackCluster(
                    cluster_id=0,
                    topic_label="降噪续航缩水",
                    topic_summary="开启深度降噪后续航缩短至4小时。",
                    feedback_count=55,
                    ratio=0.55,
                    total_likes=980,
                    sentiment_dist={"negative": 55},
                ),
                FeedbackCluster(
                    cluster_id=1,
                    topic_label="低频降噪与温控好评",
                    topic_summary="地铁降噪干净且充电器满载温控稳定。",
                    feedback_count=30,
                    ratio=0.30,
                    total_likes=510,
                    sentiment_dist={"positive": 30},
                ),
            ],
        )

    async def execute_readonly_sql(self, sql: str) -> SqlQueryResult:
        return SqlQueryResult(
            executed_sql=sql,
            columns=["sentiment", "cnt"],
            rows=[
                {"sentiment": "negative", "cnt": 55},
                {"sentiment": "positive", "cnt": 30},
                {"sentiment": "neutral", "cnt": 15},
            ],
        )

    async def search_feedbacks(self, params: FeedbackSearchQuery) -> list[FeedbackItem]:
        return [
            FeedbackItem(
                feedback_key="FB-1001",
                item_key="POST-101",
                author_name="路人甲",
                raw_text="开启深度降噪后单次续航只有4个小时出头，缩水明显！",
                clean_text="开启深度降噪后单次续航只有4个小时出头，缩水明显！",
                like_count=428,
                sentiment=SentimentLabel.NEGATIVE,
                intent=IntentLabel.COMPLAINT,
                aspect="续航功耗",
            )
        ]

    async def get_feedback_thread(self, feedback_key: str) -> FeedbackThread | None:
        root = FeedbackItem(
            feedback_key="FB-1001",
            item_key="POST-101",
            author_name="路人甲",
            raw_text="开启深度降噪后单次续航只有4个小时出头！",
            like_count=428,
        )
        return FeedbackThread(root=root, replies=[])


class DeterministicBenchmarkLLM:
    """Offline dry-run LLM exercising full StateGraph + ToolNode + Verifier + Evaluator."""

    def __init__(self) -> None:
        self._step = 0

    async def invoke_with_tools(
        self, *, messages: Sequence[Any], tools: Sequence[Any]
    ) -> tuple[Any, TokenUsage]:
        self._step += 1
        if self._step % 2 == 1:
            return (
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "c_ov", "name": "get_dataset_overview", "args": {}},
                        {
                            "id": "c_sql",
                            "name": "query_dataset_sql",
                            "args": {
                                "sql": (
                                    "SELECT sentiment, COUNT(*) AS cnt "
                                    "FROM v_feedbacks GROUP BY sentiment"
                                ),
                                "purpose": "情感分布统计",
                            },
                        },
                        {
                            "id": "c_fb",
                            "name": "search_feedbacks",
                            "args": {"query": "续航", "sentiment": "negative", "limit": 5},
                        },
                    ],
                ),
                TokenUsage(prompt_tokens=120, completion_tokens=40, total_tokens=160),
            )
        return AIMessage(content="Evidence sufficient."), TokenUsage(total_tokens=30)

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[SchemaT],
        fast: bool = False,
    ) -> tuple[SchemaT, TokenUsage]:
        if schema is ModeDecision:
            if "对比" in user_prompt:
                return ModeDecision(mode=AnalysisMode.COMPARISON), TokenUsage(total_tokens=15)  # type: ignore[return-value]
            if "为什么" in user_prompt:
                return ModeDecision(mode=AnalysisMode.ATTRIBUTION), TokenUsage(total_tokens=15)  # type: ignore[return-value]
            return ModeDecision(mode=AnalysisMode.SENTIMENT), TokenUsage(total_tokens=15)  # type: ignore[return-value]
        if schema is PlanDraft:
            return PlanDraft(hypotheses=["核查情感比例", "定位高赞续航原话"]), TokenUsage(
                total_tokens=30
            )  # type: ignore[return-value]
        if schema is ReportDraft:
            draft = ReportDraft(
                headline="POST-101 与 POST-102 互动及续航口碑核验报告",
                executive_summary=(
                    "有效评论中负面 55 条、正面 30 条，核心痛点为降噪续航缩水 [S1] [M1] [C1]。"
                ),
                key_takeaways=[
                    "负面反馈 55 条聚焦降噪续航 [M1] [C1]",
                    "正向反馈 30 条肯定降噪表现 [M1]",
                ],
                sections=[
                    ReportSection(
                        heading="POST-101 与 POST-102 口碑与降噪续航归因",
                        claim=(
                            "POST-101 与 POST-102 合计负面反馈 55 条、正面 30 条，"
                            "高赞原话指出开启降噪续航缩短 [S1] [M1] [C1]。"
                        ),
                        supporting_points=["刷屏折叠剔除水军干扰 [S1]"],
                        citation_ids=["S1", "M1", "C1"],
                    )
                ],
                action_recommendations=["优化固件默认功耗设置"],
                limitations=["仅包含首发样本"],
                chart_intents=[
                    ChartIntent(
                        chart_id="c1",
                        title="情感统计",
                        chart_type="bar",
                        source_evidence_id="M1",
                        x_field="sentiment",
                        y_fields=["cnt"],
                    )
                ],
            )
            return draft, TokenUsage(total_tokens=150)  # type: ignore[return-value]
        if schema is CriticVerdict:
            return CriticVerdict(approved=True), TokenUsage(total_tokens=20)  # type: ignore[return-value]
        return schema.model_validate({}), TokenUsage()

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]] | None:
        return [[0.25] * 8 for _ in texts]


async def run_benchmark(exec_mode: str) -> tuple[bool, list[dict[str, Any]]]:
    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    reader = GoldenFixtureReader()
    llm: LLMGateway = (
        OpenAICompatibleLLMGateway(get_settings())
        if exec_mode == "live"
        else DeterministicBenchmarkLLM()
    )
    runner = AttributionGraphRunner(llm=llm, max_tool_steps=8, max_critic_rounds=2)

    all_passed = True
    results: list[dict[str, Any]] = []
    for case in cases:
        req_mode = AnalysisMode(case["requested_mode"])
        _, report, score, telemetry = await runner.run(
            reader=reader,
            user_goal=case["user_goal"],
            mode=req_mode,
            item_count=2,
        )
        blob = (
            report.headline + report.executive_summary + " ".join(s.claim for s in report.sections)
        )
        kw_ok = all(kw in blob for kw in case["required_keywords"])
        mode_ok = report.resolved_mode.value == case["expected_mode"]
        score_ok = (
            score.overall_score >= case["min_overall_score"]
            and score.citation_precision >= case["min_citation_precision"]
            and score.numeric_consistency >= case["min_numeric_consistency"]
        )
        passed = kw_ok and mode_ok and score_ok
        all_passed = all_passed and passed
        results.append(
            {
                "case_id": case["case_id"],
                "resolved_mode": report.resolved_mode.value,
                "overall_score": score.overall_score,
                "citation_precision": score.citation_precision,
                "numeric_consistency": score.numeric_consistency,
                "tokens": telemetry.token_usage.total_tokens,
                "passed": passed,
            }
        )
    return all_passed, results


def main() -> int:
    parser = argparse.ArgumentParser(description="EchoPrism Golden Benchmark Runner")
    parser.add_argument("--mode", choices=["dry-run", "live"], default="dry-run")
    args = parser.parse_args()

    passed, rows = asyncio.run(run_benchmark(args.mode))
    print(f"\nEchoPrism Golden Evaluation ({args.mode})")
    print("-" * 82)
    print(f"{'Case ID':<34} {'Mode':<14} {'Overall':<9} {'CitePrec':<9} {'NumCons':<9} {'Result'}")
    print("-" * 82)
    for r in rows:
        flag = "PASS" if r["passed"] else "FAIL"
        print(
            f"{r['case_id']:<34} {r['resolved_mode']:<14} "
            f"{r['overall_score']:<9.2f} {r['citation_precision']:<9.2f} "
            f"{r['numeric_consistency']:<9.2f} {flag}"
        )
    print("-" * 82)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
