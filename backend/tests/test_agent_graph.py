"""Unit tests for LangGraph cyclic attribution agent, verifier, crash resume, and follow-up."""

from collections.abc import Sequence
from typing import Any, TypeVar

from langchain_core.messages import AIMessage
from pydantic import BaseModel

from app.agent.catalog import EvidenceCatalog
from app.agent.charts import build_echarts_from_intents
from app.agent.followup import GroundedFollowupRunner
from app.agent.graph import AttributionGraphRunner
from app.agent.nodes import PlanDraft, ReportDraft
from app.domain.analysis import (
    AnalysisMode,
    ChartIntent,
    CriticVerdict,
    ReportSection,
    TaskStatus,
    TokenUsage,
)
from app.domain.dataset import (
    ContentItem,
    DatasetStats,
    FeedbackCluster,
    FeedbackItem,
    IntentLabel,
    MetricDefinition,
    SentimentLabel,
)
from app.domain.ports import (
    DatasetOverviewSnapshot,
    FeedbackSearchQuery,
    FeedbackThread,
    SqlQueryResult,
)

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class InMemoryAnalyticsReader:
    """Pure in-memory AnalyticsReader verifying zero DB dependency in `app/agent/`."""

    async def get_overview(self, item_key: str | None = None) -> DatasetOverviewSnapshot:
        return DatasetOverviewSnapshot(
            dataset_name="Air Buds Pro 3 首发评测",
            source_type="csv_package",
            metric_definitions=[
                MetricDefinition(key="favorite_count", label="Favorites", value_type="int")
            ],
            stats=DatasetStats(
                item_count=1,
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
                    comment_count=100,
                    ext_metrics={"favorite_count": 14900},
                )
            ],
            top_clusters=[
                FeedbackCluster(
                    cluster_id=0,
                    topic_label="降噪续航缩水",
                    topic_summary="用户集中吐槽开启降噪后续航仅4小时。",
                    feedback_count=55,
                    ratio=0.55,
                    total_likes=980,
                    sentiment_dist={"negative": 55},
                ),
                FeedbackCluster(
                    cluster_id=1,
                    topic_label="低频降噪舒适",
                    topic_summary="通勤地铁低频降噪表现获好评。",
                    feedback_count=30,
                    ratio=0.30,
                    total_likes=420,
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
        reply = FeedbackItem(
            feedback_key="FB-1003",
            item_key="POST-101",
            parent_key="FB-1001",
            author_name="固件测试员",
            raw_text="关掉头部追踪能回到5小时左右。",
            like_count=94,
        )
        return FeedbackThread(root=root, replies=[reply])


class ScriptedAgentLLM:
    """Deterministic scripted LLM testing critic loop-back and fake citation stripping."""

    def __init__(self) -> None:
        self.tool_turn = 0
        self.critic_turn = 0
        self.planner_prompts: list[str] = []

    async def invoke_with_tools(
        self, *, messages: Sequence[Any], tools: Sequence[Any]
    ) -> tuple[Any, TokenUsage]:
        self.tool_turn += 1
        if self.tool_turn == 1:
            msg = AIMessage(
                content="",
                tool_calls=[
                    {"id": "call_1", "name": "get_dataset_overview", "args": {}},
                    {
                        "id": "call_2",
                        "name": "query_dataset_sql",
                        "args": {
                            "sql": (
                                "SELECT sentiment, COUNT(*) AS cnt "
                                "FROM v_feedbacks GROUP BY sentiment"
                            ),
                            "purpose": "情感分布统计",
                        },
                    },
                ],
            )
            return msg, TokenUsage(prompt_tokens=100, completion_tokens=30, total_tokens=130)
        if self.tool_turn == 3:
            msg = AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_3",
                        "name": "search_feedbacks",
                        "args": {"query": "续航", "sentiment": "negative", "limit": 5},
                    }
                ],
            )
            return msg, TokenUsage(prompt_tokens=110, completion_tokens=25, total_tokens=135)
        return AIMessage(content="Investigation complete."), TokenUsage(total_tokens=40)

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[SchemaT],
        fast: bool = False,
    ) -> tuple[SchemaT, TokenUsage]:
        if schema is PlanDraft:
            self.planner_prompts.append(user_prompt)
            return PlanDraft(hypotheses=["核查负面情感占比", "定位高赞续航痛点"]), TokenUsage(
                total_tokens=50
            )  # type: ignore[return-value]
        if schema is ReportDraft:
            # Intentionally include fabricated citation [C999] on round 1; round 2 cites real C1
            has_c1 = "[C1]" in user_prompt
            cites = ["S1", "M1", "C1"] if has_c1 else ["S1", "M1", "C999"]
            claim = (
                "负面反馈共 55 条 [M1]，高赞用户反馈开启降噪续航缩短 [C1]。"
                if has_c1
                else "负面反馈共 55 条 [M1] [C999]。"
            )
            draft = ReportDraft(
                headline="高曝光下的续航口碑反差归因",
                executive_summary="整体负面评论 55 条，核心集中在降噪续航表现 [S1] [M1]。",
                key_takeaways=["负面占比达 55% [S1]"],
                sections=[
                    ReportSection(
                        heading="续航缩水成首要槽点",
                        claim=claim,
                        supporting_points=["正面反馈 30 条聚焦地铁低频降噪 [M1]"],
                        citation_ids=cites,
                    )
                ],
                action_recommendations=["优化固件默认头部追踪功耗策略"],
                limitations=["仅覆盖首发周期样本"],
                chart_intents=[
                    ChartIntent(
                        chart_id="sentiment_bar",
                        title="评论情感分布",
                        chart_type="bar",
                        source_evidence_id="M1",
                        x_field="sentiment",
                        y_fields=["cnt"],
                    )
                ],
            )
            return draft, TokenUsage(total_tokens=180)  # type: ignore[return-value]
        if schema is CriticVerdict:
            self.critic_turn += 1
            if self.critic_turn == 1:
                verdict = CriticVerdict(
                    approved=False,
                    critique_notes="缺少具体续航原话支撑",
                    missing_queries=["search_feedbacks(query='续航')"],
                )
            else:
                verdict = CriticVerdict(approved=True)
            return verdict, TokenUsage(total_tokens=45)  # type: ignore[return-value]
        return schema.model_validate({}), TokenUsage(total_tokens=10)

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]] | None:
        return [[0.5] * 8 for _ in texts]


async def test_langgraph_cyclic_critic_loop_verifier_and_crash_resume() -> None:
    reader = InMemoryAnalyticsReader()
    llm = ScriptedAgentLLM()
    runner = AttributionGraphRunner(llm=llm, max_tool_steps=8, max_critic_rounds=2)

    captured_checkpoints: list[tuple[str, dict[str, Any]]] = []

    async def _on_step(node_name: str, ckpt: dict[str, Any]) -> None:
        captured_checkpoints.append((node_name, ckpt))

    status, report, scorecard, telemetry = await runner.run(
        reader=reader,
        user_goal="为什么播放量高但负面评论多？",
        mode=AnalysisMode.AUTO,
        on_step=_on_step,
    )

    visited_nodes = [name for name, _ in captured_checkpoints]
    assert visited_nodes.count("critic") == 2
    assert "verifier" in visited_nodes
    assert status == TaskStatus.COMPLETED
    assert "C999" not in report.evidence_map
    assert {"S1", "M1", "C1"} <= set(report.evidence_map.keys())
    assert len(report.charts) == 1
    assert report.charts[0].option["series"][0]["data"] == [55.0, 30.0, 15.0]
    assert telemetry.critic_rounds == 2
    assert telemetry.stripped_citations >= 1
    assert scorecard.numeric_consistency == 1.0
    assert llm.planner_prompts
    assert "Air Buds Pro 3 首发体验" in llm.planner_prompts[0]
    assert "降噪续航缩水" in llm.planner_prompts[0]

    # Verify START conditional crash-resume directly from synthesizer checkpoint
    synth_ckpt = next(
        ckpt
        for name, ckpt in captured_checkpoints
        if name == "tools" and "C1" in ckpt["evidence_map"]
    )
    synth_ckpt = {**synth_ckpt, "resume_target": "synthesizer"}
    resumed_nodes: list[str] = []

    async def _on_resume_step(node_name: str, _: dict[str, Any]) -> None:
        resumed_nodes.append(node_name)

    _, resumed_report, _, _ = await runner.run(
        reader=reader,
        user_goal="为什么播放量高但负面评论多？",
        mode=AnalysisMode.ATTRIBUTION,
        checkpoint=synth_ckpt,
        on_step=_on_resume_step,
    )
    assert resumed_nodes[0] == "synthesizer"
    assert "planner" not in resumed_nodes
    assert "C1" in resumed_report.evidence_map

    # Verify crash-resume right after investigator tool_calls routes to tools (never 400-crashing)
    inv_ckpt = next(ckpt for name, ckpt in captured_checkpoints if name == "investigator")
    assert inv_ckpt["resume_target"] == "tools"
    tool_resume_nodes: list[str] = []

    async def _on_tool_resume(node_name: str, _: dict[str, Any]) -> None:
        tool_resume_nodes.append(node_name)

    await runner.run(
        reader=reader,
        user_goal="为什么播放量高但负面评论多？",
        mode=AnalysisMode.ATTRIBUTION,
        checkpoint=inv_ckpt,
        on_step=_on_tool_resume,
    )
    assert tool_resume_nodes[0] == "tools"


async def test_grounded_followup_reuses_catalog_without_id_collision() -> None:
    reader = InMemoryAnalyticsReader()
    llm = ScriptedAgentLLM()
    runner = AttributionGraphRunner(llm=llm, max_tool_steps=8, max_critic_rounds=2)
    _, report, _, _ = await runner.run(
        reader=reader,
        user_goal="分析耳机续航槽点",
        mode=AnalysisMode.TOPIC_MINING,
    )

    class ThreadCallingFollowupLLM(ScriptedAgentLLM):
        def __init__(self) -> None:
            super().__init__()
            self.called = False

        async def invoke_with_tools(
            self, *, messages: Sequence[Any], tools: Sequence[Any]
        ) -> tuple[Any, TokenUsage]:
            if not self.called:
                self.called = True
                return (
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "f_1",
                                "name": "get_feedback_thread",
                                "args": {"feedback_key": "FB-1001"},
                            }
                        ],
                    ),
                    TokenUsage(total_tokens=40),
                )
            return (
                AIMessage(
                    content=(
                        "主评点赞达 428 次 [C1] [M999]，"
                        "楼中楼测试员指出关闭头部追踪可恢复续航 [R1]。"
                    )
                ),
                TokenUsage(total_tokens=20),
            )

    followup_runner = GroundedFollowupRunner(ThreadCallingFollowupLLM())
    turn, updated_report, _ = await followup_runner.ask(
        reader=reader,
        report=report,
        prior_turns=[],
        question="FB-1001 这条高赞评论底下怎么回复的？",
    )
    assert "R1" in turn.new_evidence
    assert "R1" in updated_report.evidence_map
    assert "C1" in updated_report.evidence_map
    assert "[M999]" not in turn.answer
    assert "M999" not in turn.citation_ids
    assert "R1" in turn.citation_ids


async def test_streaming_followup_includes_report_sections_and_emits_events() -> None:
    reader = InMemoryAnalyticsReader()
    llm = ScriptedAgentLLM()
    runner = AttributionGraphRunner(llm=llm, max_tool_steps=8, max_critic_rounds=2)
    _, report, _, _ = await runner.run(
        reader=reader, user_goal="分析耳机续航槽点", mode=AnalysisMode.TOPIC_MINING
    )

    class StreamingFollowupLLM(ScriptedAgentLLM):
        def __init__(self) -> None:
            super().__init__()
            self.seen_prompts: list[str] = []

        async def stream_with_tools(self, *, messages: Sequence[Any], tools: Sequence[Any]):
            self.seen_prompts.append("\n".join(str(getattr(m, "content", "")) for m in messages))
            if len(self.seen_prompts) == 1:
                msg = AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "f_stream_1",
                            "name": "get_feedback_thread",
                            "args": {"feedback_key": "FB-1001"},
                        }
                    ],
                )
                yield ("done", (msg, TokenUsage(total_tokens=20)))
                return
            for piece in ("高赞回复显示关闭头部追踪", "可改善续航 [R1] [C999]。"):
                yield ("token", piece)
            yield (
                "done",
                (
                    AIMessage(content="高赞回复显示关闭头部追踪可改善续航 [R1] [C999]。"),
                    TokenUsage(total_tokens=25),
                ),
            )

    stream_llm = StreamingFollowupLLM()
    followup_runner = GroundedFollowupRunner(stream_llm)
    events = [
        ev
        async for ev in followup_runner.ask_stream(
            reader=reader,
            report=report,
            prior_turns=[],
            question="展开说说续航缩水小节的回复",
        )
    ]
    assert "续航缩水成首要槽点" in stream_llm.seen_prompts[0]
    stages = [e["stage"] for e in events if e["type"] == "status"]
    assert "thinking" in stages and "thread" in stages
    tokens = "".join(e["delta"] for e in events if e["type"] == "token")
    assert "关闭头部追踪" in tokens
    final = next(e for e in events if e["type"] == "result")
    assert "[C999]" not in final["turn"].answer
    assert "R1" in final["turn"].new_evidence


async def test_followup_recovers_from_leaked_dsml_tool_markup() -> None:
    reader = InMemoryAnalyticsReader()
    llm = ScriptedAgentLLM()
    runner = AttributionGraphRunner(llm=llm, max_tool_steps=8, max_critic_rounds=2)
    _, report, _, _ = await runner.run(
        reader=reader, user_goal="分析耳机续航槽点", mode=AnalysisMode.TOPIC_MINING
    )

    class LeakingDsmlLLM(ScriptedAgentLLM):
        def __init__(self) -> None:
            super().__init__()
            self.calls = 0

        async def stream_with_tools(self, *, messages: Sequence[Any], tools: Sequence[Any]):
            self.calls += 1
            if self.calls == 1:
                leaked = '<｜DSML｜calls><｜DSML｜invoke name="query_dataset_sql"></｜DSML｜calls>'
                yield ("token", "<｜")
                yield ("done", (AIMessage(content=leaked), TokenUsage(total_tokens=15)))
                return
            assert tools == []
            clean = "根据已有数据，高赞负面评论聚焦开启降噪后续航缩水 [C1]。"
            yield ("token", clean)
            yield ("done", (AIMessage(content=clean), TokenUsage(total_tokens=20)))

    followup_runner = GroundedFollowupRunner(LeakingDsmlLLM())
    events = [
        ev
        async for ev in followup_runner.ask_stream(
            reader=reader, report=report, prior_turns=[], question="展开看看高赞原话"
        )
    ]
    assert any(e["type"] == "reset" for e in events)
    final = next(e for e in events if e["type"] == "result")
    assert "DSML" not in final["turn"].answer
    assert "续航缩水" in final["turn"].answer


async def test_overview_summary_numbers_and_fallback_chart_selection() -> None:
    reader = InMemoryAnalyticsReader()
    catalog = EvidenceCatalog()
    catalog.register_overview(await reader.get_overview())

    report, stripped, num_warns = catalog.verify_and_ground_report(
        resolved_mode=AnalysisMode.SENTIMENT,
        headline="全局基线检验",
        executive_summary="总曝光 482000，原始反馈 120 条 [S1]。",
        key_takeaways=[],
        sections=[
            ReportSection(
                heading="基线核对",
                claim="该作品总曝光达 482000，原始评论 120 条，有效评论 100 条 [S1]。",
                citation_ids=["S1"],
            )
        ],
        action_recommendations=[],
        limitations=[],
        chart_intents=[],
    )
    assert stripped == 0
    assert num_warns == 0
    assert not report.verification_warnings

    charts, chart_warns = build_echarts_from_intents([], catalog)
    assert not chart_warns
    assert len(charts) == 1
    assert charts[0].option["xAxis"]["data"] == ["降噪续航缩水", "低频降噪舒适"]
    assert charts[0].option["series"][0]["data"] == [55.0, 30.0]


async def test_verifier_handles_thousands_and_derived_sums_but_flags_fabricated() -> None:
    catalog = EvidenceCatalog()
    catalog.register_sql(
        "各话题簇评论量与点赞份额",
        SqlQueryResult(
            executed_sql="SELECT topic, share_pct, like_share, likes FROM v_clusters",
            columns=["topic", "share_pct", "like_share", "likes"],
            rows=[
                {"topic": "簇A", "share_pct": 34.13, "like_share": 9.37, "likes": 3464},
                {"topic": "簇B", "share_pct": 17.88, "like_share": 30.39, "likes": 11230},
                {"topic": "簇C", "share_pct": 11.92, "like_share": 26.31, "likes": 9724},
            ],
        ),
    )

    ok_report, stripped, num_warns = catalog.verify_and_ground_report(
        resolved_mode=AnalysisMode.TOPIC_MINING,
        headline="量赞结构对比",
        executive_summary="前三话题合计占 63.93%，高赞两簇获 11,230 与 9,724 赞 [M1]。",
        key_takeaways=[],
        sections=[
            ReportSection(
                heading="核心占比与千分位数值",
                claim=(
                    "前三话题合计占比 63.93%，其中簇B与簇C点赞合计 20,954（占比 56.7%），"
                    "单簇最高获赞 11,230 [M1]。"
                ),
                citation_ids=["M1"],
            )
        ],
        action_recommendations=[],
        limitations=[],
        chart_intents=[],
    )
    assert stripped == 0
    assert num_warns == 0
    assert not ok_report.verification_warnings

    bad_report, _, bad_warns = catalog.verify_and_ground_report(
        resolved_mode=AnalysisMode.TOPIC_MINING,
        headline="异常数值检验",
        executive_summary="验证明显编造的数值会被拦截 [M1]。",
        key_takeaways=[],
        sections=[
            ReportSection(
                heading="伪造数据",
                claim="未出现过的编造数值 88.8% 与 99,999 必须触发校验提醒 [M1]。",
                citation_ids=["M1"],
            )
        ],
        action_recommendations=[],
        limitations=[],
        chart_intents=[],
    )
    assert bad_warns == 2
    assert len(bad_report.verification_warnings) == 2
