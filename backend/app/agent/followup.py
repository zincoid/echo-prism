"""Grounded multi-turn follow-up Q&A reusing `tools.py` and the task's `EvidenceCatalog`."""

import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from app.agent.catalog import EvidenceCatalog
from app.agent.prompts import FOLLOWUP_SYSTEM_PROMPT
from app.agent.tools import build_analysis_tools
from app.domain.analysis import AnalysisReport, FollowupTurn, TokenUsage
from app.domain.ports import AnalyticsReader, LLMGateway


class _FollowupState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    rounds: int


def _extract_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content
        ]
        return "".join(parts).strip()
    return str(content or "").strip()


class GroundedFollowupRunner:
    """Answers follow-up questions via a compact LangGraph tool loop and verified citations."""

    def __init__(self, llm: LLMGateway, *, max_tool_rounds: int = 3) -> None:
        self._llm = llm
        self._max_rounds = max_tool_rounds

    async def ask(
        self,
        *,
        reader: AnalyticsReader,
        report: AnalysisReport,
        prior_turns: list[FollowupTurn],
        question: str,
    ) -> tuple[FollowupTurn, AnalysisReport, TokenUsage]:
        before_ids = set(report.evidence_map.keys())
        catalog = EvidenceCatalog(existing=report.evidence_map)
        tools = build_analysis_tools(reader=reader, llm=self._llm, catalog=catalog)
        usage = TokenUsage()

        async def _agent_step(state: _FollowupState) -> dict[str, Any]:
            nonlocal usage
            active_tools = tools if state["rounds"] < self._max_rounds else []
            ai_msg, step_usage = await self._llm.invoke_with_tools(
                messages=state["messages"], tools=active_tools
            )
            usage = usage.add(step_usage)
            return {"messages": [ai_msg], "rounds": state["rounds"] + 1}

        def _route(state: _FollowupState) -> Literal["tools", "__end__"]:
            last = state["messages"][-1] if state["messages"] else None
            if (
                isinstance(last, AIMessage)
                and last.tool_calls
                and state["rounds"] <= self._max_rounds
            ):
                return "tools"
            return "__end__"

        graph = StateGraph(_FollowupState)
        graph.add_node("agent", _agent_step)
        graph.add_node("tools", ToolNode(tools, handle_tool_errors=True))
        graph.add_edge(START, "agent")
        graph.add_conditional_edges("agent", _route, {"tools": "tools", "__end__": END})
        graph.add_edge("tools", "agent")
        compiled = graph.compile()

        history_str = "\n".join(f"Q: {t.question}\nA: {t.answer}" for t in prior_turns[-4:])
        seed: _FollowupState = {
            "rounds": 0,
            "messages": [
                SystemMessage(content=FOLLOWUP_SYSTEM_PROMPT),
                HumanMessage(
                    content=(
                        f"Existing Report Headline: {report.headline}\n"
                        f"Existing Report Summary: {report.executive_summary}\n"
                        f"Existing Evidence Digest:\n{catalog.render_prompt_digest()}\n"
                        f"Recent Follow-ups:\n{history_str}\n\n"
                        f"New User Question: {question}\n"
                        "Use tools only if new data is required; otherwise directly answer in "
                        "clear Chinese Markdown with inline evidence citations like [S1] [M1] [C1]."
                    )
                ),
            ],
        }
        final_state = await compiled.ainvoke(seed)
        final_msgs = list(final_state.get("messages") or [])
        last_msg = final_msgs[-1] if final_msgs else None
        raw_answer = _extract_text(last_msg) if isinstance(last_msg, AIMessage) else ""

        if not raw_answer:
            fallback_msg, extra_usage = await self._llm.invoke_with_tools(
                messages=[
                    SystemMessage(content=FOLLOWUP_SYSTEM_PROMPT),
                    HumanMessage(
                        content=(
                            f"Question: {question}\n"
                            f"Updated Evidence Catalog:\n{catalog.render_prompt_digest()}\n"
                            "Write a complete grounded Chinese answer with inline citations."
                        )
                    ),
                ],
                tools=[],
            )
            usage = usage.add(extra_usage)
            raw_answer = _extract_text(fallback_msg)

        all_ev = catalog.all_items()
        valid_cids: list[str] = []

        def _clean_inline(match: re.Match[str]) -> str:
            cid = match.group(1)
            if cid in all_ev:
                if cid not in valid_cids:
                    valid_cids.append(cid)
                return f"[{cid}]"
            return ""

        clean_answer = re.sub(r"\[([SMCR]\d+)\]", _clean_inline, raw_answer).strip()
        new_ev = {eid: ev for eid, ev in all_ev.items() if eid not in before_ids}
        updated_report = report.model_copy(update={"evidence_map": all_ev})

        turn = FollowupTurn(
            question=question,
            answer=clean_answer,
            citation_ids=valid_cids,
            new_evidence=new_ev,
            created_at=datetime.now(UTC),
        )
        return turn, updated_report, usage
