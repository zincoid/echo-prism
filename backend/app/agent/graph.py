"""LangGraph StateGraph topology assembly, START checkpoint router, and streaming runner."""

from collections.abc import Awaitable, Callable
from typing import Any, Literal

from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph

from app.agent.catalog import EvidenceCatalog
from app.agent.evaluator import evaluate_report
from app.agent.nodes import AgentNodes
from app.agent.state import AgentState, build_initial_state, export_checkpoint
from app.domain.analysis import (
    AnalysisMode,
    AnalysisReport,
    CriticVerdict,
    QualityScorecard,
    TaskStatus,
    TaskTelemetry,
    TokenUsage,
)
from app.domain.ports import AnalyticsReader, LLMGateway

StepCallback = Callable[[str, dict[str, Any]], Awaitable[None]]


def _route_from_start(
    state: AgentState,
) -> Literal["planner", "investigator", "tools", "synthesizer", "critic"]:
    target = state.get("resume_target", "planner")
    if target in {"investigator", "tools", "synthesizer", "critic"}:
        return target  # type: ignore[return-value]
    return "planner"


class AttributionGraphRunner:
    """Compiles and executes the cyclic LangGraph attribution workflow with node streaming."""

    def __init__(
        self,
        *,
        llm: LLMGateway,
        max_tool_steps: int = 8,
        max_critic_rounds: int = 2,
    ) -> None:
        self._llm = llm
        self._max_tool_steps = max_tool_steps
        self._max_critic_rounds = max_critic_rounds

    async def run(
        self,
        *,
        reader: AnalyticsReader,
        user_goal: str,
        mode: AnalysisMode,
        item_count: int = 1,
        checkpoint: dict[str, Any] | None = None,
        on_step: StepCallback | None = None,
    ) -> tuple[TaskStatus, AnalysisReport, QualityScorecard, TaskTelemetry]:
        initial = build_initial_state(user_goal=user_goal, mode=mode, checkpoint=checkpoint)
        catalog = EvidenceCatalog(existing=initial["evidence_map"])
        nodes = AgentNodes(
            reader=reader,
            llm=self._llm,
            catalog=catalog,
            item_count=item_count,
            max_tool_steps=self._max_tool_steps,
            max_critic_rounds=self._max_critic_rounds,
        )

        def _after_investigator(state: AgentState) -> Literal["tools", "synthesizer"]:
            msgs = state["messages"]
            last = msgs[-1] if msgs else None
            if (
                isinstance(last, AIMessage)
                and last.tool_calls
                and state["tool_steps"] < self._max_tool_steps
            ):
                return "tools"
            return "synthesizer"

        def _after_critic(state: AgentState) -> Literal["investigator", "__end__"]:
            raw_verdict = state.get("critic_verdict") or {}
            verdict = CriticVerdict.model_validate(raw_verdict) if raw_verdict else None
            if (
                verdict is not None
                and not verdict.approved
                and state["critic_round"] < self._max_critic_rounds
                and state["tool_steps"] < self._max_tool_steps
            ):
                return "investigator"
            return "__end__"

        builder = StateGraph(AgentState)
        builder.add_node("planner", nodes.planner)
        builder.add_node("investigator", nodes.investigator)
        builder.add_node("tools", nodes.tools_node)
        builder.add_node("synthesizer", nodes.synthesizer)
        builder.add_node("verifier", nodes.verifier)
        builder.add_node("critic", nodes.critic)

        builder.add_conditional_edges(START, _route_from_start)
        builder.add_edge("planner", "investigator")
        builder.add_conditional_edges("investigator", _after_investigator)
        builder.add_edge("tools", "investigator")
        builder.add_edge("synthesizer", "verifier")
        builder.add_edge("verifier", "critic")
        builder.add_conditional_edges(
            "critic",
            _after_critic,
            {"investigator": "investigator", "__end__": END},
        )
        compiled = builder.compile()

        merged: AgentState = dict(initial)  # type: ignore[assignment]
        async for update_chunk in compiled.astream(initial, stream_mode="updates"):
            for node_name, delta in update_chunk.items():
                if not isinstance(delta, dict):
                    continue
                for key, val in delta.items():
                    if key == "messages":
                        merged["messages"] = [*merged["messages"], *val]
                    else:
                        merged[key] = val  # type: ignore[literal-required]
                if on_step is not None:
                    await on_step(node_name, export_checkpoint(merged))

        report = AnalysisReport.model_validate(merged["verified_report"])
        telemetry = TaskTelemetry(
            token_usage=TokenUsage.model_validate(merged["token_usage"]),
            tool_steps=merged["tool_steps"],
            critic_rounds=merged["critic_round"],
            evidence_count=len(report.evidence_map),
            stripped_citations=merged["stripped_citations"],
            numeric_warnings=merged["numeric_warnings"],
            node_durations_ms=merged["node_durations_ms"],
        )
        scorecard = evaluate_report(report, telemetry)
        has_warnings = bool(report.verification_warnings)
        final_status = TaskStatus.COMPLETED_WITH_WARNINGS if has_warnings else TaskStatus.COMPLETED
        return final_status, report, scorecard, telemetry
