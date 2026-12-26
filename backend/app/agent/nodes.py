"""LangGraph node implementations: planner, investigator, tools, synthesizer, verifier, critic."""

import time
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, Field

from app.agent import prompts
from app.agent.catalog import EvidenceCatalog
from app.agent.charts import build_echarts_from_intents
from app.agent.modes import ModeRouter
from app.agent.state import AgentState
from app.agent.tools import build_analysis_tools
from app.domain import analysis as dom
from app.domain.ports import AnalyticsReader, LLMGateway


class PlanDraft(BaseModel):
    hypotheses: list[str] = Field(min_length=1, max_length=5)


class ReportDraft(BaseModel):
    headline: str = Field(min_length=6)
    executive_summary: str = Field(min_length=20)
    key_takeaways: list[str] = Field(default_factory=list)
    sections: list[dom.ReportSection] = Field(min_length=1)
    action_recommendations: list[str] = Field(
        default_factory=list,
        description=(
            "Keep empty [] by default. Only populate when the User Goal explicitly asks for "
            "suggestions, improvements, response strategies, or operational actions."
        ),
    )
    limitations: list[str] = Field(default_factory=list)
    chart_intents: list[dom.ChartIntent] = Field(default_factory=list)


def _merge_usage(current: dict[str, int], delta: dom.TokenUsage) -> dict[str, int]:
    return dom.TokenUsage.model_validate(current).add(delta).model_dump()


class AgentNodes:
    """Stateful node suite bound to a dataset-scoped AnalyticsReader and EvidenceCatalog."""

    def __init__(
        self,
        *,
        reader: AnalyticsReader,
        llm: LLMGateway,
        catalog: EvidenceCatalog,
        item_count: int = 1,
        max_tool_steps: int = 8,
        max_critic_rounds: int = 2,
    ) -> None:
        self._reader = reader
        self._llm = llm
        self._router = ModeRouter(llm)
        self.catalog = catalog
        self._item_count = item_count
        self.max_tool_steps = max_tool_steps
        self.max_critic_rounds = max_critic_rounds
        self.tools = build_analysis_tools(reader=reader, llm=llm, catalog=catalog)
        self._prebuilt_tool_node = ToolNode(self.tools, handle_tool_errors=True)

    async def planner(self, state: AgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        ctx = prompts.format_dataset_context(await self._reader.get_overview())
        req_mode = dom.AnalysisMode(state["requested_mode"])
        resolved, u1 = await self._router.resolve(
            req_mode, state["user_goal"], item_count=self._item_count, dataset_context=ctx
        )
        playbook = ModeRouter.playbook(resolved)
        plan, u2 = await self._llm.generate_structured(
            system_prompt=f"{prompts.PLANNER_SYSTEM_PROMPT}\nMode ({resolved.value}): {playbook}",
            user_prompt=f"User Goal: {state['user_goal']}\n\nDataset Context:\n{ctx}",
            schema=PlanDraft,
        )
        angles_text = "\n".join(f"{i + 1}. {h}" for i, h in enumerate(plan.hypotheses))
        seed_messages = [
            SystemMessage(content=f"{prompts.INVESTIGATOR_SYSTEM_PROMPT}\nMode Focus: {playbook}"),
            HumanMessage(
                content=(
                    f"User Goal: {state['user_goal']}\n"
                    f"Investigation Angles:\n{angles_text}\n"
                    "Start by calling `get_dataset_overview`, then balance SQL stats with "
                    "verbatim quotes (`search_feedbacks` / `get_feedback_thread`)."
                )
            ),
        ]
        elapsed = int((time.perf_counter() - t0) * 1000)
        return {
            "resolved_mode": resolved.value,
            "plan_hypotheses": plan.hypotheses,
            "messages": seed_messages,
            "token_usage": _merge_usage(state["token_usage"], u1.add(u2)),
            "node_durations_ms": {**state["node_durations_ms"], "planner": elapsed},
            "resume_target": "investigator",
        }

    async def investigator(self, state: AgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        budget_left = state["tool_steps"] < self.max_tool_steps
        active_tools = self.tools if budget_left else []
        ai_msg, usage = await self._llm.invoke_with_tools(
            messages=state["messages"], tools=active_tools
        )
        can_continue = isinstance(ai_msg, AIMessage) and bool(ai_msg.tool_calls) and budget_left
        elapsed = int((time.perf_counter() - t0) * 1000)
        prev = state["node_durations_ms"].get("investigator", 0)
        return {
            "messages": [ai_msg],
            "token_usage": _merge_usage(state["token_usage"], usage),
            "node_durations_ms": {**state["node_durations_ms"], "investigator": prev + elapsed},
            "resume_target": "tools" if can_continue else "synthesizer",
        }

    async def tools_node(self, state: AgentState) -> dict[str, Any]:
        """Thin wrapper around prebuilt ToolNode syncing tool_steps & evidence_map."""
        t0 = time.perf_counter()
        tool_out = await self._prebuilt_tool_node.ainvoke({"messages": state["messages"]})
        produced_msgs = list(tool_out.get("messages") or [])
        elapsed = int((time.perf_counter() - t0) * 1000)
        prev = state["node_durations_ms"].get("tools", 0)
        return {
            "messages": produced_msgs,
            "tool_steps": state["tool_steps"] + max(1, len(produced_msgs)),
            "evidence_map": self.catalog.export_raw_map(),
            "node_durations_ms": {**state["node_durations_ms"], "tools": prev + elapsed},
            "resume_target": "investigator",
        }

    async def synthesizer(self, state: AgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        mode = dom.AnalysisMode(state["resolved_mode"])
        digest = self.catalog.render_prompt_digest()
        user_prompt = (
            f"User Goal: {state['user_goal']}\n"
            f"Mode: {mode.value} — {ModeRouter.playbook(mode)}\n"
            f"Internal Research Angles (do NOT output H1/H2 labels): {state['plan_hypotheses']}\n\n"
            f"Verified Evidence Catalog:\n{digest}"
        )
        draft, usage = await self._llm.generate_structured(
            system_prompt=prompts.SYNTHESIZER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            schema=ReportDraft,
        )
        elapsed = int((time.perf_counter() - t0) * 1000)
        return {
            "draft_report": draft.model_dump(mode="json"),
            "token_usage": _merge_usage(state["token_usage"], usage),
            "node_durations_ms": {**state["node_durations_ms"], "synthesizer": elapsed},
            "resume_target": "synthesizer",
        }

    async def verifier(self, state: AgentState) -> dict[str, Any]:
        """Pure deterministic Python node: citation backfill, numeric check, ECharts build."""
        t0 = time.perf_counter()
        draft = ReportDraft.model_validate(state["draft_report"] or {})
        mode = dom.AnalysisMode(state["resolved_mode"])
        report, stripped, num_warns = self.catalog.verify_and_ground_report(
            resolved_mode=mode,
            headline=draft.headline,
            executive_summary=draft.executive_summary,
            key_takeaways=draft.key_takeaways,
            sections=draft.sections,
            action_recommendations=draft.action_recommendations,
            limitations=draft.limitations,
            chart_intents=draft.chart_intents,
        )
        charts, chart_warns = build_echarts_from_intents(report.chart_intents, self.catalog)
        final_report = report.model_copy(
            update={
                "charts": charts,
                "verification_warnings": [*report.verification_warnings, *chart_warns],
            }
        )
        elapsed = int((time.perf_counter() - t0) * 1000)
        return {
            "verified_report": final_report.model_dump(mode="json"),
            "evidence_map": self.catalog.export_raw_map(),
            "stripped_citations": state["stripped_citations"] + stripped,
            "numeric_warnings": state["numeric_warnings"] + num_warns,
            "node_durations_ms": {**state["node_durations_ms"], "verifier": elapsed},
            "resume_target": "critic",
        }

    async def critic(self, state: AgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        report = dom.AnalysisReport.model_validate(state["verified_report"])
        next_round = state["critic_round"] + 1
        can_loop = next_round < self.max_critic_rounds and state["tool_steps"] < self.max_tool_steps
        kinds = sorted({ev.kind.value for ev in report.evidence_map.values()})
        verdict, usage = await self._llm.generate_structured(
            system_prompt=prompts.CRITIC_SYSTEM_PROMPT,
            user_prompt=(
                f"User Goal: {state['user_goal']}\n"
                f"Report Summary: {report.executive_summary}\n"
                f"Sections: {[s.model_dump() for s in report.sections]}\n"
                f"Evidence Kinds Collected: {kinds}\n"
                f"Deterministic Verification Warnings: {report.verification_warnings}"
            ),
            schema=dom.CriticVerdict,
            fast=True,
        )
        updates: dict[str, Any] = {
            "critic_verdict": verdict.model_dump(mode="json"),
            "critic_round": next_round,
            "token_usage": _merge_usage(state["token_usage"], usage),
            "node_durations_ms": {
                **state["node_durations_ms"],
                "critic": int((time.perf_counter() - t0) * 1000),
            },
        }
        if not verdict.approved and can_loop:
            feedback_msg = HumanMessage(
                content=(
                    f"Quality Critic requested additional evidence: {verdict.critique_notes}\n"
                    f"Verification warnings: {report.verification_warnings}\n"
                    f"Run targeted tool queries for: {verdict.missing_queries}"
                )
            )
            updates["messages"] = [feedback_msg]
            updates["resume_target"] = "investigator"
        else:
            updates["resume_target"] = "done"
        return updates
